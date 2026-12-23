/* UmreBul arayüz yardımcıları: DOM'a dokunmayan saf işlevler.
   Tarayıcıda `window.UB` olarak, Node'da `require("./lib.js")` ile kullanılır (tests/js). */
(function (root, factory) {
  const lib = factory();
  if (typeof module === "object" && module.exports) module.exports = lib;
  else root.UB = lib;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const MAX_RADIOS = 6; // 6 ve daha az seçenek: radyo düğmesi; fazlası: açılır liste
  const PROFILE_KEYS = ["dengeli", "butce", "konfor", "yasli"];
  const SORT_KEYS = ["onerilen", "fiyat", "gecelik", "mesafe", "tarih", "kisa"];
  const PALETTES = ["brand", "sky", "violet", "rose", "sun", "lime", "accent"];
  const TAG_PAL = {
    "Ramazan": "violet", "Kandil": "violet", "Şevval": "sky", "Kudüs bağlantılı": "sky", "Sömestr": "rose", "Aile": "rose",
    "Hızlı tren": "rose", "Mısır bağlantılı": "sun", "Lüks": "sun", "Yürüme mesafeli": "lime", "Ekonomik": "lime",
    "Servisli": "accent", "40 vakit Medine": "brand",
  };

  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "#");
  const toDate = (s) => (s ? new Date(s.length === 7 ? s + "-01T00:00:00" : s + "T00:00:00") : null);
  const capTr = (s) => (s ? s.charAt(0).toLocaleUpperCase("tr-TR") + s.slice(1) : s);
  const fmtDist = (m) => (m >= 1000 ? `${(m / 1000).toLocaleString("tr-TR", { maximumFractionDigits: 1 })} km` : `${Math.round(m)} m`);
  const pct = (v) => (v == null ? "?" : `%${v}`);
  /** Sunucunun yazdığı an. Saat dilimi yazılmamışsa Türkiye saatidir; ziyaretçinin dilimine göre yorumlanmaz. */
  const stamp = (s) => new Date(/(?:Z|[+-]\d\d:?\d\d)$/.test(s) ? s : s + "+03:00");
  /** Son taramanın üzerinden kaç tam gün geçti; 2 günden azsa 0 (her sabah tarandığı için bir gün olağan). */
  function staleDays(lastCrawl, now = Date.now()) {
    const days = Math.floor((now - stamp(lastCrawl).getTime()) / 864e5);
    return days >= 2 ? days : 0;
  }
  const choiceKind = (n) => (n <= MAX_RADIOS ? "radio" : "select");

  function palOf(key) {
    let h = 0;
    for (const c of String(key)) h = (h * 31 + c.codePointAt(0)) >>> 0;
    return PALETTES[h % PALETTES.length];
  }

  function initials(name) {
    const words = String(name || "").replace(/\b(Turizm|Tur|Seyahat)\b/gi, "").trim().split(/\s+/).filter(Boolean);
    const out = words.slice(0, 2).map((w) => w[0]).join("").toLocaleUpperCase("tr-TR");
    return out || String(name || "?")[0].toLocaleUpperCase("tr-TR");
  }

  const scoreLevel = (s) => (s >= 75 ? "hi" : s >= 60 ? "mid" : "lo");
  const repLevel = (r) => (!r || !r.rating ? "na" : r.rating >= 4 ? "hi" : r.rating >= 3 ? "mid" : "lo");

  function emptyState() {
    return {
      city: "", month: "", dur: "", room: "4", sort: "onerilen", profile: "dengeli",
      price_max: "", max_dist: "", stars_min: "", first_city: "", direct: false, verified: false,
      top20: false, min_rep: "", airlines: new Set(), tags: new Set(), agencies: new Set(), limit: 20,
    };
  }

  const SCALAR_KEYS = ["price_max", "max_dist", "stars_min", "first_city", "min_rep"];

  /** Arama durumundan API / adres çubuğu parametreleri. */
  function stateToParams(state, { includeLimit = true } = {}) {
    const p = new URLSearchParams();
    p.set("room", state.room); p.set("sort", state.sort); p.set("profile", state.profile);
    if (includeLimit) p.set("limit", state.limit);
    if (state.city) p.set("city", state.city);
    if (state.month) p.set("month", state.month);
    if (state.dur) { const [a, b] = state.dur.split("-"); p.set("min_days", a); p.set("max_days", b); }
    for (const k of SCALAR_KEYS) if (state[k]) p.set(k, state[k]);
    if (state.top20) p.set("top20", "true");
    if (state.direct) p.set("direct", "true");
    if (state.verified) p.set("verified_only", "true");
    state.airlines.forEach((a) => p.append("airline", a));
    state.tags.forEach((t) => p.append("tag", t));
    state.agencies.forEach((a) => p.append("agency", a));
    return p;
  }

  /** Adres çubuğundaki sorgudan durum (bilinmeyen sıralama ve profil varsayılana döner). */
  function paramsToState(query, state = emptyState()) {
    const q = query instanceof URLSearchParams ? query : new URLSearchParams(query);
    for (const k of ["room", "sort", "profile", "city", "month", ...SCALAR_KEYS]) if (q.get(k)) state[k] = q.get(k);
    if (q.get("min_days") && q.get("max_days")) state.dur = `${q.get("min_days")}-${q.get("max_days")}`;
    state.top20 = q.get("top20") === "true";
    state.direct = q.get("direct") === "true";
    state.verified = q.get("verified_only") === "true";
    q.getAll("airline").forEach((a) => state.airlines.add(a));
    q.getAll("tag").forEach((t) => state.tags.add(t));
    q.getAll("agency").forEach((a) => state.agencies.add(a));
    if (!SORT_KEYS.includes(state.sort)) state.sort = "onerilen";
    if (!PROFILE_KEYS.includes(state.profile)) state.profile = "dengeli";
    if (!["1", "2", "3", "4", "5"].includes(String(state.room))) state.room = "4";
    return state;
  }

  /** Küçük eğilim çizgisi için SVG polyline noktaları (yönetim paneli). */
  function sparkPoints(values, width = 80, height = 20) {
    if (!values || values.length < 2) return "";
    const max = Math.max(...values, 1);
    const step = width / (values.length - 1);
    return values.map((v, i) => `${(i * step).toFixed(1)},${(height - (v / max) * (height - 2) - 1).toFixed(1)}`).join(" ");
  }

  /** Saniye cinsinden süreyi okunur metne çevirir. */
  function fmtDuration(ms) {
    if (ms == null) return "-";
    const s = Math.round(ms / 1000);
    return s < 60 ? `${s} sn` : `${Math.floor(s / 60)} dk ${s % 60} sn`;
  }

  return {
    MAX_RADIOS, SORT_KEYS, PALETTES, TAG_PAL, esc, safeUrl, toDate, capTr, fmtDist, pct, stamp, staleDays, choiceKind, palOf, initials,
    scoreLevel, repLevel, emptyState, stateToParams, paramsToState, sparkPoints, fmtDuration,
  };
});
