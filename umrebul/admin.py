"""Yönetim API'si (/api/admin): kaynak sağlığı, çalıştırmalar, kalite, uyarılar, elle tarama, URL deneme."""
from __future__ import annotations

import threading
from datetime import datetime, timedelta
from typing import Callable

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, Field

from .db import DB
from .engine import runner
from .engine.scheduler import status_of
from .sources import load_sources


class PreviewIn(BaseModel):
    url: str = Field(pattern=r"^https?://")
    source_id: str | None = None
    all_umre: bool = False


class PauseIn(BaseModel):
    hours: float = Field(6, gt=0, le=24 * 30)


def build_admin_router(get_db: Callable[[], DB], current_day: Callable) -> APIRouter:
    r = APIRouter()
    state = {"thread": None, "last_result": None}

    def source_or_404(source_id: str):
        src = next((s for s in load_sources() if s.id == source_id), None)
        if not src:
            raise HTTPException(404, f"Kaynak bulunamadı: {source_id}")
        return src

    def start_background_run(d: DB, sources, trigger: str) -> dict:
        if runner._run_lock.locked() or (state["thread"] and state["thread"].is_alive()):
            raise HTTPException(409, "Şu anda bir tarama sürüyor")

        def work():
            ctx = runner.prepare_context(d)
            state["last_result"] = runner.run(sources, ctx, d, trigger=trigger)

        t = threading.Thread(target=work, name="umrebul-elle-tarama", daemon=True)
        state["thread"] = t
        t.start()
        return {"started": True, "sources": [s.id for s in sources]}

    @r.get("/overview")
    def overview(d: DB = Depends(get_db)):
        d.recover_interrupted()   # süreç tarama sırasında kapandıysa panel bayat "sürüyor" göstermesin
        tasks = d.tasks(limit=200)
        latest: dict[str, dict] = {}
        for t in tasks:
            latest.setdefault(t["source_id"], t)
        since = (datetime.now() - timedelta(hours=24)).isoformat(timespec="seconds")
        return {
            "active_tours": sum(d.active_counts().values()),
            "sources": len(load_sources()),
            "healthy": sum(1 for t in latest.values() if t["status"] in ("ok", "kısmi")),
            "problem": sum(1 for t in latest.values() if t["status"] not in ("ok", "kısmi", "sürüyor", "yarıda kaldı")),
            "unread_alerts": len(d.alerts(unread_only=True)),
            "quality_24h": sum(1 for q in d.quality_issues(limit=1000) if q["created_at"] >= since),
            "last_run": (d.runs(limit=1) or [None])[0],
            "running": runner._run_lock.locked() or bool(state["thread"] and state["thread"].is_alive()),
        }

    @r.get("/sources")
    def sources(d: DB = Depends(get_db)):
        d.recover_interrupted()
        states, attempts, counts, reps = d.source_states(), d.last_attempts(), d.active_counts(), d.reputations()
        now = datetime.now()
        out = []
        for s in load_sources():
            hist = d.tasks(source_id=s.id, limit=10)
            out.append({
                "id": s.id, "name": s.name, "base_url": s.base_url, "type": s.type, "render": s.render,
                "frequency_hours": s.frequency_hours, "size_rank": s.size_rank, "note": s.note,
                "schedule": status_of(s, states.get(s.id, {}), attempts.get(s.id), now),
                "consecutive_failures": (states.get(s.id) or {}).get("consecutive_failures", 0),
                "last_task": hist[0] if hist else None,
                "trend": [h["tours"] for h in reversed(hist)],
                "active_tours": counts.get(s.id, 0),
                "has_reputation": s.id in reps,
            })
        return out

    @r.post("/run")
    def run_all(d: DB = Depends(get_db)):
        states = d.source_states()
        srcs = [s for s in load_sources() if status_of(s, states.get(s.id, {}), None, datetime.now())["enabled"]]
        return start_background_run(d, srcs, "yönetim")

    @r.post("/sources/{source_id}/run")
    def run_one(source_id: str, d: DB = Depends(get_db)):
        return start_background_run(d, [source_or_404(source_id)], "yönetim")

    @r.post("/sources/{source_id}/pause")
    def pause(source_id: str, body: PauseIn = Body(default=PauseIn()), d: DB = Depends(get_db)):
        source_or_404(source_id)
        until = (datetime.now() + timedelta(hours=body.hours)).isoformat(timespec="seconds")
        d.update_source_state(source_id, paused_until=until)
        return {"paused_until": until}

    @r.post("/sources/{source_id}/resume")
    def resume(source_id: str, d: DB = Depends(get_db)):
        source_or_404(source_id)
        d.update_source_state(source_id, paused_until=None, consecutive_failures=0)
        return {"ok": True}

    @r.post("/sources/{source_id}/enable")
    def enable(source_id: str, d: DB = Depends(get_db)):
        source_or_404(source_id)
        d.update_source_state(source_id, enabled_override=1)
        return {"enabled": True}

    @r.post("/sources/{source_id}/disable")
    def disable(source_id: str, d: DB = Depends(get_db)):
        source_or_404(source_id)
        d.update_source_state(source_id, enabled_override=0)
        return {"enabled": False}

    @r.get("/runs")
    def runs(limit: int = 20, d: DB = Depends(get_db)):
        return d.runs(limit=limit)

    @r.get("/runs/{run_id}")
    def run_detail(run_id: int, d: DB = Depends(get_db)):
        run = next((x for x in d.runs(limit=1000) if x["id"] == run_id), None)
        if not run:
            raise HTTPException(404, "Çalıştırma bulunamadı")
        return {**run, "tasks": d.tasks(run_id=run_id, limit=500)}

    @r.get("/quality")
    def quality(source_id: str | None = None, severity: str | None = None, limit: int = 200, d: DB = Depends(get_db)):
        return d.quality_issues(source_id=source_id, severity=severity, limit=limit)

    @r.get("/alerts")
    def alerts(unread_only: bool = False, d: DB = Depends(get_db)):
        return d.alerts(unread_only=unread_only)

    @r.post("/alerts/read-all")
    def read_all(d: DB = Depends(get_db)):
        d.mark_alert_read(None)
        return {"ok": True}

    @r.post("/alerts/{alert_id}/read")
    def read_one(alert_id: int, d: DB = Depends(get_db)):
        d.mark_alert_read(alert_id)
        return {"ok": True}

    @r.post("/preview")
    def preview(body: PreviewIn):
        """Bir adresten tur çıkarmayı dener; hiçbir şey kaydetmez. Yeni kaynak eklemeden önce kullanılır."""
        from urllib.parse import urlsplit

        from .engine.pipeline import fetch_page
        from .engine.quality import check_tour
        from .extractors import extract_page
        from .fetcher import Blocked, Fetcher
        from .models import Source
        from .normalize import FALLBACK_RATES, finalize

        src = next((s for s in load_sources() if s.id == body.source_id), None) if body.source_id else None
        if src is None:
            host = urlsplit(body.url).netloc
            src = Source(id="deneme", name=host, base_url=f"https://{host}", start_urls=[body.url], all_umre=body.all_umre)
        try:
            with Fetcher(use_cache=False) as f:
                resp = fetch_page(f, src, body.url)
        except Blocked as e:
            raise HTTPException(422, f"Sayfa alınamadı: {e}") from e
        except Exception as e:  # noqa: BLE001
            raise HTTPException(502, f"Sayfa alınamadı: {type(e).__name__}: {e}") from e
        page = extract_page(resp, src)
        rows = []
        for t in page.tours:
            finalize(t, dict(FALLBACK_RATES))
            rows.append({**t.model_dump(mode="json", exclude={"raw_snippet"}),
                         "issues": [i.__dict__ for i in check_tour(t, current_day())]})
        return {"method": page.method, "count": len(rows), "tours": rows[:50], "links": page.links[:30]}

    return r
