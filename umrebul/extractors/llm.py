"""İsteğe bağlı yapay zeka çıkarıcısı (Claude).

Kurallı çıkarıcılar bir sayfada tur bulamazsa ve ANTHROPIC_API_KEY tanımlıysa devreye girer.
Kapatmak için: UMREBUL_LLM=off
"""
from __future__ import annotations

import json
import logging
import os

from .. import textutil as tu
from ..config import LLM_ENABLED, LLM_MODEL
from ..models import Tour
from .common import build_tour

log = logging.getLogger(__name__)

MAX_CHARS = 120_000

SYSTEM = """Sen bir umre turu veri çıkarıcısısın. Sana bir Türk seyahat acentesi sayfasının metni verilecek.
Sayfadaki HER satın alınabilir umre turu paketini çıkar. Blog yazıları, genel bilgiler, hac turları ve
Kudüs-only turlar tur değildir. Sayfada yazmayan hiçbir bilgiyi uydurma: bilinmeyen metin alanları "",
bilinmeyen sayılar 0 olsun. Fiyatlar kişi başıdır; oda tipi 2/3/4 kişilik oda fiyatlarını ayrı alanlara yaz.
Tarihleri YYYY-AA-GG biçiminde yaz."""

_STR = {"type": "string"}
_NUM = {"type": "number"}
_INT = {"type": "integer"}
SCHEMA = {
    "type": "object",
    "properties": {
        "tours": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": _STR, "start_date": _STR, "end_date": _STR, "days": _INT,
                    "currency": {"type": "string", "enum": ["USD", "EUR", "TRY", "SAR", ""]},
                    "price_double": _NUM, "price_triple": _NUM, "price_quad": _NUM, "price_unspecified": _NUM,
                    "departure_city": _STR, "airline": _STR, "direct_flight": {"type": "string", "enum": ["evet", "hayir", ""]},
                    "mecca_hotel": _STR, "mecca_distance_m": _NUM, "mecca_nights": _INT,
                    "medina_hotel": _STR, "medina_distance_m": _NUM, "medina_nights": _INT,
                    "meal_plan": _STR,
                    "included": {"type": "array", "items": _STR},
                    "excluded": {"type": "array", "items": _STR},
                },
                "required": [
                    "title", "start_date", "end_date", "days", "currency", "price_double", "price_triple",
                    "price_quad", "price_unspecified", "departure_city", "airline", "direct_flight",
                    "mecca_hotel", "mecca_distance_m", "mecca_nights", "medina_hotel", "medina_distance_m",
                    "medina_nights", "meal_plan", "included", "excluded",
                ],
                "additionalProperties": False,
            },
        }
    },
    "required": ["tours"],
    "additionalProperties": False,
}


def available() -> bool:
    if LLM_ENABLED == "off" or not os.environ.get("ANTHROPIC_API_KEY"):
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def extract_llm(page_text: str, *, source_id: str, agency: str, url: str) -> list[Tour]:
    import anthropic

    if len(page_text) > MAX_CHARS:
        log.warning("LLM: sayfa metni %d karakter, ilk %d karakter gönderiliyor: %s", len(page_text), MAX_CHARS, url)
        page_text = page_text[:MAX_CHARS]
    client = anthropic.Anthropic()
    try:
        resp = client.beta.messages.create(
            model=LLM_MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            system=SYSTEM,
            messages=[{"role": "user", "content": f"Sayfa adresi: {url}\n\n<sayfa>\n{page_text}\n</sayfa>"}],
        )
    except anthropic.RateLimitError as e:
        log.warning("LLM hız sınırı: %s", e)
        return []
    except anthropic.APIStatusError as e:
        log.warning("LLM API hatası %s: %s", e.status_code, e.message)
        return []
    except anthropic.APIConnectionError as e:
        log.warning("LLM bağlantı hatası: %s", e)
        return []

    if resp.stop_reason == "refusal":
        log.warning("LLM isteği reddetti: %s", url)
        return []
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        log.warning("LLM geçersiz JSON döndü (stop_reason=%s): %s", resp.stop_reason, url)
        return []

    tours = []
    for it in data.get("tours", []):
        tours.extend(_to_tour(it, source_id=source_id, agency=agency, url=url))
    return tours


def _to_tour(it: dict, *, source_id: str, agency: str, url: str) -> list[Tour]:
    cur = it.get("currency") or "USD"
    lines = [it.get("title", ""), f"{it.get('start_date', '')} - {it.get('end_date', '')}"]
    if it.get("days"):
        lines.append(f"{it['days']} gün")
    for room, key in ((2, "price_double"), (3, "price_triple"), (4, "price_quad")):
        if it.get(key):
            lines.append(f"{room} kişilik oda: {it[key]:.0f} {cur}")
    if not any(it.get(k) for k in ("price_double", "price_triple", "price_quad")) and it.get("price_unspecified"):
        lines.append(f"Kişi başı {it['price_unspecified']:.0f} {cur}")
    t = build_tour("\n".join(lines), source_id=source_id, agency=agency, url=url, title=it.get("title"), extractor="yapay zeka")
    if not t:
        return []
    t.departure_city = it.get("departure_city") or t.departure_city
    if it.get("airline"):
        al = tu.find_airlines(tu.fold(it["airline"]))
        t.airline = al[0] if al else it["airline"]
    t.direct_flight = {"evet": True, "hayir": False}.get(it.get("direct_flight", ""), None)
    for h, prefix in ((t.mecca_hotel, "mecca"), (t.medina_hotel, "medina")):
        h.name = it.get(f"{prefix}_hotel") or None
        if it.get(f"{prefix}_distance_m"):
            h.distance_m, h.distance_source = float(it[f"{prefix}_distance_m"]), "site"
    t.mecca_nights = it.get("mecca_nights") or None
    t.medina_nights = it.get("medina_nights") or None
    t.meal_plan = it.get("meal_plan") or t.meal_plan
    t.included = it.get("included") or []
    t.excluded = it.get("excluded") or []
    t.features = sorted(set(t.features) | tu.find_features(tu.fold("\n".join(t.included))))
    return [t]
