"""Türkçe tur metinlerinden alan ayrıştırma yardımcıları.

Tüm eşleştirmeler `fold()` ile ASCII küçük harfe indirilmiş metin üzerinde yapılır.
`fold()` karakter sayısını korur, böylece konumlar orijinal metinle uyumlu kalır.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

_FOLD = str.maketrans({
    "ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u",
    "Ç": "c", "Ğ": "g", "I": "i", "İ": "i", "Ö": "o", "Ş": "s", "Ü": "u",
    "â": "a", "Â": "a", "î": "i", "Î": "i", "û": "u", "Û": "u", "é": "e", "ô": "o",
    "’": "'", "‘": "'", "´": "'", "`": "'", "–": "-", "—": "-", " ": " ",
})


def fold(s: str) -> str:
    """Türkçe duyarlı, uzunluk koruyan ASCII küçük harf dönüşümü."""
    out = s.translate(_FOLD)
    # str.lower() bazı karakterlerde uzunluk değiştirebilir; karakter karakter uygula
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in out)


def clean_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


ACRONYMS = {"VIP", "THY", "USD", "EUR", "SAR", "TL", "TRY", "AJET", "KDV", "SSS", "PDF", "TÜRSAB", "TURSAB", "IST", "SAW", "ESB", "JED", "MED"}


def tr_lower(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


def tr_title(s: str) -> str:
    """Tamamı büyük harfli kelimeleri Türkçe kurallarla 'Başlık' biçimine çevirir."""
    def word(w: str) -> str:
        if not w.isupper() or len(w) <= 2 or w.strip(".,;:()") in ACRONYMS:
            return w
        # Türkçeye özgü harf (Ç Ş Ğ Ö Ü İ) içeren kelime Türkçe klavyeyle yazılmıştır: 'I' → 'ı' (ÇIKIŞLI → Çıkışlı).
        # İçermiyorsa 'I' büyük olasılıkla ASCII 'i'dir (EKIM → Ekim).
        low = tr_lower(w) if re.search(r"[ÇŞĞÖÜİ]", w) else w.lower()
        first = low[0].replace("i", "İ") if low[0] == "i" else low[0].upper()
        return first + low[1:]
    s = re.sub(r"(\d)([A-Za-zÇĞİÖŞÜçğıöşü]{3,})", r"\1 \2", clean_ws(s))  # 20GÜN → 20 GÜN
    return " ".join(word(w) for w in s.split())


# ---------------------------------------------------------------- fiyat

CURRENCY_ALIASES = {
    "$": "USD", "usd": "USD", "dolar": "USD", "us$": "USD",
    "€": "EUR", "eur": "EUR", "euro": "EUR", "avro": "EUR",
    "tl": "TRY", "₺": "TRY", "try": "TRY",
    "sar": "SAR", "riyal": "SAR",
}
_CUR = r"(\$|us\$|usd|dolar|€|eur|euro|avro|tl|₺|try|sar|riyal)"
_NUM = r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d{3,6}(?:[.,]\d{1,2})?)"
PRICE_AFTER = re.compile(_NUM + r"\s?" + _CUR + r"(?![a-z])")
PRICE_BEFORE = re.compile(r"(?<![a-z])" + _CUR + r"\s?" + _NUM)

PLAUSIBLE = {"USD": (300, 25000), "EUR": (300, 25000), "SAR": (1000, 90000), "TRY": (8000, 2500000)}


def parse_amount(raw: str) -> float | None:
    s = raw.strip()
    m = re.fullmatch(r"(\d{1,3}(?:[.,]\d{3})+)(?:[.,](\d{1,2}))?", s)
    if m:
        return float(re.sub(r"[.,]", "", m.group(1)))
    m = re.fullmatch(r"(\d{3,6})(?:[.,]\d{1,2})?", s)
    if m:
        return float(m.group(1))
    return None


@dataclass
class PriceHit:
    amount: float
    currency: str
    start: int
    end: int


def find_prices(folded: str) -> list[PriceHit]:
    hits: list[PriceHit] = []
    for rx, num_g, cur_g in ((PRICE_AFTER, 1, 2), (PRICE_BEFORE, 2, 1)):
        for m in rx.finditer(folded):
            amount = parse_amount(m.group(num_g))
            cur = CURRENCY_ALIASES.get(m.group(cur_g))
            if amount is None or cur is None:
                continue
            lo, hi = PLAUSIBLE[cur]
            if not lo <= amount <= hi:
                continue
            # "Ekim 2026 $1.450": sembol sonraki sayıya aittir, 2026 fiyat değildir
            if rx is PRICE_AFTER and m.group(cur_g) in ("$", "€", "₺") and folded[m.end():m.end() + 1].isdigit():
                continue
            if 2020 <= amount <= 2035 and re.search(r"(" + "|".join(MONTHS) + r")\.?\s*$", folded[max(0, m.start() - 12):m.start()]):
                continue
            hits.append(PriceHit(amount, cur, m.start(), m.end()))
    hits.sort(key=lambda h: h.start)
    # çakışan eşleşmeleri ayıkla
    out: list[PriceHit] = []
    for h in hits:
        if out and h.start < out[-1].end:
            continue
        out.append(h)
    return out


_ROOM_WORDS = [
    (r"\b(?:tek kisilik|single|sgl)\b", 1),
    (r"\b(?:ikili|double|dbl|cift kisilik)\b", 2),
    (r"\b(?:uclu|triple|trpl)\b", 3),
    (r"\b(?:dortlu|quad|quadruple)\b", 4),
    (r"\b(?:besli)\b", 5),
    (r"\b([1-6])\s*(?:kisilik|kisi\s?lik|'?li|'?lu|'?lik)\b", None),
]
ROOM_RX = [(re.compile(p), n) for p, n in _ROOM_WORDS]


def find_room_labels(folded: str) -> list[tuple[int, int]]:
    """(konum, oda_kisi_sayisi) listesi."""
    out = []
    for rx, n in ROOM_RX:
        for m in rx.finditer(folded):
            val = n if n is not None else int(m.group(1))
            # "4 kişilik aile" gibi yanlış pozitifleri azaltmak için "oda" kelimesine yakınlık aranmaz;
            # fiyatla eşleştirme zaten mesafe sınırlı
            out.append((m.start(), val))
    out.sort()
    return out


def extract_room_prices(folded: str) -> tuple[dict[int, float], str | None, list[PriceHit]]:
    """Metindeki fiyatları oda tiplerine göre eşleştirir.

    Döner: ({oda: tutar}, para_birimi, tüm_fiyatlar)
    """
    prices = find_prices(folded)
    if not prices:
        return {}, None, []
    # "eski → yeni" indirim gösterimi: oktan önceki fiyatı at
    filtered: list[PriceHit] = []
    for i, p in enumerate(prices):
        nxt = prices[i + 1] if i + 1 < len(prices) else None
        if nxt and re.fullmatch(r"\s*(?:->|→|=>|yerine|yerine sadece|yerine yalnizca)\s*", folded[p.end:nxt.start]):
            continue
        # üstü çizili fiyat ipucu
        filtered.append(p)
    labels = find_room_labels(folded)
    by_cur: dict[str, dict[int, float]] = {}
    unlabeled: dict[str, list[float]] = {}
    prev_end = 0
    for p in filtered:
        window_start = max(prev_end, p.start - 90)
        cand = [(pos, n) for pos, n in labels if window_start <= pos < p.start]
        # fiyatın hemen ardından gelen etiket ("1.300 4 kişilik odada")
        after = [(pos, n) for pos, n in labels if p.end <= pos <= p.end + 25]
        room = None
        if cand:
            room = cand[-1][1]
        elif after:
            room = after[0][1]
        if room:
            by_cur.setdefault(p.currency, {})
            # aynı oda tipi tekrar gelirse ilkini koru (ör. TL tablosu ikinci sırada)
            by_cur[p.currency].setdefault(room, p.amount)
        else:
            unlabeled.setdefault(p.currency, []).append(p.amount)
        prev_end = p.end
    if by_cur:
        pref = ["USD", "EUR", "SAR", "TRY"]
        cur = max(by_cur, key=lambda c: (len(by_cur[c]), -pref.index(c)))
        return by_cur[cur], cur, filtered
    # etiket yoksa: "kişi başı" tek fiyat → oda tipi bilinmiyor (0)
    pref = ["USD", "EUR", "SAR", "TRY"]
    cur = max(unlabeled, key=lambda c: (len(unlabeled[c]), -pref.index(c)))
    return {0: min(unlabeled[cur])}, cur, filtered


# ---------------------------------------------------------------- tarih

MONTHS = {
    "ocak": 1, "oca": 1, "ock": 1, "jan": 1, "january": 1, "januar": 1,
    "subat": 2, "sub": 2, "sbt": 2, "feb": 2, "february": 2,
    "mart": 3, "mar": 3, "march": 3, "marz": 3,
    "nisan": 4, "nis": 4, "apr": 4, "april": 4,
    "mayis": 5, "may": 5, "mai": 5,
    "haziran": 6, "haz": 6, "jun": 6, "june": 6, "juni": 6,
    "temmuz": 7, "tem": 7, "jul": 7, "july": 7, "juli": 7,
    "agustos": 8, "agu": 8, "ags": 8, "aug": 8, "august": 8,
    "eylul": 9, "eyl": 9, "sep": 9, "sept": 9, "september": 9,
    "ekim": 10, "eki": 10, "oct": 10, "october": 10, "okt": 10,
    "kasim": 11, "kas": 11, "nov": 11, "november": 11,
    "aralik": 12, "arlik": 12, "ara": 12, "arlk": 12, "arl": 12, "dec": 12, "december": 12, "dez": 12,
}
_MON = r"(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"
_YEAR = r"(20\d{2})"
RX_YEAR_SPAN = re.compile(r"(20(\d{2}))[-/](\d{2})(?!\d)")


def _blank_year_spans(s: str) -> str:
    """'2026-27' gibi sezon eklerini uzunluğu koruyarak siler: '2026-27' → '2026   '."""
    def rep(m):
        if int(m.group(3)) == (int(m.group(2)) + 1) % 100:
            return m.group(1) + " " * (len(m.group(0)) - 4)
        return m.group(0)
    return RX_YEAR_SPAN.sub(rep, s)

RX_NUMERIC = re.compile(r"(?<!\d)(\d{1,2})[./](\d{1,2})[./](20\d{2})(?!\d)")
RX_DAYRANGE = re.compile(r"(?<!\d)(\d{1,2})\s*[-/]\s*(\d{1,2})\s+" + _MON + r"(?:\s*/\s*" + _MON + r")?\s+" + _YEAR)
RX_TEXTUAL = re.compile(r"(?<!\d)(\d{1,2})\s+" + _MON + r"\s*,?\s+" + _YEAR)
RX_ISO = re.compile(r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)")
RX_SKIP_CTX = re.compile(r"(son basvuru|son kayit|son odeme|guncelle|yayin tarihi|tarihinden itibaren gecerli)[^0-9]{0,25}$")


def _mk(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


@dataclass
class DateHit:
    start: date
    end: date | None
    pos: int


def find_dates(folded: str) -> list[DateHit]:
    folded = _blank_year_spans(folded)
    hits: list[DateHit] = []
    taken: list[tuple[int, int]] = []

    def free(a: int, b: int) -> bool:
        return all(b <= x or a >= y for x, y in taken)

    for m in RX_SHARED_YEAR.finditer(folded):
        y = int(m.group(5))
        s = _mk(y, MONTHS[m.group(2)], int(m.group(1)))
        e = _mk(y, MONTHS[m.group(4)], int(m.group(3)))
        if s and e and e < s:
            s = _mk(y - 1, MONTHS[m.group(2)], int(m.group(1)))
        if s and e:
            hits.append(DateHit(s, None, m.start()))
            hits.append(DateHit(e, None, m.start() + len(m.group(0)) - 4))
            taken.append((m.start(), m.end()))
    for m in RX_DAYRANGE.finditer(folded):
        if not free(m.start(), m.end()):
            continue
        d1, d2 = int(m.group(1)), int(m.group(2))
        m1 = MONTHS[m.group(3)]
        m2 = MONTHS[m.group(4)] if m.group(4) else None
        y = int(m.group(5))
        s = _mk(y, m1, d1)
        if m2 is None:
            m2 = m1 if d2 >= d1 else (m1 % 12) + 1
        e = _mk(y + (1 if m2 < m1 else 0), m2, d2)
        if s:
            hits.append(DateHit(s, None, m.start()))  # gün aralığı = alternatif gidiş günleri
            taken.append((m.start(), m.end()))
    for m in RX_NUMERIC.finditer(folded):
        if not free(m.start(), m.end()):
            continue
        d = _mk(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if d:
            hits.append(DateHit(d, None, m.start()))
            taken.append((m.start(), m.end()))
    for m in RX_TEXTUAL.finditer(folded):
        if not free(m.start(), m.end()):
            continue
        d = _mk(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)))
        if d:
            hits.append(DateHit(d, None, m.start()))
            taken.append((m.start(), m.end()))
    for m in RX_ISO.finditer(folded):
        if not free(m.start(), m.end()):
            continue
        d = _mk(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d:
            hits.append(DateHit(d, None, m.start()))
    if not hits:
        # Yılsız tarih ("18 Ekim 14 Günlük"): yalnızca başka tarih yoksa, en yakın gelecekteki yıl varsayılır
        today = date.today()
        years = [int(y) for y in re.findall(r"(?<!\d)(20\d{2})(?!\d)", folded)]
        if years and max(years) < today.year:
            return []  # "Ramazan Umresi 2025" gibi geçmiş sezon: tarih uydurma
        for m in RX_DAY_MONTH.finditer(folded):
            d, mon = int(m.group(1)), MONTHS[m.group(2)]
            if years:  # metinde yıl yazıyorsa ("Ramazan Umresi 2026") o yılı kullan, tahmin etme
                cand = _mk(max(years), mon, d)
            else:
                cand = _mk(today.year, mon, d)
                if cand and cand < today - timedelta(days=60):
                    cand = _mk(today.year + 1, mon, d)
            if cand:
                hits.append(DateHit(cand, None, m.start()))
    hits.sort(key=lambda h: h.pos)
    # son başvuru vb. tarihleri ele
    return [h for h in hits if not RX_SKIP_CTX.search(folded[max(0, h.pos - 45):h.pos])]


RX_SHARED_YEAR = re.compile(r"(?<!\d)(\d{1,2})\s+" + _MON + r"\s*[-–]\s*(\d{1,2})\s+" + _MON + r"\s*,?\s+(20\d{2})")
RX_DAY_MONTH = re.compile(
    r"(?<![\d.])(\d{1,2})\s+(ocak|subat|mart|nisan|mayis|haziran|temmuz|agustos|eylul|ekim|kasim|aralik)\b(?!\s*,?\s*20\d{2})"
)


def tour_dates(folded: str) -> tuple[date | None, date | None]:
    """Gidiş ve dönüş tarihini tahmin eder."""
    hits = find_dates(folded)
    if not hits:
        return None, None
    # "A - B" biçiminde açık aralık
    for i in range(len(hits) - 1):
        a, b = hits[i], hits[i + 1]
        between = folded[a.pos:b.pos]
        if 0 < (b.start - a.start).days <= 60 and len(between) < 40 and re.search(r"[-–]|ile|/", between[-12:] + between):
            return a.start, b.start
    first = hits[0].start
    later = [h.start for h in hits[1:] if 3 <= (h.start - first).days <= 60]
    return first, (max(later) if later else None)


# ---------------------------------------------------------------- süre

RX_NIGHT_DAY = re.compile(r"(\d{1,2})\s*gece\s*[/,-]?\s*(\d{1,2})\s*gun")
RX_DAY_NIGHT = re.compile(r"(\d{1,2})\s*gun\s*[/,-]?\s*(\d{1,2})\s*gece")
RX_DAY_RANGE = re.compile(r"(?<!\d)(\d{1,2})\s*[-–]\s*(\d{1,2})\s*gun")
RX_DAYS = re.compile(r"(?<![\d.])(\d{1,2})\s*(?:gun(?:luk)?|days?)\b")
RX_WEEKS = re.compile(r"(?<!\d)(\d)\s*hafta(?:lik)?\b")
RX_NIGHTS = re.compile(r"(?<!\d)(\d{1,2})\s*gece\b(?!\s*(?:mekke|medine))")


def parse_duration(folded: str) -> tuple[int | None, int | None]:
    """(gün, gece)"""
    m = RX_NIGHT_DAY.search(folded)
    if m:
        n, d = int(m.group(1)), int(m.group(2))
        if 3 <= d <= 60:
            return d, n
    m = RX_DAY_NIGHT.search(folded)
    if m:
        d, n = int(m.group(1)), int(m.group(2))
        if 3 <= d <= 60:
            return d, n
    m = RX_DAY_RANGE.search(folded)
    if m:
        d = max(int(m.group(1)), int(m.group(2)))
        if 3 <= d <= 60:
            return d, d - 1
    for m in RX_DAYS.finditer(folded):
        d = int(m.group(1))
        if 5 <= d <= 60:
            return d, d - 1
    m = RX_WEEKS.search(folded)
    if m and 1 <= int(m.group(1)) <= 7:
        d = int(m.group(1)) * 7
        return d, d - 1
    return None, None


RX_CITY_NIGHTS = [
    re.compile(r"(?<!\d)(\d{1,2})\s*(?:gun veya\s*)?gece\s*[:\-]?\s*(mekke|medine)"),
    re.compile(r"(mekke|medine)\s*:?\s*(\d{1,2})\s*gece"),  # "-" yok: "16 Gece MEKKE - 3 Gece" yanlış eşleşmesin
    re.compile(r"(mekke|medine)[^()]{0,90}?\(\s*(\d{1,2})\s*gece\s*\)"),
]


def city_nights(folded: str) -> tuple[int | None, int | None]:
    mecca = medina = None
    for rx in RX_CITY_NIGHTS:
        for m in rx.finditer(folded):
            a, b = m.group(1), m.group(2)
            city, n = (b, int(a)) if a.isdigit() else (a, int(b))
            if not 1 <= n <= 40:
                continue
            if city == "mekke" and mecca is None:
                mecca = n
            elif city == "medine" and medina is None:
                medina = n
    return mecca, medina


# ---------------------------------------------------------------- mesafe

RX_DIST = re.compile(r"(?<![\d.,])(\d{1,4}(?:[.,]\d)?)(?:\s*[/-]\s*(\d{1,4}(?:[.,]\d)?))?\s*(km|kilometre|mt|metre|meter|m)\b\.?")
RX_WALK_MIN = re.compile(r"(?<!\d)(\d{1,2})\s*(?:dk|dakika)\.?\s*(?:yurume|yuruyus|mesafe)")
CTX_HOLY = re.compile(r"kabe|harem|haram|mescid|nebevi|mesafe|uzak|yurume|kapi|otel")


def _to_m(val: str, unit: str) -> float:
    v = float(val.replace(",", "."))
    return v * 1000 if unit.startswith("k") else v


@dataclass
class DistHit:
    meters: float
    city: str  # "mekke" | "medine"
    pos: int
    explicit: bool = False  # şehir adı ifadenin hemen yanında geçiyor (genel "2/4 km mesafeli" ibaresine üstün)


def find_distances(text_folded: str) -> list[DistHit]:
    """Kutsal mekâna mesafe ifadelerini bulur ve şehirle ilişkilendirir."""
    out: list[DistHit] = []
    for line_start, line in _lines_with_pos(text_folded):
        for m in RX_DIST.finditer(line):
            ctx = line[max(0, m.start() - 60): m.end() + 60]
            if not CTX_HOLY.search(ctx):
                continue
            a = _to_m(m.group(1), m.group(3))
            b = _to_m(m.group(2), m.group(3)) if m.group(2) else a
            meters = (a + b) / 2
            if not 10 <= meters <= 15000:
                continue
            out.append(DistHit(meters, _city_of(line, m.start(), text_folded, line_start), line_start + m.start(),
                               _names_city(line)))
        for m in RX_WALK_MIN.finditer(line):
            meters = int(m.group(1)) * 80.0
            out.append(DistHit(meters, _city_of(line, m.start(), text_folded, line_start), line_start + m.start()))
    out.sort(key=lambda h: h.pos)
    return out


def _names_city(line: str) -> bool:
    return bool(re.search(r"mekke|medine|kabe|nebevi|harem|haram|mescid", line))


def _lines_with_pos(s: str):
    pos = 0
    for line in s.split("\n"):
        yield pos, line
        pos += len(line) + 1


def _city_of(line: str, at: int, full: str, line_start: int) -> str:
    near = line[max(0, at - 80): at + 40]
    if re.search(r"nebevi|medine|merkeziye|mescid-i nebi", near):
        return "medine"
    if re.search(r"mekke|kabe|mescid-i haram|haram|harem", near):
        return "mekke"
    # satırda yoksa önceki 120 karaktere bak
    before = full[max(0, line_start + at - 160): line_start + at]
    i_mekke = max(before.rfind("mekke"), before.rfind("kabe"))
    i_medine = max(before.rfind("medine"), before.rfind("nebevi"))
    return "medine" if i_medine > i_mekke else "mekke"


# ---------------------------------------------------------------- yıldız

RX_STARS = re.compile(r"(?<!\d)([2-5])\s*(?:\*|yildiz(?:li)?|star|⭐)")
RX_STAR_EMOJI = re.compile(r"(?:⭐|★){2,5}")


def find_stars(folded: str) -> list[int]:
    out = []
    for m in RX_STARS.finditer(folded):
        out.append((m.start(), int(m.group(1))))
    for m in RX_STAR_EMOJI.finditer(folded):
        out.append((m.start(), len(m.group(0))))
    out.sort()
    return [s for _, s in out]


# ---------------------------------------------------------------- havayolu / şehir / rota

AIRLINES = [
    (r"\bturk hava yollari\b|\bthy\b|turkish airlines", "Türk Hava Yolları"),
    (r"\ba\s?jet\b|anadolu\s?jet", "AJet"),
    (r"\bpegasus\b", "Pegasus"),
    (r"\bsaudia\b|suudi (?:arabistan )?hava ?yollari|saudi arabian", "Saudia"),
    (r"\bfly\s?nas\b|\bnas air\b", "flynas"),
    (r"\bflyadeal\b", "flyadeal"),
    (r"\bsun\s?express\b", "SunExpress"),
    (r"\begypt\s?air\b|misir hava ?yollari", "EgyptAir"),
    (r"\bqatar airways\b|katar hava ?yollari", "Qatar Airways"),
    (r"\bemirates\b", "Emirates"),
    (r"\broyal jordanian\b|urdun hava ?yollari", "Royal Jordanian"),
    (r"\bfly ?dubai\b", "flydubai"),
]
AIRLINE_RX = [(re.compile(p), n) for p, n in AIRLINES]


def find_airlines(folded: str) -> list[str]:
    found = []
    for rx, name in AIRLINE_RX:
        m = rx.search(folded)
        if m:
            found.append((m.start(), name))
    found.sort()
    return [n for _, n in found]


IATA_CITY = {
    "ist": "İstanbul", "saw": "İstanbul", "esb": "Ankara", "adb": "İzmir", "kya": "Konya",
    "asr": "Kayseri", "ayt": "Antalya", "gzt": "Gaziantep", "ada": "Adana", "tzx": "Trabzon",
    "diy": "Diyarbakır", "erz": "Erzurum", "vas": "Sivas", "mlx": "Malatya", "bjv": "Bodrum",
    "sza": "Samsun", "ssx": "Samsun", "hty": "Hatay", "gnb": "Gaziantep",
    "fra": "Avrupa", "dus": "Avrupa", "cgn": "Avrupa", "muc": "Avrupa", "ber": "Avrupa",
    "ams": "Avrupa", "bru": "Avrupa", "vie": "Avrupa", "str": "Avrupa", "ham": "Avrupa",
}
CITY_WORDS = {
    "istanbul": "İstanbul", "ankara": "Ankara", "izmir": "İzmir", "konya": "Konya", "kayseri": "Kayseri",
    "antalya": "Antalya", "bursa": "Bursa", "gaziantep": "Gaziantep", "adana": "Adana",
    "trabzon": "Trabzon", "diyarbakir": "Diyarbakır", "erzurum": "Erzurum", "samsun": "Samsun",
    "malatya": "Malatya", "sivas": "Sivas", "sanliurfa": "Şanlıurfa", "van": "Van", "hatay": "Hatay",
    "almanya": "Avrupa", "avrupa": "Avrupa", "frankfurt": "Avrupa", "dusseldorf": "Avrupa",
    "koln": "Avrupa", "berlin": "Avrupa", "munih": "Avrupa", "hollanda": "Avrupa", "belcika": "Avrupa",
    "fransa": "Avrupa", "avusturya": "Avrupa",
}
RX_ROUTE = re.compile(r"\b([a-z]{3})\s*-\s*([a-z]{3})(?:\s*/\s*([a-z]{3})\s*-\s*([a-z]{3}))?\b")
HOLY_IATA = {"jed": "mekke", "med": "medine", "taif": "mekke"}


def route_info(folded: str) -> dict:
    """SAW-MED/JED-SAW gibi rota kodlarından kalkış şehri, ilk durak, aktarma."""
    info: dict = {}
    for m in RX_ROUTE.finditer(folded):
        a, b = m.group(1), m.group(2)
        if a in IATA_CITY and b in HOLY_IATA:
            info.setdefault("departure_city", IATA_CITY[a])
            info.setdefault("first_city", "Medine" if b == "med" else "Mekke")
            info.setdefault("direct", True)
        elif a in IATA_CITY and b in ("cai", "amm", "doh", "dxb", "ruh", "auh", "kwi", "bah"):
            info["direct"] = False
            info.setdefault("departure_city", IATA_CITY[a])
    return info


def find_departure_city(folded: str) -> str | None:
    m = re.search(r"([a-z]+)\s*(?:kalkisli|cikisli|hareketli)", folded)
    if m and m.group(1) in CITY_WORDS:
        return CITY_WORDS[m.group(1)]
    m = re.search(r"\b([a-z]+)\s*/\s*(?:mekke|medine|cidde)\b", folded)
    if m and m.group(1) in CITY_WORDS:
        return CITY_WORDS[m.group(1)]
    m = re.search(r"\b([a-z]+)\s*(?:->|→|-)\s*(?:mekke|medine|cidde)\b", folded)
    if m and m.group(1) in CITY_WORDS:
        return CITY_WORDS[m.group(1)]
    return None


def first_city(folded: str) -> str | None:
    m = re.search(r"(?:baslangic|ilk durak|once)\s*[:\-]?\s*(mekke|medine)", folded)
    if m:
        return m.group(1).capitalize()
    m = re.search(r"\b[a-z]+\s*/\s*(mekke|medine)\b", folded)
    if m:
        return m.group(1).capitalize()
    m = re.search(r"\b(mekke|medine)\s*(?:->|→)\s*(mekke|medine)\b", folded)
    if m:
        return m.group(1).capitalize()
    return None


def direct_flight(folded: str) -> bool | None:
    if re.search(r"aktarmasiz|direkt ucus|direk ucus|non-?stop|dogrudan ucus", folded):
        return True
    if re.search(r"aktarmali|transit ucus|baglantili ucus|aktarma ile", folded):
        return False
    return None


# ---------------------------------------------------------------- yemek / özellikler / etiketler

def meal_plan(folded: str) -> str | None:
    if re.search(r"tam pansiyon|3 ogun|uc ogun", folded):
        return "Tam pansiyon"
    if re.search(r"yarim pansiyon|kahvalti(?:si|lari)?\s*(?:\+|ve|,)\s*aksam|sabah\s*(?:\+|ve)\s*aksam|2 ogun|iki ogun", folded):
        return "Yarım pansiyon"
    if re.search(r"oda\s*(?:\+|ve)?\s*kahvalti|sabah kahvaltisi|kahvalti dahil", folded):
        return "Kahvaltı"
    if re.search(r"sadece oda|yemeksiz|room only", folded):
        return "Yemeksiz"
    return None


FEATURES = {
    "vize": r"vize",
    "ucak": r"ucak bileti|ucak|ucus|havayolu|hava yollari",
    "transfer": r"transfer|ulasim|servis|otobus|konforlu ulasim",
    "rehber": r"rehber|hoca|din gorevlisi|ilahiyatci|kafile baskani|imam",
    "ziyaret": r"ziyaret|gezi|siyer|uhud|kuba|arafat",
    "sigorta": r"sigorta",
    "zemzem": r"zemzem",
    "ihram": r"ihram",
    "hizli_tren": r"hizli tren|haremeyn tren",
    "kudus": r"kudus|mescid-i aksa",
    "hediye": r"hediye|canta|seccade|tespih",
}
FEATURE_LABELS = {
    "vize": "Vize", "ucak": "Uçak bileti", "transfer": "Transfer", "rehber": "Rehber / hoca",
    "ziyaret": "Ziyaret programı", "sigorta": "Sigorta", "zemzem": "Zemzem", "ihram": "İhram",
    "hizli_tren": "Hızlı tren", "kudus": "Kudüs", "hediye": "Hediye seti", "yemek": "Yemek",
}


def find_features(folded: str) -> set[str]:
    return {k for k, p in FEATURES.items() if re.search(p, folded)}


TAGS = [
    ("Ramazan", r"ramazan"),
    ("Şevval", r"sevval"),
    ("Sömestr", r"somestr|yariyil|ara tatil"),
    ("Kandil", r"kandil|regaip|mirac|berat"),
    ("Kudüs bağlantılı", r"kudus"),
    ("Mısır bağlantılı", r"misir"),
    ("Yürüme mesafeli", r"yurume mesafe|yakin mesafe|yurume normal"),
    ("Servisli", r"servisli"),
    ("Lüks", r"\bluks\b|\blux\b|deluks|delux|deluxe|vip"),
    ("Ekonomik", r"ekonomik"),
    ("Hızlı tren", r"hizli tren"),
    ("40 vakit Medine", r"40 vakit"),
    ("Aile", r"aile"),
]


def find_tags(folded: str) -> list[str]:
    return [name for name, p in TAGS if re.search(p, folded)]


RX_TURSAB = re.compile(r"tursab[^0-9]{0,30}?(?:belge|no|numara)[^0-9]{0,12}(\d{3,6})")


def find_tursab_no(folded: str) -> str | None:
    m = RX_TURSAB.search(folded)
    return m.group(1) if m else None


def add_days(d: date | None, n: int | None) -> date | None:
    if d is None or n is None:
        return None
    return d + timedelta(days=n)
