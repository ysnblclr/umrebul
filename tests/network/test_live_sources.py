"""Canlı sözleşme testleri: gerçek sitelere gider, varsayılan olarak ÇALIŞMAZ.

    pytest -m network                 # tüm kaynaklar
    pytest -m network -k hisar        # tek kaynak

Amaç: bir acente sitesi tasarımını değiştirip çıkarıcı bozulduğunda erken haber almak.
Bilinen sorunlu kaynaklar (bot koruması, JavaScript) beklenen sonuçla birlikte işaretlidir.
"""
import pytest

from umrebul.engine.pipeline import Context, run_source
from umrebul.normalize import FALLBACK_RATES
from umrebul.sources import load_sources

KNOWN_UNREADABLE = {"toprak": "engellendi", "nil": "tur bulunamadı", "ecmain": "tur bulunamadı"}
SOURCES = [s for s in load_sources() if s.enabled]


@pytest.mark.network
@pytest.mark.parametrize("src", SOURCES, ids=[s.id for s in SOURCES])
def test_source_still_yields_tours(src, tmp_path):
    ctx = Context(rates=dict(FALLBACK_RATES), use_cache=False, cache_dir=tmp_path, fetch_reputation=False)
    res = run_source(src, ctx)
    if src.id in KNOWN_UNREADABLE:
        assert res.status == KNOWN_UNREADABLE[src.id]
        return
    assert res.status in ("ok", "kısmi"), res.errors[:3]
    assert len(res.tours) >= 1
    sample = res.tours[0]
    assert sample.prices_usd and all(300 <= v <= 25000 for v in sample.prices_usd.values())
