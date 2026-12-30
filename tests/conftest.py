import os
import uuid

import psycopg
import pytest

OWNER = "00000000-0000-0000-0000-000000000001"
OTHER = "00000000-0000-0000-0000-000000000002"
DIM = 512

# Form bis Immich 2.x: person hat eine eigene id, Gesichter verweisen per "personId"
DDL = """
CREATE TABLE asset (id uuid PRIMARY KEY, "ownerId" uuid NOT NULL, "deletedAt" timestamptz,
                    "localDateTime" timestamptz NOT NULL DEFAULT '2020-01-01');
CREATE TABLE person (id uuid PRIMARY KEY, "ownerId" uuid NOT NULL, name text NOT NULL DEFAULT '',
                     "isHidden" boolean NOT NULL DEFAULT false);
CREATE TABLE asset_face (id uuid PRIMARY KEY, "assetId" uuid NOT NULL, "personId" uuid,
                         "imageWidth" int NOT NULL DEFAULT 1000, "imageHeight" int NOT NULL DEFAULT 500,
                         "boundingBoxX1" int NOT NULL DEFAULT 400, "boundingBoxY1" int NOT NULL DEFAULT 100,
                         "boundingBoxX2" int NOT NULL DEFAULT 600, "boundingBoxY2" int NOT NULL DEFAULT 300,
                         "deletedAt" timestamptz, "isVisible" boolean NOT NULL DEFAULT true);
CREATE TABLE face_search ("faceId" uuid PRIMARY KEY, embedding vector(512) NOT NULL);
"""

# Neuere Form: Personen hängen an einer person_group; person ist je Besitzer ein Eintrag dazu
DDL_GROUPS = """
CREATE TABLE asset (id uuid PRIMARY KEY, "ownerId" uuid NOT NULL, "deletedAt" timestamptz,
                    "localDateTime" timestamptz NOT NULL DEFAULT '2020-01-01');
CREATE TABLE person_group (id uuid PRIMARY KEY);
CREATE TABLE person ("ownerId" uuid NOT NULL, "personGroupId" uuid NOT NULL, name text NOT NULL DEFAULT '',
                     "isHidden" boolean NOT NULL DEFAULT false, PRIMARY KEY ("ownerId", "personGroupId"));
CREATE TABLE asset_face (id uuid PRIMARY KEY, "assetId" uuid NOT NULL, "personGroupId" uuid,
                         "imageWidth" int NOT NULL DEFAULT 1000, "imageHeight" int NOT NULL DEFAULT 500,
                         "boundingBoxX1" int NOT NULL DEFAULT 400, "boundingBoxY1" int NOT NULL DEFAULT 100,
                         "boundingBoxX2" int NOT NULL DEFAULT 600, "boundingBoxY2" int NOT NULL DEFAULT 300,
                         "deletedAt" timestamptz, "isVisible" boolean NOT NULL DEFAULT true);
CREATE TABLE face_search ("faceId" uuid PRIMARY KEY, embedding vector(512) NOT NULL);
"""

def shape(pg) -> str:
    """Welche Tabellenform die Test-Datenbank dieser Verbindung hat."""
    return "groups" if pg.execute("SELECT to_regclass('person_group')").fetchone()[0] else "classic"


def face_person_col(pg) -> str:
    return "personGroupId" if shape(pg) == "groups" else "personId"


def person_id_col(pg) -> str:
    return "personGroupId" if shape(pg) == "groups" else "id"


@pytest.fixture(params=["classic", "groups"])
def pg(request):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL ist nicht gesetzt")
    conn = psycopg.connect(url, autocommit=True)
    name = "t_" + uuid.uuid4().hex
    conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    conn.execute(f'CREATE SCHEMA "{name}"')
    conn.execute(f'SET search_path TO "{name}", public')
    conn.execute(DDL_GROUPS if request.param == "groups" else DDL)
    try:
        yield conn
    finally:
        conn.execute(f'DROP SCHEMA "{name}" CASCADE')
        conn.close()


def unit_vec(i, jitter=0.0):
    v = [0.0] * DIM
    v[i] = 1.0
    v[(i + 1) % DIM] = jitter
    return v


def add_person(pg, name="", hidden=False, owner=OWNER):
    pid = str(uuid.uuid4())
    if shape(pg) == "groups":
        pg.execute("INSERT INTO person_group (id) VALUES (%s)", (pid,))
    pg.execute(f'INSERT INTO person ("{person_id_col(pg)}", "ownerId", name, "isHidden") VALUES (%s, %s, %s, %s)',
               (pid, owner, name, hidden))
    return pid


_UNSET = object()


def add_face(pg, person=None, vec=_UNSET, owner=OWNER, asset=None, taken="2020-01-01"):
    """Legt ein Gesicht an. vec=None heißt: kein Vektor gespeichert. taken: Aufnahmedatum des Fotos."""
    if asset is None:
        asset = str(uuid.uuid4())
        pg.execute('INSERT INTO asset (id, "ownerId", "localDateTime") VALUES (%s, %s, %s)', (asset, owner, taken))
    fid = str(uuid.uuid4())
    pg.execute(f'INSERT INTO asset_face (id, "assetId", "{face_person_col(pg)}") VALUES (%s, %s, %s)',
               (fid, asset, person))
    if vec is _UNSET:
        vec = unit_vec(100)
    if vec is not None:
        pg.execute('INSERT INTO face_search ("faceId", embedding) VALUES (%s, %s::vector)', (fid, str(vec)))
    return fid, asset


@pytest.fixture
def db(pg):
    from app.db import ImmichDB
    from app.schema import detect_schema
    return ImmichDB(pg, detect_schema(pg), OWNER)
