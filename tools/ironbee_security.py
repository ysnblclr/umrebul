"""IronBee güvenlik taramasının son durumunu okur; açık kritik ya da yüksek bulgu varsa 1 ile çıkar.

Taramayı IronBee kendi takvimiyle yapar (konsolda açılır) ve GitHub'a bir şey yazmaz. Bu betik yalnızca okur, kredi harcamaz.
Belge: https://docs.ironbee.ai/code-security/api
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

URL = "https://api.service.ironbee.ai/v1/code-analysis/projects/{}/security"
SEVERE = ("critical", "high")
# "ready" dışındaki durumlar: sayılar güncel bir taramadan gelmez, temiz sonuç sayılmaz
NOT_READY = {"off": "IronBee'de kod güvenliği kapalı", "none": "İlk tarama henüz çalışmadı", "queued": "Tarama sırada bekliyor",
             "running": "Tarama sürüyor", "failed": "Son tarama başarısız oldu", "waiting_for_credits": "Tarama için IronBee kredisi yetmedi",
             "size_unsupported": "Depo tarama sınırından büyük", "execution_checkout_too_large": "Depo, kod çalıştırarak taramak için büyük"}


def report(data: dict) -> tuple[int, str]:
    counts = data.get("counts") or {}
    found = {k: sum((counts.get(kind) or {}).get(k, 0) for kind in ("confirmed", "sourceConfirmed")) for k in SEVERE}
    if any(found.values()):
        return 1, f"::error title=Güvenlik bulgusu::{found['critical']} kritik, {found['high']} yüksek açık bulgu var. Ayrıntı: https://console.ironbee.ai"
    status = data.get("status")
    if status != "ready":
        return 0, f"::warning title=IronBee güvenlik::{NOT_READY.get(status, f'Bilinmeyen tarama durumu: {status}')}. Adımlar: docs/CI.md"
    return 0, f"Kritik ya da yüksek açık bulgu yok (doğrulanmayı bekleyen: {counts.get('needsValidation', 0)})."


def main() -> int:
    key, project = os.environ.get("IRONBEE_API_KEY"), os.environ.get("IRONBEE_PROJECT_ID")
    if not key or not project:
        print("::warning title=IronBee güvenlik::IRONBEE_API_KEY (secret) ya da IRONBEE_PROJECT_ID (variable) tanımlı değil. Adımlar: docs/CI.md")
        return 0
    try:
        with urllib.request.urlopen(urllib.request.Request(URL.format(project), headers={"X-API-Key": key}), timeout=30) as r:
            code, text = report(json.load(r))
    except urllib.error.URLError as e:
        code, text = 1, f"::error title=IronBee güvenlik::Durum okunamadı: {e}"
    print(text)
    return code


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
