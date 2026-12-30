"""Katalog: alles Offene und die Vergleichsgesichter benannter Personen im Speicher.

Warum: Jede Seite der Warteschlange direkt aus der Datenbank zu berechnen heißt, bei jedem
Aufruf alle Gesichter zu zählen und für jeden Vorschlag alle Vektoren benannter Personen zu
lesen. Auf einer NAS dauert das nach einem Neustart Minuten. Der Katalog liest einmal (mit
Fortschrittsanzeige), danach kommen Reihenfolge, Zähler, Relevanz-Filter und Vorschläge aus
dem Speicher. Er wird regelmäßig im Hintergrund erneuert und bei jeder Zuordnung nachgeführt.
"""
import calendar
import logging
import threading
import time
from collections.abc import Callable, Iterable

import numpy as np

from app.db import MAX_SAMPLES, FaceRef, GroupStat, Item, Relevance
from app.suggest import Suggestion, rank

log = logging.getLogger("face_matcher.catalog")

EMBEDDING_BATCH = 400     # so viele Vektoren je Abfrage; bestimmt die Schritte der Fortschrittsanzeige
SAMPLES_FOR_SUGGESTIONS = 5


def add_months(moment, months: int):
    """Wie in Postgres: Monat weiterzählen, den Tag notfalls auf das Monatsende kürzen."""
    index = moment.year * 12 + (moment.month - 1) + months
    year, month = divmod(index, 12)
    day = min(moment.day, calendar.monthrange(year, month + 1)[1])
    return moment.replace(year=year, month=month + 1, day=day)


def _normalized(vectors) -> np.ndarray:
    matrix = np.asarray(vectors, dtype=np.float32).reshape(len(vectors), -1)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


class Catalog:
    def __init__(self, db, max_exemplars: int = 40):
        self._db = db
        self._max_exemplars = max_exemplars
        self._lock = threading.RLock()
        self._load_lock = threading.Lock()
        self._status = {"ready": False, "phase": "waiting", "done": 0, "total": 0}
        self._groups: dict[str, GroupStat] = {}
        self._order: list[str] | None = []            # Gruppen-IDs, größte zuerst; None = neu sortieren
        self._singles: list[FaceRef] = []
        self._single_ids: set[str] = set()
        self._names: dict[str, str] = {}
        self._vectors = np.zeros((0, 1), dtype=np.float32)   # Vergleichsgesichter, je Zeile ein Vektor
        self._owners: list[str] = []                         # Person je Zeile
        self._sources: list[tuple | None] = []               # woher die Zeile stammt (None = aus der Datenbank)

    # --- Laden ---

    def status(self) -> dict:
        with self._lock:
            return dict(self._status)

    @property
    def ready(self) -> bool:
        return self._status["ready"]

    def _phase(self, phase: str, done: int = 0, total: int = 0, on_progress=None) -> None:
        with self._lock:
            self._status = {"ready": self._status["ready"], "phase": phase, "done": done, "total": total}
        if on_progress:
            on_progress()

    def load(self, on_progress: Callable[[], None] | None = None) -> None:
        """Liest alles neu ein. Bis zum Ende bleibt der bisherige Stand in Benutzung."""
        with self._load_lock:
            try:
                self._phase("groups", on_progress=on_progress)
                groups = {stat.id: stat for stat in self._db.group_stats()}
                self._phase("faces", on_progress=on_progress)
                singles = self._db.single_faces()
                self._phase("people", on_progress=on_progress)
                names = dict(self._db.named_people(limit=1_000_000))
                wanted = self._db.exemplar_faces(self._max_exemplars)
                owners: list[str] = []
                rows: list[list[float]] = []
                for start in range(0, len(wanted), EMBEDDING_BATCH):
                    batch = wanted[start:start + EMBEDDING_BATCH]
                    found = self._db.embeddings(face for _, face in batch)
                    for person, face in batch:
                        if face in found:
                            owners.append(person)
                            rows.append(found[face])
                    self._phase("people", min(start + EMBEDDING_BATCH, len(wanted)), len(wanted), on_progress)
            except Exception:
                with self._lock:
                    self._status = {**self._status, "phase": "ready" if self._status["ready"] else "error",
                                    "done": 0, "total": 0}
                raise
            with self._lock:
                self._groups, self._order = groups, None
                self._singles, self._single_ids = singles, {ref.face_id for ref in singles}
                self._names = names
                self._vectors = _normalized(rows) if rows else np.zeros((0, 1), dtype=np.float32)
                self._owners, self._sources = owners, [None] * len(owners)
                self._status = {"ready": True, "phase": "ready", "done": 0, "total": 0}

    def start(self, refresh_seconds: float = 1200.0, retry_seconds: float = 15.0) -> None:
        """Lädt im Hintergrund und erneuert den Stand danach regelmäßig."""
        def run():
            while True:
                try:
                    self.load()
                    time.sleep(refresh_seconds)
                except Exception:
                    log.exception("Katalog konnte nicht geladen werden; neuer Versuch folgt")
                    time.sleep(retry_seconds)

        threading.Thread(target=run, name="catalog", daemon=True).start()

    # --- Offene Einträge ---

    @staticmethod
    def _relevant(stat: GroupStat, rel: Relevance) -> bool:
        if stat.photos < rel.min_photos or stat.days < rel.min_days:
            return False
        return rel.min_months <= 0 or stat.last >= add_months(stat.first, rel.min_months)

    @staticmethod
    def _singles_allowed(rel: Relevance) -> bool:
        return rel.min_photos <= 1 and rel.min_days <= 1 and rel.min_months <= 0

    def _ordered(self) -> list[str]:
        if self._order is None:
            self._order = sorted(self._groups, key=lambda gid: (-self._groups[gid].faces, gid))
        return self._order

    def open_items(self, limit: int, exclude: Iterable[tuple[str, str]],
                   relevance: Relevance | None = None) -> list[Item]:
        rel = relevance or Relevance()
        exclude = set(exclude)
        chosen: list[GroupStat] = []
        faces: list[FaceRef] = []
        with self._lock:
            for gid in self._ordered():
                if len(chosen) >= limit:
                    break
                stat = self._groups[gid]
                if ("group", gid) not in exclude and self._relevant(stat, rel):
                    chosen.append(stat)
            if len(chosen) < limit and self._singles_allowed(rel):
                for ref in self._singles:
                    if len(chosen) + len(faces) >= limit:
                        break
                    if ("face", ref.face_id) not in exclude:
                        faces.append(ref)
        items = [Item("group", stat.id, stat.faces, self._db.group_faces(stat.id, MAX_SAMPLES)) for stat in chosen]
        return items + [Item("face", ref.face_id, 1, [ref]) for ref in faces]

    def count_open(self, skipped: Iterable[tuple[str, str]] = frozenset(),
                   relevance: Relevance | None = None) -> dict:
        rel = relevance or Relevance()
        skipped = set(skipped)
        with self._lock:
            groups = sum(1 for gid, stat in self._groups.items()
                         if ("group", gid) not in skipped and self._relevant(stat, rel))
            faces = 0
            if self._singles_allowed(rel):
                faces = len(self._singles) - sum(1 for kind, fid in skipped
                                                 if kind == "face" and fid in self._single_ids)
        return {"groups": groups, "faces": faces, "total": groups + faces}

    def group_item(self, person_id: str) -> Item | None:
        with self._lock:
            stat = self._groups.get(person_id)
        if stat is None:
            return None
        return Item("group", stat.id, stat.faces, self._db.group_faces(stat.id, MAX_SAMPLES))

    def sample_faces(self, kind: str, item_id: str) -> list[str]:
        """Gesichter eines Eintrags, aus denen der Katalog nach einer Zuordnung lernt."""
        if kind == "face":
            return [item_id]
        return [ref.face_id for ref in self._db.group_faces(item_id, self._max_exemplars)]

    def forget(self, kind: str, item_id: str) -> None:
        """Der Eintrag ist zugeordnet und damit nicht mehr offen."""
        with self._lock:
            if kind == "group":
                if self._groups.pop(item_id, None) is not None:
                    self._order = None
            elif item_id in self._single_ids:
                self._single_ids.discard(item_id)
                self._singles = [ref for ref in self._singles if ref.face_id != item_id]

    def reopen(self, person_id: str) -> None:
        """Nach „Zurück“: die Gruppe ist wieder offen."""
        stat = self._db.group_stat(person_id)
        if stat is not None:
            with self._lock:
                self._groups[stat.id] = stat
                self._order = None

    # --- Vorschläge ---

    def name(self, person_id: str) -> str | None:
        return self._names.get(person_id)

    def exemplar_count(self) -> int:
        return len(self._owners)

    def suggest_many(self, items: list[Item]) -> list[list[Suggestion]]:
        wanted = [[ref.face_id for ref in item.samples[:SAMPLES_FOR_SUGGESTIONS]] for item in items]
        with self._lock:
            vectors, owners = self._vectors, list(self._owners)
        if not owners or not any(wanted):
            return [[] for _ in items]
        found = self._db.embeddings(face for faces in wanted for face in faces)
        people = sorted(set(owners))
        position = {person: i for i, person in enumerate(people)}
        index = np.fromiter((position[o] for o in owners), dtype=np.int64, count=len(owners))
        results = []
        for faces in wanted:
            samples = []
            for face in faces:
                if face not in found:
                    continue
                probe = _normalized([found[face]])[0]
                if probe.shape[0] != vectors.shape[1]:
                    continue
                distance = 1.0 - vectors @ probe
                best = np.full(len(people), np.inf, dtype=np.float32)
                np.minimum.at(best, index, distance)
                samples.append([(person, float(best[i])) for i, person in enumerate(people)])
            results.append([s for s in rank(samples) if s.person_id in self._names])
        return results

    def learn(self, person_id: str, face_ids: list[str], source: tuple, name: str | None = None) -> None:
        """Nach einer Zuordnung: diese Gesichter zählen ab sofort als Vergleich für die Person."""
        found = self._db.embeddings(face_ids[: self._max_exemplars])
        with self._lock:
            if name:
                self._names[person_id] = name
            if person_id not in self._names or not found:
                return
            fresh = _normalized(list(found.values()))
            if self._owners and fresh.shape[1] != self._vectors.shape[1]:
                return
            self._vectors = np.vstack([self._vectors, fresh]) if self._owners else fresh
            self._owners += [person_id] * len(found)
            self._sources += [source] * len(found)

    def _keep(self, keep: list[bool]) -> None:
        if all(keep):
            return
        self._vectors = self._vectors[np.array(keep, dtype=bool)] if any(keep) else np.zeros((0, 1), dtype=np.float32)
        self._owners = [o for o, k in zip(self._owners, keep) if k]
        self._sources = [s for s, k in zip(self._sources, keep) if k]

    def unlearn(self, source: tuple) -> None:
        """Nach „Zurück“: was aus dieser Zuordnung gelernt wurde, wieder vergessen."""
        with self._lock:
            self._keep([s != source for s in self._sources])

    def drop_person(self, person_id: str) -> None:
        """Die Person gibt es nicht mehr als benannte Person (Name zurückgenommen)."""
        with self._lock:
            self._names.pop(person_id, None)
            self._keep([o != person_id for o in self._owners])
