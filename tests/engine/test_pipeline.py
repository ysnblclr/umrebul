"""Boru hattı uçtan uca: sahte sitelerle tarama, detay zenginleştirme, besleme, engellenme, görüntüleyici yokluğu."""
import json

import httpx
import pytest

from tests.conftest import TODAY, fixture_bytes, fixture_text
from umrebul.engine import render
from umrebul.engine.pipeline import run_source, sitemap_urls
from umrebul.models import Source

BASE = "https://ornek.test"


def src(**kw) -> Source:
    base = dict(id="ornek", name="Altınyol Turizm", base_url=BASE, start_urls=[f"{BASE}/umre"], follow_details=True)
    return Source(**{**base, **kw})


def test_site_crawl_end_to_end(site, ctx):
    site.routes.update({
        f"{BASE}/umre": fixture_text("sites/card_grid.html"),
        f"{BASE}/umre/10-gun-luks-umre": fixture_text("sites/nextjs_detail.html"),
        f"{BASE}/umre/15-gun-ekonomik-umre": fixture_text("sites/detail_sections.html"),
    })
    res = run_source(src(), ctx)
    assert res.status == "ok" and res.pages == 1 and res.methods == ["kart"]
    titles = {t.title: t for t in res.tours}
    lux = titles["10 Gün Lüks Umre Turu"]
    assert lux.license_verified and "7593" in lux.license_note        # JSON-LD'deki TÜRSAB no kayıt defterinde
    assert lux.agency_rating == 4.6
    assert len(lux.included) == 5 and lux.prices_try[4] == 2400 * 40   # detaydan dahil listesi + kur
    eco = titles["15 Gün Ekonomik Servisli Umre"]
    assert eco.conditions.get("odeme") and eco.conditions.get("iptal")
    assert site.hits(f"{BASE}/umre/10-gun-luks-umre") == 1


def test_detail_fetch_limit(site, ctx):
    site.routes[f"{BASE}/umre"] = fixture_text("sites/card_grid.html")
    run_source(src(max_details=1), ctx)
    detail_hits = sum(1 for r in site.requests if "/umre/" in str(r.url))
    assert detail_hits == 1


def test_follow_links_depth_and_pdf(site, ctx, monkeypatch):
    index = '<a href="/umre/a">A</a><a href="/umre/b">B</a><a href="/blog/umre">Blog</a><a href="/doc/umre-turlari.pdf">PDF</a>'
    page = ('<div><h3>{t}</h3><p>10 Gün</p><p>15 Kasım 2026 - 24 Kasım 2026</p>'
            '<p>4 Kişilik Oda 1.500 $</p><a href="/umre/derin">derin</a></div>')
    site.routes.update({f"{BASE}/umre": index, f"{BASE}/umre/a": page.format(t="A Umre"), f"{BASE}/umre/b": page.format(t="B Umre"),
                        f"{BASE}/doc/umre-turlari.pdf": (200, b"%PDF-1.4", {"content-type": "application/pdf"})})
    monkeypatch.setattr("umrebul.extractors.pdf_text_pages", lambda c: [""])
    res = run_source(src(follow_links=True, follow_details=False), ctx)
    urls = [str(r.url) for r in site.requests]
    assert f"{BASE}/umre/derin" not in urls          # derinlik 1
    assert not any("/blog/" in u for u in urls)      # dışlanan
    assert f"{BASE}/doc/umre-turlari.pdf" in urls     # PDF izlenir
    assert {t.title for t in res.tours} == {"A Umre", "B Umre"}
    assert any("OCR" in e for e in res.errors)


def test_expired_and_quarantined_counts(site, ctx):
    html = ('<div><h3>Geçmiş Umre</h3><p>10 Gün</p><p>01.09.2026 - 10.09.2026</p><p>4 Kişilik Oda 1.500 $</p></div>'
            '<div><h3>Bozuk Umre</h3><p>10 Gün</p><p>15.11.2026 - 24.11.2026</p><p>4 Kişilik Oda 25.500 $</p></div>'
            '<div><h3>Normal Umre</h3><p>10 Gün</p><p>15.11.2026 - 24.11.2026</p><p>4 Kişilik Oda 1.600 $</p></div>')
    site.routes[f"{BASE}/umre"] = html
    res = run_source(src(follow_details=False), ctx)
    assert res.expired == 1                                   # geçmiş tarihli tur yayına girmez
    assert [t.title for t in res.tours] == ["Normal Umre"]    # 25.500 $ olağan aralık dışı: fiyat sayılmaz, tur oluşmaz
    assert res.quarantined == []


def test_blocked_site_status(site, ctx):
    site.routes[f"{BASE}/umre"] = (403, "<title>Just a moment...</title>", {"cf-mitigated": "challenge"})
    res = run_source(src(), ctx)
    assert res.status == "engellendi" and res.tours == []


def test_robots_disallowed_site_status(site, ctx):
    site.routes[f"{BASE}/robots.txt"] = "User-agent: *\nDisallow: /\n"
    res = run_source(src(), ctx)
    assert res.status == "engellendi" and res.pages == 0


def test_unreachable_site_is_error(site, ctx):
    res = run_source(src(), ctx)      # 404
    assert res.status == "hata" and res.pages == 0


def test_page_without_tours(site, ctx):
    site.routes[f"{BASE}/umre"] = "<main><p>Yakında yeni turlar</p></main>"
    res = run_source(src(), ctx)
    assert res.status == "tur bulunamadı" and res.pages == 1


def test_browser_render_unavailable(site, ctx, monkeypatch):
    monkeypatch.setattr(render, "available", lambda: False)
    site.routes[f"{BASE}/umre"] = fixture_text("sites/card_grid.html")
    res = run_source(src(render="browser"), ctx)
    assert res.status == "görüntüleyici yok" and site.hits(f"{BASE}/umre") == 0


def test_feed_source(site, ctx):
    site.routes[f"{BASE}/umrebul.json"] = (200, fixture_bytes("feed_invalid.json"), {"content-type": "application/json"})
    res = run_source(src(type="feed", start_urls=[f"{BASE}/umrebul.json"]), ctx)
    assert res.status == "kısmi"                              # hatalı satır varsa görev kısmi: yönetici beslemeyi düzeltsin
    assert [t.title for t in res.tours] == ["10 Günlük Umre"]
    assert sum(e.startswith("besleme:") for e in res.errors) == 4 and res.methods == ["besleme"]


def test_reputation_is_fetched_from_sikayetvar(site, ctx):
    payload = ('"brand":{"id":1,"name":"Altınyol Turizm","complaintCount":4,"rating":"3.0"},"companyStats":[{"period":"all",'
               '"resolveRatio":50,"surveyCount":2,"resolvedCount":1,"complaintCount":4,"starDistribution":[{"point":1,"count":1},'
               '{"point":5,"count":1}]}],"z":1')
    site.routes.update({
        f"{BASE}/umre": fixture_text("sites/card_grid.html"),
        "https://www.sikayetvar.com/altinyol-turizm": f"<script>self.__next_f.push([1,{json.dumps(payload)}])</script>",
    })
    ctx.fetch_reputation = True
    res = run_source(src(follow_details=False), ctx)
    assert res.reputation_checked and res.reputation["complaints"] == 4 and res.reputation["satisfaction"] == 50


def test_diyanet_is_always_verified_and_skips_reputation(site, ctx):
    site.routes[f"{BASE}/umre"] = fixture_text("sites/card_grid.html")
    ctx.fetch_reputation = True
    res = run_source(src(id="diyanet", name="Diyanet", follow_details=False), ctx)
    assert all(t.license_verified for t in res.tours) and not res.reputation_checked


def test_sitemap_discovery(site, ctx):
    site.routes.update({
        f"{BASE}/sitemap.xml": "<sitemapindex><sitemap><loc>https://ornek.test/s1.xml</loc></sitemap></sitemapindex>",
        f"{BASE}/s1.xml": "<urlset><url><loc>https://ornek.test/umre-turlari</loc></url><url><loc>https://ornek.test/blog/umre</loc></url>"
                          "<url><loc>https://ornek.test/hakkimizda</loc></url></urlset>",
    })
    with ctx.fetcher() as f:
        assert sitemap_urls(f, BASE, ["umre"], ["blog"]) == ["https://ornek.test/umre-turlari"]
