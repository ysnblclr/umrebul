"""HTML sayfalarından tur çıkarımı: tablo çıkarıcı + genel kart çıkarıcı."""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, NavigableString, Tag

from .. import textutil as tu
from ..models import Tour
from .common import build_tour

BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt", "fieldset", "figcaption",
    "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav",
    "ol", "p", "pre", "section", "table", "tbody", "thead", "tfoot", "tr", "ul", "button",
}
CELL_TAGS = {"td", "th"}
ALWAYS_NOISE = ["script", "style", "noscript", "svg", "iframe", "template"]
MAYBE_NOISE = [
    "nav", "header", "footer", "aside", "[role=navigation]", "[class*=menu]", "[id*=menu]", "[class*=cookie]",
    "[class*=breadcrumb]", "[class*=whatsapp]", "[class*=footer]", "[class*=popup]", "[class*=modal]",
]


def soup_of(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def strip_noise(soup: BeautifulSoup) -> None:
    for sel in ALWAYS_NOISE:
        for el in soup.select(sel):
            el.decompose()
    for sel in MAYBE_NOISE:
        for el in soup.select(sel):
            if el.decomposed:
                continue
            # fiyat içeren bölümlere dokunma (kart başlığı <header> olabilir)
            if tu.find_prices(tu.fold(el.get_text(" ", strip=True))):
                continue
            el.decompose()


def block_text(el: Tag | NavigableString) -> str:
    """Blok öğeleri satır sonu, hücreleri ' | ' ile ayırarak metin üretir."""
    parts: list[str] = []

    def walk(node):
        if isinstance(node, NavigableString):
            if node.__class__.__name__ in ("Comment", "Doctype", "Declaration", "ProcessingInstruction"):
                return
            parts.append(str(node))
            return
        if not isinstance(node, Tag):
            return
        name = node.name
        if name in BLOCK_TAGS:
            parts.append("\n")
        elif name in CELL_TAGS:
            parts.append(" | ")
        for c in node.children:
            walk(c)
        if name in BLOCK_TAGS:
            parts.append("\n")

    walk(el)
    text = "".join(parts)
    lines = [tu.clean_ws(l) for l in text.split("\n")]
    out, blank = [], 0
    for l in lines:
        if l.strip(" |"):
            out.append(l.strip(" |").strip())
            blank = 0
        else:
            blank += 1
    return "\n".join(out)


# ------------------------------------------------------------------ tablolar

RX_EXTRA_FEE = re.compile(r"\+\s?(\d{2,4})\s?(usd|\$|eur|€|tl)\s+([a-zçğıöşü ]{3,30})", re.I)


def extract_tables(soup: BeautifulSoup, *, source_id: str, agency: str, url: str, context: str = "") -> list[Tour]:
    tours: list[Tour] = []
    package_no = 0
    for table in list(soup.find_all("table")):
        rows = table.find_all("tr")
        colmap: dict[int, int] = {}
        context_lines: list[str] = []
        found_any = False
        for tr in rows:
            cells = tr.find_all(["td", "th"])
            texts = [tu.clean_ws(c.get_text(" ", strip=True)) for c in cells]
            folded = [tu.fold(t) for t in texts]
            labels = {}
            for i, f in enumerate(folded):
                rl = tu.find_room_labels(f)
                if rl and not tu.find_prices(f):
                    labels[i] = rl[0][1]
            # Başlık satırı: oda tipi yazan, fiyat içermeyen hücreler (tek sütunlu tablolar da olabilir)
            if labels and not any(tu.find_prices(f) for f in folded):
                colmap = labels
                continue
            price_cells = {i: tu.find_prices(f) for i, f in enumerate(folded)}
            if colmap and any(price_cells.get(i) for i in colmap):
                if not found_any:
                    package_no += 1
                found_any = True
                lines = list(context_lines)
                lines.append(" ".join(t for i, t in enumerate(texts) if i not in colmap))
                for i, room in colmap.items():
                    if i < len(texts) and price_cells.get(i):
                        lines.append(f"{room} kişilik oda kişi başı: {texts[i]}")
                heading = _heading_before(table)
                program = _program_line(context_lines)
                title = _table_title(program or heading, texts, colmap)
                if not program:  # aynı başlıklı birden çok tablo: paket numarasıyla ayır
                    title = f"{title} (Paket {package_no})"
                t = build_tour(
                    "\n".join(lines), source_id=source_id, agency=agency, url=url,
                    title=title, extractor="tablo",
                    detail_url=_link_in(table, url), context=(heading or "") + "\n" + context,
                )
                if t:
                    fee = RX_EXTRA_FEE.search(" ".join(texts))
                    if fee:
                        t.excluded.append(f"{tu.tr_title(fee.group(3).strip()).capitalize()}: {fee.group(1)} {fee.group(2).upper()} (fiyata ek)")
                    tours.append(t)
            elif not colmap or not any(price_cells.values()):
                context_lines.append(" | ".join(t for t in texts if t))
        if found_any:
            table.decompose()  # kart çıkarıcısı tekrar işlemesin
    return tours


def _heading_before(el: Tag) -> str | None:
    h = el.find_previous(["h1", "h2", "h3", "h4", "h5"])
    return tu.clean_ws(h.get_text(" ", strip=True)) if h else None


def _program_line(lines: list[str]) -> str | None:
    """'1. PROGRAM : SERVİSLİ OTEL: 2/4 km Mesafeli (3 ⭐ AYARINDA)' → 'Servisli Otel: 2/4 Km Mesafeli'"""
    for line in lines:
        m = re.search(r"program\w*\s*:?\s*(.+)", tu.fold(line))
        if m:
            raw = line[m.start(1):]
            raw = re.split(r"\(|⭐|\|", raw)[0].strip(" :-")
            if 4 <= len(raw) <= 70:
                return tu.tr_title(raw)
    return None


def _table_title(heading: str | None, texts: list[str], colmap: dict[int, int]) -> str:
    row_label = " ".join(t for i, t in enumerate(texts) if i not in colmap).strip()
    base = heading or "Umre Turu"
    return f"{base}, {row_label}" if row_label and len(row_label) < 40 else base


# ------------------------------------------------------------------ kartlar

def _anchor_elements(root: Tag) -> list[tuple[Tag, tuple[int, str]]]:
    """Fiyat içeren en küçük öğeler ve (oda tipi, para birimi) anahtarları."""
    seen: set[int] = set()
    anchors = []
    for s in root.find_all(string=re.compile(r"\d{3}")):
        el = s.parent
        for _ in range(3):
            if el is None or not isinstance(el, Tag):
                break
            txt = el.get_text(" ", strip=True)
            if len(txt) > 160:
                break
            f = tu.fold(txt)
            prices = tu.find_prices(f)
            if prices:
                if id(el) not in seen:
                    seen.add(id(el))
                    room = _room_for(el, prices[-1])
                    anchors.append((el, (room, prices[-1].currency)))
                break
            el = el.parent
    # iç içe çapaları ayıkla (dıştakini tut)
    ids = {id(a) for a, _ in anchors}
    return [(a, k) for a, k in anchors if not any(id(p) in ids for p in a.parents)]


def _room_for(el: Tag, price: tu.PriceHit) -> int:
    probe = el
    for _ in range(3):
        f = tu.fold(probe.get_text(" ", strip=True))
        rooms, _, _ = tu.extract_room_prices(f)
        for room, amount in rooms.items():
            if amount == price.amount and room:
                return room
        if probe.parent is None or len(f) > 400:
            break
        probe = probe.parent
    return 0


def extract_cards(soup: BeautifulSoup, *, source_id: str, agency: str, url: str, context: str = "") -> list[Tour]:
    root = soup.body or soup
    anchors = _anchor_elements(root)
    if not anchors:
        return []
    keys_by_el: dict[int, list[tuple[int, str]]] = {}
    for el, key in anchors:
        keys_by_el.setdefault(id(el), []).append(key)
        for p in el.parents:
            keys_by_el.setdefault(id(p), []).append(key)

    cards: dict[int, Tag] = {}
    for el, _ in anchors:
        cur = el
        while cur.parent is not None and cur.parent.name not in ("body", "html", "[document]"):
            keys = keys_by_el.get(id(cur.parent), [])
            if len(keys) != len(set(keys)):
                break  # üst öğe başka bir turun fiyatını da içeriyor
            cur = cur.parent
        cards[id(cur)] = cur

    tours: list[Tour] = []
    for card in cards.values():
        text = block_text(card)
        if len(text) > 7000 or _looks_like_prose(text):
            continue
        t = build_tour(
            text, source_id=source_id, agency=agency, url=url,
            title=_card_title(card), detail_url=_link_in(card, url), extractor="kart", context=context,
        )
        if t:
            tours.append(t)
    return tours


def _looks_like_prose(text: str) -> bool:
    lines = text.split("\n")
    long_lines = [l for l in lines if len(l) > 220]
    return len(text) > 2500 and len(long_lines) >= 3


def _card_title(card: Tag) -> str | None:
    for sel in ["h1", "h2", "h3", "h4", "h5", "[class*=title]", "[class*=baslik]", "[class*=name]", "strong", "b"]:
        el = card.select_one(sel)
        if el:
            t = tu.clean_ws(el.get_text(" ", strip=True))
            if 5 <= len(t) <= 120 and not tu.find_prices(tu.fold(t)):
                return t
    return None


DETAIL_WORDS = re.compile(r"incele|detay|tur icerigi|program|bilgi al|devami|goruntule|hemen|rezervasyon")


def _link_in(el: Tag, base: str) -> str | None:
    host = urlsplit(base).netloc
    best = None
    candidates = list(el.find_all("a", href=True))
    if el.name == "a" and el.get("href"):
        candidates.insert(0, el)
    for p in el.parents:  # tüm kart tek <a> içinde olabilir
        if isinstance(p, Tag) and p.name == "a" and p.get("href"):
            candidates.insert(0, p)
            break
    for a in candidates:
        href = a["href"].strip()
        if href.startswith(("#", "tel:", "mailto:", "javascript:")) or "wa.me" in href or "whatsapp" in href:
            continue
        full = urljoin(base, href)
        if urlsplit(full).netloc != host or full.split("#")[0] == base.split("#")[0]:
            continue
        label = tu.fold(a.get_text(" ", strip=True))
        if DETAIL_WORDS.search(label) or "umre" in full.lower():
            return full
        best = best or full
    return best


# ------------------------------------------------------------------ sayfa düzeyi

def page_links(soup: BeautifulSoup, base: str, keywords: list[str], exclude: list[str]) -> list[str]:
    host = urlsplit(base).netloc
    out = []
    for a in soup.find_all("a", href=True):
        full = urljoin(base, a["href"].strip()).split("#")[0]
        if urlsplit(full).netloc != host:
            continue
        low = full.lower()
        if any(k in low for k in keywords) and not any(x in low for x in exclude):
            if full not in out:
                out.append(full)
    return out


def page_meta(soup: BeautifulSoup) -> dict:
    """JSON-LD'den acente puanı ve TÜRSAB no."""
    import json

    meta: dict = {}
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(s.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for it in items:
            if not isinstance(it, dict):
                continue
            ar = it.get("aggregateRating")
            if isinstance(ar, dict) and ar.get("ratingValue"):
                try:
                    meta["rating"] = float(ar["ratingValue"])
                    meta["rating_count"] = int(ar.get("reviewCount") or ar.get("ratingCount") or 0)
                except (TypeError, ValueError):
                    pass
            ident = it.get("identifier")
            if isinstance(ident, dict) and "tursab" in tu.fold(str(ident.get("name", ""))):
                meta["tursab_no"] = str(ident.get("value"))
    if "tursab_no" not in meta:
        no = tu.find_tursab_no(tu.fold(soup.get_text(" ", strip=True)))
        if no:
            meta["tursab_no"] = no
    return meta
