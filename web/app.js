"use strict";

/* ================================================================ yardımcılar */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const { esc, safeUrl, toDate, capTr, fmtDist, pct, palOf, initials, scoreLevel, repLevel, TAG_PAL, MAX_RADIOS } = window.UB;
const icon = (id, cls = "") => `<svg class="icon ${cls}" aria-hidden="true" focusable="false"><use href="#i-${id}"/></svg>`;

const fmtUsd = new Intl.NumberFormat("tr-TR", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const fmtTry = new Intl.NumberFormat("tr-TR", { style: "currency", currency: "TRY", maximumFractionDigits: 0 });
const fmtDate = new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "long", year: "numeric", weekday: "short" });
const fmtMonth = new Intl.DateTimeFormat("tr-TR", { month: "long", year: "numeric" });
const fmtStamp = new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" });

/* ================================================================ sabitler */
const PAGE = 20;
const MAX_COMPARE = 3;

const SORTS = [["onerilen", "Önerilen"], ["fiyat", "En ucuz"], ["gecelik", "Gecelik en ucuz"], ["mesafe", "Harem'e en yakın"], ["tarih", "En erken"], ["kisa", "En kısa"]];
const ROOMS = [["2", "2 kişilik oda"], ["3", "3 kişilik oda"], ["4", "4 kişilik oda"]];
const DURATIONS = [["", "Fark etmez"], ["1-9", "9 güne kadar"], ["10-13", "10-13 gün"], ["14-17", "14-17 gün"], ["18-25", "18-25 gün"], ["26-60", "26 gün ve üzeri"]];
const PRICES = [["", "Fark etmez"], ["1500", "1.500 $'a kadar"], ["2000", "2.000 $'a kadar"], ["2500", "2.500 $'a kadar"], ["3000", "3.000 $'a kadar"]];
const DISTANCES = [["", "Fark etmez"], ["300", "300 m'ye kadar"], ["700", "700 m'ye kadar"], ["1500", "1,5 km'ye kadar"]];
const STARS = [["", "Fark etmez"], ["3", "3 yıldız ve üzeri"], ["4", "4 yıldız ve üzeri"], ["5", "Yalnızca 5 yıldız"]];
const FIRSTS = [["", "Fark etmez"], ["Mekke", "Önce Mekke"], ["Medine", "Önce Medine"]];
const PROFILES = [
  ["dengeli", "Dengeli", "Fiyat ve konforu birlikte değerlendirir"],
  ["butce", "Bütçe öncelikli", "Fiyatın ağırlığı yüksek"],
  ["konfor", "Konfor öncelikli", "Otel kalitesi ve mesafe öne çıkar"],
  ["yasli", "Yaşlı veya engelli dostu", "Harem'e yakınlık ve aktarmasız uçuş öne çıkar"],
];
const WEIGHTS = window.UB_ARAMA.PROFILES;
const SCORE_LABELS = { fiyat: "Fiyat", mekke: "Mekke mesafesi", medine: "Medine mesafesi", yildiz: "Otel yıldızı", ucus: "Uçuş", hizmet: "Dahil hizmetler", guven: "Güven" };
const FEATURE_LABELS = {
  vize: "vize", ucak: "uçak bileti", transfer: "transfer", rehber: "rehber", ziyaret: "ziyaretler", sigorta: "sigorta",
  zemzem: "zemzem", ihram: "ihram", hizli_tren: "hızlı tren", kudus: "Kudüs", hediye: "hediye seti", yemek: "yemek",
};
const COND_LABELS = { odeme: "Ödeme", iptal: "İptal ve iade", evrak: "Gerekli belgeler", basvuru: "Başvuru", konaklama: "Konaklama", not: "Notlar", hediye: "Verilen malzemeler", program: "Program" };
const TAG_LIMIT = 6;
const AGENCY_LIMIT = 6;
const REPS = [["", "Fark etmez"], ["3", "3 ve üzeri"], ["4", "4 ve üzeri"]];

/* ================================================================ durum */
const state = Object.assign(window.UB.emptyState(), {
  limit: PAGE, compare: new Map(), open: new Set(), showAllTags: false, showAllAgencies: false,
});
let meta = null;
let items = [];
let total = 0;

/* ================================================================ başlangıç */
// Yükleme hatasında bind() çalışmadığı için bu düğme ayrıca bağlanır
document.addEventListener("click", (e) => { if (e.target.closest("[data-retry]")) location.reload(); });
init();

async function init() {
  readUrl();
  try {
    meta = await window.UB_VERI.get("meta");
  } catch {
    showError();
    return;
  }
  renderStatus();
  renderSearchFields();
  renderFilterFields();
  renderToolbar();
  bind();
  search({ announce: false });
}

/* ================================================================ form bileşenleri */
function radiosOrSelect({ name, label, options, value, segmented = true }) {
  if (options.length <= MAX_RADIOS) {
    return segmented ? segmentedGroup({ name, legend: label, options, value }) : choiceGroup({ name, legend: label, options, type: "radio", values: new Set([value]) });
  }
  const id = `f-${name}`;
  return `<div class="field"><label class="field__label" for="${id}">${esc(label)}</label>
    <select class="select" id="${id}" name="${name}">${options.map(([v, t]) => `<option value="${esc(v)}" ${v === value ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></div>`;
}

function segmentedGroup({ name, legend, options, value }) {
  return `<fieldset class="segmented"><legend>${esc(legend)}</legend><div class="segmented__options">
    ${options.map(([v, t]) => `<label class="segmented__opt"><input type="radio" name="${name}" value="${esc(v)}" ${String(v) === String(value) ? "checked" : ""}><span>${esc(t)}</span></label>`).join("")}
  </div></fieldset>`;
}

function choiceGroup({ name, legend, hint, options, type, values, extra = "" }) {
  const hintId = hint ? `h-${name}` : "";
  return `<fieldset class="fieldset" ${hint ? `aria-describedby="${hintId}"` : ""}>
    <legend class="fieldset__legend">${esc(legend)}</legend>
    ${hint ? `<p class="fieldset__hint" id="${hintId}">${esc(hint)}</p>` : ""}
    <div class="choices">${options.map(([v, t, sub]) => choice({ name, type, value: v, label: t, sub, checked: values.has(String(v)) })).join("")}</div>
    ${extra}
  </fieldset>`;
}

function choice({ name, type, value, label, sub, checked, disabled = false, attrs = "" }) {
  return `<label class="choice choice--${type}">
    <input type="${type}" name="${name}" value="${esc(value)}" ${checked ? "checked" : ""} ${disabled ? "disabled" : ""} ${attrs}>
    <span class="choice__box">${type === "checkbox" ? icon("check") : ""}</span>
    <span class="choice__text">${esc(label)}${sub ? `<small>${esc(sub)}</small>` : ""}</span>
  </label>`;
}

/* ================================================================ çizim: arama, filtreler, araç çubuğu */
function renderStatus() {
  const r = meta.rates;
  const parts = [`${meta.tour_count} güncel tur, ${meta.agencies.length} kaynak.`];
  if (meta.last_crawl) parts.push(`Son tarama: ${fmtStamp.format(window.UB.stamp(meta.last_crawl))}.`);
  const old = meta.last_crawl ? window.UB.staleDays(meta.last_crawl) : 0;
  if (old) parts.push(`Fiyatlar ${old} gündür yenilenmedi; karar vermeden acentenin sitesinden doğrulayın.`);
  if (r) parts.push(`Kur: 1 USD = ${r.rates.USD.toLocaleString("tr-TR", { maximumFractionDigits: 2 })} TL (${r.source}).`);
  $("#dataStatus").textContent = parts.join(" ");
}

function renderSearchFields() {
  const html = [];
  if (meta.cities.length >= 2) {
    html.push(radiosOrSelect({ name: "city", label: "Kalkış şehri", options: [["", "Fark etmez"], ...meta.cities.map((c) => [c, c])], value: state.city }));
  }
  html.push(radiosOrSelect({ name: "month", label: "Gidiş ayı", options: [["", "Fark etmez"], ...meta.months.map((m) => [m, capTr(fmtMonth.format(toDate(m)))])], value: state.month }));
  html.push(radiosOrSelect({ name: "dur", label: "Süre", options: DURATIONS, value: state.dur }));
  $("#searchFields").innerHTML = html.join("");
}

function renderFilterFields() {
  const tagOpts = meta.tags.map((t) => [t, t]);
  const visibleTags = state.showAllTags ? tagOpts : tagOpts.filter((o, i) => i < TAG_LIMIT || state.tags.has(o[0]));
  const hiddenCount = tagOpts.length - visibleTags.length;
  const tagToggle = tagOpts.length > TAG_LIMIT
    ? `<button type="button" class="btn-link disclosure" id="tagToggle" aria-expanded="${state.showAllTags}">${state.showAllTags ? "Daha az göster" : `${hiddenCount} tür daha göster`}</button>` : "";

  $("#filterFields").innerHTML = [
    choiceGroup({ name: "profile", legend: "Sıralama profili", hint: "Önerilen sıralamadaki puan ağırlıklarını belirler.", type: "radio", options: PROFILES, values: new Set([state.profile]) }),
    choiceGroup({ name: "price_max", legend: "Kişi başı en fazla fiyat", type: "radio", options: PRICES, values: new Set([state.price_max]) }),
    choiceGroup({ name: "max_dist", legend: "Mekke otelinin Harem'e uzaklığı", type: "radio", options: DISTANCES, values: new Set([state.max_dist]) }),
    choiceGroup({ name: "stars_min", legend: "Mekke otel yıldızı", type: "radio", options: STARS, values: new Set([state.stars_min]) }),
    choiceGroup({ name: "first_city", legend: "İlk durak", type: "radio", options: FIRSTS, values: new Set([state.first_city]) }),
    `<fieldset class="fieldset"><legend class="fieldset__legend">Uçuş</legend><div class="choices">
       ${choice({ name: "direct", type: "checkbox", value: "1", label: "Yalnızca aktarmasız uçuş", checked: state.direct })}</div></fieldset>`,
    meta.airlines.length ? choiceGroup({ name: "airline", legend: "Havayolu", hint: "Birden fazla seçebilirsiniz.", type: "checkbox", options: meta.airlines.map((a) => [a, a]), values: state.airlines }) : "",
    choiceGroup({ name: "tag", legend: "Tur türü", hint: "Birden fazla seçebilirsiniz. Seçilen türlerin hepsini taşıyan turlar gösterilir.", type: "checkbox", options: visibleTags, values: state.tags, extra: tagToggle }),
    choiceGroup({ name: "min_rep", legend: "Şikayetvar puanı", hint: "Şikâyet sahiplerinin çözüm sonrası verdiği puan (1-5).", type: "radio", options: REPS, values: new Set([state.min_rep]) }),
    `<fieldset class="fieldset"><legend class="fieldset__legend">Acente</legend>
       <p class="fieldset__hint">Yetki, Diyanet'in yetkili acente listesinden kontrol edilir.</p>
       <div class="choices">
         ${choice({ name: "verified", type: "checkbox", value: "1", label: "Yalnızca Diyanet yetkili acenteler", checked: state.verified })}
         ${choice({ name: "top20", type: "checkbox", value: "1", label: "Yalnızca en büyük 20 acente", checked: state.top20 })}
       </div>
       ${agencyChoices()}
     </fieldset>`,
  ].join("");
}

function agencyChoices() {
  const list = meta.agencies;
  const shown = state.showAllAgencies ? list : list.filter((a, i) => i < AGENCY_LIMIT || state.agencies.has(a.id));
  const hidden = list.length - shown.length;
  const toggle = list.length > AGENCY_LIMIT
    ? `<button type="button" class="btn-link disclosure" id="agencyToggle" aria-expanded="${state.showAllAgencies}">${state.showAllAgencies ? "Daha az göster" : `${hidden} acente daha göster`}</button>` : "";
  return `<p class="fieldset__hint" style="margin-top: var(--space-3)">Büyüklük sırasına göre. Parantez içinde güncel tur sayısı.</p>
    <div class="choices">${shown.map((a) => choice({ name: "agency", type: "checkbox", value: a.id, label: `${a.size_rank ? a.size_rank + ". " : ""}${a.name} (${a.tours})`, checked: state.agencies.has(a.id) })).join("")}</div>${toggle}`;
}

function renderToolbar() {
  $("#sortOptions").innerHTML = SORTS.map(([v, t]) => `<label class="segmented__opt"><input type="radio" name="sort" value="${v}" ${v === state.sort ? "checked" : ""}><span>${t}</span></label>`).join("");
  $("#roomOptions").innerHTML = ROOMS.map(([v, t]) => `<label class="segmented__opt"><input type="radio" name="room" value="${v}" ${v === state.room ? "checked" : ""}><span>${t}</span></label>`).join("");
}

function activeFilters() {
  const out = [];
  const add = (key, value, label) => out.push({ key, value, label });
  const findLabel = (list, v) => (list.find((o) => o[0] === v) || [, v])[1];
  if (state.city) add("city", "", `Kalkış: ${state.city}`);
  if (state.month) add("month", "", capTr(fmtMonth.format(toDate(state.month))));
  if (state.dur) add("dur", "", `Süre: ${findLabel(DURATIONS, state.dur)}`);
  if (state.price_max) add("price_max", "", `En fazla ${fmtUsd.format(+state.price_max)}`);
  if (state.max_dist) add("max_dist", "", `Harem'e ${findLabel(DISTANCES, state.max_dist)}`);
  if (state.stars_min) add("stars_min", "", findLabel(STARS, state.stars_min));
  if (state.first_city) add("first_city", "", findLabel(FIRSTS, state.first_city));
  if (state.direct) add("direct", "", "Aktarmasız");
  if (state.verified) add("verified", "", "Diyanet yetkili");
  if (state.top20) add("top20", "", "En büyük 20 acente");
  if (state.min_rep) add("min_rep", "", `Şikayetvar ${state.min_rep} ve üzeri`);
  state.airlines.forEach((a) => add("airlines", a, a));
  state.tags.forEach((t) => add("tags", t, t));
  state.agencies.forEach((id) => add("agencies", id, (meta.agencies.find((a) => a.id === id) || {}).name || id));
  return out;
}

function renderActiveFilters() {
  const list = activeFilters();
  const box = $("#activeFilters");
  box.hidden = list.length === 0;
  box.innerHTML = list.length ? `<span class="active-filters__label" id="af-label">Seçili filtreler:</span>
    ${list.map((f) => `<button type="button" class="tag-btn" data-remove="${f.key}" data-value="${esc(f.value)}" aria-label="Filtreyi kaldır: ${esc(f.label)}">${esc(f.label)} ${icon("x", "icon--sm")}</button>`).join("")}
    <button type="button" class="btn-link" data-clear-all>Tümünü temizle</button>` : "";
  const pill = $("#filterCount");
  pill.hidden = list.length === 0;
  pill.textContent = list.length;
}

function removeFilter(key, value) {
  if (state[key] instanceof Set) state[key].delete(value);
  else if (typeof state[key] === "boolean") state[key] = false;
  else state[key] = "";
}

function clearAll() {
  Object.assign(state, { city: "", month: "", dur: "", price_max: "", max_dist: "", stars_min: "", first_city: "", direct: false, verified: false, top20: false, min_rep: "", profile: "dengeli" });
  state.airlines.clear(); state.tags.clear(); state.agencies.clear();
}

/* ================================================================ olaylar */
function bind() {
  const searchForm = $("#searchForm");
  searchForm.addEventListener("change", () => { readSearch(); state.limit = PAGE; search(); });
  searchForm.addEventListener("submit", (e) => { e.preventDefault(); readSearch(); state.limit = PAGE; search().then(() => $("#results-title").focus()); });

  const filterForm = $("#filterForm");
  filterForm.addEventListener("change", () => { readFilters(); state.limit = PAGE; search(); });
  filterForm.addEventListener("click", (e) => {
    if (e.target.id === "tagToggle") {
      readFilters(); state.showAllTags = !state.showAllTags; renderFilterFields(); $("#tagToggle")?.focus();
    }
    if (e.target.id === "agencyToggle") {
      readFilters(); state.showAllAgencies = !state.showAllAgencies; renderFilterFields(); $("#agencyToggle")?.focus();
    }
  });
  $("#clearAll").addEventListener("click", () => resetAndSearch("Tüm filtreler temizlendi."));

  $("#sortOptions").addEventListener("change", (e) => { state.sort = e.target.value; search(); });
  $("#roomOptions").addEventListener("change", (e) => { state.room = e.target.value; search(); });

  $("#activeFilters").addEventListener("click", (e) => {
    const btn = e.target.closest("button"); if (!btn) return;
    if (btn.hasAttribute("data-clear-all")) return resetAndSearch("Tüm filtreler temizlendi.");
    const label = btn.textContent.trim();
    removeFilter(btn.dataset.remove, btn.dataset.value);
    renderSearchFields(); renderFilterFields();
    search({ prefix: `${label} filtresi kaldırıldı.` }).then(() => ($("#activeFilters .tag-btn") || $("#results-title")).focus());
  });

  $("#tourList").addEventListener("click", onListClick);
  $("#tourList").addEventListener("change", onListChange);
  $("#moreBtn").addEventListener("click", () => {
    const firstNew = items.length;
    state.limit += PAGE;
    search({ announce: false }).then(() => $$(".tour h3")[firstNew]?.focus());
  });

  $("#compareClear").addEventListener("click", () => { state.compare.clear(); syncCompare(); announce("Karşılaştırma seçimi temizlendi."); });
  $("#compareOpen").addEventListener("click", (e) => openCompare(e.currentTarget));

  const dialogs = { sources: openSources, method: openMethod, agencies: openAgencies };
  $$("[data-dialog]").forEach((b) => b.addEventListener("click", () => dialogs[b.dataset.dialog](b)));
  $("#dialogBody").addEventListener("click", (e) => {
    const b = e.target.closest("[data-show-agency]");
    if (!b) return;
    clearAll(); state.agencies.add(b.dataset.showAgency);
    renderSearchFields(); renderFilterFields();
    closeDialog($("#dialog"));
    search({ prefix: `${b.dataset.name} turları gösteriliyor.` }).then(() => $("#results-title").focus());
  });
  $("#openFilters").addEventListener("click", (e) => openFilterDialog(e.currentTarget));

  for (const dlg of $$("dialog")) {
    dlg.addEventListener("click", (e) => { if (e.target === dlg || e.target.closest("[data-close]")) closeDialog(dlg); });
    // Esc: tarayıcının kendi kapatmasını durdurup aynı kapanış yolunu kullan
    dlg.addEventListener("cancel", (e) => { e.preventDefault(); closeDialog(dlg); });
    dlg.addEventListener("close", () => afterClose(dlg));
  }
  matchMedia("(min-width: 961px)").addEventListener("change", (e) => { if (e.matches) closeDialog($("#filterDialog")); });
}

function resetAndSearch(msg) {
  clearAll(); renderSearchFields(); renderFilterFields();
  search({ prefix: msg }).then(() => $("#results-title").focus());
}

function readSearch() {
  const f = new FormData($("#searchForm"));
  state.city = f.get("city") || ""; state.month = f.get("month") || ""; state.dur = f.get("dur") || "";
}

function readFilters() {
  const f = new FormData($("#filterForm"));
  state.profile = f.get("profile") || "dengeli";
  state.price_max = f.get("price_max") || ""; state.max_dist = f.get("max_dist") || "";
  state.stars_min = f.get("stars_min") || ""; state.first_city = f.get("first_city") || "";
  state.direct = f.has("direct"); state.verified = f.has("verified"); state.top20 = f.has("top20");
  state.min_rep = f.get("min_rep") || "";
  state.airlines = new Set(f.getAll("airline"));
  const visibleAg = new Set($$('#filterForm input[name="agency"]').map((i) => i.value));
  state.agencies = new Set([...[...state.agencies].filter((a) => !visibleAg.has(a)), ...f.getAll("agency")]);
  // gizli tür seçenekleri formda olmayabilir; görünenleri güncelle, görünmeyenleri koru
  const visible = new Set($$('#filterForm input[name="tag"]').map((i) => i.value));
  const kept = [...state.tags].filter((t) => !visible.has(t));
  state.tags = new Set([...kept, ...f.getAll("tag")]);
}

/* ================================================================ URL */
function params() {
  return window.UB.stateToParams(state);
}

function readUrl() {
  window.UB.paramsToState(location.search, state);
}

/* ================================================================ arama */
let reqId = 0;
let announceTimer = null;

async function search({ announce: doAnnounce = true, prefix = "" } = {}) {
  const id = ++reqId;
  const p = params();
  const shareable = new URLSearchParams(p); shareable.delete("limit");
  history.replaceState(null, "", "?" + shareable.toString());
  renderActiveFilters();
  const list = $("#tourList");
  list.setAttribute("aria-busy", "true");
  if (!items.length) list.innerHTML = `<li class="state-box"><p>Turlar yükleniyor.</p></li>`;
  let data;
  try {
    data = await window.UB_VERI.search(p);
  } catch {
    if (id === reqId) showError();
    return;
  }
  if (id !== reqId) return;
  items = data.items; total = data.total;
  list.removeAttribute("aria-busy");
  list.innerHTML = items.length ? items.map((t) => `<li>${card(t)}</li>`).join("") : emptyState();
  $("#moreBtn").hidden = items.length >= total;
  $("#moreBtn").textContent = `Daha fazla tur göster (${total - items.length} tur kaldı)`;
  const countText = total ? `${total} tur bulundu` : "Tur bulunamadı";
  $("#resultCount").textContent = `${countText}. Fiyatlar ${state.room} kişilik odada kişi başı.`;
  $("#filterDone").textContent = total ? `${total} turu göster` : "Kapat";
  syncCompare();
  if (doAnnounce) {
    const sortLabel = SORTS.find(([v]) => v === state.sort)[1];
    announce(`${prefix} ${countText}. Sıralama: ${sortLabel}.`.trim());
  }
}

// Canlı bölge: yalnızca kısa bir özet okunur; liste içeriği okunmaz. Arka arkaya değişimlerde son durum duyurulur.
function announce(msg) {
  clearTimeout(announceTimer);
  announceTimer = setTimeout(() => {
    const live = $("#live");
    live.textContent = "";
    // önce boşaltıp kısa süre sonra yazmak, aynı metin tekrarlandığında da okunmasını sağlar
    setTimeout(() => { live.textContent = msg; }, 60);
  }, 450);
}

function showError() {
  $("#tourList").removeAttribute("aria-busy");
  const [title, text] = window.UB_VERI.statik
    ? ["Turlar yüklenemedi", "Tur verisi indirilemedi. İnternet bağlantınızı kontrol edip tekrar deneyin."]
    : ["Sunucuya ulaşılamadı", "Arama sunucusu yanıt vermiyor. Sunucunun çalıştığından emin olup tekrar deneyin."];
  $("#tourList").innerHTML = `<li class="state-box" role="alert"><h3>${title}</h3>
    <p>${text}</p>
    <div class="state-box__actions"><button type="button" class="btn btn--primary" data-retry>Tekrar dene</button></div></li>`;
  $("#dataStatus").textContent = "Veriler yüklenemedi.";
}

function emptyState() {
  const list = activeFilters();
  return `<li class="state-box"><h3>Bu seçimlere uyan tur yok</h3>
    ${list.length ? `<p>Aşağıdaki filtrelerden birini kaldırmayı deneyin:</p>
    <div class="state-box__actions">${list.map((f) => `<button type="button" class="tag-btn" data-remove="${f.key}" data-value="${esc(f.value)}">Kaldır: ${esc(f.label)}</button>`).join("")}</div>
    <p><button type="button" class="btn btn--secondary" data-clear-all>Tüm filtreleri temizle</button></p>` : "<p>Şu an kayıtlı güncel tur bulunmuyor. Tarama yapıldıktan sonra tekrar bakın.</p>"}
  </li>`;
}

/* ================================================================ tur kartı */
function hotelText(h, which) {
  if (!h || (!h.name && !h.area && h.distance_m == null)) return `<span class="muted">Belirtilmemiş</span>`;
  const name = h.name ? esc(h.name) : `${esc(h.area || "")} bölgesi`;
  const stars = h.stars ? ` <span class="stars">${icon("star", "icon--sm")}<b>${h.stars}</b><span class="sr-only"> yıldız</span></span>` : "";
  const target = which === "mekke" ? "Harem'e" : "Mescid-i Nebevi'ye";
  let dist = `, <span class="muted">mesafe belirtilmemiş</span>`;
  if (h.distance_m != null) {
    const src = h.distance_source && h.distance_source !== "site" ? ` <span class="src-label">(${esc(h.distance_source)})</span>` : "";
    dist = `, ${target} <strong>${fmtDist(h.distance_m)}</strong>${src}`;
  }
  return `${name}${stars}${dist}`;
}

function card(t) {
  const open = state.open.has(t.id);
  const sd = toDate(t.start_date), ed = toDate(t.end_date);
  const nights = [t.mecca_nights ? `Mekke ${t.mecca_nights}` : "", t.medina_nights ? `Medine ${t.medina_nights}` : ""].filter(Boolean).join(", ");
  const flight = [
    t.airline ? esc(t.airline) : `<span class="muted">Havayolu belirtilmemiş</span>`,
    t.direct_flight === true ? "aktarmasız" : t.direct_flight === false ? "aktarmalı" : "",
    t.departure_city ? `${esc(t.departure_city)} kalkışlı` : "",
  ].filter(Boolean).join(", ");
  const feats = (t.features || []).map((f) => FEATURE_LABELS[f]).filter(Boolean);
  const tryPrice = t.prices_try?.[state.room] ?? t.prices_try?.[0] ?? null;
  const roomNote = t.room_exact ? `kişi başı, ${state.room} kişilik oda` : (t.prices_usd?.[0] != null ? "kişi başı, oda tipi belirtilmemiş" : `${state.room} kişilik oda fiyatı yok, en düşük fiyat`);
  const cmpChecked = state.compare.has(t.id);
  const cmpDisabled = !cmpChecked && state.compare.size >= MAX_COMPARE;
  const pal = palOf(t.source_id);

  return `<article class="tour pal-${pal}" id="tour-${esc(t.id)}" aria-labelledby="tt-${esc(t.id)}">
    <div class="tour__body">
      <div class="tour__main">
        <div class="tour__head">
          <span class="avatar" aria-hidden="true">${esc(initials(t.agency))}</span>
          <div>
            <p class="tour__agency"><strong>${esc(t.agency)}</strong>
              ${t.size_rank ? `<span class="pill pal-sun">${icon("trophy", "icon--sm")}Büyüklükte ${t.size_rank}.</span>` : ""}
              ${t.license_verified
                ? `<span class="status status--ok">${icon("shield", "icon--sm")}Diyanet yetkili</span>`
                : `<span class="status status--warn">${icon("alert", "icon--sm")}Yetki doğrulanamadı</span>`}
              ${repChip(t.reputation)}
            </p>
            <h3 id="tt-${esc(t.id)}" tabindex="-1">${esc(t.title)}</h3>
            ${(t.tags || []).length ? `<p class="pills">${t.tags.map((x) => `<span class="pill pal-${TAG_PAL[x] || "brand"}">${esc(x)}</span>`).join("")}</p>` : ""}
          </div>
        </div>
        ${t.confidence < 0.6 ? `<p class="notice notice--warn">${icon("info", "icon--sm")}<span>Acentenin sayfasında bazı bilgiler bulunamadı. Eksik alanlar için acenteye sorun.</span></p>` : ""}
        <dl class="facts">
          ${fact("sky", "calendar", "Gidiş", sd ? fmtDate.format(sd) : `<span class="muted">Belirtilmemiş</span>`)}
          ${fact("sky", "calendar", "Dönüş", ed ? fmtDate.format(ed) : `<span class="muted">Belirtilmemiş</span>`)}
          ${fact("rose", "clock", "Süre", `${t.days ? `${t.days} gün` : "Belirtilmemiş"}${nights ? ` (${nights} gece)` : ""}`)}
          ${fact("violet", "plane", "Uçuş", flight)}
          ${fact("brand", "kaaba", "Mekke oteli", hotelText(t.mecca_hotel, "mekke"), "wide")}
          ${fact("lime", "dome", "Medine oteli", hotelText(t.medina_hotel, "medine"), "wide")}
          ${t.meal_plan ? fact("sun", "meal", "Yemek", esc(t.meal_plan)) : ""}
          ${feats.length ? fact("accent", "check", "Fiyata dahil (özet)", esc(capTr(feats.join(", "))), "wide") : ""}
        </dl>
      </div>
      <div class="tour__side">
        <p class="score score--${scoreLevel(t.score)}"><span class="score__num">${Math.round(t.score)}</span><span>/ 100 puan</span></p>
        <p class="price">
          <span class="price__num">${t.price_usd != null ? fmtUsd.format(t.price_usd) : "Fiyat yok"}</span>
          <span class="price__note">${roomNote}${tryPrice ? `<br>yaklaşık ${fmtTry.format(tryPrice)}` : ""}</span>
        </p>
        ${t.price_drop_usd ? `<p class="price-drop">${icon("down", "icon--sm")}Önceki taramaya göre ${fmtUsd.format(t.price_drop_usd)} düştü</p>` : ""}
        <div class="tour__actions">
          <button type="button" class="btn btn--secondary" data-act="toggle" aria-expanded="${open}" aria-controls="td-${esc(t.id)}">${open ? "Ayrıntıları gizle" : "Şartlar ve puan dökümü"}</button>
          <a class="btn btn--primary" href="${esc(safeUrl(t.detail_url || t.url))}" target="_blank" rel="noopener nofollow">Acentenin sayfası ${icon("external", "icon--sm")}<span class="sr-only">(yeni sekmede açılır)</span></a>
          ${choice({ name: "compare", type: "checkbox", value: t.id, label: cmpDisabled ? "Karşılaştır (en fazla 3)" : "Karşılaştır", checked: cmpChecked, disabled: cmpDisabled, attrs: `data-compare aria-describedby="tt-${esc(t.id)}"` }).replace('class="choice ', 'class="choice compare-check ')}
        </div>
      </div>
    </div>
    <div class="tour__details" id="td-${esc(t.id)}" ${open ? "" : "hidden"}>${open ? details(t) : ""}</div>
  </article>`;
}

function fact(pal, ico, label, value, cls = "") {
  return `<div class="pal-${pal} ${cls}"><dt><span class="fact-ico" aria-hidden="true">${icon(ico)}</span>${label}</dt><dd>${value}</dd></div>`;
}

function repChip(r) {
  if (!r) return `<span class="rep rep--na" title="Şikayetvar'da bu acente için kayıt bulunamadı">${icon("chat", "icon--sm")}Şikayetvar kaydı yok</span>`;
  if (!r.rating || !r.surveys) {
    return `<a class="rep rep--na" href="${esc(safeUrl(r.url))}" target="_blank" rel="noopener nofollow">${icon("chat", "icon--sm")}Şikayetvar: ${r.complaints} şikâyet, puan yok<span class="sr-only"> (yeni sekmede açılır)</span></a>`;
  }
  const few = r.surveys < 10 ? ", az veri" : "";
  return `<a class="rep rep--${repLevel(r)}" href="${esc(safeUrl(r.url))}" target="_blank" rel="noopener nofollow">${icon("chat", "icon--sm")}Şikayetvar ${r.rating.toLocaleString("tr-TR")}/5, memnuniyet ${pct(r.satisfaction)}${few}<span class="sr-only"> (yeni sekmede açılır)</span></a>`;
}

function meter(value, pal) {
  if (value == null) return `<span class="muted">Yok</span>`;
  return `<span class="meter pal-${pal}"><span class="meter__track" aria-hidden="true"><span class="meter__fill" style="width:${Math.max(2, value)}%"></span></span><span class="meter__val">%${value}</span></span>`;
}

function reputationSection(t) {
  const r = t.reputation;
  if (!r) return `<section><h4>Acente karnesi</h4><p class="muted">Şikayetvar'da ${esc(t.agency)} için marka sayfası bulunamadı.</p></section>`;
  const lvl = repLevel(r);
  return `<section><h4>Acente karnesi (Şikayetvar)</h4>
    <table class="data-table"><caption class="sr-only">${esc(t.agency)} Şikayetvar göstergeleri</caption><tbody>
      <tr><th scope="row">Puan</th><td>${r.rating ? `${r.rating.toLocaleString("tr-TR")} / 5 (${r.surveys || 0} değerlendirme)` : "Puan yok"}</td></tr>
      <tr><th scope="row">Memnuniyet</th><td>${meter(r.satisfaction, lvl === "hi" ? "lime" : lvl === "mid" ? "sun" : "rose")}</td></tr>
      <tr><th scope="row">Toplam şikâyet</th><td>${r.complaints}${r.complaints_1y != null ? ` (son 12 ayda ${r.complaints_1y})` : ""}</td></tr>
    </tbody></table>
    <p class="meta-line">Memnuniyet: şikâyeti sonuçlandıktan sonra puan verenlerden 4 veya 5 yıldız verenlerin payı. Şikayetvar bu şikâyetleri "çözüldü" sayar.${r.surveys < 10 ? " Değerlendirme sayısı az olduğu için bu oran güvenilir değildir." : ""} <a href="${esc(safeUrl(r.url))}" target="_blank" rel="noopener nofollow">Şikayetvar sayfası<span class="sr-only"> (yeni sekmede açılır)</span></a></p>
  </section>`;
}

function details(t) {
  const rooms = Object.keys(t.prices_usd || {}).sort();
  const priceRows = rooms.map((r) => `<tr><th scope="row">${r === "0" ? "Kişi başı (oda belirtilmemiş)" : `${r} kişilik oda`}</th><td class="num">${fmtUsd.format(t.prices_usd[r])}</td><td class="num">${fmtTry.format(t.prices_try[r])}</td></tr>`).join("");
  const conds = Object.entries(t.conditions || {}).map(([k, v]) => `<section><h4>${esc(COND_LABELS[k] || capTr(k))}</h4><ul class="plain">${v.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></section>`).join("");
  const w = WEIGHTS[state.profile] || WEIGHTS.dengeli;
  const wSum = Object.values(w).reduce((a, b) => a + b, 0);
  const bars = Object.entries(t.score_parts || {}).map(([k, v]) => {
    const max = (w[k] / wSum) * 100;
    const pct = max ? Math.round((v / max) * 100) : 0;
    return `<div class="bar"><span>${SCORE_LABELS[k] || k}</span><span class="bar__track" aria-hidden="true"><span class="bar__fill" style="width:${pct}%"></span></span><span class="bar__val">${v.toLocaleString("tr-TR")}<span class="sr-only"> / ${max.toFixed(0)} puan</span></span></div>`;
  }).join("");
  return `
    <section>
      <table class="data-table"><caption>Fiyatlar (kişi başı)</caption>
        <thead><tr><th scope="col">Oda</th><th scope="col" class="num">USD</th><th scope="col" class="num">TL</th></tr></thead>
        <tbody>${priceRows}</tbody></table>
      <p class="meta-line">Kaynak: <a href="${esc(safeUrl(t.url))}" target="_blank" rel="noopener nofollow">${esc(hostOf(t.url))}<span class="sr-only"> (yeni sekmede açılır)</span></a>. Veri güveni %${Math.round(t.confidence * 100)}. ${t.currency && t.currency !== "USD" ? `Acente fiyatı ${esc(t.currency)} cinsinden, USD'ye çevrildi.` : ""}</p>
      ${t.license_note ? `<p class="meta-line">${esc(t.license_note)}</p>` : ""}
    </section>
    <section><h4>Fiyata dahil</h4>${t.included?.length
      ? `<ul class="ticks ticks--in">${t.included.map((x) => `<li>${icon("check")}<span>${esc(x)}</span></li>`).join("")}</ul>`
      : `<p class="muted">Acentenin sayfasında liste bulunamadı.</p>`}</section>
    ${t.excluded?.length ? `<section><h4>Fiyata dahil değil</h4><ul class="ticks ticks--out">${t.excluded.map((x) => `<li>${icon("x")}<span>${esc(x)}</span></li>`).join("")}</ul></section>` : ""}
    ${conds}
    ${reputationSection(t)}
    <section><h4>Puan dökümü: ${Math.round(t.score)} / 100</h4><div class="bars">${bars}</div>
      <p class="meta-line">Profil: ${esc(PROFILES.find(([v]) => v === state.profile)[1])}. Ayrıntı için "Nasıl sıralıyoruz?" bölümüne bakın.</p></section>`;
}

function hostOf(u) { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return u; } }

function onListClick(e) {
  const rm = e.target.closest("[data-remove], [data-clear-all]");
  if (rm) {
    if (rm.hasAttribute("data-clear-all")) return resetAndSearch("Tüm filtreler temizlendi.");
    removeFilter(rm.dataset.remove, rm.dataset.value);
    renderSearchFields(); renderFilterFields();
    return search().then(() => $("#results-title").focus());
  }
  const btn = e.target.closest('[data-act="toggle"]');
  if (!btn) return;
  const article = btn.closest(".tour");
  const t = items.find((x) => `tour-${x.id}` === article.id);
  state.open.has(t.id) ? state.open.delete(t.id) : state.open.add(t.id);
  article.outerHTML = card(t);
  $(`#tour-${CSS.escape(t.id)} [data-act="toggle"]`).focus(); // odağı yeniden çizilen düğmeye geri ver
}

function onListChange(e) {
  if (!e.target.matches("[data-compare]")) return;
  const id = e.target.value;
  if (e.target.checked) state.compare.set(id, items.find((x) => x.id === id));
  else state.compare.delete(id);
  syncCompare();
  const n = state.compare.size;
  announce(n >= MAX_COMPARE ? `${n} tur seçildi. En fazla ${MAX_COMPARE} tur karşılaştırılabilir.` : `${n} tur karşılaştırma için seçildi.`);
}

function syncCompare() {
  const n = state.compare.size;
  const bar = $("#compareBar");
  bar.hidden = n === 0;
  $("#compareText").textContent = `${n} tur seçildi.`;
  $("#compareMsg").textContent = n === 1 ? "Karşılaştırmak için en az 2 tur seçin." : n >= MAX_COMPARE ? `En fazla ${MAX_COMPARE} tur seçilebilir.` : "";
  $("#compareOpen").disabled = n < 2;
  for (const input of $$("[data-compare]")) {
    const lock = !input.checked && n >= MAX_COMPARE;
    input.disabled = lock;
    input.closest(".choice").querySelector(".choice__text").firstChild.textContent = lock ? "Karşılaştır (en fazla 3)" : "Karşılaştır";
  }
  document.documentElement.style.setProperty("--compare-bar-h", n ? `${bar.offsetHeight + 16}px` : "16px");
}

/* ================================================================ diyaloglar */
function closeDialog(dlg) {
  if (!dlg.open) return;
  dlg.close();
  afterClose(dlg);
}

// Kapanış işleri doğrudan yapılır; "close" olayına güvenilmez (sekme arka plandayken gecikebiliyor).
function afterClose(dlg) {
  if (dlg._closed) return;
  dlg._closed = true;
  if (dlg.id === "filterDialog") $("#filterHome").append($("#filterForm"));
  const opener = dlg._opener; dlg._opener = null;
  if (opener && document.contains(opener)) opener.focus();
}

function openDialog(dlg, opener) {
  dlg._opener = opener || document.activeElement;
  dlg._closed = false;
  dlg.showModal();
  const title = dlg.querySelector("h2");
  title.setAttribute("tabindex", "-1");
  title.focus();
}

function openModal(title, html, opener) {
  $("#dialogTitle").textContent = title;
  $("#dialogBody").innerHTML = html;
  openDialog($("#dialog"), opener);
}

function openFilterDialog(opener) {
  $("#filterDialogBody").append($("#filterForm"));
  openDialog($("#filterDialog"), opener);
}

function openCompare(opener) {
  const ts = [...state.compare.values()].filter(Boolean);
  const bestIdx = (fn) => { const v = ts.map(fn); const ok = v.filter((x) => x != null); if (!ok.length) return -1; const m = Math.min(...ok); return v.filter((x) => x === m).length === 1 ? v.indexOf(m) : -1; };
  const row = (label, fn, best = -1, bestLabel = "") => `<tr><th scope="row">${label}</th>${ts.map((t, i) => `<td class="${i === best ? "best" : ""}">${fn(t)}${i === best ? `<span class="best-label">${bestLabel}</span>` : ""}</td>`).join("")}</tr>`;
  const list = (a) => (a?.length ? `<ul class="plain">${a.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : `<span class="muted">Belirtilmemiş</span>`);
  const date = (s) => (s ? fmtDate.format(toDate(s)) : "Belirtilmemiş");
  openModal("Tur karşılaştırma", `<div class="table-scroll"><table class="data-table compare-table">
    <caption class="sr-only">Seçilen ${ts.length} turun karşılaştırması</caption>
    <thead><tr><td></td>${ts.map((t) => `<th scope="col">${esc(t.title)}<br><span class="muted">${esc(t.agency)}</span></th>`).join("")}</tr></thead>
    <tbody>
      ${row("Puan", (t) => `${Math.round(t.score)} / 100`, bestIdx((t) => -t.score), "En yüksek puan")}
      ${row(`Fiyat (${state.room} kişilik oda)`, (t) => (t.price_usd != null ? fmtUsd.format(t.price_usd) : "Yok"), bestIdx((t) => t.price_usd), "En ucuz")}
      ${row("Gidiş", (t) => date(t.start_date))}
      ${row("Dönüş", (t) => date(t.end_date))}
      ${row("Süre", (t) => `${t.days ?? "?"} gün${t.mecca_nights ? ` (Mekke ${t.mecca_nights}, Medine ${t.medina_nights ?? "?"} gece)` : ""}`)}
      ${row("Uçuş", (t) => `${esc(t.airline || "Belirtilmemiş")}${t.direct_flight === true ? ", aktarmasız" : t.direct_flight === false ? ", aktarmalı" : ""}`)}
      ${row("Mekke oteli", (t) => hotelText(t.mecca_hotel, "mekke"), bestIdx((t) => t.mecca_hotel?.distance_m), "Harem'e en yakın")}
      ${row("Medine oteli", (t) => hotelText(t.medina_hotel, "medine"))}
      ${row("Yemek", (t) => esc(t.meal_plan || "Belirtilmemiş"))}
      ${row("Fiyata dahil", (t) => list(t.included?.length ? t.included : (t.features || []).map((f) => capTr(FEATURE_LABELS[f] || "")).filter(Boolean)))}
      ${row("Fiyata dahil değil", (t) => list(t.excluded))}
      ${row("Acente yetkisi", (t) => (t.license_verified ? "Diyanet yetkili" : "Doğrulanamadı"))}
      ${row("Şikayetvar", (t) => repChip(t.reputation), bestIdx((t) => (t.reputation?.rating && t.reputation.surveys >= 10 ? -t.reputation.rating : null)), "En yüksek puan")}
      ${row("Bağlantı", (t) => `<a href="${esc(safeUrl(t.detail_url || t.url))}" target="_blank" rel="noopener nofollow">Acentenin sayfası<span class="sr-only"> (yeni sekmede açılır)</span></a>`)}
    </tbody></table></div>`, opener);
}

async function openSources(opener) {
  openModal("Taranan kaynaklar", `<p>Yükleniyor.</p>`, opener);
  let rows = [];
  try { rows = await window.UB_VERI.get("sources"); } catch { $("#dialogBody").innerHTML = "<p>Kaynak durumu alınamadı.</p>"; return; }
  const reg = meta?.registry;
  const statusText = { ok: "Çalışıyor", "kısmi": "Kısmen çalışıyor", engellendi: "Engellendi", "tur bulunamadı": "Tur bulunamadı" };
  $("#dialogBody").innerHTML = `
    <p>Acente yetkisi, Diyanet İşleri Başkanlığı'nın 2026-2027 umre organizasyonu yetkili acente listesiyle (${reg ? `${reg.count} acente` : "liste yüklenmedi"}) karşılaştırılır.</p>
    <div class="table-scroll"><table class="data-table">
      <caption class="sr-only">Kaynakların tarama durumu</caption>
      <thead><tr><th scope="col">Kaynak</th><th scope="col">Durum</th><th scope="col" class="num">Tur</th><th scope="col">Son tarama</th></tr></thead>
      <tbody>${rows.map((s) => {
        const st = s.status || {};
        const ok = st.status === "ok";
        return `<tr><th scope="row">${esc(s.name)}<br><a href="${esc(safeUrl(s.base_url))}" target="_blank" rel="noopener nofollow">${esc(hostOf(s.base_url))}<span class="sr-only"> (yeni sekmede açılır)</span></a>${s.note ? `<br><span class="muted">${esc(s.note)}</span>` : ""}</th>
          <td><span class="status ${ok ? "status--ok" : "status--warn"}">${icon(ok ? "check" : "alert", "icon--sm")}${esc(statusText[st.status] || "Taranmadı")}</span>${st.message ? `<br><span class="muted">${esc(st.message.split(";")[0].slice(0, 140))}</span>` : ""}</td>
          <td class="num">${st.tour_count ?? 0}</td>
          <td>${st.last_run ? esc(fmtStamp.format(window.UB.stamp(st.last_run))) : "Yok"}</td></tr>`;
      }).join("")}</tbody></table></div>
    ${window.UB_VERI.statik ? "" : `<p class="muted">Yeni acente eklemek için komut satırında: <code>python -m umrebul.crawl --add https://acente.com</code></p>`}`;
  $("#dialogTitle").focus();
}

function openMethod(opener) {
  const names = { dengeli: "Dengeli", butce: "Bütçe", konfor: "Konfor", yasli: "Yaşlı dostu" };
  const pct = (p, k) => Math.round((WEIGHTS[p][k] / Object.values(WEIGHTS[p]).reduce((a, b) => a + b, 0)) * 100);
  openModal("Turları nasıl sıralıyoruz?", `
    <p>Her tur 0 ile 100 arasında puan alır. Puan yedi ölçütün ağırlıklı toplamıdır. Ağırlıklar filtrelerdeki <strong>Sıralama profili</strong> seçimine göre değişir.</p>
    <ul class="plain">
      <li><strong>Fiyat:</strong> seçilen oda tipindeki gecelik fiyat, o anki sonuçlarla kıyaslanır. Böylece 10 günlük ve 20 günlük turlar adil karşılaştırılır.</li>
      <li><strong>Mekke ve Medine mesafesi:</strong> 50 metre tam puan, 5 kilometre sıfır puan alır. Sitede mesafe yazmıyorsa otel kataloğu veya bölge tahmini kullanılır ve kartta belirtilir.</li>
      <li><strong>Otel yıldızı, uçuş ve dahil hizmetler:</strong> aktarmasız uçuş ve vize, uçak, transfer, rehber, ziyaret, yemek, sigorta, zemzem gibi hizmetler puanı artırır.</li>
      <li><strong>Güven:</strong> acentenin Diyanet yetkili listesinde olması, sitedeki müşteri puanı ve Şikayetvar puanı. Şikayetvar'da 20'den az değerlendirme varsa etkisi orantılı olarak azaltılır; tek bir yorum puanı oynatmaz.</li>
    </ul>
    <p>Sayfada bulunamayan bilgi, düşük ama sıfır olmayan bir puan alır. Böylece bilgiyi eksik veren tur, her şeyi açıkça yazan turun önüne geçemez.</p>
    <div class="table-scroll"><table class="data-table"><caption>Profillere göre ağırlıklar (yüzde)</caption>
      <thead><tr><th scope="col">Ölçüt</th>${Object.keys(WEIGHTS).map((p) => `<th scope="col" class="num">${names[p]}</th>`).join("")}</tr></thead>
      <tbody>${Object.keys(SCORE_LABELS).map((k) => `<tr><th scope="row">${SCORE_LABELS[k]}</th>${Object.keys(WEIGHTS).map((p) => `<td class="num">${pct(p, k)}</td>`).join("")}</tr>`).join("")}</tbody>
    </table></div>`, opener);
}

async function openAgencies(opener) {
  openModal("En büyük 20 umre acentesi", "<p>Yükleniyor.</p>", opener);
  let data;
  try { data = await window.UB_VERI.get("agencies"); } catch { $("#dialogBody").innerHTML = "<p>Acente listesi alınamadı.</p>"; return; }
  const top = data.items.filter((a) => a.size_rank);
  const others = data.items.filter((a) => !a.size_rank);
  const row = (a) => {
    const r = a.reputation, sig = a.signals || {};
    const lvl = repLevel(r);
    return `<tr>
      <td>${a.size_rank ? `<span class="rank pal-${a.size_rank <= 3 ? "sun" : "sky"}">${a.size_rank}</span>` : ""}</td>
      <th scope="row"><span class="agency-name pal-${palOf(a.id)}"><span class="avatar" aria-hidden="true">${esc(initials(a.name))}</span>
        <span>${esc(a.name)}${a.license_verified ? `<br><span class="status status--ok">${icon("shield", "icon--sm")}Diyanet yetkili</span>` : `<br><span class="status status--warn">${icon("alert", "icon--sm")}Yetki doğrulanamadı</span>`}</span></span></th>
      <td class="num">${a.tours}${a.tours ? `<br><button type="button" class="btn-link" data-show-agency="${esc(a.id)}" data-name="${esc(a.name)}">Turları göster</button>` : `<br><span class="muted">${esc(a.note ? "taranamadı" : "tur yok")}</span>`}</td>
      <td class="num">${sig.tours ?? "-"}</td>
      <td class="num">${sig.reviews ?? "-"}${sig.rating ? `<br><span class="muted">${String(sig.rating).replace(".", ",")} / 5</span>` : ""}</td>
      <td>${r ? (r.rating && r.surveys ? `<span class="rep rep--${lvl}">${r.rating.toLocaleString("tr-TR")} / 5</span><br><span class="muted">${r.surveys} değerlendirme${r.surveys < 10 ? ", az veri" : ""}</span>` : `<span class="muted">Puan yok</span>`) : `<span class="muted">Kayıt yok</span>`}</td>
      <td>${r ? meter(r.satisfaction, lvl === "hi" ? "lime" : lvl === "mid" ? "sun" : "rose") : "-"}</td>
      <td class="num">${r ? r.complaints : "-"}</td>
    </tr>`;
  };
  const head = `<thead><tr><th scope="col">Sıra</th><th scope="col">Acente</th><th scope="col" class="num">Bizdeki güncel tur</th><th scope="col" class="num">Dizindeki aktif tur</th><th scope="col" class="num">Google yorumu</th><th scope="col">Şikayetvar puanı</th><th scope="col">Memnuniyet</th><th scope="col" class="num">Toplam şikâyet</th></tr></thead>`;
  $("#dialogBody").innerHTML = `
    <p><strong>Not:</strong> Türkiye'de firmaların götürdüğü umreci sayısı resmi olarak yayımlanmıyor. Sıralama kamuya açık dolaylı göstergelerle yapıldı: bir umre dizinindeki aktif tur sayısı ve Google yorum sayısı (müşteri hacmiyle orantılı), ayrıca THY'nin "hac ve umrede en fazla yolcu taşıyan özel acente" ödülü (Hisar Turizm). Diyanet bir şirket olmadığı için ayrıca listelenir.</p>
    <p class="legend-note">Memnuniyet: Şikayetvar'da şikâyeti sonuçlandıktan sonra puan verenlerin 4 veya 5 yıldız oranı (Şikayetvar bunları "çözüldü" sayar). Şikâyet sayısı firmanın büyüklüğüyle de artar; tek başına kalite ölçüsü değildir.</p>
    <div class="table-scroll"><table class="data-table"><caption>Büyüklük sırasına göre ilk 20 acente</caption>${head}<tbody>${top.map(row).join("")}</tbody></table></div>
    ${others.length ? `<div class="table-scroll"><table class="data-table"><caption>Diğer taranan kaynaklar</caption>${head}<tbody>${others.map(row).join("")}</tbody></table></div>` : ""}
    <p class="legend-note">Kaynaklar: umredunyasi.com firma kartları (aktif tur, Google yorumu), Şikayetvar marka sayfaları (yalnızca toplam sayılar), Diyanet yetkili acente listesi.</p>`;
  $("#dialogTitle").focus();
}
