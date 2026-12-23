// tests/api/test_export.py için: standart girdiden {tours, today, queries} alır, her sorgunun sonucunu JSON olarak yazar.
"use strict";
const { searchTours } = require("../../web/arama.js");
let raw = "";
process.stdin.setEncoding("utf8").on("data", (c) => { raw += c; }).on("end", () => {
  const { tours, today, queries } = JSON.parse(raw);
  process.stdout.write(JSON.stringify(queries.map((q) => {
    const r = searchTours(tours, q, { today });
    return { total: r.total, items: r.items.map((t) => [t.id, t.price_usd, t.room_exact, t.score, t.score_parts, t.price_drop_usd]) };
  })));
});
