"""Sürekli çalışan tarama motoru: belirli aralıklarla zamanı gelen kaynakları tarar.

    umrebul worker --interval 60

Ctrl+C ile ya da `stop_event.set()` ile temiz kapanır (süren görevler tamamlanır).
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime

from ..sources import load_sources
from .runner import prepare_context, run
from .scheduler import due_sources

log = logging.getLogger(__name__)


def tick(db, *, workers: int = 4, now: datetime | None = None, ctx_kwargs: dict | None = None,
         only: list[str] | None = None) -> dict | None:
    """Bir zamanlayıcı adımı: zamanı gelen kaynak varsa tarar (`only`: yalnızca bu kimlikler). Taranacak yoksa None döner."""
    recovered = db.recover_interrupted(now=now)
    if recovered:
        log.info("yarıda kalmış çalıştırma kapatıldı: %s (kaynakları yeniden taranacak)", ", ".join(map(str, recovered)))
    due = [s for s in due_sources(load_sources(), db, now) if not only or s.id in only]
    if not due:
        return None
    log.info("zamanı gelen %d kaynak: %s", len(due), ", ".join(s.id for s in due))
    ctx = prepare_context(db, **(ctx_kwargs or {}))
    return run(due, ctx, db, trigger="zamanlayıcı", workers=workers)


def loop(db, *, interval: float = 60, workers: int = 4, stop_event: threading.Event | None = None,
         ctx_kwargs: dict | None = None) -> None:
    stop = stop_event or threading.Event()
    log.info("tarama motoru başladı (her %.0f sn kontrol)", interval)
    while not stop.is_set():
        try:
            result = tick(db, workers=workers, ctx_kwargs=ctx_kwargs)
            if result and result.get("started"):
                log.info("çalıştırma %s: %s, %s tur", result["run_id"], result["status"], result["tours"])
        except Exception:  # noqa: BLE001  motor tek bir hatada durmasın
            log.exception("zamanlayıcı adımı başarısız")
        stop.wait(interval)
    log.info("tarama motoru durdu")


def start_background(db, **kw) -> threading.Event:
    """Web sunucusu içinde arka plan iş parçacığı olarak başlatır; durdurmak için dönen olayı set edin."""
    stop = threading.Event()
    threading.Thread(target=loop, args=(db,), kwargs={**kw, "stop_event": stop}, name="umrebul-motor", daemon=True).start()
    return stop
