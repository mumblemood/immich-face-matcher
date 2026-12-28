"""Aufrufe der Immich-Schnittstelle. Nur hierüber wird in Immich etwas geändert."""
import httpx


class ImmichError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class ImmichClient:
    def __init__(self, base_url: str, api_key: str, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(
            base_url=base_url.rstrip("/") + "/api",
            headers={"x-api-key": api_key, "Accept": "application/json"},
            timeout=30.0,
            transport=transport,
        )

    def _call(self, method: str, path: str, ok: tuple[int, ...] = (), **kwargs) -> httpx.Response:
        try:
            response = self._http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise ImmichError(f"Immich ist nicht erreichbar: {exc}") from exc
        if not response.is_success and response.status_code not in ok:
            raise ImmichError(f"Immich antwortet mit {response.status_code} auf {method} {path}",
                              status=response.status_code)
        return response

    def _id(self, method: str, path: str, **kwargs) -> str:
        response = self._call(method, path, **kwargs)
        try:
            return response.json()["id"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ImmichError(f"Unerwartete Antwort von Immich auf {method} {path}") from exc

    def me(self) -> str:
        return self._id("GET", "/users/me")

    def reassign_face(self, face_id: str, person_id: str) -> None:
        # Immichs Schnittstelle: die Zielperson steht im Pfad, das Gesicht im Body.
        self._call("PUT", f"/faces/{person_id}", json={"id": face_id})

    def create_person(self, name: str = "") -> str:
        return self._id("POST", "/people", json={"name": name})

    def rename_person(self, person_id: str, name: str) -> None:
        self._call("PUT", f"/people/{person_id}", json={"name": name})

    def person_exists(self, person_id: str) -> bool:
        return self._call("GET", f"/people/{person_id}", ok=(400, 404)).is_success

    def delete_person(self, person_id: str) -> None:
        try:
            self._call("DELETE", f"/people/{person_id}")
        except ImmichError:
            pass

    def asset_preview(self, asset_id: str) -> bytes:
        return self._call("GET", f"/assets/{asset_id}/thumbnail", params={"size": "preview"},
                          headers={"Accept": "image/*"}).content

    def person_thumbnail(self, person_id: str) -> bytes:
        return self._call("GET", f"/people/{person_id}/thumbnail", headers={"Accept": "image/*"}).content
