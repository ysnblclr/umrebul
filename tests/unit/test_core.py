"""Normalleştirme, puanlama, kalite kapısı, kayıt defteri, sınır ve besleme."""
import json
from datetime import date, timedelta

import pytest

from tests.conftest import RATES, TODAY, fixture_bytes, fixture_text
from umrebul import normalize, scoring
from umrebul.engine import quality
from umrebul.engine.feed import parse_feed
from umrebul.engine.frontier import Frontier, normalize_url
from umrebul.extractors.common import build_tour
from umrebul.models import Hotel, Tour
from umrebul.registry import Agency, Registry, _key_tokens, parse_agency_pdf, verify


def make_tour(**kw) -> Tour:
    base = dict(source_id="s", agency="A", title="Umre", url="https://a.test", prices={4: 1500}, currency="USD",
                start_date=TODAY + timedelta(days=30), days=10)
    t = Tour(**{**base, **kw})
    return normalize.finalize(t, dict(RATES))


# ------------------------------------------------------------------ normalleştirme
class TestNormalize:
    def test_currency_conversion(self):
        t = make_tour(prices={2: 1000, 4: 900}, currency="EUR")
        assert t.prices_try == {2: 45000, 4: 40500}
        assert t.prices_usd == {2: 1125, 4: 1012} and t.min_price_usd == 1012

    def test_hotels_swapped_when_site_mislabels(self):
        t = make_tour(mecca_hotel=Hotel(name="Maden Taibah"), medina_hotel=Hotel(name="Al Ghufran Safwah Hotel Makkah"))
        assert "Makkah" in t.mecca_hotel.name and t.medina_hotel.name == "Maden Taibah"

    def test_catalog_fills_stars_and_distance(self):
        t = make_tour(mecca_hotel=Hotel(name="Hilton Suites Makkah"))
        assert t.mecca_hotel.stars == 5 and t.mecca_hotel.distance_source == "katalog"

    def test_tag_based_area_guess(self):
        t = make_tour(tags=["Servisli"])
        assert t.mecca_hotel.distance_m == 3500 and t.mecca_hotel.distance_source == "bölge tahmini"

    def test_dashes_normalized_everywhere(self):
        t = make_tour(title="Umre – Lüks", included=["Gidiş — dönüş"], conditions={"not": ["A–B"]})
        assert "–" not in t.title + "".join(t.included) + "".join(t.conditions["not"])

    def test_features_from_included_minus_excluded(self):
        t = make_tour(included=["Vize ve transferler", "Rehberlik"], excluded=["Sigorta dahil değildir"])
        assert {"vize", "transfer", "rehber"} <= set(t.features) and "sigorta" not in t.features

    def test_inconsistent_city_nights_dropped(self):
        t = make_tour(days=10, mecca_nights=9, medina_nights=8)
        assert t.mecca_nights is None and t.medina_nights is None

    def test_id_is_stable_and_price_independent(self):
        a, b = make_tour(prices={4: 1500}), make_tour(prices={4: 1400})
        assert a.id == b.id
        assert make_tour(title="Başka").id != a.id

    def test_dedupe_keeps_most_complete(self):
        a = make_tour()
        b = make_tour(airline="Pegasus")
        b.id = a.id
        assert normalize.dedupe([a, b])[0].airline == "Pegasus"

    def test_is_upcoming(self):
        assert normalize.is_upcoming(make_tour(start_date=None))
        assert not normalize.is_upcoming(make_tour(start_date=date(2020, 1, 1)))


# ------------------------------------------------------------------ puanlama
class TestScoring:
    def rows(self, *tours):
        return [t.model_dump(mode="json") for t in tours]

    def test_price_for_room_fallbacks(self):
        assert scoring.price_for({"prices_usd": {"4": 1500, "2": 1800}}, 4) == (1500, True)
        assert scoring.price_for({"prices_usd": {"0": 1600}}, 4) == (1600, False)
        assert scoring.price_for({"prices_usd": {"2": 1800, "3": 1700}}, 4) == (1700, False)
        assert scoring.price_for({"prices_usd": {}}, 4) == (None, False)

    @pytest.mark.parametrize("profile", list(scoring.PROFILES))
    def test_scores_are_bounded_and_parts_sum(self, profile):
        rows = self.rows(make_tour(), make_tour(title="B", prices={4: 3000}, direct_flight=True))
        scoring.score_all(rows, room=4, profile=profile)
        for r in rows:
            assert 0 <= r["score"] <= 100
            assert abs(sum(r["score_parts"].values()) - r["score"]) < 0.2

    def test_elderly_profile_prefers_near_hotel(self):
        near = make_tour(title="Yakın", prices={4: 2500}, mecca_hotel=Hotel(distance_m=80))
        far = make_tour(title="Uzak", prices={4: 1500}, mecca_hotel=Hotel(distance_m=4500))
        rows = self.rows(near, far)
        scoring.score_all(rows, room=4, profile="yasli")
        assert rows[0]["score"] > rows[1]["score"]
        scoring.score_all(rows, room=4, profile="butce")
        assert rows[1]["score"] > rows[0]["score"]

    def test_price_is_per_night(self):
        short = make_tour(title="Kısa", prices={4: 1400}, days=7)
        long = make_tour(title="Uzun", prices={4: 1800}, days=20)
        rows = self.rows(short, long)
        scoring.score_all(rows, room=4)
        assert rows[1]["score_parts"]["fiyat"] > rows[0]["score_parts"]["fiyat"]

    def test_reputation_shrinks_with_few_surveys(self):
        assert scoring.reputation_score(None) == scoring.UNKNOWN
        assert scoring.reputation_score({"rating": 1, "surveys": 2}) > scoring.reputation_score({"rating": 1, "surveys": 50})
        assert scoring.reputation_score({"rating": 5, "surveys": 50}) == 1


# ------------------------------------------------------------------ kalite kapısı
class TestQuality:
    def rules(self, t):
        return {i.rule: i.severity for i in quality.check_tour(t, TODAY)}

    def test_clean_tour(self):
        assert self.rules(make_tour(prices={2: 1700, 4: 1500})) == {}

    @pytest.mark.parametrize("kw,rule,sev", [
        ({"prices": {4: 120}}, "fiyat_araligi", "hata"),
        ({"prices": {4: 2026}}, "fiyat_yil_gibi", "uyarı"),
        ({"prices": {2: 1200, 4: 1500}}, "oda_sirasi", "uyarı"),
        ({"start_date": date(2026, 1, 1)}, "gecmis_tarih", "hata"),
        ({"start_date": TODAY + timedelta(days=700)}, "uzak_tarih", "uyarı"),
        ({"days": 2}, "sure_araligi", "hata"),
        ({"days": 10, "end_date": TODAY + timedelta(days=30 + 19)}, "sure_tutarsiz", "uyarı"),
    ])
    def test_rules(self, kw, rule, sev):
        assert self.rules(make_tour(**kw)).get(rule) == sev

    def test_gate_quarantines_errors_and_flags_warnings(self):
        ok, warn, bad = make_tour(title="İyi"), make_tour(title="Uyarılı", prices={4: 2026}), make_tour(title="Kötü", prices={4: 50})
        publish, quarantine, issues = quality.gate([ok, warn, bad], TODAY)
        assert [t.title for t in publish] == ["İyi", "Uyarılı"] and [t.title for t in quarantine] == ["Kötü"]
        assert warn.quality_flags == ["fiyat_yil_gibi"] and ok.quality_flags == []
        assert {i["rule"] for i in issues} == {"fiyat_yil_gibi", "fiyat_araligi"}

    def test_source_outlier_needs_five_tours(self):
        base = [make_tour(title=f"T{i}", prices={4: 1500}) for i in range(5)]
        crazy = make_tour(title="Çılgın", prices={4: 15000})
        assert "kaynak_aykiri" not in {i.rule for i in quality.source_outliers(base[:3] + [crazy]).values()}
        assert crazy.id in quality.source_outliers(base + [crazy])


# ------------------------------------------------------------------ Diyanet kayıt defteri
class TestRegistry:
    @pytest.fixture
    def text(self):
        return fixture_text("registry_text.txt")

    def test_verify_by_tursab_number(self, text):
        ok, note = verify(text, "Herhangi Ad", "7593")
        assert ok and "7593" in note

    def test_verify_by_name(self, text):
        assert verify(text, "İbra Turizm", None)[0]
        assert verify(text, "Acve Turizm", None)[0]

    def test_unknown_agency(self, text):
        ok, note = verify(text, "Uydurma Kervan Turizm", "99999")
        assert not ok and "bulunamadı" in note

    def test_empty_registry(self):
        assert verify("", "Altınyol", "7593") == (False, None)

    def test_key_tokens_drop_generic_words(self):
        assert _key_tokens("Altınyol Turizm Seyahat Acentası Ltd. Şti.") == ["altinyol"]

    def test_parse_rows_from_pdf_text(self, monkeypatch, text):
        monkeypatch.setattr("umrebul.registry.pdf_text_pages", lambda c: [text])
        reg = parse_agency_pdf(b"%PDF")
        assert reg.count == 4 and [a.belge_no for a in reg.agencies] == ["7593", "12176", "4044", "9056"]


# ------------------------------------------------------------------ sınır (frontier)
class TestFrontier:
    @pytest.mark.parametrize("url,expected", [
        ("HTTPS://Ornek.Test/Umre?utm_source=x&b=2&a=1#bolum", "https://ornek.test/Umre?a=1&b=2"),
        ("https://ornek.test", "https://ornek.test/"),
        ("https://ornek.test/x?fbclid=1", "https://ornek.test/x"),
    ])
    def test_normalize_url(self, url, expected):
        assert normalize_url(url) == expected

    def test_dedupe_depth_and_limit(self):
        f = Frontier(["https://a.test/umre"], max_pages=3, max_depth=1)
        assert not f.add("https://a.test/umre#x", 1)          # aynı sayfa
        assert f.add("https://a.test/umre/1", 1)
        assert not f.add("https://a.test/umre/1/2", 2)        # derinlik aşıldı
        assert not f.add("https://baska.test/umre", 1)        # başka site
        assert f.add("https://a.test/umre/2", 1) and f.add("https://a.test/umre/3", 1)
        popped = [f.pop() for _ in range(5)]
        assert sum(p is not None for p in popped) == 3        # sayfa sınırı

    def test_pdfs_jump_the_queue_and_rules(self):
        f = Frontier(["https://a.test/"], allow=[r"/umre"], deny=[r"blog"])
        assert not f.add("https://a.test/hac", 1) and not f.add("https://a.test/umre-blog", 1)
        f.add("https://a.test/umre/1", 1)
        f.add("https://a.test/umre/brosur.pdf", 1)
        order = [f.pop().url for _ in range(3)]
        assert order == ["https://a.test/umre/brosur.pdf", "https://a.test/", "https://a.test/umre/1"]

    def test_rejects_non_http(self):
        assert not Frontier([]).add("mailto:a@b.c", 0, force=True)


# ------------------------------------------------------------------ acente beslemesi
class TestFeed:
    def test_valid_feed(self):
        tours, errors = parse_feed(fixture_bytes("feed_valid.json"), source_id="ornek", agency="Örnek")
        assert errors == [] and len(tours) == 2
        a = tours[0]
        assert a.prices == {2: 2050, 3: 1990, 4: 1890} and a.airline == "Türk Hava Yolları" and a.direct_flight
        assert a.mecca_hotel.distance_m == 150 and a.mecca_hotel.distance_source == "site"
        assert a.end_date == date(2026, 12, 3) and a.extractor == "besleme"
        assert {"vize", "ucak", "transfer", "rehber", "yemek"} <= set(a.features)
        b = tours[1]
        assert b.days == 16 and b.currency == "EUR"

    def test_invalid_rows_are_reported_not_fatal(self):
        tours, errors = parse_feed(fixture_bytes("feed_invalid.json"), source_id="x", agency="X")
        assert [t.title for t in tours] == ["10 Günlük Umre"]
        assert len(errors) == 4
        joined = " ".join(errors)
        for row_id in ("bad-url", "bad-dates", "no-price", "no-days"):
            assert row_id in joined

    @pytest.mark.parametrize("content", [b"{not json", json.dumps({"version": "2", "agency": "x", "tours": []}).encode()])
    def test_broken_feed(self, content):
        tours, errors = parse_feed(content, source_id="x", agency="X")
        assert tours == [] and errors and "okunamadı" in errors[0]
