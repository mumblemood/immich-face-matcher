"""Leseabfragen gegen Immichs Datenbank. Hier wird nie geschrieben."""
import threading
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass

import psycopg
from psycopg import sql

from app.schema import Schema

MAX_SAMPLES = 6


@dataclass(frozen=True)
class FaceRef:
    face_id: str
    asset_id: str


@dataclass(frozen=True)
class Item:
    kind: str          # "group" oder "face"
    id: str            # Personen-ID (Gruppe) bzw. Gesichts-ID
    face_count: int
    samples: list[FaceRef]


@dataclass(frozen=True)
class FaceInfo:
    face_id: str
    asset_id: str
    person_id: str | None
    image_w: int
    image_h: int
    x1: int
    y1: int
    x2: int
    y2: int


def is_uuid(value: str) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


class ImmichDB:
    def __init__(self, conn, schema: Schema, owner_id: str,
                 reconnect: Callable[[], psycopg.Connection] | None = None):
        self._conn = conn
        self._reconnect = reconnect
        self._lock = threading.Lock()
        self._owner = owner_id
        visible = ['a."ownerId" = %(owner)s', 'a."deletedAt" IS NULL']
        if schema.face_has_deleted_at:
            visible.append('f."deletedAt" IS NULL')
        if schema.face_has_is_visible:
            visible.append('f."isVisible"')
        self._names = {
            "face": sql.Identifier(schema.face),
            "asset": sql.Identifier(schema.asset),
            "person": sql.Identifier(schema.person),
            "fs": sql.Identifier(schema.face_search),
            "fp": sql.Identifier(schema.face_person),
            "pid": sql.Identifier(schema.person_id),
            "visible": sql.SQL(" AND ".join(visible)),
        }

    def _run(self, query: str, **params) -> list[tuple]:
        params["owner"] = self._owner
        composed = sql.SQL(query).format(**self._names)
        with self._lock:
            try:
                return self._conn.execute(composed, params).fetchall()
            except psycopg.OperationalError:
                if self._reconnect is None:
                    raise
                self._conn = self._reconnect()
                return self._conn.execute(composed, params).fetchall()

    @staticmethod
    def _ids(exclude: Iterable[tuple[str, str]], kind: str) -> list[str]:
        return [i for k, i in exclude if k == kind and is_uuid(i)]

    _GROUPS = """
        SELECT p.{pid}::text AS id, count(*) AS n
        FROM {person} p
        JOIN {face} f ON f.{fp} = p.{pid}
        JOIN {asset} a ON a.id = f."assetId"
        WHERE p."ownerId" = %(owner)s AND p.name = '' AND NOT p."isHidden"
          AND {visible} AND p.{pid} <> ALL(%(skip)s::uuid[])
        GROUP BY p.{pid}
    """
    _FACES = """
        FROM {face} f
        JOIN {asset} a ON a.id = f."assetId"
        WHERE f.{fp} IS NULL AND {visible} AND f.id <> ALL(%(skip)s::uuid[])
    """

    def count_open(self, skipped: Iterable[tuple[str, str]] = frozenset()) -> dict:
        skipped = set(skipped)
        groups = self._run("SELECT count(*) FROM (" + self._GROUPS + ") g",
                           skip=self._ids(skipped, "group"))[0][0]
        faces = self._run("SELECT count(*) " + self._FACES, skip=self._ids(skipped, "face"))[0][0]
        return {"groups": groups, "faces": faces, "total": groups + faces}

    def open_items(self, limit: int, exclude: Iterable[tuple[str, str]]) -> list[Item]:
        exclude = set(exclude)
        items: list[Item] = []
        rows = self._run(self._GROUPS + " ORDER BY n DESC, p.{pid} LIMIT %(limit)s",
                         skip=self._ids(exclude, "group"), limit=limit)
        for person_id, count in rows:
            items.append(Item("group", person_id, count, self.group_faces(person_id, MAX_SAMPLES)))
        if len(items) < limit:
            rows = self._run('SELECT f.id::text, f."assetId"::text ' + self._FACES
                             + " ORDER BY f.id LIMIT %(limit)s",
                             skip=self._ids(exclude, "face"), limit=limit - len(items))
            items += [Item("face", fid, 1, [FaceRef(fid, aid)]) for fid, aid in rows]
        return items

    def group_item(self, person_id: str) -> Item | None:
        """Die offene Gruppe mit dieser ID, falls es sie (noch) gibt."""
        if not is_uuid(person_id):
            return None
        rows = self._run("SELECT * FROM (" + self._GROUPS + ") g WHERE g.id = %(person)s",
                         skip=[], person=person_id)
        if not rows:
            return None
        return Item("group", person_id, rows[0][1], self.group_faces(person_id, MAX_SAMPLES))

    def group_faces(self, person_id: str, limit: int | None = None) -> list[FaceRef]:
        if not is_uuid(person_id):
            return []
        rows = self._run(
            """SELECT f.id::text, f."assetId"::text
               FROM {face} f JOIN {asset} a ON a.id = f."assetId"
               WHERE f.{fp} = %(person)s::uuid AND {visible}
               ORDER BY f.id LIMIT %(limit)s""",
            person=person_id, limit=limit)
        return [FaceRef(f, a) for f, a in rows]

    def neighbors(self, face_id: str, k: int = 50) -> list[tuple[str, float]]:
        """Die k ähnlichsten benannten Personen mit ihrem kleinsten Abstand zum Gesicht.

        Das "+ 0" erzwingt eine exakte Suche: ein Vektor-Index mit nachgelagertem
        Filter könnte zu wenige Treffer liefern.
        """
        if not is_uuid(face_id):
            return []
        rows = self._run(
            """SELECT f.{fp}::text,
                      min((fs.embedding <=> (SELECT embedding FROM {fs} WHERE "faceId" = %(face)s::uuid)) + 0) AS d
               FROM {fs} fs
               JOIN {face} f ON f.id = fs."faceId"
               JOIN {person} p ON p.{pid} = f.{fp}
               JOIN {asset} a ON a.id = f."assetId"
               WHERE p."ownerId" = %(owner)s AND p.name <> '' AND NOT p."isHidden" AND {visible}
                 AND EXISTS (SELECT 1 FROM {fs} WHERE "faceId" = %(face)s::uuid)
               GROUP BY f.{fp}
               ORDER BY d, f.{fp}
               LIMIT %(k)s""",
            face=face_id, k=k)
        return [(p, float(d)) for p, d in rows]

    def face(self, face_id: str) -> FaceInfo | None:
        if not is_uuid(face_id):
            return None
        rows = self._run(
            """SELECT f.id::text, f."assetId"::text, f.{fp}::text, f."imageWidth", f."imageHeight",
                      f."boundingBoxX1", f."boundingBoxY1", f."boundingBoxX2", f."boundingBoxY2"
               FROM {face} f JOIN {asset} a ON a.id = f."assetId"
               WHERE f.id = %(face)s::uuid AND a."ownerId" = %(owner)s""",
            face=face_id)
        return FaceInfo(*rows[0]) if rows else None

    def named_people(self, q: str = "", limit: int = 30) -> list[tuple[str, str]]:
        pattern = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        return self._run(
            """SELECT p.{pid}::text, p.name FROM {person} p
               WHERE p."ownerId" = %(owner)s AND p.name <> '' AND p.name ILIKE %(pattern)s
               ORDER BY lower(p.name), p.{pid} LIMIT %(limit)s""",
            pattern=pattern, limit=limit)

    def person_names(self, ids: Iterable[str]) -> dict[str, str]:
        ids = [i for i in ids if is_uuid(i)]
        if not ids:
            return {}
        return dict(self._run(
            'SELECT p.{pid}::text, p.name FROM {person} p WHERE p.{pid} = ANY(%(ids)s::uuid[]) AND p."ownerId" = %(owner)s',
            ids=ids))
