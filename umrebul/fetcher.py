"""Nazik HTTP istemcisi.

- robots.txt (kendi indirdiğimiz) ve Crawl-delay
- alan adı başına ortak bekleme (paralel iş parçacıkları arasında da)
- koşullu istek: ETag / Last-Modified ile değişmeyen sayfa 304 döner, gövde diskten okunur
- yeniden deneme: bağlantı hatası, zaman aşımı ve 5xx için üstel geri çekilme; 429'da Retry-After
- bot koruması (Cloudflare vb.) tespiti
- test için: `transport` (httpx.MockTransport) ve `sleep` enjekte edilebilir
"""
from __future__ import annotations

import gzip
import hashlib
import json
import logging
import random
import re
import threading
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from .config import CACHE_DIR, CACHE_TTL_SECONDS, REQUEST_DELAY_SECONDS, USER_AGENT

log = logging.getLogger(__name__)

RETRY_STATUSES = {500, 502, 503, 504}
MAX_CRAWL_DELAY = 30.0
MAX_RETRY_AFTER = 120.0


class Blocked(Exception):
    """robots.txt yasağı veya bot koruması (yeniden denemenin anlamı yok)."""


@dataclass
class Response:
    url: str
    status: int
    content: bytes
    content_type: str
    from_cache: bool = False
    not_modified: bool = False

    @property
    def content_hash(self) -> str:
        return hashlib.sha1(self.content).hexdigest()

    @property
    def text(self) -> str:
        # Önce sunucunun / sayfanın bildirdiği karakter kümesi; tek bir bozuk bayt yüzünden
        # tüm sayfayı latin-1 sanıp "GÃ¼nlÃ¼k" üretmemek için hatalı baytlar değiştirilir.
        declared = None
        m = re.search(r"charset=([\w-]+)", self.content_type or "", re.I) or \
            re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", self.content[:4096], re.I)
        if m:
            declared = m.group(1).decode() if isinstance(m.group(1), bytes) else m.group(1)
        for enc in [e for e in (declared, "utf-8") if e]:
            try:
                return self.content.decode(enc)
            except (UnicodeDecodeError, LookupError):
                continue
        bad = self.content[:200000].decode("utf-8", "replace").count("�")
        if bad < 50:
            return self.content.decode("utf-8", "replace")
        return self.content.decode("windows-1254", "replace")

    @property
    def is_pdf(self) -> bool:
        return "pdf" in self.content_type or self.content[:5] == b"%PDF-"


def looks_like_bot_wall(r: httpx.Response) -> bool:
    if r.status_code not in (403, 429, 503):
        return False
    head = r.content[:20000].lower()
    return (b"cf-" in head or b"just a moment" in head or b"captcha" in head
            or r.headers.get("cf-mitigated") is not None)


def retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        try:
            return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
        except (TypeError, ValueError):
            return None


def prune_cache(cache_dir: Path | None = None, max_age_days: float = 2.0) -> dict:
    """Disk önbelleğinden eski sayfaları siler; veri klasörünün zamanla büyümesini önler.
    Koşullu istek (ETag) için gereken son sürümler 2 gün boyunca tutulur."""
    root = Path(cache_dir or CACHE_DIR)
    if not root.exists():
        return {"removed": 0, "freed_bytes": 0}
    cutoff = time.time() - max_age_days * 86400
    removed = freed = 0
    for p in root.iterdir():
        try:
            st = p.stat()
            if p.is_file() and st.st_mtime < cutoff:
                freed += st.st_size
                p.unlink()
                removed += 1
        except OSError:
            continue
    return {"removed": removed, "freed_bytes": freed}


class Fetcher:
    # Alan adı başına sıradaki boş zaman dilimi TÜM Fetcher örnekleri arasında ortaktır:
    # paralel taramada bile aynı siteye istekler arasında en az `delay` saniye kalır.
    _host_next: dict[str, float] = {}
    _host_lock = threading.Lock()

    def __init__(self, delay: float = REQUEST_DELAY_SECONDS, cache_ttl: int = CACHE_TTL_SECONDS, use_cache: bool = True,
                 *, transport: httpx.BaseTransport | None = None, cache_dir: Path | None = None, db=None,
                 max_retries: int = 3, backoff: float = 2.0, sleep=time.sleep, user_agent: str = USER_AGENT):
        self.delay = delay
        self.cache_ttl = cache_ttl
        self.use_cache = use_cache
        self.cache_dir = Path(cache_dir or CACHE_DIR)
        self.db = db                      # verilirse koşullu istek kayıtları (fetch_log) tutulur
        self.max_retries = max_retries
        self.backoff = backoff
        self.sleep = sleep
        self.user_agent = user_agent
        self.stats = {"requests": 0, "retries": 0, "not_modified": 0, "cache_hits": 0}
        self._robots: dict[str, RobotFileParser | None] = {}
        self._crawl_delay: dict[str, float] = {}
        self.client = httpx.Client(
            headers={
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml,application/pdf;q=0.9,*/*;q=0.8",
                "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
            },
            follow_redirects=True,
            timeout=httpx.Timeout(30.0, connect=15.0),
            transport=transport,
        )
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def close(self) -> None:
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ------------------------------------------------------------ robots
    def _origin(self, url: str) -> str:
        p = urlsplit(url)
        return f"{p.scheme}://{p.netloc}"

    def allowed(self, url: str) -> bool:
        origin = self._origin(url)
        if origin not in self._robots:
            rp: RobotFileParser | None = RobotFileParser()
            try:
                # robotparser'ın kendi indiricisi UA göndermediği için bazı sunucular 403 döner
                # ve her şey yasak sanılır; bu yüzden kendimiz indiriyoruz.
                r = self.client.get(origin + "/robots.txt", timeout=15)
                if r.status_code >= 500:
                    rp = None  # geçici hata: izinli varsay
                elif r.status_code >= 400:
                    rp.parse([])  # robots.txt yok = her şey serbest
                else:
                    rp.parse(r.text.splitlines())
                    cd = rp.crawl_delay(self._ua_token()) or rp.crawl_delay("*")
                    if cd:
                        self._crawl_delay[origin] = min(float(cd), MAX_CRAWL_DELAY)
            except httpx.HTTPError:
                rp = None
            self._robots[origin] = rp
        rp = self._robots[origin]
        return True if rp is None else rp.can_fetch(self._ua_token(), url)

    def _ua_token(self) -> str:
        return self.user_agent.split("/")[0]

    def delay_for(self, url: str) -> float:
        return max(self.delay, self._crawl_delay.get(self._origin(url), 0.0))

    # ------------------------------------------------------------ disk önbelleği
    # Gövdeler gzip ile sıkıştırılır (HTML genelde 8-10 kat küçülür); veri klasörü küçük kalır.
    def _cache_key(self, url: str) -> str:
        return hashlib.sha1(url.encode()).hexdigest()

    def _cache_read(self, url: str, max_age: float | None) -> Response | None:
        key = self._cache_key(url)
        meta = self.cache_dir / f"{key}.json"
        body = self.cache_dir / f"{key}.gz"
        legacy = self.cache_dir / f"{key}.bin"   # eski, sıkıştırılmamış biçim
        path = body if body.exists() else legacy
        if not (path.exists() and meta.exists()):
            return None
        if max_age is not None and time.time() - path.stat().st_mtime >= max_age:
            return None
        raw = path.read_bytes()
        try:
            content = gzip.decompress(raw) if path is body else raw
        except (OSError, EOFError):
            return None
        m = json.loads(meta.read_text("utf-8"))
        return Response(m["url"], m["status"], content, m["content_type"], from_cache=True)

    def _cache_put(self, url: str, resp: Response) -> None:
        key = self._cache_key(url)
        (self.cache_dir / f"{key}.gz").write_bytes(gzip.compress(resp.content, compresslevel=6))
        (self.cache_dir / f"{key}.json").write_text(
            json.dumps({"url": resp.url, "status": resp.status, "content_type": resp.content_type}), "utf-8")
        (self.cache_dir / f"{key}.bin").unlink(missing_ok=True)

    # ------------------------------------------------------------ hız sınırı
    def _wait_turn(self, url: str) -> None:
        host = urlsplit(url).netloc
        delay = self.delay_for(url)
        with Fetcher._host_lock:  # sıradaki boş zaman dilimini ayır
            slot = max(time.time(), Fetcher._host_next.get(host, 0))
            Fetcher._host_next[host] = slot + delay
        wait = slot - time.time()
        if wait > 0:
            self.sleep(wait)

    # ------------------------------------------------------------ get
    def get(self, url: str) -> Response:
        if self.use_cache:
            cached = self._cache_read(url, self.cache_ttl)
            if cached:
                self.stats["cache_hits"] += 1
                return cached
        if not self.allowed(url):
            raise Blocked(f"robots.txt izin vermiyor: {url}")

        headers = {}
        record = self.db.fetch_record(url) if self.db else None
        stale = self._cache_read(url, None) if record else None
        if record and stale:
            if record.get("etag"):
                headers["If-None-Match"] = record["etag"]
            if record.get("last_modified"):
                headers["If-Modified-Since"] = record["last_modified"]

        r = self._request_with_retries(url, headers)

        if r.status_code == 304 and stale:
            self.stats["not_modified"] += 1
            stale.from_cache, stale.not_modified = True, True
            if self.db:
                self.db.save_fetch_record(url, record.get("etag"), record.get("last_modified"), stale.content_hash, 304)
            return stale
        if looks_like_bot_wall(r):
            raise Blocked(f"bot koruması (HTTP {r.status_code}): {url}")
        if r.status_code >= 400:
            raise httpx.HTTPStatusError(f"HTTP {r.status_code}: {url}", request=r.request, response=r)
        resp = Response(str(r.url), r.status_code, r.content, r.headers.get("content-type", ""))
        self._cache_put(url, resp)
        if self.db:
            self.db.save_fetch_record(url, r.headers.get("etag"), r.headers.get("last-modified"), resp.content_hash, r.status_code)
        return resp

    def _request_with_retries(self, url: str, headers: dict) -> httpx.Response:
        attempt = 0
        while True:
            self._wait_turn(url)
            self.stats["requests"] += 1
            try:
                r = self.client.get(url, headers=headers)
            except (httpx.TransportError, httpx.TimeoutException) as e:
                if attempt >= self.max_retries:
                    raise
                self._backoff(attempt, f"{type(e).__name__}: {url}")
                attempt += 1
                continue
            if r.status_code == 429 and not looks_like_bot_wall(r) and attempt < self.max_retries:
                wait = retry_after_seconds(r.headers.get("retry-after"))
                self.stats["retries"] += 1
                self.sleep(min(wait if wait is not None else self.backoff * 2 ** attempt, MAX_RETRY_AFTER))
                attempt += 1
                continue
            if r.status_code in RETRY_STATUSES and not looks_like_bot_wall(r) and attempt < self.max_retries:
                self._backoff(attempt, f"HTTP {r.status_code}: {url}")
                attempt += 1
                continue
            return r

    def _backoff(self, attempt: int, why: str) -> None:
        self.stats["retries"] += 1
        wait = self.backoff * (2 ** attempt) * (1 + random.random() * 0.25)
        log.info("yeniden denenecek (%s), %.1f sn", why, wait)
        self.sleep(wait)
