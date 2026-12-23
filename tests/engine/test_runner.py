"""Çalıştırıcı, sağlık, zamanlayıcı ve motor döngüsü."""
import threading
from datetime import datetime, timedelta

import pytest

from tests.conftest import fixture_text
from umrebul.engine import health, runner, scheduler, worker
from umrebul.models import Source

BASE = "https://ornek.test"
NOW = datetime(2026, 10, 13, 12, 0, 0)


def src(i="ornek", **kw) -> Source:
    base = dict(id=i, name=f"{i.title()} Turizm", base_url=BASE, start_urls=[f"{BASE}/{i}"], follow_details=False)
    return Source(**{**base, **kw})


GOOD = ('<div><h3>{t} Umre</h3><p>10 Gün</p><p>15.11.2026 - 24.11.2026</p><p>4 Kişilik Oda 1.500 $</p></div>')


def tours_html(n: int) -> str:
    return "".join(GOOD.format(t=f"Tur{i}") for i in range(n))


# ------------------------------------------------------------------ çalıştırıcı
def test_run_records_everything(site, ctx, db):
    site.routes.update({f"{BASE}/a": tours_html(3), f"{BASE}/b": (403, "Just a moment", {"cf-mitigated": "x"})})
    seen = []
    result = runner.run([src("a"), src("b")], ctx, db, trigger="test", workers=2, on_task=seen.append)
    assert result["status"] == "kısmen tamamlandı" and result["tours"] == 3 and result["errors"] == 1
    assert {s.source_id for s in seen} == {"a", "b"}
    run = db.runs()[0]
    assert run["trigger"] == "test" and run["sources"] == 2
    tasks = {t["source_id"]: t for t in db.tasks(run_id=run["id"])}
    assert tasks["a"]["status"] == "ok" and tasks["a"]["new"] == 3 and tasks["a"]["duration_ms"] is not None
    assert tasks["b"]["status"] == "engellendi"
    assert db.active_counts() == {"a": 3}
    assert db.statuses()["a"]["status"] == "ok"
    assert any(a["kind"] == "engellendi" for a in db.alerts())


def test_failed_crawl_keeps_previous_tours(site, ctx, db):
    site.routes[f"{BASE}/a"] = tours_html(3)
    runner.run([src("a")], ctx, db)
    site.routes[f"{BASE}/a"] = (500, "çöktü")
    ctx.sleep = lambda s: None
    runner.run([src("a")], ctx, db)
    assert db.active_counts() == {"a": 3}                      # eski turlar silinmedi
    assert db.tasks(source_id="a")[0]["status"] == "hata"


def test_unexpected_exception_is_contained(site, ctx, db, monkeypatch):
    def boom(src, ctx):
        raise RuntimeError("beklenmedik")
    monkeypatch.setattr(runner, "run_source", boom)
    result = runner.run([src("a")], ctx, db)
    assert result["status"] == "başarısız"
    assert "beklenmedik" in db.tasks()[0]["errors"][0]


def test_concurrent_runs_are_rejected(ctx, db):
    assert runner._run_lock.acquire(blocking=False)
    try:
        assert runner.run([src("a")], ctx, db) == {"started": False, "message": "Başka bir tarama sürüyor"}
    finally:
        runner._run_lock.release()


def test_quarantine_and_warnings_are_recorded(site, ctx, db):
    feed = {"version": "1", "agency": "A", "tours": [
        {"id": "1", "title": "Normal Umre", "url": "https://a.test/1", "start_date": "2026-11-15", "days": 10, "prices": {"4": 1500}},
        {"id": "2", "title": "Ucuz Umre", "url": "https://a.test/2", "start_date": "2026-11-15", "days": 10, "prices": {"4": 90}},
        {"id": "3", "title": "Yıl Fiyatlı Umre", "url": "https://a.test/3", "start_date": "2026-11-15", "days": 10, "prices": {"4": 2026}},
    ]}
    site.routes[f"{BASE}/f.json"] = (200, __import__("json").dumps(feed), {"content-type": "application/json"})
    runner.run([src("a", type="feed", start_urls=[f"{BASE}/f.json"])], ctx, db)
    task = db.tasks(source_id="a")[0]
    assert task["tours"] == 2 and task["quarantined"] == 1
    issues = {q["rule"]: q for q in db.quality_issues(source_id="a")}
    assert issues["fiyat_araligi"]["severity"] == "hata" and issues["fiyat_araligi"]["tour_title"] == "Ucuz Umre"
    assert issues["fiyat_yil_gibi"]["severity"] == "uyarı"
    saved = {t["title"]: t for t in db.active_tours("a")}
    assert set(saved) == {"Normal Umre", "Yıl Fiyatlı Umre"}
    assert saved["Yıl Fiyatlı Umre"]["quality_flags"] == ["fiyat_yil_gibi"]


# ------------------------------------------------------------------ sağlık
class TestHealth:
    def finish(self, db, sid, status, tours):
        run = db.start_run("t")
        task = db.start_task(run, sid)
        db.finish_task(task, status=status, tours=tours)
        return task

    def test_drop_alert(self, db):
        t1 = self.finish(db, "s", "ok", 20)
        health.evaluate(db, "s", "S", t1, "ok", 20, NOW)
        t2 = self.finish(db, "s", "ok", 5)
        assert health.evaluate(db, "s", "S", t2, "ok", 5, NOW) == ["tur_dususu"]

    def test_small_sources_dont_trigger_drop(self, db):
        t1 = self.finish(db, "s", "ok", 3)
        health.evaluate(db, "s", "S", t1, "ok", 3, NOW)
        t2 = self.finish(db, "s", "ok", 1)
        assert health.evaluate(db, "s", "S", t2, "ok", 1, NOW) == []

    def test_pause_after_three_failures_and_recovery(self, db):
        kinds = []
        for i in range(4):
            t = self.finish(db, "s", "hata", 0)
            kinds.append(health.evaluate(db, "s", "S", t, "hata", 0, NOW))
        assert kinds[:2] == [[], []] and kinds[2] == ["duraklatildi"]
        st = db.source_state("s")
        assert st["consecutive_failures"] == 4
        assert st["paused_until"] == (NOW + timedelta(hours=health.pause_hours(4))).isoformat(timespec="seconds")
        t = self.finish(db, "s", "ok", 10)
        health.evaluate(db, "s", "S", t, "ok", 10, NOW)
        assert db.source_state("s")["consecutive_failures"] == 0 and db.source_state("s")["paused_until"] is None

    @pytest.mark.parametrize("n,hours", [(3, 2), (4, 4), (5, 8), (9, 48), (20, 48)])
    def test_pause_hours(self, n, hours):
        assert health.pause_hours(n) == hours

    def test_tours_disappeared_alert(self, db):
        t1 = self.finish(db, "s", "ok", 8)
        health.evaluate(db, "s", "S", t1, "ok", 8, NOW)
        t2 = self.finish(db, "s", "tur bulunamadı", 0)
        assert "tur_yok" in health.evaluate(db, "s", "S", t2, "tur bulunamadı", 0, NOW)


# ------------------------------------------------------------------ zamanlayıcı
class TestScheduler:
    def test_never_crawled_is_due(self, db):
        assert [s.id for s in scheduler.due_sources([src("a")], db, NOW)] == ["a"]

    def test_frequency(self, db):
        run = db.start_run("t")
        db.start_task(run, "a")
        db.conn.execute("UPDATE crawl_tasks SET started_at=?", ((NOW - timedelta(hours=5)).isoformat(),))
        db.conn.commit()
        assert scheduler.due_sources([src("a", frequency_hours=6)], db, NOW) == []
        assert len(scheduler.due_sources([src("a", frequency_hours=4)], db, NOW)) == 1

    def test_paused_and_disabled(self, db):
        db.update_source_state("a", paused_until=(NOW + timedelta(hours=1)).isoformat())
        db.update_source_state("b", enabled_override=0)
        db.update_source_state("c", enabled_override=1)
        due = [s.id for s in scheduler.due_sources([src("a"), src("b"), src("c", enabled=False)], db, NOW)]
        assert due == ["c"]                                           # yönetim panelindeki karar önceliklidir

    def test_status_of_reports_next_due(self):
        st = scheduler.status_of(src("a", frequency_hours=6), {}, (NOW - timedelta(hours=2)).isoformat(), NOW)
        assert st["due"] is False and st["next_due"] == (NOW + timedelta(hours=4)).isoformat(timespec="seconds")


# ------------------------------------------------------------------ motor döngüsü
def test_worker_tick_runs_only_due_sources(site, ctx, db, sources_file, monkeypatch):
    sources_file([src("a").model_dump(), src("b").model_dump()])
    db.update_source_state("b", paused_until="2999-01-01T00:00:00")
    site.routes[f"{BASE}/a"] = tours_html(2)
    monkeypatch.setattr(worker, "prepare_context", lambda d, **kw: ctx)
    result = worker.tick(db)
    assert result["sources"] == 1 and result["tasks"][0]["source_id"] == "a"
    assert worker.tick(db) is None                                # artık zamanı gelen yok


def test_worker_tick_can_be_limited_to_sources(site, ctx, db, sources_file, monkeypatch):
    sources_file([src("a").model_dump(), src("b").model_dump()])
    site.routes[f"{BASE}/a"] = tours_html(2)
    seen = {}
    monkeypatch.setattr(worker, "prepare_context", lambda d, **kw: seen.update(kw) or ctx)
    assert worker.tick(db, only=["yok"]) is None
    result = worker.tick(db, only=["a"], ctx_kwargs={"use_cache": False})
    assert [t["source_id"] for t in result["tasks"]] == ["a"] and seen == {"use_cache": False}


def test_worker_loop_stops_cleanly(db, monkeypatch, sources_file):
    sources_file([])
    stop = threading.Event()
    calls = []
    monkeypatch.setattr(worker, "tick", lambda d, **kw: calls.append(1) or stop.set())
    worker.loop(db, interval=0.01, stop_event=stop)
    assert calls == [1]
