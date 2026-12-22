"""Türkçe ayrıştırıcıların tablo testleri: sitelerde gerçekten görülen yazım biçimleri."""
from datetime import date

import pytest

from umrebul import textutil as tu

F = tu.fold


# ------------------------------------------------------------------ fold / başlık
@pytest.mark.parametrize("raw,expected", [
    ("KİŞİLİK", "kisilik"), ("IŞIK", "isik"), ("Kâbe'ye", "kabe'ye"), ("Şevval Ümresi", "sevval umresi"),
    ("ÇĞİÖŞÜ çğıöşü", "cgiosu cgiosu"), ("14 Kasım – 21 Kasım", "14 kasim - 21 kasim"),
])
def test_fold(raw, expected):
    assert F(raw) == expected
    assert len(F(raw)) == len(raw)  # konumlar korunur


@pytest.mark.parametrize("raw,expected", [
    ("12 EKIM 20GÜN SERVİSLİ UMRE", "12 Ekim 20 Gün Servisli Umre"),
    ("İSTANBUL ÇIKIŞLI", "İstanbul Çıkışlı"),
    ("Karışık Yazım Kalır", "Karışık Yazım Kalır"),
    ("VIP", "VIP"),
])
def test_tr_title(raw, expected):
    assert tu.tr_title(raw) == expected


# ------------------------------------------------------------------ fiyat
@pytest.mark.parametrize("text,amount,cur", [
    ("2.500 $", 2500, "USD"), ("$1.290", 1290, "USD"), ("1.250 Usd", 1250, "USD"), ("1250$", 1250, "USD"),
    ("2.500,00 $", 2500, "USD"), ("1,450 USD", 1450, "USD"), ("€ 1.890", 1890, "EUR"), ("1.300 EUR", 1300, "EUR"),
    ("56.000 TL", 56000, "TRY"), ("57.265 ₺", 57265, "TRY"), ("4.800 SAR", 4800, "SAR"), ("1.500 dolar", 1500, "USD"),
])
def test_price_formats(text, amount, cur):
    hits = tu.find_prices(F(text))
    assert [(h.amount, h.currency) for h in hits] == [(amount, cur)]


@pytest.mark.parametrize("text", [
    "95 USD yakıt harcı",          # olağan aralık altı
    "29 Ekim 2026 $",              # yıl + sonraki sayıya ait sembol
    "Tel: 0532 635 9000",          # telefon
    "999.999 $",                   # olağan aralık üstü
])
def test_non_prices_are_ignored(text):
    assert tu.find_prices(F(text)) == []


def test_year_before_symbol_is_not_price_but_following_amount_is():
    assert [(h.amount) for h in tu.find_prices(F("Ekim 2026 $1.450'den başlayan"))] == [1450]


@pytest.mark.parametrize("text,rooms,cur", [
    ("2 Kişilik Oda Kişi Başı Fiyat\n2.500 $\n3 Kişilik Oda\n2.450 $\n4 Kişilik Oda\n2.400 $", {2: 2500, 3: 2450, 4: 2400}, "USD"),
    ("İkili odada: 1.650 $ → 1.600 $\nÜçlü odada: 1.575 $ → 1.525 $", {2: 1600, 3: 1525}, "USD"),
    ("4'lü odada 1 kişi fiyatı $1.190", {4: 1190}, "USD"),
    ("Dörtlü oda 1.300 €\nTriple 1.400 €", {4: 1300, 3: 1400}, "EUR"),
    ("4 Kişilik Oda 1.250 Usd\n4 Kişilik Oda 56.000 TL", {4: 1250}, "USD"),  # aynı oda TL ile tekrar: USD tercih
    ("Kişi başı 1.750 $", {0: 1750}, "USD"),
])
def test_room_prices(text, rooms, cur):
    got, got_cur, _ = tu.extract_room_prices(F(text))
    assert got == rooms and got_cur == cur


# ------------------------------------------------------------------ tarih
@pytest.mark.parametrize("text,start,end", [
    ("15 Ekim 2026 - 24 Ekim 2026", date(2026, 10, 15), date(2026, 10, 24)),
    ("01.07.2026 - 20.07.2026", date(2026, 7, 1), date(2026, 7, 20)),
    ("14 Eki 2026 – 23 Eki 2026", date(2026, 10, 14), date(2026, 10, 23)),
    ("12 Oct 2026 ile 31 Oct 2026", date(2026, 10, 12), date(2026, 10, 31)),
    ("14 Kasım - 21 Kasım 2026", date(2026, 11, 14), date(2026, 11, 21)),
    ("28 Aralık - 6 Ocak 2027", date(2026, 12, 28), date(2027, 1, 6)),
    ("2026-11-05", date(2026, 11, 5), None),
])
def test_tour_dates(text, start, end):
    assert tu.tour_dates(F(text)) == (start, end)


@pytest.mark.parametrize("text,start", [
    ("02-04 EKİM 2026", date(2026, 10, 2)),
    ("31-02 ARLK/OCAK 2026-27", date(2026, 12, 31)),
    ("10-12 OCAK 2027", date(2027, 1, 10)),
])
def test_diyanet_day_ranges(text, start):
    assert tu.tour_dates(F(text))[0] == start


def test_application_deadline_is_not_departure():
    assert tu.tour_dates(F("Son başvuru: 27.08.2026  Gidiş 02.10.2026"))[0] == date(2026, 10, 2)


def test_yearless_date_uses_stated_year_or_next_occurrence():
    assert tu.tour_dates(F("Ramazan Umresi 2026 6 Şubat - 23 Şubat"))[0] == date(2026, 2, 6)
    assert tu.tour_dates(F("Ramazan Umresi 2025 (25 Şubat - 31 Mart)")) == (None, None)
    start, _ = tu.tour_dates(F("Tur 1810 - 18 Ekim 14 Günlük"))
    assert (start.month, start.day) == (10, 18) and start >= date.today().replace(day=1) - __import__("datetime").timedelta(days=62)


# ------------------------------------------------------------------ süre ve geceler
@pytest.mark.parametrize("text,days,nights", [
    ("9 Gece 10 Gün", 10, 9), ("10 Gün 9 Gece", 10, 9), ("20 Günlük Umre", 20, 19), ("12 - 14 Gün", 14, 13),
    ("3 Haftalık Umre", 21, 20), ("7 Gece-8 Gün", 8, 7), ("Umre turu", None, None),
])
def test_duration(text, days, nights):
    assert tu.parse_duration(F(text)) == (days, nights)


@pytest.mark.parametrize("text,mecca,medina", [
    ("16 Gece MEKKE - 3 Gece MEDINE", 16, 3),
    ("Mekke: 7 gece, Medine: 3 gece", 7, 3),
    ("ISTANBUL / MEKKE • 15 Ekim 2026 Al Marwa ( 6 Gece)", 6, None),
    ("666219 Gece MEKKE - 3 Gece MEDINE", None, 3),   # bozuk site verisi yanlış şehre kaymasın
])
def test_city_nights(text, mecca, medina):
    assert tu.city_nights(F(text)) == (mecca, medina)


# ------------------------------------------------------------------ mesafe
@pytest.mark.parametrize("text,city,meters", [
    ("Kâbe'ye 50 Mt. Yürüme Mesafesinde!", "mekke", 50),
    ("Mescid-i Harem'e 400 Mt. uzaklığında", "mekke", 400),
    ("Harem'e 3 dk. yürüme mesafesinde", "mekke", 240),
    ("Mekke Otelleri | Şişe - 3/5 km", "mekke", 4000),
    ("Medine Otelleri | Merkeziye - 350/500 mt", "medine", 425),
    ("Mescid-i Nebevi'ye 150 metre", "medine", 150),
    ("Harem'e 1,2 km mesafede", "mekke", 1200),
])
def test_distances(text, city, meters):
    hits = tu.find_distances(F(text))
    assert (hits[0].city, round(hits[0].meters)) == (city, meters)


def test_unrelated_numbers_are_not_distances():
    assert tu.find_distances(F("Havalimanı 25 km, otobüs 50 kişilik")) == []


# ------------------------------------------------------------------ havayolu, rota, kalkış
@pytest.mark.parametrize("text,airlines", [
    ("Türk Hava Yolları ile", ["Türk Hava Yolları"]), ("THY aktarmasız", ["Türk Hava Yolları"]),
    ("A JET HAVAYOLLARI", ["AJet"]), ("AnadoluJet", ["AJet"]), ("Pegasus Airlines", ["Pegasus"]),
    ("Saudia ve flynas", ["Saudia", "flynas"]), ("Suudi Hava Yolları", ["Saudia"]), ("otobüs", []),
])
def test_airlines(text, airlines):
    assert tu.find_airlines(F(text)) == airlines


@pytest.mark.parametrize("text,dep,first,direct", [
    ("SAW-MED/JED-SAW", "İstanbul", "Medine", True),
    ("ESB-JED / MED-ESB", "Ankara", "Mekke", True),
    ("IST-CAI/CAI-JED", "İstanbul", None, False),
])
def test_routes(text, dep, first, direct):
    info = tu.route_info(F(text))
    assert info.get("departure_city") == dep and info.get("first_city") == first and info.get("direct") is direct


@pytest.mark.parametrize("text,city", [
    ("Ankara kalkışlı umre", "Ankara"), ("ISTANBUL / MEKKE", "İstanbul"), ("Konya çıkışlı", "Konya"),
    ("Almanya kalkışlı", "Avrupa"), ("kalkış yeri belirtilmemiş", None),
])
def test_departure_city(text, city):
    assert tu.find_departure_city(F(text)) == city


@pytest.mark.parametrize("text,expected", [
    ("Aktarmasız uçuş", True), ("Direkt uçuş", True), ("Aktarmalı", False), ("Transit uçuş", False), ("uçuş", None),
])
def test_direct_flight(text, expected):
    assert tu.direct_flight(F(text)) is expected


# ------------------------------------------------------------------ yemek, özellik, etiket, TÜRSAB
@pytest.mark.parametrize("text,plan", [
    ("Tam pansiyon", "Tam pansiyon"), ("Kahvaltı + Akşam Yemeği", "Yarım pansiyon"),
    ("Açık büfe sabah kahvaltısı ve akşam yemekleri", "Yarım pansiyon"), ("Oda kahvaltı", "Kahvaltı"),
    ("Sadece oda", "Yemeksiz"), ("bilgi yok", None),
])
def test_meal_plan(text, plan):
    assert tu.meal_plan(F(text)) == plan


def test_features_and_tags():
    f = tu.find_features(F("Vize, uçak bileti, transfer, rehber hoca, Uhud ziyareti, zemzem ve hızlı tren dahil"))
    assert {"vize", "ucak", "transfer", "rehber", "ziyaret", "zemzem", "hizli_tren"} <= f
    tags = tu.find_tags(F("Ramazan Lüks Yürüme Mesafeli Kudüs bağlantılı umre"))
    assert {"Ramazan", "Lüks", "Yürüme mesafeli", "Kudüs bağlantılı"} <= set(tags)


@pytest.mark.parametrize("text,no", [
    ("TÜRSAB Belge No: 7593", "7593"), ("TURSAB belge numarası 12176", "12176"), ("Belge yok", None),
])
def test_tursab(text, no):
    assert tu.find_tursab_no(F(text)) == no
