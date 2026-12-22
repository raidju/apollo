"""Rules that must hold for any notes at all, checked on hundreds of random note lists.

Hypothesis makes up the note lists. When a rule breaks, it prints the smallest
list that breaks it.
"""
import pathlib
import tempfile

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from apollo.benchmark.accuracy import compare_notes
from apollo.chart import _apply_shifts, build_chart, clean_notes
from apollo.store import SongStore

LOWEST_CLEAN_MIDI = 33
HIGHEST_CLEAN_MIDI = 88


def _event(start_ms: int, length_ms: int, midi: int, loudness_pct: int) -> dict:
    return {
        "start_s": start_ms / 1000,
        "end_s": (start_ms + length_ms) / 1000,
        "midi": midi,
        "amplitude": loudness_pct / 100,
    }


def _note_lists(lowest_midi: int = 20, highest_midi: int = 110):
    event = st.builds(
        _event,
        start_ms=st.integers(0, 4000),
        length_ms=st.integers(1, 1500),
        midi=st.integers(lowest_midi, highest_midi),
        loudness_pct=st.integers(1, 100),
    )
    return st.lists(event, max_size=25).map(
        lambda events: sorted(events, key=lambda e: e["start_s"])
    )


def _chart_for(events: list[dict], low_note_mode: str = "drop") -> dict:
    with tempfile.TemporaryDirectory() as folder:
        store = SongStore(pathlib.Path(folder))
        store.write_song("song", {
            "schema_version": 1, "song_id": "song", "low_note_mode": low_note_mode,
        })
        store.write_notes("song", "guitar", {
            "schema_version": 1, "target": "guitar", "events": events,
        })
        build_chart("song", "guitar", store)
        return store.read_chart("song", "guitar")


# ── rules for the finished chart ───────────────────────────────────────


@settings(deadline=None)
@given(events=_note_lists(), low_note_mode=st.sampled_from(["drop", "shift"]))
def test_every_chart_can_be_played(events, low_note_mode):
    chart = _chart_for(events, low_note_mode)
    notes = chart["notes"]

    starts = [note["start_s"] for note in notes]
    assert starts == sorted(starts)

    string_free_at = {}
    for note in notes:
        assert note["end_s"] > note["start_s"]
        assert 0 <= note["fret"] <= 24
        assert chart["tuning"][note["string"]] + chart["capo"] + note["fret"] == note["midi"]
        assert note["start_s"] >= string_free_at.get(note["string"], 0.0)
        string_free_at[note["string"]] = note["end_s"]


@settings(deadline=None)
@given(events=_note_lists())
def test_drop_mode_never_invents_a_pitch(events):
    heard = {event["midi"] for event in events}
    charted = {note["midi"] for note in _chart_for(events)["notes"]}
    assert charted <= heard


# ── rules for the clean-up steps ───────────────────────────────────────


@given(events=_note_lists(LOWEST_CLEAN_MIDI, HIGHEST_CLEAN_MIDI - 12))
def test_cleaning_works_the_same_an_octave_higher(events):
    higher = [{**event, "midi": event["midi"] + 12} for event in events]
    cleaned_then_raised = [
        {**event, "midi": event["midi"] + 12} for event in clean_notes(events)
    ]
    assert clean_notes(higher) == cleaned_then_raised


@given(events=_note_lists())
def test_octave_shift_never_changes_a_note_name(events):
    for before, after in zip(events, _apply_shifts(events, "shift"), strict=True):
        assert (after["midi"] - before["midi"]) % 12 == 0
        assert after["midi"] >= before["midi"]


# ── rules for the benchmark's scoring ──────────────────────────────────


@given(real=_note_lists(), detected=_note_lists())
def test_scoring_counts_every_note_exactly_once(real, detected):
    result = compare_notes(real, detected)
    paired = result.correct + result.wrong_octave + result.wrong_note
    assert paired + result.missed == len(real)
    assert paired + result.extra == len(detected)
    assert 0 <= result.score <= 100


# ── known problems, measured by the genre benchmark ────────────────────
# Each is expected to fail today. When a fix lands, the test starts passing,
# strict=True reports it, and the xfail line comes off.


@pytest.mark.xfail(strict=True, reason="touching repeats of one pitch are merged into one note")
def test_fast_repeated_notes_stay_separate():
    events = [_event(i * 110, 110, 69, 80) for i in range(8)]
    assert len(_chart_for(events)["notes"]) == 8


@pytest.mark.xfail(strict=True, reason="notes an octave apart are always treated as one")
def test_power_chord_keeps_its_top_octave():
    events = [_event(0, 500, 45, 80), _event(0, 500, 52, 80), _event(0, 500, 57, 75)]
    charted = {note["midi"] for note in _chart_for(events)["notes"]}
    assert charted == {45, 52, 57}


@pytest.mark.xfail(strict=True, reason="the higher octave is thrown away, then the low one is unplayable")
def test_octave_doubled_low_riff_is_not_lost():
    events = [_event(0, 500, 38, 80), _event(0, 500, 50, 60)]
    charted = {note["midi"] for note in _chart_for(events)["notes"]}
    assert charted == {50}


@pytest.mark.xfail(strict=True, reason="the tuning is fixed to standard, so lower notes are dropped")
def test_drop_d_low_note_is_charted():
    events = [_event(0, 500, 38, 80)]
    assert len(_chart_for(events)["notes"]) == 1
