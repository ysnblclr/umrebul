"""Diyanet umre broşür PDF'leri.

Satır biçimi örnekleri:
  10. TUR 27.08.2026 02-04 EKİM 2026 13-15 EKİM 2026 1450 N021310D 1495 N021310C 1575 N021310B
  1.TUR 27.08.2026 23.09.2026 03.10.2026 2225 W250505C 2495 W250505B
Banka kodunun son harfi oda tipini verir: D=4, C=3, B=2, A=1 kişilik.
"""
from __future__ import annotations

import io
import re

from pypdf import PdfReader

from .. import textutil as tu
from ..models import Tour
from .common import build_tour

ROOM_BY_SUFFIX = {"D": 4, "C": 3, "B": 2, "A": 1}
RX_ROW_SPLIT = re.compile(r"(?<![\d.])(\d{1,2})\s*\.\s*TUR\b")
RX_PRICE_CODE = re.compile(r"(?<!\d)(\d{3,5})\s+([A-Z]{1,2}\d{5,7}([A-D]))\b")


def pdf_text_pages(content: bytes) -> list[str]:
    reader = PdfReader(io.BytesIO(content))
    return [(p.extract_text() or "") for p in reader.pages]


def _program_header(page: str) -> tuple[str, str]:
    """(başlık, bağlam), ör. 'Servisli Normal Konaklama 11 Günlük Umre Programı'."""
    # Program başlığı bazı broşürlerde tablonun üstünde, bazılarında sayfa metninin sonunda çıkıyor.
    flat = tu.clean_ws(page)
    m = re.search(r"((?:Servisli|Yürüme|Yakın|Yakin|Lüks|Ekonomik)[^()]{0,60}?\d{1,2}\s*Günlük[^()]{0,30}?Program\w*)", flat)
    title = tu.clean_ws(m.group(1)) if m else "Diyanet Umre Turu"
    head = flat[m.start():m.start() + 600] if m else flat[:600]
    return title, head


def extract_diyanet_pdf(content: bytes, *, source_id: str, agency: str, url: str) -> list[Tour]:
    tours: list[Tour] = []
    for page in pdf_text_pages(content):
        flat = tu.clean_ws(page)
        if "TUR" not in flat or not RX_PRICE_CODE.search(flat):
            continue
        title, header = _program_header(page)
        title_days, _ = tu.parse_duration(tu.fold(title))
        hotel_lines = []
        hm = re.search(r"Medine\s*Otel\s*:\s*(.*?)\s+Mekke\s*Otel\s*:\s*(.*?)(?:\s+TURLAR|$)", header)
        if hm:
            hotel_lines = [f"Medine Oteli: {hm.group(1)}", f"Mekke Oteli: {hm.group(2)}"]
        stay = re.search(r"\(([^()]*Medine[^()]*Mekke[^()]*)\)", header)
        stay_note = tu.clean_ws(stay.group(1)) if stay else None
        meal = "Kahvaltı + Akşam Yemeği" if re.search(r"kahvalti\s*\+\s*aksam", tu.fold(flat)) else ""
        parts = RX_ROW_SPLIT.split(flat)
        # parts: [önsöz, no, satır, no, satır, ...]
        for i in range(1, len(parts) - 1, 2):
            no, row = parts[i], parts[i + 1]
            codes = RX_PRICE_CODE.findall(row)
            if not codes:
                continue
            first_price_at = RX_PRICE_CODE.search(row).start()
            date_part = row[:first_price_at]
            # ilk tarih "son başvuru"; onu çıkar
            date_part = re.sub(r"^\s*\d{1,2}\.\d{1,2}\.20\d{2}", "", date_part, count=1)
            lines = [f"{title} {no}. Tur", f"Gidiş - Dönüş: {date_part}", *hotel_lines, meal]
            for amount, _code, suffix in codes:
                room = ROOM_BY_SUFFIX.get(suffix)
                if room:
                    lines.append(f"{room} kişilik oda kişi başı: {amount} USD")
            t = build_tour(
                "\n".join(lines), source_id=source_id, agency=agency, url=url,
                title=f"{title}, {no}. Tur", extractor="pdf:diyanet",
            )
            if not t:
                continue
            if title_days:  # gidiş günleri aralık olduğu için süreyi programdan al
                t.days, t.nights = title_days, title_days - 1
                t.end_date = tu.add_days(t.start_date, title_days - 1)
            if stay_note:
                t.conditions["konaklama"] = [stay_note]
            t.conditions["not"] = ["Gidiş günü kafileye göre birkaç gün değişebilir (broşürdeki aralık)."]
            tours.append(t)
    return tours


def diyanet_conditions(content: bytes) -> dict[str, list[str]]:
    """Broşürün son sayfasındaki başvuru şartları / dahil hizmetler."""
    pages = pdf_text_pages(content)
    text = "\n".join(p for p in pages if re.search(r"BAŞVURU VE KAYIT|DAHİL|ÜCRETE|VERİLECEK HİZMETLER", p))
    if not text:
        return {}
    flat = tu.clean_ws(text)
    sections: dict[str, list[str]] = {}
    for m in re.finditer(r"([A-E])\s*-\s*([A-ZÇĞİÖŞÜ ’',]{6,80}?):\s*(.*?)(?=\s[A-E]\s*-\s*[A-ZÇĞİÖŞÜ]{3}|$)", flat):
        head, body = m.group(2).strip(), m.group(3)
        items = [tu.clean_ws(x) for x in re.split(r"\s\d{1,2}\.\s", " " + body) if tu.clean_ws(x)]
        items = [re.sub(r"\s+\d{1,2}$|\s+T\.C\..*$", "", i).strip() for i in items]
        key = tu.fold(head)
        if "dahil" in key or "verilecek hizmet" in key or "hizmetler" in key:
            sections["dahil"] = items[:20]
        elif "basvuru" in key or "kayit" in key:
            sections["basvuru"] = [i[:300] for i in items[:12]]
        elif "eser" in key or "malzeme" in key:
            sections["hediye"] = items[:12]
        else:
            sections[key[:30]] = [i[:300] for i in items[:10]]
    return sections
