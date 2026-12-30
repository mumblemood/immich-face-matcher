# Immich Face Matcher – Konzept

Stand: 28.12.2026 · Status: Entwurf zur Freigabe

## Wozu

Nach dem großen Google-Fotos-Import liegen in Immich sehr viele Gesichter, die
keiner benannten Person zugeordnet sind. In Immich selbst ist das Zuordnen
mühsam (Foto öffnen, Gesicht wählen, Person suchen). Dieses Tool macht daraus
ein Fließband: Gesicht sehen, passende Person antippen, nächstes Gesicht.

## Ziele

- Offene Gesichter so schnell wie möglich abarbeiten, am Handy und am Laptop.
- Zu jedem offenen Eintrag die wahrscheinlichsten benannten Personen anbieten.
- Ein Tipp ordnet zu, das nächste Gesicht erscheint ohne Wartezeit.
- Läuft als ein zusätzlicher Container auf der NAS neben Immich.

## Was „offen“ heißt (Variante B, von Will gewählt)

1. **Gruppen ohne Namen**: Personen, die Immich automatisch gebildet hat und
   die keinen Namen tragen. Ein Tipp erledigt die ganze Gruppe.
2. **Einzelgesichter**: Gesichter ganz ohne Person.

Reihenfolge: zuerst Gruppen, größte zuerst, danach Einzelgesichter.
Ausgeblendete Gruppen werden nicht angeboten.

## Nicht-Ziele (Version 1)

- Kein Ersatz für die Personenverwaltung von Immich (Zusammenführen benannter
  Personen, Geburtsdaten, Titelbilder bleiben dort).
- Keine eigene Gesichtserkennung; es werden nur Immichs vorhandene Daten
  genutzt.
- Kein eigenes Login. Die Seite ist nur im Heimnetz bzw. über Tailscale
  erreichbar und darf nicht öffentlich freigegeben werden.
- Keine Mehrbenutzer-Unterstützung: es gilt das Konto des API-Schlüssels.
- Kein Korrigieren bereits falsch zugeordneter Gesichter.

## Was auf keinen Fall passieren darf

- Das Tool schreibt nie direkt in Immichs Datenbank.
- Keine Zuordnung ohne ausdrücklichen Tipp (keine Automatik im Hintergrund).
- Zugangsdaten landen nie im Repo oder im Image.

## Bedienung

```
┌──────────────────────────────┐
│ Noch offen: 1.284      ↶ Zurück│
│                              │
│   ┌────┐ ┌────┐ ┌────┐       │
│   │    │ │    │ │    │  Gruppe│
│   └────┘ └────┘ └────┘  37 ×  │
│   (Tipp aufs Bild = ganzes Foto)│
│                              │
│ 1 [Bild] Anna        92 %    │
│ 2 [Bild] Opa Hans    71 %    │
│ 3 [Bild] Lisa        64 %    │
│ 4 [Bild] Tom         41 %    │
│ 5 [Bild] Maria       38 %    │
│                              │
│ [Suche andere Person…]       │
│ [Neue Person]  [Überspringen]│
└──────────────────────────────┘
```

- Oben das Gesicht groß; bei Gruppen bis zu 6 Beispielgesichter und die Anzahl.
- Tipp auf ein Gesicht zeigt das ganze Foto mit markiertem Gesicht.
- Darunter die 5 passendsten benannten Personen mit Bild, Name und Ähnlichkeit.
- Tipp auf eine Person (Laptop: Tasten 1–5) ordnet zu und zeigt sofort den
  nächsten Eintrag.
- **Suche**: Tippen filtert alle benannten Personen nach Namen.
- **Neue Person**: Name eingeben; die Gruppe bekommt den Namen bzw. für ein
  Einzelgesicht wird eine neue Person angelegt.
- **Überspringen** (Leertaste): Eintrag kommt in dieser Runde nicht wieder.
  Übersprungene lassen sich über einen Schalter wieder einblenden.
- **Zurück** (Taste Z): macht die letzte Zuordnung rückgängig, mehrfach
  hintereinander möglich (mindestens die letzten 20 Schritte).
- Zähler „Noch offen“ zählt Gruppen und Einzelgesichter zusammen.
- Die Vorschläge beziehen jede frische Zuordnung sofort mit ein.

## Tempo

- Die nächsten Einträge samt Vorschlägen und Bildern werden vorab geladen,
  sodass der Wechsel ohne sichtbare Wartezeit passiert.
- Die Zuordnung wird im Hintergrund gespeichert; die Seite wartet nicht darauf.
  Schlägt das Speichern fehl, erscheint eine deutliche Meldung und der Eintrag
  kommt zurück.

## Wie die Vorschläge entstehen

Immich speichert zu jedem Gesicht einen Zahlenvektor („Fingerabdruck“,
Tabelle `face_search`). Für ein offenes Gesicht sucht das Tool die ähnlichsten
Gesichter, die bereits einer **benannten** Person gehören, und fasst sie je
Person zusammen. Die Person mit den ähnlichsten Treffern steht oben. Bei einer
Gruppe werden mehrere ihrer Gesichter herangezogen und die Ergebnisse
zusammengeführt. Die Prozentzahl ist eine aus dem Abstand abgeleitete
Orientierung, kein exakter Wert.

## Ansätze

1. **Eigener Container mit Lesezugriff auf die Datenbank, Schreiben über die
   Immich-Schnittstelle (gewählt).** Nur so sind die Fingerabdrücke erreichbar,
   die für gute Vorschläge nötig sind. Schreiben über die offizielle
   Schnittstelle hält Immich konsistent (Titelbilder, Zähler, Sync).
2. **Nur die Immich-Schnittstelle, kein Datenbankzugriff.** Einfacher
   einzurichten, aber die Schnittstelle liefert weder die Fingerabdrücke noch
   eine Liste offener Gesichter. Vorschläge wären nicht möglich. Verworfen.
3. **Alles direkt in der Datenbank, auch Schreiben.** Am schnellsten, aber
   riskant: Immich-Updates ändern Tabellen, und direkte Änderungen umgehen
   Immichs eigene Nacharbeiten. Verworfen.

## Technik (Entscheidungen von Claude, nicht von Will vorgegeben)

- **Server**: Python mit FastAPI; Datenbankzugriff mit psycopg.
- **Oberfläche**: eine schlanke Webseite ohne Build-Schritt (HTML, CSS,
  JavaScript), für Handy zuerst gestaltet, Deutsch.
- **Gesichtsausschnitte**: Das Tool holt das Vorschaubild des Fotos über die
  Immich-Schnittstelle und schneidet das Gesicht anhand der gespeicherten
  Position aus (Pillow), mit etwas Rand; Ausschnitte werden zwischengespeichert.
- **Eigener Speicher**: kleine SQLite-Datei in einem Volume für Übersprungenes
  und die Rückgängig-Liste.
- **Schreiben** ausschließlich über Immich:
  - Einzelgesicht → Person: `PUT /api/faces/{gesichtId}` mit der Personen-ID
  - Gruppe → Person: Gesichter der Gruppe der Zielperson zuweisen
    (`PUT /api/people/{id}/reassign` bzw. Zusammenführen); welche Variante,
    entscheidet der Bau danach, was sich sauber rückgängig machen lässt
  - Neue Person: `POST /api/people`, Gruppe benennen: `PUT /api/people/{id}`
- **Rückgängig**: Das Tool merkt sich vor jeder Zuordnung, welche Gesichter
  wohin gehörten, und stellt diesen Zustand über die Schnittstelle wieder her.
- **Immich-Versionen**: Tabellen- und Spaltennamen haben sich zwischen
  Versionen geändert (z. B. `asset_faces` → `asset_face`). Das Tool erkennt
  beim Start die vorhandene Form und meldet verständlich, wenn es sie nicht
  kennt, statt falsche Daten zu zeigen.
- **Auslieferung**: GitHub Actions baut das Image und legt es in der GitHub
  Container Registry ab (`ghcr.io/mumblemood/immich-face-matcher`). Auf der NAS
  genügt eine Compose-Datei.

## Einrichtung auf der NAS

Ein Dienst in einer Compose-Datei, im selben Docker-Netz wie Immichs Datenbank.
Einstellungen als Umgebungsvariablen:

| Variable | Bedeutung |
|---|---|
| `IMMICH_URL` | z. B. `http://immich-server:2283` |
| `IMMICH_API_KEY` | API-Schlüssel aus Immich |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Zugang zu Immichs Postgres |

Empfohlen wird ein eigener Datenbank-Benutzer nur mit Leserechten; die README
enthält die zwei SQL-Zeilen dafür. Die README führt Schritt für Schritt durch
die Einrichtung, da Will mit Docker noch nicht routiniert ist.

## Tests

- Automatische Tests für die Vorschlagslogik, die Reihenfolge der Warteschlange,
  Überspringen und Rückgängig, gegen eine Test-Datenbank mit Beispieldaten und
  eine nachgestellte Immich-Schnittstelle.
- Der echte Lauf gegen Wills Immich lässt sich nur auf der NAS prüfen; dafür
  gibt es eine kurze Checkliste in der README.

## Dem Bau überlassen

- Genaue Formel für Rangfolge und Prozentanzeige.
- Wie viele Einträge vorab geladen werden.
- Farben und Feinheiten der Gestaltung im beschriebenen Rahmen.

---

## Nachtrag 30.12.2026: Handy-Ansicht und Relevanz-Filter

Von Will gewünscht, nachdem das Tool auf der NAS lief (17.898 offene Einträge).

### Handy-Ansicht

- Die Seite füllt genau den Bildschirm und scrollt als Ganzes nicht. Öffnet sich
  die Tastatur, bleiben Eingabefeld und Trefferliste sichtbar; nichts springt.
- Beispielgesichter stehen in **einer Zeile** (bis zu 6, seitlich wischbar).
- Es werden **3 Vorschläge** gezeigt (vorher 5), Tasten `1`–`3`.
- **Neue Person ohne Extra-Knopf:** Ein einziges Eingabefeld am unteren Rand
  („Name suchen oder neu anlegen“). Beim Tippen ersetzen die Treffer die
  Vorschläge; als letzte Zeile steht „＋ ‚Name‘ neu anlegen“, sofern es keine
  Person mit genau diesem Namen gibt. Enter wählt die erste Zeile.
- Unten fest: Eingabefeld und „Überspringen“.
- Wird die Seite am Handy versehentlich im Desktop-Modus geladen, vergrößert
  sie sich passend (Entscheidung von Claude).

### Relevanz-Filter

- Ein Zahnrad öffnet die Einstellungen: mindestens **N Fotos**, an mindestens
  **N verschiedenen Tagen**, **mindestens X Monate** zwischen ältestem und
  neuestem Foto der Gruppe.
- Alle Kriterien müssen erfüllt sein; `0` schaltet ein Kriterium ab.
  Voreinstellung: alles `0` (nichts ausgeblendet).
- Nicht relevante Einträge werden nur ausgeblendet, nie verändert. Der Zähler
  zeigt, wie viele ausgeblendet sind; ein Schalter in den Einstellungen blendet
  sie ein.
- Die Einstellung liegt auf der NAS und gilt für alle Geräte.
- Ein Einzelgesicht zählt als 1 Foto an 1 Tag über 0 Monate.
- Datum eines Fotos ist Immichs Aufnahmezeit (`localDateTime`).
- „Übersprungene zeigen“ wandert ebenfalls in die Einstellungen.

Ansätze: Der Filter wird in der Datenbankabfrage angewendet (gewählt), nicht
im Browser, weil der Browser immer nur wenige Einträge kennt und sonst weder
Reihenfolge noch Zähler stimmen würden.
