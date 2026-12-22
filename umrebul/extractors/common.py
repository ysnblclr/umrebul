"""Bir tur metin bloğundan (kart, tablo satırı, PDF satırı) normalize Tour üretir."""
from __future__ import annotations

import re

from .. import textutil as tu
from ..hotels import match_area, match_hotels
from ..models import Hotel, Tour

HOTEL_WORDS = re.compile(
    r"\b(hotel|otel|suites?|towers?|inn|resort|palace|rotana|hilton|movenpick|pullman|swiss|"
    r"marriott|hyatt|sheraton|elaf|maden|makarem|saja|meridien|millennium|anjum|dar al|"
    r"zamzam|safwah|ghufran|taibah|shaza|aqeeq|oberoi|crowne|rawha|maysan|hibatullah|mercure|"
    r"infinity|poinciana|snood|reea|batoul|lamar|kiswa|waqf|nozol|jawharat|bakkah|emaar|al ?eiman)\b"
)
HOTEL_STOP = re.compile(
    r"^(?:mekke|medine)?\s*otel(?:ler|leri|i)?\s*:?\s*$|otellerimiz|otel secenek|tum oteller|oteller$|program|yildiz|ayarinda|yemekli"
)


def _slice(orig: str, a: int, b: int) -> str:
    return tu.clean_ws(orig[a:b])


def _explicit_hotel(orig: str, folded: str, city: str) -> str | None:
    m = re.search(city + r"\s*otel(?:i|leri)?\s*[:|]\s*([^|\n]{3,90})", folded)
    if not m:
        m = re.search(r"\b" + city + r"\s*:\s*([^,|\n]{3,60}?(?:hotel|otel|suites|tower|vb\.?)[^,|\n]{0,20})", folded)
    if not m:
        return None
    name = _slice(orig, m.start(1), m.end(1))
    name = re.split(r"\s+-\s+\d|\s*\|\|\|", name)[0]
    name = re.sub(r"\s*\(.*$", "", name).strip(" -:,")
    if len(name) < 3 or re.fullmatch(r"(?i)[\d\s/kmt.-]+", name):
        return None
    return name[:80]


def _hotel_lines(orig: str) -> list[str]:
    out = []
    for line in orig.split("\n"):
        line = tu.clean_ws(line)
        f = tu.fold(line)
        if 4 <= len(line) <= 60 and HOTEL_WORDS.search(f) and not HOTEL_STOP.search(f) \
                and not re.search(r"mesafe|yurume|uzak|kabe'?ye|harem'?e|gece\)|kisi|fiyat|\d{2}\.\d{2}", f):
            name = re.sub(r"\s*(?:vb\.?|v\.b\.?|benzeri)$", "", line, flags=re.I).strip()
            if name and name not in out:
                out.append(name)
    return out


def build_tour(
    text: str,
    *,
    source_id: str,
    agency: str,
    url: str,
    title: str | None = None,
    detail_url: str | None = None,
    extractor: str = "kart",
    context: str = "",
) -> Tour | None:
    """`text` tur bloğu (satır sonları korunmuş). `context` başlık gibi tur dışı ama ilgili metin."""
    orig = text
    folded = tu.fold(orig)
    ctx_folded = tu.fold(context)

    prices, currency, _ = tu.extract_room_prices(folded)
    if not prices:
        return None

    days, nights = tu.parse_duration(folded)
    if days is None and ctx_folded:
        days, nights = tu.parse_duration(ctx_folded)
    start, end = tu.tour_dates(folded)
    if start and end and (end - start).days >= 3:
        days = (end - start).days + 1
        nights = days - 1
    t_days, _ = tu.parse_duration(tu.fold(title or _guess_title(orig) or ""))
    if t_days and days and abs(t_days - days) > 2:  # "8 Günlük" yazan turda tarih çifti başka bir şeye ait
        days, nights = t_days, t_days - 1
        end = tu.add_days(start, days - 1) if start else end
    if end is None and start and days:
        end = tu.add_days(start, days - 1)

    # Minimum sinyal: fiyat + (süre veya tarih)
    if days is None and start is None:
        return None
    # Umre turu mu? Karışık katalog sayfalarındaki kültür/yurt dışı turlarını ele
    if not UMRE_WORDS.search(folded + "\n" + ctx_folded + "\n" + tu.fold(title or "") + "\n" + tu.fold(url)):
        return None

    title = _better_title(tu.clean_ws(title or "") or _guess_title(orig), days)
    letters = [c for c in title if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.7:
        title = tu.tr_title(title)

    mecca_n, medina_n = tu.city_nights(folded + "\n" + ctx_folded)
    if nights:
        if mecca_n and not medina_n and nights > mecca_n:
            medina_n = nights - mecca_n
        elif medina_n and not mecca_n and nights > medina_n:
            mecca_n = nights - medina_n

    route = tu.route_info(folded)
    airlines = tu.find_airlines(folded)
    direct = tu.direct_flight(folded)
    if direct is None:
        direct = route.get("direct")

    mecca, medina = _hotels(orig, folded, ctx_folded)

    all_f = folded + "\n" + ctx_folded
    features = tu.find_features(all_f)
    meal = tu.meal_plan(all_f)
    if meal and meal != "Yemeksiz":
        features.add("yemek")
    if airlines:
        features.add("ucak")

    tour = Tour(
        source_id=source_id,
        agency=agency,
        title=title[:120],
        url=url,
        detail_url=detail_url,
        start_date=start,
        end_date=end,
        days=days,
        nights=nights,
        mecca_nights=mecca_n,
        medina_nights=medina_n,
        prices=prices,
        currency=currency,
        departure_city=route.get("departure_city") or tu.find_departure_city(folded),
        first_city=tu.first_city(folded) or route.get("first_city"),
        airline=" / ".join(airlines[:2]) if airlines else None,
        direct_flight=direct,
        mecca_hotel=mecca,
        medina_hotel=medina,
        meal_plan=meal,
        features=sorted(features),
        tags=tu.find_tags(tu.fold(title) + "\n" + folded + "\n" + ctx_folded),
        extractor=extractor,
        raw_snippet=tu.clean_ws(orig)[:600],
    )
    return tour


UMRE_WORDS = re.compile(r"umre|umrah|mekke|medine|makkah|madinah|mecca|kabe|harem|haram|mescid|ravza|hicaz")
RX_CODE_TITLE = re.compile(r"^[a-z]{1,4}[\s-]?\d{2,7}[a-z0-9-]*$", re.I)


def _better_title(title: str | None, days: int | None) -> str:
    """Kod ("Ak004") ya da yalnızca tarih ("20 Ekim 2026") olan başlıkları anlamlı hale getirir."""
    base = f"{days} Günlük Umre Turu" if days else "Umre Turu"
    if not title:
        return base
    # "EKİM UMRETürkiyenin her şehrinden..." gibi bitişmiş metni ayır ve kısalt
    title = re.sub(r"([a-zçğıöşü]{3})([A-ZÇĞİÖŞÜ][a-zçğıöşü]{3,})", lambda m: m.group(1) + ". " + m.group(2), title)
    title = re.sub(r"([A-ZÇĞİÖŞÜ]{3,})([A-ZÇĞİÖŞÜ][a-zçğıöşü])", lambda m: m.group(1) + ". " + m.group(2), title)
    if len(title) > 80:
        title = re.split(r"(?<=[.!?])\s", title)[0][:80].rstrip(" ,.")
    f = tu.fold(title)
    if RX_CODE_TITLE.match(title.strip()):
        return f"{base} ({title.strip()})"
    leftover = re.sub(r"\d+|[.,/-]|\s|" + "|".join(tu.MONTHS), "", f)
    if tu.find_dates(f) and len(leftover) <= 2:
        return f"{base}, {title.strip()}"
    return title


def _guess_title(orig: str) -> str | None:
    for line in orig.split("\n"):
        line = tu.clean_ws(line)
        f = tu.fold(line)
        if 8 <= len(line) <= 90 and "umre" in f and not tu.find_prices(f):
            return line
    return None


def _same_hotel(a: str, b: str) -> bool:
    wa, wb = tu.fold(a).split()[:2], tu.fold(b).split()[:2]
    return bool(wa) and wa == wb


def _hotels(orig: str, folded: str, ctx_folded: str) -> tuple[Hotel, Hotel]:
    mecca, medina = Hotel(), Hotel()
    # 1) açık etiket: "Mekke Oteli: X"
    mecca.name = _explicit_hotel(orig, folded, "mekke")
    medina.name = _explicit_hotel(orig, folded, "medine")
    # 2) katalog
    cat = match_hotels(folded)
    cat_mecca = next((h for h in cat if h["city"] == "mekke"), None)
    cat_medina = next((h for h in cat if h["city"] == "medine"), None)
    if not mecca.name and cat_mecca:
        mecca.name = cat_mecca["name"]
    if not medina.name and cat_medina:
        medina.name = cat_medina["name"]
    # 3) "otel" kelimesi geçen kısa satırlar: sırayla Mekke, Medine
    if not mecca.name or not medina.name:
        chosen = [n for n in (mecca.name, medina.name) if n]
        lines = [l for l in _hotel_lines(orig) if not any(_same_hotel(l, c) for c in chosen)]
        if not mecca.name and lines:
            mecca.name = lines.pop(0)
        if not medina.name and lines:
            medina.name = lines.pop(0)

    # yıldız: ilk bulunan Mekke, ikinci Medine
    stars = tu.find_stars(folded)
    if stars:
        mecca.stars = stars[0]
        medina.stars = stars[1] if len(stars) > 1 else None

    # mesafe: önce sitedeki ifade
    # Şehri açıkça anan ifadeler önce ("Mekke Otelleri | Şişe 3/5 km"), genel ibareler sonra ("2/4 km mesafeli")
    for d in sorted(tu.find_distances(folded), key=lambda h: (not h.explicit, h.pos)):
        target = medina if d.city == "medine" else mecca
        if target.distance_m is None:
            target.distance_m = round(d.meters)
            target.distance_source = "site"

    # katalog/bölge ile tamamla
    for h, city, cat_hit in ((mecca, "mekke", cat_mecca), (medina, "medine", cat_medina)):
        if cat_hit and h.name == cat_hit["name"]:
            h.stars = h.stars or cat_hit["stars"]
            if h.distance_m is None:
                h.distance_m, h.distance_source = cat_hit["distance_m"], "katalog"
        if h.distance_m is None:
            area = match_area(folded + "\n" + ctx_folded, city)
            if area:
                h.area, h.distance_m, h.distance_source = area[0], area[1], "bölge tahmini"
        elif h.area is None:
            area = match_area(folded, city)
            if area:
                h.area = area[0]
    return mecca, medina
