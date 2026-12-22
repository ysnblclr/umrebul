"""Kaynak sağlığı: uyarılar ve otomatik duraklatma.

- Başarılı görevde: art arda hata sayacı sıfırlanır; tur sayısı önceki başarılı göreve göre yarıdan fazla düştüyse uyarı.
- Başarısız görevde: sayaç artar; 3. hatadan itibaren kaynak 2^(n-2) saat (en çok 48) duraklatılır.
- Engellenme ve "önceden tur vardı, şimdi yok" durumları ayrı uyarı üretir (site yapısı değişmiş olabilir).
"""
from __future__ import annotations

from datetime import datetime, timedelta

PAUSE_AFTER = 3
MAX_PAUSE_HOURS = 48
DROP_RATIO = 0.5
MIN_TOURS_FOR_DROP = 5


def pause_hours(failures: int) -> int:
    return min(MAX_PAUSE_HOURS, 2 ** max(0, failures - (PAUSE_AFTER - 1)))


def evaluate(db, source_id: str, source_name: str, task_id: int, status: str, tours: int, now: datetime | None = None) -> list[str]:
    """Görev sonucunu değerlendirir; kaynak durumunu günceller, gerekirse uyarı yazar. Üretilen uyarı türlerini döner."""
    now = now or datetime.now()
    prev = db.last_successful_task(source_id, before_id=task_id)
    state = db.source_state(source_id)
    kinds: list[str] = []

    if status in ("ok", "kısmi"):
        db.update_source_state(source_id, consecutive_failures=0, paused_until=None,
                               last_success=now.isoformat(timespec="seconds"), last_task_id=task_id)
        if prev and prev["tours"] >= MIN_TOURS_FOR_DROP and tours < prev["tours"] * DROP_RATIO:
            db.add_alert("tur_dususu", f"{source_name}: tur sayısı {prev['tours']} → {tours}. Site yapısı değişmiş olabilir.", source_id)
            kinds.append("tur_dususu")
        return kinds

    failures = (state.get("consecutive_failures") or 0) + 1
    paused_until = None
    if failures >= PAUSE_AFTER:
        hours = pause_hours(failures)
        paused_until = (now + timedelta(hours=hours)).isoformat(timespec="seconds")
        db.add_alert("duraklatildi", f"{source_name}: art arda {failures} başarısız tarama, {hours} saat duraklatıldı.", source_id)
        kinds.append("duraklatildi")
    if status == "engellendi":
        db.add_alert("engellendi", f"{source_name}: site bot koruması veya robots.txt nedeniyle taranamıyor.", source_id)
        kinds.append("engellendi")
    elif status == "tur bulunamadı" and prev and prev["tours"] > 0:
        db.add_alert("tur_yok", f"{source_name}: önceki taramada {prev['tours']} tur vardı, şimdi hiç bulunamadı.", source_id)
        kinds.append("tur_yok")
    elif status == "görüntüleyici yok":
        db.add_alert("goruntuleyici_yok", f"{source_name}: tarayıcı görüntüleyici (Playwright) kurulu değil.", source_id)
        kinds.append("goruntuleyici_yok")
    db.update_source_state(source_id, consecutive_failures=failures, paused_until=paused_until, last_task_id=task_id)
    return kinds
