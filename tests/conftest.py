"""Ortak test düzeni.

- Testler gerçek veriye ve ağa dokunmaz: UMREBUL_DATA geçici klasöre yönlendirilir, siteler MockTransport ile taklit edilir.
- `network` işaretli testler gerçek sitelere gider; varsayılan olarak çalışmaz (`pytest -m network`).
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

# umrebul içe aktarılmadan ÖNCE: veri klasörünü yalıt
_TMP = tempfile.mkdtemp(prefix="umrebul-test-")
os.environ["UMREBUL_DATA"] = _TMP
os.environ.pop("UMREBUL_ADMIN_TOKEN", None)
os.environ.pop("UMREBUL_SCHEDULER", None)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
import pytest  # noqa: E402

from umrebul.db import DB  # noqa: E402
from umrebul.engine.pipeline import Context  # noqa: E402
from umrebul.fetcher import Fetcher  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = date(2026, 10, 13)
RATES = {"USD": 40.0, "EUR": 45.0, "SAR": 10.0, "TRY": 1.0}


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text("utf-8")


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


class MockSite:
    """URL → yanıt eşlemesiyle sahte internet. Her isteği kaydeder.

    routes[url] = (durum, gövde, başlıklar) | gövde (200) | çağrılabilir(request) -> httpx.Response
    Tanımsız robots.txt → 404 (her şey serbest), tanımsız diğer adresler → 404.
    """

    def __init__(self, routes: dict | None = None):
        self.routes: dict = dict(routes or {})
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url)
        route = self.routes.get(url)
        if route is None:
            return httpx.Response(404, text="yok")
        if callable(route):
            return route(request)
        if isinstance(route, tuple):
            status, body, headers = (route + ({},))[:3] if len(route) == 2 else route
        else:
            status, body, headers = 200, route, {}
        headers = {"content-type": "text/html; charset=utf-8", **headers}
        content = body.encode("utf-8") if isinstance(body, str) else body
        return httpx.Response(status, content=content, headers=headers)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)

    def hits(self, url: str) -> int:
        return sum(1 for r in self.requests if str(r.url) == url)


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    Fetcher._host_next.clear()
    yield
    Fetcher._host_next.clear()


@pytest.fixture
def db(tmp_path) -> DB:
    d = DB(tmp_path / "test.sqlite3")
    yield d
    d.close()


@pytest.fixture
def site() -> MockSite:
    return MockSite()


@pytest.fixture
def ctx(site, tmp_path, db) -> Context:
    return Context(rates=dict(RATES), registry_text=fixture_text("registry_text.txt"), db=db, use_cache=False,
                   delay=0, transport=site.transport, cache_dir=tmp_path / "cache", sleep=lambda s: None,
                   today=TODAY, fetch_reputation=False)


@pytest.fixture
def sources_file(tmp_path, monkeypatch):
    """Geçici sources.json yazar ve UMREBUL_SOURCES ile gösterir. Kullanım: sources_file([{...}, ...])."""
    def write(sources: list[dict]) -> Path:
        p = tmp_path / "sources.json"
        p.write_text(json.dumps({"sources": sources}, ensure_ascii=False), "utf-8")
        monkeypatch.setenv("UMREBUL_SOURCES", str(p))
        return p
    return write


def pytest_collection_modifyitems(config, items):
    if "network" in (config.getoption("-m") or ""):
        return
    skip = pytest.mark.skip(reason="ağ testi: çalıştırmak için pytest -m network")
    for item in items:
        if "network" in item.keywords:
            item.add_marker(skip)
