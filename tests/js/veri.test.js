// Sunucusuz yayının veri kaynağı (web/veri.js): tur listesi bir kez iner, hata olursa yeniden denenir.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");

test("statik arama: aynı anda gelen aramalar tek indirmeyi paylaşır, başarısız indirme yeniden denenir", async () => {
  let calls = 0;
  let fail = true;
  global.document = { documentElement: { dataset: { kaynak: "statik" } } };
  global.window = { UB_ARAMA: { searchTours: (tours) => ({ total: tours.length }) } };
  global.fetch = async () => { calls += 1; return { ok: !fail, status: 503, json: async () => [1, 2] }; };
  require("../../web/veri.js");
  const { search } = global.window.UB_VERI;
  await assert.rejects(Promise.all([search(""), search("")]), /503/);
  assert.equal(calls, 1);
  fail = false;
  assert.deepEqual(await Promise.all([search("sort=fiyat"), search("")]), [{ total: 2 }, { total: 2 }]);
  await search("");
  assert.equal(calls, 2);
});
