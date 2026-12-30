"""Eigener kleiner Speicher (SQLite): Übersprungenes und die Rückgängig-Liste."""
import json
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

KEEP_ACTIONS = 50
RELEVANCE_KEYS = ("min_photos", "min_days", "min_months")


@dataclass(frozen=True)
class Action:
    id: int
    kind: str
    item_id: str
    type: str                 # "assign", "name" oder "create"
    target_person_id: str
    faces: list[dict]         # je {"face_id": ..., "prev_person_id": ... oder None}


class LocalStore:
    def __init__(self, path: Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.execute("CREATE TABLE IF NOT EXISTS skipped (kind TEXT, id TEXT, PRIMARY KEY (kind, id))")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS actions (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, item_id TEXT,"
            " type TEXT, target_person_id TEXT, faces TEXT)")

        self._db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value INTEGER)")

    def relevance(self) -> dict[str, int]:
        saved = dict(self._run("SELECT key, value FROM settings"))
        return {key: int(saved.get(key, 0)) for key in RELEVANCE_KEYS}

    def set_relevance(self, values: dict[str, int]) -> None:
        for key in RELEVANCE_KEYS:
            self._run("INSERT INTO settings (key, value) VALUES (?, ?)"
                      " ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, int(values[key])))

    def _run(self, query: str, params: tuple = ()) -> list[tuple]:
        with self._lock:
            return self._db.execute(query, params).fetchall()

    def skip(self, kind: str, id: str) -> None:
        self._run("INSERT OR IGNORE INTO skipped (kind, id) VALUES (?, ?)", (kind, id))

    def skipped(self) -> set[tuple[str, str]]:
        return set(self._run("SELECT kind, id FROM skipped"))

    def clear_skipped(self) -> None:
        self._run("DELETE FROM skipped")

    def record(self, kind: str, item_id: str, type: str, target_person_id: str, faces: list[dict]) -> int:
        with self._lock:
            cursor = self._db.execute(
                "INSERT INTO actions (kind, item_id, type, target_person_id, faces) VALUES (?, ?, ?, ?, ?)",
                (kind, item_id, type, target_person_id, json.dumps(faces)))
            self._db.execute(
                "DELETE FROM actions WHERE id NOT IN (SELECT id FROM actions ORDER BY id DESC LIMIT ?)",
                (KEEP_ACTIONS,))
            return cursor.lastrowid

    @staticmethod
    def _action(row: tuple) -> Action:
        return Action(row[0], row[1], row[2], row[3], row[4], json.loads(row[5]))

    def last(self) -> Action | None:
        rows = self._run("SELECT id, kind, item_id, type, target_person_id, faces FROM actions ORDER BY id DESC LIMIT 1")
        return self._action(rows[0]) if rows else None

    def find(self, kind: str, item_id: str) -> Action | None:
        rows = self._run(
            "SELECT id, kind, item_id, type, target_person_id, faces FROM actions"
            " WHERE kind = ? AND item_id = ? ORDER BY id DESC LIMIT 1", (kind, item_id))
        return self._action(rows[0]) if rows else None

    def already_done(self, kind: str, item_id: str) -> bool:
        return self.find(kind, item_id) is not None

    def remove(self, action_id: int) -> None:
        self._run("DELETE FROM actions WHERE id = ?", (action_id,))
