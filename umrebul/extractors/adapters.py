"""Siteye özel adaptörler. Genel çıkarıcıdan daha güvenilir yapısal veri sunan siteler için.

Yeni adaptör: `ADAPTERS` sözlüğüne `ad: fonksiyon(soup, source_id, agency, url) -> list[Tour]` ekleyin
ve sources.json'da ilgili kaynağa `"adapter": "ad"` yazın.
"""
from __future__ import annotations

import html
import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .. import textutil as tu
from ..models import Tour
from .common import build_tour


def _kv(text: str) -> dict[str, str]:
    out = {}
    for part in text.split("|||"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[tu.fold(k.strip())] = v.strip()
    return out


RX_COPY = re.compile(r'data-copy-text="([^"]*)"')
RX_HREF = re.compile(r'href="([^"#]*umre[^"#]*)"', re.I)


def data_copy_text(html_text: str, soup: BeautifulSoup, source_id: str, agency: str, url: str) -> list[Tour]:
    """`data-copy-text="Tur Adı: …|||Uçuş: …|||Mekke Oteli: …|||Fiyatlar: …"` biçimi (ör. Vahdet Turizm).

    Öznitelik ham HTML'den regex ile okunur: aynı öğedeki `@click` gibi standart dışı öznitelikler
    lxml ayrıştırıcısının sonraki öznitelikleri düşürmesine yol açıyor.
    """
    tours = []
    for m in RX_COPY.finditer(html_text):
        raw = html.unescape(m.group(1))
        if "|||" not in raw or "fiyat" not in tu.fold(raw):
            continue
        kv = _kv(raw)
        text = raw.replace("|||", "\n")
        before = list(RX_HREF.finditer(html_text, max(0, m.start() - 8000), m.start()))
        after = RX_HREF.search(html_text, m.end(), m.end() + 8000)
        href = before[-1].group(1) if before else (after.group(1) if after else None)
        detail = urljoin(url, html.unescape(href)) if href else None
        if detail and detail.rstrip("/") == url.rstrip("/"):
            detail = None
        t = build_tour(
            text, source_id=source_id, agency=agency, url=url,
            title=kv.get("tur adi"), extractor="adaptör:data-copy-text", detail_url=detail,
        )
        if not t:
            continue
        for key, attr in (("gidis", "start_date"), ("donus", "end_date")):
            if kv.get(key):
                d = _parse_any_date(kv[key])
                if d:
                    setattr(t, attr, d)
        if t.start_date and t.end_date:
            t.days = (t.end_date - t.start_date).days + 1
            t.nights = t.days - 1
        if kv.get("mekke oteli"):
            t.mecca_hotel.name = _name_case(kv["mekke oteli"])
        if kv.get("medine oteli"):
            t.medina_hotel.name = _name_case(kv["medine oteli"])
        tours.append(t)
    return tours


def _name_case(s: str) -> str:
    """Otel adları Latin harfli; Türkçe klavyeden gelen 'İ' str.title()'ı bozar."""
    return " ".join(w.capitalize() for w in s.replace("İ", "I").replace("ı", "i").split())


def _parse_any_date(s: str):
    hits = tu.find_dates(tu.fold(s))
    if hits:
        return hits[0].start
    for fmt in ("%d %B %Y", "%d %b %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            continue
    return None


ADAPTERS = {
    "data-copy-text": data_copy_text,
}
