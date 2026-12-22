"""Genel API: arama filtreleri, sıralama, sayfalama, doğrulama, meta, acenteler, sağlık."""
import pytest

from tests.api.conftest import make_stale


def titles(r):
    assert r.status_code == 200, r.text
    return [t["title"] for t in r.json()["items"]]


def search(client, **params):
    return client.get("/api/v1/search", params=params)


def test_health(client):
    r = client.get("/health").json()
    assert r["ok"] and r["db_version"] >= 2 and r["active_tours"] == 6


def test_past_disabled_and_unknown_sources_hidden(client):
    got = titles(search(client))
    assert "Geçmiş Tur" not in got and "Görünmemeli" not in got
    assert len(got) == 4


def test_stale_tours_hidden(client, seeded):
    make_stale(seeded, "Lüks Yakın")
    assert "Lüks Yakın" not in titles(search(client))


def test_legacy_path_matches_v1(client):
    assert client.get("/api/search").json() == client.get("/api/v1/search").json()


@pytest.mark.parametrize("params,expected", [
    ({"city": "Ankara"}, {"Ankara Kalkışlı", "Tarihsiz Paket"}),     # kalkış şehri belirtilmeyen tur da gösterilir
    ({"month": "2026-11"}, {"Ucuz Servisli", "Lüks Yakın"}),
    ({"min_days": 14}, {"Ucuz Servisli", "Ankara Kalkışlı"}),
    ({"max_days": 9}, {"Tarihsiz Paket"}),
    ({"price_max": 1500}, {"Ucuz Servisli", "Ankara Kalkışlı"}),
    ({"price_min": 2000}, {"Lüks Yakın"}),
    ({"max_dist": 700}, {"Lüks Yakın", "Ankara Kalkışlı"}),
    ({"stars_min": 5}, {"Lüks Yakın"}),
    ({"airline": ["Pegasus", "AJet"]}, {"Ucuz Servisli", "Ankara Kalkışlı"}),
    ({"direct": "true"}, {"Ucuz Servisli", "Lüks Yakın"}),
    ({"first_city": "Medine"}, {"Lüks Yakın"}),
    ({"tag": ["Servisli", "Ekonomik"]}, {"Ucuz Servisli"}),
    ({"agency": "vahdet"}, {"Ankara Kalkışlı"}),
    ({"verified_only": "true"}, {"Ucuz Servisli", "Lüks Yakın", "Tarihsiz Paket"}),
    ({"top20": "true"}, {"Ucuz Servisli", "Lüks Yakın", "Tarihsiz Paket"}),
    ({"min_rep": 3.5}, {"Ucuz Servisli", "Lüks Yakın", "Tarihsiz Paket"}),
    ({"q": "lüks"}, {"Lüks Yakın"}),
    ({"date_from": "2026-11-15", "date_to": "2026-12-31"}, {"Lüks Yakın", "Ankara Kalkışlı"}),
])
def test_filters(client, params, expected):
    assert set(titles(search(client, **params))) == expected


@pytest.mark.parametrize("sort,first", [
    ("fiyat", "Ucuz Servisli"), ("mesafe", "Lüks Yakın"), ("tarih", "Ucuz Servisli"),
    ("kisa", "Tarihsiz Paket"), ("uzun", "Ankara Kalkışlı"),
    ("gecelik", "Ankara Kalkışlı"),   # 1500 $ / 19 gece ≈ 79 $ < 1200 $ / 14 gece ≈ 86 $
])
def test_sorts(client, sort, first):
    assert titles(search(client, sort=sort))[0] == first


def test_recommended_sort_is_by_score(client):
    items = search(client).json()["items"]
    scores = [t["score"] for t in items]
    assert scores == sorted(scores, reverse=True)
    assert all(abs(sum(t["score_parts"].values()) - t["score"]) < 0.2 for t in items)


def test_room_choice_changes_price_and_exactness(client):
    by = {t["title"]: t for t in search(client, room=2).json()["items"]}
    assert by["Lüks Yakın"]["price_usd"] == 3000 and by["Lüks Yakın"]["room_exact"]
    assert by["Ankara Kalkışlı"]["price_usd"] == 1500 and not by["Ankara Kalkışlı"]["room_exact"]
    assert by["Tarihsiz Paket"]["price_usd"] == 1700 and not by["Tarihsiz Paket"]["room_exact"]


def test_pagination(client):
    all_ = titles(search(client, sort="fiyat"))
    page2 = search(client, sort="fiyat", limit=2, offset=2).json()
    assert page2["total"] == 4 and [t["title"] for t in page2["items"]] == all_[2:4]


@pytest.mark.parametrize("params", [{"sort": "yok"}, {"profile": "yok"}, {"room": 9}, {"limit": 0}, {"offset": -1}])
def test_validation_errors(client, params):
    assert search(client, **params).status_code == 422


def test_response_enrichment(client):
    t = {t["title"]: t for t in search(client).json()["items"]}["Ucuz Servisli"]
    assert t["reputation"]["rating"] == 3.7 and t["size_rank"] == 1
    assert "raw_snippet" not in t and t["price_drop_usd"] is None


def test_price_drop_flag(client, seeded):
    from tests.api.conftest import TOURS
    cheaper = TOURS["hisar"][0].model_copy(update={"prices": {4: 1100, 2: 1400}, "min_price_usd": 1100})
    seeded.save_source_tours("hisar", [cheaper, *TOURS["hisar"][1:]])
    t = {t["title"]: t for t in search(client).json()["items"]}["Ucuz Servisli"]
    assert t["price_drop_usd"] == 100


def test_tour_detail_and_404(client):
    tid = search(client).json()["items"][0]["id"]
    r = client.get(f"/api/v1/tours/{tid}").json()
    assert r["id"] == tid and r["price_history"]
    assert client.get("/api/v1/tours/yok").status_code == 404


def test_meta(client):
    m = client.get("/api/v1/meta").json()
    assert m["cities"] == ["Ankara", "İstanbul"]
    assert m["airlines"] == ["AJet", "Pegasus", "Türk Hava Yolları"]
    assert m["months"] == ["2026-11", "2026-12"]
    assert [a["id"] for a in m["agencies"]] == ["hisar", "vahdet"] and m["agencies"][0]["tours"] == 3
    assert m["tour_count"] == 4 and m["last_crawl"] == "2026-10-13T09:00:00"


def test_agencies_and_sources(client):
    a = client.get("/api/v1/agencies").json()
    assert [r["id"] for r in a["items"]] == ["hisar", "vahdet"] and "resmi" in a["method"].lower()
    assert a["items"][0]["reputation"]["satisfaction"] == 70
    s = client.get("/api/v1/sources").json()
    assert {x["id"] for x in s} == {"hisar", "vahdet", "kapali"}


def test_static_pages_and_cache_header(client):
    for path in ("/", "/admin", "/static/lib.js", "/static/app.js"):
        r = client.get(path)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
    assert "cache-control" not in client.get("/api/v1/meta").headers


def test_openapi_documents_v1_only(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert "/api/v1/search" in paths and "/api/search" not in paths
