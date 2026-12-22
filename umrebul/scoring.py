"""Açıklanabilir tur puanı (0-100). Ağırlıklar docs/ANALIZ.md §6."""
from __future__ import annotations

import math

PROFILES = {
    "dengeli": {"fiyat": 30, "mekke": 20, "medine": 8, "yildiz": 10, "ucus": 10, "hizmet": 10, "guven": 12},
    "butce": {"fiyat": 55, "mekke": 10, "medine": 5, "yildiz": 5, "ucus": 5, "hizmet": 10, "guven": 10},
    "konfor": {"fiyat": 10, "mekke": 25, "medine": 10, "yildiz": 25, "ucus": 10, "hizmet": 10, "guven": 10},
    "yasli": {"fiyat": 15, "mekke": 35, "medine": 15, "yildiz": 5, "ucus": 15, "hizmet": 10, "guven": 5},
}
UNKNOWN = 0.35  # eksik bilgi hafif cezalı
CORE_FEATURES = {"vize", "ucak", "transfer", "rehber", "ziyaret", "yemek", "sigorta", "zemzem"}


def price_for(t: dict, room: int) -> tuple[float | None, bool]:
    """Seçilen oda tipi için kişi başı USD fiyat. (fiyat, tam_eşleşme)"""
    p = {int(k): v for k, v in (t.get("prices_usd") or {}).items()}
    if room in p:
        return p[room], True
    if 0 in p:
        return p[0], False
    return (min(p.values()), False) if p else (None, False)


def reputation_score(rep: dict | None) -> float:
    """Şikayetvar puanı (1-5); az değerlendirme varsa nötre (0.5) doğru çekilir.
    (Şikayetvar'ın çözüm oranı 4-5 yıldızlı değerlendirmelerden hesaplandığı için ayrıca sayılmaz.)"""
    if not rep or not rep.get("rating"):
        return UNKNOWN
    w = min(1.0, (rep.get("surveys") or 0) / 20)
    raw = (rep["rating"] - 1) / 4
    return w * raw + (1 - w) * 0.5


def _dist_score(m: float | None) -> float:
    if m is None:
        return UNKNOWN
    return max(0.0, min(1.0, 1 - math.log(max(m, 50) / 50) / math.log(5000 / 50)))


def score_all(tours: list[dict], room: int = 4, profile: str = "dengeli", weights: dict | None = None) -> None:
    w = weights or PROFILES.get(profile, PROFILES["dengeli"])
    per_night = []
    for t in tours:
        p, _ = price_for(t, room)
        nights = t.get("nights") or ((t.get("days") or 0) - 1) or None
        t["_ppn"] = p / nights if p and nights and nights > 0 else None
        if t["_ppn"]:
            per_night.append(t["_ppn"])
    per_night.sort()
    lo = per_night[int(len(per_night) * 0.05)] if per_night else 0
    hi = per_night[min(len(per_night) - 1, int(len(per_night) * 0.95))] if per_night else 1
    total_w = sum(w.values()) or 1
    for t in tours:
        ppn = t.pop("_ppn")
        mh, md = t.get("mecca_hotel") or {}, t.get("medina_hotel") or {}
        stars = mh.get("stars")
        parts = {
            "fiyat": UNKNOWN if ppn is None else (1.0 if hi <= lo else max(0.0, min(1.0, 1 - (ppn - lo) / (hi - lo)))),
            "mekke": _dist_score(mh.get("distance_m")),
            "medine": _dist_score(md.get("distance_m")),
            "yildiz": UNKNOWN if not stars else max(0.0, min(1.0, (stars - 2) / 3)),
            "ucus": {True: 1.0, False: 0.2}.get(t.get("direct_flight"), 0.5),
            "hizmet": len(CORE_FEATURES & set(t.get("features") or [])) / len(CORE_FEATURES),
            "guven": (0.45 if t.get("license_verified") else 0.0)
            + 0.20 * ((t["agency_rating"] / 5) if t.get("agency_rating") else UNKNOWN)
            + 0.35 * reputation_score(t.get("reputation")),
        }
        t["score_parts"] = {k: round(v * w.get(k, 0) / total_w * 100, 1) for k, v in parts.items()}
        t["score"] = round(sum(t["score_parts"].values()), 1)
