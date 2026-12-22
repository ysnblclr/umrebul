"""API testleri için tohumlanmış veritabanı ve istemci."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from tests.conftest import RATES, TODAY
from umrebul import normalize
from umrebul.api import create_app
from umrebul.models import Hotel, Tour

SOURCES = [
    {"id": "hisar", "name": "Hisar Turizm", "base_url": "https://hisar.test", "start_urls": ["https://hisar.test/umre"], "size_rank": 1},
    {"id": "vahdet", "name": "Vahdet Turizm", "base_url": "https://vahdet.test", "start_urls": ["https://vahdet.test/umre"]},
    {"id": "kapali", "name": "Kapalı Turizm", "base_url": "https://kapali.test", "start_urls": ["https://kapali.test/"], "enabled": False},
]


def T(src, title, *, days=10, start=30, prices=None, dist=None, stars=None, airline=None, direct=None, city=None,
      first=None, tags=(), verified=True, **kw) -> Tour:
    t = Tour(source_id=src, agency=src.title(), title=title, url=f"https://{src}.test/{title}", days=days,
             start_date=TODAY + timedelta(days=start) if start is not None else None, prices=prices or {4: 1500}, currency="USD",
             mecca_hotel=Hotel(name="Otel", distance_m=dist, stars=stars, distance_source="site" if dist else None),
             airline=airline, direct_flight=direct, departure_city=city, first_city=first, tags=list(tags),
             license_verified=verified, **kw)
    return normalize.finalize(t, dict(RATES))


TOURS = {
    "hisar": [
        T("hisar", "Ucuz Servisli", prices={4: 1200, 2: 1400}, dist=4500, stars=3, airline="Pegasus", direct=True, city="İstanbul",
          first="Mekke", tags=["Servisli", "Ekonomik"], start=20, days=15),
        T("hisar", "Lüks Yakın", prices={4: 2600, 2: 3000}, dist=80, stars=5, airline="Türk Hava Yolları", direct=True, city="İstanbul",
          first="Medine", tags=["Lüks"], start=40, days=10),
        T("hisar", "Tarihsiz Paket", prices={0: 1700}, start=None, days=7),
        T("hisar", "Geçmiş Tur", start=-5),
    ],
    "vahdet": [
        T("vahdet", "Ankara Kalkışlı", prices={4: 1500, 3: 1600}, dist=700, stars=4, airline="AJet", direct=False, city="Ankara",
          tags=["Yürüme mesafeli"], start=60, days=20, verified=False),
    ],
    "kapali": [T("kapali", "Görünmemeli")],
}


@pytest.fixture
def seeded(db, sources_file):
    sources_file(SOURCES)
    for sid, tours in TOURS.items():
        db.save_source_tours(sid, tours)
    db.save_reputation("hisar", {"rating": 3.7, "surveys": 97, "satisfaction": 70, "complaints": 137, "url": "https://x"})
    db.set_meta("last_crawl", "2026-10-13T09:00:00")
    return db


@pytest.fixture
def client(seeded):
    app = create_app(seeded, admin_token="", today=TODAY)
    return TestClient(app, client=("127.0.0.1", 50000))


@pytest.fixture
def remote_client(seeded):
    return TestClient(create_app(seeded, admin_token="", today=TODAY, local_nets=""), client=("203.0.113.9", 50000))


@pytest.fixture
def token_client(seeded):
    return TestClient(create_app(seeded, admin_token="gizli-belirtec", today=TODAY), client=("203.0.113.9", 50000))


def make_stale(db, title):
    old = (datetime.now() - timedelta(hours=100)).isoformat(timespec="seconds")
    db.conn.execute("UPDATE tours SET last_seen=? WHERE json_extract(data,'$.title')=?", (old, title))
    db.conn.commit()
