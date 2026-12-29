"""The note filter keeps the notes that were probably played.

These tests use small made-up trees, and then the ones Apollo comes with.
"""

import json

import numpy as np
import pytest

from apollo import note_filter
from apollo.benchmark.accuracy import find_correct
from apollo.note_filter import (
    FACTS,
    chance_played,
    describe_notes,
    in_range,
    keep_played_notes,
)

LOUDNESS = FACTS.index("loudness")

# One question: is the loudness 0.5 or less? If so, probably not played.
LOUD_NOTES_ONLY = {
    "start": 0.0,
    "trees": [
        {
            "fact": [LOUDNESS, -1, -1],
            "limit": [0.5, 0, 0],
            "if_low": [1, 0, 0],
            "if_high": [2, 0, 0],
            "adds": [0, -3.0, 3.0],
        }
    ],
}


def _event(start_s, midi=60, loudness=0.8, length_s=0.5) -> dict:
    return {
        "start_s": start_s,
        "end_s": start_s + length_s,
        "midi": midi,
        "amplitude": loudness,
    }


def _facts(events: list[dict]) -> np.ndarray:
    facts = np.zeros((len(events), len(FACTS)))
    facts[:, LOUDNESS] = [event["amplitude"] for event in events]
    return facts


def test_each_note_follows_the_tree_to_its_own_answer():
    facts = _facts([_event(0, loudness=0.5), _event(1, loudness=0.51)])
    unlikely, likely = chance_played(facts, LOUD_NOTES_ONLY)
    assert unlikely == pytest.approx(0.047, abs=0.001)
    assert likely == pytest.approx(0.953, abs=0.001)


def test_only_notes_that_were_probably_played_are_kept():
    events = [_event(0), _event(1, loudness=0.2), _event(2)]
    kept = keep_played_notes(events, _facts(events), LOUD_NOTES_ONLY)
    assert kept == [events[0], events[2]]


def test_a_note_ends_when_its_pitch_is_played_again():
    events = [_event(0, length_s=1.0), _event(0.4), _event(0.4, midi=64)]
    kept = keep_played_notes(events, _facts(events), LOUD_NOTES_ONLY)
    assert [(note["midi"], note["end_s"]) for note in kept] == [
        (60, 0.4),
        (60, 0.9),
        (64, 0.9),
    ]


def test_two_starts_at_nearly_the_same_moment_are_one_note():
    events = [_event(0, length_s=0.2), _event(0.03, length_s=0.6)]
    (note,) = keep_played_notes(events, _facts(events), LOUD_NOTES_ONLY)
    assert (note["start_s"], note["end_s"]) == (0, 0.63)


def test_no_notes_is_fine():
    empty = np.zeros((4, 88))
    facts = describe_notes([], empty, empty, np.arange(4.0), np.zeros(4))
    assert keep_played_notes([], facts) == []


def test_only_pitches_of_a_guitar_in_standard_tuning_are_looked_at():
    events = [_event(0, midi=midi) for midi in (39, 40, 88, 89)]
    assert [event["midi"] for event in in_range(events)] == [40, 88]


def test_facts_are_read_at_the_note_and_its_neighbors():
    times_s = np.arange(100) / 100
    starts, pitches = np.zeros((100, 88)), np.zeros((100, 88))
    column = 40 - 21
    starts[50, column] = 0.7
    starts[50, column + 1] = 0.2
    starts[50, column + 12] = 0.3
    pitches[50:, column] = 0.6
    event = _event(0.5, midi=40, loudness=0.4)

    (facts,) = describe_notes([event], starts, pitches, times_s, np.zeros(1000))

    by_name = dict(zip(FACTS, facts, strict=True))
    assert by_name["how sure Basic Pitch is that a note starts"] == 0.7
    assert by_name["loudness"] == 0.4
    assert by_name["loudness next to the louder notes of the song"] == 1
    assert by_name["pitch"] == 40
    assert by_name["how sure it is of this pitch just before the start"] == 0
    assert by_name["right after the start"] == pytest.approx(0.6)
    assert by_name["of a start one fret lower"] == 0
    assert by_name["of a start one fret higher"] == 0.2
    assert by_name["of a start one octave lower"] == 0
    assert by_name["of a start one octave higher"] == 0.3


def test_the_file_apollo_comes_with_asks_about_these_facts():
    """If a fact is added or moved, learn_notes has to run again."""
    learned = json.loads(note_filter.LEARNED_FILE.read_text(encoding="utf-8"))
    assert tuple(learned["facts"]) == FACTS


def test_a_clear_note_is_kept_and_a_faint_one_is_not():
    #        start loud  rel  length pick pitch before after later  -1   +1  -12  +12
    clear = [0.95, 0.80, 1.0, -0.70, 5.0, 55.0, 0.05, 0.90, 0.80, 0.1, 0.1, 0.1, 0.1]
    faint = [0.36, 0.31, 0.4, -2.80, 0.5, 80.0, 0.05, 0.30, 0.05, 0.1, 0.1, 0.8, 0.1]
    events = [_event(0, 55), _event(1, 80)]
    assert keep_played_notes(events, np.array([clear, faint])) == [events[0]]


def test_find_correct_uses_each_real_note_once():
    real = [_event(1.0), _event(2.0, midi=64)]
    detected = [_event(1.01), _event(1.02), _event(2.0, midi=65), _event(2.04, midi=64)]
    assert find_correct(real, detected) in ({0, 3}, {1, 3})
