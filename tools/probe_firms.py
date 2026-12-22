"""İlk 20 firmanın sitesini ve Şikayetvar sayfasını yoklar; hangi sayfalardan tur çıktığını raporlar.

    python tools/probe_firms.py        # research/probe.json üretir
"""
from __future__ import annotations

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from umrebul import sikayetvar as sv  # noqa: E402
from umrebul.extractors import extract_page  # noqa: E402
from umrebul.extractors.html import page_links, soup_of  # noqa: E402
from umrebul.fetcher import Blocked, Fetcher  # noqa: E402
from umrebul.models import Source  # noqa: E402

EXCLUDE = ["blog", "haber", "makale", "hac-tur", "hac-fiyat", "kudus", "iletisim", "nedir", "rehber", "vize", "dua",
           "sss", "galeri", "hakkimizda", "yorum", "video", "foto", "nasil", "sozlesme", "kvkk", "gizlilik", ".pdf", "whatsapp"]


def link_score(u: str) -> tuple:
    p = urlsplit(u).path.lower().rstrip("/")
    good = sum(k in p for k in ("umre-tur", "umre-fiyat", "turlar", "umre"))
    return (-good, p.count("/"), len(p))


def probe(firm: dict) -> dict:
    f = Fetcher(delay=1.5)
    out = {"name": firm["name"], "web": firm["web"], "size_rank": firm["size_rank"], "pages": []}
    try:
        rep = sv.fetch(f, firm["name"])
        out["sikayetvar"] = rep.to_dict() if rep else None
    except Exception as e:  # noqa: BLE001
        out["sikayetvar_error"] = str(e)
    base = "https://" + firm["web"].strip("/")
    src = Source(id="probe", name=firm["name"], base_url=base, start_urls=[base], follow_links=False)
    try:
        home = f.get(base)
    except (Blocked, Exception) as e:  # noqa: BLE001
        out["error"] = f"{type(e).__name__}: {e}"[:200]
        return out
    out["home_final"] = home.url
    links = page_links(soup_of(home.text), home.url, ["umre"], EXCLUDE)
    cands = [home.url] + sorted(links, key=link_score)[:5]
    seen = set()
    for url in cands:
        if url in seen:
            continue
        seen.add(url)
        try:
            resp = f.get(url)
            res = extract_page(resp, src)
            up = [t for t in res.tours if t.start_date is None or t.start_date >= date.today()]
            out["pages"].append({"url": url, "tours": len(res.tours), "upcoming": len(up), "dated": sum(1 for t in up if t.start_date),
                                 "method": res.method, "sample": [t.title for t in up[:2]]})
        except (Blocked, Exception) as e:  # noqa: BLE001
            out["pages"].append({"url": url, "error": f"{type(e).__name__}: {e}"[:160]})
    f.close()
    return out


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    firms = json.loads((ROOT / "research" / "ilk20.json").read_text("utf-8"))["firms"]
    with ThreadPoolExecutor(max_workers=6) as ex:  # farklı alan adları paralel; her alan adına kendi hız sınırı
        results = list(ex.map(probe, firms))
    (ROOT / "research" / "probe.json").write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), "utf-8")
    for r in results:
        best = max((p for p in r["pages"] if "upcoming" in p), key=lambda p: p["upcoming"], default=None)
        rep = r.get("sikayetvar")
        print(f"{r['size_rank']:>2}. {r['name']:<20} tur:{best['upcoming'] if best else 0:>3} "
              f"({best['method'] if best else r.get('error', 'yok')[:50]})  "
              f"şikayetvar: {('%s şikayet, memnuniyet %s%%' % (rep['complaints'], rep['satisfaction'])) if rep else '-'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
