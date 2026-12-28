from app.db import FaceRef, Item
from app.suggest import rank, suggest_for


def test_single_face_orders_by_best_distance():
    r = rank([[("a", 0.4), ("b", 0.1), ("a", 0.2)]])
    assert [(s.person_id, s.percent) for s in r] == [("b", 90), ("a", 80)]


def test_group_averages_and_penalises_missing():
    r = rank([[("a", 0.2)], [("a", 0.4), ("b", 0.1)]])
    assert [s.person_id for s in r] == ["a", "b"]          # a: 0.3, b: (1.0+0.1)/2
    assert r[0].percent == 70 and r[1].percent == 45


def test_ties_break_by_person_id():
    assert [s.person_id for s in rank([[("b", 0.2), ("a", 0.2)]])] == ["a", "b"]


def test_percent_is_clamped():
    assert [s.percent for s in rank([[("a", 1.7), ("b", -0.1)]])] == [100, 0]


def test_top_limit_and_empty():
    assert len(rank([[(str(i), i / 10) for i in range(9)]])) == 5
    assert rank([]) == [] and rank([[]]) == []


def test_suggest_for_uses_first_five_samples():
    class DB:
        asked = []

        def neighbors(self, face_id):
            self.asked.append(face_id)
            return [("anna", 0.2)]

    item = Item("group", "g", 7, [FaceRef(f"f{i}", "a") for i in range(6)])
    out = suggest_for(DB(), item)
    assert DB.asked == ["f0", "f1", "f2", "f3", "f4"]
    assert [(s.person_id, s.percent) for s in out] == [("anna", 80)]
