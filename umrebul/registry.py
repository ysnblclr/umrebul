"""Diyanet İşleri Başkanlığı umre organizasyonu yetkili acente listesi.

Kaynak: hacumre.diyanet.gov.tr → "2026-2027 Yılı Umre Organizasyonu Düzenlemeye Yetkili Acenteler Listesi" (PDF).
Acente doğrulaması: TÜRSAB belge no eşleşmesi (güçlü) veya isim eşleşmesi (zayıf).

PDF metni sütunları karışık çıkardığı için satırlar "en iyi çaba" ile ayrılır; doğrulama tam metin
üzerinde yapılır, satır bölmedeki hatalardan etkilenmez.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from . import textutil as tu
from .extractors.pdf import pdf_text_pages

GENERIC = {
    "turizm", "tur", "seyahat", "acentasi", "acentesi", "acenta", "acente", "ltd", "sti", "tic",
    "san", "ve", "as", "organizasyon", "travel", "tourism", "hac", "umre", "group", "grup", "sirketi",
}
RX_ROW = re.compile(r"(?=(?<!\d)(\d{1,3})\s+(\d{3,6})\s+[A-ZÇĞİÖŞÜ0-9])")


@dataclass
class Agency:
    row: int
    belge_no: str
    text: str


@dataclass
class Registry:
    agencies: list[Agency]
    fulltext: str

    @property
    def count(self) -> int:
        return max((a.row for a in self.agencies), default=0)


def parse_agency_pdf(content: bytes) -> Registry:
    text = tu.clean_ws(" ".join(pdf_text_pages(content)))
    text = re.sub(r"Sayfa \d+", " ", text)
    cands = [(m.start(), int(m.group(1)), m.group(2)) for m in RX_ROW.finditer(text)]
    # Gerçek satırda belge no'yu acente adı izler (TURİZM / TUR / TRAVEL / SEYAHAT); telefon parçalarını ele
    cands = [c for c in cands if re.search(r"TUR|TRAVEL|SEYAHAT|ACENTA", text[c[0]:c[0] + 90])]
    by_row: dict[int, list[tuple[int, int, str]]] = {}
    for c in cands:
        by_row.setdefault(c[1], []).append(c)
    # Satır sayısı: 1..n aralığının en az %90'ı mevcut olan en büyük n
    count, present = 0, 0
    for n in range(1, 1000):
        present += n in by_row
        if present >= 0.9 * n:
            count = n
    # liste son satırla biter; sondaki adres/telefon sayılarının sayıyı şişirmesini engelle
    tail = [c for c in cands if len(c[2]) >= 4]
    if tail and count * 0.9 <= tail[-1][1] <= count:
        count = tail[-1][1]
    picked = []
    for n in range(1, count + 1):
        options = by_row.get(n, [])
        # telefon/adres sonundaki sayılar yerine 4+ haneli belge no'yu tercih et
        best = next((c for c in options if len(c[2]) >= 4), options[0] if options else None)
        if best:
            picked.append(best)
    agencies = []
    for pos, row, no in picked:
        body = re.sub(r"^\d{1,3}\s+\d{3,6}\s+", "", text[pos:pos + 400]).strip()
        body = re.split(r"\s\d{1,3}\s+\d{4,6}\s+[A-ZÇĞİÖŞÜ0-9]", body)[0]
        agencies.append(Agency(row, no, body))
    return Registry(agencies, text)


def _key_tokens(name: str) -> list[str]:
    toks = re.findall(r"[a-z0-9]+", tu.fold(name))
    return [t for t in toks if t not in GENERIC and len(t) > 1]


def verify(fulltext: str, name: str, tursab_no: str | None) -> tuple[bool, str | None]:
    if not fulltext:
        return False, None
    if tursab_no and re.search(rf"(?<!\d)\d{{1,3}}\s+{re.escape(str(tursab_no).strip())}\s+[A-ZÇĞİÖŞÜ0-9]", fulltext):
        return True, f"Diyanet 2026-2027 yetkili acente listesinde (TÜRSAB belge {tursab_no})"
    keys = _key_tokens(name)
    if keys:
        hay = " " + " ".join(re.findall(r"[a-z0-9]+", tu.fold(fulltext))) + " "
        phrase = " " + " ".join(keys) + " turizm"
        if phrase in hay or (" " + " ".join(keys) + " ") in hay and len(keys[0]) >= 4:
            return True, "Diyanet 2026-2027 yetkili acente listesinde (isim eşleşmesi)"
    return False, "Diyanet 2026-2027 yetkili acente listesinde bulunamadı"


def strip_personal(db, sources: list[dict]) -> None:
    """Listenin ham metnini (yetkili adları, telefonları) ve turların ham sayfa alıntılarını veritabanından siler.

    Yerine yalnızca taradığımız yetkili acenteler "sıra belge-no ACENTE ADI" biçiminde kalır; verify() aynı sonucu verir.
    Sonraki tarama tam listeyi yeniden indirir. Veritabanı bu bilgisayarın dışına çıkmadan önce, motor durmuşken çağrılır.
    Tarama sürüyorsa ya da silinenlerin dosyadan gerçekten çıktığı doğrulanamazsa RuntimeError verir.
    """
    from .db import RUNNING

    def crawling() -> bool:
        return db.conn.execute("SELECT 1 FROM crawl_runs WHERE status=? LIMIT 1", (RUNNING,)).fetchone() is not None

    db.recover_interrupted()
    with db.lock:
        c = db.conn
        c.commit()
        c.execute("BEGIN IMMEDIATE")  # okuma ve yazma tek işlemde: ayrı süreçteki motor araya giremez
        try:
            if crawling():
                raise RuntimeError("Tarama sürüyor; kişisel veriler yeniden yazılabilir. Motoru durdurup yeniden deneyin.")
            full, kept = db.registry_text(), []
            for s in sources:
                found, note = verify(full, s["name"], s.get("tursab_no"))
                if found:
                    # verify() isimde "ANAHTAR KELİMELER TURIZM" arar; kısa adlar (Nil Tur) ancak bu biçimde yeniden eşleşir
                    words = " ".join(_key_tokens(s["name"])).upper()
                    no = s["tursab_no"] if "belge" in note else "0000"
                    kept.append(f"{len(kept) + 1} {no} {words + ' TURIZM' if words else s['name'].upper()}")
            text = " ".join(kept)
            c.execute("INSERT OR REPLACE INTO meta VALUES ('registry_text',?)", (json.dumps(text, ensure_ascii=False),))
            c.execute("DELETE FROM agencies")
            c.execute("DELETE FROM meta WHERE key='registry_updated'")
            for tid, data in c.execute("SELECT id, data FROM tours").fetchall():
                tour = json.loads(data)
                if tour.pop("raw_snippet", None) is not None:
                    c.execute("UPDATE tours SET data=? WHERE id=?", (json.dumps(tour, ensure_ascii=False), tid))
            c.commit()
        except BaseException:
            c.rollback()
            raise
        c.execute("VACUUM")  # silinen satırlar boş sayfalarda okunabilir kalmasın
        # Başka bir bağlantı eski sürümü okuyorsa SQLite hata vermez, yalnızca "meşgul" der ve eski sayfalar dosyada kalır
        if c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
            raise RuntimeError("Veritabanını başka bir program okuyor; silinen veriler dosyada duruyor olabilir. O programı kapatıp yeniden deneyin.")
        if db.registry_text() != text or db.agencies() or crawling():
            raise RuntimeError("Temizlik sürerken başka bir program veritabanına yazdı. Motoru durdurup yeniden deneyin.")
