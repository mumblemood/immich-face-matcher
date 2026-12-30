# Immich Face Matcher

Ein kleines Zusatz-Werkzeug für [Immich](https://immich.app): offene Gesichter
schnell einer Person zuordnen. Die Seite zeigt ein Gesicht (oder eine von Immich
gebildete Gruppe ohne Namen) und schlägt die ähnlichsten benannten Personen vor.
Ein Tipp ordnet zu, das nächste Gesicht erscheint sofort.

- Zuerst kommen die namenlosen Gruppen, die größten vorn, danach Einzelgesichter.
- Vorschläge stammen aus Immichs eigenen Gesichtsdaten; es läuft keine zweite
  Gesichtserkennung.
- Das Tool **liest** nur aus Immichs Datenbank. Jede Änderung geht über Immichs
  offizielle Schnittstelle.

> **Nicht öffentlich freigeben.** Die Seite hat kein eigenes Login. Sie ist für
> das Heimnetz bzw. den Zugriff über Tailscale gedacht. Wer die Seite erreicht,
> kann Gesichter zuordnen.

## Einrichtung

Du brauchst ein laufendes Immich mit Docker Compose.

### 1. API-Schlüssel in Immich anlegen

In Immich: Profilbild oben rechts → **Kontoeinstellungen** → **API-Schlüssel** →
**Neuer API-Schlüssel**. Am einfachsten mit allen Berechtigungen. Den Schlüssel
kopieren, er wird nur einmal angezeigt.

Das Tool arbeitet mit den Gesichtern des Kontos, dem der Schlüssel gehört.

### 2. Nur-Lese-Benutzer in der Datenbank anlegen

So kann das Tool in der Datenbank garantiert nichts verändern. Auf der NAS
(per SSH oder im Terminal der Docker-App):

```bash
docker exec -it immich_postgres psql -U postgres -d immich
```

Dann diese Zeilen einfügen (eigenes Passwort wählen, ohne Sonderzeichen ist am
unkompliziertesten) und mit `\q` beenden:

```sql
CREATE USER facematcher WITH PASSWORD 'EIGENES_PASSWORT';
GRANT CONNECT ON DATABASE immich TO facematcher;
GRANT USAGE ON SCHEMA public TO facematcher;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO facematcher;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO facematcher;
```

Heißt der Datenbank-Container bei dir anders, zeigt `docker ps` den Namen.
Wer sich das sparen will, kann auch Immichs eigenen Datenbank-Benutzer
(`DB_USERNAME` / `DB_PASSWORD` aus Immichs `.env`) eintragen. Das Tool öffnet
die Verbindung in jedem Fall nur lesend.

### 3. Dienst zur Compose-Datei hinzufügen

Am einfachsten den Block aus [`docker-compose.example.yml`](docker-compose.example.yml)
unter `services:` in die vorhandene Compose-Datei von Immich kopieren. Dann
stimmen die Namen `immich-server` und `database` ohne weitere Einstellungen.

Anpassen:

| Variable | Bedeutung |
|---|---|
| `IMMICH_URL` | Adresse von Immich aus Sicht des Containers, normalerweise `http://immich-server:2283` |
| `IMMICH_API_KEY` | der Schlüssel aus Schritt 1 |
| `DB_HOST` | Name des Datenbank-Dienstes, normalerweise `database` |
| `DB_PORT` | normalerweise `5432` |
| `DB_NAME` | normalerweise `immich` |
| `DB_USER`, `DB_PASSWORD` | der Benutzer aus Schritt 2 |

Der linke Teil von `8087:8080` ist der Port auf der NAS und frei wählbar.

### 4. Starten

```bash
docker compose up -d immich-face-matcher
```

Danach im Browser öffnen: `http://<Adresse-der-NAS>:8087`

Falls `docker compose` das Image nicht laden darf („denied“ oder
„unauthorized“): Auf GitHub unter **Packages** → `immich-face-matcher` →
**Package settings** die Sichtbarkeit einmalig auf **Public** stellen.

## Bedienung

Die Seite füllt am Handy genau den Bildschirm: oben die Gesichter in einer Zeile
(seitlich wischen), darüber der Zähler, unten die drei besten Vorschläge und
das Eingabefeld.

| Aktion | Handy | Tastatur |
|---|---|---|
| Vorschlag wählen | Zeile antippen | `1` bis `3` |
| Überspringen | Knopf | Leertaste |
| Letzte Zuordnung zurücknehmen | „↶ Zurück“ | `Z` |
| Ganzes Foto ansehen | Gesicht antippen | Klick |

- **Suchen oder neu anlegen:** Unten einen Namen eintippen. Die Treffer ersetzen
  die Vorschläge; die letzte Zeile „＋ ‚Name‘ neu anlegen“ legt eine neue Person
  an (eine Gruppe bekommt den Namen, für ein Einzelgesicht entsteht eine neue
  Person). Enter wählt die erste Zeile.
- **Überspringen:** Der Eintrag kommt nicht wieder, bis du in den Einstellungen
  (Zahnrad) „Übersprungene zeigen“ einschaltest.
- **Relevanz-Filter (Zahnrad):** Zeigt nur Einträge mit mindestens N Fotos, an
  mindestens N verschiedenen Tagen und mit mindestens X Monaten zwischen
  ältestem und neuestem Foto. Alle Bedingungen müssen erfüllt sein, `0` schaltet
  eine ab. Was nicht relevant ist, wird nur ausgeblendet; der Zähler zeigt, wie
  viele das sind. Die Einstellung gilt für alle Geräte.
- Der farbige Balken hinter jedem Vorschlag zeigt die Ähnlichkeit. Die
  Prozentzahl ist eine Orientierung, kein exakter Wert.

### Gut zu wissen

- **Rückgängig bei Einzelgesichtern:** Immich kann ein Gesicht nicht wieder auf
  „keine Person“ setzen. Ein zurückgenommenes Einzelgesicht landet deshalb in
  einer neuen Gruppe ohne Namen und erscheint so wieder in der Warteschlange.
- **Große Gruppen** brauchen beim Zuordnen einen Moment, weil jedes Gesicht
  einzeln umgehängt wird. Die Seite wartet nicht darauf; „Zurück“ wartet, bis
  alles gespeichert ist.
- Rückgängig geht für die letzten 50 Schritte, auch nach einem Neustart.
- Schlägt das Speichern fehl, erscheint eine rote Meldung und der Eintrag kommt
  zurück.

## Checkliste für den ersten Start

1. Seite öffnen. Erscheint eine rote Meldung, steht darin, was fehlt
   (z. B. API-Schlüssel, Datenbank-Zugang). Die Seite versucht es von selbst
   erneut, sobald die Einstellung korrigiert und der Container neu gestartet ist.
2. Ist der Zähler „noch offen“ plausibel?
3. Eine Gruppe zuordnen und in Immich bei der Person nachsehen, ob die Fotos
   angekommen sind.
4. „↶ Zurück“ drücken und prüfen, dass die Gruppe wieder erscheint.

## Aktualisieren

```bash
docker compose pull immich-face-matcher && docker compose up -d immich-face-matcher
```

## Wenn etwas nicht geht

- `docker logs immich-face-matcher` zeigt die Meldungen des Tools.
- Meldung „unbekannte Form“ der Datenbank: Immich hat seine Tabellen in einer
  neuen Version umbenannt. Bitte ein Issue im Repo anlegen und die Immich-Version
  nennen.

## Entwicklung

```bash
pip install -r requirements-dev.txt
pytest -q                      # Datenbank-Tests brauchen TEST_DATABASE_URL (Postgres mit pgvector)
python -m tests.dev_server     # Oberfläche mit Beispieldaten auf http://localhost:8080
```

Konzept und Bauplan liegen unter [`docs/superpowers`](docs/superpowers).
