"""Görev başına URL kuyruğu: normalleştirme, tekilleştirme, derinlik ve izin/yasak kuralları."""
from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = re.compile(r"^(utm_\w+|fbclid|gclid|yclid|mc_cid|mc_eid|_ga|ref|srsltid)$", re.I)


def normalize_url(url: str) -> str:
    """Parçayı ve izleme parametrelerini atar, şema/alan adını küçültür, sorgu parametrelerini sıralar."""
    p = urlsplit(url.strip())
    query = urlencode(sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not TRACKING_PARAMS.match(k)))
    path = p.path or "/"
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), path, query, ""))


@dataclass(frozen=True)
class Item:
    url: str
    depth: int


class Frontier:
    def __init__(self, start_urls: list[str], *, max_pages: int = 25, max_depth: int = 1,
                 allow: list[str] | None = None, deny: list[str] | None = None, same_host: bool = True):
        self.max_pages = max_pages
        self.max_depth = max_depth
        self.allow = [re.compile(a, re.I) for a in (allow or [])]
        self.deny = [re.compile(d, re.I) for d in (deny or [])]
        self.hosts = {urlsplit(u).netloc.lower() for u in start_urls}
        self.same_host = same_host
        self._queue: deque[Item] = deque()
        self._seen: set[str] = set()
        self.popped = 0
        for u in start_urls:
            self.add(u, 0, force=True)

    def __len__(self) -> int:
        return len(self._queue)

    def seen(self, url: str) -> bool:
        return normalize_url(url) in self._seen

    def accepts(self, url: str, depth: int) -> bool:
        if depth > self.max_depth:
            return False
        host = urlsplit(url).netloc.lower()
        if self.same_host and host not in self.hosts and not url.lower().endswith(".pdf"):
            return False
        if any(d.search(url) for d in self.deny):
            return False
        return not self.allow or any(a.search(url) for a in self.allow)

    def add(self, url: str, depth: int, *, force: bool = False) -> bool:
        if not url.lower().startswith(("http://", "https://")):
            return False
        key = normalize_url(url)
        if key in self._seen or (not force and not self.accepts(url, depth)):
            return False
        self._seen.add(key)
        # PDF broşürleri öne al: genelde en değerli içerik onlar
        if key.endswith(".pdf"):
            self._queue.appendleft(Item(url, depth))
        else:
            self._queue.append(Item(url, depth))
        return True

    def add_many(self, urls: list[str], depth: int) -> int:
        return sum(self.add(u, depth) for u in urls)

    def pop(self) -> Item | None:
        if not self._queue or self.popped >= self.max_pages:
            return None
        self.popped += 1
        return self._queue.popleft()
