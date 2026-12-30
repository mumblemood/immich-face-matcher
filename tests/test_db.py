from app.db import Relevance
from tests.conftest import OTHER, add_face, add_person, unit_vec


def test_groups_first_largest_first_then_faces(pg, db):
    g_small = add_person(pg)
    add_face(pg, g_small)
    g_big = add_person(pg)
    for _ in range(3):
        add_face(pg, g_big)
    f, _ = add_face(pg)
    items = db.open_items(10, set())
    assert [(i.kind, i.id, i.face_count) for i in items] == [
        ("group", g_big, 3), ("group", g_small, 1), ("face", f, 1)]


def test_limit_spans_groups_and_faces(pg, db):
    g = add_person(pg)
    add_face(pg, g)
    faces = sorted(add_face(pg)[0] for _ in range(3))
    assert [i.id for i in db.open_items(3, set())] == [g, faces[0], faces[1]]


def test_hidden_named_empty_and_foreign_are_not_open(pg, db):
    add_face(pg, add_person(pg, hidden=True))
    add_face(pg, add_person(pg, "Anna"))
    add_person(pg)                      # leere Gruppe
    add_face(pg, owner=OTHER)           # fremder Besitzer
    assert db.open_items(10, set()) == [] and db.count_open()["total"] == 0


def test_deleted_and_invisible_faces_are_ignored(pg, db):
    f1, a1 = add_face(pg)
    f2, _ = add_face(pg)
    f3, _ = add_face(pg)
    pg.execute('UPDATE asset SET "deletedAt" = now() WHERE id = %s', (a1,))
    pg.execute('UPDATE asset_face SET "deletedAt" = now() WHERE id = %s', (f2,))
    pg.execute('UPDATE asset_face SET "isVisible" = false WHERE id = %s', (f3,))
    assert db.open_items(10, set()) == []


def test_exclude_and_count_skipped(pg, db):
    f1, _ = add_face(pg)
    f2, _ = add_face(pg)
    assert [i.id for i in db.open_items(10, {("face", f1)})] == [f2]
    assert db.count_open({("face", f1)}) == {"groups": 0, "faces": 1, "total": 1}


def test_group_samples_capped_at_six(pg, db):
    g = add_person(pg)
    for _ in range(9):
        add_face(pg, g)
    item = db.open_items(1, set())[0]
    assert len(item.samples) == 6 and item.face_count == 9


def test_single_face_sample_is_itself(pg, db):
    f, a = add_face(pg)
    s = db.open_items(1, set())[0].samples
    assert [(x.face_id, x.asset_id) for x in s] == [(f, a)]


def test_neighbors_only_named_people_nearest_first(pg, db):
    anna = add_person(pg, "Anna")
    tom = add_person(pg, "Tom")
    unnamed = add_person(pg)
    add_face(pg, anna, unit_vec(0, 0.01))
    add_face(pg, tom, unit_vec(1))
    add_face(pg, unnamed, unit_vec(0))
    probe, _ = add_face(pg, vec=unit_vec(0))
    n = db.neighbors(probe)
    assert [p for p, _ in n] == [anna, tom] and n[0][1] < 0.05 < n[1][1]


def test_neighbors_skip_hidden_and_foreign_people(pg, db):
    add_face(pg, add_person(pg, "Versteckt", hidden=True), unit_vec(0))
    add_face(pg, add_person(pg, "Fremd", owner=OTHER), unit_vec(0), owner=OTHER)
    probe, _ = add_face(pg, vec=unit_vec(0))
    assert db.neighbors(probe) == []


def test_neighbors_without_embedding_is_empty(pg, db):
    add_face(pg, add_person(pg, "Anna"), unit_vec(0))
    f, _ = add_face(pg, vec=None)
    assert db.neighbors(f) == []


def test_group_faces_and_face_info(pg, db):
    g = add_person(pg)
    f1, a1 = add_face(pg, g)
    assert [(x.face_id, x.asset_id) for x in db.group_faces(g)] == [(f1, a1)]
    info = db.face(f1)
    assert (info.face_id, info.asset_id, info.person_id) == (f1, a1, g)
    assert (info.image_w, info.image_h, info.x1, info.y1, info.x2, info.y2) == (1000, 500, 400, 100, 600, 300)
    assert db.face("00000000-0000-0000-0000-00000000dead") is None
    assert db.face("kein-uuid") is None


def test_named_people_search(pg, db):
    a = add_person(pg, "Anna")
    add_person(pg, "Tom")
    add_person(pg)
    add_person(pg, "Annika", owner=OTHER)
    assert db.named_people("ann") == [(a, "Anna")]
    assert [n for _, n in db.named_people()] == ["Anna", "Tom"]


def test_search_treats_wildcards_literally(pg, db):
    add_person(pg, "Anna")
    assert db.named_people("%") == []


def test_person_names(pg, db):
    a = add_person(pg, "Anna")
    assert db.person_names([a]) == {a: "Anna"} and db.person_names([]) == {}


def test_group_item_finds_one_open_group(pg, db):
    g = add_person(pg)
    add_face(pg, g)
    named = add_person(pg, "Anna")
    add_face(pg, named)
    item = db.group_item(g)
    assert (item.kind, item.id, item.face_count, len(item.samples)) == ("group", g, 1, 1)
    assert db.group_item(named) is None and db.group_item("kein-uuid") is None


# --- Relevanz-Filter

def _group(pg, dates, same_asset=False):
    g = add_person(pg)
    asset = None
    for d in dates:
        _, a = add_face(pg, g, taken=d, asset=asset if same_asset else None)
        asset = a
    return g


def ids(db, rel):
    return [i.id for i in db.open_items(20, set(), rel)]


def test_no_filter_shows_everything(pg, db):
    g = _group(pg, ["2020-01-01"])
    f, _ = add_face(pg)
    assert ids(db, Relevance()) == [g, f] and ids(db, None) == [g, f]


def test_min_photos_counts_photos_not_faces(pg, db):
    three_photos = _group(pg, ["2020-01-01", "2020-01-01", "2020-01-02"])
    _group(pg, ["2020-01-01", "2020-01-01", "2020-01-01"], same_asset=True)   # 3 Gesichter, 1 Foto
    add_face(pg)
    assert ids(db, Relevance(min_photos=3)) == [three_photos]


def test_min_days_counts_distinct_days(pg, db):
    two_days = _group(pg, ["2020-01-01 08:00", "2020-01-01 20:00", "2020-01-02"])
    _group(pg, ["2020-01-01 08:00", "2020-01-01 20:00", "2020-01-01 23:00"])
    assert ids(db, Relevance(min_days=2)) == [two_days]


def test_min_months_is_span_between_oldest_and_newest(pg, db):
    long = _group(pg, ["2020-01-15", "2020-07-15"])
    _group(pg, ["2020-01-15", "2020-07-14"])                                   # einen Tag zu kurz
    assert ids(db, Relevance(min_months=6)) == [long]


def test_all_criteria_must_hold(pg, db):
    _group(pg, ["2020-01-01", "2021-01-01"])                                   # lang, aber nur 2 Fotos
    good = _group(pg, ["2020-01-01", "2020-06-01", "2021-01-01"])
    assert ids(db, Relevance(min_photos=3, min_days=2, min_months=12)) == [good]


def test_single_faces_count_as_one_photo_one_day_zero_months(pg, db):
    f, _ = add_face(pg)
    assert ids(db, Relevance(min_photos=1, min_days=1)) == [f]
    for rel in (Relevance(min_photos=2), Relevance(min_days=2), Relevance(min_months=1)):
        assert ids(db, rel) == []


def test_count_open_respects_filter(pg, db):
    _group(pg, ["2020-01-01", "2020-01-02"])
    _group(pg, ["2020-01-01"])
    add_face(pg)
    assert db.count_open() == {"groups": 2, "faces": 1, "total": 3}
    assert db.count_open(relevance=Relevance(min_photos=2)) == {"groups": 1, "faces": 0, "total": 1}


def test_group_item_ignores_the_filter(pg, db):
    g = _group(pg, ["2020-01-01"])
    assert db.group_item(g).id == g


# --- Bausteine für den Katalog

def test_group_stats_single_faces_and_embeddings(pg, db):
    g = add_person(pg)
    f1, a1 = add_face(pg, g, taken="2020-01-01 10:00")
    add_face(pg, g, taken="2020-03-01", asset=None)
    single, single_asset = add_face(pg, vec=unit_vec(4))
    [stat] = db.group_stats()
    assert (stat.id, stat.faces, stat.photos, stat.days) == (g, 2, 2, 2)
    assert (stat.first.month, stat.last.month) == (1, 3)
    assert db.group_stat(g) == stat and db.group_stat(single) is None
    assert [(r.face_id, r.asset_id) for r in db.single_faces()] == [(single, single_asset)]
    vectors = db.embeddings([single, "00000000-0000-0000-0000-00000000dead", "kein-uuid"])
    assert list(vectors) == [single] and len(vectors[single]) == 512 and vectors[single][4] == 1.0


def test_exemplar_faces_only_from_visible_named_people(pg, db):
    anna = add_person(pg, "Anna")
    faces = {add_face(pg, anna, unit_vec(i))[0] for i in range(4)}
    add_face(pg, anna, vec=None)                                   # ohne Vektor: kein Vergleichsgesicht
    add_face(pg, add_person(pg), unit_vec(9))                      # namenlos
    add_face(pg, add_person(pg, "Versteckt", hidden=True), unit_vec(9))
    add_face(pg, add_person(pg, "Fremd", owner=OTHER), unit_vec(9), owner=OTHER)
    rows = db.exemplar_faces(3)
    assert len(rows) == 3 and {p for p, _ in rows} == {anna} and {f for _, f in rows} <= faces
    assert len(db.exemplar_faces(10)) == 4
