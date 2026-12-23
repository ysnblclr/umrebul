"""UmreBul web API'si.

    umrebul serve            (ya da: python -m uvicorn umrebul.api:app)

Genel API:   /api/v1/...  (eski /api/... yolları da aynı uçlara gider)   Belgeler: /docs
Yönetim:     /api/admin/... ve /admin  (UMREBUL_ADMIN_TOKEN tanımlıysa Bearer belirteç; değilse yalnızca bu bilgisayardan.
             Docker'da istekler köprü ağından gelir: UMREBUL_LOCAL_NETS ile o ağ "yerel" sayılır, bağlantı noktası
             da yalnızca 127.0.0.1'e açılır; ayrıntı docker-compose.yml)
Sağlık:      /health
"""
from __future__ import annotations

import ipaddress
import json
import os
import secrets
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import ROOT, WEB_DIR
from .db import DB
from .registry import verify
from .scoring import PROFILES, price_for, score_all
from .sources import raw_sources
from .textutil import fold

STALE_HOURS = 72   # bu kadar süredir hiçbir taramada görülmeyen tur gösterilmez
LOOPBACK = ("127.0.0.1", "::1", "localhost")


def parse_nets(text: str) -> list:
    """"172.16.0.0/12, 10.0.0.0/8" gibi virgüllü listeyi ağ nesnelerine çevirir; hatalı parçayı atlar."""
    nets = []
    for part in (text or "").split(","):
        try:
            nets.append(ipaddress.ip_network(part.strip(), strict=False))
        except ValueError:
            continue
    return nets


def is_local_client(host: str | None, nets: list) -> bool:
    if not host:
        return False
    if host in LOOPBACK:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or any(ip in n for n in nets)

SORTS = {
    "onerilen": lambda t: -t["score"],
    "fiyat": lambda t: t["_price"] if t["_price"] is not None else 1e9,
    "gecelik": lambda t: (t["_price"] / max(1, (t.get("days") or 2) - 1)) if t["_price"] else 1e9,
    "mesafe": lambda t: (t.get("mecca_hotel") or {}).get("distance_m") or 1e9,
    "tarih": lambda t: t.get("start_date") or "9999",
    "kisa": lambda t: t.get("days") or 999,
    "uzun": lambda t: -(t.get("days") or 0),
}


def _size_signals() -> dict[str, dict]:
    p = ROOT / "research" / "ilk20.json"
    if not p.exists():
        return {}
    return {f["name"]: f for f in json.loads(p.read_text("utf-8"))["firms"]}


def search_text(t: dict) -> str:
    """Serbest metin aramasının (q) baktığı alanlar; Türkçe harf farkı yok sayılır (web/arama.js searchText ile aynı)."""
    hotels = [(t.get(k) or {}).get("name") for k in ("mecca_hotel", "medina_hotel")]
    parts = [t.get("title"), t.get("agency"), t.get("departure_city"), t.get("airline"), *hotels, *(t.get("tags") or []), *(t.get("features") or [])]
    return fold(" ".join(p for p in parts if p))


def upcoming_tours(d: DB, today: date, as_of: datetime | None = None) -> list[dict]:
    """Gösterilecek turlar: kaynağı etkin, kalkışı geçmemiş ve son STALE_HOURS içinde sitede görülmüş olanlar."""
    reps = d.reputations()
    srcs = {s["id"]: s for s in raw_sources() if s.get("enabled", True)}
    cutoff = ((as_of or datetime.now()) - timedelta(hours=STALE_HOURS)).isoformat(timespec="seconds")
    today_s = today.isoformat()
    out = []
    for t in d.active_tours():
        if t["source_id"] not in srcs or (t.get("start_date") and t["start_date"] < today_s):
            continue
        if t.get("last_seen") and t["last_seen"] < cutoff:
            continue
        t["reputation"] = reps.get(t["source_id"])
        t["size_rank"] = srcs[t["source_id"]].get("size_rank")
        out.append(t)
    return out


def create_app(db: DB | None = None, *, admin_token: str | None = None, scheduler: bool | None = None,
               today: date | None = None, as_of: datetime | None = None, local_nets: str | None = None) -> FastAPI:
    admin_token = admin_token if admin_token is not None else os.environ.get("UMREBUL_ADMIN_TOKEN", "")
    nets = parse_nets(local_nets if local_nets is not None else os.environ.get("UMREBUL_LOCAL_NETS", ""))
    run_scheduler = scheduler if scheduler is not None else os.environ.get("UMREBUL_SCHEDULER") == "1"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop = None
        if run_scheduler:
            from .engine.worker import start_background
            stop = start_background(app.state.db, interval=float(os.environ.get("UMREBUL_INTERVAL", "60")),
                                    workers=int(os.environ.get("UMREBUL_WORKERS", "4")))
        yield
        if stop:
            stop.set()

    app = FastAPI(title="UmreBul", version="1.0", lifespan=lifespan,
                  description="Umre turu arama ve karşılaştırma platformu. Fiyatlar acente sitelerinden otomatik toplanır.")
    app.state.db = db or DB()
    app.state.today = today

    def get_db() -> DB:
        return app.state.db

    def current_day() -> date:
        return app.state.today or date.today()

    @app.middleware("http")
    async def no_stale_assets(request: Request, call_next):
        """Arayüz dosyaları her istekte yeniden doğrulansın; eski sürüm tarayıcı önbelleğinde kalmasın."""
        response = await call_next(request)
        if not request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    # ------------------------------------------------------------ genel API
    public = APIRouter(tags=["genel"])

    @public.get("/search", summary="Tur ara")
    def search(
        city: str | None = None, month: str | None = Query(None, description="YYYY-AA"),
        date_from: date | None = None, date_to: date | None = None,
        min_days: int | None = None, max_days: int | None = None, room: int = Query(4, ge=1, le=5),
        price_min: float | None = None, price_max: float | None = None, max_dist: float | None = None,
        stars_min: int | None = None, airline: list[str] = Query(default=[]), direct: bool | None = None,
        first_city: str | None = None, tag: list[str] = Query(default=[]), agency: list[str] = Query(default=[]),
        verified_only: bool = False, top20: bool = False, min_rep: float | None = None, q: str | None = None,
        sort: str = "onerilen", profile: str = "dengeli", limit: int = Query(60, ge=1, le=500), offset: int = Query(0, ge=0),
        d: DB = Depends(get_db),
    ):
        if sort not in SORTS:
            raise HTTPException(422, f"Geçersiz sıralama: {sort}")
        if profile not in PROFILES:
            raise HTTPException(422, f"Geçersiz profil: {profile}")
        out = []
        for t in upcoming_tours(d, current_day(), as_of):
            p, exact = price_for(t, room)
            t["_price"], t["room_exact"] = p, exact
            sd, mh = t.get("start_date"), t.get("mecca_hotel") or {}
            checks = (
                not city or t.get("departure_city") in (city, None),
                not month or (sd or "").startswith(month),
                not date_from or bool(sd and sd >= date_from.isoformat()),
                not date_to or bool(sd and sd <= date_to.isoformat()),
                min_days is None or (t.get("days") or 0) >= min_days,
                max_days is None or (t.get("days") or 999) <= max_days,
                price_min is None or (p or 0) >= price_min,
                price_max is None or (p is not None and p <= price_max),
                max_dist is None or (mh.get("distance_m") is not None and mh["distance_m"] <= max_dist),
                stars_min is None or (mh.get("stars") or 0) >= stars_min,
                not airline or any(a in (t.get("airline") or "") for a in airline),
                direct is None or t.get("direct_flight") is direct,
                not first_city or t.get("first_city") == first_city,
                all(x in (t.get("tags") or []) for x in tag),
                not agency or t.get("source_id") in agency,
                not verified_only or t.get("license_verified"),
                not top20 or (t.get("size_rank") or 99) <= 20,
                min_rep is None or ((t.get("reputation") or {}).get("rating") or 0) >= min_rep,
                not q or fold(q) in search_text(t),
            )
            if all(checks):
                out.append(t)
        score_all(out, room=room, profile=profile)
        drops = d.price_drops()
        for t in out:
            t["price_drop_usd"] = drops.get(t["id"])
        out.sort(key=SORTS[sort])
        for t in out:
            t["price_usd"] = t.pop("_price")
            t.pop("raw_snippet", None)
        return {"total": len(out), "items": out[offset:offset + limit]}

    @public.get("/tours/{tour_id}", summary="Tek tur")
    def tour(tour_id: str, d: DB = Depends(get_db)):
        t = next((t for t in d.active_tours() if t["id"] == tour_id), None)
        if not t:
            raise HTTPException(404, "Tur bulunamadı")
        t["price_history"] = d.price_history(tour_id)
        return t

    @public.get("/meta", summary="Filtre seçenekleri ve veri durumu")
    def meta(d: DB = Depends(get_db)):
        tours = upcoming_tours(d, current_day(), as_of)
        counts: dict[str, int] = {}
        for t in tours:
            counts[t["source_id"]] = counts.get(t["source_id"], 0) + 1
        agencies = sorted(
            ({"id": s["id"], "name": s["name"], "size_rank": s.get("size_rank"), "tours": counts.get(s["id"], 0)}
             for s in raw_sources() if s.get("enabled", True)),
            key=lambda a: (a["size_rank"] or 99, a["name"]))
        return {
            "cities": sorted({t["departure_city"] for t in tours if t.get("departure_city")}),
            "airlines": sorted({a for t in tours if t.get("airline") for a in t["airline"].split(" / ")}),
            "tags": sorted({x for t in tours for x in t.get("tags") or []}),
            "months": sorted({t["start_date"][:7] for t in tours if t.get("start_date")}),
            "agencies": [a for a in agencies if a["tours"]],
            "profiles": list(PROFILES),
            "rates": d.get_meta("rates"),
            "last_crawl": d.get_meta("last_crawl"),
            "registry": d.get_meta("registry"),
            "tour_count": len(tours),
        }

    @public.get("/agencies", summary="Büyüklük sırasına göre acenteler ve itibar")
    def agencies(d: DB = Depends(get_db)):
        reps, st, sig, reg = d.reputations(), d.statuses(), _size_signals(), d.registry_text()
        counts: dict[str, int] = {}
        for t in upcoming_tours(d, current_day(), as_of):
            counts[t["source_id"]] = counts.get(t["source_id"], 0) + 1
        rows = []
        for s in raw_sources():
            if not s.get("enabled", True):
                continue
            lic = (True, "Resmi kurum") if s["id"] == "diyanet" else verify(reg, s["name"], s.get("tursab_no"))
            rows.append({
                "id": s["id"], "name": s["name"], "web": s["base_url"], "size_rank": s.get("size_rank"), "note": s.get("note"),
                "signals": sig.get(s["name"]), "reputation": reps.get(s["id"]), "tours": counts.get(s["id"], 0),
                "status": (st.get(s["id"]) or {}).get("status"), "license_verified": lic[0], "license_note": lic[1],
            })
        rows.sort(key=lambda r: (r["size_rank"] or 99, r["name"]))
        return {"method": "Büyüklük: aktif tur sayısı ve Google yorum sayısı (umredunyasi.com firma kartları) + THY ödülü. "
                          "Resmi umreci sayısı yayımlanmıyor.", "items": rows}

    @public.get("/sources", summary="Kaynakların tarama durumu")
    def sources(d: DB = Depends(get_db)):
        st = d.statuses()
        return [{**s, "status": st.get(s["id"])} for s in raw_sources()]

    app.include_router(public, prefix="/api/v1")
    app.include_router(public, prefix="/api", include_in_schema=False)

    # ------------------------------------------------------------ yönetim API'si
    def require_admin(request: Request) -> None:
        if admin_token:
            auth = request.headers.get("authorization", "")
            given = auth[7:] if auth.lower().startswith("bearer ") else request.cookies.get("umrebul_admin", "")
            if not secrets.compare_digest(given, admin_token):
                raise HTTPException(401, "Yönetim belirteci gerekli", headers={"WWW-Authenticate": "Bearer"})
        elif not is_local_client(request.client.host if request.client else None, nets):
            raise HTTPException(403, "Yönetim yalnızca bu bilgisayardan açılabilir (UMREBUL_ADMIN_TOKEN tanımlayın)")

    from .admin import build_admin_router
    app.include_router(build_admin_router(get_db, current_day), prefix="/api/admin", tags=["yönetim"],
                       dependencies=[Depends(require_admin)])

    @app.get("/health", tags=["sağlık"])
    def health(d: DB = Depends(get_db)):
        return {"ok": True, "db_version": d.version, "active_tours": sum(d.active_counts().values()),
                "last_crawl": d.get_meta("last_crawl")}

    # ------------------------------------------------------------ arayüz
    if WEB_DIR.exists():
        app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(WEB_DIR / "index.html")

        @app.get("/admin", include_in_schema=False)
        def admin_page():
            return FileResponse(WEB_DIR / "admin.html")

    return app


app = create_app()
