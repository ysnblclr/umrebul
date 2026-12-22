"""Tek kaynak için tarama boru hattı.

sınır → getir (HTTP / tarayıcı / besleme) → çıkar → detay zenginleştir → normalleştir → kalite kapısı → itibar

Veritabanına yazmaz (yalnızca getirme kaydı için okur/yazar); sonucu `TaskResult` olarak döner.
Böylece paralel çalışır ve ağ olmadan (MockTransport ile) uçtan uca test edilir.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable

import httpx

from .. import normalize, sikayetvar
from ..extractors import extract_page
from ..extractors.detail import enrich, parse_detail
from ..fetcher import Blocked, Fetcher, Response
from ..models import Source, Tour
from ..registry import verify
from . import quality, render
from .feed import parse_feed
from .frontier import Frontier

log = logging.getLogger(__name__)
OK_STATUSES = ("ok", "kısmi")


@dataclass
class Context:
    rates: dict
    registry_text: str = ""
    db: object | None = None                 # verilirse koşullu istek (ETag) kayıtları tutulur
    use_cache: bool = True
    cache_ttl: int | None = None
    delay: float | None = None
    transport: httpx.BaseTransport | None = None   # testlerde sahte siteler
    cache_dir: Path | None = None
    sleep: Callable[[float], None] = time.sleep
    today: date | None = None
    fetch_reputation: bool = True

    def fetcher(self) -> Fetcher:
        kw = {}
        if self.delay is not None:
            kw["delay"] = self.delay
        if self.cache_ttl is not None:
            kw["cache_ttl"] = self.cache_ttl
        return Fetcher(use_cache=self.use_cache, transport=self.transport, cache_dir=self.cache_dir,
                       db=self.db, sleep=self.sleep, **kw)


@dataclass
class TaskResult:
    status: str = "tur bulunamadı"
    tours: list[Tour] = field(default_factory=list)
    quarantined: list[Tour] = field(default_factory=list)
    issues: list[dict] = field(default_factory=list)
    pages: int = 0
    not_modified: int = 0
    expired: int = 0
    methods: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    reputation: dict | None = None
    reputation_checked: bool = False
    meta: dict = field(default_factory=dict)


def fetch_page(fetcher: Fetcher, src: Source, url: str) -> Response:
    if src.render == "browser" and not url.lower().endswith(".pdf"):
        return render.render(fetcher, url)
    return fetcher.get(url)


def run_source(src: Source, ctx: Context) -> TaskResult:
    res = TaskResult()
    with ctx.fetcher() as fetcher:
        if src.type == "feed":
            _collect_feed(src, fetcher, res)
        else:
            _collect_site(src, fetcher, res)
        _finish(src, ctx, res)
        if ctx.fetch_reputation and src.id != "diyanet":
            res.reputation_checked = True
            try:
                rep = sikayetvar.fetch(fetcher, src.name, src.sikayetvar)
                res.reputation = rep.to_dict() if rep else None
            except Exception as e:  # noqa: BLE001  itibar verisi taramayı durdurmasın
                res.errors.append(f"şikayetvar: {e}")
                res.reputation_checked = False
    return res


def _collect_feed(src: Source, fetcher: Fetcher, res: TaskResult) -> None:
    for url in src.start_urls:
        try:
            r = fetcher.get(url)
        except (Blocked, httpx.HTTPError) as e:
            res.errors.append(f"{url}: {e}")
            continue
        res.pages += 1
        res.not_modified += r.not_modified
        tours, errors = parse_feed(r.content, source_id=src.id, agency=src.name)
        res.tours += tours
        res.errors += [f"besleme: {e}" for e in errors]
        res.methods = ["besleme"]


def _collect_site(src: Source, fetcher: Fetcher, res: TaskResult) -> None:
    start = list(src.start_urls)
    if src.use_sitemap:
        start += sitemap_urls(fetcher, src.base_url, src.link_keywords, src.link_exclude)[: src.max_pages]
    frontier = Frontier(start, max_pages=src.max_pages, max_depth=src.max_depth, allow=src.allow,
                        deny=src.deny + [re.escape(x) for x in src.link_exclude] if src.follow_links else src.deny)
    methods: set[str] = set()
    while (item := frontier.pop()) is not None:
        try:
            resp = fetch_page(fetcher, src, item.url)
        except render.RenderUnavailable as e:
            res.errors.append(f"görüntüleyici yok: {e}")
            break
        except Blocked as e:
            res.errors.append(str(e))
            continue
        except (httpx.HTTPError, RuntimeError) as e:
            res.errors.append(f"{item.url}: {e}")
            continue
        res.pages += 1
        res.not_modified += resp.not_modified
        page = extract_page(resp, src)
        log.info("  %s → %d tur (%s)", item.url, len(page.tours), page.method or "-")
        res.tours += page.tours
        if page.meta.get("note"):
            res.errors.append(page.meta.pop("note"))
        res.meta.update({k: v for k, v in page.meta.items() if v})
        if page.method:
            methods.add(page.method)
        for link in page.links:
            if link.lower().endswith(".pdf") or src.follow_links:
                frontier.add(link, item.depth + 1)
    res.methods = sorted(methods)

    list_errors = list(res.errors)
    if src.follow_details:
        _enrich_details(src, fetcher, res, frontier)
    res.meta["list_errors"] = list_errors


def _enrich_details(src: Source, fetcher: Fetcher, res: TaskResult, frontier: Frontier) -> None:
    details: dict[str, dict] = {}
    for t in res.tours:
        du = t.detail_url
        if not du or du == t.url or (frontier.seen(du) and du not in details):
            continue
        if du not in details:
            if len(details) >= src.max_details:
                continue
            try:
                r = fetch_page(fetcher, src, du)
                details[du] = parse_detail(r.text) if not r.is_pdf else {"sections": {}, "text": ""}
            except (Blocked, httpx.HTTPError, RuntimeError, render.RenderUnavailable) as e:
                res.errors.append(f"detay {du}: {e}")
                details[du] = {"sections": {}, "text": ""}
        enrich(t, details[du])


def _finish(src: Source, ctx: Context, res: TaskResult) -> None:
    today = ctx.today or date.today()
    tursab = src.tursab_no or res.meta.get("tursab_no")
    if src.id == "diyanet":
        verified, note = True, "Resmi kurum: Diyanet İşleri Başkanlığı"
    else:
        verified, note = verify(ctx.registry_text, src.name, tursab)
    for t in res.tours:
        t.license_verified, t.license_note = verified, note
        t.agency_rating = res.meta.get("rating")
        normalize.finalize(t, ctx.rates)
    # Tarihsiz ve bilgisi çok az bloklar genelde fiyat özeti/tanıtım kutusudur, tur değil.
    # (Tablo satırları ve besleme turları gerçek program listesidir; tutulur.)
    tours = [t for t in res.tours if t.start_date or t.confidence >= 0.4 or t.extractor in ("tablo", "besleme")]
    tours = normalize.dedupe(tours)
    live = [t for t in tours if not t.start_date or t.start_date >= today]
    res.expired = len(tours) - len(live)
    res.tours, res.quarantined, res.issues = quality.gate(live, today)

    list_errors = res.meta.get("list_errors", res.errors)
    if res.tours:
        res.status = "kısmi" if list_errors else "ok"
    elif list_errors and all(("koruma" in e or "robots" in e) for e in list_errors):
        res.status = "engellendi"
    elif any(e.startswith("görüntüleyici yok") for e in res.errors):
        res.status = "görüntüleyici yok"
    elif res.pages == 0 and list_errors:
        res.status = "hata"
    else:
        res.status = "tur bulunamadı"


def sitemap_urls(fetcher: Fetcher, base: str, keywords: list[str], exclude: list[str], limit: int = 200) -> list[str]:
    """sitemap.xml / sitemap_index.xml içinden anahtar kelimeli sayfaları bulur."""
    found: list[str] = []
    todo = [base.rstrip("/") + "/sitemap.xml", base.rstrip("/") + "/sitemap_index.xml"]
    seen = set()
    while todo and len(seen) < 15 and len(found) < limit:
        sm = todo.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        try:
            text = fetcher.get(sm).text
        except (Blocked, httpx.HTTPError):
            continue
        for loc in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", text):
            low = loc.lower()
            if low.endswith(".xml"):
                todo.append(loc)
            elif any(k in low for k in keywords) and not any(x in low for x in exclude):
                found.append(loc)
    return found[:limit]
