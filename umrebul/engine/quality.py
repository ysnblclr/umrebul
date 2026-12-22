"""Kalite kapısı: şüpheli turları yayına almadan önce yakalar.

Her kural (ad, seviye, mesaj) döndürür. "hata" seviyesindeki tur karantinaya alınır (yayınlanmaz),
"uyarı" seviyesindeki tur yayınlanır ama `quality_flags` alanında işaretlenir.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import date, timedelta

from ..models import Tour

ERROR, WARN = "hata", "uyarı"


@dataclass
class Issue:
    rule: str
    severity: str
    message: str

    def as_dict(self, t: Tour) -> dict:
        return {"rule": self.rule, "severity": self.severity, "message": self.message, "title": t.title, "url": t.detail_url or t.url}


def check_tour(t: Tour, today: date | None = None) -> list[Issue]:
    today = today or date.today()
    out: list[Issue] = []
    usd = {int(k): v for k, v in t.prices_usd.items()}
    for room, p in usd.items():
        if not 300 <= p <= 25000:
            out.append(Issue("fiyat_araligi", ERROR, f"{room or 'belirsiz'} kişilik oda fiyatı {p:.0f} USD olağan aralık dışında"))
    orig = {int(k): v for k, v in t.prices.items()}
    if any(float(v).is_integer() and 2020 <= v <= 2035 for v in orig.values()) and t.currency in ("USD", "EUR"):
        out.append(Issue("fiyat_yil_gibi", WARN, "Fiyat bir yıl değerine benziyor; sayfadaki tarihle karışmış olabilir"))
    if 2 in usd and 4 in usd and usd[2] + 1 < usd[4]:
        out.append(Issue("oda_sirasi", WARN, "2 kişilik oda fiyatı 4 kişilik odadan ucuz görünüyor"))
    if t.start_date and t.start_date < today:
        out.append(Issue("gecmis_tarih", ERROR, f"Gidiş tarihi geçmişte: {t.start_date}"))
    if t.start_date and t.start_date > today + timedelta(days=548):
        out.append(Issue("uzak_tarih", WARN, f"Gidiş tarihi 18 aydan uzak: {t.start_date}"))
    if t.days is not None and not 3 <= t.days <= 60:
        out.append(Issue("sure_araligi", ERROR, f"Süre olağan dışı: {t.days} gün"))
    if t.start_date and t.end_date and t.days:
        span = (t.end_date - t.start_date).days + 1
        if abs(span - t.days) > 2:
            out.append(Issue("sure_tutarsiz", WARN, f"Tarih aralığı {span} gün, belirtilen süre {t.days} gün"))
    if t.mecca_nights and t.medina_nights and t.nights and t.mecca_nights + t.medina_nights > t.nights + 1:
        out.append(Issue("gece_toplami", WARN, "Mekke ve Medine gecelerinin toplamı tur süresini aşıyor"))
    return out


def per_night(t: Tour) -> float | None:
    if not t.min_price_usd:
        return None
    n = t.nights or ((t.days or 0) - 1)
    return t.min_price_usd / n if n and n > 0 else None


def source_outliers(tours: list[Tour]) -> dict[str, Issue]:
    """Kaynağın kendi turlarına göre aşırı ucuz/pahalı (gecelik) turlar. En az 5 tur gerekir."""
    vals = [(t.id, per_night(t)) for t in tours]
    nums = [v for _, v in vals if v]
    if len(nums) < 5:
        return {}
    med = statistics.median(nums)
    out = {}
    for tid, v in vals:
        if v and (v > med * 3 or v < med / 3):
            out[tid] = Issue("kaynak_aykiri", WARN, f"Gecelik fiyat ({v:.0f} USD) kaynağın ortancasından ({med:.0f} USD) çok farklı")
    return out


def gate(tours: list[Tour], today: date | None = None) -> tuple[list[Tour], list[Tour], list[dict]]:
    """(yayınlanacak, karantina, sorunlar)"""
    outliers = source_outliers(tours)
    publish, quarantine, issues = [], [], []
    for t in tours:
        found = check_tour(t, today)
        if t.id in outliers:
            found.append(outliers[t.id])
        issues += [i.as_dict(t) for i in found]
        if any(i.severity == ERROR for i in found):
            quarantine.append(t)
        else:
            t.quality_flags = sorted({i.rule for i in found})
            publish.append(t)
    return publish, quarantine, issues
