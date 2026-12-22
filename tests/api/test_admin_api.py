"""Yönetim API'si: yetki, özet, kaynak işlemleri, çalıştırmalar, kalite, uyarılar, URL önizleme."""
import pytest

from tests.conftest import fixture_text
from umrebul import admin
from umrebul.engine import runner
from umrebul.fetcher import Blocked, Response


# ------------------------------------------------------------------ yetki
def test_localhost_allowed_without_token(client):
    assert client.get("/api/admin/overview").status_code == 200


def test_remote_forbidden_without_token(remote_client):
    r = remote_client.get("/api/admin/overview")
    assert r.status_code == 403 and "UMREBUL_ADMIN_TOKEN" in r.json()["detail"]


@pytest.mark.parametrize("host,nets,local", [
    ("127.0.0.1", "", True),
    ("::1", "", True),
    ("127.0.0.5", "", True),
    ("172.22.0.1", "", False),
    ("172.22.0.1", "172.16.0.0/12", True),          # Docker köprü ağı
    ("192.168.65.1", "172.16.0.0/12, 192.168.65.0/24", True),
    ("203.0.113.9", "172.16.0.0/12,192.168.65.0/24", False),
    ("172.22.0.1", "bozuk, ,172.16.0.0/12", True),  # hatalı parça atlanır
    ("testclient", "0.0.0.0/0", False),             # IP olmayan ad yerel sayılmaz
    (None, "0.0.0.0/0", False),
])
def test_is_local_client(host, nets, local):
    from umrebul.api import is_local_client, parse_nets
    assert is_local_client(host, parse_nets(nets)) is local


def test_docker_bridge_allowed_when_listed(seeded):
    from fastapi.testclient import TestClient

    from tests.conftest import TODAY
    from umrebul.api import create_app
    app = create_app(seeded, admin_token="", today=TODAY, local_nets="172.16.0.0/12")
    assert TestClient(app, client=("172.22.0.1", 50000)).get("/api/admin/overview").status_code == 200
    assert TestClient(app, client=("203.0.113.9", 50000)).get("/api/admin/overview").status_code == 403


def test_local_nets_from_env(seeded, monkeypatch):
    from fastapi.testclient import TestClient

    from tests.conftest import TODAY
    from umrebul.api import create_app
    monkeypatch.setenv("UMREBUL_LOCAL_NETS", "172.16.0.0/12")
    app = create_app(seeded, admin_token="", today=TODAY)
    assert TestClient(app, client=("172.22.0.1", 50000)).get("/api/admin/overview").status_code == 200


@pytest.mark.parametrize("headers,cookies,status", [
    ({}, {}, 401),
    ({"Authorization": "Bearer yanlis"}, {}, 401),
    ({"Authorization": "Bearer gizli-belirtec"}, {}, 200),
    ({}, {"umrebul_admin": "gizli-belirtec"}, 200),
])
def test_token_auth(token_client, headers, cookies, status):
    token_client.cookies.clear()
    for k, v in cookies.items():
        token_client.cookies.set(k, v)
    assert token_client.get("/api/admin/overview", headers=headers).status_code == status


def test_public_api_needs_no_token(token_client):
    assert token_client.get("/api/v1/search").status_code == 200


# ------------------------------------------------------------------ özet ve kaynaklar
def test_overview_counts(client, seeded):
    run = seeded.start_run("t")
    t1 = seeded.start_task(run, "hisar")
    seeded.finish_task(t1, status="ok", tours=3)
    t2 = seeded.start_task(run, "vahdet")
    seeded.finish_task(t2, status="engellendi")
    seeded.add_alert("engellendi", "Vahdet engellendi", "vahdet")
    o = client.get("/api/admin/overview").json()
    assert o["healthy"] == 1 and o["problem"] == 1 and o["unread_alerts"] == 1 and o["sources"] == 3
    assert o["active_tours"] == 6 and o["running"] is False


def test_sources_listing_with_schedule_and_trend(client, seeded):
    run = seeded.start_run("t")
    for n in (10, 12, 11):
        t = seeded.start_task(run, "hisar")
        seeded.finish_task(t, status="ok", tours=n)
    rows = {r["id"]: r for r in client.get("/api/admin/sources").json()}
    assert rows["hisar"]["trend"] == [10, 12, 11] and rows["hisar"]["last_task"]["tours"] == 11
    assert rows["hisar"]["schedule"]["due"] is False and rows["hisar"]["has_reputation"]
    assert rows["kapali"]["schedule"]["enabled"] is False


@pytest.mark.parametrize("action,check", [
    ("pause", lambda st: st["paused_until"] is not None),
    ("resume", lambda st: st["paused_until"] is None and st["consecutive_failures"] == 0),
    ("disable", lambda st: st["enabled_override"] == 0),
    ("enable", lambda st: st["enabled_override"] == 1),
])
def test_source_actions(client, seeded, action, check):
    seeded.update_source_state("hisar", consecutive_failures=3, paused_until="2999-01-01T00:00:00")
    r = client.post(f"/api/admin/sources/hisar/{action}")
    assert r.status_code == 200
    assert check(seeded.source_state("hisar"))


def test_pause_hours_validation(client):
    assert client.post("/api/admin/sources/hisar/pause", json={"hours": 0}).status_code == 422
    assert client.post("/api/admin/sources/hisar/pause", json={"hours": 2}).status_code == 200


def test_unknown_source_404(client):
    assert client.post("/api/admin/sources/yok/run").status_code == 404


def test_manual_run_starts_background_thread_and_conflicts(client, monkeypatch):
    started = []
    monkeypatch.setattr(runner, "prepare_context", lambda d, **kw: object())
    monkeypatch.setattr(runner, "run", lambda sources, ctx, d, trigger: started.append([s.id for s in sources]))
    r = client.post("/api/admin/sources/hisar/run")
    assert r.status_code == 200 and r.json()["sources"] == ["hisar"]
    assert runner._run_lock.acquire(blocking=False)
    try:
        assert client.post("/api/admin/run").status_code == 409
    finally:
        runner._run_lock.release()


def test_run_all_skips_disabled(client, monkeypatch):
    monkeypatch.setattr(runner, "prepare_context", lambda d, **kw: object())
    monkeypatch.setattr(runner, "run", lambda *a, **k: None)
    r = client.post("/api/admin/run")
    assert set(r.json()["sources"]) == {"hisar", "vahdet"}


# ------------------------------------------------------------------ çalıştırmalar, kalite, uyarılar
def test_runs_and_run_detail(client, seeded):
    run = seeded.start_run("zamanlayıcı")
    task = seeded.start_task(run, "hisar")
    seeded.finish_task(task, status="ok", tours=3, errors=["uyarı"])
    seeded.finish_run(run, "tamamlandı", 1, 3, 0)
    assert client.get("/api/admin/runs").json()[0]["trigger"] == "zamanlayıcı"
    d = client.get(f"/api/admin/runs/{run}").json()
    assert d["tasks"][0]["errors"] == ["uyarı"]
    assert client.get("/api/admin/runs/9999").status_code == 404


def test_quality_filter(client, seeded):
    seeded.add_quality_issues(None, "hisar", [{"rule": "fiyat_araligi", "severity": "hata"}, {"rule": "oda_sirasi", "severity": "uyarı"}])
    assert len(client.get("/api/admin/quality").json()) == 2
    assert [q["rule"] for q in client.get("/api/admin/quality", params={"severity": "hata"}).json()] == ["fiyat_araligi"]


def test_alerts_read(client, seeded):
    a = seeded.add_alert("tur_dususu", "Düşüş", "hisar")
    seeded.add_alert("engellendi", "Engel", "vahdet")
    client.post(f"/api/admin/alerts/{a}/read")
    assert len(client.get("/api/admin/alerts", params={"unread_only": True}).json()) == 1
    client.post("/api/admin/alerts/read-all")
    assert client.get("/api/admin/alerts", params={"unread_only": True}).json() == []


# ------------------------------------------------------------------ URL önizleme
def test_preview_extracts_without_saving(client, seeded, monkeypatch):
    html = fixture_text("sites/card_grid.html")
    monkeypatch.setattr("umrebul.engine.pipeline.fetch_page", lambda f, s, u: Response(u, 200, html.encode(), "text/html"))
    before = seeded.active_counts()
    r = client.post("/api/admin/preview", json={"url": "https://ornek.test/umre"})
    body = r.json()
    assert r.status_code == 200 and body["method"] == "kart" and body["count"] >= 2
    lux = next(t for t in body["tours"] if t["title"] == "10 Gün Lüks Umre Turu")
    assert lux["issues"] == [] and lux["prices_usd"]["4"] > 0
    assert seeded.active_counts() == before


def test_preview_blocked_and_invalid_url(client, monkeypatch):
    def blocked(f, s, u):
        raise Blocked("bot koruması (HTTP 403)")
    monkeypatch.setattr("umrebul.engine.pipeline.fetch_page", blocked)
    assert client.post("/api/admin/preview", json={"url": "https://x.test"}).status_code == 422
    assert client.post("/api/admin/preview", json={"url": "ftp://x.test"}).status_code == 422
