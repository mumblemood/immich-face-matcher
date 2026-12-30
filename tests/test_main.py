from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.db import FaceRef, Item
from app.images import ImageCache
from app.main import StartupError, create_app, fixed_context
from app.store import LocalStore
from tests.fakes import FakeApi, FakeCatalog, FakeDB
from tests.test_images import INFO, make_jpeg


@pytest.fixture
def fakes(tmp_path):
    db = FakeDB()
    return SimpleNamespace(db=db, api=FakeApi(), store=LocalStore(tmp_path / "s.db"),
                           cache=ImageCache(tmp_path / "crops"), catalog=FakeCatalog(db))


@pytest.fixture
def client(fakes):
    return TestClient(create_app(fixed_context(fakes.db, fakes.api, fakes.store, fakes.cache, fakes.catalog)))


@pytest.fixture
def broken_client():
    def fail():
        raise StartupError("Tabelle face_search fehlt", code="db_missing_table", params={"table": "face_search"})

    return TestClient(create_app(fail))


def test_health_ok(client):
    assert client.get("/api/health").json() == {"ok": True}


def test_items_carry_named_suggestions(client, fakes):
    fakes.db.items = [Item("face", "f1", 1, [FaceRef("f1", "a1")])]
    fakes.db.neigh["f1"] = [("anna", 0.1)]
    fakes.db.names = {"anna": "Anna"}
    assert client.get("/api/items").json() == [{
        "kind": "face", "id": "f1", "face_count": 1,
        "samples": [{"face_id": "f1", "asset_id": "a1"}],
        "suggestions": [{"person_id": "anna", "name": "Anna", "percent": 90}]}]


def test_item_without_suggestions_is_still_listed(client, fakes):            # Review Focus 4
    fakes.db.items = [Item("face", "f1", 1, [FaceRef("f1", "a1")])]
    assert client.get("/api/items").json()[0]["suggestions"] == []


def test_exclude_and_skipped_are_passed_to_db(client, fakes):
    client.post("/api/skip", json={"kind": "face", "id": "f9"})
    client.get("/api/items?exclude=group:g1")
    assert fakes.db.last_exclude == {("group", "g1"), ("face", "f9")}
    client.get("/api/items?include_skipped=true")
    assert fakes.db.last_exclude == set()


def test_stats_separate_open_and_skipped(client, fakes):
    fakes.db.items = [Item("group", "g1", 3, []), Item("face", "f1", 1, []), Item("face", "f2", 1, [])]
    client.post("/api/skip", json={"kind": "face", "id": "f2"})
    assert client.get("/api/stats").json() == {"groups": 1, "faces": 1, "total": 2, "skipped": 1, "hidden": 0}
    client.post("/api/skipped/clear")
    assert client.get("/api/stats").json()["skipped"] == 0


def test_people_search(client, fakes):
    fakes.db.names = {"p1": "Anna", "p2": "Tom"}
    assert client.get("/api/people?q=an").json() == [{"id": "p1", "name": "Anna"}]


def test_assign_calls_immich(client, fakes):
    r = client.post("/api/assign", json={"kind": "face", "id": "f1", "person_id": "anna"})
    assert r.status_code == 200 and "action_id" in r.json()
    assert fakes.api.calls == [("reassign_face", "f1", "anna")]


def test_assign_failure_is_502_with_message(client, fakes):                  # Review Focus 1
    fakes.api.fail_on = ("reassign_face", "f1")
    r = client.post("/api/assign", json={"kind": "face", "id": "f1", "person_id": "anna"})
    assert r.status_code == 502 and "Immich" in r.json()["error"]
    assert fakes.store.last() is None


def test_assign_rejects_unknown_kind(client, fakes):
    r = client.post("/api/assign", json={"kind": "person", "id": "f1", "person_id": "anna"})
    assert r.status_code == 422 and "error" in r.json() and fakes.api.calls == []


def test_new_person(client, fakes):
    r = client.post("/api/new-person", json={"kind": "face", "id": "f1", "name": "Lisa"})
    assert r.json()["person_id"] == "new-1"


def test_new_person_blank_is_422(client):
    r = client.post("/api/new-person", json={"kind": "face", "id": "f1", "name": " "})
    assert r.status_code == 422 and r.json()["error"] == "Name fehlt"


def test_undo_roundtrip(client, fakes):
    client.post("/api/assign", json={"kind": "face", "id": "f1", "person_id": "anna"})
    assert client.post("/api/undo").json() == {"undone": True, "kind": "face", "id": "f1",
                                                 "reopened": {"kind": "group", "id": "new-1"}}
    assert fakes.catalog.calls[-2:] == [("unlearn", ("face", "f1")), ("reopen", "new-1")]
    assert client.post("/api/undo").json() == {"undone": False}


def test_undo_failure_is_502(client, fakes):
    client.post("/api/assign", json={"kind": "face", "id": "f1", "person_id": "anna"})
    fakes.api.fail_on = ("create_person",)
    assert client.post("/api/undo").status_code == 502


def test_crop_is_served_and_cached(client, fakes):
    fakes.db.faces["f1"] = INFO
    fakes.api.images["a"] = make_jpeg(500, 250)
    r = client.get("/api/face/f1/crop.jpg")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert "max-age=86400" in r.headers["cache-control"]
    fakes.api.images.clear()
    assert client.get("/api/face/f1/crop.jpg").status_code == 200       # aus dem Zwischenspeicher


def test_photo_is_not_cached_by_browser(client, fakes):
    fakes.db.faces["f1"] = INFO
    fakes.api.images["a"] = make_jpeg(500, 250)
    r = client.get("/api/face/f1/photo.jpg")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"


def test_missing_preview_gives_404(client, fakes):                           # Review Focus 5
    fakes.db.faces["f1"] = INFO
    fakes.api.missing_assets.add("a")
    assert client.get("/api/face/f1/crop.jpg").status_code == 404
    assert client.get("/api/face/unbekannt/crop.jpg").status_code == 404


def test_unreadable_preview_gives_404(client, fakes):
    fakes.db.faces["f1"] = INFO
    fakes.api.images["a"] = b"kein bild"
    assert client.get("/api/face/f1/crop.jpg").status_code == 404


def test_person_thumb(client, fakes):
    fakes.api.images["p1"] = b"JPG"
    assert client.get("/api/person/p1/thumb.jpg").content == b"JPG"
    assert client.get("/api/person/p2/thumb.jpg").status_code == 404


def test_startup_failure_reports_via_health(broken_client):                  # Review Focus 2
    expected = {"error": "Tabelle face_search fehlt", "code": "db_missing_table", "params": {"table": "face_search"}}
    assert broken_client.get("/api/health").json() == {"ok": False, **expected}
    r = broken_client.get("/api/items")
    assert r.status_code == 503 and r.json() == expected


def test_index_page_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]


def test_context_is_retried_after_a_failed_start():
    from app.main import RetryingContext
    attempts = []

    def build():
        attempts.append(1)
        if len(attempts) == 1:
            raise StartupError("Immich ist nicht erreichbar")
        return "ctx"

    provider = RetryingContext(build, min_interval=0)
    with pytest.raises(StartupError):
        provider()
    assert provider() == "ctx" and provider() == "ctx" and len(attempts) == 2


def test_failed_start_is_not_retried_on_every_request():
    from app.main import RetryingContext
    attempts = []

    def build():
        attempts.append(1)
        raise StartupError("kaputt")

    provider = RetryingContext(build, min_interval=60)
    for _ in range(3):
        with pytest.raises(StartupError, match="kaputt"):
            provider()
    assert len(attempts) == 1


def test_first_puts_the_reopened_group_at_the_front(client, fakes):
    fakes.db.items = [Item("group", "big", 9, []), Item("group", "small", 1, [])]
    ids = [i["id"] for i in client.get("/api/items?first=group:small").json()]
    assert ids == ["small", "big"]
    assert [i["id"] for i in client.get("/api/items?first=group:weg").json()] == ["big", "small"]


def test_settings_roundtrip(client):
    assert client.get("/api/settings").json() == {"min_photos": 0, "min_days": 0, "min_months": 0}
    r = client.put("/api/settings", json={"min_photos": 5, "min_days": 3, "min_months": 6})
    assert r.status_code == 200 and r.json() == {"min_photos": 5, "min_days": 3, "min_months": 6}
    assert client.get("/api/settings").json()["min_days"] == 3


def test_settings_reject_nonsense(client):
    for bad in ({"min_photos": -1, "min_days": 0, "min_months": 0}, {"min_photos": "viele", "min_days": 0, "min_months": 0},
                {"min_photos": 1}):
        assert client.put("/api/settings", json=bad).status_code == 422
    assert client.get("/api/settings").json()["min_photos"] == 0


def test_items_apply_the_saved_filter_unless_asked_not_to(client, fakes):
    fakes.db.items = [Item("group", "wichtig", 9, []), Item("group", "zufall", 1, [])]
    fakes.db.irrelevant = {"zufall"}
    client.put("/api/settings", json={"min_photos": 5, "min_days": 0, "min_months": 0})
    assert [i["id"] for i in client.get("/api/items").json()] == ["wichtig"]
    assert fakes.db.last_relevance.min_photos == 5
    assert [i["id"] for i in client.get("/api/items?include_irrelevant=true").json()] == ["wichtig", "zufall"]


def test_stats_report_how_many_are_hidden_by_the_filter(client, fakes):
    fakes.db.items = [Item("group", "wichtig", 9, []), Item("group", "zufall", 1, []), Item("face", "f", 1, [])]
    fakes.db.irrelevant = {"zufall", "f"}
    assert client.get("/api/stats").json() == {"groups": 2, "faces": 1, "total": 3, "skipped": 0, "hidden": 0}
    client.put("/api/settings", json={"min_photos": 2, "min_days": 0, "min_months": 0})
    assert client.get("/api/stats").json() == {"groups": 1, "faces": 0, "total": 1, "skipped": 0, "hidden": 2}


def test_errors_carry_codes_for_translation(client, fakes):
    fakes.api.fail_on = ("reassign_face", "f1")
    r = client.post("/api/assign", json={"kind": "face", "id": "f1", "person_id": "anna"})
    assert r.json()["code"] == "save_failed"
    r = client.post("/api/new-person", json={"kind": "face", "id": "f2", "name": " "})
    assert r.json()["code"] == "name_missing"
    r = client.post("/api/assign", json={"kind": "unsinn", "id": "f1", "person_id": "anna"})
    assert r.json()["code"] == "invalid_request"
    assert client.get("/api/face/unbekannt/crop.jpg").json()["code"] == "image_missing"


# --- Katalog: Ladezustand und Nachführen

def test_status_reports_loading_progress(client, fakes):
    assert client.get("/api/status").json() == {"ready": True, "phase": "ready", "done": 0, "total": 0}
    fakes.catalog.is_ready = False
    fakes.catalog.progress = {"phase": "people", "done": 120, "total": 300}
    assert client.get("/api/status").json() == {"ready": False, "phase": "people", "done": 120, "total": 300}


def test_while_loading_items_and_stats_say_so(client, fakes):
    fakes.catalog.is_ready = False
    fakes.catalog.progress = {"phase": "groups", "done": 0, "total": 0}
    for path in ("/api/items", "/api/stats"):
        r = client.get(path)
        assert r.status_code == 503 and r.json()["code"] == "loading"
    assert client.get("/api/health").json() == {"ok": True}
    assert client.get("/api/settings").status_code == 200


def test_assign_updates_the_catalog(client, fakes):
    fakes.db.groups["g"] = ["f1", "f2"]
    client.post("/api/assign", json={"kind": "group", "id": "g", "person_id": "anna"})
    assert fakes.catalog.calls == [("forget", "group", "g"), ("learn", "anna", ["f1", "f2"], ("group", "g"), None)]


def test_failed_assign_leaves_the_catalog_alone(client, fakes):
    fakes.api.fail_on = ("reassign_face", "f1")
    client.post("/api/assign", json={"kind": "face", "id": "f1", "person_id": "anna"})
    assert fakes.catalog.calls == []


def test_new_person_teaches_the_catalog_the_name(client, fakes):
    fakes.db.groups["g"] = ["f1"]
    client.post("/api/new-person", json={"kind": "group", "id": "g", "name": "Opa"})
    assert fakes.catalog.calls == [("forget", "group", "g"), ("learn", "g", ["f1"], ("group", "g"), "Opa")]


def test_undoing_a_name_removes_the_person_from_suggestions(client, fakes):
    fakes.db.groups["g"] = ["f1"]
    client.post("/api/new-person", json={"kind": "group", "id": "g", "name": "Opa"})
    fakes.catalog.calls.clear()
    client.post("/api/undo")
    assert fakes.catalog.calls == [("unlearn", ("group", "g")), ("drop_person", "g"), ("reopen", "g")]


def test_undoing_a_created_person_removes_it_too(client, fakes):
    client.post("/api/new-person", json={"kind": "face", "id": "f1", "name": "Lisa"})
    fakes.catalog.calls.clear()
    client.post("/api/undo")
    assert fakes.catalog.calls == [("unlearn", ("face", "f1")), ("drop_person", "new-1"), ("reopen", "new-2")]


def test_warm_up_builds_the_context_right_away_and_survives_failure():
    from app.main import warm_up
    calls = []

    def ok():
        calls.append("ok")

    def broken():
        calls.append("broken")
        raise StartupError("Immich schläft noch")

    warm_up(ok).join(2)
    warm_up(broken).join(2)
    assert calls == ["ok", "broken"]


def test_page_and_scripts_are_never_served_stale(client):
    """Ein Handy darf nach einem Update nicht altes Skript mit neuer Seite mischen."""
    import re
    page = client.get("/")
    assert page.headers["cache-control"] == "no-cache"
    urls = re.findall(r'(?:src|href)="(/static/[^"]+)"', page.text)
    assert len(urls) == 3 and all(re.search(r"\?v=[0-9a-f]{8,}$", u) for u in urls)
    assert len({u.split("?v=")[1] for u in urls}) == 1
    for url in urls:
        r = client.get(url)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
