"""Yarıda kalan taramalardan kurtarma.

Senaryo: Docker Desktop'ta Stop'a basıldı ya da bilgisayar kapandı; süreç tarama sırasında öldü. Bir sonraki
açılışta o çalıştırma "sürüyor" görünmemeli, yarıda kalan kaynaklar hemen yeniden taranmalı, ama süreci her
seferinde çökerten bir kaynak sonsuz döngüye girmemeli.
"""
import threading
from datetime import datetime, timedelta

import pytest

from umrebul.db import DB, INTERRUPTED, MIGRATIONS, RUNNING
from umrebul.engine import runner, scheduler, worker
from umrebul.models import Source

BASE = "https://ornek.test"
GOOD = '<div><h3>{t} Umre</h3><p>10 Gün</p><p>15.11.2026 - 24.11.2026</p><p>4 Kişilik Oda 1.500 $</p></div>'


def src(i: str, **kw) -> Source:
    return Source(**{**dict(id=i, name=f"{i.title()} Turizm", base_url=BASE, start_urls=[f"{BASE}/{i}"],
                            follow_details=False), **kw})


def _age(db: DB, run_id: int, seconds: int) -> None:
    """Çalıştırmanın nabzını ve görevlerinin başlangıcını geçmişe çeker (süreç o an ölmüş gibi)."""
    old = (datetime.now() - timedelta(seconds=seconds)).isoformat(timespec="seconds")
    db._x("UPDATE crawl_runs SET started_at=?, heartbeat_at=? WHERE id=?", (old, old, run_id))
    db._x("UPDATE crawl_tasks SET started_at=? WHERE run_id=?", (old, run_id))


def _killed_run(db: DB, done: dict[str, int], running: list[str], age: int = 600) -> int:
    """Bazı görevleri bitmiş, bazıları "sürüyor" kalmış bir çalıştırma (süreç ölmüş)."""
    run_id = db.start_run("zamanlayıcı")
    for sid, tours in done.items():
        db.finish_task(db.start_task(run_id, sid), status="ok", tours=tours)
    for sid in running:
        db.start_task(run_id, sid)
    _age(db, run_id, age)
    return run_id


# ------------------------------------------------------------------ veritabanı
def test_migration_adds_heartbeat_column(db):
    cols = {r[1] for r in db.conn.execute("PRAGMA table_info(crawl_runs)")}
    assert "heartbeat_at" in cols and db.version == len(MIGRATIONS) >= 3


def test_v2_database_upgrades_and_old_running_rows_are_recovered(tmp_path):
    # v2 şemasında nabız yoktu: eski "sürüyor" satırları başlangıç zamanına göre değerlendirilir
    import sqlite3
    path = tmp_path / "v2.sqlite3"
    con = sqlite3.connect(path)
    for script in MIGRATIONS[:2]:
        con.executescript(script)
    con.execute("PRAGMA user_version=2")
    con.execute("INSERT INTO crawl_runs (started_at, trigger, status) VALUES ('2026-10-13T10:00:00','zamanlayıcı','sürüyor')")
    con.execute("INSERT INTO crawl_tasks (run_id, source_id, status, started_at) VALUES (1,'a','sürüyor','2026-10-13T10:00:00')")
    con.commit()
    con.close()
    d = DB(path)
    try:
        assert d.version == len(MIGRATIONS)
        assert d.recover_interrupted(now=datetime(2026, 10, 13, 11, 0)) == [1]
        assert d.runs()[0]["status"] == INTERRUPTED and d.tasks()[0]["status"] == INTERRUPTED
    finally:
        d.close()


def test_recover_closes_stale_run_and_its_running_tasks(db):
    run_id = _killed_run(db, {"a": 4, "b": 2}, ["c", "d"])
    assert db.recover_interrupted() == [run_id]
    run = db.runs()[0]
    assert run["status"] == INTERRUPTED and run["finished_at"]
    assert (run["sources"], run["tours"], run["errors"]) == (4, 6, 2)
    tasks = {t["source_id"]: t for t in db.tasks(run_id=run_id)}
    assert tasks["a"]["status"] == "ok" and tasks["b"]["status"] == "ok"      # bitenlere dokunulmaz
    assert tasks["c"]["status"] == INTERRUPTED and "yarıda" in tasks["c"]["errors"][0]
    assert db.recover_interrupted() == []                                       # ikinci kez bir şey yapmaz


def test_recover_leaves_live_run_alone(db):
    # Başka bir süreçte (ör. tara.bat) süren tarama nabız atıyor: dokunulmamalı
    run_id = db.start_run("elle")
    db.start_task(run_id, "a")
    assert db.recover_interrupted() == []
    assert db.runs()[0]["status"] == RUNNING


def test_heartbeat_keeps_long_run_alive(db):
    run_id = _killed_run(db, {}, ["a"], age=3600)    # bir saat önce başladı
    db.heartbeat(run_id)                             # ama nabız şimdi atıyor
    assert db.recover_interrupted() == []


def test_heartbeat_does_not_touch_finished_run(db):
    run_id = db.start_run("elle")
    db.finish_run(run_id, "tamamlandı", 0, 0, 0)
    before = db.runs()[0]["heartbeat_at"]
    db.heartbeat(run_id)
    assert db.runs()[0]["heartbeat_at"] == before and db.runs()[0]["status"] == "tamamlandı"


@pytest.mark.parametrize("stale,expected", [(60, True), (900, False)])
def test_stale_threshold(db, stale, expected):
    run_id = _killed_run(db, {}, ["a"], age=600)
    assert (db.recover_interrupted(stale_seconds=stale) == [run_id]) is expected


# ------------------------------------------------------------------ zamanlama
def _two_runs(db, prev_age: int) -> None:
    first = db.start_run("zamanlayıcı")
    db.finish_task(db.start_task(first, "a"), status="ok", tours=3)
    db.finish_task(db.start_task(first, "b"), status="ok", tours=3)
    _age(db, first, prev_age)
    _killed_run(db, {"a": 3}, ["b"], age=300)            # beş dakika önceki tarama b'de yarıda kaldı
    db.recover_interrupted()


def test_interrupted_source_is_retried_immediately(db):
    _two_runs(db, prev_age=7 * 3600)                     # önceki tarama 7 saat önce: ikisinin de zamanı gelmişti
    sources = [src("a", frequency_hours=6), src("b", frequency_hours=6)]
    due = [s.id for s in scheduler.due_sources(sources, db, datetime.now())]
    assert due == ["b"]                                  # a az önce tarandı; b'nin yarıda kalan denemesi sayılmaz


def test_interrupted_attempt_does_not_reset_clock(db):
    # Yarıda kalan deneme "deneme" sayılmaz: b, bir saat önceki başarılı taramasına göre zamanlanır
    _two_runs(db, prev_age=3600)
    st = scheduler.status_of(src("b", frequency_hours=6), {}, db.last_attempts()["b"], datetime.now())
    assert st["due"] is False
    assert datetime.fromisoformat(st["next_due"]) - datetime.now() > timedelta(hours=4, minutes=50)


def test_source_interrupted_twice_returns_to_normal_frequency(db):
    # Süreci her seferinde çökerten bir kaynak sonsuz döngüye girmesin
    for age in (900, 300):
        _killed_run(db, {}, ["a"], age=age)
        db.recover_interrupted()
    due = scheduler.due_sources([src("a", frequency_hours=6)], db, datetime.now())
    assert due == []


def test_first_ever_interrupted_source_is_due(db):
    _killed_run(db, {}, ["a"], age=300)
    db.recover_interrupted()
    assert [s.id for s in scheduler.due_sources([src("a")], db, datetime.now())] == ["a"]


# ------------------------------------------------------------------ çalıştırıcı ve motor
def test_worker_tick_recovers_then_rescans(site, ctx, db, sources_file, monkeypatch):
    sources_file([src("a").model_dump()])
    site.routes[f"{BASE}/a"] = GOOD.format(t="Tur1") + GOOD.format(t="Tur2")
    killed = _killed_run(db, {}, ["a"], age=600)
    monkeypatch.setattr(worker, "prepare_context", lambda d, **kw: ctx)
    result = worker.tick(db)
    assert result["started"] and result["tasks"][0]["source_id"] == "a" and result["tours"] == 2
    runs = {r["id"]: r["status"] for r in db.runs()}
    assert runs[killed] == INTERRUPTED and runs[result["run_id"]] == "tamamlandı"


def test_run_beats_heartbeat_while_working(site, ctx, db, monkeypatch):
    monkeypatch.setattr(runner, "HEARTBEAT_SECONDS", 0.01)
    started = threading.Event()
    release = threading.Event()
    real = runner.run_source

    def slow(s, c):
        started.set()
        release.wait(2)
        return real(s, c)

    monkeypatch.setattr(runner, "run_source", slow)
    site.routes[f"{BASE}/a"] = GOOD.format(t="Tur1")
    t = threading.Thread(target=runner.run, args=([src("a")], ctx, db))
    t.start()
    try:
        assert started.wait(2)
        first = db.runs()[0]["heartbeat_at"]
        _age(db, db.runs()[0]["id"], 600)                    # nabzı zorla eskit
        deadline = datetime.now() + timedelta(seconds=2)
        while db.runs()[0]["heartbeat_at"] <= first and datetime.now() < deadline:
            threading.Event().wait(0.02)
        assert db.recover_interrupted() == []                # nabız yeniden attı, kurtarılacak bir şey yok
    finally:
        release.set()
        t.join(5)
    assert db.runs()[0]["status"] == "tamamlandı"


def test_keyboard_interrupt_closes_run(site, ctx, db, monkeypatch):
    def stop(s, c):
        raise KeyboardInterrupt
    monkeypatch.setattr(runner, "_execute", lambda s, c, d, r: stop(s, c))
    with pytest.raises(KeyboardInterrupt):
        runner.run([src("a")], ctx, db)
    assert db.runs()[0]["status"] == INTERRUPTED and db.runs()[0]["finished_at"]
    assert not runner._run_lock.locked()


def test_admin_overview_does_not_count_interrupted_as_problem(db):
    from fastapi.testclient import TestClient

    from tests.conftest import TODAY
    from umrebul.api import create_app
    _killed_run(db, {"a": 3}, ["b"])
    db.recover_interrupted()
    app = create_app(db, admin_token="", today=TODAY, local_nets="")
    body = TestClient(app, client=("127.0.0.1", 1)).get("/api/admin/overview").json()
    assert body["problem"] == 0


def test_admin_panel_recovers_stale_run_on_load(db):
    from fastapi.testclient import TestClient

    from tests.conftest import TODAY
    from umrebul.api import create_app
    killed = _killed_run(db, {"a": 3}, ["b"])
    client = TestClient(create_app(db, admin_token="", today=TODAY, local_nets=""), client=("127.0.0.1", 1))
    assert client.get("/api/admin/overview").json()["last_run"]["status"] == INTERRUPTED
    assert {r["id"]: r["status"] for r in db.runs()}[killed] == INTERRUPTED
