"""Veritabanı: göçler, tur kaydı (yeni/değişen/kalkan), fiyat geçmişi, uyarı tekrarı, kaynak durumu."""
import sqlite3
from datetime import timedelta

from tests.conftest import TODAY
from umrebul.db import DB, MIGRATIONS
from umrebul.models import Tour


def tour(i: int, price: float = 1500) -> Tour:
    t = Tour(id=f"t{i}", source_id="s", agency="A", title=f"Tur {i}", url="https://a.test",
             prices={4: price}, start_date=TODAY + timedelta(days=30))
    t.min_price_usd = price
    return t


def test_fresh_db_is_at_latest_version(db):
    assert db.version == len(MIGRATIONS)


def test_migrations_are_idempotent(tmp_path):
    p = tmp_path / "x.sqlite3"
    DB(p).close()
    d = DB(p)
    assert d.migrate() == len(MIGRATIONS)
    d.close()


def test_legacy_v0_database_is_upgraded_without_data_loss(tmp_path):
    p = tmp_path / "eski.sqlite3"
    c = sqlite3.connect(p)
    c.executescript("CREATE TABLE tours (id TEXT PRIMARY KEY, source_id TEXT NOT NULL, data TEXT NOT NULL, start_date TEXT,"
                    " first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);"
                    "INSERT INTO tours VALUES ('x','s','{\"id\":\"x\"}','', '2026-01-01','2026-01-01',1);")
    c.close()
    d = DB(p)
    assert d.version == len(MIGRATIONS)
    assert len(d.active_tours()) == 1
    assert d.runs() == []
    d.close()


def test_save_source_tours_counts_new_changed_removed(db):
    s1 = db.save_source_tours("s", [tour(1), tour(2)])
    assert s1 == {"new": 2, "price_changed": 0, "removed": 0, "total": 2}
    s2 = db.save_source_tours("s", [tour(1, 1400), tour(3)])
    assert s2 == {"new": 1, "price_changed": 1, "removed": 1, "total": 2}
    assert {t["id"] for t in db.active_tours()} == {"t1", "t3"}
    assert [h["min_price_usd"] for h in db.price_history("t1")] == [1500, 1400]
    assert db.price_drops() == {"t1": 100}
    assert db.active_counts() == {"s": 2}


def test_other_sources_untouched(db):
    db.save_source_tours("a", [tour(1)])
    t = tour(2)
    t.source_id = "b"
    db.save_source_tours("b", [t])
    db.save_source_tours("a", [])
    assert db.active_counts() == {"b": 1}


def test_runs_and_tasks(db):
    run = db.start_run("test")
    task = db.start_task(run, "s")
    db.finish_task(task, status="ok", tours=3, errors=["a", "b"], methods=["kart", "tablo"])
    db.finish_run(run, "tamamlandı", 1, 3, 0)
    t = db.tasks(run_id=run)[0]
    assert t["status"] == "ok" and t["errors"] == ["a", "b"] and t["methods"] == "kart,tablo"
    assert db.runs()[0]["status"] == "tamamlandı"
    assert db.last_successful_task("s")["id"] == task
    assert "s" in db.last_attempts()


def test_alert_dedupe_and_read(db):
    a = db.add_alert("engellendi", "X engellendi", "x")
    assert db.add_alert("engellendi", "X engellendi", "x") == a       # 12 saat içinde tekrar yok
    assert len(db.alerts(unread_only=True)) == 1
    db.mark_alert_read(a)
    assert db.alerts(unread_only=True) == []
    assert db.add_alert("engellendi", "X engellendi", "x") != a       # okunduktan sonra yeniden yazılır


def test_source_state_roundtrip(db):
    assert db.source_state("s")["consecutive_failures"] == 0
    db.update_source_state("s", consecutive_failures=2, paused_until="2030-01-01T00:00:00")
    db.update_source_state("s", enabled_override=0)
    st = db.source_state("s")
    assert (st["consecutive_failures"], st["paused_until"], st["enabled_override"]) == (2, "2030-01-01T00:00:00", 0)


def test_quality_issues_filtering(db):
    db.add_quality_issues(1, "s", [{"rule": "r1", "severity": "hata", "title": "T"}, {"rule": "r2", "severity": "uyarı"}])
    assert len(db.quality_issues()) == 2
    assert [q["rule"] for q in db.quality_issues(severity="hata")] == ["r1"]
    assert db.quality_issues(source_id="yok") == []


def test_meta_and_reputation(db):
    db.set_meta("k", {"a": [1, 2]})
    assert db.get_meta("k") == {"a": [1, 2]} and db.get_meta("yok", 5) == 5
    db.save_reputation("s", {"rating": 4.0})
    db.save_reputation("t", None)
    assert db.reputations() == {"s": {"rating": 4.0}}
