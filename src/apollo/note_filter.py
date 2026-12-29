"""Decides which notes heard on a guitar track were really played.

Basic Pitch hears the notes, but many real ones only faintly, mostly in strums.
Simple loudness rules throw those away together with the false ones. This looks
at 13 facts about each note at once, and compares them with what was learned
from recordings of real guitarists whose every note is known.

What was learned is in note_filter.json: a list of small yes-or-no trees. Each
tree adds a bit for or against a note, and the total is how likely it is that
the note was played. learn_notes in the benchmark folder makes that file.
"""

from __future__ import annotations

import functools
import json
import pathlib

import numpy as np

from apollo.held_notes import strongest_pick

LEARNED_FILE = pathlib.Path(__file__).with_name("note_filter.json")

# Basic Pitch is asked for every note that might start, however faint.
FAINTEST_START = 0.35
_MIN_CHANCE = 0.4  # how likely a note has to be to stay

_LOWEST_MIDI = 40  # low E, the lowest note in standard tuning
_HIGHEST_MIDI = 88
_FIRST_MIDI = 21  # the pitch of Basic Pitch's first column
_COLUMNS = 88

_SAME_NOTE_S = 0.06  # two starts of one pitch this close are one note

FACTS = (
    "how sure Basic Pitch is that a note starts",
    "loudness",
    "loudness next to the louder notes of the song",
    "length",
    "how strong a pick is heard",
    "pitch",
    "how sure it is of this pitch just before the start",
    "right after the start",
    "a bit later",
    "of a start one fret lower",
    "of a start one fret higher",
    "of a start one octave lower",
    "of a start one octave higher",
)


def keep_played_notes(
    events: list[dict], facts: np.ndarray, learned: dict | None = None
) -> list[dict]:
    """Return the events that were probably played, with no overlaps on one pitch.

    facts comes from describe_notes, with one row for each event. learned is what
    learn_notes found out, normally the saved file.
    """
    if not events:
        return []
    played = [
        event
        for event, chance in zip(
            events, chance_played(facts, learned or _saved()), strict=True
        )
        if chance >= _MIN_CHANCE
    ]
    return _end_at_next_pick(played)


def in_range(events: list[dict]) -> list[dict]:
    """The events a guitar in standard tuning can play."""
    return [e for e in events if _LOWEST_MIDI <= e["midi"] <= _HIGHEST_MIDI]


def describe_notes(
    events: list[dict],
    starts: np.ndarray,
    pitches: np.ndarray,
    times_s: np.ndarray,
    picks: np.ndarray,
) -> np.ndarray:
    """Return one row of FACTS for each event.

    starts and pitches come from Basic Pitch, with a row for each of times_s and
    a column for each piano key: how sure it is, from 0 to 1, that a note starts
    there, and that the pitch is sounding. picks comes from pick_strength.
    """
    if not events:
        return np.zeros((0, len(FACTS)))
    loud_level = np.quantile([e["amplitude"] for e in events], 0.75)
    return np.array(
        [
            _describe(event, loud_level, starts, pitches, times_s, picks)
            for event in events
        ]
    )


def _describe(
    event: dict,
    loud_level: float,
    starts: np.ndarray,
    pitches: np.ndarray,
    times_s: np.ndarray,
    picks: np.ndarray,
) -> list[float]:
    """The FACTS about one event, in the same order."""
    row = int(np.argmin(np.abs(times_s - event["start_s"])))
    column = event["midi"] - _FIRST_MIDI
    around_start = slice(max(0, row - 3), row + 4)

    def start_nearby(frets: int) -> float:
        if not 0 <= column + frets < _COLUMNS:
            return 0.0
        return float(starts[around_start, column + frets].max())

    def average(first: int, last: int) -> float:
        rows = pitches[max(0, first) : max(1, last), column]
        return float(rows.mean()) if len(rows) else 0.0

    return [
        float(starts[max(0, row - 1) : row + 2, column].max()),
        event["amplitude"],
        event["amplitude"] / loud_level,
        float(np.log(min(1.0, event["end_s"] - event["start_s"]))),
        min(6.0, strongest_pick(picks, event["start_s"])),
        event["midi"],
        average(row - 8, row - 2),
        average(row, row + 8),
        average(row + 8, row + 20),
        start_nearby(-1),
        start_nearby(1),
        start_nearby(-12),
        start_nearby(12),
    ]


def chance_played(facts: np.ndarray, learned: dict) -> np.ndarray:
    """How likely each described note is to have been played, from 0 to 1.

    In each tree, fact is the number of the fact a question is about, or -1 where
    the questions end and the tree adds its bit.
    """
    total = np.full(len(facts), learned["start"])
    rows = np.arange(len(facts))
    for tree in learned["trees"]:
        fact, limit, if_low, if_high, adds = (
            np.array(tree[name])
            for name in ("fact", "limit", "if_low", "if_high", "adds")
        )
        at = np.zeros(len(facts), dtype=int)  # every note begins at the first question
        while (asking := fact[at] >= 0).any():
            answer = np.where(
                facts[rows, fact[at]] <= limit[at], if_low[at], if_high[at]
            )
            at = np.where(asking, answer, at)
        total += adds[at]
    return 1 / (1 + np.exp(-total))


@functools.cache
def _saved() -> dict:
    """What learn_notes wrote."""
    return json.loads(LEARNED_FILE.read_text(encoding="utf-8"))


def _end_at_next_pick(events: list[dict]) -> list[dict]:
    """End each note when the same pitch is played again."""
    kept: list[dict] = []
    last_by_midi: dict[int, dict] = {}
    for event in events:
        last = last_by_midi.get(event["midi"])
        if last is not None:
            if event["start_s"] - last["start_s"] < _SAME_NOTE_S:
                last["end_s"] = max(last["end_s"], event["end_s"])
                continue
            last["end_s"] = min(last["end_s"], event["start_s"])
        event = dict(event)
        last_by_midi[event["midi"]] = event
        kept.append(event)
    return kept
