import pytest

from app.schema import SchemaError, detect_schema


def test_detects_v2_names(pg):
    s = detect_schema(pg)
    assert (s.face, s.asset, s.person, s.face_search) == ("asset_face", "asset", "person", "face_search")
    assert s.face_has_deleted_at is True and s.face_has_is_visible is True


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
