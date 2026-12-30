"""Dev-Server mit nachgestellten Daten, um die Oberfläche ohne Immich auszuprobieren.

Start:  python -m tests.dev_server   ->  http://localhost:8080
Die Person "Immich-Fehler (Test)" löst absichtlich einen Speicherfehler aus.
"""
import io
import tempfile
from pathlib import Path

import uvicorn
from PIL import Image, ImageDraw

from app.db import FaceInfo, FaceRef, Item
from app.images import ImageCache
from app.immich_api import ImmichError
from app.main import create_app, fixed_context
from app.store import LocalStore
from tests.fakes import FakeApi, FakeCatalog, FakeDB

PEOPLE = {"p-anna": "Anna", "p-hans": "Opa Hans", "p-lisa": "Lisa", "p-tom": "Tom",
          "p-maria": "Maria Katharina von Hohenfels-Wittgenstein", "p-fail": "Immich-Fehler (Test)"}


def picture(seed: int, size=(600, 400)) -> bytes:
    color = ((seed * 67) % 200 + 40, (seed * 131) % 200 + 40, (seed * 29) % 200 + 40)
    img = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(img)
    draw.ellipse((220, 90, 380, 270), fill=(240, 210, 180))
    draw.ellipse((262, 150, 282, 170), fill=(40, 40, 40))
    draw.ellipse((318, 150, 338, 170), fill=(40, 40, 40))
    draw.arc((265, 180, 335, 240), 20, 160, fill=(120, 40, 40), width=5)
    out = io.BytesIO()
    img.save(out, "JPEG")
    return out.getvalue()


class DevDB(FakeDB):
    def __init__(self):
        super().__init__()
        self.removed: dict[str, Item] = {}

    def group_faces(self, person_id, limit=None):
        for item in self.items:
            if item.kind == "group" and item.id == person_id:
                return [FaceRef(f"{person_id}-f{i}", f"{person_id}-a{i}") for i in range(item.face_count)][:limit]
        return []

    def drop(self, face_id: str) -> None:
        keep = []
        for item in self.items:
            if item.id == face_id or (item.kind == "group" and face_id.startswith(item.id + "-f")):
                self.removed[item.id] = item
            else:
                keep.append(item)
        self.items = keep

    def restore(self, group_id: str) -> bool:
        item = self.removed.pop(group_id, None)
        if item is not None:
            self.items.append(item)          # bewusst ans Ende: nach vorn kommt es nur über "first"
        return item is not None or any(i.id == group_id for i in self.items)


class DevApi(FakeApi):
    def __init__(self, db: DevDB):
        super().__init__()
        self._db = db

    def reassign_face(self, face_id, person_id):
        if person_id == "p-fail":
            raise ImmichError("absichtlicher Fehler", status=500)
        super().reassign_face(face_id, person_id)
        if self._db.restore(person_id):
            return                                    # Rückgängig: Gesichter zurück in ihre Gruppe
        if person_id.startswith("new-") and person_id not in self._db.names:
            # Rückgängig: das Gesicht taucht als neue namenlose Gruppe wieder auf
            self._db.items.append(Item("group", person_id, 1, [FaceRef(face_id, "asset-" + face_id)]))
        else:
            self._db.drop(face_id)

    def create_person(self, name=""):
        person_id = super().create_person(name)
        if name:
            self._db.names[person_id] = name
        return person_id

    def rename_person(self, person_id, name):
        super().rename_person(person_id, name)
        if name:
            self._db.names[person_id] = name
            self._db.drop(person_id)
        else:
            self._db.restore(person_id)               # Rückgängig: Name entfernt, Gruppe wieder offen


def build():
    db = DevDB()
    api = DevApi(db)
    db.names = dict(PEOPLE)
    for pid in PEOPLE:
        api.images[pid] = picture(hash(pid) % 97, (200, 200))
    ranked = [("p-anna", 0.08), ("p-hans", 0.29), ("p-lisa", 0.36), ("p-tom", 0.59),
              ("p-maria", 0.62), ("p-fail", 0.7)]
    for n in range(20):
        if n < 8:
            count = [37, 12, 9, 5, 4, 2, 2, 1][n]
            gid = f"g{n}"
            samples = [FaceRef(f"{gid}-f{i}", f"{gid}-a{i}") for i in range(min(count, 6))]
            item = Item("group", gid, count, samples)
        else:
            item = Item("face", f"f{n}", 1, [FaceRef(f"f{n}", f"a{n}")])
        db.items.append(item)
        if item.face_count <= 2:
            db.irrelevant.add(item.id)                    # ein aktiver Relevanz-Filter blendet diese aus
        for ref in item.samples:
            db.faces[ref.face_id] = FaceInfo(ref.face_id, ref.asset_id, None, 600, 400, 220, 90, 380, 270)
            if n != 10:                                   # Eintrag 10: Bild fehlt
                api.images[ref.asset_id] = picture(n * 7 + len(ref.face_id))
            if n != 9:                                    # Eintrag 9: keine Vorschläge
                db.neigh[ref.face_id] = ranked[n % 2:] if n % 3 else ranked
    tmp = Path(tempfile.mkdtemp(prefix="face-matcher-dev-"))
    return create_app(fixed_context(db, api, LocalStore(tmp / "dev.db"), ImageCache(tmp / "crops"),
                                    FakeCatalog(db)))


if __name__ == "__main__":
    uvicorn.run(build(), host="0.0.0.0", port=8080)
