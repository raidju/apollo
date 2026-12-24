"""Works out how low the guitar in a song is tuned.

A guitar in standard tuning can't go below low E (MIDI 40). When a song keeps
playing lower notes than that, the guitar was tuned down, so the chart has to
use a lower tuning. Notes are never moved to another octave here.
"""

from __future__ import annotations

STANDARD = [40, 45, 50, 55, 59, 64]  # string 0 (low E) to string 5 (high e)

_NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# The most common tuning for each lowest note.
_LOW_TUNINGS = {
    39: ("Eb standard", [39, 44, 49, 54, 58, 63]),
    38: ("Drop D", [38, 45, 50, 55, 59, 64]),
    37: ("C# standard", [37, 42, 47, 52, 56, 61]),
    36: ("Drop C", [36, 43, 48, 53, 57, 62]),
    35: ("B standard", [35, 40, 45, 50, 54, 59]),
    34: ("Drop A#", [34, 41, 46, 51, 55, 60]),
    33: ("Drop A", [33, 40, 45, 50, 54, 59]),
}

# A few low notes are usually bass or drums leaking in, so a low tuning needs:
_MIN_LOW_SHARE = 0.10  # this share of all notes below low E, and
_LOW_SONG_MIDI = 47  # a quarter of all notes at or below this pitch
_MIN_LOWEST_SHARE = 0.03  # the lowest string is set by at least this share of notes


def detect_tuning(events: list[dict]) -> list[int]:
    """Return the open-string pitches of the tuning these cleaned notes were played in."""
    pitches = sorted(event["midi"] for event in events)
    low_pitches = [midi for midi in pitches if midi < STANDARD[0]]
    if not low_pitches or len(low_pitches) < _MIN_LOW_SHARE * len(pitches):
        return list(STANDARD)
    if pitches[len(pitches) // 4] > _LOW_SONG_MIDI:
        return list(STANDARD)

    ignored = int(_MIN_LOWEST_SHARE * len(pitches))  # stray notes lower than the riff
    lowest = pitches[ignored]
    lowest = min(max(lowest, min(_LOW_TUNINGS)), max(_LOW_TUNINGS))
    _name, strings = _LOW_TUNINGS[lowest]
    return list(strings)


def retune_message(strings: list[int]) -> str:
    """What to tune the guitar to before playing. Empty for standard tuning.

    The notes go from the lowest string up, named the way Apollo's tuner shows them.
    """
    if strings == STANDARD:
        return ""
    return (
        f"Tune your guitar to {tuning_name(strings)}: {' '.join(note_names(strings))}"
    )


def note_names(strings: list[int]) -> list[str]:
    """The note of each open string, without its octave."""
    return [_NOTE_NAMES[midi % 12] for midi in strings]


def tuning_name(strings: list[int]) -> str:
    """Return the name a player would know, such as "Drop D"."""
    if strings == STANDARD:
        return "Standard"
    for name, low_strings in _LOW_TUNINGS.values():
        if strings == low_strings:
            return name
    return "Custom"
