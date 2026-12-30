"""Zuordnen, neue Person anlegen, rückgängig machen. Geschrieben wird nur über Immichs Schnittstelle."""
import threading

from app.immich_api import ImmichError

KINDS = ("group", "face")


class Actions:
    def __init__(self, db, api, store):
        self._db, self._api, self._store = db, api, store
        self._lock = threading.Lock()   # Aktionen laufen nacheinander, damit Rückgängig eindeutig bleibt

    def _faces_of(self, kind: str, item_id: str) -> list[dict]:
        if kind == "face":
            return [{"face_id": item_id, "prev_person_id": None}]
        return [{"face_id": ref.face_id, "prev_person_id": item_id} for ref in self._db.group_faces(item_id)]

    def _move(self, faces: list[dict], person_id: str) -> None:
        """Verschiebt alle Gesichter; bei einem Fehler wandern die schon verschobenen zurück."""
        moved: list[dict] = []
        try:
            for face in faces:
                self._api.reassign_face(face["face_id"], person_id)
                moved.append(face)
        except ImmichError:
            for face in moved:
                if face["prev_person_id"] is None:
                    continue    # ein Einzelgesicht ist immer das einzige und damit nie "schon verschoben"
                try:
                    self._api.reassign_face(face["face_id"], face["prev_person_id"])
                except ImmichError:
                    pass
            raise

    def assign(self, kind: str, item_id: str, person_id: str) -> int:
        if kind not in KINDS:
            raise ValueError("Unbekannte Art")
        with self._lock:
            done = self._store.find(kind, item_id)
            if done:
                return done.id
            faces = self._faces_of(kind, item_id)
            self._move(faces, person_id)
            return self._store.record(kind, item_id, "assign", person_id, faces)

    def new_person(self, kind: str, item_id: str, name: str) -> tuple[int, str]:
        if kind not in KINDS:
            raise ValueError("Unbekannte Art")
        name = name.strip()
        if not name:
            raise ValueError("Name fehlt")
        with self._lock:
            done = self._store.find(kind, item_id)
            if done:
                return done.id, done.target_person_id
            if kind == "group":
                self._api.rename_person(item_id, name)
                return self._store.record(kind, item_id, "name", item_id, []), item_id
            person_id = self._api.create_person(name)
            faces = self._faces_of(kind, item_id)
            try:
                self._move(faces, person_id)
            except ImmichError:
                self._api.delete_person(person_id)
                raise
            return self._store.record(kind, item_id, "create", person_id, faces), person_id

    def undo(self) -> dict | None:
        with self._lock:
            action = self._store.last()
            if action is None:
                return None
            reopened: str | None
            if action.type == "name":
                self._api.rename_person(action.target_person_id, "")
                reopened = action.target_person_id
            else:
                reopened = self._return_faces(action.faces)
                if action.type == "create":
                    self._api.delete_person(action.target_person_id)
            self._store.remove(action.id)
            return {"kind": action.kind, "item_id": action.item_id, "reopened": reopened,
                    "type": action.type, "target": action.target_person_id}

    def _return_faces(self, faces: list[dict]) -> str | None:
        """Hängt die Gesichter zurück in eine namenlose Gruppe und liefert deren ID.

        Gesichter, die es in Immich nicht mehr gibt (Foto gelöscht), werden übergangen,
        damit ein solcher Eintrag das Rückgängigmachen nicht dauerhaft blockiert.
        """
        home: str | None = None
        created = False
        moved = 0
        for face in faces:
            if home is None:
                prev = face["prev_person_id"]
                if prev and self._api.person_exists(prev):
                    home = prev
                else:
                    home, created = self._api.create_person(""), True
            try:
                self._api.reassign_face(face["face_id"], home)
                moved += 1
            except ImmichError as exc:
                if exc.status not in (400, 404):
                    raise
        if moved == 0:
            if created:
                self._api.delete_person(home)
            return None if created or home is None else home
        return home
