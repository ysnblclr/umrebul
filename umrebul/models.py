from __future__ import annotations

import hashlib
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

DistanceSource = Literal["site", "katalog", "bölge tahmini"]


class Hotel(BaseModel):
    name: str | None = None
    stars: int | None = None
    distance_m: float | None = None
    distance_source: DistanceSource | None = None
    area: str | None = None


class Tour(BaseModel):
    """Tüm kaynaklardan gelen turların ortak (normalize) biçimi."""

    id: str = ""
    source_id: str
    agency: str
    title: str
    url: str
    detail_url: str | None = None

    start_date: date | None = None
    end_date: date | None = None
    days: int | None = None
    nights: int | None = None
    mecca_nights: int | None = None
    medina_nights: int | None = None

    # oda tipi (kişi sayısı) → kişi başı fiyat; 0 = oda tipi belirtilmemiş
    prices: dict[int, float] = Field(default_factory=dict)
    currency: str | None = None
    prices_usd: dict[int, float] = Field(default_factory=dict)
    prices_try: dict[int, float] = Field(default_factory=dict)
    min_price_usd: float | None = None

    departure_city: str | None = None
    first_city: str | None = None
    airline: str | None = None
    direct_flight: bool | None = None

    mecca_hotel: Hotel = Field(default_factory=Hotel)
    medina_hotel: Hotel = Field(default_factory=Hotel)
    meal_plan: str | None = None

    features: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    included: list[str] = Field(default_factory=list)
    excluded: list[str] = Field(default_factory=list)
    conditions: dict[str, list[str]] = Field(default_factory=dict)

    license_verified: bool = False
    license_note: str | None = None
    agency_rating: float | None = None

    extractor: str = ""
    confidence: float = 0.0
    quality_flags: list[str] = Field(default_factory=list)
    scraped_at: datetime = Field(default_factory=datetime.now)
    raw_snippet: str | None = None

    def make_id(self) -> str:
        # Fiyat kimliğe dahil değil: fiyat değişince aynı tur kalır, fiyat geçmişi izlenir.
        key = "|".join([
            self.source_id, self.title.lower().strip(), str(self.start_date), str(self.days),
            (self.mecca_hotel.name or "").lower(), (self.departure_city or ""), (self.airline or ""),
        ])
        return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]

    def compute_confidence(self) -> float:
        checks = [
            bool(self.prices), self.start_date is not None, self.days is not None,
            self.airline is not None, self.mecca_hotel.name is not None,
            self.mecca_hotel.distance_m is not None, self.departure_city is not None,
            bool(self.features), self.medina_hotel.name is not None or self.medina_nights is not None,
        ]
        return round(sum(checks) / len(checks), 2)


class Source(BaseModel):
    id: str
    name: str
    base_url: str
    start_urls: list[str]
    enabled: bool = True
    adapter: str | None = None
    follow_links: bool = False
    link_keywords: list[str] = Field(default_factory=lambda: ["umre"])
    link_exclude: list[str] = Field(default_factory=lambda: ["blog", "haber", "makale", "hac-", "kudus-tur", "iletisim"])
    follow_details: bool = True
    use_sitemap: bool = False
    max_pages: int = 25
    max_details: int = 40
    tursab_no: str | None = None
    note: str | None = None
    sikayetvar: str | None = None      # Şikayetvar marka adresi (ör. "hisar-turizm"); yoksa addan aranır
    size_rank: int | None = None       # research/ilk20.json büyüklük sırası
    all_umre: bool = False             # site yalnızca umre satıyor: kartta "umre" geçmese de tur say
    type: Literal["site", "feed"] = "site"   # feed: acentenin UmreBul JSON beslemesi (docs/FEED.md)
    render: Literal["http", "browser"] = "http"  # browser: JavaScript'li siteler Playwright ile açılır
    frequency_hours: float = 6.0       # tarama motoru bu kaynağı kaç saatte bir tarasın
    max_depth: int = 1                 # bağlantı izlemede başlangıç sayfasından en fazla kaç adım
    allow: list[str] = Field(default_factory=list)   # izlenecek URL kalıpları (regex); boşsa hepsi
    deny: list[str] = Field(default_factory=list)    # izlenmeyecek URL kalıpları (regex)
