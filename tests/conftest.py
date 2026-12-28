import os
import uuid

import psycopg
import pytest

OWNER = "00000000-0000-0000-0000-000000000001"
OTHER = "00000000-0000-0000-0000-000000000002"
DIM = 512

DDL = """
CREATE TABLE asset (id uuid PRIMARY KEY, "ownerId" uuid NOT NULL, "deletedAt" timestamptz);
CREATE TABLE person (id uuid PRIMARY KEY, "ownerId" uuid NOT NULL, name text NOT NULL DEFAULT '',
                     "isHidden" boolean NOT NULL DEFAULT false);
CREATE TABLE asset_face (id uuid PRIMARY KEY, "assetId" uuid NOT NULL, "personId" uuid,
                         "imageWidth" int NOT NULL DEFAULT 1000, "imageHeight" int NOT NULL DEFAULT 500,
                         "boundingBoxX1" int NOT NULL DEFAULT 400, "boundingBoxY1" int NOT NULL DEFAULT 100,
                         "boundingBoxX2" int NOT NULL DEFAULT 600, "boundingBoxY2" int NOT NULL DEFAULT 300,
                         "deletedAt" timestamptz, "isVisible" boolean NOT NULL DEFAULT true);
CREATE TABLE face_search ("faceId" uuid PRIMARY KEY, embedding vector(512) NOT NULL);
"""


@pytest.fixture
def pg():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL ist nicht gesetzt")
    conn = psycopg.connect(url, autocommit=True)
    name = "t_" + uuid.uuid4().hex
    conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    conn.execute(f'CREATE SCHEMA "{name}"')
    conn.execute(f'SET search_path TO "{name}", public')
    conn.execute(DDL)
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
    pg.execute('INSERT INTO person (id, "ownerId", name, "isHidden") VALUES (%s, %s, %s, %s)',
               (pid, owner, name, hidden))
    return pid


_UNSET = object()


def add_face(pg, person=None, vec=_UNSET, owner=OWNER, asset=None):
    """Legt ein Gesicht an. vec=None heißt: kein Vektor gespeichert."""
    if asset is None:
        asset = str(uuid.uuid4())
        pg.execute('INSERT INTO asset (id, "ownerId") VALUES (%s, %s)', (asset, owner))
    fid = str(uuid.uuid4())
    pg.execute('INSERT INTO asset_face (id, "assetId", "personId") VALUES (%s, %s, %s)', (fid, asset, person))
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
