"""Removes notes that nobody really played, using simple rules.

Used for synth leads, low-tuned guitars and other instruments. A guitar in
standard tuning goes through note_filter instead, which misses fewer notes.
"""

from __future__ import annotations

from collections import defaultdict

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


def clean_notes(events: list[dict]) -> list[dict]:
    """Remove junk from a raw Basic Pitch note list.

    Runs six steps in order — each is small and tested independently. The last
    drops ghost notes: harmonics Basic Pitch adds above louder concurrent notes.
    """
    events = _drop_out_of_range(events)
    events = _drop_short_or_quiet(events)
    events = _drop_quiet_for_this_song(events)
    events = _drop_octave_doubles(events)
    events = _merge_same_pitch(events)
    return [e for e in events if not _is_ghost(e, events)]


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
