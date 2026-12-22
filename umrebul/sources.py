"""Kaynak listesi (sources.json) okuma ve doğrulama."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .config import SOURCES_FILE
from .models import Source


def sources_path() -> Path:
    return Path(os.environ.get("UMREBUL_SOURCES", SOURCES_FILE))


def load_sources(path: Path | None = None) -> list[Source]:
    raw = json.loads(Path(path or sources_path()).read_text("utf-8"))
    sources = [Source(**s) for s in raw["sources"]]
    ids = [s.id for s in sources]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        raise ValueError(f"sources.json içinde tekrarlanan kaynak kimliği: {', '.join(sorted(dup))}")
    return sources


def raw_sources(path: Path | None = None) -> list[dict]:
    return json.loads(Path(path or sources_path()).read_text("utf-8"))["sources"]
