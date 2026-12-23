/* Tur arama, puanlama ve sıralama: umrebul/scoring.py ile umrebul/api.py /search ucunun tarayıcı karşılığı.
   Sunucusuz yayında (umrebul export) arama burada yapılır. İki sürümün aynı sonucu verdiğini
   tests/api/test_export.py karşılaştırır; kuralı değiştirirken iki yeri de değiştirin. */
(function (root, factory) {
  const lib = factory();
  if (typeof module === "object" && module.exports) module.exports = lib;
  else root.UB_ARAMA = lib;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const PROFILES = {
    dengeli: { fiyat: 30, mekke: 20, medine: 8, yildiz: 10, ucus: 10, hizmet: 10, guven: 12 },
    butce: { fiyat: 55, mekke: 10, medine: 5, yildiz: 5, ucus: 5, hizmet: 10, guven: 10 },
    konfor: { fiyat: 10, mekke: 25, medine: 10, yildiz: 25, ucus: 10, hizmet: 10, guven: 10 },
    yasli: { fiyat: 15, mekke: 35, medine: 15, yildiz: 5, ucus: 15, hizmet: 10, guven: 5 },
  };
  const UNKNOWN = 0.35; // eksik bilgi hafif cezalı
  const CORE_FEATURES = ["vize", "ucak", "transfer", "rehber", "ziyaret", "yemek", "sigorta", "zemzem"];
  const FAR = 1e9; // değeri bilinmeyen tur listenin sonuna gider

  const SORTS = {
    onerilen: (t) => -t.score,
    fiyat: (t) => t.price_usd ?? FAR,
    gecelik: (t) => (t.price_usd ? t.price_usd / Math.max(1, (t.days || 2) - 1) : FAR),
    mesafe: (t) => t.mecca_hotel?.distance_m || FAR,
    tarih: (t) => t.start_date || "9999",
    kisa: (t) => t.days || 999,
    uzun: (t) => -(t.days || 0),
  };

  /** Python round(x, 1) gibi: tam ortadaki değerde çift basamağa yuvarlar (1.25 -> 1.2). */
  function round1(x) {
    const quarter = x * 4;
    if (Number.isInteger(quarter) && Math.abs(quarter % 2) === 1) {
      const whole = Math.floor(x);
      return Number((whole + (x - whole === 0.25 ? 0.2 : 0.8)).toFixed(1));
    }
    return Number(x.toFixed(1));
  }

  /** Seçilen oda için kişi başı fiyat: [fiyat, oda tam eşleşti mi]. */
  function priceFor(tour, room) {
    const p = tour.prices_usd || {};
    if (p[room] !== undefined) return [p[room], true];
    if (p[0] !== undefined) return [p[0], false];
    const all = Object.values(p);
    return [all.length ? Math.min(...all) : null, false];
  }

  /** Yalnızca nesnenin kendi anahtarı: "constructor" gibi miras adlar geçerli seçim sayılmaz. */
  const own = (obj, key, fallback) => (Object.prototype.hasOwnProperty.call(obj, key) ? obj[key] : fallback);

  const FOLD = {
    "ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "Ç": "c", "Ğ": "g", "I": "i", "İ": "i", "Ö": "o", "Ş": "s", "Ü": "u",
    "â": "a", "Â": "a", "î": "i", "Î": "i", "û": "u", "Û": "u", "é": "e", "ô": "o",
    "\u2019": "'", "\u2018": "'", "\u00b4": "'", "`": "'", "\u2013": "-", "\u2014": "-", "\u00a0": " ",
  }; // umrebul/textutil.py _FOLD ile aynı
  /** Türkçe harf farkını yok sayan küçük harf: "Lüks" ile "LUKS" eşleşir. */
  const fold = (s) => Array.from(s, (c) => own(FOLD, c, c.toLowerCase())).join("");

  /** Serbest metin aramasının (q) baktığı alanlar: umrebul/api.py search_text ile aynı. */
  function searchText(t) {
    return fold([t.title, t.agency, t.departure_city, t.airline, t.mecca_hotel?.name, t.medina_hotel?.name, ...(t.tags || []), ...(t.features || [])]
      .filter(Boolean).join(" "));
  }

  const clamp = (v) => Math.max(0, Math.min(1, v));

  function reputationScore(rep) {
    if (!rep || !rep.rating) return UNKNOWN;
    const w = Math.min(1, (rep.surveys || 0) / 20); // az değerlendirme varsa nötre çekilir
    return w * ((rep.rating - 1) / 4) + (1 - w) * 0.5;
  }

  function distScore(m) {
    if (m == null) return UNKNOWN;
    return clamp(1 - Math.log(Math.max(m, 50) / 50) / Math.log(5000 / 50));
  }

  /** Turlara puan ekler. Fiyat puanı verilen kümeye göre hesaplanır; bu yüzden filtreden sonra çağrılır. */
  function scoreAll(tours, { room = 4, profile = "dengeli" } = {}) {
    const w = own(PROFILES, profile, PROFILES.dengeli);
    const perNight = tours.map((t) => {
      const [price] = priceFor(t, room);
      const nights = t.nights || (t.days || 0) - 1;
      return price && nights > 0 ? price / nights : null;
    });
    const known = perNight.filter((v) => v).sort((a, b) => a - b);
    const lo = known.length ? known[Math.trunc(known.length * 0.05)] : 0;
    const hi = known.length ? known[Math.min(known.length - 1, Math.trunc(known.length * 0.95))] : 1;
    const totalW = Object.values(w).reduce((a, b) => a + b, 0) || 1;
    tours.forEach((t, i) => {
      const ppn = perNight[i];
      const stars = t.mecca_hotel?.stars;
      const features = new Set(t.features || []);
      const parts = {
        fiyat: ppn == null ? UNKNOWN : hi <= lo ? 1 : clamp(1 - (ppn - lo) / (hi - lo)),
        mekke: distScore(t.mecca_hotel?.distance_m),
        medine: distScore(t.medina_hotel?.distance_m),
        yildiz: stars ? clamp((stars - 2) / 3) : UNKNOWN,
        ucus: t.direct_flight === true ? 1 : t.direct_flight === false ? 0.2 : 0.5,
        hizmet: CORE_FEATURES.filter((f) => features.has(f)).length / CORE_FEATURES.length,
        guven: (t.license_verified ? 0.45 : 0)
          + 0.2 * (t.agency_rating ? t.agency_rating / 5 : UNKNOWN)
          + 0.35 * reputationScore(t.reputation),
      };
      t.score_parts = {};
      let sum = 0;
      for (const [k, v] of Object.entries(parts)) {
        t.score_parts[k] = round1(((v * w[k]) / totalW) * 100);
        sum += t.score_parts[k];
      }
      t.score = round1(sum);
    });
    return tours;
  }

  /** /api/search ile aynı parametreler ve aynı yanıt biçimi. `today` (YYYY-AA-GG) öncesinde kalkan turlar gösterilmez. */
  function searchTours(tours, params, { today = "" } = {}) {
    const q = params instanceof URLSearchParams ? params : new URLSearchParams(params);
    const num = (k) => (q.get(k) === null || q.get(k) === "" ? null : Number(q.get(k)));
    const flag = (k) => (q.get(k) ? /^(true|1|on|yes|t|y)$/i.test(q.get(k)) : null); // parametre yoksa null: "false" ile aynı değil
    const room = num("room") ?? 4;
    const [city, month, firstCity] = [q.get("city"), q.get("month"), q.get("first_city")];
    const [minDays, maxDays, priceMax, maxDist] = [num("min_days"), num("max_days"), num("price_max"), num("max_dist")];
    const [starsMin, minRep, limit, offset] = [num("stars_min"), num("min_rep"), num("limit") ?? 60, num("offset") ?? 0];
    const [dateFrom, dateTo, priceMin, direct] = [q.get("date_from"), q.get("date_to"), num("price_min"), flag("direct")];
    const text = fold(q.get("q") || "");
    const [airlines, tags, agencies] = [q.getAll("airline"), q.getAll("tag"), q.getAll("agency")];

    const out = [];
    for (const src of tours) {
      const [price, exact] = priceFor(src, room);
      const dist = src.mecca_hotel?.distance_m;
      const ok = !(src.start_date && src.start_date < today)
        && (!city || src.departure_city == null || src.departure_city === city)
        && (!month || (src.start_date || "").startsWith(month))
        && (!dateFrom || Boolean(src.start_date && src.start_date >= dateFrom))
        && (!dateTo || Boolean(src.start_date && src.start_date <= dateTo))
        && (minDays === null || (src.days || 0) >= minDays)
        && (maxDays === null || (src.days || 999) <= maxDays)
        && (priceMin === null || (price || 0) >= priceMin)
        && (priceMax === null || (price !== null && price <= priceMax))
        && (maxDist === null || (dist != null && dist <= maxDist))
        && (starsMin === null || (src.mecca_hotel?.stars || 0) >= starsMin)
        && (!airlines.length || airlines.some((a) => (src.airline || "").includes(a)))
        && (direct === null || src.direct_flight === direct)
        && (!firstCity || src.first_city === firstCity)
        && tags.every((x) => (src.tags || []).includes(x))
        && (!agencies.length || agencies.includes(src.source_id))
        && (!flag("verified_only") || Boolean(src.license_verified))
        && (!flag("top20") || (src.size_rank || 99) <= 20)
        && (minRep === null || (src.reputation?.rating || 0) >= minRep)
        && (!text || searchText(src).includes(text));
      if (ok) out.push({ ...src, price_usd: price, room_exact: exact });
    }
    scoreAll(out, { room, profile: q.get("profile") || "dengeli" });
    const key = own(SORTS, q.get("sort"), SORTS.onerilen);
    out.sort((a, b) => { const [x, y] = [key(a), key(b)]; return x < y ? -1 : x > y ? 1 : 0; });
    return { total: out.length, items: out.slice(offset, offset + limit) };
  }

  return { PROFILES, SORTS, round1, priceFor, scoreAll, searchTours };
});
