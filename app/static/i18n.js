"use strict";

/* Texte der Oberfläche. Eine weitere Sprache: hier einen Block mit denselben Schlüsseln
   ergänzen und unten in LANGUAGE_NAMES eintragen. Platzhalter stehen in {geschweiften Klammern}. */
const TRANSLATIONS = {
  de: {
    "count.open": "offen",
    "count.hidden": "{n} ausgeblendet",
    "settings.open": "Einstellungen",
    "undo.label": "↶ Zurück",
    "undo.title": "Letzte Zuordnung zurücknehmen (Z)",
    "suggestions.label": "Vorschläge",
    "suggestions.none": "Keine passende Person gefunden. Tipp unten einen Namen ein, um zu suchen oder eine neue Person anzulegen.",
    "search.placeholder": "Suchen oder neu",
    "search.label": "Name suchen oder neu anlegen",
    "search.create": "„{name}“ neu anlegen",
    "skip.label": "Überspringen",
    "skip.title": "Überspringen (Leertaste)",
    "face.alt": "Gesicht",
    "face.title": "Ganzes Foto zeigen",
    "face.missing": "Bild fehlt",
    "face.single": "Einzelnes Gesicht",
    "group.one": "Gruppe mit 1 Gesicht",
    "group.many": "Gruppe mit {n} Gesichtern",
    "done.all": "Alles erledigt",
    "done.almost": "Fast fertig",
    "done.none": "Es gibt keine offenen Gesichter mehr.",
    "done.rest": "Alles andere ist zugeordnet.",
    "done.skipped.one": "1 übersprungenen Eintrag ansehen",
    "done.skipped.many": "{n} übersprungene Einträge ansehen",
    "done.hidden.one": "1 ausgeblendeten Eintrag ansehen",
    "done.hidden.many": "{n} ausgeblendete Einträge ansehen",
    "relevance.title": "Welche Einträge sind relevant?",
    "relevance.hint": "Alle Bedingungen müssen erfüllt sein. 0 schaltet eine Bedingung ab. Was nicht relevant ist, wird nur ausgeblendet.",
    "relevance.photos": "Mindestens so viele Fotos",
    "relevance.days": "An mindestens so vielen verschiedenen Tagen",
    "relevance.months": "Mindestens so viele Monate zwischen ältestem und neuestem Foto",
    "relevance.showHidden": "Ausgeblendete trotzdem zeigen",
    "settings.showSkipped": "Übersprungene zeigen",
    "settings.language": "Sprache",
    "settings.languageAuto": "Automatisch (Browser)",
    "settings.keys": "Tasten: 1–3 zuordnen · Leertaste überspringen · Z zurück",
    "settings.cancel": "Abbrechen",
    "settings.save": "Speichern",
    "lightbox.alt": "Ganzes Foto mit markiertem Gesicht",
    "lightbox.hint": "Tippen zum Schließen",
    "notice.notSaved": "Nicht gespeichert: {message}",
    "notice.nothingToUndo": "Nichts zum Zurücknehmen.",
    "notice.undoFailed": "Zurücknehmen fehlgeschlagen: {message}",
    "notice.settingsFailed": "Einstellungen nicht gespeichert: {message}",
    "notice.retrying": "{message} Die Seite versucht es gleich noch einmal.",
    "load.waiting": "Verbindung zu Immich wird aufgebaut …",
    "load.groups": "Offene Gruppen werden gezählt …",
    "load.faces": "Einzelne Gesichter werden gesucht …",
    "load.people": "Bekannte Personen werden eingelesen …",
    "load.peopleProgress": "Bekannte Personen werden eingelesen: {done} von {total} Gesichtern",
    "load.error": "Das Einlesen ist fehlgeschlagen. Ein neuer Versuch läuft gleich.",
    "load.items": "Die nächsten Gesichter werden geladen …",
    "load.hint": "Nach einem Neustart liest Face Matcher einmal alles aus Immich ein. Das kann ein paar Minuten dauern; danach geht es ohne Wartezeit.",
    "err.loading": "Die Daten werden noch aus Immich geladen.",
    "err.crash": "Die Seite ist auf einen Fehler gestoßen. Bitte neu laden.",
    "err.offline": "Keine Verbindung zum Face Matcher.",
    "err.http": "Fehler {status}",
    "err.save_failed": "Immich ist nicht erreichbar oder hat die Änderung abgelehnt.",
    "err.db_busy": "Die Immich-Datenbank antwortet gerade nicht.",
    "err.invalid_request": "Ungültige Anfrage.",
    "err.name_missing": "Name fehlt.",
    "err.image_missing": "Bild fehlt.",
    "err.config_missing": "Die Umgebungsvariable {name} fehlt.",
    "err.config_invalid": "Die Umgebungsvariable {name} hat einen ungültigen Wert.",
    "err.immich_key_rejected": "Immich lehnt den API-Schlüssel ab. Bitte IMMICH_API_KEY prüfen.",
    "err.immich_unreachable": "Immich ist nicht erreichbar. Bitte IMMICH_URL prüfen.",
    "err.db_unreachable": "Die Immich-Datenbank ist nicht erreichbar. Bitte DB_HOST, DB_PORT, DB_NAME, DB_USER und DB_PASSWORD prüfen.",
    "err.db_missing_table": "Die Immich-Datenbank hat eine unbekannte Form: Tabelle {table} fehlt.",
    "err.db_missing_column": "Die Immich-Datenbank hat eine unbekannte Form: Spalte {column} fehlt in Tabelle {table}.",
    "err.data_dir_not_writable": "Der Datenordner {path} ist nicht beschreibbar.",
  },
  en: {
    "count.open": "open",
    "count.hidden": "{n} hidden",
    "settings.open": "Settings",
    "undo.label": "↶ Undo",
    "undo.title": "Undo the last assignment (Z)",
    "suggestions.label": "Suggestions",
    "suggestions.none": "No matching person found. Type a name below to search or to add a new person.",
    "search.placeholder": "Search or add new",
    "search.label": "Search for a name or add a new person",
    "search.create": "Add “{name}” as a new person",
    "skip.label": "Skip",
    "skip.title": "Skip (Space)",
    "face.alt": "Face",
    "face.title": "Show the whole photo",
    "face.missing": "Image missing",
    "face.single": "Single face",
    "group.one": "Group with 1 face",
    "group.many": "Group with {n} faces",
    "done.all": "All done",
    "done.almost": "Almost done",
    "done.none": "There are no open faces left.",
    "done.rest": "Everything else is assigned.",
    "done.skipped.one": "Show 1 skipped entry",
    "done.skipped.many": "Show {n} skipped entries",
    "done.hidden.one": "Show 1 hidden entry",
    "done.hidden.many": "Show {n} hidden entries",
    "relevance.title": "Which entries are relevant?",
    "relevance.hint": "All conditions must be met. 0 turns a condition off. Entries that are not relevant are only hidden.",
    "relevance.photos": "At least this many photos",
    "relevance.days": "On at least this many different days",
    "relevance.months": "At least this many months between the oldest and the newest photo",
    "relevance.showHidden": "Show hidden entries anyway",
    "settings.showSkipped": "Show skipped entries",
    "settings.language": "Language",
    "settings.languageAuto": "Automatic (browser)",
    "settings.keys": "Keys: 1–3 assign · Space skip · Z undo",
    "settings.cancel": "Cancel",
    "settings.save": "Save",
    "lightbox.alt": "Whole photo with the face marked",
    "lightbox.hint": "Tap to close",
    "notice.notSaved": "Not saved: {message}",
    "notice.nothingToUndo": "Nothing to undo.",
    "notice.undoFailed": "Undo failed: {message}",
    "notice.settingsFailed": "Settings not saved: {message}",
    "notice.retrying": "{message} The page will try again shortly.",
    "load.waiting": "Connecting to Immich …",
    "load.groups": "Counting open groups …",
    "load.faces": "Looking for single faces …",
    "load.people": "Reading known people …",
    "load.peopleProgress": "Reading known people: {done} of {total} faces",
    "load.error": "Reading the data failed. Another attempt follows shortly.",
    "load.items": "Loading the next faces …",
    "load.hint": "After a restart, Face Matcher reads everything from Immich once. This can take a few minutes; after that there is no waiting.",
    "err.loading": "The data is still being loaded from Immich.",
    "err.crash": "The page ran into an error. Please reload.",
    "err.offline": "No connection to Face Matcher.",
    "err.http": "Error {status}",
    "err.save_failed": "Immich cannot be reached or rejected the change.",
    "err.db_busy": "The Immich database is not responding right now.",
    "err.invalid_request": "Invalid request.",
    "err.name_missing": "Name is missing.",
    "err.image_missing": "Image missing.",
    "err.config_missing": "The environment variable {name} is missing.",
    "err.config_invalid": "The environment variable {name} has an invalid value.",
    "err.immich_key_rejected": "Immich rejects the API key. Check IMMICH_API_KEY.",
    "err.immich_unreachable": "Immich cannot be reached. Check IMMICH_URL.",
    "err.db_unreachable": "The Immich database cannot be reached. Check DB_HOST, DB_PORT, DB_NAME, DB_USER and DB_PASSWORD.",
    "err.db_missing_table": "The Immich database has an unknown layout: table {table} is missing.",
    "err.db_missing_column": "The Immich database has an unknown layout: column {column} is missing in table {table}.",
    "err.data_dir_not_writable": "The data folder {path} is not writable.",
  },
};

const LANGUAGE_NAMES = { de: "Deutsch", en: "English" };
const FALLBACK_LANGUAGE = "en";
const LANGUAGE_STORAGE_KEY = "face-matcher-language";

const i18n = {
  choice: "auto",     // "auto" oder ein Sprachkürzel
  language: FALLBACK_LANGUAGE,

  /* Die Sprachwahl gilt pro Gerät. Ist der Speicher des Browsers gesperrt, bleibt es bei "auto". */
  load() {
    let saved = null;
    try { saved = window.localStorage.getItem(LANGUAGE_STORAGE_KEY); } catch (err) { /* kein Speicher */ }
    this.set(saved && (saved === "auto" || TRANSLATIONS[saved]) ? saved : "auto", false);
  },

  set(choice, remember = true) {
    this.choice = choice;
    this.language = choice === "auto" ? this.detect() : choice;
    document.documentElement.lang = this.language;
    if (remember) {
      try { window.localStorage.setItem(LANGUAGE_STORAGE_KEY, choice); } catch (err) { /* kein Speicher */ }
    }
  },

  detect() {
    for (const tag of navigator.languages || [navigator.language || ""]) {
      const short = String(tag).toLowerCase().split("-")[0];
      if (TRANSLATIONS[short]) return short;
    }
    return FALLBACK_LANGUAGE;
  },

  has(key) {
    return key in TRANSLATIONS[this.language] || key in TRANSLATIONS[FALLBACK_LANGUAGE];
  },

  t(key, params = {}) {
    const text = TRANSLATIONS[this.language][key] ?? TRANSLATIONS[FALLBACK_LANGUAGE][key] ?? key;
    return text.replace(/\{(\w+)\}/g, (match, name) => (name in params ? String(params[name]) : match));
  },

  number(n) {
    return n.toLocaleString(this.language);
  },

  /* Feste Texte im HTML: data-i18n (Inhalt) und data-i18n-<attribut> (z. B. title, placeholder). */
  apply(root = document) {
    for (const node of root.querySelectorAll("[data-i18n]")) node.textContent = this.t(node.dataset.i18n);
    for (const attr of ["title", "placeholder", "aria-label", "alt"]) {
      for (const node of root.querySelectorAll(`[data-i18n-${attr}]`)) {
        node.setAttribute(attr, this.t(node.getAttribute(`data-i18n-${attr}`)));
      }
    }
  },
};
