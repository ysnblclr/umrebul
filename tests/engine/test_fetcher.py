"""Getirici: robots, Crawl-delay, koşullu istek, yeniden deneme, 429, bot koruması, kodlama, önbellek."""
import httpx
import pytest

from tests.conftest import MockSite
from umrebul.fetcher import Blocked, Fetcher, Response, retry_after_seconds

U = "https://site.test/umre"


def make(site: MockSite, tmp_path, **kw) -> Fetcher:
    sleeps: list[float] = []
    f = Fetcher(delay=0, use_cache=kw.pop("use_cache", False), transport=site.transport, cache_dir=tmp_path / "c",
                sleep=sleeps.append, backoff=1, **kw)
    f.sleeps = sleeps
    return f


def test_robots_disallow_blocks(tmp_path):
    site = MockSite({"https://site.test/robots.txt": "User-agent: *\nDisallow: /umre\n", U: "<p>gizli</p>"})
    with make(site, tmp_path) as f, pytest.raises(Blocked, match="robots"):
        f.get(U)
    assert site.hits(U) == 0  # yasaklı sayfaya hiç istek gitmez


def test_robots_specific_agent_rules(tmp_path):
    robots = "User-agent: UmreBulBot\nDisallow: /\n\nUser-agent: *\nAllow: /\n"
    site = MockSite({"https://site.test/robots.txt": robots, U: "ok"})
    with make(site, tmp_path) as f:
        assert not f.allowed(U)


def test_missing_robots_allows_and_5xx_robots_allows(tmp_path):
    site = MockSite({U: "ok"})
    with make(site, tmp_path) as f:
        assert f.get(U).text == "ok"
    site2 = MockSite({"https://site.test/robots.txt": (503, "bakım"), U: "ok"})
    with make(site2, tmp_path) as f:
        assert f.allowed(U)


def test_crawl_delay_is_respected_and_capped(tmp_path):
    site = MockSite({"https://site.test/robots.txt": "User-agent: *\nCrawl-delay: 7\n", U: "ok"})
    with make(site, tmp_path) as f:
        f.allowed(U)
        assert f.delay_for(U) == 7
    site = MockSite({"https://site.test/robots.txt": "User-agent: *\nCrawl-delay: 500\n"})
    with make(site, tmp_path) as f:
        f.allowed(U)
        assert f.delay_for(U) == 30


def test_conditional_request_uses_etag_and_304(tmp_path, db):
    calls = {"n": 0}

    def page(request: httpx.Request):
        calls["n"] += 1
        if request.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, text="<p>ilk</p>", headers={"etag": '"v1"', "content-type": "text/html"})

    site = MockSite({U: page})
    with make(site, tmp_path, db=db, cache_ttl=0) as f:
        first = f.get(U)
        second = f.get(U)
    assert not first.not_modified and second.not_modified and second.text == "<p>ilk</p>"
    assert f.stats["not_modified"] == 1 and calls["n"] == 2
    assert db.fetch_record(U)["last_status"] == 304


def test_retries_5xx_with_backoff_then_succeeds(tmp_path):
    seq = iter([httpx.Response(503, text="meşgul"), httpx.Response(502, text="x"), httpx.Response(200, text="tamam")])
    site = MockSite({U: lambda r: next(seq)})
    with make(site, tmp_path) as f:
        assert f.get(U).text == "tamam"
    assert f.stats["retries"] == 2 and len(f.sleeps) == 2 and f.sleeps[1] > f.sleeps[0]


def test_gives_up_after_max_retries(tmp_path):
    site = MockSite({U: (500, "hata")})
    with make(site, tmp_path, max_retries=2) as f, pytest.raises(httpx.HTTPStatusError):
        f.get(U)
    assert site.hits(U) == 3


def test_transport_error_retried(tmp_path):
    state = {"n": 0}

    def flaky(request):
        state["n"] += 1
        if state["n"] == 1:
            raise httpx.ConnectError("bağlantı koptu", request=request)
        return httpx.Response(200, text="geldi")

    with make(MockSite({U: flaky}), tmp_path) as f:
        assert f.get(U).text == "geldi"


def test_429_respects_retry_after(tmp_path):
    seq = iter([httpx.Response(429, headers={"retry-after": "12"}), httpx.Response(200, text="ok")])
    with make(MockSite({U: lambda r: next(seq)}), tmp_path) as f:
        assert f.get(U).text == "ok"
    assert 12 in f.sleeps


@pytest.mark.parametrize("value,expected", [("5", 5.0), ("abc", None), (None, None)])
def test_retry_after_parsing(value, expected):
    assert retry_after_seconds(value) == expected


def test_bot_wall_detected_and_not_retried(tmp_path):
    site = MockSite({U: (403, "<title>Just a moment...</title> cf-chl", {"cf-mitigated": "challenge"})})
    with make(site, tmp_path) as f, pytest.raises(Blocked, match="bot koruması"):
        f.get(U)
    assert site.hits(U) == 1


def test_plain_404_raises_http_error(tmp_path):
    with make(MockSite({}), tmp_path) as f, pytest.raises(httpx.HTTPStatusError):
        f.get(U)


def test_cache_hit_avoids_network(tmp_path):
    site = MockSite({U: "önbellek"})
    with make(site, tmp_path, use_cache=True, cache_ttl=3600) as f:
        f.get(U)
        again = f.get(U)
    assert again.from_cache and site.hits(U) == 1 and f.stats["cache_hits"] == 1


@pytest.mark.parametrize("content,ctype,expected", [
    ("Günlük".encode("utf-8"), "text/html; charset=utf-8", "Günlük"),
    ("Günlük".encode("windows-1254"), "text/html; charset=windows-1254", "Günlük"),
    ('<meta charset="utf-8">Günlük'.encode("utf-8"), "text/html", '<meta charset="utf-8">Günlük'),
    ("Günlük ".encode("utf-8") + b"\xff", "text/html", "Günlük �"),   # tek bozuk bayt tüm sayfayı bozmaz
])
def test_charset_decoding(content, ctype, expected):
    assert Response("u", 200, content, ctype).text == expected


def test_pdf_detection():
    assert Response("u", 200, b"%PDF-1.7", "application/octet-stream").is_pdf
    assert not Response("u", 200, b"<html>", "text/html").is_pdf


def test_prune_cache_removes_only_old_files(tmp_path):
    import os
    import time

    from umrebul.fetcher import prune_cache
    old, new = tmp_path / "eski.bin", tmp_path / "yeni.bin"
    old.write_bytes(b"x" * 100)
    new.write_bytes(b"y" * 10)
    past = time.time() - 5 * 86400
    os.utime(old, (past, past))
    assert prune_cache(tmp_path, max_age_days=2) == {"removed": 1, "freed_bytes": 100}
    assert not old.exists() and new.exists()
    assert prune_cache(tmp_path / "yok") == {"removed": 0, "freed_bytes": 0}


def test_cache_is_compressed_and_legacy_readable(tmp_path):
    big = "<p>" + "Umre turu fiyatları " * 2000 + "</p>"
    site = MockSite({U: big})
    with make(site, tmp_path, use_cache=True, cache_ttl=3600) as f:
        f.get(U)
        gz = list((tmp_path / "c").glob("*.gz"))
        assert len(gz) == 1 and gz[0].stat().st_size < len(big.encode()) / 5
        assert f.get(U).text == big
        key = gz[0].stem
        gz[0].unlink()
        (tmp_path / "c" / f"{key}.bin").write_bytes(b"eski bicim")
        assert f.get(U).content == b"eski bicim"
