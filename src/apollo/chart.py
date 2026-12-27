"""Turns the raw notes heard in a song into a guitar tab that can be played.

It works in three stages: remove notes that nobody really played, pick the
tuning, then choose a string and fret for every note without making the hand
jump around the neck. build_chart runs all of it.
"""

from __future__ import annotations

from collections import defaultdict

from apollo.store import SongStore
from apollo.tuning import STANDARD, detect_tuning

_CAPO = 0
_MIDI_MIN = STANDARD[0]  # lowest note in standard tuning (open low E)
_MIDI_MAX = 86  # highest note kept after fret assignment
_FRET_MAX = 24

# clean_notes thresholds
_CLEAN_MIDI_MIN = 33
_CLEAN_MIDI_MAX = 88
_MIN_DURATION_S = 0.06
_MIN_AMPLITUDE = 0.30
# A note must also have this share of the loudness the louder notes in the same
# song reach (three quarters of the notes are quieter than that level). False
# notes are quiet next to the real ones, however loud the song is.
_MIN_SONG_LOUDNESS = 0.6
_ONSET_WINDOW_S = 0.04
_OCTAVE_INTERVALS = (12, 19)
# Two notes an octave apart that start together are both kept when they are about
# equally loud. If one has less than this share of the other's loudness, it is false.
_OCTAVE_MIN_LOUDNESS = 0.8
# Overtones two and three octaves up. These are weaker than the ones above,
# so a ghost here only needs to be quieter than its parent, not half as loud.
_WIDE_OCTAVE_INTERVALS = (24, 36)

# A note that starts as the last one of the same pitch ends is a new pick of the
# string, unless it is much quieter; then it is the same note still ringing.
_REPEAT_MAX_OVERLAP_S = 0.02
_REPEAT_MIN_LOUDNESS = 0.8

_FIFTH = 7

# octave-shift thresholds
_SHIFT_MIN_AMPLITUDE = 0.40


class NoNotesError(ValueError):
    """There is nothing to play in this song. The message is for the player."""


def build_chart(song_id: str, target: str, store: SongStore) -> None:
    """Build a chart from the raw note list and write chart/<target>.json.

    Steps:
    1. Sort by start_s (guarantee 1).
    2. clean_notes: drop junk, merge duplicates.
    3. Drop ghost notes — harmonics Basic Pitch adds above louder concurrent notes.
    4. Pick the tuning. By default a low song gets a low tuning. With
       low_note_mode="shift" it stays in standard tuning and its low notes move
       up an octave, then any same-pitch overlaps the shift created are merged.
    5. Assign string and fret, staying within 4 frets of the previous position.
    All 5 chart guarantees from ARCHITECTURE.md are satisfied. Raises NoNotesError
    when no notes are left.
    """
    song_data = store.read_song(song_id)
    low_note_mode = song_data.get("low_note_mode", "drop")

    notes_data = store.read_notes(song_id, target)
    events = sorted(notes_data["events"], key=lambda e: e["start_s"])
    events = clean_notes(events)
    events = [e for e in events if not _is_ghost(e, events)]
    tuning = list(STANDARD) if low_note_mode == "shift" else detect_tuning(events)
    events = _apply_shifts(events, low_note_mode)
    events = _merge_shifted_duplicates(events)

    chart_notes: list[dict] = []
    last_note: dict[int, dict] = {}
    last_end: dict[int, float] = {}
    prev_fret: int | None = None

    for event in events:
        if event["end_s"] <= event["start_s"]:
            continue

        midi = event["midi"]
        if midi < tuning[0] or midi > _MIDI_MAX:
            continue

        result = _assign_string_fret(
            midi, prev_fret, last_end, event["start_s"], tuning
        )
        if result is None:
            _stop_ringing_note(midi, last_note, last_end, event["start_s"], tuning)
            result = _assign_string_fret(
                midi, prev_fret, last_end, event["start_s"], tuning
            )
        if result is None:
            continue

        assigned_string, assigned_fret = result
        last_end[assigned_string] = event["end_s"]
        prev_fret = assigned_fret

        chart_notes.append(
            {
                "id": len(chart_notes),
                "start_s": float(event["start_s"]),
                "end_s": float(event["end_s"]),
                "midi": midi,
                "string": assigned_string,
                "fret": assigned_fret,
                "chord": None,
                "octave_shift_applied": event["octave_shift_applied"],
                "source_midi": event["source_midi"],
            }
        )
        last_note[assigned_string] = chart_notes[-1]

    if not chart_notes:
        raise NoNotesError("Apollo found no guitar notes in this song.")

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


def clean_notes(events: list[dict]) -> list[dict]:
    """Remove junk from a raw Basic Pitch note list.

    Runs five steps in order — each is small and tested independently.
    """
    events = _drop_out_of_range(events)
    events = _drop_short_or_quiet(events)
    events = _drop_quiet_for_this_song(events)
    events = _drop_octave_doubles(events)
    events = _merge_same_pitch(events)
    return events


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


def _drop_out_of_range(events: list[dict]) -> list[dict]:
    """Drop notes whose MIDI pitch is outside [_CLEAN_MIDI_MIN, _CLEAN_MIDI_MAX]."""
    return [e for e in events if _CLEAN_MIDI_MIN <= e["midi"] <= _CLEAN_MIDI_MAX]


def _drop_short_or_quiet(events: list[dict]) -> list[dict]:
    """Drop notes shorter than _MIN_DURATION_S or quieter than _MIN_AMPLITUDE."""
    return [
        e
        for e in events
        if (e["end_s"] - e["start_s"]) >= _MIN_DURATION_S
        and e["amplitude"] >= _MIN_AMPLITUDE
    ]


def _drop_quiet_for_this_song(events: list[dict]) -> list[dict]:
    """Drop notes that are much quieter than the louder notes of the same song."""
    if not events:
        return []
    amplitudes = sorted(e["amplitude"] for e in events)
    loud_level = amplitudes[3 * len(amplitudes) // 4]
    return [e for e in events if e["amplitude"] >= _MIN_SONG_LOUDNESS * loud_level]


def _drop_octave_doubles(events: list[dict]) -> list[dict]:
    """When two notes start within _ONSET_WINDOW_S and are an octave or octave+fifth
    apart, drop the quieter one if it is clearly quieter, because it is usually an
    overtone and not a played note.

    A pair is left alone when the fifth above the lower note is there too: that is
    a power chord or a full chord, and its octave notes are really played.
    """
    to_drop: set[int] = set()
    for i in range(len(events)):
        for j in range(i + 1, len(events)):
            if not _start_together(events[i], events[j]):
                continue
            if abs(events[i]["midi"] - events[j]["midi"]) not in _OCTAVE_INTERVALS:
                continue
            lower = min(events[i], events[j], key=lambda e: e["midi"])
            if _has_fifth_above(lower, events):
                continue
            if events[j]["amplitude"] < _OCTAVE_MIN_LOUDNESS * events[i]["amplitude"]:
                to_drop.add(j)
            elif events[i]["amplitude"] < _OCTAVE_MIN_LOUDNESS * events[j]["amplitude"]:
                to_drop.add(i)
    return [e for idx, e in enumerate(events) if idx not in to_drop]


def _start_together(a: dict, b: dict) -> bool:
    """True when two notes start so close together that they count as one strum."""
    return abs(a["start_s"] - b["start_s"]) <= _ONSET_WINDOW_S


def _has_fifth_above(lower: dict, events: list[dict]) -> bool:
    """Return True if the note a fifth above `lower` starts together with it."""
    return any(
        e["midi"] - lower["midi"] == _FIFTH and _start_together(e, lower)
        for e in events
    )


def _merge_same_pitch(events: list[dict]) -> list[dict]:
    """Join same-pitch notes that are really one note, and keep real repeats apart.

    A joined note spans from the earliest start to the latest end and keeps the
    loudest amplitude. A repeat ends the note before it, so the two never overlap.
    Events must be sorted by start_s on entry; output is also sorted by start_s.
    """
    by_midi: dict[int, list[dict]] = defaultdict(list)
    for e in events:
        by_midi[e["midi"]].append(e)

    merged: list[dict] = []
    for group in by_midi.values():
        group = sorted(group, key=lambda e: e["start_s"])
        current = dict(group[0])
        for e in group[1:]:
            if _is_same_note(current, e):
                current["end_s"] = max(current["end_s"], e["end_s"])
                current["amplitude"] = max(current["amplitude"], e["amplitude"])
            else:
                current["end_s"] = min(current["end_s"], e["start_s"])
                merged.append(current)
                current = dict(e)
        merged.append(current)

    return sorted(merged, key=lambda e: e["start_s"])


def _is_same_note(current: dict, following: dict) -> bool:
    """Return True if `following` is `current` still ringing, not a new pick."""
    overlap_s = current["end_s"] - following["start_s"]
    if overlap_s < 0:
        return False
    if overlap_s > _REPEAT_MAX_OVERLAP_S:
        return True
    if following["start_s"] - current["start_s"] < _MIN_DURATION_S:
        return True
    return following["amplitude"] < _REPEAT_MIN_LOUDNESS * current["amplitude"]


def _is_ghost(note: dict, all_events: list[dict]) -> bool:
    """Return True if note is a harmonic artifact above a louder concurrent note.

    Two kinds count as ghosts:
    - one octave (or octave + fifth) up, when the lower note is at least twice as loud;
    - two or three octaves up, when the lower note is louder at all.
    """
    for other in all_events:
        if other is note:
            continue
        concurrent = (
            note["start_s"] < other["end_s"] and other["start_s"] < note["end_s"]
        )
        if not concurrent:
            continue
        interval = note["midi"] - other["midi"]
        if (
            interval in _OCTAVE_INTERVALS
            and other["amplitude"] >= 2.0 * note["amplitude"]
        ):
            return True
        if (
            interval in _WIDE_OCTAVE_INTERVALS
            and other["amplitude"] > note["amplitude"]
        ):
            return True
    return False


def _stop_ringing_note(
    midi: int,
    last_note: dict[int, dict],
    last_end: dict[int, float],
    start_s: float,
    tuning: list[int],
) -> None:
    """Free a string for midi by ending an older note that is still ringing on it.

    That is what happens on a real guitar: playing a string stops its last note.
    Notes that started just now are part of the same chord and are never cut.
    """
    ringing = [
        string
        for string, note in last_note.items()
        if note["end_s"] > start_s
        and start_s - note["start_s"] > _ONSET_WINDOW_S
        and 0 <= midi - tuning[string] - _CAPO <= _FRET_MAX
    ]
    if not ringing:
        return
    oldest = min(ringing, key=lambda string: last_note[string]["start_s"])
    last_note[oldest]["end_s"] = float(start_s)
    last_end[oldest] = start_s


def _assign_string_fret(
    midi: int,
    prev_fret: int | None,
    last_end: dict[int, float],
    start_s: float,
    tuning: list[int],
) -> tuple[int, int] | None:
    """Return (string, fret) for midi, or None if no string can play it.

    Prefers options within 4 frets of the previous placed note; breaks
    ties by lowest fret. Falls back to globally lowest fret if nothing is nearby.
    """
    valid = []
    for string_idx, open_note in enumerate(tuning):
        fret = midi - open_note - _CAPO
        if 0 <= fret <= _FRET_MAX and start_s >= last_end.get(string_idx, 0.0):
            valid.append((string_idx, fret))

    if not valid:
        return None

    if prev_fret is not None:
        nearby = [(s, f) for s, f in valid if abs(f - prev_fret) <= 4]
        if nearby:
            return min(nearby, key=lambda x: x[1])

    return min(valid, key=lambda x: x[1])
