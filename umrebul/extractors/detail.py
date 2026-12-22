"""Tur detay sayfasından şartlar: dahil / hariç hizmetler, ödeme, iptal, evrak."""
from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup

from .. import textutil as tu
from ..hotels import match_hotels
from ..models import Tour
from .html import block_text, strip_noise

SECTION_RX = [
    ("haric", re.compile(r"dahil (?:olmayan|degil)|haric (?:olan|hizmet)|^haric|fiyata dahil olmayan|ucrete dahil olmayan|ekstra")),
    ("dahil", re.compile(r"dahil (?:olan|hizmet|olanlar)|fiyata dahil|ucrete dahil|pakete dahil|fiyatimiza dahil|neler dahil|tur kapsami|hizmetlerimiz")),
    ("evrak", re.compile(r"gerekli (?:evrak|belge)|istenen (?:evrak|belge)|evraklar|belgeler")),
    ("odeme", re.compile(r"odeme (?:sekli|kosul|plan|bilgi)|kapora|on odeme|taksit")),
    ("iptal", re.compile(r"iptal|iade (?:kosul|sart)|cayma")),
    ("program", re.compile(r"tur programi|gunluk program|program detay|gun gun")),
    ("not", re.compile(r"onemli not|notlar|dikkat|bilgilendirme")),
]


RX_NEXT_CHUNK = re.compile(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', re.S)
RX_EMBED_LIST = re.compile(
    r'"(included|includes|inclusions|includedServices|excluded|excludes|exclusions|notIncluded|excludedServices)"\s*:\s*(\[[^\[\]]*\])'
)
ICON_WORD = re.compile(r"^[a-z_]{3,24}$")  # Material ikon adları: check, close, check_circle …


def embedded_payload(html: str) -> str:
    """JS ile çizilen sayfalarda (Next.js vb.) HTML'e gömülü veri yükü."""
    chunks = []
    for c in RX_NEXT_CHUNK.findall(html):
        try:
            chunks.append(json.loads('"' + c + '"'))
        except json.JSONDecodeError:
            continue
    # Parçalar bir metnin ortasından bölünebilir: araya ayırıcı KOYMADAN birleştirilmeli
    payload = "".join(chunks)
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if m:
        payload += "\n" + m.group(1)
    return payload


def embedded_lists(html: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for key, arr in RX_EMBED_LIST.findall(embedded_payload(html)):
        try:
            items = [tu.clean_ws(x) for x in json.loads(arr) if isinstance(x, str) and x.strip()]
        except json.JSONDecodeError:
            continue
        target = "haric" if key.lower().startswith(("excl", "notinc")) else "dahil"
        if items and target not in out:
            out[target] = items[:25]
    return out


def parse_detail(html: str) -> dict:
    embedded = embedded_lists(html)
    soup = BeautifulSoup(html, "lxml")
    strip_noise(soup)
    main = soup.find("main") or soup.find("article") or soup.body or soup
    text = block_text(main)
    sections: dict[str, list[str]] = {}
    current = None
    for line in text.split("\n"):
        f = tu.fold(line)
        # Başlık: kısa, cümle gibi bitmeyen, az kelimeli satır ("...kapora iade edilmez." başlık değildir)
        if len(line) <= 50 and not line.rstrip().endswith((".", "!", "?")) and len(line.split()) <= 7:
            hit = next((name for name, rx in SECTION_RX if rx.search(f)), None)
            if hit and hit != current:  # aynı bölümü yineleyen satır bir maddedir
                current = hit
                rest = re.split(r":", line, maxsplit=1)
                if len(rest) == 2 and len(rest[1].strip()) > 3:
                    sections.setdefault(current, []).append(rest[1].strip())
                continue
        if current is None:
            continue
        if len(line) > 350 or tu.find_prices(f) and current in ("dahil", "haric"):
            if len(line) > 350:
                current = None
            continue
        items = sections.setdefault(current, [])
        item = line.strip("•-–*· ✓✔✗✘")
        if len(items) < 25 and item not in items and not ICON_WORD.match(item):
            items.append(item)
    for key, items in embedded.items():  # gömülü veri daha güvenilir
        sections[key] = items
    if embedded:
        text += "\n" + "\n".join(embedded.get("dahil", []))
    return {"sections": sections, "text": text}


def enrich(tour: Tour, detail: dict) -> None:
    """Detay sayfası bilgisiyle eksik alanları doldurur. Var olan değeri ezmez."""
    sec = detail["sections"]
    dahil = [s for s in sec.get("dahil", []) if 2 < len(s) < 250][:20]
    haric = [s for s in sec.get("haric", []) if 2 < len(s) < 250][:20]
    if dahil and not tour.included:
        tour.included = dahil
    if haric and not tour.excluded:
        tour.excluded = haric
    for key in ("odeme", "iptal", "evrak", "not"):
        if sec.get(key) and key not in tour.conditions:
            tour.conditions[key] = [s[:300] for s in sec[key][:8]]

    folded = tu.fold(detail["text"][:20000])
    if tour.meal_plan is None:
        tour.meal_plan = tu.meal_plan(tu.fold("\n".join(tour.included))) or tu.meal_plan(folded)
    if tour.airline is None:
        al = tu.find_airlines(folded)
        tour.airline = al[0] if len(al) == 1 else None
    if tour.direct_flight is None:
        tour.direct_flight = tu.direct_flight(folded)
    if tour.departure_city is None:
        tour.departure_city = tu.find_departure_city(folded)
    cat = match_hotels(folded)
    for h, city in ((tour.mecca_hotel, "mekke"), (tour.medina_hotel, "medine")):
        if h.name is None:
            hit = next((c for c in cat if c["city"] == city), None)
            if hit:
                h.name, h.stars = hit["name"], h.stars or hit["stars"]
                if h.distance_m is None:
                    h.distance_m, h.distance_source = hit["distance_m"], "katalog"
    if tour.mecca_hotel.distance_m is None or tour.medina_hotel.distance_m is None:
        for d in tu.find_distances(folded):
            h = tour.medina_hotel if d.city == "medine" else tour.mecca_hotel
            if h.distance_m is None:
                h.distance_m, h.distance_source = round(d.meters), "site"
