"""
Makes the chords in a chart easier to play.

The player picks one of three settings:
  - as_played: the chart as it is
  - roots:     one note per chord, the one the chord is named after
  - power:     that note plus the note a fifth above it, on two strings next to
               each other

Single notes, such as melodies and riffs, stay as they are.

A chord is found by its notes starting together. Its root is the lowest note
that has its fifth in the chord too. That matters because the lowest note isn't
always the root: a C chord is often played with a low G under it.

This module only uses plain Python, so it can be reused on any platform.
"""

from __future__ import annotations

from apollo.scoring import LONGEST_STRUM_S, STRUM_S

CHORD_MODES = ("as_played", "roots", "power")

FIFTH = 7  # semitones
FLAT_FIFTH = 6
OCTAVE = 12

FRET_MAX = 24

# Shapes this many frets apart or less can be reached without moving the hand far.
NEARBY_FRETS = 4

# A strum that only has notes of the chord before it is the same chord, if it
# comes this soon after. Upstrokes often catch just the high strings.
SAME_CHORD_WITHIN_S = 2.0


def check_chord_mode(mode: str) -> None:
    """Stop with a clear message if this isn't a setting the player can pick."""
    if mode not in CHORD_MODES:
        raise ValueError(f"Chord setting must be one of {CHORD_MODES}, got {mode!r}")


def group_strums(notes: list[dict]) -> list[list[dict]]:
    """Group notes that start almost together, in time order.

    Uses the same limits as scoring, so both see the same chords.
    """
    strums: list[list[dict]] = []
    for note in sorted(notes, key=lambda n: n["start_s"]):
        if strums and _is_same_strum(strums[-1], note):
            strums[-1].append(note)
        else:
            strums.append([note])
    return strums


def _is_same_strum(strum: list[dict], note: dict) -> bool:
    """True when a note follows so closely that the pick is still crossing the strings."""
    # Rounded, so that notes exactly 40 ms apart count as 40 ms.
    since_last_note_s = round(note["start_s"] - strum[-1]["start_s"], 4)
    since_first_note_s = round(note["start_s"] - strum[0]["start_s"], 4)
    return since_last_note_s <= STRUM_S and since_first_note_s <= LONGEST_STRUM_S


def simplify_chart(chart: dict, mode: str) -> dict:
    """Return a copy of the chart with its chords made easier.

    The copy says which setting it was made with, in chord_mode.
    Notes keep an id from the strum they replace, so grades still point at the
    right moment in the song.
    """
    check_chord_mode(mode)
    if mode == "as_played":
        return {**chart, "chord_mode": mode}

    simpler: list[dict] = []
    chord: list[dict] = []  # the last strum that wasn't just part of a chord
    root: dict = {}  # its root note
    last_strum_s = float("-inf")
    hand_fret = 0
    for number, strum in enumerate(group_strums(chart["notes"])):
        if len(strum) == 1:
            simpler.append(dict(strum[0]))
            continue

        start_s = strum[0]["start_s"]
        is_recent = start_s - last_strum_s <= SAME_CHORD_WITHIN_S
        if not (is_recent and _pitch_names(strum) <= _pitch_names(chord)):
            chord = strum
            root = find_root(strum)
        last_strum_s = start_s

        shape = [(root["string"], root["fret"])]
        if mode == "power" and _fits_power_chord(root, chord):
            shape = _power_shape(root["midi"], chart, hand_fret) or shape
        hand_fret = shape[0][1]
        simpler.extend(_play_shape(shape, strum, number, chart))

    return {**chart, "notes": _stop_reused_strings(simpler), "chord_mode": mode}


def find_root(strum: list[dict]) -> dict:
    """The note the chord is named after: the lowest one whose fifth is there too.

    Without any fifth, it's the lowest note.
    """
    low_to_high = sorted(strum, key=lambda note: note["midi"])
    for note in low_to_high:
        if (note["midi"] + FIFTH) % OCTAVE in _pitch_names(strum):
            return note
    return low_to_high[0]


def _pitch_names(notes: list[dict]) -> set[int]:
    """Which of the 12 notes are used, in any octave. 0 is C, 1 is C#, and so on."""
    return {note["midi"] % OCTAVE for note in notes}


def _fits_power_chord(root: dict, chord: list[dict]) -> bool:
    """False for diminished chords. Their fifth is lower, so a normal one clashes."""
    names = _pitch_names(chord)
    has_fifth = (root["midi"] + FIFTH) % OCTAVE in names
    has_flat_fifth = (root["midi"] + FLAT_FIFTH) % OCTAVE in names
    return has_fifth or not has_flat_fifth


def _power_shape(
    root_midi: int, chart: dict, hand_fret: int
) -> list[tuple[int, int]] | None:
    """Where to play a root and its fifth, as (string, fret) pairs.

    Stays near the last chord if it can, then picks the lowest frets. None if
    no two neighboring strings can play it.
    """
    open_notes = [note + chart["capo"] for note in chart["tuning"]]
    shapes = []
    for string in range(len(open_notes) - 1):
        root_fret = root_midi - open_notes[string]
        fifth_fret = root_midi + FIFTH - open_notes[string + 1]
        if 0 <= root_fret <= FRET_MAX and 0 <= fifth_fret <= FRET_MAX:
            shapes.append([(string, root_fret), (string + 1, fifth_fret)])

    def effort(shape: list[tuple[int, int]]) -> tuple[bool, int]:
        """Shapes near the hand come first, then the ones lowest on the neck."""
        root_fret = shape[0][1]
        return abs(root_fret - hand_fret) > NEARBY_FRETS, root_fret

    return min(shapes, key=effort, default=None)


def _play_shape(
    shape: list[tuple[int, int]], strum: list[dict], number: int, chart: dict
) -> list[dict]:
    """Chart notes for a shape, played when the strum was and held as long."""
    end_s = max(note["end_s"] for note in strum)
    return [
        {
            "id": replaced["id"],
            "start_s": strum[0]["start_s"],
            "end_s": end_s,
            "midi": chart["tuning"][string] + chart["capo"] + fret,
            "string": string,
            "fret": fret,
            "chord": number if len(shape) > 1 else None,
        }
        for replaced, (string, fret) in zip(strum, shape)
    ]


def _stop_reused_strings(notes: list[dict]) -> list[dict]:
    """End a note when its string is played again. A string can't ring twice."""
    last_on_string: dict[int, dict] = {}
    for note in notes:
        last = last_on_string.get(note["string"])
        if last is not None:
            last["end_s"] = min(last["end_s"], note["start_s"])
        last_on_string[note["string"]] = note
    return notes
