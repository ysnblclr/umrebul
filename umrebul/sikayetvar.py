"""Şikayetvar marka sayfasından toplam memnuniyet göstergeleri.

Yalnızca marka düzeyindeki sayılar alınır (puan, şikâyet sayısı, çözüm oranı, anket sayısı).
Şikâyet metinleri ve kullanıcı bilgileri ALINMAZ. robots.txt marka sayfalarına (/marka-adi) izin verir;
şikâyet detay ve sorgu parametreli adresler yasaktır, bunlara gidilmez.
Arayüzde her değer Şikayetvar'a bağlantıyla ve tarihiyle gösterilir.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime

from . import textutil as tu
from .extractors.detail import embedded_payload

BASE = "https://www.sikayetvar.com/"
RX_BRAND = re.compile(r'"brand":\{"id":(\d+),"name":"([^"]+)"[^{}]*?"complaintCount":(\d+),"rating":"?([\d.]+)?"?')
RX_STATS = re.compile(r'"companyStats":(\[.*?\])\s*[,}]\s*"', re.S)


@dataclass
class Reputation:
    slug: str
    url: str
    brand_name: str
    rating: float | None          # 1-5, şikâyet sahiplerinin çözüm sonrası anket ortalaması
    complaints: int               # toplam şikâyet
    resolved: int | None = None
    resolve_ratio: int | None = None   # %
    surveys: int | None = None         # puanı oluşturan anket sayısı (örneklem)
    complaints_1y: int | None = None
    resolve_ratio_1y: int | None = None
    stars: dict[int, int] = field(default_factory=dict)
    fetched_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    @property
    def satisfaction(self) -> int | None:
        """Memnuniyet oranı (%): anket veren şikâyetçilerden 4-5 yıldız verenlerin payı."""
        total = sum(self.stars.values())
        if not total:
            return None
        return round(100 * sum(c for p, c in self.stars.items() if p >= 4) / total)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["satisfaction"] = self.satisfaction
        return d


def slug_candidates(name: str) -> list[str]:
    base = re.sub(r"[^a-z0-9]+", "-", tu.fold(name)).strip("-")
    cands = [base]
    if base.endswith("-turizm"):
        cands.append(base[: -len("-turizm")] + "-tur")
    elif base.endswith("-tur"):
        cands.append(base + "izm")
    elif not base.endswith("tur"):
        cands.append(base + "-turizm")
    cands.append(base.replace("-", ""))
    return list(dict.fromkeys(cands))


def parse(html: str, slug: str, url: str) -> Reputation | None:
    payload = embedded_payload(html)
    m = RX_BRAND.search(payload)
    if not m:
        return None
    rep = Reputation(slug=slug, url=url, brand_name=m.group(2), complaints=int(m.group(3)),
                     rating=float(m.group(4)) if m.group(4) else None)
    s = RX_STATS.search(payload)
    if s:
        try:
            stats = json.loads(s.group(1))
        except json.JSONDecodeError:
            stats = []
        by = {x.get("period"): x for x in stats if isinstance(x, dict)}
        if "all" in by:
            a = by["all"]
            # marka kartındaki sayı son 12 ayı gösteriyor; toplam için "all" dönemini kullan
            rep.complaints = a.get("complaintCount", rep.complaints)
            rep.resolved, rep.resolve_ratio, rep.surveys = a.get("resolvedCount"), a.get("resolveRatio"), a.get("surveyCount")
            rep.stars = {int(d["point"]): int(d["count"]) for d in a.get("starDistribution", [])}
            # Marka kartındaki puan bazen kısa döneme ait; tutarlılık için tüm zamanların dağılımından hesapla
            n = sum(rep.stars.values())
            if n:
                rep.rating = round(sum(p * c for p, c in rep.stars.items()) / n, 1)
                rep.surveys = n
        if "l1y" in by:
            rep.complaints_1y, rep.resolve_ratio_1y = by["l1y"].get("complaintCount"), by["l1y"].get("resolveRatio")
    return rep


def name_matches(brand_name: str, wanted: str) -> bool:
    a = [t for t in re.findall(r"[a-z0-9]+", tu.fold(brand_name)) if t not in {"turizm", "tur", "seyahat", "travel"}]
    b = [t for t in re.findall(r"[a-z0-9]+", tu.fold(wanted)) if t not in {"turizm", "tur", "seyahat", "travel"}]
    return bool(a) and bool(b) and a[0] == b[0]


def fetch(fetcher, name: str, slug: str | None = None) -> Reputation | None:
    """Verilen slug'ı ya da addan türetilen adayları dener; marka adı eşleşen ilk sayfayı döner."""
    for s in ([slug] if slug else slug_candidates(name)):
        url = BASE + s
        try:
            resp = fetcher.get(url)
        except Exception:
            continue
        if resp.status != 200 or "/sikayetler" in resp.url:
            continue
        rep = parse(resp.text, s, resp.url)
        if rep and (slug or name_matches(rep.brand_name, name)):
            return rep
    return None
