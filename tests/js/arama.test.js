// Tarayıcı araması (web/arama.js). Sunucuyla birebir karşılaştırma: tests/api/test_export.py
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { round1, priceFor, searchTours, PROFILES } = require("../../web/arama.js");

test("round1: Python round() gibi, tam ortada çift basamak", () => {
  assert.equal(round1(1.25), 1.2);
  assert.equal(round1(3.75), 3.8);
  assert.equal(round1(0.25), 0.2);
  assert.equal(round1(2.349), 2.3);
  assert.equal(round1(12.35), 12.3); // 12.35 ikilik tabanda 12.3499...
  assert.equal(round1(0), 0);
});

test("priceFor: önce seçilen oda, sonra genel fiyat, sonra en ucuz", () => {
  assert.deepEqual(priceFor({ prices_usd: { 2: 900, 4: 700 } }, 4), [700, true]);
  assert.deepEqual(priceFor({ prices_usd: { 0: 800, 2: 900 } }, 4), [800, false]);
  assert.deepEqual(priceFor({ prices_usd: { 2: 900, 3: 850 } }, 4), [850, false]);
  assert.deepEqual(priceFor({}, 4), [null, false]);
});

const tour = (id, extra = {}) => ({ id, source_id: "a", days: 10, prices_usd: { 4: 1000 }, start_date: "2027-01-10", ...extra });

test("searchTours: kalkışı geçen tur gösterilmez, tarihsiz tur kalır", () => {
  const r = searchTours([tour("eski", { start_date: "2027-01-01" }), tour("yeni"), tour("tarihsiz", { start_date: null })], "", { today: "2027-01-05" });
  assert.deepEqual(r.items.map((t) => t.id), ["yeni", "tarihsiz"]);
});

test("searchTours: kaynak listeyi değiştirmez, bilinmeyen sıralama ve profil varsayılana döner", () => {
  const list = [tour("x")];
  const r = searchTours(list, "sort=yok&profile=yok");
  assert.equal(r.total, 1);
  assert.equal(list[0].score, undefined);
});

test("searchTours: nesneden miras kalan adlar profil ya da sıralama sayılmaz", () => {
  for (const name of ["constructor", "__proto__", "toString"]) {
    const r = searchTours([tour("x"), tour("y", { prices_usd: { 4: 500 } })], `sort=${name}&profile=${name}`);
    assert.equal(r.total, 2);
    assert.ok(r.items.every((t) => Number.isFinite(t.score)));
  }
});

test("searchTours: direct=false aktarmalı uçuşları getirir, parametre yoksa hepsini", () => {
  const list = [tour("d", { direct_flight: true }), tour("a", { direct_flight: false }), tour("b", { direct_flight: null })];
  const ids = (q) => searchTours(list, q).items.map((t) => t.id).sort();
  assert.deepEqual(ids("direct=true"), ["d"]);
  assert.deepEqual(ids("direct=false"), ["a"]);
  for (const yes of ["1", "t", "y", "yes", "on", "True"]) assert.deepEqual(ids(`direct=${yes}`), ["d"]); // FastAPI'nin kabul ettikleri
  assert.deepEqual(ids(""), ["a", "b", "d"]);
});

test("searchTours: metin araması Türkçe harf farkını yok sayar, yalnızca görünen alanlara bakar", () => {
  const list = [tour("1", { title: "LÜKS UMRE" }), tour("2", { mecca_hotel: { name: "İbis Otel" } }), tour("3", { license_note: "lüks" })];
  assert.deepEqual(searchTours(list, "q=luks").items.map((t) => t.id), ["1"]);
  assert.deepEqual(searchTours(list, "q=IBIS").items.map((t) => t.id), ["2"]);
});

test("searchTours: limit yalnızca listeyi keser, toplamı değiştirmez; boş liste hata vermez", () => {
  const r = searchTours([tour("1"), tour("2"), tour("3")], "limit=2");
  assert.equal(r.total, 3);
  assert.equal(r.items.length, 2);
  assert.deepEqual(searchTours([], "sort=fiyat"), { total: 0, items: [] });
});

test("PROFILES: her profilin ağırlıkları 100 eder", () => {
  for (const w of Object.values(PROFILES)) assert.equal(Object.values(w).reduce((a, b) => a + b, 0), 100);
});
