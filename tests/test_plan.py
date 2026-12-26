"""Changing the lesson plan."""

from apollo import plan

A = {"song_id": "a", "start_s": 0.5, "end_s": 20.0}
B = {"song_id": "b", "start_s": 0.5, "end_s": 20.0}
C = {"song_id": "a", "start_s": 21.0, "end_s": 45.0}


def test_a_part_is_only_in_the_plan_once() -> None:
    entries = plan.add([A], {**B, "name": "Part 1"})
    assert entries == [A, B]
    assert plan.add(entries, {**A, "start_s": 0.5000001}) == entries
    assert plan.remove(entries, A) == [B]
    assert plan.remove(entries, C) == entries


def test_moving_stops_at_the_ends() -> None:
    assert plan.move([A, B, C], C, -1) == [A, C, B]
    assert plan.move([A, B, C], A, -1) == [A, B, C]
    assert plan.move([A, B, C], C, 1) == [A, B, C]
    assert plan.move([A, B], C, 1) == [A, B]


def test_a_plan_that_makes_no_sense_is_not_used() -> None:
    assert plan.is_valid({"parts": []})
    assert plan.is_valid({"parts": [A]})
    assert not plan.is_valid({})
    assert not plan.is_valid({"parts": ["a"]})
    assert not plan.is_valid({"parts": [{**A, "end_s": "later"}]})
