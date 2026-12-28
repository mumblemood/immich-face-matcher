"use strict";

const KEEP = 5;        // so viele Einträge werden vorgehalten
const REFILL_AT = 3;   // darunter wird nachgeladen
const TAP_GUARD_MS = 300;   // so lange nach einem Wechsel des Eintrags wird kein Zuordnen angenommen
const RETRY_MS = 4000;      // Pause nach einem fehlgeschlagenen Nachladen

const $ = (id) => document.getElementById(id);
const el = {
  count: $("count"), countLabel: $("count-label"), undo: $("undo"), notice: $("notice"),
  work: $("work"), faces: $("faces"), faceLabel: $("face-label"),
  suggestions: $("suggestions"), noSuggestions: $("no-suggestions"),
  search: $("search"), newForm: $("new-form"), newName: $("new-name"),
  newButton: $("new"), skip: $("skip"),
  done: $("done"), doneTitle: $("done-title"), doneText: $("done-text"), showSkipped: $("show-skipped"),
  includeSkipped: $("include-skipped"),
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
  includeSkipped: false,
  searchResults: null,   // Trefferliste der Suche, sonst null
  ready: false,
  generation: 0,         // steigt bei jedem Neuaufbau; veraltete Antworten werden verworfen
  guardUntil: 0,         // bis dahin werden Zuordnungen ignoriert (Schutz vor Doppeltipp)
  retryAt: 0,            // frühester Zeitpunkt für das nächste Nachladen nach einem Fehler
  first: null,           // nach "Zurück": dieser Eintrag soll vorn stehen
  undoing: false,
};

const key = (item) => `${item.kind}:${item.id}`;

async function api(path, body) {
  let response;
  try {
    response = await fetch(path, body === undefined ? {} : {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch (err) {
    throw new Error("Keine Verbindung zum Face Matcher.");
  }
  let data = null;
  try { data = await response.json(); } catch (err) { /* keine JSON-Antwort */ }
  if (!response.ok) throw new Error((data && data.error) || `Fehler ${response.status}`);
  return data;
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
  img.addEventListener("error", () => img.parentElement && img.parentElement.classList.add("missing"));
  img.src = src;
  return img;
}

const cropUrl = (faceId) => `/api/face/${encodeURIComponent(faceId)}/crop.jpg`;
const thumbUrl = (personId) => `/api/person/${encodeURIComponent(personId)}/thumb.jpg`;

function preload(item) {
  for (const s of item.samples) new Image().src = cropUrl(s.face_id);
  for (const p of item.suggestions) new Image().src = thumbUrl(p.person_id);
}

function refill() {
  if (state.loading || state.exhausted || state.queue.length >= REFILL_AT) return state.loading;
  if (performance.now() < state.retryAt) return null;
  const generation = state.generation;
  const first = state.first ? `&first=${encodeURIComponent(state.first)}` : "";
  state.first = null;
  const exclude = [...state.queue.map(key), ...state.pending.keys(), ...state.seenSkipped].join(",");
  const want = KEEP;
  const query = `/api/items?limit=${want}&include_skipped=${state.includeSkipped}&exclude=${encodeURIComponent(exclude)}${first}`;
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
    state.total = stats.total + (state.includeSkipped ? stats.skipped : 0) - state.pending.size;
    state.skipped = stats.skipped;
    renderCount();
  } catch (err) { /* der Zähler ist nicht kritisch */ }
}

function renderCount() {
  el.count.textContent = state.total === null ? "…" : Math.max(0, state.total).toLocaleString("de-DE");
  el.countLabel.textContent = "noch offen";
}

function personRow(person, index, percent) {
  const li = document.createElement("li");
  const button = document.createElement("button");
  button.type = "button";
  button.className = "person";
  if (percent !== undefined) button.style.setProperty("--fill", `${percent}%`);

  const thumb = document.createElement("span");
  thumb.className = "thumb";
  thumb.append(image(thumbUrl(person.id), ""));
  const name = document.createElement("span");
  name.className = "name";
  name.textContent = person.name;
  button.append(thumb, name);

  if (percent !== undefined) {
    const pct = document.createElement("span");
    pct.className = "percent";
    pct.textContent = `${percent} %`;
    button.append(pct);
  }
  if (index < 5) {
    const hint = document.createElement("span");
    hint.className = "key";
    hint.textContent = String(index + 1);
    hint.setAttribute("aria-hidden", "true");
    button.append(hint);
  }
  button.addEventListener("click", () => assign(person.id));
  li.append(button);
  return li;
}

function currentPeople() {
  if (state.searchResults) return state.searchResults.map((p) => ({ person: p }));
  const item = state.queue[0];
  return item ? item.suggestions.map((s) => ({ person: { id: s.person_id, name: s.name }, percent: s.percent })) : [];
}

function renderPeople() {
  const people = currentPeople();
  el.suggestions.replaceChildren(...people.map((p, i) => personRow(p.person, i, p.percent)));
  el.noSuggestions.hidden = people.length > 0;
  el.noSuggestions.textContent = state.searchResults
    ? "Keine Person mit diesem Namen. Mit „Neue Person“ kannst du sie anlegen."
    : "Keine passende Person gefunden. Such nach einem Namen oder leg eine neue Person an.";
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
    el.work.hidden = true;
    el.done.hidden = busy;
    if (!busy) {
      const n = state.skipped;
      const waiting = !state.includeSkipped && n > 0;
      el.doneTitle.textContent = waiting ? "Fast fertig" : "Alles erledigt";
      el.doneText.textContent = waiting
        ? "Alles andere ist zugeordnet."
        : "Es gibt keine offenen Gesichter mehr.";
      el.showSkipped.hidden = !waiting;
      el.showSkipped.textContent = n === 1 ? "1 übersprungenen Eintrag ansehen" : `${n} übersprungene Einträge ansehen`;
    }
    refill();
    return;
  }
  el.done.hidden = true;
  el.work.hidden = false;

  if (shownKey !== key(item)) {
    shownKey = key(item);
    // Der Eintrag unter dem Finger hat gewechselt: kurz keine Zuordnung annehmen,
    // damit ein Doppeltipp nicht das nächste Gesicht trifft.
    state.guardUntil = performance.now() + TAP_GUARD_MS;
    const isGroup = item.kind === "group";
    el.faces.className = "faces " + (isGroup && item.samples.length > 1
      ? "group" + (item.samples.length <= 2 ? " few" : "") : "single");
    el.faces.replaceChildren(...item.samples.map((sample) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "face";
      button.title = "Ganzes Foto zeigen";
      button.append(image(cropUrl(sample.face_id), "Gesicht"));
      button.addEventListener("click", () => openLightbox(sample.face_id));
      return button;
    }));
    void el.faces.offsetWidth;          // Animation neu starten
    el.faces.classList.add("enter");
    el.faceLabel.textContent = isGroup
      ? (item.face_count === 1 ? "Gruppe mit 1 Gesicht" : `Gruppe mit ${item.face_count.toLocaleString("de-DE")} Gesichtern`)
      : "Einzelnes Gesicht";
    resetInputs();
  }
  renderPeople();
  refill();
}

function resetInputs() {
  clearTimeout(searchTimer);
  searchRun += 1;                 // noch laufende Suchanfragen gehören zum alten Eintrag
  el.search.value = "";
  state.searchResults = null;
  el.newForm.hidden = true;
  el.newName.value = "";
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
    showNotice(`Nicht gespeichert: ${err.message}`);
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

function assign(personId) {
  const item = state.queue[0];
  if (item && !guarded()) submit(item, "/api/assign", { kind: item.kind, id: item.id, person_id: personId });
}

function createPerson(name) {
  const item = state.queue[0];
  if (item) submit(item, "/api/new-person", { kind: item.kind, id: item.id, name });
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
      showNotice("Nichts zum Zurücknehmen.");
      return;
    }
    await rebuild(result.reopened ? `${result.reopened.kind}:${result.reopened.id}` : null);
  } catch (err) {
    showNotice(`Zurücknehmen fehlgeschlagen: ${err.message}`);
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
    renderPeople();
    return;
  }
  searchTimer = setTimeout(async () => {
    try {
      const people = await api(`/api/people?q=${encodeURIComponent(q)}`);
      if (run !== searchRun) return;
      state.searchResults = people;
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

el.undo.addEventListener("click", undo);
el.skip.addEventListener("click", skip);
el.search.addEventListener("input", onSearch);
el.lightbox.addEventListener("click", closeLightbox);
el.newButton.addEventListener("click", () => {
  el.newForm.hidden = !el.newForm.hidden;
  if (!el.newForm.hidden) {
    if (!el.newName.value) el.newName.value = el.search.value.trim();
    el.newName.focus();
  }
});
el.newForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const name = el.newName.value.trim();
  if (name) createPerson(name);
});
el.includeSkipped.addEventListener("change", () => {
  state.includeSkipped = el.includeSkipped.checked;
  rebuild();
});
el.showSkipped.addEventListener("click", () => {
  el.includeSkipped.checked = true;
  state.includeSkipped = true;
  rebuild();
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    if (!el.lightbox.hidden) closeLightbox();
    else if (document.activeElement === el.search || document.activeElement === el.newName) {
      resetInputs();
      document.activeElement.blur();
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
  if (event.key >= "1" && event.key <= "5") {
    const people = currentPeople();
    const chosen = people[Number(event.key) - 1];
    if (chosen && state.queue[0]) {
      event.preventDefault();
      assign(chosen.person.id);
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
    if (!health.ok) throw new Error(health.error);
  } catch (err) {
    el.notice.textContent = `${err.message} Die Seite versucht es gleich noch einmal.`;
    el.notice.hidden = false;
    el.undo.hidden = true;
    setTimeout(start, 6000);
    return;
  }
  el.notice.hidden = true;
  el.undo.hidden = false;
  state.ready = true;
  render();
  refreshStats();
}

start();
