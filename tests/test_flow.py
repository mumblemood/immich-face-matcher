"""Zusammenspiel: echte Abfragen + Aktionen gegen ein Immich, das die Test-Datenbank verändert."""
import json
import uuid

import httpx
import pytest

from app.actions import Actions
from app.immich_api import ImmichClient
from app.store import LocalStore
from app.suggest import suggest_for
from tests.conftest import OWNER, add_face, add_person, face_person_col, person_id_col, shape, unit_vec


def immich_backed_by(pg) -> ImmichClient:
    """Bildet die Immich-Schnittstelle nach, indem es die Test-Tabellen direkt ändert."""

    fp, pid_col = face_person_col(pg), person_id_col(pg)

    def handle(request: httpx.Request) -> httpx.Response:
        parts = request.url.path.split("/")[2:]          # ohne "", "api"
        body = json.loads(request.content) if request.content else {}
        if request.method == "PUT" and parts[0] == "faces":
            pg.execute(f'UPDATE asset_face SET "{fp}" = %s WHERE id = %s', (parts[1], body["id"]))
            return httpx.Response(200, json={})
        if request.method == "POST" and parts == ["people"]:
            pid = str(uuid.uuid4())
            if shape(pg) == "groups":
                pg.execute("INSERT INTO person_group (id) VALUES (%s)", (pid,))
            pg.execute(f'INSERT INTO person ("{pid_col}", "ownerId", name) VALUES (%s, %s, %s)',
                       (pid, OWNER, body["name"]))
            return httpx.Response(201, json={"id": pid})
        if request.method == "PUT" and parts[0] == "people":
            pg.execute(f'UPDATE person SET name = %s WHERE "{pid_col}" = %s', (body["name"], parts[1]))
            return httpx.Response(200, json={})
        if request.method == "GET" and parts[0] == "people":
            found = pg.execute(f'SELECT 1 FROM person WHERE "{pid_col}" = %s', (parts[1],)).fetchone()
            return httpx.Response(200 if found else 404, json={})
        if request.method == "DELETE" and parts[0] == "people":
            pg.execute(f'DELETE FROM person WHERE "{pid_col}" = %s', (parts[1],))
            return httpx.Response(204)
        return httpx.Response(500)

    return ImmichClient("http://immich", "k", transport=httpx.MockTransport(handle))


@pytest.fixture
def flow(pg, db, tmp_path):
    return Actions(db, immich_backed_by(pg), LocalStore(tmp_path / "s.db"))


def test_assigning_a_group_closes_it_and_undo_reopens_it(pg, db, flow):
    anna = add_person(pg, "Anna")
    add_face(pg, anna, unit_vec(0))
    group = add_person(pg)
    for _ in range(3):
        add_face(pg, group, unit_vec(0, 0.02))
    item = db.open_items(5, set())[0]
    assert [s.person_id for s in suggest_for(db, item)] == [anna]

    flow.assign("group", group, anna)
    assert db.open_items(5, set()) == [] and len(db.group_faces(anna)) == 4

    flow.undo()
    reopened = db.open_items(5, set())
    assert [(i.kind, i.id, i.face_count) for i in reopened] == [("group", group, 3)]
    assert len(db.group_faces(anna)) == 1


def test_undo_survives_immich_cleaning_up_the_empty_group(pg, db, flow):
    anna = add_person(pg, "Anna")
    group = add_person(pg)
    add_face(pg, group)
    flow.assign("group", group, anna)
    pg.execute(f'DELETE FROM person WHERE "{person_id_col(pg)}" = %s', (group,))   # Immichs nächtliches Aufräumen
    flow.undo()
    reopened = db.open_items(5, set())
    assert len(reopened) == 1 and reopened[0].kind == "group" and reopened[0].id != group


def test_single_face_assign_and_undo_reopens_as_group_of_one(pg, db, flow):
    anna = add_person(pg, "Anna")
    face, _ = add_face(pg)
    flow.assign("face", face, anna)
    assert db.count_open()["total"] == 0
    flow.undo()
    reopened = db.open_items(5, set())
    assert [(i.kind, i.face_count, i.samples[0].face_id) for i in reopened] == [("group", 1, face)]


def test_naming_a_group_makes_it_a_suggestion_for_the_next_face(pg, db, flow):
    group = add_person(pg)
    add_face(pg, group, unit_vec(3))
    probe, _ = add_face(pg, vec=unit_vec(3, 0.01))
    flow.new_person("group", group, "Opa Hans")
    items = db.open_items(5, set())
    assert [(i.kind, i.id) for i in items] == [("face", probe)]
    assert [s.person_id for s in suggest_for(db, items[0])] == [group]
    assert db.named_people("opa") == [(group, "Opa Hans")]
