"""Turns the notes heard in a song into a guitar tab that can be played.

It picks the tuning, then chooses a string and fret for every note without
making the hand jump around the neck. build_chart runs all of it. False notes
are removed before this, in transcribe.
"""

from __future__ import annotations

from collections import defaultdict

from apollo.fingering import place_notes
from apollo.store import SongStore
from apollo.tuning import STANDARD, detect_tuning

_CAPO = 0
_MIDI_MIN = STANDARD[0]  # lowest note in standard tuning (open low E)
_MIDI_MAX = 86  # highest note kept in a chart

# octave-shift thresholds
_SHIFT_MIN_AMPLITUDE = 0.40


def build_chart(song_id: str, target: str, store: SongStore) -> int:
    """Build a chart from the note list and write chart/<target>.json.

    Steps:
    1. Sort by start_s (guarantee 1).
    2. Pick the tuning. By default a low song gets a low tuning. With
       low_note_mode="shift" it stays in standard tuning and its low notes move
       up an octave, then any same-pitch overlaps the shift created are merged.
    3. Pick a string and fret for every note, for a hand that can reach them all.
    All 5 chart guarantees from ARCHITECTURE.md are satisfied. Returns how many
    notes the chart has.
    """
    song_data = store.read_song(song_id)
    low_note_mode = song_data.get("low_note_mode", "drop")

    notes_data = store.read_notes(song_id, target)
    events = sorted(notes_data["events"], key=lambda e: e["start_s"])
    tuning = list(STANDARD) if low_note_mode == "shift" else detect_tuning(events)
    events = _apply_shifts(events, low_note_mode)
    events = _merge_shifted_duplicates(events)

    playable = [
        event
        for event in events
        if event["end_s"] > event["start_s"] and tuning[0] <= event["midi"] <= _MIDI_MAX
    ]
    chart_notes = [
        {
            "id": number,
            "start_s": float(note["start_s"]),
            "end_s": float(note["end_s"]),
            "midi": note["midi"],
            "string": note["string"],
            "fret": note["fret"],
            "chord": None,
            "octave_shift_applied": note["octave_shift_applied"],
            "source_midi": note["source_midi"],
        }
        for number, note in enumerate(place_notes(playable, tuning))
    ]

    store.write_chart(
        song_id,
        target,
        {
            "schema_version": 1,
            "instrument": target,
            "tuning": tuning,
            "capo": _CAPO,
            "notes": chart_notes,
        },
    )
    return len(chart_notes)


def _apply_shifts(events: list[dict], low_note_mode: str) -> list[dict]:
    """Apply octave shifts to notes below _MIDI_MIN and stamp shift metadata.

    Every event in the returned list has octave_shift_applied (bool) and
    source_midi (int or None) set, so downstream code can read them directly.
    """
    result = []
    for e in events:
        e = dict(e)
        midi = int(e["midi"])
        if (
            midi < _MIDI_MIN
            and low_note_mode == "shift"
            and e["amplitude"] >= _SHIFT_MIN_AMPLITUDE
        ):
            e["source_midi"] = midi
            e["octave_shift_applied"] = True
            e["midi"] = _shift_to_playable(midi)
        else:
            e["source_midi"] = None
            e["octave_shift_applied"] = False
        result.append(e)
    return result


def _merge_shifted_duplicates(events: list[dict]) -> list[dict]:
    """Merge same-pitch notes that overlap after octave shifting.

    The shift can create two notes at the same pitch at overlapping times —
    one that was always at that pitch and one that was shifted up to it.
    This pass merges them before string/fret assignment so the assigner
    never sees the conflict.

    Merge rules: earliest start, latest end, loudest amplitude. If either
    source note was octave-shifted, the merged note keeps that flag and its
    source_midi.
    """
    by_midi: dict[int, list[dict]] = defaultdict(list)
    for e in events:
        by_midi[e["midi"]].append(e)

    merged: list[dict] = []
    for group in by_midi.values():
        group = sorted(group, key=lambda e: e["start_s"])
        current = dict(group[0])
        for e in group[1:]:
            if e["start_s"] < current["end_s"]:  # strict overlap
                current["end_s"] = max(current["end_s"], e["end_s"])
                current["amplitude"] = max(current["amplitude"], e["amplitude"])
                if e["octave_shift_applied"]:
                    current["octave_shift_applied"] = True
                    if current["source_midi"] is None:
                        current["source_midi"] = e["source_midi"]
            else:
                merged.append(current)
                current = dict(e)
        merged.append(current)

    return sorted(merged, key=lambda e: e["start_s"])


def _shift_to_playable(midi: int) -> int:
    """Shift midi up by octaves until it reaches _MIDI_MIN."""
    while midi < _MIDI_MIN:
        midi += 12
    return midi
