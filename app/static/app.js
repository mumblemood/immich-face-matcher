"use strict";

const KEEP = 5;             // so viele Einträge werden vorgehalten
const REFILL_AT = 3;        // darunter wird nachgeladen
const SUGGESTIONS = 3;      // so viele Vorschläge werden gezeigt
const SEARCH_HITS = 6;      // so viele Suchtreffer werden gezeigt
const TAP_GUARD_MS = 300;   // so lange nach einem Wechsel des Eintrags wird kein Zuordnen angenommen
const RETRY_MS = 4000;      // Pause nach einem fehlgeschlagenen Nachladen
const BASE_FONT_PX = 17;

const $ = (id) => document.getElementById(id);
const el = {
  count: $("count"), hiddenCount: $("hidden-count"), undo: $("undo"), notice: $("notice"),
  loading: $("loading"), loadingText: $("loading-text"), loadingBar: $("loading-bar"), loadingHint: $("loading-hint"),
  work: $("work"), faces: $("faces"), faceLabel: $("face-label"),
  suggestions: $("suggestions"), noSuggestions: $("no-suggestions"),
  dock: $("dock"), searchForm: $("search-form"), search: $("search"), skip: $("skip"),
  done: $("done"), doneTitle: $("done-title"), doneText: $("done-text"),
  showSkipped: $("show-skipped"), showHidden: $("show-hidden"),
  openSettings: $("open-settings"), settings: $("settings"), settingsForm: $("settings-form"),
  settingsCancel: $("settings-cancel"),
  minPhotos: $("min-photos"), minDays: $("min-days"), minMonths: $("min-months"),
  includeSkipped: $("include-skipped"), includeIrrelevant: $("include-irrelevant"), language: $("language"),
  lightbox: $("lightbox"), lightboxImg: $("lightbox-img"),
};

const state = {
  queue: [],             // wartende Einträge, der erste wird angezeigt
  pending: new Map(),    // "art:id" -> Promise einer laufenden Speicherung
  seenSkipped: new Set(),// im Modus "Übersprungene zeigen" bereits durchgeblätterte
  exhausted: false,      // der Server hat nichts mehr geliefert
  loading: null,
  total: null,
  skipped: 0,
  hidden: 0,             // vom Relevanz-Filter ausgeblendet
  includeSkipped: false,
  includeIrrelevant: false,
  relevance: { min_photos: 0, min_days: 0, min_months: 0 },
  searchResults: null,   // Trefferliste der Suche, sonst null
  searchText: "",
  ready: false,
  generation: 0,         // steigt bei jedem Neuaufbau; veraltete Antworten werden verworfen
  guardUntil: 0,         // bis dahin werden Zuordnungen ignoriert (Schutz vor Doppeltipp)
  retryAt: 0,            // frühester Zeitpunkt für das nächste Nachladen nach einem Fehler
  first: null,           // nach "Zurück": dieser Eintrag soll vorn stehen
  undoing: false,
};

const key = (item) => `${item.kind}:${item.id}`;
/* Bricht das Skript unerwartet ab, soll die Seite das sagen statt leer zu bleiben. */
function reportCrash(detail) {
  const box = document.getElementById("notice");
  if (!box) return;
  box.textContent = `${i18n.t("err.crash")} (${detail})`;
  box.hidden = false;
}
window.addEventListener("error", (event) => reportCrash(event.message || "error"));
window.addEventListener("unhandledrejection", (event) => reportCrash(String((event.reason && event.reason.message) || event.reason)));

const t = (k, params) => i18n.t(k, params);
const number = (n) => i18n.number(n);

i18n.load();
i18n.apply();

/* Lädt ein Handy die Seite im Desktop-Modus, ist das Fenster rechnerisch viel breiter als
   der Bildschirm und alles würde winzig. Dann wächst die Grundschrift und mit ihr die Seite. */
function fitDesktopMode() {
  const touch = window.matchMedia("(pointer: coarse)").matches;
  const ratio = window.innerWidth / Math.max(1, window.screen.width);
  document.documentElement.style.fontSize = touch && ratio > 1.3 ? `${BASE_FONT_PX * ratio}px` : "";
}
fitDesktopMode();
window.addEventListener("resize", fitDesktopMode);

async function api(path, body, method) {
  let response;
  try {
    response = await fetch(path, body === undefined ? {} : {
      method: method || "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch (err) {
    throw new Error(t("err.offline"));
  }
  let data = null;
  try { data = await response.json(); } catch (err) { /* keine JSON-Antwort */ }
  if (!response.ok) throw new Error(errorText(data, response.status));
  return data;
}

/* Fehler kommen mit einem Code vom Server; der wird in die gewählte Sprache übersetzt. */
function errorText(data, status) {
  if (data && data.code && i18n.has(`err.${data.code}`)) return t(`err.${data.code}`, data.params || {});
  return (data && data.error) || t("err.http", { status });
}

function showNotice(text) {
  el.notice.textContent = text;
  el.notice.hidden = false;
  clearTimeout(showNotice.timer);
  showNotice.timer = setTimeout(() => { el.notice.hidden = true; }, 8000);
}

function image(src, alt) {
  const img = document.createElement("img");
  img.alt = alt;
  img.decoding = "async";
  img.addEventListener("error", () => {
    if (!img.parentElement) return;
    img.parentElement.classList.add("missing");
    img.parentElement.dataset.missing = t("face.missing");
  });
  img.src = src;
  return img;
}

const cropUrl = (faceId) => `/api/face/${encodeURIComponent(faceId)}/crop.jpg`;
const thumbUrl = (personId) => `/api/person/${encodeURIComponent(personId)}/thumb.jpg`;

function preload(item) {
  for (const s of item.samples) new Image().src = cropUrl(s.face_id);
  for (const p of item.suggestions.slice(0, SUGGESTIONS)) new Image().src = thumbUrl(p.person_id);
}

function refill() {
  if (state.loading || state.exhausted || state.queue.length >= REFILL_AT) return state.loading;
  if (performance.now() < state.retryAt) return null;
  const generation = state.generation;
  const first = state.first ? `&first=${encodeURIComponent(state.first)}` : "";
  state.first = null;
  const exclude = [...state.queue.map(key), ...state.pending.keys(), ...state.seenSkipped].join(",");
  const want = KEEP;
  const query = `/api/items?limit=${want}&include_skipped=${state.includeSkipped}`
    + `&include_irrelevant=${state.includeIrrelevant}&exclude=${encodeURIComponent(exclude)}${first}`;
  state.loading = api(query).then((items) => {
    if (generation !== state.generation) return;
    const known = new Set(state.queue.map(key));
    const fresh = items.filter((i) => !known.has(key(i)) && !state.pending.has(key(i)));
    fresh.forEach(preload);
    state.queue.push(...fresh);
    if (items.length < want) state.exhausted = true;
  }).catch((err) => {
    if (generation !== state.generation) return;
    showNotice(err.message);
    state.retryAt = performance.now() + RETRY_MS;      // nicht sofort wieder anfragen
    setTimeout(render, RETRY_MS + 50);
  }).finally(() => {
    state.loading = null;
    if (generation === state.generation) render();
  });
  return state.loading;
}

async function refreshStats() {
  try {
    const stats = await api("/api/stats");
    state.skipped = stats.skipped;
    state.hidden = stats.hidden;
    state.total = stats.total
      + (state.includeSkipped ? stats.skipped : 0)
      + (state.includeIrrelevant ? stats.hidden : 0)
      - state.pending.size;
    renderCount();
  } catch (err) { /* der Zähler ist nicht kritisch */ }
}

function renderCount() {
  el.count.textContent = state.total === null ? "…" : number(Math.max(0, state.total));
  const showHidden = state.hidden > 0 && !state.includeIrrelevant;
  el.hiddenCount.hidden = !showHidden;
  if (showHidden) el.hiddenCount.textContent = t("count.hidden", { n: number(state.hidden) });
}

function row(label, onPick, { thumb = null, percent, index, plus = false } = {}) {
  const li = document.createElement("li");
  const button = document.createElement("button");
  button.type = "button";
  button.className = "person";
  if (percent !== undefined) button.style.setProperty("--fill", `${percent}%`);

  const picture = document.createElement("span");
  picture.className = plus ? "thumb plus" : "thumb";
  if (plus) picture.textContent = "+";
  else picture.append(image(thumb, ""));
  const name = document.createElement("span");
  name.className = "name";
  name.textContent = label;
  button.append(picture, name);

  if (percent !== undefined) {
    const pct = document.createElement("span");
    pct.className = "percent";
    pct.textContent = `${percent} %`;
    button.append(pct);
  }
  if (index !== undefined) {
    const hint = document.createElement("span");
    hint.className = "key";
    hint.textContent = String(index + 1);
    hint.setAttribute("aria-hidden", "true");
    button.append(hint);
  }
  button.addEventListener("click", onPick);
  li.append(button);
  return li;
}

/* Was gerade zur Auswahl steht: Vorschläge, oder Suchtreffer plus "neu anlegen". */
function choices() {
  const item = state.queue[0];
  if (!item) return [];
  if (state.searchResults === null) {
    return item.suggestions.slice(0, SUGGESTIONS).map((s, index) => ({
      label: s.name, thumb: thumbUrl(s.person_id), percent: s.percent, index,
      pick: () => assign(s.person_id),
    }));
  }
  const text = state.searchText;
  const hits = state.searchResults.slice(0, SEARCH_HITS).map((p) => ({
    label: p.name, thumb: thumbUrl(p.id), pick: () => assign(p.id, true),
  }));
  const exact = state.searchResults.some((p) => p.name.trim().toLowerCase() === text.toLowerCase());
  if (text && !exact) {
    hits.push({ label: t("search.create", { name: text }), plus: true, pick: () => createPerson(text) });
  }
  return hits;
}

function renderPeople() {
  const list = choices();
  el.suggestions.replaceChildren(...list.map((c) => row(c.label, c.pick, c)));
  el.suggestions.scrollTop = 0;
  el.noSuggestions.hidden = list.length > 0;
}

/* Ladeanzeige. status: Antwort von /api/status beim ersten Einlesen, oder null beim Nachladen. */
function showLoading(status) {
  el.loading.hidden = false;
  el.work.hidden = true;
  el.dock.hidden = true;
  el.done.hidden = true;
  const progress = status && status.phase === "people" && status.total > 0;
  el.loadingText.textContent = !status ? t("load.items")
    : progress ? t("load.peopleProgress", { done: number(status.done), total: number(status.total) })
    : t(i18n.has(`load.${status.phase}`) ? `load.${status.phase}` : "load.waiting");
  el.loadingBar.hidden = !progress;
  if (progress) el.loadingBar.value = Math.round(100 * status.done / status.total);
  el.loadingHint.hidden = !status;
}

let shownKey = null;
let searchTimer = null;
let searchRun = 0;

function render() {
  if (!state.ready) return;
  const item = state.queue[0];
  if (!item) {
    shownKey = null;
    const busy = state.loading !== null || !state.exhausted;
    if (busy) showLoading(null);
    else el.loading.hidden = true;
    el.work.hidden = true;
    el.dock.hidden = true;
    el.done.hidden = busy;
    if (!busy) {
      const skipped = state.includeSkipped ? 0 : state.skipped;
      const hidden = state.includeIrrelevant ? 0 : state.hidden;
      el.doneTitle.textContent = t(skipped || hidden ? "done.almost" : "done.all");
      el.doneText.textContent = t(skipped || hidden ? "done.rest" : "done.none");
      el.showSkipped.hidden = !skipped;
      el.showSkipped.textContent = t(skipped === 1 ? "done.skipped.one" : "done.skipped.many", { n: number(skipped) });
      el.showHidden.hidden = !hidden;
      el.showHidden.textContent = t(hidden === 1 ? "done.hidden.one" : "done.hidden.many", { n: number(hidden) });
    }
    refill();
    return;
  }
  el.done.hidden = true;
  el.loading.hidden = true;
  el.work.hidden = false;
  el.dock.hidden = false;

  if (shownKey !== key(item)) {
    shownKey = key(item);
    // Der Eintrag unter dem Finger hat gewechselt: kurz keine Zuordnung annehmen,
    // damit ein Doppeltipp nicht das nächste Gesicht trifft.
    state.guardUntil = performance.now() + TAP_GUARD_MS;
    const isGroup = item.kind === "group";
    el.faces.className = "faces " + (item.samples.length > 1 ? "row" : "single");
    el.faces.replaceChildren(...item.samples.map((sample) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "face";
      button.title = t("face.title");
      button.append(image(cropUrl(sample.face_id), t("face.alt")));
      button.addEventListener("click", () => openLightbox(sample.face_id));
      return button;
    }));
    el.faces.scrollLeft = 0;
    void el.faces.offsetWidth;          // Animation neu starten
    el.faces.classList.add("enter");
    el.faceLabel.textContent = isGroup
      ? t(item.face_count === 1 ? "group.one" : "group.many", { n: number(item.face_count) })
      : t("face.single");
    resetSearch();
  }
  renderPeople();
  refill();
}

function resetSearch() {
  clearTimeout(searchTimer);
  searchRun += 1;                 // noch laufende Suchanfragen gehören zum alten Eintrag
  el.search.value = "";
  state.searchResults = null;
  state.searchText = "";
}

/* Eintrag sofort weiterschalten und im Hintergrund speichern. */
function submit(item, path, body) {
  const k = key(item);
  state.queue.shift();
  if (state.total !== null) state.total -= 1;
  renderCount();
  render();

  const generation = state.generation;
  const saving = api(path, body).then(() => true, (err) => {
    showNotice(t("notice.notSaved", { message: err.message }));
    if (generation === state.generation && !state.queue.some((i) => key(i) === k)) state.queue.unshift(item);
    if (state.total !== null) state.total += 1;
    return false;
  }).finally(() => {
    state.pending.delete(k);
    renderCount();
    render();
  });
  state.pending.set(k, saving);
  return saving;
}

const guarded = () => performance.now() < state.guardUntil;

/* fromSearch: die Wahl kam aus der Suche; dann schließt sich die Tastatur wieder. */
function assign(personId, fromSearch = false) {
  const item = state.queue[0];
  if (!item || guarded()) return;
  if (fromSearch) el.search.blur();
  submit(item, "/api/assign", { kind: item.kind, id: item.id, person_id: personId });
}

function createPerson(name) {
  const item = state.queue[0];
  if (!item || guarded() || !name.trim()) return;
  el.search.blur();
  submit(item, "/api/new-person", { kind: item.kind, id: item.id, name: name.trim() });
}

function skip() {
  const item = state.queue[0];
  if (!item) return;
  if (state.includeSkipped) state.seenSkipped.add(key(item));
  submit(item, "/api/skip", { kind: item.kind, id: item.id }).then((ok) => {
    if (ok && !state.includeSkipped) state.skipped += 1;
  });
}

async function rebuild(first = null) {
  state.generation += 1;
  state.first = first;
  state.retryAt = 0;
  state.queue = [];
  state.exhausted = false;
  state.loading = null;
  state.seenSkipped.clear();
  shownKey = null;
  render();
  await refreshStats();
}

async function undo() {
  if (state.undoing) return;
  state.undoing = true;
  el.undo.disabled = true;
  try {
    await Promise.all([...state.pending.values()]);
    const result = await api("/api/undo", {});
    if (!result.undone) {
      showNotice(t("notice.nothingToUndo"));
      return;
    }
    await rebuild(result.reopened ? `${result.reopened.kind}:${result.reopened.id}` : null);
  } catch (err) {
    showNotice(t("notice.undoFailed", { message: err.message }));
  } finally {
    state.undoing = false;
    el.undo.disabled = false;
  }
}

function onSearch() {
  clearTimeout(searchTimer);
  const q = el.search.value.trim();
  const run = ++searchRun;
  if (!q) {
    state.searchResults = null;
    state.searchText = "";
    renderPeople();
    return;
  }
  searchTimer = setTimeout(async () => {
    try {
      const people = await api(`/api/people?q=${encodeURIComponent(q)}`);
      if (run !== searchRun) return;
      state.searchResults = people;
      state.searchText = q;
      renderPeople();
    } catch (err) {
      showNotice(err.message);
    }
  }, 150);
}

function openLightbox(faceId) {
  el.lightboxImg.src = `/api/face/${encodeURIComponent(faceId)}/photo.jpg?t=${Date.now()}`;
  el.lightbox.hidden = false;
}
function closeLightbox() {
  el.lightbox.hidden = true;
  el.lightboxImg.removeAttribute("src");
}

/* --- Einstellungen --- */

function openSettings() {
  el.minPhotos.value = state.relevance.min_photos;
  el.minDays.value = state.relevance.min_days;
  el.minMonths.value = state.relevance.min_months;
  el.includeSkipped.checked = state.includeSkipped;
  el.includeIrrelevant.checked = state.includeIrrelevant;
  el.language.replaceChildren(...[["auto", t("settings.languageAuto")], ...Object.entries(LANGUAGE_NAMES)]
    .map(([value, label]) => new Option(label, value, false, value === i18n.choice)));
  el.settings.showModal();
}

async function saveSettings(event) {
  event.preventDefault();
  const wanted = {
    min_photos: Number(el.minPhotos.value),
    min_days: Number(el.minDays.value),
    min_months: Number(el.minMonths.value),
  };
  try {
    state.relevance = await api("/api/settings", wanted, "PUT");
  } catch (err) {
    showNotice(t("notice.settingsFailed", { message: err.message }));
    el.settings.close();
    return;
  }
  state.includeSkipped = el.includeSkipped.checked;
  state.includeIrrelevant = el.includeIrrelevant.checked;
  if (el.language.value !== i18n.choice) {
    i18n.set(el.language.value);
    i18n.apply();
  }
  el.settings.close();
  await rebuild();
}

el.undo.addEventListener("click", undo);
el.skip.addEventListener("click", skip);
el.search.addEventListener("input", onSearch);
el.lightbox.addEventListener("click", closeLightbox);
el.openSettings.addEventListener("click", openSettings);
el.settingsCancel.addEventListener("click", () => el.settings.close());
el.settingsForm.addEventListener("submit", saveSettings);
el.searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  // Enter wählt die erste Zeile, aber nur, wenn die Liste schon zum eingetippten Text gehört
  if (state.searchResults === null || state.searchText !== el.search.value.trim()) return;
  const first = choices()[0];
  if (first) first.pick();
});
el.showSkipped.addEventListener("click", () => {
  state.includeSkipped = true;
  rebuild();
});
el.showHidden.addEventListener("click", () => {
  state.includeIrrelevant = true;
  rebuild();
});

document.addEventListener("keydown", (event) => {
  if (el.settings.open) return;
  if (event.key === "Escape") {
    if (!el.lightbox.hidden) closeLightbox();
    else if (document.activeElement === el.search) {
      resetSearch();
      el.search.blur();
      renderPeople();
    }
    return;
  }
  const tag = document.activeElement && document.activeElement.tagName;
  if (event.repeat) {                       // gehaltene Taste: nie mehrfach zuordnen oder zurücknehmen
    if (tag !== "INPUT") event.preventDefault();
    return;
  }
  if (tag === "INPUT" || event.ctrlKey || event.metaKey || event.altKey || !el.lightbox.hidden) return;
  if (event.key >= "1" && event.key <= String(SUGGESTIONS) && state.searchResults === null) {
    const chosen = choices()[Number(event.key) - 1];
    if (chosen && state.queue[0]) {
      event.preventDefault();
      chosen.pick();
    }
  } else if (event.key === " ") {
    event.preventDefault();
    if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
    skip();
  } else if (event.key === "z" || event.key === "Z") {
    event.preventDefault();
    undo();
  }
});

async function start() {
  try {
    const health = await api("/api/health");
    if (!health.ok) throw new Error(errorText(health, 503));
    state.relevance = await api("/api/settings");
  } catch (err) {
    el.notice.textContent = t("notice.retrying", { message: err.message });
    el.notice.hidden = false;
    el.undo.hidden = true;
    el.openSettings.hidden = true;
    setTimeout(start, 6000);
    return;
  }
  el.notice.hidden = true;
  el.undo.hidden = false;
  el.openSettings.hidden = false;
  await waitUntilLoaded();
  state.ready = true;
  render();
  refreshStats();
}

/* Nach einem Neustart liest der Server erst alles aus Immich ein. Solange zeigt die Seite, was geschieht. */
async function waitUntilLoaded() {
  for (;;) {
    let status = null;
    try { status = await api("/api/status"); } catch (err) { /* gleich noch einmal */ }
    if (status && status.ready) return;
    showLoading(status || { phase: "waiting" });
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
}

start();
