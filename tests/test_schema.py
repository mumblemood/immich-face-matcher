import pytest

from app.schema import SchemaError, detect_schema
from tests.conftest import shape


def test_detects_v2_names(pg):
    s = detect_schema(pg)
    assert (s.face, s.asset, s.person, s.face_search) == ("asset_face", "asset", "person", "face_search")
    assert s.face_has_deleted_at is True and s.face_has_is_visible is True


def test_detects_how_people_are_referenced(pg):
    s = detect_schema(pg)
    if shape(pg) == "groups":
        assert (s.face_person, s.person_id) == ("personGroupId", "personGroupId")
    else:
        assert (s.face_person, s.person_id) == ("personId", "id")


def test_face_without_any_person_reference_is_named(pg):
    column = "personGroupId" if shape(pg) == "groups" else "personId"
    pg.execute(f'ALTER TABLE asset_face DROP COLUMN "{column}"')
    with pytest.raises(SchemaError, match="personGroupId"):
        detect_schema(pg)


def test_detects_old_plural_names(pg):
    pg.execute("ALTER TABLE asset_face RENAME TO asset_faces")
    pg.execute("ALTER TABLE asset RENAME TO assets")
    s = detect_schema(pg)
    assert (s.face, s.asset) == ("asset_faces", "assets")


def test_optional_columns_may_be_missing(pg):
    pg.execute('ALTER TABLE asset_face DROP COLUMN "isVisible", DROP COLUMN "deletedAt"')
    s = detect_schema(pg)
    assert s.face_has_deleted_at is False and s.face_has_is_visible is False


def test_unknown_schema_raises_readable_error(pg):
    pg.execute("DROP TABLE face_search")
    with pytest.raises(SchemaError, match="face_search"):
        detect_schema(pg)


def test_missing_required_column_is_named(pg):
    pg.execute('ALTER TABLE asset_face DROP COLUMN "boundingBoxX1"')
    with pytest.raises(SchemaError, match="boundingBoxX1"):
        detect_schema(pg)


def test_detects_photo_date_column(pg):
    assert detect_schema(pg).asset_date == "localDateTime"
    pg.execute('ALTER TABLE asset RENAME COLUMN "localDateTime" TO "fileCreatedAt"')
    assert detect_schema(pg).asset_date == "fileCreatedAt"
    pg.execute('ALTER TABLE asset DROP COLUMN "fileCreatedAt"')
    with pytest.raises(SchemaError, match="localDateTime"):
        detect_schema(pg)


def test_schema_errors_carry_codes_for_translation(pg):
    pg.execute('ALTER TABLE asset_face DROP COLUMN "boundingBoxX1"')
    with pytest.raises(SchemaError) as e:
        detect_schema(pg)
    assert e.value.code == "db_missing_column"
    assert e.value.params == {"column": "boundingBoxX1", "table": "asset_face"}
    pg.execute("DROP TABLE face_search")
    pg.execute('ALTER TABLE asset_face ADD COLUMN "boundingBoxX1" int')
    with pytest.raises(SchemaError) as e:
        detect_schema(pg)
    assert (e.value.code, e.value.params) == ("db_missing_table", {"table": "face_search"})
