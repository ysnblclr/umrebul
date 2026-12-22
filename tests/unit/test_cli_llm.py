"""Komut satırı ve isteğe bağlı yapay zeka çıkarıcısı (sahte SDK ile; gerçek API'ye gidilmez)."""
import json
import sys
import types

import pytest

from tests.conftest import fixture_bytes, fixture_text
from umrebul import cli, crawl
from umrebul.extractors import llm
from umrebul.fetcher import Response


# ------------------------------------------------------------------ komut satırı
def test_parser_has_all_commands():
    p = cli.build_parser()
    for cmd in ("crawl", "worker", "serve", "status", "test-url", "feed-validate", "registry", "add"):
        assert p.parse_args([cmd] + (["x"] if cmd in ("test-url", "feed-validate", "add") else [])).cmd == cmd


def test_feed_validate_command(tmp_path, capsys):
    good = tmp_path / "f.json"
    good.write_bytes(fixture_bytes("feed_valid.json"))
    assert cli.main(["feed-validate", str(good)]) == 0
    assert "Geçerli tur: 2" in capsys.readouterr().out
    bad = tmp_path / "b.json"
    bad.write_bytes(fixture_bytes("feed_invalid.json"))
    assert cli.main(["feed-validate", str(bad)]) == 1
    assert capsys.readouterr().out.count("HATA") == 4


def test_status_command(db, sources_file, capsys, monkeypatch):
    sources_file([{"id": "a", "name": "A", "base_url": "https://a.test", "start_urls": ["https://a.test"]}])
    monkeypatch.setattr("umrebul.db.DB", lambda *a, **k: db)
    db.add_alert("engellendi", "A engellendi", "a")
    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "a" in out and "ZAMANI GELDİ" in out and "A engellendi" in out


def test_test_url_command(monkeypatch, capsys):
    html = fixture_text("sites/card_grid.html")
    monkeypatch.setattr("umrebul.engine.pipeline.fetch_page", lambda f, s, u: Response(u, 200, html.encode(), "text/html"))
    assert cli.main(["test-url", "https://ornek.test/umre"]) == 0
    assert "10 Gün Lüks Umre Turu" in capsys.readouterr().out


def test_crawl_command_runs_engine(db, sources_file, monkeypatch, capsys):
    sources_file([{"id": "a", "name": "A", "base_url": "https://a.test", "start_urls": ["https://a.test"]}])
    monkeypatch.setattr("umrebul.db.DB", lambda *a, **k: db)
    monkeypatch.setattr("umrebul.engine.runner.prepare_context", lambda d, **kw: types.SimpleNamespace(rates={"USD": 40}))

    def fake_run(sources, ctx, d, trigger, workers, on_task):
        from umrebul.engine.runner import TaskSummary
        on_task(TaskSummary("a", "A", "ok", 3, 3, 0, 0, 0, 1, 0, 1200, [], []))
        return {"started": True, "run_id": 7, "status": "tamamlandı", "sources": 1, "tours": 3, "errors": 0}

    monkeypatch.setattr("umrebul.engine.runner.run", fake_run)
    assert cli.main(["crawl"]) == 0
    out = capsys.readouterr().out
    assert "A: ok, 3 tur" in out and "Çalıştırma #7" in out


def test_legacy_crawl_module_maps_arguments(monkeypatch):
    calls = []
    monkeypatch.setattr(crawl, "cli_main", lambda argv: calls.append(argv) or 0)
    crawl.main(["--source", "hisar", "-v"])
    crawl.main(["--registry"])
    crawl.main(["--add", "https://a.test"])
    assert calls == [["-v", "crawl", "--source", "hisar"], ["registry"], ["add", "https://a.test"]]


# ------------------------------------------------------------------ yapay zeka çıkarıcısı
class FakeAnthropic(types.ModuleType):
    """anthropic paketinin bu modülün kullandığı kısmını taklit eder."""

    def __init__(self, reply: dict | None, stop="end_turn"):
        super().__init__("anthropic")
        self.calls = []
        fake = self

        class APIStatusError(Exception):
            status_code, message = 500, "x"

        class RateLimitError(APIStatusError):
            pass

        class APIConnectionError(Exception):
            pass

        self.APIStatusError, self.RateLimitError, self.APIConnectionError = APIStatusError, RateLimitError, APIConnectionError

        class Messages:
            def create(self, **kw):
                fake.calls.append(kw)
                block = types.SimpleNamespace(type="text", text=json.dumps(reply) if reply is not None else "{bozuk")
                return types.SimpleNamespace(stop_reason=stop, content=[block])

        class Anthropic:
            def __init__(self):
                self.beta = types.SimpleNamespace(messages=Messages())

        self.Anthropic = Anthropic


REPLY = {"tours": [{
    "title": "15 Günlük Umre", "start_date": "2026-11-20", "end_date": "2026-12-04", "days": 15, "currency": "USD",
    "price_double": 1900, "price_triple": 1800, "price_quad": 1700, "price_unspecified": 0,
    "departure_city": "Ankara", "airline": "Türk Hava Yolları", "direct_flight": "evet",
    "mecca_hotel": "Hilton Suites Makkah", "mecca_distance_m": 150, "mecca_nights": 10,
    "medina_hotel": "Dar Al Taqwa", "medina_distance_m": 50, "medina_nights": 4,
    "meal_plan": "Yarım pansiyon", "included": ["Vize", "Transfer"], "excluded": ["Çıkış harcı"],
}]}


def test_llm_unavailable_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert not llm.available()


def test_llm_extraction_maps_schema(monkeypatch):
    fake = FakeAnthropic(REPLY)
    monkeypatch.setitem(sys.modules, "anthropic", fake)
    tours = llm.extract_llm("sayfa metni", source_id="x", agency="X", url="https://x.test")
    t = tours[0]
    assert t.prices == {2: 1900, 3: 1800, 4: 1700} and t.direct_flight is True
    assert t.mecca_hotel.distance_m == 150 and t.departure_city == "Ankara" and t.extractor == "yapay zeka"
    call = fake.calls[0]
    assert call["model"] == llm.LLM_MODEL and call["output_config"]["format"]["type"] == "json_schema"
    assert call["fallbacks"] == "default"


@pytest.mark.parametrize("reply,stop", [(None, "end_turn"), (REPLY, "refusal")])
def test_llm_bad_json_or_refusal_yields_nothing(monkeypatch, reply, stop):
    monkeypatch.setitem(sys.modules, "anthropic", FakeAnthropic(reply, stop))
    assert llm.extract_llm("metin", source_id="x", agency="X", url="https://x.test") == []


def test_schema_requires_every_field():
    item = llm.SCHEMA["properties"]["tours"]["items"]
    assert set(item["required"]) == set(item["properties"]) and item["additionalProperties"] is False
