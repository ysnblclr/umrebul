"""İsteğe bağlı tarayıcı görüntüleyici: turları JavaScript ile yükleyen siteler için.

Kurulum (bir kez):  pip install playwright  &&  python -m playwright install chromium
Kaynakta `"render": "browser"` yazan siteler bununla açılır. Kurulu değilse görev "görüntüleyici yok" uyarısı verir.
Robots ve alan adı beklemesi normal getiriciyle aynı şekilde uygulanır.
"""
from __future__ import annotations

import logging
import threading

from ..fetcher import Blocked, Fetcher, Response

log = logging.getLogger(__name__)
_lock = threading.Lock()  # Playwright senkron API'si iş parçacığı başına tek tarayıcı ister; basitçe sıraya koyuyoruz


def available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return False
    return True


class RenderUnavailable(Exception):
    pass


def render(fetcher: Fetcher, url: str, wait_ms: int = 2500, timeout_ms: int = 45000) -> Response:
    if not available():
        raise RenderUnavailable("Playwright kurulu değil (pip install playwright && python -m playwright install chromium)")
    if not fetcher.allowed(url):
        raise Blocked(f"robots.txt izin vermiyor: {url}")
    fetcher._wait_turn(url)
    from playwright.sync_api import Error as PwError
    from playwright.sync_api import sync_playwright

    with _lock, sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=True)
        except PwError as e:
            raise RenderUnavailable(f"Chromium başlatılamadı: {e}") from e
        try:
            page = browser.new_page(user_agent=fetcher.user_agent, locale="tr-TR")
            resp = page.goto(url, wait_until="networkidle", timeout=timeout_ms)
            page.wait_for_timeout(wait_ms)
            html = page.content()
            status = resp.status if resp else 200
            final_url = page.url
        finally:
            browser.close()
    if status >= 400:
        raise Blocked(f"görüntüleyici HTTP {status}: {url}") if status in (403, 429, 503) else RuntimeError(f"HTTP {status}: {url}")
    return Response(final_url, status, html.encode("utf-8"), "text/html; charset=utf-8")
