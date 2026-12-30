"""Leseabfragen gegen Immichs Datenbank. Hier wird nie geschrieben."""
import json
import logging
import threading
import time
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass

import psycopg
from psycopg import sql

from app.schema import Schema

MAX_SAMPLES = 6
SLOW_QUERY_SECONDS = 2.0
log = logging.getLogger("face_matcher.db")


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
class GroupStat:
    """Kennzahlen einer offenen Gruppe, aus denen sich Reihenfolge und Relevanz ergeben."""
    id: str
    faces: int
    photos: int
    days: int
    first: object      # Aufnahmezeit des ältesten Fotos (datetime)
    last: object       # ... des neuesten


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


@dataclass(frozen=True)
class Relevance:
    """Ab wann ein offener Eintrag gezeigt wird. 0 schaltet ein Kriterium ab."""
    min_photos: int = 0     # so viele verschiedene Fotos
    min_days: int = 0       # an so vielen verschiedenen Tagen
    min_months: int = 0     # so viele Monate zwischen ältestem und neuestem Foto

    def params(self) -> dict:
        return {
            "min_photos": self.min_photos, "min_days": self.min_days, "min_months": self.min_months,
            # ein Einzelgesicht ist 1 Foto an 1 Tag über 0 Monate
            "singles": self.min_photos <= 1 and self.min_days <= 1 and self.min_months <= 0,
        }


NO_FILTER = Relevance()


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
            "adate": sql.Identifier(schema.asset_date),
            "visible": sql.SQL(" AND ".join(visible)),
        }

    def _run(self, query: str, **params) -> list[tuple]:
        params["owner"] = self._owner
        composed = sql.SQL(query).format(**self._names)
        started = time.monotonic()
        with self._lock:
            try:
                return self._conn.execute(composed, params).fetchall()
            except psycopg.OperationalError:
                if self._reconnect is None:
                    raise
                self._conn = self._reconnect()
                return self._conn.execute(composed, params).fetchall()
            finally:
                took = time.monotonic() - started
                if took > SLOW_QUERY_SECONDS:
                    log.warning("Langsame Abfrage (%.1f s): %s", took, " ".join(query.split())[:160])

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
        HAVING count(DISTINCT f."assetId") >= %(min_photos)s
           AND count(DISTINCT (a.{adate} AT TIME ZONE 'UTC')::date) >= %(min_days)s
           AND max(a.{adate}) >= min(a.{adate}) + make_interval(months => %(min_months)s)
    """
    _FACES = """
        FROM {face} f
        JOIN {asset} a ON a.id = f."assetId"
        WHERE f.{fp} IS NULL AND {visible} AND f.id <> ALL(%(skip)s::uuid[]) AND %(singles)s
    """

    def count_open(self, skipped: Iterable[tuple[str, str]] = frozenset(),
                   relevance: Relevance | None = None) -> dict:
        skipped = set(skipped)
        rel = (relevance or NO_FILTER).params()
        groups = self._run("SELECT count(*) FROM (" + self._GROUPS + ") g",
                           skip=self._ids(skipped, "group"), **rel)[0][0]
        faces = self._run("SELECT count(*) " + self._FACES, skip=self._ids(skipped, "face"), **rel)[0][0]
        return {"groups": groups, "faces": faces, "total": groups + faces}

    def open_items(self, limit: int, exclude: Iterable[tuple[str, str]],
                   relevance: Relevance | None = None) -> list[Item]:
        exclude = set(exclude)
        rel = (relevance or NO_FILTER).params()
        items: list[Item] = []
        rows = self._run(self._GROUPS + " ORDER BY n DESC, p.{pid} LIMIT %(limit)s",
                         skip=self._ids(exclude, "group"), limit=limit, **rel)
        for person_id, count in rows:
            items.append(Item("group", person_id, count, self.group_faces(person_id, MAX_SAMPLES)))
        if len(items) < limit:
            rows = self._run('SELECT f.id::text, f."assetId"::text ' + self._FACES
                             + " ORDER BY f.id LIMIT %(limit)s",
                             skip=self._ids(exclude, "face"), limit=limit - len(items), **rel)
            items += [Item("face", fid, 1, [FaceRef(fid, aid)]) for fid, aid in rows]
        return items

    # --- Bausteine für den Katalog (app/catalog.py), der alles Offene im Speicher hält ---

    _GROUP_STATS = """
        SELECT p.{pid}::text, count(*), count(DISTINCT f."assetId"),
               count(DISTINCT (a.{adate} AT TIME ZONE 'UTC')::date), min(a.{adate}), max(a.{adate})
        FROM {person} p
        JOIN {face} f ON f.{fp} = p.{pid}
        JOIN {asset} a ON a.id = f."assetId"
        WHERE p."ownerId" = %(owner)s AND p.name = '' AND NOT p."isHidden" AND {visible}
    """

    def group_stats(self) -> list[GroupStat]:
        """Alle offenen Gruppen mit ihren Kennzahlen, in einer einzigen Abfrage."""
        return [GroupStat(*row) for row in self._run(self._GROUP_STATS + " GROUP BY p.{pid}")]

    def group_stat(self, person_id: str) -> GroupStat | None:
        if not is_uuid(person_id):
            return None
        rows = self._run(self._GROUP_STATS + " AND p.{pid} = %(person)s::uuid GROUP BY p.{pid}", person=person_id)
        return GroupStat(*rows[0]) if rows else None

    def single_faces(self) -> list[FaceRef]:
        """Alle offenen Einzelgesichter, nach ID sortiert."""
        rows = self._run(
            """SELECT f.id::text, f."assetId"::text
               FROM {face} f JOIN {asset} a ON a.id = f."assetId"
               WHERE f.{fp} IS NULL AND {visible} ORDER BY f.id""")
        return [FaceRef(f, a) for f, a in rows]

    def exemplar_faces(self, per_person: int) -> list[tuple[str, str]]:
        """Je benannter, sichtbarer Person bis zu per_person Gesichter als (person_id, face_id).

        Die Auswahl ist zufällig gestreut, aber bei jedem Lauf dieselbe (Sortierung nach Hash der ID).
        """
        return self._run(
            """SELECT person, face FROM (
                 SELECT f.{fp}::text AS person, f.id::text AS face,
                        row_number() OVER (PARTITION BY f.{fp} ORDER BY md5(f.id::text)) AS pos
                 FROM {face} f
                 JOIN {person} p ON p.{pid} = f.{fp}
                 JOIN {asset} a ON a.id = f."assetId"
                 WHERE p."ownerId" = %(owner)s AND p.name <> '' AND NOT p."isHidden" AND {visible}
                   AND EXISTS (SELECT 1 FROM {fs} fs WHERE fs."faceId" = f.id)
               ) ranked WHERE pos <= %(per_person)s ORDER BY person, face""",
            per_person=per_person)

    def embeddings(self, face_ids: Iterable[str]) -> dict[str, list[float]]:
        """Die Vektoren der genannten Gesichter. Gesichter ohne Vektor fehlen im Ergebnis."""
        ids = [i for i in face_ids if is_uuid(i)]
        if not ids:
            return {}
        rows = self._run('SELECT fs."faceId"::text, fs.embedding::text FROM {fs} fs WHERE fs."faceId" = ANY(%(ids)s::uuid[])',
                         ids=ids)
        return {face_id: json.loads(text) for face_id, text in rows}

    def group_item(self, person_id: str) -> Item | None:
        """Die offene Gruppe mit dieser ID, falls es sie (noch) gibt."""
        if not is_uuid(person_id):
            return None
        rows = self._run("SELECT * FROM (" + self._GROUPS + ") g WHERE g.id = %(person)s",
                         skip=[], person=person_id, **NO_FILTER.params())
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
