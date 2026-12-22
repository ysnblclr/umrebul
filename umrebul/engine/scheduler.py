"""Zamanlayıcı: hangi kaynağın taranma zamanı geldi?

Bir kaynak "zamanı gelmiş" sayılır, eğer
  * etkinse (sources.json `enabled`, yönetim panelindeki geçersiz kılma önceliklidir),
  * duraklatılmamışsa (`paused_until` geçmişte veya boş),
  * son DENEMESİNİN üzerinden `frequency_hours` geçmişse (başarısız kaynak her döngüde zorlanmaz).
"""
from __future__ import annotations

from datetime import datetime, timedelta

from ..models import Source


def is_enabled(src: Source, state: dict) -> bool:
    ov = state.get("enabled_override")
    return bool(ov) if ov is not None else src.enabled


def status_of(src: Source, state: dict, last_attempt: str | None, now: datetime) -> dict:
    enabled = is_enabled(src, state)
    paused = bool(state.get("paused_until") and state["paused_until"] > now.isoformat(timespec="seconds"))
    next_due = None
    if last_attempt:
        next_due = datetime.fromisoformat(last_attempt) + timedelta(hours=src.frequency_hours)
    due = enabled and not paused and (next_due is None or next_due <= now)
    return {"enabled": enabled, "paused": paused, "paused_until": state.get("paused_until"),
            "next_due": next_due.isoformat(timespec="seconds") if next_due else None, "due": due}


def due_sources(sources: list[Source], db, now: datetime | None = None) -> list[Source]:
    now = now or datetime.now()
    states = db.source_states()
    attempts = db.last_attempts()
    return [s for s in sources if status_of(s, states.get(s.id, {}), attempts.get(s.id), now)["due"]]
