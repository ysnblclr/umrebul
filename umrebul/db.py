"""SQLite kalıcılık katmanı.

Şema `PRAGMA user_version` ile sürümlenir; `MIGRATIONS` listesindeki adımlar sırayla ve yalnızca bir kez uygulanır.
WAL kipi sayesinde web sunucusu okurken tarama motoru (ayrı süreç) yazabilir.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path

from .config import DB_PATH
from .models import Tour


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


MIGRATIONS: list[str] = [
    # 1: temel şema
    """
    CREATE TABLE IF NOT EXISTS tours (
        id TEXT PRIMARY KEY, source_id TEXT NOT NULL, data TEXT NOT NULL, start_date TEXT,
        first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1
    );
    CREATE INDEX IF NOT EXISTS ix_tours_source ON tours(source_id, active);
    CREATE TABLE IF NOT EXISTS price_history (tour_id TEXT NOT NULL, seen_at TEXT NOT NULL, min_price_usd REAL);
    CREATE INDEX IF NOT EXISTS ix_ph_tour ON price_history(tour_id);
    CREATE TABLE IF NOT EXISTS source_status (
        source_id TEXT PRIMARY KEY, last_run TEXT, status TEXT, message TEXT, tour_count INTEGER, pages INTEGER, method TEXT
    );
    CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS reputation (source_id TEXT PRIMARY KEY, data TEXT NOT NULL, fetched_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS agencies (row INTEGER PRIMARY KEY, belge_no TEXT, text TEXT);
    """,
    # 2: tarama motoru
    """
    CREATE TABLE IF NOT EXISTS crawl_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL, finished_at TEXT,
        trigger TEXT NOT NULL, status TEXT NOT NULL, sources INTEGER DEFAULT 0, tours INTEGER DEFAULT 0, errors INTEGER DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS crawl_tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER NOT NULL, source_id TEXT NOT NULL,
        status TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT, duration_ms INTEGER,
        pages INTEGER DEFAULT 0, not_modified INTEGER DEFAULT 0, tours INTEGER DEFAULT 0, new INTEGER DEFAULT 0,
        changed INTEGER DEFAULT 0, removed INTEGER DEFAULT 0, quarantined INTEGER DEFAULT 0,
        methods TEXT, errors TEXT
    );
    CREATE INDEX IF NOT EXISTS ix_tasks_source ON crawl_tasks(source_id, id);
    CREATE TABLE IF NOT EXISTS fetch_log (
        url TEXT PRIMARY KEY, etag TEXT, last_modified TEXT, content_hash TEXT,
        last_status INTEGER, last_fetched TEXT
    );
    CREATE TABLE IF NOT EXISTS quality_issues (
        id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER, source_id TEXT NOT NULL, tour_title TEXT, tour_url TEXT,
        rule TEXT NOT NULL, severity TEXT NOT NULL, message TEXT, created_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS ix_qi_source ON quality_issues(source_id, id);
    CREATE TABLE IF NOT EXISTS alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, kind TEXT NOT NULL,
        source_id TEXT, message TEXT NOT NULL, read INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS source_state (
        source_id TEXT PRIMARY KEY, enabled_override INTEGER, paused_until TEXT,
        consecutive_failures INTEGER NOT NULL DEFAULT 0, last_success TEXT, last_task_id INTEGER
    );
    """,
    # 3: yarıda kalan çalıştırmaları tanımak için nabız (süreç tarama sırasında kapanırsa nabız durur)
    """
    ALTER TABLE crawl_runs ADD COLUMN heartbeat_at TEXT;
    """,
]

RUNNING = "sürüyor"
INTERRUPTED = "yarıda kaldı"   # süreç (ör. Docker konteyneri) tarama sırasında durdurulduysa


class DB:
    def __init__(self, path: Path | str = DB_PATH):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA busy_timeout=10000")
        self.migrate()

    def close(self) -> None:
        self.conn.close()

    # ------------------------------------------------------------ şema
    @property
    def version(self) -> int:
        return self.conn.execute("PRAGMA user_version").fetchone()[0]

    def migrate(self) -> int:
        with self.lock:
            v = self.version
            for i, script in enumerate(MIGRATIONS[v:], start=v + 1):
                self.conn.executescript(script)
                self.conn.execute(f"PRAGMA user_version={i}")
            self.conn.commit()
            return self.version

    def _q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(sql, args).fetchall()

    def _x(self, sql: str, args: tuple = ()) -> int:
        with self.lock:
            cur = self.conn.execute(sql, args)
            self.conn.commit()
            return cur.lastrowid

    # ------------------------------------------------------------ turlar
    def save_source_tours(self, source_id: str, tours: list[Tour]) -> dict:
        now = now_iso()
        with self.lock:
            cur = self.conn.cursor()
            prev = {r["id"]: (json.loads(r["data"]), r["active"]) for r in cur.execute(
                "SELECT id, data, active FROM tours WHERE source_id=?", (source_id,))}
            was_active = {tid for tid, (_, a) in prev.items() if a}
            cur.execute("UPDATE tours SET active=0 WHERE source_id=?", (source_id,))
            new = changed = 0
            seen = set()
            for t in tours:
                seen.add(t.id)
                data = t.model_dump_json()
                if t.id in prev:
                    old_price = prev[t.id][0].get("min_price_usd")
                    cur.execute("UPDATE tours SET data=?, start_date=?, last_seen=?, active=1 WHERE id=?",
                                (data, str(t.start_date or ""), now, t.id))
                    if old_price and t.min_price_usd and abs(old_price - t.min_price_usd) >= 1:
                        changed += 1
                        cur.execute("INSERT INTO price_history VALUES (?,?,?)", (t.id, now, t.min_price_usd))
                else:
                    new += 1
                    cur.execute("INSERT INTO tours VALUES (?,?,?,?,?,?,1)",
                                (t.id, source_id, data, str(t.start_date or ""), now, now))
                    cur.execute("INSERT INTO price_history VALUES (?,?,?)", (t.id, now, t.min_price_usd))
            self.conn.commit()
        return {"new": new, "price_changed": changed, "removed": len(was_active - seen), "total": len(tours)}

    def active_tours(self, source_id: str | None = None) -> list[dict]:
        sql = "SELECT id, data, first_seen, last_seen FROM tours WHERE active=1" + (" AND source_id=?" if source_id else "")
        out = []
        for r in self._q(sql, (source_id,) if source_id else ()):
            d = json.loads(r["data"])
            d["first_seen"], d["last_seen"] = r["first_seen"], r["last_seen"]
            out.append(d)
        return out

    def active_counts(self) -> dict[str, int]:
        return {r["source_id"]: r["n"] for r in self._q(
            "SELECT source_id, COUNT(*) n FROM tours WHERE active=1 GROUP BY source_id")}

    def price_history(self, tour_id: str) -> list[dict]:
        return [dict(r) for r in self._q(
            "SELECT seen_at, min_price_usd FROM price_history WHERE tour_id=? ORDER BY seen_at", (tour_id,))]

    def price_drops(self) -> dict[str, float]:
        """tour_id → önceki fiyattan düşüş (USD)."""
        last: dict[str, list[float]] = {}
        for r in self._q("SELECT tour_id, min_price_usd FROM price_history ORDER BY tour_id, seen_at"):
            if r["min_price_usd"] is not None:
                last.setdefault(r["tour_id"], []).append(r["min_price_usd"])
        return {tid: round(seq[-2] - seq[-1]) for tid, seq in last.items() if len(seq) >= 2 and seq[-1] < seq[-2]}

    # ------------------------------------------------------------ eski durum tablosu (arayüz uyumluluğu)
    def set_status(self, source_id: str, status: str, message: str = "", tour_count: int = 0, pages: int = 0, method: str = "") -> None:
        self._x("INSERT OR REPLACE INTO source_status VALUES (?,?,?,?,?,?,?)",
                (source_id, now_iso(), status, message[:500], tour_count, pages, method))

    def statuses(self) -> dict[str, dict]:
        return {r["source_id"]: dict(r) for r in self._q("SELECT * FROM source_status")}

    def set_meta(self, key: str, value) -> None:
        self._x("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, json.dumps(value, ensure_ascii=False)))

    def get_meta(self, key: str, default=None):
        r = self._q("SELECT value FROM meta WHERE key=?", (key,))
        return json.loads(r[0]["value"]) if r else default

    # ------------------------------------------------------------ itibar (Şikayetvar)
    def save_reputation(self, source_id: str, data: dict | None) -> None:
        self._x("INSERT OR REPLACE INTO reputation VALUES (?,?,?)",
                (source_id, json.dumps(data or {"missing": True}, ensure_ascii=False), now_iso()))

    def reputations(self) -> dict[str, dict]:
        out = {}
        for r in self._q("SELECT source_id, data FROM reputation"):
            d = json.loads(r["data"])
            if not d.get("missing"):
                out[r["source_id"]] = d
        return out

    # ------------------------------------------------------------ Diyanet kayıt defteri
    def save_registry(self, registry) -> None:
        with self.lock:
            self.conn.execute("DELETE FROM agencies")
            self.conn.executemany("INSERT INTO agencies VALUES (?,?,?)",
                                  [(a.row, a.belge_no, a.text) for a in registry.agencies])
            self.conn.commit()
        self.set_meta("registry_text", registry.fulltext)

    def registry_text(self) -> str:
        return self.get_meta("registry_text", "") or ""

    def agencies(self) -> list[dict]:
        return [dict(r) for r in self._q("SELECT * FROM agencies ORDER BY row")]

    # ------------------------------------------------------------ çalıştırmalar ve görevler
    def start_run(self, trigger: str) -> int:
        now = now_iso()
        return self._x("INSERT INTO crawl_runs (started_at, heartbeat_at, trigger, status) VALUES (?,?,?,?)",
                       (now, now, trigger, RUNNING))

    def heartbeat(self, run_id: int) -> None:
        self._x("UPDATE crawl_runs SET heartbeat_at=? WHERE id=? AND status=?", (now_iso(), run_id, RUNNING))

    def recover_interrupted(self, stale_seconds: float = 180, now: datetime | None = None) -> list[int]:
        """Nabzı `stale_seconds`tan uzun süredir atmayan "sürüyor" çalıştırmalarını kapatır.

        Süreç tarama sırasında öldüyse (konteyner durduruldu, bilgisayar kapandı) çalıştırma ve görevleri
        sonsuza dek "sürüyor" görünmesin. Başka bir süreçte gerçekten süren tarama nabız attığı için dokunulmaz.
        """
        now = now or datetime.now()
        cutoff = (now - timedelta(seconds=stale_seconds)).isoformat(timespec="seconds")
        stamp = now.isoformat(timespec="seconds")
        note = json.dumps(["tarama yarıda kesildi (uygulama kapandı)"], ensure_ascii=False)
        with self.lock:
            ids = [r[0] for r in self.conn.execute(
                "SELECT id FROM crawl_runs WHERE status=? AND COALESCE(heartbeat_at, started_at) < ?", (RUNNING, cutoff))]
            for run_id in ids:
                self.conn.execute("UPDATE crawl_tasks SET status=?, finished_at=?, errors=? WHERE run_id=? AND status=?",
                                  (INTERRUPTED, stamp, note, run_id, RUNNING))
                n, tours, errors = self.conn.execute(
                    "SELECT COUNT(*), COALESCE(SUM(tours), 0), COALESCE(SUM(status NOT IN ('ok','kısmi')), 0) "
                    "FROM crawl_tasks WHERE run_id=?", (run_id,)).fetchone()
                self.conn.execute("UPDATE crawl_runs SET status=?, finished_at=?, sources=?, tours=?, errors=? WHERE id=?",
                                  (INTERRUPTED, stamp, n, tours, errors, run_id))
            self.conn.commit()
        return ids

    def finish_run(self, run_id: int, status: str, sources: int, tours: int, errors: int) -> None:
        self._x("UPDATE crawl_runs SET finished_at=?, status=?, sources=?, tours=?, errors=? WHERE id=?",
                (now_iso(), status, sources, tours, errors, run_id))

    def start_task(self, run_id: int, source_id: str) -> int:
        return self._x("INSERT INTO crawl_tasks (run_id, source_id, status, started_at) VALUES (?,?,?,?)",
                       (run_id, source_id, RUNNING, now_iso()))

    def finish_task(self, task_id: int, **f) -> None:
        f.setdefault("finished_at", now_iso())
        if isinstance(f.get("errors"), list):
            f["errors"] = json.dumps(f["errors"][:20], ensure_ascii=False)
        if isinstance(f.get("methods"), list):
            f["methods"] = ",".join(f["methods"])
        cols = ", ".join(f"{k}=?" for k in f)
        self._x(f"UPDATE crawl_tasks SET {cols} WHERE id=?", (*f.values(), task_id))

    def runs(self, limit: int = 20) -> list[dict]:
        return [dict(r) for r in self._q("SELECT * FROM crawl_runs ORDER BY id DESC LIMIT ?", (limit,))]

    def tasks(self, run_id: int | None = None, source_id: str | None = None, limit: int = 50) -> list[dict]:
        where, args = [], []
        if run_id is not None:
            where.append("run_id=?"); args.append(run_id)
        if source_id:
            where.append("source_id=?"); args.append(source_id)
        sql = "SELECT * FROM crawl_tasks" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC LIMIT ?"
        out = []
        for r in self._q(sql, (*args, limit)):
            d = dict(r)
            d["errors"] = json.loads(d["errors"]) if d.get("errors") else []
            out.append(d)
        return out

    def last_attempts(self) -> dict[str, str]:
        """kaynak → son denemenin başlangıç zamanı (başarılı ya da değil).

        Yarıda kalan EN SON görev sayılmaz: uygulama tarama sırasında kapatıldıysa kaynak bir sonraki açılışta
        hemen yeniden taranır. Art arda ikinci kez yarıda kalırsa öncekisi sayılır; böylece süreci her seferinde
        çökerten bir kaynak sonsuz döngüye girmez, normal sıklığına döner.
        """
        return {r["source_id"]: r["started"] for r in self._q(
            "SELECT source_id, MAX(started_at) started FROM crawl_tasks t "
            "WHERE status != ? OR id < (SELECT MAX(id) FROM crawl_tasks t2 WHERE t2.source_id = t.source_id) "
            "GROUP BY source_id", (INTERRUPTED,))}

    def last_successful_task(self, source_id: str, before_id: int | None = None) -> dict | None:
        sql = "SELECT * FROM crawl_tasks WHERE source_id=? AND status IN ('ok','kısmi')"
        args: tuple = (source_id,)
        if before_id is not None:
            sql += " AND id<?"
            args += (before_id,)
        r = self._q(sql + " ORDER BY id DESC LIMIT 1", args)
        return dict(r[0]) if r else None

    # ------------------------------------------------------------ kaynak durumu (zamanlama, duraklatma)
    def source_state(self, source_id: str) -> dict:
        r = self._q("SELECT * FROM source_state WHERE source_id=?", (source_id,))
        return dict(r[0]) if r else {"source_id": source_id, "enabled_override": None, "paused_until": None,
                                    "consecutive_failures": 0, "last_success": None, "last_task_id": None}

    def source_states(self) -> dict[str, dict]:
        return {r["source_id"]: dict(r) for r in self._q("SELECT * FROM source_state")}

    def update_source_state(self, source_id: str, **f) -> None:
        st = self.source_state(source_id)
        st.update(f)
        self._x("INSERT OR REPLACE INTO source_state VALUES (?,?,?,?,?,?)",
                (source_id, st["enabled_override"], st["paused_until"], st["consecutive_failures"],
                 st["last_success"], st["last_task_id"]))

    # ------------------------------------------------------------ getirme kaydı (koşullu istek)
    def fetch_record(self, url: str) -> dict | None:
        r = self._q("SELECT * FROM fetch_log WHERE url=?", (url,))
        return dict(r[0]) if r else None

    def save_fetch_record(self, url: str, etag: str | None, last_modified: str | None, content_hash: str | None, status: int) -> None:
        self._x("INSERT OR REPLACE INTO fetch_log VALUES (?,?,?,?,?,?)", (url, etag, last_modified, content_hash, status, now_iso()))

    # ------------------------------------------------------------ kalite ve uyarılar
    def add_quality_issues(self, task_id: int | None, source_id: str, issues: list[dict]) -> None:
        if not issues:
            return
        with self.lock:
            self.conn.executemany(
                "INSERT INTO quality_issues (task_id, source_id, tour_title, tour_url, rule, severity, message, created_at) VALUES (?,?,?,?,?,?,?,?)",
                [(task_id, source_id, i.get("title"), i.get("url"), i["rule"], i["severity"], i.get("message"), now_iso()) for i in issues])
            self.conn.commit()

    def quality_issues(self, source_id: str | None = None, severity: str | None = None, limit: int = 200) -> list[dict]:
        where, args = [], []
        if source_id:
            where.append("source_id=?"); args.append(source_id)
        if severity:
            where.append("severity=?"); args.append(severity)
        sql = "SELECT * FROM quality_issues" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC LIMIT ?"
        return [dict(r) for r in self._q(sql, (*args, limit))]

    def add_alert(self, kind: str, message: str, source_id: str | None = None) -> int:
        # Aynı uyarı son 12 saatte okunmamış olarak duruyorsa tekrarlama
        since = (datetime.now() - timedelta(hours=12)).isoformat(timespec="seconds")
        dup = self._q("SELECT id FROM alerts WHERE kind=? AND IFNULL(source_id,'')=? AND message=? AND read=0 AND created_at>=?",
                      (kind, source_id or "", message, since))
        if dup:
            return dup[0]["id"]
        return self._x("INSERT INTO alerts (created_at, kind, source_id, message) VALUES (?,?,?,?)", (now_iso(), kind, source_id, message))

    def alerts(self, unread_only: bool = False, limit: int = 100) -> list[dict]:
        sql = "SELECT * FROM alerts" + (" WHERE read=0" if unread_only else "") + " ORDER BY id DESC LIMIT ?"
        return [dict(r) for r in self._q(sql, (limit,))]

    def mark_alert_read(self, alert_id: int | None = None) -> None:
        if alert_id is None:
            self._x("UPDATE alerts SET read=1")
        else:
            self._x("UPDATE alerts SET read=1 WHERE id=?", (alert_id,))
