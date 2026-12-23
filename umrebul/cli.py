"""UmreBul komut satırı.

    umrebul serve [--port 8840] [--scheduler]   web sunucusu (isteğe bağlı: içinde tarama motoru)
    umrebul crawl [--source ID ...] [--workers 6] [--no-cache]   şimdi tara
    umrebul crawl --due                         yalnızca zamanı gelen kaynakları tara
    umrebul worker [--interval 60]              sürekli tarama motoru
    umrebul export --out dist                   sunucusuz yayın dosyalarını üret
    umrebul status                              kaynakların sağlığı ve sıradaki tarama zamanı
    umrebul test-url URL [--source ID]          bir adresten tur çıkarmayı dene (kaydetmez)
    umrebul feed-validate DOSYA_VEYA_URL        acente beslemesini doğrula
    umrebul registry [--strip]                  Diyanet yetkili acente listesini güncelle (--strip: kişisel verileri sil)
    umrebul add URL                             yeni site için sources.json girdisi öner
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx


def _utf8() -> None:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")


def cmd_crawl(args) -> int:
    from .db import DB
    from .engine.runner import prepare_context, run
    from .sources import load_sources

    db = DB()
    if args.due:
        from .engine.worker import tick
        result = tick(db, workers=args.workers, only=args.source, ctx_kwargs={"use_cache": not args.no_cache})
        if not result:
            print("Zamanı gelen kaynak yok.")
            return 0
        if not result.get("started"):
            print(result["message"])
            return 2
        print(f"Çalıştırma #{result['run_id']}: {result['status']}. {result['tours']} tur, {result['errors']} sorunlu kaynak.")
        return 0 if result["errors"] < result["sources"] else 1
    sources = [s for s in load_sources() if (s.id in args.source if args.source else s.enabled)]
    if not sources:
        print("Taranacak kaynak yok.")
        return 1
    ctx = prepare_context(db, use_cache=not args.no_cache)
    r = ctx.rates
    print(f"Kurlar: USD={r.get('USD', 0):.2f} EUR={r.get('EUR', 0):.2f} SAR={r.get('SAR', 0):.2f}")
    print(f"{len(sources)} kaynak taranıyor (aynı anda {args.workers} site; her siteye istekler arası bekleme korunur)…", flush=True)

    def show(s):
        extra = f"  uyarı: {s.errors[0][:110]}" if s.errors else ""
        q = f", {s.quarantined} karantina" if s.quarantined else ""
        print(f"→ {s.name}: {s.status}, {s.tours} tur ({s.new} yeni, {s.changed} fiyat değişimi, {s.removed} kalkan{q}), "
              f"{s.pages} sayfa, {s.duration_ms / 1000:.1f} sn{extra}", flush=True)

    result = run(sources, ctx, db, trigger="elle", workers=args.workers, on_task=show)
    if not result.get("started"):
        print(result["message"])
        return 2
    print(f"Çalıştırma #{result['run_id']}: {result['status']}. Toplam {result['tours']} tur, {result['errors']} sorunlu kaynak.")
    return 0 if result["errors"] < result["sources"] else 1


def cmd_worker(args) -> int:
    from .db import DB
    from .engine.worker import loop

    print(f"Tarama motoru çalışıyor; her {args.interval:.0f} saniyede zamanı gelen kaynaklara bakılır. Durdurmak için Ctrl+C.")
    try:
        loop(DB(), interval=args.interval, workers=args.workers)
    except KeyboardInterrupt:
        print("Durduruldu.")
    return 0


def cmd_serve(args) -> int:
    import logging
    import os

    import uvicorn
    if args.scheduler:
        os.environ["UMREBUL_SCHEDULER"] = "1"
        # Motorun "çalıştırma N: ok" satırları da sunucu günlüğünde (Docker Desktop > Logs) görünsün
        logging.getLogger("umrebul").setLevel(logging.INFO)
    uvicorn.run("umrebul.api:app", host=args.host, port=args.port, log_level="info")
    return 0


def cmd_export(args) -> int:
    from .db import DB
    from .export import MIN_TOURS, ExportError, export_site

    try:
        r = export_site(DB(), Path(args.out), min_tours=MIN_TOURS if args.min_tours is None else args.min_tours)
    except ExportError as e:
        print(f"HATA: {e}")
        return 1
    print(f"{args.out}: {r['tours']} tur, {r['agencies']} acente, {r['bytes'] / 1024:.0f} KB")
    return 0


def cmd_status(args) -> int:
    from .db import DB
    from .engine.scheduler import status_of
    from .sources import load_sources

    db = DB()
    states, attempts, counts = db.source_states(), db.last_attempts(), db.active_counts()
    now = datetime.now()
    print(f"{'kaynak':<11}{'durum':<18}{'tur':>5}  {'son deneme':<20}{'sıradaki':<20}not")
    for s in load_sources():
        st = status_of(s, states.get(s.id, {}), attempts.get(s.id), now)
        last = db.tasks(source_id=s.id, limit=1)
        status = last[0]["status"] if last else "taranmadı"
        note = "devre dışı" if not st["enabled"] else (f"duraklatıldı ({st['paused_until']})" if st["paused"] else ("ZAMANI GELDİ" if st["due"] else ""))
        print(f"{s.id:<11}{status:<18}{counts.get(s.id, 0):>5}  {(attempts.get(s.id) or '-'):<20}{(st['next_due'] or 'şimdi'):<20}{note}")
    unread = db.alerts(unread_only=True, limit=10)
    if unread:
        print("\nOkunmamış uyarılar:")
        for a in unread:
            print(f"  [{a['created_at']}] {a['message']}")
    return 0


def cmd_test_url(args) -> int:
    from .engine.pipeline import fetch_page
    from .extractors import extract_page
    from .fetcher import Fetcher
    from .models import Source
    from .normalize import FALLBACK_RATES, finalize
    from .sources import load_sources

    src = next((s for s in load_sources() if s.id == args.source), None) if args.source else None
    if src is None:
        host = urlsplit(args.url).netloc
        src = Source(id="deneme", name=host, base_url=f"https://{host}", start_urls=[args.url], all_umre=args.all_umre)
    with Fetcher(use_cache=False) as f:
        resp = fetch_page(f, src, args.url)
    page = extract_page(resp, src)
    for t in page.tours:
        finalize(t, dict(FALLBACK_RATES))
    print(f"{len(page.tours)} tur bulundu (yöntem: {page.method or '-'})")
    for t in page.tours[: args.limit]:
        print(f"- {t.title} | {t.start_date} {t.days} gün | {t.prices} {t.currency} | Mekke: {t.mecca_hotel.name} "
              f"{t.mecca_hotel.distance_m or ''} | {t.airline or ''} | güven %{round(t.confidence * 100)}")
    return 0 if page.tours else 1


def cmd_feed_validate(args) -> int:
    from .engine.feed import parse_feed

    target = args.target
    content = httpx.get(target, timeout=30).content if target.startswith(("http://", "https://")) else Path(target).read_bytes()
    tours, errors = parse_feed(content, source_id="besleme", agency="besleme")
    print(f"Geçerli tur: {len(tours)}")
    for e in errors:
        print(f"  HATA {e}")
    return 0 if not errors else 1


def cmd_registry(args) -> int:
    from .config import DIYANET_AGENCY_LIST_URL
    from .db import DB
    from .fetcher import Fetcher
    from .registry import parse_agency_pdf, strip_personal

    db = DB()
    if args.strip:
        from .sources import raw_sources
        try:
            strip_personal(db, raw_sources())
        except (RuntimeError, sqlite3.OperationalError) as e:
            print(f"HATA: {e}")
            return 1
        finally:
            db.close()
        print("Diyanet listesindeki kişisel veriler ve ham sayfa alıntıları silindi; taradığımız acentelerin yetki bilgisi duruyor.")
        return 0
    with Fetcher() as f:
        reg = parse_agency_pdf(f.get(DIYANET_AGENCY_LIST_URL).content)
    db.save_registry(reg)
    db.set_meta("registry", {"count": reg.count, "url": DIYANET_AGENCY_LIST_URL})
    db.set_meta("registry_updated", datetime.now().isoformat(timespec="seconds"))
    print(f"Diyanet yetkili acente listesi: {reg.count} acente")
    return 0


def cmd_add(args) -> int:
    from .engine.pipeline import sitemap_urls
    from .extractors.html import page_links, soup_of
    from .fetcher import Blocked, Fetcher

    parts = urlsplit(args.url if "://" in args.url else "https://" + args.url)
    base = f"{parts.scheme}://{parts.netloc}"
    with Fetcher() as f:
        cands = sitemap_urls(f, base, ["umre"], ["blog", "haber", "makale", "hac-", "iletisim"], limit=60)
        if not cands:
            try:
                cands = page_links(soup_of(f.get(base).text), base, ["umre"], ["blog", "haber", "makale"])
            except (Blocked, httpx.HTTPError) as e:
                print(json.dumps({"error": str(e)}, ensure_ascii=False))
                return 1
    sid = re.sub(r"[^a-z0-9]+", "", parts.netloc.lower().replace("www.", "").split(".")[0])
    print(json.dumps({"id": sid, "name": sid.capitalize() + " Turizm", "base_url": base,
                      "start_urls": sorted(cands, key=lambda u: (u.count("/"), len(u)))[:5],
                      "follow_links": True, "enabled": True}, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="umrebul", description="UmreBul platformu")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("crawl", help="şimdi tara")
    p.add_argument("--source", action="append", help="yalnızca bu kaynak(lar)")
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--no-cache", action="store_true")
    p.add_argument("--due", action="store_true", help="yalnızca tarama sıklığı dolan kaynaklar")
    p.set_defaults(func=cmd_crawl)

    p = sub.add_parser("export", help="sunucusuz yayın dosyalarını üret")
    p.add_argument("--out", default="dist")
    p.add_argument("--min-tours", type=int, default=None, help="bundan az güncel tur varsa yayın üretme")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("worker", help="sürekli tarama motoru")
    p.add_argument("--interval", type=float, default=60)
    p.add_argument("--workers", type=int, default=4)
    p.set_defaults(func=cmd_worker)

    p = sub.add_parser("serve", help="web sunucusu")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8840)
    p.add_argument("--scheduler", action="store_true", help="tarama motorunu sunucunun içinde çalıştır")
    p.set_defaults(func=cmd_serve)

    sub.add_parser("status", help="kaynak durumu").set_defaults(func=cmd_status)

    p = sub.add_parser("test-url", help="bir adresten tur çıkarmayı dene")
    p.add_argument("url")
    p.add_argument("--source")
    p.add_argument("--all-umre", action="store_true")
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(func=cmd_test_url)

    p = sub.add_parser("feed-validate", help="acente beslemesini doğrula")
    p.add_argument("target")
    p.set_defaults(func=cmd_feed_validate)

    p = sub.add_parser("registry", help="Diyanet listesini güncelle")
    p.add_argument("--strip", action="store_true", help="indirmeden, eldeki listedeki ad ve telefonları sil")
    p.set_defaults(func=cmd_registry)

    p = sub.add_parser("add", help="yeni kaynak öner")
    p.add_argument("url")
    p.set_defaults(func=cmd_add)
    return ap


def main(argv: list[str] | None = None) -> int:
    _utf8()
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(asctime)s %(name)s: %(message)s")
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
