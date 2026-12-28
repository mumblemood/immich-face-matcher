"""Rangfolge der Vorschläge. Reine Logik, kein Zugriff auf Datenbank oder Netz."""
from dataclasses import dataclass

MISSING = 1.0   # Abstand, der zählt, wenn ein Beispielgesicht eine Person gar nicht in der Nähe hat


@dataclass(frozen=True)
class Suggestion:
    person_id: str
    distance: float
    percent: int


def rank(samples: list[list[tuple[str, float]]], top: int = 5) -> list[Suggestion]:
    """samples: je Beispielgesicht eine Liste (person_id, Abstand)."""
    if not samples:
        return []
    best_per_sample: list[dict[str, float]] = []
    for neighbors in samples:
        best: dict[str, float] = {}
        for person_id, distance in neighbors:
            if person_id not in best or distance < best[person_id]:
                best[person_id] = distance
        best_per_sample.append(best)
    people = {p for best in best_per_sample for p in best}
    scored = [(sum(best.get(p, MISSING) for best in best_per_sample) / len(best_per_sample), p) for p in people]
    scored.sort()
    return [Suggestion(p, d, round(100 * min(1.0, max(0.0, 1.0 - d)))) for d, p in scored[:top]]


def suggest_for(db, item, max_samples: int = 5) -> list[Suggestion]:
    return rank([db.neighbors(ref.face_id) for ref in item.samples[:max_samples]])
