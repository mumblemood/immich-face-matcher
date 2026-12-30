from app.store import LocalStore


def face(i):
    return [{"face_id": f"f{i}", "prev_person_id": None}]


def test_skip_roundtrip(tmp_path):
    s = LocalStore(tmp_path / "s.db")
    s.skip("face", "f1")
    s.skip("face", "f1")
    assert s.skipped() == {("face", "f1")}
    s.clear_skipped()
    assert s.skipped() == set()


def test_actions_are_a_stack_capped_at_50(tmp_path):
    s = LocalStore(tmp_path / "s.db")
    ids = [s.record("face", f"f{i}", "assign", "p", face(i)) for i in range(55)]
    last = s.last()
    assert last.id == ids[-1] and last.faces[0]["face_id"] == "f54"
    assert (last.kind, last.item_id, last.type, last.target_person_id) == ("face", "f54", "assign", "p")
    s.remove(ids[-1])
    assert s.last().id == ids[-2]
    assert not s.already_done("face", "f0") and s.already_done("face", "f10")


def test_find_returns_action_id_for_item(tmp_path):
    s = LocalStore(tmp_path / "s.db")
    a = s.record("group", "g1", "assign", "p", face(1))
    assert s.find("group", "g1").id == a and s.find("face", "g1") is None


def test_empty_store_has_no_last(tmp_path):
    assert LocalStore(tmp_path / "s.db").last() is None


def test_persists_across_instances(tmp_path):
    LocalStore(tmp_path / "s.db").skip("group", "g")
    assert LocalStore(tmp_path / "s.db").skipped() == {("group", "g")}


def test_creates_missing_directory(tmp_path):
    LocalStore(tmp_path / "neu" / "s.db").skip("face", "f")


def test_relevance_defaults_to_off_and_persists(tmp_path):
    s = LocalStore(tmp_path / "s.db")
    assert s.relevance() == {"min_photos": 0, "min_days": 0, "min_months": 0}
    s.set_relevance({"min_photos": 5, "min_days": 3, "min_months": 6})
    assert LocalStore(tmp_path / "s.db").relevance() == {"min_photos": 5, "min_days": 3, "min_months": 6}
