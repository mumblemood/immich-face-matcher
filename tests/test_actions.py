from types import SimpleNamespace

import pytest

from app.actions import Actions
from app.immich_api import ImmichError
from app.store import LocalStore
from tests.fakes import FakeApi, FakeDB


@pytest.fixture
def env(tmp_path):
    db, api, store = FakeDB(), FakeApi(), LocalStore(tmp_path / "s.db")
    return SimpleNamespace(db=db, api=api, store=store, actions=Actions(db, api, store))


def test_assign_single_face_calls_api_and_records(env):
    aid = env.actions.assign("face", "f1", "anna")
    assert env.api.calls == [("reassign_face", "f1", "anna")]
    assert env.store.last().id == aid
    assert env.store.last().faces == [{"face_id": "f1", "prev_person_id": None}]


def test_assign_group_moves_every_face(env):
    env.db.groups["g"] = ["f1", "f2", "f3"]
    env.actions.assign("group", "g", "anna")
    assert [c[1] for c in env.api.calls] == ["f1", "f2", "f3"]
    assert all(f["prev_person_id"] == "g" for f in env.store.last().faces)


def test_failed_assign_records_nothing_and_rolls_back_group(env):          # Review Focus 1
    env.db.groups["g"] = ["f1", "f2"]
    env.api.fail_on = ("reassign_face", "f2")
    with pytest.raises(ImmichError):
        env.actions.assign("group", "g", "anna")
    assert env.store.last() is None and env.api.calls[-1] == ("reassign_face", "f1", "g")


def test_failed_single_assign_records_nothing(env):
    env.api.fail_on = ("reassign_face", "f1")
    with pytest.raises(ImmichError):
        env.actions.assign("face", "f1", "anna")
    assert env.store.last() is None


def test_double_assign_is_idempotent(env):
    a = env.actions.assign("face", "f1", "anna")
    b = env.actions.assign("face", "f1", "anna")
    assert a == b and len(env.api.calls) == 1


def test_unknown_kind_is_rejected(env):
    with pytest.raises(ValueError):
        env.actions.assign("person", "x", "anna")
    assert env.api.calls == []


def test_undo_group_returns_faces_to_original_group(env):
    env.db.groups["g"] = ["f1", "f2"]
    env.actions.assign("group", "g", "anna")
    env.api.calls.clear()
    assert env.actions.undo() == {"kind": "group", "item_id": "g", "reopened": "g", "type": "assign", "target": "anna"}
    assert env.api.calls == [("person_exists", "g"), ("reassign_face", "f1", "g"), ("reassign_face", "f2", "g")]
    assert env.store.last() is None


def test_undo_when_original_group_was_cleaned_up_creates_new_one(env):     # Review Focus 3
    env.db.groups["g"] = ["f1"]
    env.actions.assign("group", "g", "anna")
    env.api.missing_people.add("g")
    env.api.calls.clear()
    env.actions.undo()
    assert env.api.calls == [("person_exists", "g"), ("create_person", ""), ("reassign_face", "f1", "new-1")]


def test_undo_single_face_goes_to_fresh_unnamed_person(env):
    env.actions.assign("face", "f1", "anna")
    env.api.calls.clear()
    env.actions.undo()
    assert env.api.calls == [("create_person", ""), ("reassign_face", "f1", "new-1")]


def test_failed_undo_keeps_the_entry(env):
    aid = env.actions.assign("face", "f1", "anna")
    env.api.fail_on = ("reassign_face", "f1")
    with pytest.raises(ImmichError):
        env.actions.undo()
    assert env.store.last().id == aid


def test_undo_goes_back_step_by_step(env):
    env.actions.assign("face", "f1", "anna")
    env.actions.assign("face", "f2", "tom")
    assert env.actions.undo()["item_id"] == "f2"
    assert env.actions.undo()["item_id"] == "f1"
    assert env.actions.undo() is None


def test_new_person_for_group_renames_and_undo_clears_name(env):
    aid, pid = env.actions.new_person("group", "g", "  Opa Hans ")
    assert pid == "g" and env.api.calls == [("rename_person", "g", "Opa Hans")]
    env.actions.undo()
    assert env.api.calls[-1] == ("rename_person", "g", "")


def test_new_person_for_single_face_creates_assigns_and_undo_removes(env):
    aid, pid = env.actions.new_person("face", "f1", "Lisa")
    assert pid == "new-1"
    assert env.api.calls == [("create_person", "Lisa"), ("reassign_face", "f1", "new-1")]
    env.api.calls.clear()
    env.actions.undo()
    assert env.api.calls == [("create_person", ""), ("reassign_face", "f1", "new-2"), ("delete_person", "new-1")]


def test_new_person_failure_cleans_up_created_person(env):
    env.api.fail_on = ("reassign_face", "f1")
    with pytest.raises(ImmichError):
        env.actions.new_person("face", "f1", "Lisa")
    assert env.api.calls[-1] == ("delete_person", "new-1") and env.store.last() is None


def test_new_person_blank_name_rejected(env):
    with pytest.raises(ValueError):
        env.actions.new_person("face", "f1", "   ")


def test_undo_with_nothing_returns_none(env):
    assert env.actions.undo() is None


def test_undo_reports_the_group_the_faces_went_back_to(env):
    env.actions.assign("face", "f1", "anna")
    assert env.actions.undo() == {"kind": "face", "item_id": "f1", "reopened": "new-1", "type": "assign", "target": "anna"}


def test_undo_of_naming_reports_the_group(env):
    env.actions.new_person("group", "g", "Opa")
    assert env.actions.undo()["reopened"] == "g"


def test_undo_skips_faces_that_no_longer_exist(env):
    env.db.groups["g"] = ["f1", "f2"]
    env.actions.assign("group", "g", "anna")
    env.api.gone_faces.add("f1")
    env.api.calls.clear()
    assert env.actions.undo()["reopened"] == "g"
    assert ("reassign_face", "f2", "g") in env.api.calls and env.store.last() is None


def test_undo_does_not_block_when_the_only_face_is_gone(env):
    env.actions.assign("face", "f1", "anna")
    env.actions.assign("face", "f2", "tom")
    env.api.gone_faces.add("f2")
    assert env.actions.undo() == {"kind": "face", "item_id": "f2", "reopened": None, "type": "assign", "target": "tom"}
    assert env.api.calls[-1] == ("delete_person", "new-1")      # die leere Ersatzgruppe wird wieder entfernt
    assert env.actions.undo()["item_id"] == "f1"
