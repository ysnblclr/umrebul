"""Sunucusuz yayın: arayüzü ve güncel turları statik dosyalara yazar (Spacefast gibi statik barındırma için).

    umrebul export --out dist

Çıktı: index.html, static/ (arayüz), data/*.json (turlar, filtre seçenekleri, acenteler, kaynaklar) ve _headers.
Arama, puanlama ve sıralama tarayıcıda yapılır (web/arama.js). Yönetim paneli ve API yayına girmez.
"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
from datetime import date, datetime
from pathlib import Path

import httpx

from .api import create_app, upcoming_tours
from .config import WEB_DIR
from .db import DB

MIN_TOURS = 100  # tarama bozulduysa yarım listeyi yayınlamak yerine dur; eski yayın yerinde kalır
ASSETS = ("app.js", "arama.js", "lib.js", "veri.js", "styles.css", "tokens.css")
ENDPOINTS = ("meta", "agencies", "sources")
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                               "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}


class ExportError(RuntimeError):
    pass


def static_index(html: str) -> str:
    """Sunucu sayfasını statik sürüme çevirir: göreli yollar ve veri kaynağı işareti."""
    out = html.replace('<html lang="tr">', '<html lang="tr" data-kaynak="statik">', 1)
    out = out.replace('"/static/', '"static/').replace('href="/"', 'href="./"')
    if 'data-kaynak="statik"' not in out or re.search(r'(?:href|src|action)="/', out):
        raise ExportError("index.html beklenen biçimde değil: statik sürüme çevrilemedi")
    return out


def is_own_output(folder: Path) -> bool:
    """Klasör bizim eski çıktımız mı: sayfa statik sürüm işaretini taşımalı, yanında başka hiçbir şey olmamalı."""
    index = folder / "index.html"
    return ({p.name for p in folder.iterdir()} <= {"index.html", "_headers", "static", "data"}
            and index.is_file() and 'data-kaynak="statik"' in index.read_text("utf-8", errors="ignore"))


async def _api_json(db: DB, today: date, as_of: datetime) -> dict[str, object]:
    transport = httpx.ASGITransport(app=create_app(db, today=today, as_of=as_of, scheduler=False))
    async with httpx.AsyncClient(transport=transport, base_url="http://yerel") as c:
        out = {}
        for name in ENDPOINTS:
            r = await c.get(f"/api/{name}")
            r.raise_for_status()
            out[name] = r.json()
        return out


def export_site(db: DB, out: Path, *, today: date | None = None, min_tours: int = MIN_TOURS) -> dict:
    as_of = datetime.now()  # bütün dosyalar aynı ana göre süzülsün
    today = today or as_of.date()
    db.conn.commit()
    db.conn.execute("BEGIN")  # turlar ve filtre seçenekleri aynı andaki veriden gelsin (motor bu sırada yazıyor olabilir)
    try:
        drops = db.price_drops()
        tours = upcoming_tours(db, today, as_of)
        data = asyncio.run(_api_json(db, today, as_of))
    finally:
        db.conn.rollback()
    for t in tours:
        t["price_drop_usd"] = drops.get(t["id"])
        t.pop("raw_snippet", None)
    if len(tours) < min_tours:
        raise ExportError(f"Yalnızca {len(tours)} güncel tur var (en az {min_tours} olmalı); yayın durduruldu")
    data["tours"] = tours

    if out.exists() and any(out.iterdir()):
        if not is_own_output(out):
            raise ExportError(f"{out} boş değil ve eski bir yayın çıktısı değil; silinmedi")
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(static_index((WEB_DIR / "index.html").read_text("utf-8")), "utf-8")  # önce işaret: yarıda kalırsa yeniden yazılabilsin
    (out / "static").mkdir()
    (out / "data").mkdir()
    for name in ASSETS:
        shutil.copyfile(WEB_DIR / name, out / "static" / name)
    for name, value in data.items():
        (out / "data" / f"{name}.json").write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")), "utf-8")
    (out / "_headers").write_text("/*\n" + "".join(f"  {k}: {v}\n" for k, v in HEADERS.items()), "utf-8")
    return {"tours": len(tours), "agencies": len(data["meta"]["agencies"]),
            "bytes": sum(p.stat().st_size for p in out.rglob("*") if p.is_file())}
