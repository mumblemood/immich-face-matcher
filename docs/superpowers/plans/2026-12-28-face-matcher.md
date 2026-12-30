# Immich Face Matcher Implementation Plan

> **Note:** This is the original build plan from 28 Dec 2026, kept in German as a historical record of how the first version was built. It predates the phone layout, the relevance filter and the language support; the current behaviour is described in the [design document](../specs/2026-12-28-face-matcher-design.md) and the [README](../../../README.md).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eine Webseite auf der NAS, mit der offene Gesichter aus Immich (namenlose Gruppen und Einzelgesichter) per Tipp einer vorgeschlagenen Person zugeordnet werden.

**Architecture:** Ein FastAPI-Dienst liest offene Gesichter und Gesichts-Vektoren direkt (nur lesend) aus Immichs Postgres, berechnet Vorschläge und schreibt Zuordnungen ausschließlich über die Immich-REST-Schnittstelle. Übersprungenes und die Rückgängig-Liste liegen in einer eigenen SQLite-Datei. Die Oberfläche ist eine statische Seite ohne Build-Schritt.

**Tech Stack:** Python 3.12, FastAPI, uvicorn, psycopg 3, httpx, Pillow, pytest; HTML/CSS/JS ohne Framework; Docker, GitHub Actions, ghcr.io.

**Spec:** `docs/superpowers/specs/2026-12-28-face-matcher-design.md`

## Global Constraints

- Das Tool schreibt nie in Immichs Datenbank. Die DB-Verbindung wird mit `default_transaction_read_only=on` geöffnet.
- Keine Zuordnung ohne ausdrückliche Nutzeraktion; kein Hintergrund-Job, der zuordnet.
- Zugangsdaten nur über Umgebungsvariablen: `IMMICH_URL`, `IMMICH_API_KEY`, `DB_HOST`, `DB_PORT` (Default 5432), `DB_NAME` (Default `immich`), `DB_USER`, `DB_PASSWORD`; zusätzlich `DATA_DIR` (Default `/data`).
- Kein eigenes Login, keine Mehrbenutzer-Unterstützung: es gilt der Besitzer des API-Schlüssels (`GET /api/users/me`).
- Vorschläge und Suche enthalten nur Personen mit nicht-leerem Namen.
- Reihenfolge der Warteschlange: Gruppen nach Gesichterzahl absteigend (bei Gleichstand nach ID), danach Einzelgesichter nach ID. Ausgeblendete Gruppen (`isHidden`) erscheinen nie.
- Oberfläche auf Deutsch, Handy zuerst. Tasten: `1`–`5` zuordnen, Leertaste überspringen, `Z` zurück.
- 5 Vorschläge je Eintrag, bis zu 6 Beispielgesichter je Gruppe, Rückgängig für mindestens 20 Schritte (gespeichert werden 50).
- Container hört auf Port `8080`. Image: `ghcr.io/mumblemood/immich-face-matcher`.

## Abweichung von der Spec (dem Nutzer mitteilen)

Immichs Schnittstelle kann ein Gesicht nicht auf „keine Person“ zurücksetzen. Rückgängig stellt deshalb den *offenen* Zustand so her: Ein zuvor personenloses Einzelgesicht landet in einer frischen namenlosen Person und erscheint damit wieder in der Warteschlange (als Gruppe mit 1 Gesicht).

## Review Focus

1. Immich nicht erreichbar oder Fehler beim Speichern → `POST /api/assign` antwortet 502 mit deutscher Meldung, es entsteht kein Rückgängig-Eintrag, die Seite holt den Eintrag zurück (Task 6, 8, 9).
2. Unbekannte Tabellenform der Immich-Datenbank → Start scheitert nicht mit Traceback; `/api/health` liefert `ok:false` mit verständlichem Text, die Seite zeigt ihn an (Task 1, 8).
3. Rückgängig, nachdem Immich die leere Ursprungsgruppe bereits aufgeräumt hat (404) → es wird eine neue namenlose Person angelegt und verwendet (Task 6).
4. Eintrag ohne jeden Vorschlag (noch keine benannten Personen, oder Gesicht ohne Vektor) → Eintrag wird trotzdem angezeigt; Suche und „Neue Person“ funktionieren (Task 2, 3, 9).
5. Vorschaubild fehlt (Foto gelöscht, Thumbnail noch nicht erzeugt) → Bild-Endpunkte liefern 404, die Seite zeigt einen Platzhalter und bleibt bedienbar (Task 7, 9).

## File Structure

```
app/__init__.py
app/config.py        Settings aus Umgebungsvariablen
app/schema.py        Erkennung der Immich-Tabellenform
app/db.py            ImmichDB: alle Leseabfragen
app/suggest.py       reine Rangfolge-Logik, ohne I/O
app/immich_api.py    ImmichClient: REST-Aufrufe
app/store.py         LocalStore: SQLite für Übersprungenes und Aktionen
app/actions.py       zuordnen, neue Person, rückgängig
app/images.py        Gesichtsausschnitt, Foto mit Rahmen
app/main.py          FastAPI-App und Routen
app/static/index.html, app.js, style.css
tests/conftest.py, tests/test_*.py
requirements.txt, requirements-dev.txt, Dockerfile,
docker-compose.example.yml, .github/workflows/ci.yml, README.md
```

---

### Task 1: Gerüst, Einstellungen, Schema-Erkennung

**Files:**
- Create: `requirements.txt`, `requirements-dev.txt`, `app/__init__.py`, `app/config.py`, `app/schema.py`, `tests/conftest.py`, `tests/test_config.py`, `tests/test_schema.py`, `.github/workflows/ci.yml`, `.gitignore`

**Interfaces:**
- Produces:
  - `config.Settings` (frozen dataclass): `immich_url: str` (ohne Schrägstrich am Ende), `immich_api_key: str`, `db_host`, `db_port: int`, `db_name`, `db_user`, `db_password`, `data_dir: pathlib.Path`
  - `config.load_settings(env: Mapping[str,str] = os.environ) -> Settings`; fehlende Pflichtvariable → `config.ConfigError("Umgebungsvariable X fehlt")`
  - `schema.Schema` (frozen dataclass): `face: str`, `asset: str`, `person: str`, `face_search: str`, `face_has_deleted_at: bool`, `face_has_is_visible: bool`
  - `schema.detect_schema(conn) -> Schema`; `schema.SchemaError(str)` bei unbekannter Form
  - `tests/conftest.py`: Fixture `pg` (psycopg-Verbindung zu `TEST_DATABASE_URL`, sonst `pytest.skip`), legt pro Test ein frisches Schema mit `CREATE EXTENSION IF NOT EXISTS vector` und den Tabellen `asset`, `person`, `asset_face`, `face_search` (Spalten wie in Immich 2.x: camelCase, `embedding vector(512)`) an; Helfer `add_person(pg, name="", hidden=False, owner=OWNER) -> id`, `add_face(pg, person=None, vec=None, owner=OWNER, asset=None) -> (face_id, asset_id)`, `unit_vec(i, jitter=0.0) -> list[float]` (512-dimensional, Achse `i`, leicht verrauscht), Konstante `OWNER`.

- [ ] **Step 1: Tests schreiben**

```python
# tests/test_config.py
def test_load_settings_strips_slash_and_defaults():
    s = load_settings({"IMMICH_URL": "http://x:2283/", "IMMICH_API_KEY": "k",
                       "DB_HOST": "db", "DB_USER": "u", "DB_PASSWORD": "p"})
    assert s.immich_url == "http://x:2283" and s.db_port == 5432
    assert s.db_name == "immich" and str(s.data_dir) == "/data"

def test_missing_variable_names_it():
    with pytest.raises(ConfigError, match="IMMICH_API_KEY"):
        load_settings({"IMMICH_URL": "http://x"})

# tests/test_schema.py
def test_detects_v2_names(pg):
    s = detect_schema(pg)
    assert (s.face, s.asset, s.person, s.face_search) == ("asset_face", "asset", "person", "face_search")
    assert s.face_has_deleted_at is True

def test_detects_old_plural_names(pg):
    pg.execute('ALTER TABLE asset_face RENAME TO asset_faces'); pg.execute('ALTER TABLE asset RENAME TO assets')
    s = detect_schema(pg)
    assert (s.face, s.asset) == ("asset_faces", "assets")

def test_unknown_schema_raises_readable_error(pg):
    pg.execute('DROP TABLE face_search')
    with pytest.raises(SchemaError, match="face_search"):
        detect_schema(pg)
```

- [ ] **Step 2:** `pytest -q` → schlägt fehl (Module fehlen).
- [ ] **Step 3:** `config.py` und `schema.py` implementieren. `detect_schema` liest `information_schema.tables/columns` im aktuellen `search_path`; Kandidaten: face `asset_face|asset_faces`, asset `asset|assets`, person `person`, `face_search`. Pflichtspalten der Gesichtstabelle: `id, assetId, personId, imageWidth, imageHeight, boundingBoxX1, boundingBoxY1, boundingBoxX2, boundingBoxY2`; fehlt etwas, nennt die Fehlermeldung Tabelle bzw. Spalte.
- [ ] **Step 4:** CI: `.github/workflows/ci.yml` mit Job `test` (Python 3.12, Service `pgvector/pgvector:pg16`, `TEST_DATABASE_URL` gesetzt, `pytest -q`) bei push und pull_request.
- [ ] **Step 5:** `pytest -q` → grün (DB-Tests lokal ggf. übersprungen, in CI ausgeführt). Commit `Gerüst, Einstellungen, Schema-Erkennung`.

### Task 2: Leseabfragen (ImmichDB)

**Files:** Create `app/db.py`, `tests/test_db.py`

**Interfaces:**
- Consumes: `Schema`, Fixture `pg` und Helfer aus Task 1.
- Produces (`db.ImmichDB(conn, schema, owner_id)`):
  - `count_open(skipped: set[tuple[str,str]] = frozenset()) -> dict` → `{"groups": int, "faces": int, "total": int}`
  - `open_items(limit: int, exclude: set[tuple[str,str]]) -> list[Item]`; `Item` dataclass: `kind: "group"|"face"`, `id: str`, `face_count: int`, `samples: list[FaceRef]` (max. 6); `FaceRef`: `face_id: str`, `asset_id: str`
  - `neighbors(face_id: str, k: int = 50) -> list[tuple[str, float]]` → (person_id, Kosinus-Abstand) der k ähnlichsten Gesichter benannter, nicht ausgeblendeter Personen desselben Besitzers; leere Liste, wenn das Gesicht keinen Vektor hat
  - `group_faces(person_id: str) -> list[FaceRef]` (alle sichtbaren Gesichter der Person)
  - `face(face_id: str) -> FaceInfo | None`; `FaceInfo`: `face_id, asset_id, person_id: str|None, image_w, image_h, x1, y1, x2, y2`
  - `named_people(q: str = "", limit: int = 30) -> list[tuple[str,str]]` (id, name), Teilstring-Suche ohne Groß/Klein, alphabetisch
  - `person_names(ids: Iterable[str]) -> dict[str,str]`
- Regeln für „sichtbares Gesicht“ in allen Abfragen: Foto gehört `owner_id`, Foto nicht gelöscht (`deletedAt IS NULL`), Gesicht nicht gelöscht (falls Spalte), `isVisible` wahr (falls Spalte). Offene Gruppe = Person mit `name = ''`, `isHidden = false`, mindestens einem sichtbaren Gesicht. Offenes Einzelgesicht = sichtbares Gesicht mit `personId IS NULL`.
- `neighbors` nutzt `ORDER BY fs.embedding <=> (SELECT embedding FROM face_search WHERE "faceId" = %s) LIMIT %s`; der Vektor verlässt die Datenbank nicht.

- [ ] **Step 1: Tests schreiben**

```python
def test_groups_first_largest_first_then_faces(pg, db):
    g_small = add_person(pg); add_face(pg, g_small)
    g_big = add_person(pg); [add_face(pg, g_big) for _ in range(3)]
    f, _ = add_face(pg)
    items = db.open_items(10, set())
    assert [(i.kind, i.id, i.face_count) for i in items] == [("group", g_big, 3), ("group", g_small, 1), ("face", f, 1)]

def test_hidden_named_empty_and_foreign_are_not_open(pg, db):
    add_face(pg, add_person(pg, hidden=True)); add_face(pg, add_person(pg, "Anna"))
    add_person(pg)                      # leere Gruppe
    add_face(pg, owner=OTHER)           # fremder Besitzer
    assert db.open_items(10, set()) == [] and db.count_open()["total"] == 0

def test_exclude_and_count_skipped(pg, db):
    f1, _ = add_face(pg); f2, _ = add_face(pg)
    assert [i.id for i in db.open_items(10, {("face", f1)})] == [f2]
    assert db.count_open({("face", f1)}) == {"groups": 0, "faces": 1, "total": 1}

def test_group_samples_capped_at_six(pg, db):
    g = add_person(pg); [add_face(pg, g) for _ in range(9)]
    assert len(db.open_items(1, set())[0].samples) == 6

def test_neighbors_only_named_people_nearest_first(pg, db):
    anna = add_person(pg, "Anna"); tom = add_person(pg, "Tom"); unnamed = add_person(pg)
    add_face(pg, anna, unit_vec(0, 0.01)); add_face(pg, tom, unit_vec(1)); add_face(pg, unnamed, unit_vec(0))
    probe, _ = add_face(pg, vec=unit_vec(0))
    n = db.neighbors(probe)
    assert [p for p, _ in n] == [anna, tom] and n[0][1] < 0.05 < n[1][1]

def test_neighbors_without_embedding_is_empty(pg, db):
    f, _ = add_face(pg, vec=None)
    assert db.neighbors(f) == []

def test_named_people_search(pg, db):
    a = add_person(pg, "Anna"); add_person(pg, "Tom"); add_person(pg)
    assert db.named_people("ann") == [(a, "Anna")]
```

- [ ] **Step 2:** Tests laufen lassen → rot. **Step 3:** `ImmichDB` implementieren (Bezeichner aus `Schema` per `psycopg.sql.Identifier`). **Step 4:** grün. **Step 5:** Commit `Leseabfragen`.

### Task 3: Vorschlagslogik

**Files:** Create `app/suggest.py`, `tests/test_suggest.py`

**Interfaces:**
- Produces:
  - `Suggestion` dataclass: `person_id: str`, `distance: float`, `percent: int`
  - `rank(samples: list[list[tuple[str, float]]], top: int = 5) -> list[Suggestion]`. `samples` = je Beispielgesicht die Nachbarliste aus `ImmichDB.neighbors`. Je Person und Beispiel zählt der kleinste Abstand; hat ein Beispiel die Person nicht, zählt `1.0`. Wert der Person = Mittel über alle Beispiele. Sortierung aufsteigend nach Wert, bei Gleichstand nach `person_id`. `percent = round(100 * clamp(1 - wert, 0, 1))`.
  - `suggest_for(db: ImmichDB, item: Item, max_samples: int = 5) -> list[Suggestion]` (ruft `neighbors` für die ersten `max_samples` Beispiele)

- [ ] **Step 1: Tests**

```python
def test_single_face_orders_by_best_distance():
    r = rank([[("a", 0.4), ("b", 0.1), ("a", 0.2)]])
    assert [(s.person_id, s.percent) for s in r] == [("b", 90), ("a", 80)]

def test_group_averages_and_penalises_missing():
    r = rank([[("a", 0.2)], [("a", 0.4), ("b", 0.1)]])
    assert [s.person_id for s in r] == ["a", "b"]          # a: 0.3, b: (1.0+0.1)/2
    assert r[0].percent == 70 and r[1].percent == 45

def test_top_limit_and_empty():
    assert len(rank([[(str(i), i / 10) for i in range(9)]])) == 5
    assert rank([]) == [] and rank([[]]) == []
```

- [ ] **Step 2–5:** rot → implementieren → grün → Commit `Vorschlagslogik`.

### Task 4: Immich-Client

**Files:** Create `app/immich_api.py`, `tests/test_immich_api.py`

**Interfaces:**
- Produces (`immich_api.ImmichClient(base_url, api_key, transport=None)`; httpx, Header `x-api-key`, Timeout 30 s):
  - `me() -> str` — `GET /api/users/me` → `id`
  - `reassign_face(face_id, person_id) -> None` — `PUT /api/faces/{face_id}` Body `{"id": person_id}`
  - `create_person(name: str = "") -> str` — `POST /api/people` Body `{"name": name}` → `id`
  - `rename_person(person_id, name) -> None` — `PUT /api/people/{person_id}` Body `{"name": name}`
  - `person_exists(person_id) -> bool` — `GET /api/people/{id}`; 200 → True, 400/404 → False
  - `delete_person(person_id) -> None` — `DELETE /api/people/{id}`; Fehler werden geschluckt
  - `asset_preview(asset_id) -> bytes` — `GET /api/assets/{id}/thumbnail?size=preview`
  - `person_thumbnail(person_id) -> bytes` — `GET /api/people/{id}/thumbnail`
  - `ImmichError(Exception)` mit `status: int | None`; jede Nicht-2xx-Antwort und jeder Netzwerkfehler (außer wo oben anders gesagt) wird zu `ImmichError`; `asset_preview`/`person_thumbnail` bei 404 → `ImmichError(status=404)`

- [ ] **Step 1: Tests** mit `httpx.MockTransport`: je Methode Pfad, Methode, Header `x-api-key` und Body prüfen; `reassign_face` bei 500 → `ImmichError` mit `status == 500`; Verbindungsfehler (`httpx.ConnectError`) → `ImmichError` mit `status is None`; `person_exists` bei 404 → `False`.
- [ ] **Step 2–5:** rot → implementieren → grün → Commit `Immich-Client`.

### Task 5: Lokaler Speicher

**Files:** Create `app/store.py`, `tests/test_store.py`

**Interfaces:**
- Produces (`store.LocalStore(path: Path)`; SQLite, legt Tabellen selbst an, `check_same_thread=False` plus Lock):
  - `skip(kind, id) -> None`, `skipped() -> set[tuple[str,str]]`, `clear_skipped() -> None`
  - `Action` dataclass: `id: int`, `kind: str`, `item_id: str`, `type: "assign"|"name"|"create"`, `target_person_id: str`, `faces: list[dict]` (je `{"face_id": str, "prev_person_id": str|None}`)
  - `record(kind, item_id, type, target_person_id, faces) -> int`; behält nur die jüngsten 50 Einträge
  - `last() -> Action | None` (jüngster Eintrag), `remove(action_id) -> None`
  - `already_done(kind, item_id) -> bool` (es gibt einen Eintrag für diesen Eintrag)

- [ ] **Step 1: Tests**

```python
def test_skip_roundtrip(tmp_path):
    s = LocalStore(tmp_path / "s.db"); s.skip("face", "f1"); s.skip("face", "f1")
    assert s.skipped() == {("face", "f1")}; s.clear_skipped(); assert s.skipped() == set()

def test_actions_are_a_stack_capped_at_50(tmp_path):
    s = LocalStore(tmp_path / "s.db")
    ids = [s.record("face", f"f{i}", "assign", "p", [{"face_id": f"f{i}", "prev_person_id": None}]) for i in range(55)]
    assert s.last().id == ids[-1] and s.last().faces[0]["face_id"] == "f54"
    s.remove(ids[-1]); assert s.last().id == ids[-2]
    assert not s.already_done("face", "f0") and s.already_done("face", "f10")

def test_persists_across_instances(tmp_path):
    LocalStore(tmp_path / "s.db").skip("group", "g"); assert LocalStore(tmp_path / "s.db").skipped() == {("group", "g")}
```

- [ ] **Step 2–5:** rot → implementieren → grün → Commit `Lokaler Speicher`.

### Task 6: Aktionen (zuordnen, neue Person, rückgängig)

**Files:** Create `app/actions.py`, `tests/test_actions.py`

**Interfaces:**
- Consumes: `ImmichDB.group_faces`, `ImmichDB.face`, `ImmichClient`, `LocalStore`.
- Produces (`actions.Actions(db, api, store)`):
  - `assign(kind, item_id, person_id) -> int` (Action-ID). Einzelgesicht: `reassign_face(item_id, person_id)`, Vorzustand `prev_person_id=None`. Gruppe: für jedes Gesicht aus `group_faces(item_id)` `reassign_face(face, person_id)`, Vorzustand `prev_person_id=item_id`. Aufgezeichnet wird erst nach Erfolg; scheitert ein Aufruf mitten in einer Gruppe, werden die bereits verschobenen Gesichter zurück zur Gruppe verschoben (Fehler dabei ignorieren) und `ImmichError` weitergereicht.
  - `new_person(kind, item_id, name) -> tuple[int, str]` (Action-ID, Personen-ID). `name.strip()` leer → `ValueError("Name fehlt")`. Gruppe: `rename_person(item_id, name)`, Typ `"name"`, Ziel = `item_id`. Einzelgesicht: `create_person(name)`, dann `reassign_face`, Typ `"create"`.
  - `undo() -> dict | None` → `{"kind", "item_id"}` des rückgängig gemachten Eintrags, `None` wenn nichts da. Typ `"name"`: `rename_person(target, "")`. Typ `"assign"`/`"create"`: Zielperson für die Rückgabe bestimmen — `prev_person_id`, falls gesetzt und `person_exists`; sonst einmal `create_person("")` und für alle Gesichter verwenden — dann `reassign_face` je Gesicht. Bei `"create"` zusätzlich `delete_person(target)`. Eintrag danach `remove`. Scheitert ein Aufruf, bleibt der Eintrag bestehen und `ImmichError` wird weitergereicht.
  - Idempotenz: `assign`/`new_person` für einen Eintrag, für den `store.already_done` gilt, tun nichts und liefern die bestehende Action-ID (doppelter Tipp, Wiederholung nach Zeitüberschreitung).

- [ ] **Step 1: Tests** (Fakes: `FakeDB` mit vorgegebenen `group_faces`, `FakeApi` der Aufrufe in einer Liste protokolliert und gezielt scheitern kann, echter `LocalStore` in `tmp_path`)

```python
def test_assign_single_face_calls_api_and_records(env):
    aid = env.actions.assign("face", "f1", "anna")
    assert env.api.calls == [("reassign_face", "f1", "anna")]
    assert env.store.last().id == aid and env.store.last().faces == [{"face_id": "f1", "prev_person_id": None}]

def test_assign_group_moves_every_face(env):
    env.db.groups["g"] = ["f1", "f2", "f3"]
    env.actions.assign("group", "g", "anna")
    assert [c[1] for c in env.api.calls] == ["f1", "f2", "f3"]
    assert all(f["prev_person_id"] == "g" for f in env.store.last().faces)

def test_failed_assign_records_nothing_and_rolls_back_group(env):          # Review Focus 1
    env.db.groups["g"] = ["f1", "f2"]; env.api.fail_on = ("reassign_face", "f2")
    with pytest.raises(ImmichError): env.actions.assign("group", "g", "anna")
    assert env.store.last() is None and env.api.calls[-1] == ("reassign_face", "f1", "g")

def test_double_assign_is_idempotent(env):
    a = env.actions.assign("face", "f1", "anna"); b = env.actions.assign("face", "f1", "anna")
    assert a == b and len(env.api.calls) == 1

def test_undo_group_returns_faces_to_original_group(env):
    env.db.groups["g"] = ["f1", "f2"]; env.actions.assign("group", "g", "anna"); env.api.calls.clear()
    assert env.actions.undo() == {"kind": "group", "item_id": "g"}
    assert env.api.calls == [("person_exists", "g"), ("reassign_face", "f1", "g"), ("reassign_face", "f2", "g")]
    assert env.store.last() is None

def test_undo_when_original_group_was_cleaned_up_creates_new_one(env):     # Review Focus 3
    env.db.groups["g"] = ["f1"]; env.actions.assign("group", "g", "anna")
    env.api.missing_people.add("g"); env.api.calls.clear()
    env.actions.undo()
    assert env.api.calls == [("person_exists", "g"), ("create_person", ""), ("reassign_face", "f1", "new-1")]

def test_undo_single_face_goes_to_fresh_unnamed_person(env):
    env.actions.assign("face", "f1", "anna"); env.api.calls.clear(); env.actions.undo()
    assert env.api.calls == [("create_person", ""), ("reassign_face", "f1", "new-1")]

def test_new_person_for_group_renames_and_undo_clears_name(env):
    aid, pid = env.actions.new_person("group", "g", "  Opa Hans ")
    assert pid == "g" and env.api.calls == [("rename_person", "g", "Opa Hans")]
    env.actions.undo(); assert env.api.calls[-1] == ("rename_person", "g", "")

def test_new_person_blank_name_rejected(env):
    with pytest.raises(ValueError): env.actions.new_person("face", "f1", "   ")

def test_undo_with_nothing_returns_none(env):
    assert env.actions.undo() is None
```

- [ ] **Step 2–5:** rot → implementieren → grün → Commit `Aktionen`.

### Task 7: Bilder

**Files:** Create `app/images.py`, `tests/test_images.py`

**Interfaces:**
- Consumes: `FaceInfo` (Task 2), `ImmichClient.asset_preview`.
- Produces:
  - `crop_box(info: FaceInfo, preview_w: int, preview_h: int, margin: float = 0.4) -> tuple[int,int,int,int]` — skaliert die Box von (`image_w`,`image_h`) auf die Vorschaugröße, erweitert sie zum Quadrat um die Mitte, vergrößert um `margin` je Seite, schneidet an den Bildrändern ab.
  - `face_crop(info, preview: bytes, size: int = 320) -> bytes` (JPEG, längste Kante ≤ `size`)
  - `photo_with_box(info, preview: bytes) -> bytes` (JPEG, Vorschau mit 4 px breitem Rahmen um das Gesicht)
  - `ImageCache(dir: Path)`: `get(key) -> bytes | None`, `put(key, data) -> None` (Dateien `<key>.jpg`)

- [ ] **Step 1: Tests**

```python
INFO = FaceInfo("f", "a", None, image_w=1000, image_h=500, x1=400, y1=100, x2=600, y2=300)

def test_crop_box_scales_squares_and_adds_margin():
    assert crop_box(INFO, 500, 250) == (160, 10, 340, 190)   # Box 200..300/50..150 → Quadrat 100 → +40 je Seite

def test_crop_box_clamped_to_image():
    edge = replace(INFO, x1=0, y1=0, x2=100, y2=100)
    assert crop_box(edge, 1000, 500)[:2] == (0, 0)

def test_face_crop_is_small_jpeg():
    out = Image.open(io.BytesIO(face_crop(INFO, make_jpeg(500, 250))))
    assert out.format == "JPEG" and max(out.size) <= 320

def test_cache_roundtrip(tmp_path):
    c = ImageCache(tmp_path); assert c.get("f") is None; c.put("f", b"x"); assert c.get("f") == b"x"
```

- [ ] **Step 2–5:** rot → implementieren → grün → Commit `Bilder`.

### Task 8: HTTP-Schnittstelle

**Files:** Create `app/main.py`, `tests/test_main.py`

**Interfaces:**
- Consumes: alles aus Task 1–7.
- Produces: `main.create_app(db, api, store, cache) -> FastAPI` (für Tests mit Fakes) und Modulvariable `app` für uvicorn, die beim Start `load_settings`, DB-Verbindung (autocommit, read-only, bei Verbindungsabriss neu verbinden), `detect_schema`, `api.me()` ausführt. Scheitert der Start, läuft die App trotzdem und alle `/api/*`-Routen außer `/api/health` antworten 503 mit `{"error": <Text>}`.
- Routen (JSON, Fehler immer `{"error": "<deutscher Text>"}`):
  - `GET /api/health` → `{"ok": true}` oder `{"ok": false, "error": "..."}`
  - `GET /api/stats` → `{"groups", "faces", "total", "skipped"}` (ohne Übersprungene gezählt)
  - `GET /api/items?limit=5&exclude=face:ID,group:ID&include_skipped=false` → Liste von `{"kind","id","face_count","samples":[{"face_id","asset_id"}],"suggestions":[{"person_id","name","percent"}]}`; Übersprungene werden zusätzlich ausgeschlossen, außer `include_skipped=true`
  - `GET /api/people?q=` → `[{"id","name"}]`
  - `POST /api/assign` `{"kind","id","person_id"}` → `{"action_id"}`
  - `POST /api/new-person` `{"kind","id","name"}` → `{"action_id","person_id"}`; leerer Name → 422
  - `POST /api/skip` `{"kind","id"}` → `{"ok": true}`; `POST /api/skipped/clear` → `{"ok": true}`
  - `POST /api/undo` → `{"undone": true, "kind", "id"}` oder `{"undone": false}`
  - `GET /api/face/{face_id}/crop.jpg`, `GET /api/face/{face_id}/photo.jpg`, `GET /api/person/{person_id}/thumb.jpg` → `image/jpeg`, `Cache-Control: max-age=86400` (photo: `no-store`); unbekanntes Gesicht oder `ImmichError(404)` → 404
  - `ImmichError` in schreibenden Routen → 502 `{"error": "Immich ist nicht erreichbar oder hat die Änderung abgelehnt."}`
  - `/` liefert `app/static/index.html`, `/static/*` die übrigen Dateien.

- [ ] **Step 1: Tests** (`fastapi.testclient.TestClient`, Fakes wie in Task 6)

```python
def test_items_carry_named_suggestions(client, fakes):
    fakes.db.items = [Item("face", "f1", 1, [FaceRef("f1", "a1")])]
    fakes.db.neigh["f1"] = [("anna", 0.1)]; fakes.db.names = {"anna": "Anna"}
    assert client.get("/api/items").json() == [{"kind": "face", "id": "f1", "face_count": 1,
        "samples": [{"face_id": "f1", "asset_id": "a1"}],
        "suggestions": [{"person_id": "anna", "name": "Anna", "percent": 90}]}]

def test_item_without_suggestions_is_still_listed(client, fakes):            # Review Focus 4
    fakes.db.items = [Item("face", "f1", 1, [FaceRef("f1", "a1")])]
    assert client.get("/api/items").json()[0]["suggestions"] == []

def test_exclude_and_skipped_are_passed_to_db(client, fakes):
    client.post("/api/skip", json={"kind": "face", "id": "f9"})
    client.get("/api/items?exclude=group:g1")
    assert fakes.db.last_exclude == {("group", "g1"), ("face", "f9")}
    client.get("/api/items?include_skipped=true"); assert fakes.db.last_exclude == set()

def test_assign_failure_is_502_with_message(client, fakes):                  # Review Focus 1
    fakes.api.fail_on = ("reassign_face", "f1")
    r = client.post("/api/assign", json={"kind": "face", "id": "f1", "person_id": "anna"})
    assert r.status_code == 502 and "Immich" in r.json()["error"]

def test_new_person_blank_is_422(client):
    assert client.post("/api/new-person", json={"kind": "face", "id": "f1", "name": " "}).status_code == 422

def test_undo_roundtrip(client):
    client.post("/api/assign", json={"kind": "face", "id": "f1", "person_id": "anna"})
    assert client.post("/api/undo").json() == {"undone": True, "kind": "face", "id": "f1"}
    assert client.post("/api/undo").json() == {"undone": False}

def test_missing_preview_gives_404(client, fakes):                           # Review Focus 5
    fakes.db.faces["f1"] = INFO; fakes.api.missing_assets.add("a")
    assert client.get("/api/face/f1/crop.jpg").status_code == 404

def test_startup_failure_reports_via_health(broken_client):                  # Review Focus 2
    assert broken_client.get("/api/health").json() == {"ok": False, "error": "Tabelle face_search fehlt"}
    assert broken_client.get("/api/items").status_code == 503
```

- [ ] **Step 2–5:** rot → implementieren → grün → Commit `HTTP-Schnittstelle`.

### Task 9: Oberfläche

**Files:** Create `app/static/index.html`, `app/static/app.js`, `app/static/style.css`

**Interfaces:**
- Consumes: Routen aus Task 8.

Verhalten (keine automatischen Tests; Prüfung in Step 3):
- Aufbau wie die Skizze in der Spec: Kopfzeile „Noch offen: N“ und „↶ Zurück“; Gesichtsbereich (Einzelgesicht groß, Gruppe als Raster bis 6 Bilder plus „Gruppe · N ד); 5 Vorschlagszeilen mit Ziffer, Bild, Name, Prozent; Suchfeld; Knöpfe „Neue Person“ und „Überspringen“; Schalter „Übersprungene zeigen“.
- Warteschlange im Speicher: hält 5 Einträge vor; fällt sie unter 3, lädt `GET /api/items?limit=5&exclude=…` nach, wobei `exclude` alle lokal bearbeiteten und noch wartenden Einträge enthält. Bilder der wartenden Einträge werden per `new Image()` vorgeladen.
- Tipp auf Vorschlag: sofort zum nächsten Eintrag wechseln, Zähler um 1 senken, `POST /api/assign` im Hintergrund. Bei Fehler: rote Meldung mit dem Text aus `error`, Eintrag wieder an den Anfang der Warteschlange, Zähler korrigieren.
- Suchfeld: ab 1 Zeichen `GET /api/people?q=` (150 ms verzögert), Trefferliste ersetzt die Vorschläge; Tipp ordnet zu. Leeren stellt die Vorschläge wieder her.
- „Neue Person“: Eingabezeile mit „Anlegen“; leere Eingabe wird nicht abgeschickt.
- „Überspringen“: `POST /api/skip`, nächster Eintrag.
- „Zurück“: `POST /api/undo`; bei `undone:true` Warteschlange verwerfen und neu laden (der Eintrag erscheint wieder), bei `false` Hinweis „Nichts zum Zurücknehmen“.
- Tipp auf ein Gesicht: Vollbild-Ansicht mit `/api/face/{id}/photo.jpg`, Tipp schließt.
- Bildfehler (`onerror`): grauer Platzhalter mit „Bild fehlt“.
- Tasten `1`–`5`, Leertaste, `Z`; inaktiv, solange ein Eingabefeld den Fokus hat.
- Leere Warteschlange: „Alles erledigt 🎉“ und, falls `skipped > 0`, Knopf „N Übersprungene ansehen“.
- Beim Laden `GET /api/health`; bei `ok:false` nur die Fehlermeldung anzeigen.
- Gestaltung: dunkles Farbschema passend zu Immich, eine Spalte, max. 520 px breit, Tippflächen mindestens 56 px hoch, kein horizontales Scrollen bei 360 px Breite.

- [ ] **Step 1:** Seite, Stil und Logik schreiben.
- [ ] **Step 2:** Dev-Start `tests/dev_server.py` anlegen: startet `create_app` mit Fakes (20 Beispiel-Einträge, erzeugte Farbflächen als Bilder, ein Eintrag ohne Vorschläge, ein Eintrag mit fehlendem Bild, schaltbarer Fehler beim Zuordnen über `?fail=1`).
- [ ] **Step 3:** Gegen den Dev-Server im Browser bei 390×844 und 1280×800 prüfen: Zuordnen per Tipp und Taste, Überspringen, Zurück, Suche, Neue Person, Fehlerfall, Platzhalterbild, „Alles erledigt“. Je ein Bildschirmfoto der Handy-Ansicht ansehen.
- [ ] **Step 4:** Commit `Oberfläche`.

### Task 10: Auslieferung und Anleitung

**Files:** Create `Dockerfile`, `.dockerignore`, `docker-compose.example.yml`, `README.md`; Modify `.github/workflows/ci.yml`

- [ ] **Step 1:** `Dockerfile`: `python:3.12-slim`, `requirements.txt` installieren, `app/` kopieren, nicht-root-Benutzer, `VOLUME /data`, `EXPOSE 8080`, `CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]`.
- [ ] **Step 2:** `docker-compose.example.yml`: Dienst `immich-face-matcher`, Image `ghcr.io/mumblemood/immich-face-matcher:latest`, Port `8080:8080`, Volume `./data:/data`, alle Variablen aus Global Constraints mit Platzhaltern, `restart: unless-stopped`, externes Netz des Immich-Stacks als kommentiertes Beispiel.
- [ ] **Step 3:** CI erweitern: Job `image` (nur auf `main`, nach `test`): `docker/login-action` an ghcr.io mit `GITHUB_TOKEN`, `docker/build-push-action` für `linux/amd64`, Tags `latest` und Commit-SHA; `permissions: packages: write`.
- [ ] **Step 4:** `README.md` (Deutsch): was das Tool tut; Einrichtung Schritt für Schritt (API-Schlüssel in Immich anlegen und welche Rechte nötig sind; Nur-Lese-Benutzer in Postgres mit den SQL-Zeilen `CREATE USER … PASSWORD …; GRANT CONNECT …; GRANT USAGE ON SCHEMA public …; GRANT SELECT ON ALL TABLES IN SCHEMA public …;`; Compose-Datei anpassen; starten; Seite öffnen); Bedienung mit Tasten; Hinweis „nicht öffentlich freigeben“; Aktualisieren (`docker compose pull && docker compose up -d`); Checkliste für den ersten Lauf (Health grün, Zähler plausibel, eine Zuordnung in Immich kontrollieren, Zurück testen); bekannte Grenze beim Rückgängigmachen von Einzelgesichtern.
- [ ] **Step 5:** `docker build .` lokal → Erfolg; Container mit ungültigen Variablen starten → `/api/health` meldet `ok:false` mit lesbarem Text. Commit `Auslieferung und Anleitung`, push, CI grün abwarten.
