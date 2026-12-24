"""
tuner.py: turns raw pitch readings into a steady tuner display.

Raw readings wobble: a string starts sharp when plucked, and a fading note
drops in and out. The display smooths that out. Everything here is counted in
readings, and the tuner screens take about 20 readings a second.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Optional

from apollo.pitch import PitchReading


STANDARD_TUNING = [40, 45, 50, 55, 59, 64]  # E2 A2 D3 G3 B3 E4

_NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']

MIN_CONFIDENCE = 0.8        # readings less certain than this are ignored
FADING_CONFIDENCE = 0.5     # enough to keep showing a note that was already clear
AVERAGE_READINGS = 6        # cents shown are the average of this many (0.3 s)
HOLD_READINGS = 10          # keep a faded note on screen for up to this long (0.5 s)
PLUCK_LOUDNESS_JUMP = 1.5   # this many times louder than just before means a new pluck
PLUCK_SKIP_READINGS = 2     # readings ignored at the start of a pluck (0.1 s)
NOTE_CHANGE_DISTANCE = 0.6  # semitones away before it can count as a different note
NOTE_CHANGE_READINGS = 3    # readings in a row needed before the note changes
IN_TUNE_ENTER_CENTS = 3.0   # the in-tune light comes on inside this...
IN_TUNE_LEAVE_CENTS = 7.0   # ...and only goes off outside this


@dataclass
class TunerDisplay:
    """What the tuner screen shows. cents is how far off the note is (minus is flat).

    likely_string counts from 0, the lowest string.
    """

    note_name: str
    cents: float
    likely_string: int
    in_tune: bool


def _midi_to_note_name(midi_int: int) -> str:
    """The name of a note with its octave, so 40 gives "E2"."""
    octave = (midi_int // 12) - 1
    name = _NOTE_NAMES[midi_int % 12]
    return f"{name}{octave}"


def _nearest_string(midi_int: int) -> int:
    """Which string, counted from 0, has the open note closest to this one."""
    distances = [abs(midi_int - s) for s in STANDARD_TUNING]
    return distances.index(min(distances))


class Tuner:
    """Feed it every reading, clear or not. It decides what the screen should show."""

    def __init__(self, history_size: int = 5) -> None:
        self._history: deque[float] = deque(maxlen=history_size)
        self._averages: deque[float] = deque(maxlen=AVERAGE_READINGS)
        self._recent_loudness: deque[float] = deque(maxlen=3)
        self.reset()

    def reset(self) -> None:
        """Forget everything, as if the tuner was just opened."""
        self._history.clear()
        self._averages.clear()
        self._recent_loudness.clear()
        self._note: Optional[int] = None
        self._display: Optional[TunerDisplay] = None
        self._readings_to_skip = 0
        self._heard_count = 0
        self._unclear_count = 0
        self._other_note_count = 0

    def update(self, reading: PitchReading) -> Optional[TunerDisplay]:
        """Take one reading and return what to show, or None to show nothing."""
        new_pluck = self._is_new_pluck(reading.rms)
        if reading.freq_hz is None or reading.confidence < MIN_CONFIDENCE:
            if self._is_still_fading(reading):
                self._unclear_count = 0
                return self._display
            return self._hold_last_display()
        self._unclear_count = 0

        if new_pluck:
            self._readings_to_skip = PLUCK_SKIP_READINGS
        if self._readings_to_skip > 0:
            self._readings_to_skip -= 1
            return self._display

        if not self._belongs_to_current_note(reading.midi):
            return self._display

        self._heard_count += 1
        self._history.append(reading.midi)
        middle_reading = sorted(self._history)[len(self._history) // 2]
        self._averages.append(middle_reading)
        steady_midi = sum(self._averages) / len(self._averages)
        self._display = self._make_display(steady_midi)
        return self._display

    def _is_new_pluck(self, loudness: float) -> bool:
        """True when the sound just got much louder than it was a moment ago."""
        quietest = min(self._recent_loudness, default=loudness)
        self._recent_loudness.append(loudness)
        return loudness > quietest * PLUCK_LOUDNESS_JUMP

    def _is_still_fading(self, reading: PitchReading) -> bool:
        """True when a well-established note is dying away but still on pitch."""
        return (
            reading.freq_hz is not None
            and reading.confidence >= FADING_CONFIDENCE
            and self._heard_count >= HOLD_READINGS
            and abs(reading.midi - self._note) <= NOTE_CHANGE_DISTANCE
        )

    def _hold_last_display(self) -> Optional[TunerDisplay]:
        """Nothing clear is playing: keep the last display briefly, then clear it.

        A note is never kept longer than it was heard, so a bump on the strings
        doesn't stay on screen like a real note.
        """
        self._unclear_count += 1
        if self._unclear_count > min(HOLD_READINGS, self._heard_count):
            self.reset()
        return self._display

    def _belongs_to_current_note(self, midi: float) -> bool:
        """Decide if a reading counts, switching notes once a new one is certain."""
        if self._note is not None and abs(midi - self._note) <= NOTE_CHANGE_DISTANCE:
            self._other_note_count = 0
            return True
        self._other_note_count += 1
        if self._note is not None and self._other_note_count < NOTE_CHANGE_READINGS:
            return False
        # Start fresh, so the needle doesn't slide over from the old note.
        self._note = round(midi)
        self._heard_count = 0
        self._other_note_count = 0
        self._history.clear()
        self._averages.clear()
        return True

    def _make_display(self, steady_midi: float) -> TunerDisplay:
        """Build the display, keeping the in-tune light from flickering at the edge."""
        cents = 100.0 * (steady_midi - self._note)
        was_in_tune = self._display is not None and self._display.in_tune
        limit = IN_TUNE_LEAVE_CENTS if was_in_tune else IN_TUNE_ENTER_CENTS
        return TunerDisplay(
            note_name=_midi_to_note_name(self._note),
            cents=cents,
            likely_string=_nearest_string(self._note),
            in_tune=abs(cents) <= limit,
        )
