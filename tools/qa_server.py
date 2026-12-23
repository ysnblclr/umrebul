"""QA için tek komutla açılan sunucu. Ağa çıkmaz: başlangıç veritabanının tarihleri bugüne kaydırılmış geçici kopyasıyla çalışır.

    python tools/qa_server.py [--port 8840] [--host 127.0.0.1]

    /          sunuculu sürüm (Docker'daki uygulama)     /admin   yönetim paneli
    /yayin/    sunucusuz sürüm (Spacefast'e giden dosyalar, aynı güvenlik başlıklarıyla)
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from umrebul.api import create_app  # noqa: E402
from umrebul.db import DB  # noqa: E402
from umrebul.export import HEADERS, export_site  # noqa: E402

SEED = ROOT / "docker" / "seed" / "umrebul.sqlite3"


def fresh_copy(target: Path, now: datetime | None = None) -> DB:
    """Başlangıç verisini, sanki az önce taranmış gibi gösterir (tur tarihleri de aynı kadar ötelenir)."""
    now = now or datetime.now()
    shutil.copyfile(SEED, target)
    db = DB(target)
    newest = datetime.fromisoformat(db.conn.execute("SELECT max(last_seen) FROM tours").fetchone()[0])
    shift = timedelta(days=(now.date() - newest.date()).days)
    for r in db.conn.execute("SELECT id, data FROM tours").fetchall():
        d = json.loads(r["data"])
        for k in ("start_date", "end_date"):
            if d.get(k):
                d[k] = (date.fromisoformat(d[k]) + shift).isoformat()
        db.conn.execute("UPDATE tours SET data=?, start_date=?, last_seen=? WHERE id=?",
                        (json.dumps(d, ensure_ascii=False), d.get("start_date"), now.isoformat(timespec="seconds"), r["id"]))
    db.conn.commit()
    db.set_meta("last_crawl", now.astimezone().isoformat(timespec="seconds"))
    return db


def block_network() -> None:
    """Yönetim panelinden tarama başlatılsa bile gerçek acente sitelerine istek çıkmasın."""
    import socket

    from umrebul.engine import render

    def refuse(address, *args, **kwargs):
        raise OSError(f"QA sunucusu ağa çıkmaz: {address[0]}")

    def no_browser(*args, **kwargs):
        raise render.RenderUnavailable("QA sunucusu ağa çıkmaz")

    socket.create_connection = refuse
    render.render = no_browser  # Chromium ayrı süreçtir, yukarıdaki engel onu kapsamaz


def build_app(workdir: Path):
    from starlette.staticfiles import StaticFiles

    db = fresh_copy(workdir / "qa.sqlite3")
    export_site(db, workdir / "yayin")
    app = create_app(db, scheduler=False)
    app.mount("/yayin", StaticFiles(directory=workdir / "yayin", html=True), name="yayin")

    @app.middleware("http")
    async def published_headers(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/yayin"):
            response.headers.update(HEADERS)
        return response

    return app


if __name__ == "__main__":
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8840)
    ap.add_argument("--host", default="127.0.0.1", help="konteynerde 0.0.0.0")
    args = ap.parse_args()
    block_network()
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            uvicorn.run(build_app(Path(tmp)), host=args.host, port=args.port, log_level="warning")
    except (sqlite3.Error, RuntimeError) as e:
        raise SystemExit(f"QA sunucusu açılamadı: {e}")
