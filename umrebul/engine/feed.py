"""Acente veri beslemesi (UmreBul Feed v1).

Bot korumalı veya JavaScript'li sitesi olan acenteler turlarını standart bir JSON dosyasıyla yayınlayabilir.
Biçim: docs/FEED.md. Kaynakta `"type": "feed"` ve `start_urls: ["https://acente.com/umrebul.json"]`.
Her tur ayrı doğrulanır; hatalı satır atlanır ve hata raporlanır, geçerli satırlar yayınlanır.
"""
from __future__ import annotations

import json
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from ..models import Hotel, Tour
from .. import textutil as tu

FEED_VERSION = "1"


class FeedHotel(BaseModel):
    name: str | None = None
    stars: int | None = Field(None, ge=1, le=5)
    distance_m: float | None = Field(None, ge=0, le=20000)


class FeedTour(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=3, max_length=160)
    url: str
    start_date: date
    end_date: date | None = None
    days: int | None = Field(None, ge=3, le=60)
    currency: Literal["USD", "EUR", "TRY", "SAR"] = "USD"
    prices: dict[Literal["1", "2", "3", "4", "5"], float]
    departure_city: str | None = None
    airline: str | None = None
    direct_flight: bool | None = None
    mecca_hotel: FeedHotel = FeedHotel()
    medina_hotel: FeedHotel = FeedHotel()
    mecca_nights: int | None = Field(None, ge=0, le=60)
    medina_nights: int | None = Field(None, ge=0, le=60)
    meal_plan: str | None = None
    included: list[str] = []
    excluded: list[str] = []

    @field_validator("url")
    @classmethod
    def _http(cls, v: str) -> str:
        if not v.startswith(("http://", "https://")):
            raise ValueError("url http(s) ile başlamalı")
        return v

    @field_validator("prices")
    @classmethod
    def _prices(cls, v: dict) -> dict:
        if not v:
            raise ValueError("en az bir oda fiyatı gerekli")
        if any(p <= 0 for p in v.values()):
            raise ValueError("fiyatlar pozitif olmalı")
        return v

    @model_validator(mode="after")
    def _dates(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date, start_date'den önce olamaz")
        if self.days is None and self.end_date:
            self.days = (self.end_date - self.start_date).days + 1
        if self.days is None:
            raise ValueError("days veya end_date gerekli")
        return self


class Feed(BaseModel):
    version: Literal["1"]
    agency: str
    tours: list[dict]


def parse_feed(content: bytes | str, *, source_id: str, agency: str) -> tuple[list[Tour], list[str]]:
    """(turlar, hatalar). Geçersiz satırlar atlanır, her biri için okunur bir hata mesajı döner."""
    try:
        raw = json.loads(content)
        feed = Feed.model_validate(raw)
    except (json.JSONDecodeError, ValidationError) as e:
        return [], [f"besleme okunamadı: {str(e).splitlines()[0][:200]}"]
    tours, errors = [], []
    for i, row in enumerate(feed.tours):
        try:
            ft = FeedTour.model_validate(row)
        except ValidationError as e:
            first = e.errors()[0]
            errors.append(f"satır {i + 1} ({row.get('id', '?')}): {'.'.join(map(str, first['loc']))} - {first['msg']}")
            continue
        tours.append(_to_tour(ft, source_id=source_id, agency=agency))
    return tours, errors


def _to_tour(ft: FeedTour, *, source_id: str, agency: str) -> Tour:
    folded = tu.fold(" ".join([ft.title, *ft.included]))
    features = tu.find_features(tu.fold("\n".join(ft.included)))
    if ft.airline:
        features.add("ucak")
    meal = ft.meal_plan or tu.meal_plan(folded)
    if meal and meal != "Yemeksiz":
        features.add("yemek")
    airlines = tu.find_airlines(tu.fold(ft.airline or ""))
    return Tour(
        source_id=source_id, agency=agency, title=ft.title, url=ft.url, detail_url=ft.url,
        start_date=ft.start_date, end_date=ft.end_date or tu.add_days(ft.start_date, ft.days - 1),
        days=ft.days, nights=ft.days - 1, mecca_nights=ft.mecca_nights, medina_nights=ft.medina_nights,
        prices={int(k): v for k, v in ft.prices.items()}, currency=ft.currency,
        departure_city=ft.departure_city, airline=airlines[0] if airlines else ft.airline, direct_flight=ft.direct_flight,
        mecca_hotel=Hotel(name=ft.mecca_hotel.name, stars=ft.mecca_hotel.stars, distance_m=ft.mecca_hotel.distance_m,
                          distance_source="site" if ft.mecca_hotel.distance_m is not None else None),
        medina_hotel=Hotel(name=ft.medina_hotel.name, stars=ft.medina_hotel.stars, distance_m=ft.medina_hotel.distance_m,
                           distance_source="site" if ft.medina_hotel.distance_m is not None else None),
        meal_plan=meal, features=sorted(features), tags=tu.find_tags(folded),
        included=ft.included, excluded=ft.excluded, extractor="besleme",
    )
