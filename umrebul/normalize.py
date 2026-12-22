"""Kur dönüşümü, tekilleştirme ve son dokunuşlar."""
from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from datetime import date

from . import textutil as tu
from .config import FALLBACK_RATES
from .hotels import catalog_lookup
from .models import Tour

log = logging.getLogger(__name__)

TCMB_URL = "https://www.tcmb.gov.tr/kurlar/today.xml"


def fetch_rates(fetcher) -> tuple[dict[str, float], str]:
    """TCMB döviz satış kurları (1 birim = ? TL). Döner: (kurlar, kaynak açıklaması)."""
    try:
        resp = fetcher.get(TCMB_URL)
        root = ET.fromstring(resp.content)
        rates = {"TRY": 1.0}
        for cur in root.findall("Currency"):
            code = cur.get("Kod") or cur.get("CurrencyCode")
            if code in ("USD", "EUR", "SAR"):
                unit = float(cur.findtext("Unit") or 1)
                val = cur.findtext("ForexSelling") or cur.findtext("BanknoteSelling")
                if val:
                    rates[code] = float(val) / unit
        if {"USD", "EUR"} <= rates.keys():
            rates.setdefault("SAR", rates["USD"] / 3.75)
            return rates, f"TCMB {root.get('Tarih', '')}".strip()
    except Exception as e:  # ağ, XML, robots…
        log.warning("TCMB kuru alınamadı (%s); yedek kurlar kullanılıyor", e)
    return dict(FALLBACK_RATES), "yedek kur (TCMB'ye ulaşılamadı)"


def _plain_dashes(s: str) -> str:
    """Uzun/orta tireyi (— –) arayüzde tutarlı olsun diye düz kısa çizgiye çevirir."""
    s = re.sub(r"\s+[–—]\s+", " - ", s)
    return s.replace("–", "-").replace("—", "-")


def finalize(t: Tour, rates: dict[str, float]) -> Tour:
    t.title = _plain_dashes(t.title)
    t.included = [_plain_dashes(x) for x in t.included]
    t.excluded = [_plain_dashes(x) for x in t.excluded]
    t.conditions = {k: [_plain_dashes(x) for x in v] for k, v in t.conditions.items()}
    cur = t.currency or "USD"
    to_try = rates.get(cur, 1.0)
    usd = rates.get("USD", FALLBACK_RATES["USD"])
    t.prices_try = {k: round(v * to_try) for k, v in t.prices.items()}
    t.prices_usd = {k: round(v * to_try / usd) for k, v in t.prices.items()}
    t.min_price_usd = min(t.prices_usd.values()) if t.prices_usd else None

    # Dahil/hariç listelerinden özellikler (hariçte olup dahilde olmayan özellik çıkarılır)
    inc = tu.find_features(tu.fold("\n".join(t.included)))
    exc = tu.find_features(tu.fold("\n".join(t.excluded)))
    feats = (set(t.features) | inc) - (exc - inc)
    if t.meal_plan is None and t.included:
        t.meal_plan = tu.meal_plan(tu.fold("\n".join(t.included)))
    if t.meal_plan and t.meal_plan != "Yemeksiz":
        feats.add("yemek")
    t.features = sorted(feats)

    # Site Mekke/Medine otellerini ters etiketlemişse düzelt (ör. Medine oteli adında "Makkah")
    mk, md = tu.fold(t.mecca_hotel.name or ""), tu.fold(t.medina_hotel.name or "")
    if re.search(r"makkah|mekke|mecca", md) and not re.search(r"makkah|mekke|mecca", mk) \
            or re.search(r"madinah|medine|madina|taibah", mk) and not re.search(r"madinah|medine|madina|taibah", md):
        t.mecca_hotel, t.medina_hotel = t.medina_hotel, t.mecca_hotel

    # Otel adı katalogda varsa yıldız/mesafe tamamla
    for h in (t.mecca_hotel, t.medina_hotel):
        hit = catalog_lookup(h.name)
        if hit:
            h.stars = h.stars or hit["stars"]
            if h.distance_m is None:
                h.distance_m, h.distance_source = hit["distance_m"], "katalog"
    # Etiket bazlı son çare tahmin
    if t.mecca_hotel.distance_m is None:
        if "Yürüme mesafeli" in t.tags:
            t.mecca_hotel.distance_m, t.mecca_hotel.distance_source = 800, "bölge tahmini"
        elif "Servisli" in t.tags:
            t.mecca_hotel.distance_m, t.mecca_hotel.distance_source = 3500, "bölge tahmini"
    if t.nights is None and t.days:
        t.nights = t.days - 1
    if t.mecca_nights and t.medina_nights and t.nights and t.mecca_nights + t.medina_nights > t.nights + 1:
        t.mecca_nights = t.medina_nights = None  # tutarsız

    t.confidence = t.compute_confidence()
    t.id = t.make_id()
    return t


def dedupe(tours: list[Tour]) -> list[Tour]:
    best: dict[str, Tour] = {}
    for t in tours:
        key = t.id
        if key not in best or t.confidence > best[key].confidence:
            best[key] = t
    return list(best.values())


def is_upcoming(t: Tour, today: date | None = None) -> bool:
    today = today or date.today()
    return t.start_date is None or t.start_date >= today
