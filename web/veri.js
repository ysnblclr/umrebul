/* Veri kaynağı. Aynı arayüz iki yerde çalışır:
     sunucuyla (Docker, umrebul serve): /api/... uçları
     sunucusuz yayında (umrebul export): data/*.json dosyaları ve tarayıcıda arama (arama.js)
   Hangisi olduğunu <html data-kaynak="statik"> söyler. */
(function () {
  "use strict";
  const statik = document.documentElement.dataset.kaynak === "statik";
  let tours = null; // yalnızca sunucusuz yayında: bir kez indirilen tur listesi

  async function getJson(url) {
    const r = await fetch(url);
    if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
    return r.json();
  }

  // Kalkış tarihi Türkiye gününe göre karşılaştırılır (en-CA biçimi YYYY-AA-GG verir)
  const todayTr = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Istanbul" }).format(new Date());

  window.UB_VERI = {
    statik,
    /** name: meta | agencies | sources */
    get: (name) => getJson(statik ? `data/${name}.json` : `/api/${name}`),
    async search(params) {
      if (!statik) return getJson("/api/search?" + params.toString());
      if (!tours) tours = await getJson("data/tours.json");
      return window.UB_ARAMA.searchTours(tours, params, { today: todayTr() });
    },
  };
})();
