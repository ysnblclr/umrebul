from datetime import date

from umrebul import textutil as tu
from umrebul.extractors.adapters import data_copy_text
from umrebul.extractors.common import build_tour
from umrebul.extractors.html import extract_cards, extract_tables, soup_of, strip_noise
from umrebul.normalize import finalize
from umrebul.scoring import score_all

F = tu.fold


def test_fold_keeps_length_and_handles_turkish():
    s = "KİŞİLİK Kâbe'ye IŞIK"
    assert len(F(s)) == len(s)
    assert F(s) == "kisilik kabe'ye isik"


def test_prices_with_room_types_and_discount_arrow():
    text = F("İkili odada kişi başı: 1.650 $ → 1.600 $\nÜçlü odada kişi başı: 1.575 $ → 1.525 $\nDörtlü odada: 1.450 $")
    rooms, cur, _ = tu.extract_room_prices(text)
    assert cur == "USD"
    assert rooms == {2: 1600, 3: 1525, 4: 1450}


def test_prices_prefer_usd_over_tl_duplicates():
    text = F("4 Kişilik Oda Kişi Başı Fiyat\n1.250 Usd\n3 Kişilik Oda\n1.300 Usd\n4 Kişilik Odada\n56.000 TL")
    rooms, cur, _ = tu.extract_room_prices(text)
    assert cur == "USD" and rooms[4] == 1250 and rooms[3] == 1300


def test_dates_textual_numeric_and_dayrange():
    assert tu.tour_dates(F("15 Ekim 2026 - 24 Ekim 2026")) == (date(2026, 10, 15), date(2026, 10, 24))
    assert tu.tour_dates(F("01.07.2026 - 20.07.2026")) == (date(2026, 7, 1), date(2026, 7, 20))
    start, _ = tu.tour_dates(F("31-02 ARLK/OCAK 2026-27"))
    assert start == date(2026, 12, 31)
    # son başvuru tarihi gidiş sayılmaz
    start, _ = tu.tour_dates(F("Son başvuru: 27.08.2026  Gidiş 02.10.2026"))
    assert start == date(2026, 10, 2)


def test_duration_and_city_nights():
    assert tu.parse_duration(F("9 Gece 10 Gün")) == (10, 9)
    assert tu.parse_duration(F("3 Haftalık Umre")) == (21, 20)
    assert tu.city_nights(F("16 Gece MEKKE - 3 Gece MEDINE")) == (16, 3)
    # bozuk sayı yanlış şehre kaymasın
    assert tu.city_nights(F("666219 Gece MEKKE - 3 Gece MEDINE")) == (None, 3)


def test_distances_assigned_to_city():
    hits = tu.find_distances(F("Mekke Otelleri | Şişe - 3/5 km\nMedine Otelleri | Merkeziye - 350/500 mt\nKâbe'ye 3 dk. yürüme mesafesinde"))
    by_city = {(h.city, round(h.meters)) for h in hits}
    assert ("mekke", 4000) in by_city and ("medine", 425) in by_city and ("mekke", 240) in by_city


def test_airlines_route_and_direct():
    f = F("Uçuş: A JET HAVAYOLLARI | SAW-MED/JED-SAW | Aktarmasız")
    assert tu.find_airlines(f) == ["AJet"]
    assert tu.route_info(f)["departure_city"] == "İstanbul"
    assert tu.route_info(f)["first_city"] == "Medine"
    assert tu.direct_flight(f) is True
    assert tu.route_info(F("IST-CAI/CAI-JED"))["direct"] is False


def test_tr_title():
    assert tu.tr_title("12 EKIM 20GÜN SERVİSLİ UMRE") == "12 Ekim 20 Gün Servisli Umre"


def test_build_tour_from_card_text():
    text = """Delüks Umre
10 Gün Delux Umre Turu
9 Gece 10 Gün
15 Ekim 2026 - 24 Ekim 2026
Türk Hava Yolları
5 Yıldız
ISTANBUL / MEKKE • 15 Ekim 2026
Al Marwa Rayhaan by Rotana ( 6 Gece)
Kâbe'ye 50 Mt. Yürüme Mesafesinde!
Aktarmasız
2 Kişilik Oda Kişi Başı Fiyat
2.500 $
4 Kişilik Oda Kişi Başı Fiyat
2.400 $"""
    t = build_tour(text, source_id="x", agency="X", url="https://x.test/umre", title="10 Gün Delux Umre Turu")
    assert t.days == 10 and t.start_date == date(2026, 10, 15)
    assert t.prices == {2: 2500, 4: 2400}
    assert t.airline == "Türk Hava Yolları" and t.direct_flight is True
    assert t.departure_city == "İstanbul" and t.first_city == "Mekke"
    assert t.mecca_hotel.name == "Al Marwa Rayhaan by Rotana"
    assert t.mecca_hotel.distance_m == 50 and t.mecca_hotel.distance_source == "site"
    assert t.mecca_nights == 6 and t.medina_nights == 3


HTML_CARDS = """<html><body><nav><a href="/umre">Umre</a></nav><main>
<div class="grid">
  <a class="card" href="/umre/a">
    <h3>10 Gün Lüks Umre</h3><p>15 Ekim 2026 - 24 Ekim 2026</p><p>Pegasus</p>
    <div><span>2 Kişilik Oda</span><span>2.100 $</span></div>
    <div><span>4 Kişilik Oda</span><span>2.000 $</span></div><div>İncele</div>
  </a>
  <a class="card" href="/umre/b">
    <h3>15 Gün Ekonomik Umre</h3><p>01.11.2026 - 15.11.2026</p><p>THY</p>
    <div><span>2 Kişilik Oda</span><span>1.600 $</span></div>
    <div><span>4 Kişilik Oda</span><span>1.450 $</span></div><div>İncele</div>
  </a>
</div></main></body></html>"""


def test_extract_cards_splits_tours_and_finds_links():
    soup = soup_of(HTML_CARDS)
    strip_noise(soup)
    tours = extract_cards(soup, source_id="x", agency="X", url="https://x.test/umre")
    assert len(tours) == 2
    a, b = sorted(tours, key=lambda t: t.start_date)
    assert a.title == "10 Gün Lüks Umre" and a.prices == {2: 2100, 4: 2000}
    assert a.detail_url == "https://x.test/umre/a"
    assert b.airline == "Türk Hava Yolları" and b.days == 15


def test_extract_tables_maps_columns_to_rooms():
    html = """<h2>Yaz Dönemi</h2><table>
    <tr><td>1. PROGRAM : SERVİSLİ OTEL: 2/4 km Mesafeli</td></tr>
    <tr><td>Mekke Otelleri</td><td>Şişe - 3/5 km</td></tr>
    <tr><td></td><td>2'li odada 1 kişi fiyatı</td><td>3'lü odada 1 kişi fiyatı</td><td>4'lü odada 1 kişi fiyatı</td></tr>
    <tr><td>12 - 14 Gün</td><td>$1.290</td><td>$1.250</td><td>$1.190</td></tr></table>"""
    tours = extract_tables(soup_of(html), source_id="x", agency="X", url="https://x.test")
    assert len(tours) == 1
    t = tours[0]
    assert t.prices == {2: 1290, 3: 1250, 4: 1190} and t.days == 14
    assert t.title.startswith("Servisli Otel")


def test_data_copy_text_adapter():
    html = ('<a href="/umre-turlari/12-ekim">x</a><button @click="x" data-copy-text="Tur Adı: 12 EKIM 20GÜN SERVISLI UMRE'
            '|||Uçuş: A JET HAVAYOLLARI |||Mekke Oteli: MAYSAN REHAB AL MYSK|||Gidiş: 12 Ekim 2026|||Dönüş: 31 Ekim 2026'
            '|||Fiyatlar:|||  İkili odada kişi başı: 1.650 $ → 1.600 $|||  Dörtlü odada kişi başı: 1.500 $ → 1.450 $">k</button>')
    tours = data_copy_text(html, soup_of(html), source_id="v", agency="V", url="https://v.test/umre-turlari")
    assert len(tours) == 1
    t = tours[0]
    assert t.days == 20 and t.prices == {2: 1600, 4: 1450}
    assert t.detail_url == "https://v.test/umre-turlari/12-ekim"


def test_finalize_and_scoring():
    rates = {"USD": 40.0, "EUR": 45.0, "SAR": 10.0, "TRY": 1.0}
    near = build_tour("10 gün\n15 Ekim 2026\n4 kişilik oda 2.000 $\nKâbe'ye 100 m\nAktarmasız", source_id="a", agency="A", url="https://a.test")
    far = build_tour("Umre 10 gün\n15 Ekim 2026\n4 kişilik oda 1.500 $\nAziziye servisli", source_id="b", agency="B", url="https://b.test")
    for t in (near, far):
        finalize(t, rates)
    assert near.prices_try[4] == 80000 and far.mecca_hotel.distance_source == "bölge tahmini"
    rows = [near.model_dump(mode="json"), far.model_dump(mode="json")]
    score_all(rows, room=4, profile="yasli")
    assert rows[0]["score"] > rows[1]["score"]  # yaşlı profili mesafeyi öne çıkarır
    score_all(rows, room=4, profile="butce")
    assert rows[1]["score_parts"]["fiyat"] > rows[0]["score_parts"]["fiyat"]


def test_non_umre_tours_are_skipped_and_yearless_dates_parsed():
    assert build_tour("Büyük Özbekistan Turu\n7 gün\n15 Ekim 2026\nKişi başı 900 $", source_id="x", agency="X", url="https://x.test/") is None
    t = build_tour("Tur 1810 - 18 Ekim 14 Günlük Servisli Umre\n4 kişilik oda 1.400 $", source_id="x", agency="X", url="https://x.test/")
    assert t.start_date is not None and (t.start_date.month, t.start_date.day) == (10, 18) and t.days == 14


def test_code_titles_are_made_readable():
    t = build_tour("Umre\n10 gün\n15 Ekim 2026\n4 kişilik oda 1.500 $", source_id="x", agency="X", url="https://x.test/", title="Ak004")
    assert t.title == "10 Günlük Umre Turu (Ak004)"


def test_year_before_dollar_is_not_a_price():
    hits = tu.find_prices(F("29 Ekim 2026 $1.450 kişi başı"))
    assert [(h.amount, h.currency) for h in hits] == [(1450, "USD")]


def test_shared_year_range_and_stated_year_for_yearless_dates():
    assert tu.tour_dates(F("14 Kasım - 21 Kasım 2026 7 Gece-Gün")) == (date(2026, 11, 14), date(2026, 11, 21))
    start, _ = tu.tour_dates(F("Ramazan Umresi 2026 6 Şubat - 23 Şubat"))
    assert start == date(2026, 2, 6)  # geçmiş sezon geleceğe taşınmaz
    assert tu.tour_dates(F("Ramazan Umresi 2025 (25 Şubat - 31 Mart)")) == (None, None)


def test_joined_titles_are_split():
    from umrebul.extractors.common import _better_title
    assert _better_title("Kasım UmresiTürkiyenin her şehrinden", 8).startswith("Kasım Umresi. Türkiyenin")
    assert _better_title("McDonald Umre", 8) == "McDonald Umre"
