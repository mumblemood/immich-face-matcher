"""Erkennt, wie Immichs Tabellen in dieser Version heißen."""
from dataclasses import dataclass

from app.errors import CodedError


class SchemaError(CodedError):
    @classmethod
    def column(cls, column: str, table: str) -> "SchemaError":
        return cls(f"Spalte {column} fehlt in Tabelle {table}", "db_missing_column", {"column": column, "table": table})

    @classmethod
    def table(cls, table: str) -> "SchemaError":
        return cls(f"Tabelle {table} fehlt", "db_missing_table", {"table": table})


@dataclass(frozen=True)
class Schema:
    face: str
    asset: str
    person: str
    face_search: str
    face_has_deleted_at: bool
    face_has_is_visible: bool
    face_person: str = "personId"     # Spalte am Gesicht, die auf die Person zeigt
    person_id: str = "id"             # Spalte an der Person, die Immichs Schnittstelle als Personen-ID nutzt
    asset_date: str = "localDateTime"  # Aufnahmezeit des Fotos (für den Relevanz-Filter)


# Ältere Versionen: person.id und asset_face.personId.
# Neuere Versionen: Personen hängen an einer Gruppe; beide Tabellen nutzen personGroupId.
PERSON_REFERENCES = ["personGroupId", "personId"]
PERSON_IDS = ["personGroupId", "id"]
ASSET_DATES = ["localDateTime", "fileCreatedAt"]
FACE_COLUMNS = ["id", "assetId", "imageWidth", "imageHeight",
                "boundingBoxX1", "boundingBoxY1", "boundingBoxX2", "boundingBoxY2"]
REQUIRED = {
    "asset": ["id", "ownerId", "deletedAt"],
    "person": ["ownerId", "name", "isHidden"],
    "face_search": ["faceId", "embedding"],
}


def _columns(conn, table: str) -> set[str] | None:
    """Spalten der Tabelle im aktuellen search_path, oder None, wenn es sie nicht gibt."""
    if conn.execute("SELECT to_regclass(%s)", (f'"{table}"',)).fetchone()[0] is None:
        return None
    rows = conn.execute(
        "SELECT attname FROM pg_attribute WHERE attrelid = to_regclass(%s) AND attnum > 0 AND NOT attisdropped",
        (f'"{table}"',),
    ).fetchall()
    return {r[0] for r in rows}


def _pick(conn, candidates: list[str], required: list[str]) -> tuple[str, set[str]]:
    for name in candidates:
        cols = _columns(conn, name)
        if cols is None:
            continue
        missing = [c for c in required if c not in cols]
        if missing:
            raise SchemaError.column(missing[0], name)
        return name, cols
    raise SchemaError.table(candidates[0])


def detect_schema(conn) -> Schema:
    face, face_cols = _pick(conn, ["asset_face", "asset_faces"], FACE_COLUMNS)
    asset, asset_cols = _pick(conn, ["asset", "assets"], REQUIRED["asset"])
    asset_date = next((c for c in ASSET_DATES if c in asset_cols), None)
    if asset_date is None:
        raise SchemaError.column("localDateTime", asset)
    person, person_cols = _pick(conn, ["person"], REQUIRED["person"])
    face_person = next((c for c in PERSON_REFERENCES if c in face_cols), None)
    if face_person is None:
        raise SchemaError.column("personGroupId", face)
    person_id = next((c for c in PERSON_IDS if c in person_cols), None)
    if person_id is None:
        raise SchemaError.column("personGroupId", person)
    face_search, _ = _pick(conn, ["face_search"], REQUIRED["face_search"])
    return Schema(face, asset, person, face_search,
                  face_has_deleted_at="deletedAt" in face_cols,
                  face_has_is_visible="isVisible" in face_cols,
                  face_person=face_person, person_id=person_id, asset_date=asset_date)
