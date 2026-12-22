"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const { esc, safeUrl, palOf, initials, sparkPoints, fmtDuration } = window.UB;
const icon = (id, cls = "") => `<svg class="icon ${cls}" aria-hidden="true" focusable="false"><use href="#i-${id}"/></svg>`;
const fmtStamp = (s) => (s ? new Date(s).toLocaleString("tr-TR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "-");

const VIEWS = [["sources", "Kaynaklar"], ["runs", "Çalıştırmalar"], ["quality", "Kalite"], ["alerts", "Uyarılar"], ["preview", "URL dene"]];
const SEVERITIES = [["", "Hepsi"], ["hata", "Hata (karantina)"], ["uyarı", "Uyarı"]];
const STATUS_CLASS = { ok: "ok", "kısmi": "warn", "sürüyor": "warn", "yarıda kaldı": "warn" };
const STATUS_TEXT = { ok: "Çalışıyor", "kısmi": "Kısmen", "sürüyor": "Sürüyor", "yarıda kaldı": "Yarıda kaldı", engellendi: "Engellendi", "tur bulunamadı": "Tur yok", hata: "Hata", "görüntüleyici yok": "Görüntüleyici yok" };

let token = "";
try { token = sessionStorage.getItem("umrebul_admin") || ""; } catch { /* özel pencere: oturum belleği yok */ }
let view = "sources";
let severity = "";
let pollTimer = null;

/* ---------------------------------------------------------------- ağ */
async function api(path, opts = {}) {
  const headers = { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) };
  const r = await fetch(`/api/admin${path}`, { ...opts, headers });
  if (r.status === 401) { showLogin(); throw new Error("yetki"); }
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.detail || `HTTP ${r.status}`);
  return body;
}

function announce(msg) {
  const live = $("#live");
  live.textContent = "";
  setTimeout(() => { live.textContent = msg; }, 60);
}

/* ---------------------------------------------------------------- başlangıç */
init();

function init() {
  $("#views").innerHTML = VIEWS.map(([v, t]) => `<label class="segmented__opt"><input type="radio" name="view" value="${v}" ${v === view ? "checked" : ""}><span>${t}</span></label>`).join("");
  $("#severity").innerHTML = SEVERITIES.map(([v, t]) => `<label class="segmented__opt"><input type="radio" name="sev" value="${v}" ${v === severity ? "checked" : ""}><span>${t}</span></label>`).join("");
  $("#views").addEventListener("change", (e) => { view = e.target.value; showView(); });
  $("#severity").addEventListener("change", (e) => { severity = e.target.value; loadQuality(); });
  $("#runAll").addEventListener("click", runAll);
  $("#readAll").addEventListener("click", async () => { await api("/alerts/read-all", { method: "POST" }); announce("Tüm uyarılar okundu sayıldı."); refresh(); });
  $("#sourcesTable").addEventListener("click", onSourceAction);
  $("#runsTable").addEventListener("click", onRunClick);
  $("#alertList").addEventListener("click", onAlertClick);
  $("#previewForm").addEventListener("submit", onPreview);
  $("#loginForm").addEventListener("submit", (e) => {
    e.preventDefault();
    token = $("#token").value.trim();
    try { sessionStorage.setItem("umrebul_admin", token); } catch { /* yoksay */ }
    $("#login").hidden = true;
    refresh();
  });
  const dlg = $("#dialog");
  dlg.addEventListener("click", (e) => { if (e.target === dlg || e.target.closest("[data-close]")) closeDialog(); });
  dlg.addEventListener("cancel", (e) => { e.preventDefault(); closeDialog(); });
  refresh();
}

function showLogin() {
  $("#app").hidden = true;
  $("#login").hidden = false;
  $("#token").focus();
}

function showView() {
  for (const [v] of VIEWS) $(`#view-${v}`).hidden = v !== view;
  ({ sources: loadSources, runs: loadRuns, quality: loadQuality, alerts: loadAlerts, preview: loadPreviewOptions })[view]();
}

async function refresh() {
  try {
    const o = await api("/overview");
    $("#app").hidden = false;
    renderKpis(o);
    setRunning(o.running);
    showView();
  } catch (e) {
    if (e.message !== "yetki") $("#kpis").innerHTML = `<li class="state-box">Sunucuya ulaşılamadı: ${esc(e.message)}</li>`;
  }
}

function renderKpis(o) {
  const run = o.last_run;
  const k = (pal, label, value, sub = "") => `<li class="kpi pal-${pal}"><span class="kpi__label">${label}</span><span class="kpi__value">${value}</span>${sub ? `<span class="kpi__sub">${sub}</span>` : ""}</li>`;
  $("#kpis").innerHTML = [
    k("brand", "Güncel tur", o.active_tours.toLocaleString("tr-TR")),
    k("lime", "Sağlıklı kaynak", `${o.healthy} / ${o.sources}`),
    k(o.problem ? "rose" : "lime", "Sorunlu kaynak", o.problem),
    k(o.unread_alerts ? "sun" : "sky", "Okunmamış uyarı", o.unread_alerts),
    k("violet", "Kalite sorunu (24 saat)", o.quality_24h),
    k("sky", "Son çalıştırma", run ? `#${run.id}` : "Yok", run ? `${esc(run.status)}, ${fmtStamp(run.started_at)}` : ""),
  ].join("");
}

function setRunning(running) {
  $("#runAll").disabled = running;
  $("#runningNote").textContent = running ? "Tarama sürüyor; sayfa kendini yeniler." : "";
  clearTimeout(pollTimer);
  if (running) pollTimer = setTimeout(refresh, 5000);
}

/* ---------------------------------------------------------------- kaynaklar */
async function loadSources() {
  const rows = await api("/sources");
  $("#sourcesTable").innerHTML = `<caption class="sr-only">Kaynakların sağlığı ve zamanlaması</caption>
    <thead><tr><th scope="col">Kaynak</th><th scope="col">Durum</th><th scope="col" class="num">Tur</th><th scope="col">Eğilim</th>
      <th scope="col">Son tarama</th><th scope="col">Sıradaki</th><th scope="col">İşlemler</th></tr></thead>
    <tbody>${rows.map(sourceRow).join("")}</tbody>`;
}

function sourceRow(s) {
  const t = s.last_task || {};
  const st = t.status || "taranmadı";
  const sched = s.schedule;
  const points = sparkPoints(s.trend);
  const next = !sched.enabled ? "Kapalı" : sched.paused ? `Duraklatıldı, ${fmtStamp(sched.paused_until)}` : sched.due ? "Şimdi" : fmtStamp(sched.next_due);
  const errs = (t.errors || []).slice(0, 2).map((e) => `<li>${esc(shortErr(e))}</li>`).join("");
  return `<tr data-id="${esc(s.id)}">
    <th scope="row"><span class="agency-name pal-${palOf(s.id)}"><span class="avatar" aria-hidden="true">${esc(initials(s.name))}</span>
      <span>${esc(s.name)}${s.size_rank ? ` <span class="muted">(${s.size_rank}.)</span>` : ""}<br>
      <a href="${esc(safeUrl(s.base_url))}" target="_blank" rel="noopener nofollow" class="muted">${esc(new URL(s.base_url).hostname)}<span class="sr-only"> (yeni sekmede açılır)</span></a>
      ${s.type === "feed" ? ' <span class="pill pal-violet">besleme</span>' : ""}${s.render === "browser" ? ' <span class="pill pal-sky">tarayıcı</span>' : ""}</span></span></th>
    <td><span class="status status--${STATUS_CLASS[st] || "warn"}">${icon(STATUS_CLASS[st] === "ok" ? "check" : "alert", "icon--sm")}${esc(STATUS_TEXT[st] || st)}</span>
      ${s.consecutive_failures ? `<br><span class="muted">${s.consecutive_failures} art arda hata</span>` : ""}${errs ? `<ul class="plain err-list">${errs}</ul>` : ""}</td>
    <td class="num">${s.active_tours}${t.quarantined ? `<br><span class="muted">${t.quarantined} karantina</span>` : ""}</td>
    <td>${points ? `<svg class="spark pal-${palOf(s.id)}" viewBox="0 0 80 20" role="img" aria-label="Son ${s.trend.length} taramada tur sayısı: ${s.trend.join(", ")}"><polyline points="${points}"/></svg>` : '<span class="muted">-</span>'}</td>
    <td>${fmtStamp(t.started_at)}<br><span class="muted">${fmtDuration(t.duration_ms)}, ${t.pages ?? 0} sayfa${t.not_modified ? `, ${t.not_modified} değişmemiş` : ""}</span></td>
    <td>${esc(next)}<br><span class="muted">her ${s.frequency_hours} saatte</span></td>
    <td><div class="row-actions">
      <button type="button" class="btn btn--secondary btn--small" data-act="run">${icon("play", "icon--sm")}Tara<span class="sr-only">: ${esc(s.name)}</span></button>
      ${sched.paused ? `<button type="button" class="btn btn--secondary btn--small" data-act="resume">${icon("refresh", "icon--sm")}Devam<span class="sr-only">: ${esc(s.name)}</span></button>`
                     : `<button type="button" class="btn btn--secondary btn--small" data-act="pause">${icon("pause", "icon--sm")}Duraklat<span class="sr-only">: ${esc(s.name)}</span></button>`}
      <button type="button" class="btn btn--ghost btn--small" data-act="${sched.enabled ? "disable" : "enable"}">${sched.enabled ? "Kapat" : "Aç"}<span class="sr-only">: ${esc(s.name)}</span></button>
    </div></td>
  </tr>`;
}

// Hata metnindeki uzun adresleri dosya adına indirger ("/Documents/BROSUR.pdf" yerine "BROSUR.pdf")
function shortErr(e) {
  return e.replace(/https?:\/\/\S+/g, (u) => {
    try { return decodeURIComponent(new URL(u).pathname.split("/").filter(Boolean).pop() || u); } catch { return u; }
  }).slice(0, 140);
}

async function onSourceAction(e) {
  const b = e.target.closest("[data-act]");
  if (!b) return;
  const id = b.closest("tr").dataset.id;
  const act = b.dataset.act;
  b.disabled = true;
  try {
    const body = act === "pause" ? JSON.stringify({ hours: 24 }) : undefined;
    await api(`/sources/${encodeURIComponent(id)}/${act}`, { method: "POST", body });
    announce({ run: "Tarama başlatıldı.", pause: "24 saat duraklatıldı.", resume: "Kaynak yeniden etkin.", enable: "Kaynak açıldı.", disable: "Kaynak kapatıldı." }[act]);
  } catch (err) {
    announce(`İşlem yapılamadı: ${err.message}`);
  }
  await refresh();
  $(`#sourcesTable tr[data-id="${CSS.escape(id)}"] [data-act]`)?.focus();
}

async function runAll() {
  try {
    await api("/run", { method: "POST" });
    announce("Tüm kaynaklar için tarama başlatıldı.");
  } catch (e) {
    announce(`Başlatılamadı: ${e.message}`);
  }
  refresh();
}

/* ---------------------------------------------------------------- çalıştırmalar */
async function loadRuns() {
  const runs = await api("/runs?limit=30");
  $("#runsTable").innerHTML = `<caption class="sr-only">Son tarama çalıştırmaları</caption>
    <thead><tr><th scope="col">No</th><th scope="col">Başlangıç</th><th scope="col">Tetikleyen</th><th scope="col">Durum</th>
      <th scope="col" class="num">Kaynak</th><th scope="col" class="num">Tur</th><th scope="col" class="num">Sorunlu</th><th scope="col"></th></tr></thead>
    <tbody>${runs.length ? runs.map((r) => `<tr><td>#${r.id}</td><td>${fmtStamp(r.started_at)}</td><td>${esc(r.trigger)}</td><td>${esc(r.status)}</td>
      <td class="num">${r.sources}</td><td class="num">${r.tours}</td><td class="num">${r.errors}</td>
      <td><button type="button" class="btn-link" data-run="${r.id}">Ayrıntı<span class="sr-only">: çalıştırma ${r.id}</span></button></td></tr>`).join("")
      : '<tr><td colspan="8" class="muted">Henüz çalıştırma yok.</td></tr>'}</tbody>`;
}

async function onRunClick(e) {
  const b = e.target.closest("[data-run]");
  if (!b) return;
  const run = await api(`/runs/${b.dataset.run}`);
  openDialog(`Çalıştırma #${run.id}`, `<p>${esc(run.status)}, ${fmtStamp(run.started_at)} başladı, ${fmtStamp(run.finished_at)} bitti.</p>
    <div class="table-scroll"><table class="data-table"><caption class="sr-only">Görevler</caption>
    <thead><tr><th scope="col">Kaynak</th><th scope="col">Durum</th><th scope="col" class="num">Tur</th><th scope="col" class="num">Yeni</th>
      <th scope="col" class="num">Fiyat değişimi</th><th scope="col" class="num">Kalkan</th><th scope="col" class="num">Karantina</th><th scope="col">Süre</th><th scope="col">Hatalar</th></tr></thead>
    <tbody>${run.tasks.map((t) => `<tr><th scope="row">${esc(t.source_id)}</th><td>${esc(STATUS_TEXT[t.status] || t.status)}</td><td class="num">${t.tours}</td>
      <td class="num">${t.new}</td><td class="num">${t.changed}</td><td class="num">${t.removed}</td><td class="num">${t.quarantined}</td>
      <td>${fmtDuration(t.duration_ms)}</td><td>${t.errors.length ? `<ul class="plain err-list">${t.errors.slice(0, 3).map((x) => `<li>${esc(x.slice(0, 160))}</li>`).join("")}</ul>` : ""}</td></tr>`).join("")}</tbody></table></div>`, b);
}

/* ---------------------------------------------------------------- kalite ve uyarılar */
async function loadQuality() {
  const rows = await api(`/quality?limit=300${severity ? `&severity=${encodeURIComponent(severity)}` : ""}`);
  $("#qualityTable").innerHTML = `<caption class="sr-only">Kalite sorunları</caption>
    <thead><tr><th scope="col">Zaman</th><th scope="col">Kaynak</th><th scope="col">Seviye</th><th scope="col">Kural</th><th scope="col">Açıklama</th><th scope="col">Tur</th></tr></thead>
    <tbody>${rows.length ? rows.map((q) => `<tr><td>${fmtStamp(q.created_at)}</td><td>${esc(q.source_id)}</td>
      <td><span class="pill pal-${q.severity === "hata" ? "rose" : "sun"}">${esc(q.severity)}</span></td><td><code>${esc(q.rule)}</code></td>
      <td>${esc(q.message)}</td><td>${q.tour_url ? `<a href="${esc(safeUrl(q.tour_url))}" target="_blank" rel="noopener nofollow">${esc((q.tour_title || "tur").slice(0, 60))}<span class="sr-only"> (yeni sekmede açılır)</span></a>` : esc(q.tour_title || "")}</td></tr>`).join("")
      : '<tr><td colspan="6" class="muted">Kayıtlı sorun yok.</td></tr>'}</tbody>`;
}

async function loadAlerts() {
  const rows = await api("/alerts");
  $("#alertList").innerHTML = rows.length ? rows.map((a) => `<li class="alert-item ${a.read ? "is-read" : ""}">
      <span class="pill pal-${a.kind === "engellendi" || a.kind === "duraklatildi" ? "rose" : "sun"}">${esc(a.kind.replace("_", " "))}</span>
      <span class="alert-item__msg">${esc(a.message)}</span><span class="muted">${fmtStamp(a.created_at)}</span>
      ${a.read ? "" : `<button type="button" class="btn-link" data-alert="${a.id}">Okundu<span class="sr-only">: ${esc(a.message)}</span></button>`}</li>`).join("")
    : '<li class="muted">Uyarı yok.</li>';
}

async function onAlertClick(e) {
  const b = e.target.closest("[data-alert]");
  if (!b) return;
  await api(`/alerts/${b.dataset.alert}/read`, { method: "POST" });
  announce("Uyarı okundu sayıldı.");
  refresh();
}

/* ---------------------------------------------------------------- URL dene */
async function loadPreviewOptions() {
  if ($("#pvSource").options.length > 1) return;
  const rows = await api("/sources");
  $("#pvSource").insertAdjacentHTML("beforeend", rows.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join(""));
}

async function onPreview(e) {
  e.preventDefault();
  const out = $("#previewResult");
  out.innerHTML = '<p class="muted">Sayfa getiriliyor ve inceleniyor.</p>';
  try {
    const r = await api("/preview", { method: "POST", body: JSON.stringify({ url: $("#pvUrl").value, source_id: $("#pvSource").value || null, all_umre: $("#pvAllUmre").checked }) });
    out.innerHTML = `<p><strong>${r.count} tur bulundu</strong> (yöntem: ${esc(r.method || "-")}).</p>
      ${r.count ? `<div class="table-scroll"><table class="data-table"><caption class="sr-only">Bulunan turlar</caption>
      <thead><tr><th scope="col">Başlık</th><th scope="col">Gidiş</th><th scope="col" class="num">Gün</th><th scope="col">Fiyatlar (USD)</th><th scope="col">Mekke oteli</th><th scope="col">Güven</th><th scope="col">Kalite</th></tr></thead>
      <tbody>${r.tours.map((t) => `<tr><th scope="row">${esc(t.title)}</th><td>${esc(t.start_date || "-")}</td><td class="num">${t.days ?? "-"}</td>
        <td>${Object.entries(t.prices_usd).map(([k, v]) => `${k === "0" ? "kişi başı" : k + "'li"}: ${Math.round(v)}`).join(", ")}</td>
        <td>${esc(t.mecca_hotel?.name || "-")}</td><td>%${Math.round(t.confidence * 100)}</td>
        <td>${t.issues.length ? t.issues.map((i) => `<span class="pill pal-${i.severity === "hata" ? "rose" : "sun"}">${esc(i.rule)}</span>`).join(" ") : '<span class="status status--ok">temiz</span>'}</td></tr>`).join("")}</tbody></table></div>`
      : '<p class="muted">Bu sayfada tur bulunamadı. Liste JavaScript ile yükleniyorsa kaynağa "render": "browser" eklemeyi deneyin.</p>'}`;
    announce(`${r.count} tur bulundu.`);
  } catch (err) {
    out.innerHTML = `<p class="notice notice--warn" role="alert">${esc(err.message)}</p>`;
  }
}

/* ---------------------------------------------------------------- diyalog */
function openDialog(title, html, opener) {
  const dlg = $("#dialog");
  dlg._opener = opener;
  $("#dialogTitle").textContent = title;
  $("#dialogBody").innerHTML = html;
  dlg.showModal();
  const h = $("#dialogTitle");
  h.setAttribute("tabindex", "-1");
  h.focus();
}

function closeDialog() {
  const dlg = $("#dialog");
  if (!dlg.open) return;
  dlg.close();
  if (dlg._opener && document.contains(dlg._opener)) dlg._opener.focus();
}
