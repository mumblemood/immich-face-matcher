"""Der Katalog hält offene Einträge und Vergleichsgesichter im Speicher.

Die direkten Abfragen in app.db dienen hier als Referenz: beide müssen dasselbe liefern.
"""
from datetime import datetime, timezone

import pytest

from app.catalog import Catalog, add_months
from app.db import Relevance
from tests.conftest import OTHER, add_face, add_person, person_id_col, unit_vec


def loaded(db, **kwargs) -> Catalog:
    catalog = Catalog(db, **kwargs)
    catalog.load()
    return catalog


def key(items):
    return [(i.kind, i.id, i.face_count, [(s.face_id, s.asset_id) for s in i.samples]) for i in items]


def test_add_months_clamps_like_postgres():
    d = lambda *a: datetime(*a, tzinfo=timezone.utc)
    assert add_months(d(2020, 1, 15), 6) == d(2020, 7, 15)
    assert add_months(d(2020, 1, 31), 1) == d(2020, 2, 29)
    assert add_months(d(2019, 11, 30), 3) == d(2020, 2, 29)
    assert add_months(d(2020, 5, 1), 0) == d(2020, 5, 1)


@pytest.fixture
def library(pg):
    """Ein paar Gruppen mit unterschiedlicher Größe und Zeitspanne, dazu Einzelgesichter."""
    groups = {}
    for name, dates in {"lang": ["2020-01-15", "2020-07-15", "2021-03-01"], "kurz": ["2020-01-15", "2020-01-16"],
                        "eintag": ["2020-05-01 08:00", "2020-05-01 21:00"], "eins": ["2022-02-02"]}.items():
        groups[name] = add_person(pg)
        for d in dates:
            add_face(pg, groups[name], taken=d)
    add_face(pg, add_person(pg, hidden=True))
    add_face(pg, add_person(pg, "Anna"))
    add_face(pg, owner=OTHER)
    singles = sorted(add_face(pg)[0] for _ in range(3))
    return groups, singles


RELEVANCES = [None, Relevance(), Relevance(min_photos=2), Relevance(min_photos=3), Relevance(min_days=2),
              Relevance(min_months=1), Relevance(min_months=6), Relevance(min_photos=2, min_days=2, min_months=12),
              Relevance(min_photos=1, min_days=1)]


@pytest.mark.parametrize("relevance", RELEVANCES)
def test_open_items_match_the_direct_query(db, library, relevance):
    groups, singles = library
    catalog = loaded(db)
    for limit in (1, 3, 20):
        for exclude in (set(), {("group", groups["lang"]), ("face", singles[0])}):
            assert key(catalog.open_items(limit, exclude, relevance)) == key(db.open_items(limit, exclude, relevance))


@pytest.mark.parametrize("relevance", RELEVANCES)
def test_counts_match_the_direct_query(db, library, relevance):
    groups, singles = library
    catalog = loaded(db)
    for skipped in (frozenset(), {("group", groups["kurz"]), ("face", singles[1])}):
        assert catalog.count_open(skipped, relevance) == db.count_open(skipped, relevance)


def test_group_item_from_memory(db, library):
    groups, _ = library
    catalog = loaded(db)
    assert catalog.group_item(groups["lang"]).face_count == 3 and catalog.group_item("unbekannt") is None


def test_suggests_the_nearest_named_person_first(pg, db):
    anna = add_person(pg, "Anna")
    tom = add_person(pg, "Tom")
    add_face(pg, anna, unit_vec(0, 0.02))
    add_face(pg, tom, unit_vec(1))
    add_face(pg, add_person(pg, "Versteckt", hidden=True), unit_vec(0))
    group = add_person(pg)
    add_face(pg, group, unit_vec(0))
    catalog = loaded(db)
    item = catalog.open_items(1, set())[0]
    [suggestions] = catalog.suggest_many([item])
    assert [s.person_id for s in suggestions] == [anna, tom]
    assert suggestions[0].percent >= 99 and suggestions[1].percent == 0
    assert catalog.name(anna) == "Anna"


def test_no_suggestions_without_named_people_or_embedding(pg, db):
    add_face(pg)
    catalog = loaded(db)
    assert catalog.suggest_many(catalog.open_items(5, set())) == [[]]
    add_face(pg, add_person(pg, "Anna"), unit_vec(0))
    add_face(pg, vec=None)
    catalog.load()
    results = catalog.suggest_many(catalog.open_items(5, set()))
    assert sorted(len(r) for r in results) == [0, 1]


def test_exemplars_per_person_are_capped(pg, db):
    anna = add_person(pg, "Anna")
    for i in range(12):
        add_face(pg, anna, unit_vec(i))
    assert loaded(db, max_exemplars=5).exemplar_count() == 5
    assert loaded(db, max_exemplars=40).exemplar_count() == 12


def test_forget_learn_unlearn_and_reopen(pg, db):
    anna = add_person(pg, "Anna")
    add_face(pg, anna, unit_vec(0))
    group = add_person(pg)
    g_face, _ = add_face(pg, group, unit_vec(7))
    probe, _ = add_face(pg, vec=unit_vec(7, 0.01))
    catalog = loaded(db)

    catalog.forget("group", group)
    assert [i.id for i in catalog.open_items(5, set())] == [probe]
    assert catalog.count_open()["groups"] == 0

    catalog.learn(group, [g_face], source=("group", group), name="Opa")      # Gruppe wurde benannt
    [suggestions] = catalog.suggest_many(catalog.open_items(5, set()))
    assert suggestions[0].person_id == group and catalog.name(group) == "Opa"

    catalog.unlearn(("group", group))
    catalog.drop_person(group)
    [suggestions] = catalog.suggest_many(catalog.open_items(5, set()))
    assert [s.person_id for s in suggestions] == [anna]

    catalog.reopen(group)
    assert [i.id for i in catalog.open_items(5, set())] == [group, probe]


def test_status_reports_progress_and_readiness(pg, db):
    add_face(pg, add_person(pg, "Anna"), unit_vec(0))
    catalog = Catalog(db)
    assert catalog.status() == {"ready": False, "phase": "waiting", "done": 0, "total": 0}
    seen = []
    catalog.load(on_progress=lambda: seen.append(catalog.status()["phase"]))
    assert seen[0] == "groups" and "faces" in seen and "people" in seen
    assert catalog.status() == {"ready": True, "phase": "ready", "done": 0, "total": 0}


def test_a_failed_reload_keeps_the_old_data(pg, db):
    add_face(pg)
    catalog = loaded(db)
    pg.execute(f'ALTER TABLE person RENAME COLUMN "{person_id_col(pg)}" TO kaputt')
    with pytest.raises(Exception):
        catalog.load()
    assert catalog.status()["ready"] is True and catalog.count_open()["faces"] == 1
