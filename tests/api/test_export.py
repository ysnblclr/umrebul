"""Sunucusuz yayın: dosyalar eksiksiz mi, tarayıcı araması sunucuyla aynı sonucu veriyor mu, özel veri sızıyor mu?"""
import json
import random
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from tests.conftest import TODAY
from umrebul import scoring
from umrebul.api import SORTS, create_app
from umrebul.export import ASSETS, ExportError, export_site, static_index

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import make_seed  # noqa: E402
import qa_server  # noqa: E402

needs_node = pytest.mark.skipif(not shutil.which("node"), reason="Node.js yok")


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    """Depodaki gerçek veriyle (bugüne ötelenmiş) sunucu ve yayın çıktısı."""
    tmp = tmp_path_factory.mktemp("yayin")
    db = qa_server.fresh_copy(tmp / "db.sqlite3")
    stats = export_site(db, tmp / "dist")
    yield {"db": db, "out": tmp / "dist", "stats": stats, "client": TestClient(create_app(db, scheduler=False))}
    db.close()


def data(out, name):
    return json.loads((out / "data" / f"{name}.json").read_text("utf-8"))


# ------------------------------------------------------------------ dosyalar
def test_output_files(real):
    files = {p.relative_to(real["out"]).as_posix() for p in real["out"].rglob("*") if p.is_file()}
    assert files == {"index.html", "_headers", *(f"static/{a}" for a in ASSETS),
                     *(f"data/{n}.json" for n in ("tours", "meta", "agencies", "sources"))}
    assert real["stats"]["tours"] == len(data(real["out"], "tours")) >= 300
    assert real["stats"]["bytes"] < 3_000_000


def test_index_only_references_exported_files(real):
    html = (real["out"] / "index.html").read_text("utf-8")
    assert '<html lang="tr" data-kaynak="statik">' in html
    refs = re.findall(r'(?:src|href)="(static/[^"?]+)', html)
    assert refs and all((real["out"] / r).exists() for r in refs)
    css = (real["out"] / "static" / "styles.css").read_text("utf-8")
    assert all((real["out"] / "static" / f).exists() for f in re.findall(r'@import url\("([^"?]+)', css))


def test_static_index_refuses_unknown_layout():
    with pytest.raises(ExportError):
        static_index('<html lang="en"><script src="/static/x.js"></script></html>')
    with pytest.raises(ExportError):
        static_index('<html lang="tr"><a href="/admin">panel</a></html>')


def test_json_matches_api(real):
    for name in ("meta", "agencies", "sources"):
        assert data(real["out"], name) == real["client"].get(f"/api/{name}").json()


def test_csp_allows_page_scripts():
    # Satır içi betik ya da olay özniteliği, yayındaki güvenlik kuralı yüzünden çalışmaz
    html = (ROOT / "web" / "index.html").read_text("utf-8")
    assert not re.findall(r"<script(?![^>]*\bsrc=)", html)
    for f in ("index.html", "app.js"):
        assert not re.findall(r"\son[a-z]+=\"", (ROOT / "web" / f).read_text("utf-8")), f


# ------------------------------------------------------------------ güvenlik ağları
def test_too_few_tours_stops_and_keeps_old_output(seeded, tmp_path):
    export_site(seeded, tmp_path / "d", today=TODAY, min_tours=1)
    before = (tmp_path / "d" / "data" / "tours.json").read_bytes()
    with pytest.raises(ExportError, match="güncel tur"):
        export_site(seeded, tmp_path / "d", today=TODAY, min_tours=50)
    assert (tmp_path / "d" / "data" / "tours.json").read_bytes() == before


def test_foreign_folder_is_not_deleted(seeded, tmp_path):
    (tmp_path / "belgeler").mkdir()
    (tmp_path / "belgeler" / "tez.txt").write_text("önemli")
    with pytest.raises(ExportError, match="silinmedi"):
        export_site(seeded, tmp_path / "belgeler", today=TODAY, min_tours=1)
    assert (tmp_path / "belgeler" / "tez.txt").exists()


def test_disabled_and_past_tours_not_exported(seeded, tmp_path):
    export_site(seeded, tmp_path / "d", today=TODAY, min_tours=1)
    titles = {t["title"] for t in data(tmp_path / "d", "tours")}
    assert "Ucuz Servisli" in titles
    assert not titles & {"Görünmemeli", "Geçmiş Tur"}


PHONE = re.compile(r"(?:Cep|Tel)\s*:\s*0|(?<!\d)05\d{2} \d{3} \d{2} \d{2}(?!\d)")


def test_no_personal_data_in_export_or_seed(real):
    # Diyanet PDF'inde yetkili adları ve cep telefonları var; ne yayına ne depoya girmeli
    for p in (real["out"] / "data").iterdir():
        assert not PHONE.search(p.read_text("utf-8")), p.name
    seed = qa_server.SEED.read_bytes().decode("utf-8", "ignore")
    assert not PHONE.search(seed)
    assert real["db"].agencies() == []


def test_make_seed_strips_registry_but_keeps_verification(seeded, tmp_path):
    from umrebul.registry import verify
    seeded.set_meta("registry_text", "1 1234 HİSAR TURİZM HİSAR LTD. Cep: 0500 111 22 33 AD SOYAD 2 77 BAŞKA TUR Tel: 0500 1")
    seeded.start_run("elle")
    sources = [{"id": "hisar", "name": "Hisar Turizm", "tursab_no": "1234"}, {"id": "vahdet", "name": "Vahdet Turizm"}]
    make_seed.make_seed(seeded.path, tmp_path / "s.sqlite3", sources)
    raw = (tmp_path / "s.sqlite3").read_bytes().decode("utf-8", "ignore")
    assert "SOYAD" not in raw and "BAŞKA" not in raw and not PHONE.search(raw)
    out = make_seed.DB(tmp_path / "s.sqlite3")
    assert verify(out.registry_text(), "Hisar Turizm", "1234")[0]
    assert not verify(out.registry_text(), "Vahdet Turizm", None)[0]
    assert out.runs() == [] and len(out.active_tours()) == len(seeded.active_tours())
    out.close()


def test_strip_leaves_no_trace_in_database_files(seeded, monkeypatch, capsys):
    from umrebul import cli, db
    monkeypatch.setattr(db, "DB", lambda *a: seeded)
    seeded.set_meta("registry_text", "1 1234 HİSAR TURİZM Cep: 0500 111 22 33 GİZLİ KİŞİ")
    seeded.conn.execute("INSERT INTO agencies VALUES (1,'1234','HİSAR TURİZM GİZLİ KİŞİ')")
    seeded.conn.commit()
    path = seeded.path
    assert cli.main(["registry", "--strip"]) == 0
    raw = b"".join(p.read_bytes() for p in path.parent.glob(path.name + "*")).decode("utf-8", "ignore")
    assert "HISAR TURIZM" in raw or "HİSAR TURIZM" in raw
    assert "GİZLİ" not in raw and not PHONE.search(raw)


def test_deploy_cache_holds_only_stripped_database():
    wf = (ROOT / ".github" / "workflows" / "yayinla.yml").read_text("utf-8")
    assert set(re.findall(r"^ {10}path: (.+)$", wf, re.M)) == {"data/umrebul.sqlite3"}
    assert wf.index("crawl --due") < wf.index("registry --strip") < wf.index("actions/cache/save")


# ------------------------------------------------------------------ tarayıcı araması = sunucu araması
def queries(meta, n=70):
    rnd = random.Random(20261222)
    # Tüm liste: her sıralama ve her profil en az bir kez. Rastgele filtrelerde ilk 60 sonuç yeter (FastAPI'nin 900 KB'lık
    # yanıtı kodlaması testin süresini belirliyor).
    combos = [(s, list(scoring.PROFILES)[i % len(scoring.PROFILES)]) for i, s in enumerate(SORTS)]
    out = [{"room": 4, "sort": s, "profile": p, "limit": 500} for s, p in combos]
    agencies = [a["id"] for a in meta["agencies"]]
    pick = lambda xs, k: rnd.sample(xs, min(k, len(xs)))  # noqa: E731
    for _ in range(n):
        q = {"room": rnd.choice([1, 2, 3, 4, 5]), "sort": rnd.choice(list(SORTS)), "profile": rnd.choice(list(scoring.PROFILES))}
        extras = {
            "city": rnd.choice(meta["cities"] or [""]), "month": rnd.choice(meta["months"]), "price_max": rnd.choice([1500, 2000, 3000]),
            "max_dist": rnd.choice([300, 700, 1500]), "stars_min": rnd.choice([3, 4, 5]), "first_city": rnd.choice(["Mekke", "Medine"]),
            "min_rep": rnd.choice([3, 4]), "direct": "true", "verified_only": "true", "top20": "true",
            "airline": pick(meta["airlines"], 2), "tag": pick(meta["tags"], 1), "agency": pick(agencies, 5),
        }
        for k in rnd.sample(sorted(extras), rnd.randint(0, 3)):
            q[k] = extras[k]
        if rnd.random() < 0.3:
            q["min_days"], q["max_days"] = rnd.choice([(1, 9), (10, 13), (14, 17), (26, 60)])
        out.append(q)
    return [urlencode({"limit": 60, **q}, doseq=True) for q in out]


@needs_node
def test_browser_search_equals_server_search(real):
    qs = queries(data(real["out"], "meta"))
    payload = {"tours": data(real["out"], "tours"), "today": date.today().isoformat(), "queries": qs}
    p = subprocess.run(["node", str(ROOT / "tests" / "js" / "arama_kosucu.js")], input=json.dumps(payload), capture_output=True,
                       text=True, encoding="utf-8", timeout=120)
    assert p.returncode == 0, p.stderr
    nonempty = 0
    for q, js in zip(qs, json.loads(p.stdout), strict=True):
        r = real["client"].get("/api/search?" + q)
        assert r.status_code == 200, q
        py = r.json()
        assert js["total"] == py["total"], q
        fields = ("id", "price_usd", "room_exact", "score", "score_parts", "price_drop_usd")
        assert js["items"] == [[t[k] for k in fields] for t in py["items"]], q
        nonempty += py["total"] > 0
    assert nonempty > len(qs) * 0.6  # karşılaştırma boş listelerle geçmesin


@needs_node
def test_browser_profiles_equal_server_profiles():
    js = subprocess.run(["node", "-p", "JSON.stringify(require('./web/arama.js').PROFILES)"], cwd=ROOT, capture_output=True, text=True, check=True)
    assert json.loads(js.stdout) == scoring.PROFILES


# ------------------------------------------------------------------ komut satırı ve QA sunucusu
def test_cli_export(seeded, tmp_path, monkeypatch, capsys):
    from umrebul import cli, db
    monkeypatch.setattr(db, "DB", lambda *a: seeded)
    monkeypatch.setattr("umrebul.export.date", type("D", (), {"today": staticmethod(lambda: TODAY)}))
    assert cli.main(["export", "--out", str(tmp_path / "d"), "--min-tours", "1"]) == 0
    assert "tur" in capsys.readouterr().out
    assert cli.main(["export", "--out", str(tmp_path / "e")]) == 1
    assert "HATA" in capsys.readouterr().out


def test_cli_crawl_due(seeded, monkeypatch, capsys):
    from umrebul import cli, db
    from umrebul.engine import worker
    monkeypatch.setattr(db, "DB", lambda *a: seeded)
    results = iter([None, {"started": False, "message": "sürüyor"},
                    {"started": True, "run_id": 1, "status": "tamamlandı", "tours": 5, "errors": 1, "sources": 2},
                    {"started": True, "run_id": 2, "status": "başarısız", "tours": 0, "errors": 2, "sources": 2}])
    monkeypatch.setattr(worker, "tick", lambda *a, **k: next(results))
    assert [cli.main(["crawl", "--due"]) for _ in range(4)] == [0, 2, 0, 1]


def test_qa_server_serves_both_versions(tmp_path):
    c = TestClient(qa_server.build_app(tmp_path), client=("127.0.0.1", 50000))
    assert c.get("/").status_code == 200 and "data-kaynak" not in c.get("/").text
    page = c.get("/yayin/")
    assert 'data-kaynak="statik"' in page.text and "script" in page.text
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert len(c.get("/yayin/data/tours.json").json()) == c.get("/api/search?limit=1").json()["total"]
    assert c.get("/api/admin/overview").status_code == 200
