"""Çıkarıcılar: her site kalıbı için fikstür sayfa ile."""
import json
from datetime import date

import pytest

from tests.conftest import fixture_bytes, fixture_text
from umrebul.extractors import extract_page
from umrebul.extractors import pdf as pdfmod
from umrebul.extractors.adapters import data_copy_text
from umrebul.extractors.common import _better_title, build_tour
from umrebul.extractors.detail import embedded_lists, enrich, parse_detail
from umrebul.extractors.html import block_text, extract_cards, extract_tables, page_links, page_meta, soup_of, strip_noise
from umrebul.fetcher import Response
from umrebul.models import Source

URL = "https://ornek.test/umre"


def src(**kw) -> Source:
    base = dict(id="ornek", name="Örnek Turizm", base_url="https://ornek.test", start_urls=[URL])
    return Source(**{**base, **kw})


def resp(html: str, url: str = URL, ctype: str = "text/html; charset=utf-8") -> Response:
    return Response(url, 200, html.encode("utf-8"), ctype)


# ------------------------------------------------------------------ kart ızgarası
class TestCardGrid:
    @pytest.fixture
    def tours(self):
        page = extract_page(resp(fixture_text("sites/card_grid.html")), src())
        return {t.title: t for t in page.tours}, page

    def test_finds_each_card_as_one_tour(self, tours):
        by_title, page = tours
        assert "10 Gün Lüks Umre Turu" in by_title and "15 Gün Ekonomik Servisli Umre" in by_title
        assert page.method == "kart"

    def test_lux_card_fields(self, tours):
        t = tours[0]["10 Gün Lüks Umre Turu"]
        assert t.prices == {2: 2500, 3: 2450, 4: 2400} and t.currency == "USD"
        assert (t.start_date, t.end_date, t.days) == (date(2026, 11, 15), date(2026, 11, 24), 10)
        assert t.airline == "Türk Hava Yolları" and t.direct_flight is True
        assert t.departure_city == "İstanbul" and t.first_city == "Mekke"
        assert t.mecca_hotel.name == "Al Marwa Rayhaan by Rotana" and t.mecca_hotel.distance_m == 50
        assert t.mecca_hotel.distance_source == "site" and t.mecca_hotel.stars == 5
        assert t.medina_hotel.name == "Anwar Al Madinah Mövenpick"
        assert (t.mecca_nights, t.medina_nights) == (6, 3)
        assert t.detail_url == "https://ornek.test/umre/10-gun-luks-umre"
        assert "Lüks" in t.tags

    def test_economy_card_uses_route_codes(self, tours):
        t = tours[0]["15 Gün Ekonomik Servisli Umre"]
        assert t.departure_city == "İstanbul" and t.first_city == "Medine" and t.direct_flight is True
        assert t.prices == {2: 1650, 4: 1450}
        assert {"Ekonomik", "Servisli"} <= set(t.tags)

    def test_past_season_card_gets_no_invented_date(self, tours):
        t = tours[0].get("Ramazan Umresi 2025")
        assert t is None or t.start_date is None

    def test_page_meta_reads_json_ld(self):
        meta = page_meta(soup_of(fixture_text("sites/card_grid.html")))
        assert meta["rating"] == 4.6 and meta["tursab_no"] == "7593"

    def test_navigation_is_stripped(self):
        soup = soup_of(fixture_text("sites/card_grid.html"))
        strip_noise(soup)
        assert "Blog" not in block_text(soup.body)

    def test_links_filtered_by_keyword_and_exclude(self):
        soup = soup_of(fixture_text("sites/card_grid.html"))
        links = page_links(soup, URL, ["umre"], ["blog"])
        assert "https://ornek.test/umre/10-gun-luks-umre" in links
        assert not any("blog" in l for l in links)


# ------------------------------------------------------------------ fiyat tablosu
class TestTables:
    def test_columns_map_to_room_types(self):
        tours = extract_tables(soup_of(fixture_text("sites/table_prices.html")), source_id="x", agency="X", url=URL)
        first = [t for t in tours if t.days == 14][0]
        assert first.prices == {2: 1290, 3: 1250, 4: 1190}
        assert first.title.startswith("Servisli Otel")
        assert first.mecca_hotel.distance_m == 4000 and first.medina_hotel.distance_m == 425

    def test_one_tour_per_row(self):
        tours = extract_tables(soup_of(fixture_text("sites/table_prices.html")), source_id="x", agency="X", url=URL)
        assert sorted(t.days for t in tours) == [10, 14, 20]

    def test_single_column_table_and_extra_fee(self):
        tours = extract_tables(soup_of(fixture_text("sites/table_prices.html")), source_id="x", agency="X", url=URL)
        t = [t for t in tours if t.days == 10][0]
        assert t.prices == {2: 1985}
        assert any("Yakıt harcı" in e and "95" in e for e in t.excluded)

    def test_untitled_tables_are_numbered(self):
        tours = extract_tables(soup_of(fixture_text("sites/table_prices.html")), source_id="x", agency="X", url=URL)
        assert any("(Paket 2)" in t.title for t in tours)

    def test_non_price_tables_ignored(self):
        soup = soup_of(fixture_text("sites/table_prices.html"))
        extract_tables(soup, source_id="x", agency="X", url=URL)
        assert "Şube" in soup.get_text()  # fiyatsız tablo yerinde kalır


# ------------------------------------------------------------------ data-copy-text adaptörü
class TestDataCopyAdapter:
    @pytest.fixture
    def tours(self):
        html = fixture_text("sites/data_copy.html")
        return data_copy_text(html, soup_of(html), source_id="v", agency="V", url="https://ornek.test/umre-turlari")

    def test_two_tours_with_discounted_prices(self, tours):
        assert len(tours) == 2
        a = tours[0]
        assert a.prices == {2: 1600, 3: 1525, 4: 1450}
        assert (a.start_date, a.end_date, a.days) == (date(2026, 11, 12), date(2026, 12, 1), 20)

    def test_detail_link_and_title_case(self, tours):
        assert tours[0].detail_url == "https://ornek.test/umre-turlari/12-kasim-20gun-servisli-umre"
        assert tours[0].title == "12 Kasim 20 Gün Servisli Umre" or tours[0].title.startswith("12 Kas")

    def test_adapter_runs_through_pipeline(self):
        page = extract_page(resp(fixture_text("sites/data_copy.html"), "https://ornek.test/umre-turlari"), src(adapter="data-copy-text"))
        assert page.method == "adaptör:data-copy-text" and len(page.tours) == 2


# ------------------------------------------------------------------ umre filtresi ve başlıklar
def test_mixed_catalog_keeps_only_umre():
    page = extract_page(resp(fixture_text("sites/mixed_catalog.html"), "https://ornek.test/turlar"), src())
    titles = [t.title for t in page.tours]
    assert titles == ["14 Günlük Umre Turu"]


def test_all_umre_site_accepts_cards_without_keyword():
    html = "<main><div class='c'><h3>AK004</h3><p>10 Gün</p><p>12.11.2026 - 21.11.2026</p><p>4 Kişilik Oda: 1.300 $</p></div></main>"
    assert extract_page(resp(html, "https://ornek.test/"), src()).tours == []
    tours = extract_page(resp(html, "https://ornek.test/"), src(all_umre=True)).tours
    assert len(tours) == 1 and tours[0].title == "10 Günlük Umre Turu (AK004)"


@pytest.mark.parametrize("title,days,expected", [
    ("Ak004", 10, "10 Günlük Umre Turu (Ak004)"),
    ("20 Ekim 2026", 15, "15 Günlük Umre Turu, 20 Ekim 2026"),
    ("Kasım UmresiTürkiyenin her yerinden", 8, "Kasım Umresi. Türkiyenin her yerinden"),
    ("McDonald Umre", 8, "McDonald Umre"),
    (None, None, "Umre Turu"),
])
def test_better_title(title, days, expected):
    assert _better_title(title, days) == expected


def test_title_duration_wins_over_unrelated_dates():
    t = build_tour("8 Günlük 5 Yıldızlı Umre Programı\n15 Ekim 2026 - 18 Ekim 2026\n2 kişilik oda 2.100 $",
                   source_id="x", agency="X", url=URL)
    assert t.days == 8 and t.end_date == date(2026, 10, 22)


# ------------------------------------------------------------------ detay sayfaları
class TestDetail:
    def test_html_sections(self):
        d = parse_detail(fixture_text("sites/detail_sections.html"))
        sec = d["sections"]
        assert any("vize" in x.lower() for x in sec["dahil"])
        assert "close" not in sec["haric"] and any("çıkış harcı" in x for x in sec["haric"])
        assert sec["odeme"] and sec["iptal"] and len(sec["evrak"]) == 2

    def test_nextjs_embedded_lists(self):
        lists = embedded_lists(fixture_text("sites/nextjs_detail.html"))
        assert len(lists["dahil"]) == 5 and lists["haric"][0] == "Yurt dışı çıkış harcı"

    def test_enrich_fills_features_and_meal(self):
        t = build_tour("10 Gün Umre\n15 Kasım 2026\n4 kişilik oda 2.000 $", source_id="x", agency="X", url=URL)
        enrich(t, parse_detail(fixture_text("sites/nextjs_detail.html")))
        assert t.meal_plan == "Yarım pansiyon"
        assert len(t.included) == 5 and t.excluded


# ------------------------------------------------------------------ Diyanet PDF
class TestDiyanetPdf:
    @pytest.fixture(autouse=True)
    def pages(self, monkeypatch):
        pages = json.loads(fixture_text("diyanet_pages.json"))
        monkeypatch.setattr(pdfmod, "pdf_text_pages", lambda content: pages)

    def test_rows_become_tours(self):
        tours = pdfmod.extract_diyanet_pdf(b"%PDF-", source_id="diyanet", agency="Diyanet", url="https://hac.test/b.pdf")
        assert len(tours) == 3
        a = tours[0]
        assert a.prices == {4: 1450, 3: 1495, 2: 1575} and a.days == 11
        assert a.start_date == date(2026, 11, 2) and a.end_date == date(2026, 11, 12)
        assert a.title.startswith("Servisli Normal Konaklama 11 Günlük")
        assert a.mecca_hotel.area == "Aziziye" and a.medina_hotel.area == "Merkeziye"
        assert a.meal_plan == "Yarım pansiyon"

    def test_year_span_and_near_hotels(self):
        tours = pdfmod.extract_diyanet_pdf(b"%PDF-", source_id="d", agency="D", url="https://hac.test/b.pdf")
        assert tours[1].start_date == date(2026, 12, 31)
        near = tours[2]
        assert near.prices == {3: 2050, 2: 2300} and near.days == 10
        assert near.mecca_hotel.name and "Anjum" in near.mecca_hotel.name

    def test_conditions_page(self):
        cond = pdfmod.diyanet_conditions(b"%PDF-")
        assert any("Vize" in x for x in cond["dahil"]) and cond["basvuru"]

    def test_image_only_pdf_is_reported(self, monkeypatch):
        monkeypatch.setattr("umrebul.extractors.pdf_text_pages", lambda content: ["", " "])
        page = extract_page(Response("https://hac.test/x.pdf", 200, b"%PDF-1.4", "application/pdf"), src(id="diyanet"))
        assert page.tours == [] and "OCR" in page.meta["note"]
