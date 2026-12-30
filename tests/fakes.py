"""Nachbildungen von Datenbank und Immich für Tests und den Dev-Server."""
from app.db import FaceRef, Item
from app.immich_api import ImmichError


class FakeDB:
    def __init__(self):
        self.groups: dict[str, list[str]] = {}      # Personen-ID -> Gesichts-IDs
        self.items: list[Item] = []
        self.neigh: dict[str, list[tuple[str, float]]] = {}
        self.names: dict[str, str] = {}
        self.faces: dict = {}
        self.last_exclude: set | None = None
        self.last_relevance = "nie gefragt"
        self.irrelevant: set[str] = set()           # IDs, die ein aktiver Filter ausblendet

    def group_faces(self, person_id, limit=None):
        return [FaceRef(f, "asset-" + f) for f in self.groups.get(person_id, [])][:limit]

    def group_item(self, person_id):
        return next((i for i in self.items if i.kind == "group" and i.id == person_id), None)

    def _active(self, relevance):
        return relevance is not None and (relevance.min_photos or relevance.min_days or relevance.min_months)

    def open_items(self, limit, exclude, relevance=None):
        self.last_exclude = set(exclude)
        self.last_relevance = relevance
        hidden = self.irrelevant if self._active(relevance) else set()
        return [i for i in self.items if (i.kind, i.id) not in exclude and i.id not in hidden][:limit]

    def count_open(self, skipped=frozenset(), relevance=None):
        hidden = self.irrelevant if self._active(relevance) else set()
        rest = [i for i in self.items if (i.kind, i.id) not in skipped and i.id not in hidden]
        groups = sum(1 for i in rest if i.kind == "group")
        return {"groups": groups, "faces": len(rest) - groups, "total": len(rest)}

    def neighbors(self, face_id, k=50):
        return self.neigh.get(face_id, [])

    def face(self, face_id):
        return self.faces.get(face_id)

    def named_people(self, q="", limit=30):
        return sorted((i, n) for i, n in self.names.items() if q.lower() in n.lower())[:limit]

    def person_names(self, ids):
        return {i: self.names[i] for i in ids if i in self.names}


class FakeApi:
    def __init__(self):
        self.calls: list[tuple] = []
        self.fail_on: tuple | None = None           # z. B. ("reassign_face", "f2")
        self.missing_people: set[str] = set()
        self.missing_assets: set[str] = set()
        self.gone_faces: set[str] = set()           # Gesichter, die es in Immich nicht mehr gibt
        self.images: dict[str, bytes] = {}
        self._created = 0

    def _note(self, *call):
        self.calls.append(call)
        if self.fail_on and call[: len(self.fail_on)] == self.fail_on:
            raise ImmichError("kaputt", status=500)

    def me(self):
        return "owner"

    def reassign_face(self, face_id, person_id):
        self._note("reassign_face", face_id, person_id)
        if face_id in self.gone_faces:
            raise ImmichError("Gesicht fehlt", status=404)

    def create_person(self, name=""):
        self._note("create_person", name)
        self._created += 1
        return f"new-{self._created}"

    def rename_person(self, person_id, name):
        self._note("rename_person", person_id, name)

    def person_exists(self, person_id):
        self._note("person_exists", person_id)
        return person_id not in self.missing_people

    def delete_person(self, person_id):
        self.calls.append(("delete_person", person_id))

    def asset_preview(self, asset_id):
        if asset_id in self.missing_assets or asset_id not in self.images:
            raise ImmichError("fehlt", status=404)
        return self.images[asset_id]

    def person_thumbnail(self, person_id):
        if person_id in self.missing_people or person_id not in self.images:
            raise ImmichError("fehlt", status=404)
        return self.images[person_id]


class FakeCatalog:
    """Katalog-Ersatz für die Routen-Tests: reicht an die FakeDB durch und merkt sich Aufrufe."""

    def __init__(self, db):
        self._db = db
        self.is_ready = True
        self.progress = {"phase": "ready", "done": 0, "total": 0}
        self.calls: list[tuple] = []

    @property
    def ready(self):
        return self.is_ready

    def status(self):
        return {"ready": self.is_ready, **self.progress}

    def open_items(self, limit, exclude, relevance=None):
        return self._db.open_items(limit, exclude, relevance)

    def count_open(self, skipped=frozenset(), relevance=None):
        return self._db.count_open(skipped, relevance)

    def group_item(self, person_id):
        return self._db.group_item(person_id)

    def suggest_many(self, items):
        from app.suggest import rank
        return [rank([self._db.neighbors(ref.face_id) for ref in item.samples[:5]]) for item in items]

    def name(self, person_id):
        return self._db.names.get(person_id)

    def sample_faces(self, kind, item_id):
        return [item_id] if kind == "face" else list(self._db.groups.get(item_id, []))

    def forget(self, kind, item_id):
        self.calls.append(("forget", kind, item_id))

    def learn(self, person_id, face_ids, source, name=None):
        self.calls.append(("learn", person_id, list(face_ids), source, name))

    def unlearn(self, source):
        self.calls.append(("unlearn", source))

    def drop_person(self, person_id):
        self.calls.append(("drop_person", person_id))

    def reopen(self, person_id):
        self.calls.append(("reopen", person_id))
