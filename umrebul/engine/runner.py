"""Bir tarama çalıştırmasını yürütür: görevleri paralel çalıştırır, sonuçları kaydeder, sağlığı değerlendirir.

Kural: başarısız bir görev (engellendi / hata / tur bulunamadı) önceki turları SİLMEZ. Site geçici olarak
erişilemiyorsa kullanıcı eski ama büyük olasılıkla geçerli turları görmeye devam eder; API, 72 saatten
uzun süredir görülmeyen turları zaten gizler.
"""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from .. import normalize
from ..config import DIYANET_AGENCY_LIST_URL
from ..fetcher import prune_cache
from ..models import Source
from ..registry import parse_agency_pdf
from . import health
from .pipeline import OK_STATUSES, Context, TaskResult, run_source

log = logging.getLogger(__name__)
_run_lock = threading.Lock()   # aynı süreçte iki çalıştırma üst üste binmesin
HEARTBEAT_SECONDS = 30         # recover_interrupted 180 sn bekler: 6 nabız kaçarsa çalıştırma yarıda kalmış sayılır


@dataclass
class TaskSummary:
    source_id: str
    name: str
    status: str
    tours: int
    new: int
    changed: int
    removed: int
    quarantined: int
    pages: int
    not_modified: int
    duration_ms: int
    errors: list[str]
    alerts: list[str]


def prepare_context(db, **kw) -> Context:
    """Kur ve Diyanet kayıt defteri hazır bir bağlam (ağ gerektirir; testlerde Context doğrudan kurulur)."""
    ctx = Context(rates={}, db=db, **kw)
    pruned = prune_cache(ctx.cache_dir)
    if pruned["removed"]:
        log.info("önbellek temizlendi: %d dosya, %.1f MB", pruned["removed"], pruned["freed_bytes"] / 1e6)
    with ctx.fetcher() as f:
        last = db.get_meta("registry_updated")
        stale = not last or (datetime.now() - datetime.fromisoformat(last)).days >= 7
        if stale or not db.registry_text():
            try:
                reg = parse_agency_pdf(f.get(DIYANET_AGENCY_LIST_URL).content)
                if reg.agencies:
                    db.save_registry(reg)
                    db.set_meta("registry", {"count": reg.count, "url": DIYANET_AGENCY_LIST_URL})
                    db.set_meta("registry_updated", datetime.now().isoformat(timespec="seconds"))
            except Exception as e:  # noqa: BLE001
                log.warning("Diyanet yetkili acente listesi alınamadı: %s", e)
        rates, rate_src = normalize.fetch_rates(f)
    db.set_meta("rates", {"rates": rates, "source": rate_src})
    ctx.rates = rates
    ctx.registry_text = db.registry_text()
    return ctx


def run(sources: list[Source], ctx: Context, db, *, trigger: str = "elle", workers: int = 6,
        on_task: Callable[[TaskSummary], None] | None = None) -> dict:
    if not _run_lock.acquire(blocking=False):
        return {"started": False, "message": "Başka bir tarama sürüyor"}
    try:
        return _run(sources, ctx, db, trigger, workers, on_task)
    finally:
        _run_lock.release()


def _heartbeat(db, run_id: int, stop: threading.Event, every: float) -> None:
    while not stop.wait(every):
        try:
            db.heartbeat(run_id)
        except Exception:  # noqa: BLE001  nabız hatası taramayı durdurmasın
            log.exception("nabız yazılamadı")


def _run(sources, ctx, db, trigger, workers, on_task) -> dict:
    run_id = db.start_run(trigger)
    summaries: list[TaskSummary] = []
    stop = threading.Event()
    threading.Thread(target=_heartbeat, args=(db, run_id, stop, HEARTBEAT_SECONDS), name="umrebul-nabiz",
                     daemon=True).start()
    try:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            futures = {ex.submit(_execute, src, ctx, db, run_id): src for src in sources}
            for fut in as_completed(futures):
                s = fut.result()
                summaries.append(s)
                if on_task:
                    on_task(s)
    except BaseException:
        # Ctrl+C ya da beklenmedik hata: çalıştırma "sürüyor" kalmasın, o ana kadarki sonuçlarla kapansın
        db.finish_run(run_id, "yarıda kaldı", len(summaries), sum(s.tours for s in summaries),
                      sum(1 for s in summaries if s.status not in OK_STATUSES))
        raise
    finally:
        stop.set()
    errors = sum(1 for s in summaries if s.status not in OK_STATUSES)
    total = sum(s.tours for s in summaries)
    status = "tamamlandı" if not errors else ("kısmen tamamlandı" if errors < len(summaries) else "başarısız")
    db.finish_run(run_id, status, len(summaries), total, errors)
    db.set_meta("last_crawl", datetime.now().astimezone().isoformat(timespec="seconds"))  # ziyaretçi başka saat diliminde olabilir
    return {"started": True, "run_id": run_id, "status": status, "sources": len(summaries), "tours": total,
            "errors": errors, "tasks": [s.__dict__ for s in summaries]}


def _execute(src: Source, ctx: Context, db, run_id: int) -> TaskSummary:
    task_id = db.start_task(run_id, src.id)
    t0 = time.monotonic()
    try:
        res = run_source(src, ctx)
    except Exception as e:  # noqa: BLE001  tek kaynağın beklenmedik hatası çalıştırmayı düşürmesin
        log.exception("görev hatası: %s", src.id)
        res = TaskResult(status="hata", errors=[f"{type(e).__name__}: {e}"])
    duration = int((time.monotonic() - t0) * 1000)

    stats = {"new": 0, "price_changed": 0, "removed": 0, "total": 0}
    if res.status in OK_STATUSES and res.tours:
        stats = db.save_source_tours(src.id, res.tours)
    db.add_quality_issues(task_id, src.id, res.issues)
    db.finish_task(task_id, status=res.status, duration_ms=duration, pages=res.pages, not_modified=res.not_modified,
                   tours=len(res.tours), new=stats["new"], changed=stats["price_changed"], removed=stats["removed"],
                   quarantined=len(res.quarantined), methods=res.methods, errors=res.errors)
    db.set_status(src.id, res.status, "; ".join(res.errors[:3]), len(res.tours), res.pages, ",".join(res.methods))
    if res.reputation_checked:
        db.save_reputation(src.id, res.reputation)
    alerts = health.evaluate(db, src.id, src.name, task_id, res.status, len(res.tours))
    return TaskSummary(src.id, src.name, res.status, len(res.tours), stats["new"], stats["price_changed"], stats["removed"],
                       len(res.quarantined), res.pages, res.not_modified, duration, res.errors[:5], alerts)
