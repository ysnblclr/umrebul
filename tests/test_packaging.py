"""Paketleme: .bat dosyaları, Dockerfile, docker-compose, .dockerignore ve bağımlılık sabitlemeleri.

Bu dosyalar çalışan koddan ayrı olduğu için bozulmaları ancak kullanıcı çift tıkladığında fark edilir;
burada en sık hatalar (LF satır sonu, BOM, yanlış yol, sabitlenmemiş sürüm) önceden yakalanır.
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BATS = sorted(ROOT.glob("*.bat"))


def test_bat_files_exist():
    names = {p.name for p in BATS}
    assert {"baslat.bat", "tara.bat", "motor.bat", "test.bat",
            "docker-baslat.bat", "docker-durdur.bat", "docker-guncelle.bat", "docker-kaldir.bat"} <= names


@pytest.mark.parametrize("bat", BATS, ids=lambda p: p.name)
def test_bat_crlf_no_bom(bat):
    # cmd.exe, LF satır sonlu ve UTF-8 (chcp 65001) dosyalarda satırları kaydırıp komutları bozar
    raw = bat.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), "BOM ilk satırı bozar (@echo off tanınmaz)"
    assert b"\n" in raw
    assert raw.count(b"\n") == raw.count(b"\r\n"), "tüm satırlar CRLF olmalı"


@pytest.mark.parametrize("bat", BATS, ids=lambda p: p.name)
def test_bat_header(bat):
    lines = bat.read_text("utf-8").splitlines()
    assert lines[0] == "@echo off"
    assert "chcp 65001" in lines[1], "Türkçe karakterler için UTF-8 kod sayfası"
    assert any('cd /d "%~dp0"' in line for line in lines[:5]), "dosyanın bulunduğu klasörde çalışmalı"


@pytest.mark.parametrize("bat", BATS, ids=lambda p: p.name)
def test_bat_balanced_parens(bat):
    # echo içinde kaçırılmamış parantez, if bloğunu erken kapatır
    depth = 0
    for line in bat.read_text("utf-8").splitlines():
        s = line.strip()
        if s.lower().startswith("rem ") or s.startswith("::"):
            continue
        s = s.replace("^(", "").replace("^)", "")
        s = re.sub(r'"[^"]*"', "", s)
        depth += s.count("(") - s.count(")")
        assert depth >= 0, line
    assert depth == 0


def test_local_bat_uses_venv_python():
    for name in ("baslat.bat", "tara.bat", "motor.bat", "test.bat"):
        text = (ROOT / name).read_text("utf-8")
        assert r".venv\Scripts\python.exe" in text, name


def test_docker_bats_use_compose():
    assert "docker compose up -d" in (ROOT / "docker-baslat.bat").read_text("utf-8")
    assert "docker compose stop" in (ROOT / "docker-durdur.bat").read_text("utf-8")
    assert "--build" in (ROOT / "docker-guncelle.bat").read_text("utf-8")
    kaldir = (ROOT / "docker-kaldir.bat").read_text("utf-8")
    assert "docker compose down" in kaldir and "choice" in kaldir, "silmeden önce onay sorulmalı"


# ------------------------------------------------------------------ Docker
def _dockerfile() -> str:
    return (ROOT / "Dockerfile").read_text("utf-8")


def test_dockerfile_base_pinned_alpine():
    m = re.search(r"^ARG BASE=(\S+)", _dockerfile(), re.M)
    assert m and "alpine" in m.group(1) and "@sha256:" in m.group(1)


def test_dockerfile_small_and_safe():
    text = _dockerfile()
    assert "--no-cache-dir" in text and "--no-compile" in text
    assert "--only-binary=:all:" in text, "derleyici gerektiren kaynak paket kurulmamalı"
    assert "apk add --no-cache" in text
    assert re.search(r"^USER umrebul$", text, re.M), "root olmayan kullanıcı"
    assert "HEALTHCHECK" in text and "/health" in text
    assert "PYTHONDONTWRITEBYTECODE=1" in text


def test_dockerfile_copies_existing_paths():
    for src in re.findall(r"^COPY (?:--\S+ )*(\S+) \S+$", _dockerfile(), re.M):
        assert (ROOT / src).exists(), src


def test_dockerignore_excludes_heavy_dirs():
    lines = (ROOT / ".dockerignore").read_text("utf-8").splitlines()
    for d in (".venv", "data", "tests", ".git"):
        assert d in lines, d
    # İmajın ihtiyaç duyduğu tek araştırma dosyası dışarıda bırakılmamalı
    assert "!research/ilk20.json" in lines


def test_compose_single_service_with_limits():
    text = (ROOT / "docker-compose.yml").read_text("utf-8")
    assert re.search(r"^name: umrebul$", text, re.M)
    assert text.count("build: .") == 1, "web ve motor tek konteynerde"
    assert "container_name: umrebul" in text
    assert '"127.0.0.1:8840:8840"' in text, "varsayılan olarak yalnızca bu bilgisayara açık"
    assert "UMREBUL_LOCAL_NETS" in text
    assert "mem_limit:" in text and "max-size:" in text
    assert "umrebul-veri:/data" in text
    assert "restart: unless-stopped" in text


def test_entrypoint_seeds_then_serves():
    text = (ROOT / "docker" / "entrypoint.sh").read_text("utf-8")
    assert text.startswith("#!/bin/sh")
    assert b"\r\n" not in (ROOT / "docker" / "entrypoint.sh").read_bytes(), "Linux betiği LF olmalı"
    assert "/app/seed/umrebul.sqlite3" in text and "[ ! -f /data/umrebul.sqlite3 ]" in text
    assert "--host 0.0.0.0" in text and "--scheduler" in text


def test_seed_db_is_valid_and_small():
    import sqlite3
    seed = ROOT / "docker" / "seed" / "umrebul.sqlite3"
    if not seed.exists():
        pytest.skip("tohum veritabanı henüz üretilmedi")
    assert seed.stat().st_size < 10_000_000
    con = sqlite3.connect(f"file:{seed}?mode=ro", uri=True)
    try:
        assert con.execute("PRAGMA user_version").fetchone()[0] >= 2
        assert con.execute("SELECT COUNT(*) FROM tours").fetchone()[0] > 0
        assert con.execute("PRAGMA journal_mode").fetchone()[0] != "wal", "tek dosya olarak kopyalanabilmeli"
    finally:
        con.close()


# ------------------------------------------------------------------ bağımlılıklar
def _reqs(name: str) -> list[str]:
    return [line.strip() for line in (ROOT / name).read_text("utf-8").splitlines()
            if line.strip() and not line.startswith("#")]


@pytest.mark.parametrize("name", ["requirements.txt", "requirements-dev.txt"])
def test_requirements_pinned(name):
    for line in _reqs(name):
        if line.startswith("-r"):
            continue
        assert re.fullmatch(r"[A-Za-z0-9_.\-\[\]]+==[0-9][\w.]*", line), line


def test_soupsieve_not_broken_version():
    pins = dict(line.split("==") for line in _reqs("requirements.txt"))
    assert not pins["soupsieve"].startswith("3."), "soupsieve 3.0.1 bs4 ile bozuk"


def test_pyproject_entry_point():
    text = (ROOT / "pyproject.toml").read_text("utf-8")
    assert 'umrebul = "umrebul.cli:main"' in text
