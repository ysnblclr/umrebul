// Arayüz yardımcıları (web/lib.js) için birim testleri.  Çalıştırma:  node --test tests/js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const UB = require("../../web/lib.js");

test("esc: HTML özel karakterlerini kaçırır, boş değerlere dayanıklı", () => {
  assert.equal(UB.esc(`<a href="x">'&'</a>`), "&lt;a href=&quot;x&quot;&gt;&#39;&amp;&#39;&lt;/a&gt;");
  assert.equal(UB.esc(null), "");
  assert.equal(UB.esc(42), "42");
});

test("safeUrl: yalnızca http(s) bağlantılarına izin verir", () => {
  assert.equal(UB.safeUrl("https://a.test/x"), "https://a.test/x");
  assert.equal(UB.safeUrl("HTTP://A.TEST"), "HTTP://A.TEST");
  for (const bad of ["javascript:alert(1)", "data:text/html,x", "//a.test", "", null]) assert.equal(UB.safeUrl(bad), "#");
});

test("choiceKind: 6 ve daha az seçenek radyo, fazlası açılır liste", () => {
  assert.equal(UB.choiceKind(1), "radio");
  assert.equal(UB.choiceKind(6), "radio");
  assert.equal(UB.choiceKind(7), "select");
});

test("palOf: aynı anahtar hep aynı renk, değer palet içinde", () => {
  for (const k of ["hisar", "isra", "amade", "x", ""]) {
    assert.ok(UB.PALETTES.includes(UB.palOf(k)));
    assert.equal(UB.palOf(k), UB.palOf(k));
  }
  const spread = new Set(["a", "b", "c", "d", "e", "f", "g", "h", "i", "j"].map(UB.palOf));
  assert.ok(spread.size >= 4, "renkler çeşitli dağılmalı");
});

test("initials: Turizm/Tur kelimelerini atar, Türkçe büyük harf", () => {
  assert.equal(UB.initials("Hisar Turizm"), "H");
  assert.equal(UB.initials("İsra Tur"), "İ");
  assert.equal(UB.initials("Diyanet İşleri Başkanlığı"), "Dİ");
  assert.equal(UB.initials("Turizm"), "T");
  assert.equal(UB.initials(""), "?");
});

test("seviye eşikleri", () => {
  assert.deepEqual([90, 75, 74.9, 60, 59].map(UB.scoreLevel), ["hi", "hi", "mid", "mid", "lo"]);
  assert.equal(UB.repLevel(null), "na");
  assert.equal(UB.repLevel({ rating: 0 }), "na");
  assert.deepEqual([4.5, 4, 3.9, 3, 2.9].map((r) => UB.repLevel({ rating: r })), ["hi", "hi", "mid", "mid", "lo"]);
});

test("biçimlendirme", () => {
  assert.equal(UB.fmtDist(400), "400 m");
  assert.equal(UB.fmtDist(1500), "1,5 km");
  assert.equal(UB.pct(70), "%70");
  assert.equal(UB.pct(null), "?");
  assert.equal(UB.capTr("istanbul"), "İstanbul");
  assert.equal(UB.fmtDuration(45000), "45 sn");
  assert.equal(UB.fmtDuration(125000), "2 dk 5 sn");
  assert.equal(UB.fmtDuration(null), "-");
  assert.equal(UB.toDate("2026-11").getMonth(), 10);
  assert.equal(UB.toDate(null), null);
});

test("stateToParams: yalnızca dolu filtreler, çoklu değerler tekrar eder", () => {
  const s = UB.emptyState();
  Object.assign(s, { city: "Ankara", dur: "14-17", price_max: "2000", top20: true, verified: true, room: "2" });
  s.tags.add("Lüks"); s.tags.add("Ramazan"); s.airlines.add("Pegasus");
  const p = UB.stateToParams(s);
  assert.equal(p.get("city"), "Ankara");
  assert.equal(p.get("min_days"), "14");
  assert.equal(p.get("max_days"), "17");
  assert.equal(p.get("verified_only"), "true");
  assert.deepEqual(p.getAll("tag"), ["Lüks", "Ramazan"]);
  assert.equal(p.get("month"), null);
  assert.equal(p.get("direct"), null);
  assert.equal(UB.stateToParams(s, { includeLimit: false }).get("limit"), null);
});

test("paramsToState: gidiş-dönüş tutarlı ve geçersiz değerler varsayılana döner", () => {
  const s = UB.emptyState();
  Object.assign(s, { month: "2026-11", dur: "10-13", max_dist: "700", direct: true, min_rep: "4", sort: "fiyat" });
  s.agencies.add("hisar"); s.agencies.add("isra");
  const back = UB.paramsToState(UB.stateToParams(s));
  for (const k of ["month", "dur", "max_dist", "direct", "min_rep", "sort", "room", "profile"]) assert.equal(back[k], s[k], k);
  assert.deepEqual([...back.agencies], ["hisar", "isra"]);

  const bad = UB.paramsToState("?sort=yok&room=9&top20=evet");
  assert.equal(bad.sort, "onerilen");
  assert.equal(bad.room, "4");
  assert.equal(bad.top20, false);
});

test("sparkPoints: uç noktalar ve boş veri", () => {
  assert.equal(UB.sparkPoints([]), "");
  assert.equal(UB.sparkPoints([5]), "");
  const pts = UB.sparkPoints([0, 10], 80, 20).split(" ");
  assert.deepEqual(pts, ["0.0,19.0", "80.0,1.0"]);
});

test("staleDays: bir günlük veri olağan, iki günden eskisi uyarılır", () => {
  const now = new Date("2026-12-23T10:00:00+03:00").getTime();
  assert.equal(UB.staleDays("2026-12-22T06:20:00", now), 0);
  assert.equal(UB.staleDays("2026-12-21T09:00:00", now), 2);
  assert.equal(UB.staleDays("2026-12-13T09:00:00", now), 10);
});

test("stamp: saat dilimi yazılmamış zaman Türkiye saatidir, yazılmışsa ona uyulur", () => {
  assert.equal(UB.stamp("2026-12-21T06:20:00").toISOString(), "2026-12-21T03:20:00.000Z");
  assert.equal(UB.stamp("2026-12-21T06:20:00+03:00").toISOString(), "2026-12-21T03:20:00.000Z");
  assert.equal(UB.stamp("2026-12-21T06:20:00Z").toISOString(), "2026-12-21T06:20:00.000Z");
  assert.equal(UB.staleDays("2026-12-21T06:20:00", Date.parse("2026-12-23T05:00:00Z")), 2);
});

test("adresteki bilinmeyen profil varsayılana döner, bilinenlerin hepsi korunur", () => {
  for (const bad of ["yok", "constructor"]) assert.equal(UB.paramsToState(`profile=${bad}`).profile, "dengeli");
  for (const p of Object.keys(require("../../web/arama.js").PROFILES)) assert.equal(UB.paramsToState(`profile=${p}`).profile, p);
});
