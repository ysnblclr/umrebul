"""Katmanlı çıkarım: adaptör → PDF → tablo → kart → (isteğe bağlı) yapay zeka."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ..fetcher import Response
from ..models import Source, Tour
from . import llm
from .adapters import ADAPTERS
from .html import block_text, extract_cards, extract_tables, page_links, page_meta, soup_of, strip_noise
from .pdf import diyanet_conditions, extract_diyanet_pdf, pdf_text_pages

log = logging.getLogger(__name__)


@dataclass
class PageResult:
    tours: list[Tour] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    meta: dict = field(default_factory=dict)
    method: str = ""


def extract_page(resp: Response, source: Source) -> PageResult:
    kw = dict(source_id=source.id, agency=source.name, url=resp.url)
    if resp.is_pdf:
        if not any(p.strip() for p in pdf_text_pages(resp.content)):
            return PageResult(method="pdf-görsel", meta={"note": f"PDF yalnızca görsel içeriyor, OCR gerekli: {resp.url}"})
        tours = extract_diyanet_pdf(resp.content, **kw)
        if tours:
            cond = diyanet_conditions(resp.content)
            for t in tours:
                t.included = cond.get("dahil", [])
                if cond.get("basvuru"):
                    t.conditions["basvuru"] = cond["basvuru"]
                if cond.get("hediye"):
                    t.conditions["hediye"] = cond["hediye"]
        return PageResult(tours=tours, method="pdf")

    soup = soup_of(resp.text)
    meta = page_meta(soup)
    links = page_links(soup, resp.url, source.link_keywords + [".pdf"], source.link_exclude) if source.follow_links else []
    pdf_links = [l for l in page_links(soup, resp.url, [".pdf"], []) if "umre" in l.lower() and "tur" in l.lower()]

    if source.adapter and source.adapter in ADAPTERS:
        tours = ADAPTERS[source.adapter](resp.text, soup, **kw)
        if tours:
            return PageResult(tours, links + pdf_links, meta, f"adaptör:{source.adapter}")

    strip_noise(soup)
    ctx = "umre" if source.all_umre else ""
    tours = extract_tables(soup, **kw, context=ctx)
    method = "tablo" if tours else ""
    cards = extract_cards(soup, **kw, context=ctx)
    if cards:
        tours += cards
        method = (method + "+kart").strip("+")
    if not tours and llm.available():
        text = block_text(soup.body or soup)
        if "umre" in text.lower() and len(text) > 300:
            tours = llm.extract_llm(text, **kw)
            method = "yapay zeka"
    return PageResult(tours, links + pdf_links, meta, method)
