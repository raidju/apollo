"""
The lesson plan: the parts of songs the player picked to practice next.

Until the player changes it, there is no saved plan and Apollo picks one
(overview.tonight). The first change starts from what was on the screen, so
nothing the player sees disappears.

A planned part is remembered by its song and its times, never by its name, so
renaming a part keeps it in the plan. This module only uses plain Python.
"""

from __future__ import annotations

# Two times this close are the same moment, after a trip through JSON.
_SAME_TIME_S = 0.001


def _entry(place: dict) -> dict:
    """What is saved about a planned part."""
    return {name: place[name] for name in ("song_id", "start_s", "end_s")}


def is_same(one: dict, other: dict) -> bool:
    """True when two entries are the same part of the same song."""
    return (
        one["song_id"] == other["song_id"]
        and abs(one["start_s"] - other["start_s"]) <= _SAME_TIME_S
        and abs(one["end_s"] - other["end_s"]) <= _SAME_TIME_S
    )


def add(entries: list[dict], place: dict) -> list[dict]:
    """The plan with a part at the end. A part is never in it twice."""
    if any(is_same(entry, place) for entry in entries):
        return entries
    return [*entries, _entry(place)]


def remove(entries: list[dict], place: dict) -> list[dict]:
    """The plan without a part."""
    return [entry for entry in entries if not is_same(entry, place)]


def move(entries: list[dict], place: dict, by: int) -> list[dict]:
    """The plan with a part moved earlier (by -1) or later (by 1)."""
    at = next((i for i, entry in enumerate(entries) if is_same(entry, place)), None)
    if at is None:
        return entries
    moved = list(entries)
    entry = moved.pop(at)
    moved.insert(max(0, min(len(moved), at + by)), entry)
    return moved


def is_valid(data: dict) -> bool:
    """False if someone edited plan.json into something that can't be used."""
    entries = data.get("parts")
    return isinstance(entries, list) and all(
        isinstance(entry, dict)
        and isinstance(entry.get("song_id"), str)
        and all(isinstance(entry.get(t), (int, float)) for t in ("start_s", "end_s"))
        for entry in entries
    )
