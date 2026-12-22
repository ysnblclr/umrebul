"""Umre firmalarını dolaylı büyüklük göstergeleriyle sıralar.

Türkiye'de firma başına umreci sayısı yayımlanmadığı için büyüklük şu kamuya açık göstergelerle tahmin edilir:
  * aktif tur sayısı (firmanın aynı anda sattığı program ve tarih sayısı)  -> ağırlık 0.45
  * Google yorum sayısı (hizmet verilen müşteri hacmiyle orantılı)          -> ağırlık 0.45
  * THY "en fazla hac-umre yolcusu taşıyan özel acente" ödülü               -> +0.10
Her gösterge logaritmik ölçeklenir (çok büyük bir değer sıralamayı tek başına belirlemesin).

    python tools/rank_firms.py            # ilk 20'yi yazdır
    python tools/rank_firms.py --json     # research/ilk20.json üret
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "research" / "firmalar.json"
OUT = ROOT / "research" / "ilk20.json"


def rank(firms: list[dict], top: int = 20) -> list[dict]:
    max_t = max(math.log1p(f["tours"]) for f in firms)
    max_r = max(math.log1p(f["reviews"]) for f in firms)
    out = []
    for f in firms:
        s = 0.45 * math.log1p(f["tours"]) / max_t + 0.45 * math.log1p(f["reviews"]) / max_r + (0.10 if f.get("award") else 0)
        out.append({**f, "size_score": round(s * 100, 1)})
    out.sort(key=lambda f: -f["size_score"])
    for i, f in enumerate(out, 1):
        f["size_rank"] = i
    return out[:top]


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    data = json.loads(SRC.read_text("utf-8"))
    top = rank(data["firms"])
    for f in top:
        print(f"{f['size_rank']:>2}. {f['name']:<22} puan {f['size_score']:>5}  tur {f['tours']:>3}  yorum {f['reviews']:>4}  {f['web']}")
    if "--json" in argv:
        OUT.write_text(json.dumps({"_yontem": __doc__.strip().splitlines()[2:8], "_kaynak": data["_kaynak"], "firms": top},
                                  ensure_ascii=False, indent=2), "utf-8")
        print(f"\n{OUT.relative_to(ROOT)} yazıldı.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
