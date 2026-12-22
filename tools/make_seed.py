"""Docker imajıyla ve QA sunucusuyla gelen başlangıç veritabanını üretir.

    python tools/make_seed.py KAYNAK.sqlite3 [docker/seed/umrebul.sqlite3]

Kaynak veritabanı değişmez. Başlangıç dosyası depoya girdiği için:
  - Diyanet listesinin ham metni (yetkili adları, telefonları) çıkarılır. Yerine yalnızca bizim taradığımız
    acentelerin adı ve belge numarası yazılır; tam liste ilk taramada zaten yeniden indirilir.
  - Tarama geçmişi, uyarılar ve HTTP kayıtları çıkarılır; geçerli turlar ve fiyat geçmişleri kalır.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from umrebul.db import DB  # noqa: E402
from umrebul.registry import verify  # noqa: E402

HISTORY = ("crawl_runs", "crawl_tasks", "fetch_log", "quality_issues", "alerts", "source_state")


def reduced_registry(fulltext: str, sources: list[dict]) -> str:
    """verify() için yeterli en küçük metin: "sıra belge-no ACENTE ADI"."""
    ok = [s for s in sources if verify(fulltext, s["name"], s.get("tursab_no"))[0]]
    return " ".join(f"{i} {s.get('tursab_no') or '0000'} {s['name'].upper()}" for i, s in enumerate(ok, 1))


def make_seed(source: Path, target: Path, sources: list[dict]) -> dict:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)
    src = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    src.backup(dst)
    src.close()
    dst.execute("PRAGMA journal_mode=DELETE")
    dst.close()

    db = DB(target)  # şemayı güncel sürüme taşır
    text = reduced_registry(db.registry_text(), sources)
    c = db.conn
    c.execute("DELETE FROM agencies")
    for table in HISTORY:
        c.execute(f"DELETE FROM {table}")
    c.execute("DELETE FROM tours WHERE active=0")
    c.execute("DELETE FROM price_history WHERE tour_id NOT IN (SELECT id FROM tours)")
    for tid, data in c.execute("SELECT id, data FROM tours").fetchall():
        d = json.loads(data)
        d.pop("raw_snippet", None)
        c.execute("UPDATE tours SET data=? WHERE id=?", (json.dumps(d, ensure_ascii=False), tid))
    c.execute("DELETE FROM meta WHERE key='registry_updated'")  # ilk tarama tam listeyi yeniden indirsin
    c.commit()
    db.set_meta("registry_text", text)
    stats = {"tours": c.execute("SELECT count(*) FROM tours").fetchone()[0], "schema": db.version}
    db.close()

    v = sqlite3.connect(target, isolation_level=None)  # silinen sayfalar dosyada kalmasın
    v.execute("PRAGMA journal_mode=DELETE")
    v.execute("VACUUM")
    v.close()
    return {**stats, "bytes": target.stat().st_size}


if __name__ == "__main__":
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "docker" / "seed" / "umrebul.sqlite3"
    print(make_seed(Path(sys.argv[1]), out, json.loads((ROOT / "sources.json").read_text("utf-8"))["sources"]))
