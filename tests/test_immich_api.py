import json

import httpx
import pytest

from app.immich_api import ImmichClient, ImmichError


def make(handler):
    seen = []

    def wrapped(request):
        seen.append(request)
        return handler(request)

    return ImmichClient("http://immich:2283", "KEY", transport=httpx.MockTransport(wrapped)), seen


def test_me_sends_key_and_returns_id():
    api, seen = make(lambda r: httpx.Response(200, json={"id": "u1"}))
    assert api.me() == "u1"
    assert seen[0].method == "GET" and seen[0].url.path == "/api/users/me"
    assert seen[0].headers["x-api-key"] == "KEY"


def test_reassign_face():
    api, seen = make(lambda r: httpx.Response(200, json={}))
    api.reassign_face("f1", "p1")
    # Immich erwartet die Person im Pfad und das Gesicht im Body
    assert (seen[0].method, seen[0].url.path) == ("PUT", "/api/faces/p1")
    assert json.loads(seen[0].content) == {"id": "f1"}


def test_create_and_rename_person():
    api, seen = make(lambda r: httpx.Response(201, json={"id": "p9"}))
    assert api.create_person("Opa") == "p9"
    assert (seen[0].method, seen[0].url.path, json.loads(seen[0].content)) == ("POST", "/api/people", {"name": "Opa"})
    api.rename_person("p9", "")
    assert (seen[1].method, seen[1].url.path, json.loads(seen[1].content)) == ("PUT", "/api/people/p9", {"name": ""})


def test_person_exists():
    api, _ = make(lambda r: httpx.Response(200, json={"id": "p"}))
    assert api.person_exists("p") is True
    for status in (400, 404):
        api, _ = make(lambda r, s=status: httpx.Response(s, json={}))
        assert api.person_exists("p") is False
    api, _ = make(lambda r: httpx.Response(500))
    with pytest.raises(ImmichError):
        api.person_exists("p")


def test_delete_person_swallows_errors():
    api, seen = make(lambda r: httpx.Response(500))
    api.delete_person("p1")
    assert (seen[0].method, seen[0].url.path) == ("DELETE", "/api/people/p1")


def test_images():
    api, seen = make(lambda r: httpx.Response(200, content=b"JPG"))
    assert api.asset_preview("a1") == b"JPG" and api.person_thumbnail("p1") == b"JPG"
    assert seen[0].url.path == "/api/assets/a1/thumbnail" and seen[0].url.params["size"] == "preview"
    assert seen[1].url.path == "/api/people/p1/thumbnail"


def test_missing_image_is_404_error():
    api, _ = make(lambda r: httpx.Response(404))
    with pytest.raises(ImmichError) as e:
        api.asset_preview("a1")
    assert e.value.status == 404


def test_http_error_carries_status():
    api, _ = make(lambda r: httpx.Response(500, text="boom"))
    with pytest.raises(ImmichError) as e:
        api.reassign_face("f1", "p1")
    assert e.value.status == 500


def test_network_error_has_no_status():
    def down(request):
        raise httpx.ConnectError("refused")

    api, _ = make(down)
    with pytest.raises(ImmichError) as e:
        api.me()
    assert e.value.status is None


def test_non_json_answer_is_an_immich_error():
    api, _ = make(lambda r: httpx.Response(200, text="<html>kein Immich</html>"))
    with pytest.raises(ImmichError):
        api.me()
