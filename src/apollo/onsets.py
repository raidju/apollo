"""
L4 · Find note starts.

Turns a stream of pitch readings into one PlayedEvent per note the player
actually played. A held note counts once. Two quick plucks of the same note
count twice. Each note is timed from when it started.

How it decides a new note started (any one of these):
  1. Sound appears after silence, and the pitch holds steady for a few readings.
  2. The pitch moves to a different note and holds there for a few readings.
  3. The same note gets suddenly louder (the string was plucked again).

This module only uses plain Python. It does not touch audio devices or the
screen, so it can be reused anywhere a stream of pitch readings exists.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass

from apollo.pitch import PitchReading

# A reading counts as "a note is sounding" only above these levels.
MIN_CONFIDENCE = 0.60
MIN_RMS = 0.005

# How many readings in a row must agree on a note before we believe it.
# Stops one bad reading (or the messy first moment of a pluck) from
# becoming a fake note.
STABLE_READINGS = 3

# A re-pluck of the same note: the sound gets this many times louder than
# the quietest of the last few readings.
REPLUCK_LOUDNESS_RATIO = 1.8
REPLUCK_LOOKBACK_READINGS = 4

# A reading covers about 46 ms of sound and carries the time of its start. A
# sudden loud pluck is noticed as soon as it enters the end of a reading, so
# the pluck itself is later than that time. Measured on plucked notes: adding
# this much times a re-pluck the same way as a note that starts after silence.
REPLUCK_HEARD_LATER_S = 0.03

# After a note starts, ignore new starts for this long (seconds).
# The attack of one pluck should never count as two notes.
MIN_GAP_BETWEEN_NOTES_S = 0.08

# How many silent readings in a row end the current note.
SILENT_READINGS_TO_END_NOTE = 3


@dataclass
class PlayedEvent:
    """One note the player played. Shape fixed in docs/ARCHITECTURE.md."""

    song_time_s: float
    midi: int
    confidence: float
    # Other notes that may be in the same pluck, but aren't certain enough to
    # score. Hands-free practice uses them to give the player the benefit of the
    # doubt. Only strums.py fills this in.
    maybe: tuple[int, ...] = ()


@dataclass
class _Candidate:
    """A note we think might be starting, waiting to be confirmed."""

    midi: int
    start_time_s: float
    readings_seen: int
    best_confidence: float


class OnsetDetector:
    """Feed it pitch readings one at a time, in time order.

    Call update() with each reading. It returns a PlayedEvent when it is sure a
    new note started, or None otherwise. If a pluck then settles onto another pitch
    within MIN_GAP_BETWEEN_NOTES_S, the midi of that same PlayedEvent is corrected.
    """

    def __init__(self) -> None:
        self._current_midi: int | None = None
        self._candidate: _Candidate | None = None
        self._silent_count = 0
        self._last_onset_time_s = float("-inf")
        self._last_event: PlayedEvent | None = None
        self._recent_rms: deque[float] = deque(maxlen=REPLUCK_LOOKBACK_READINGS)

    def update(self, song_time_s: float, reading: PitchReading) -> PlayedEvent | None:
        """Take one reading stamped with its song time. Return a new note or None."""
        if not _is_sounding(reading):
            self._handle_silence()
            self._recent_rms.append(reading.rms)
            return None

        self._silent_count = 0
        midi = round(reading.midi)

        event = None
        if midi == self._current_midi:
            self._candidate = None
            if self._is_repluck(song_time_s, reading.rms):
                plucked_at_s = song_time_s + REPLUCK_HEARD_LATER_S
                event = self._emit(plucked_at_s, midi, reading.confidence)
        else:
            event = self._track_new_pitch(song_time_s, midi, reading.confidence)

        self._recent_rms.append(reading.rms)
        return event

    def reset(self) -> None:
        """Forget everything. Use before starting a new run."""
        self.__init__()

    def _handle_silence(self) -> None:
        """Count silent readings. Enough of them in a row ends the note."""
        self._candidate = None
        self._silent_count += 1
        if self._silent_count >= SILENT_READINGS_TO_END_NOTE:
            self._current_midi = None

    def _track_new_pitch(
        self, song_time_s: float, midi: int, confidence: float
    ) -> PlayedEvent | None:
        """A pitch that differs from the current note. Confirm it before reporting it."""
        candidate = self._candidate
        if candidate is None or candidate.midi != midi:
            self._candidate = _Candidate(midi, song_time_s, 1, confidence)
            candidate = self._candidate
        else:
            candidate.readings_seen += 1
            candidate.best_confidence = max(candidate.best_confidence, confidence)

        if candidate.readings_seen < STABLE_READINGS:
            return None

        self._candidate = None
        if candidate.start_time_s - self._last_onset_time_s < MIN_GAP_BETWEEN_NOTES_S:
            # Too soon after the last note: this is the same pluck settling
            # onto its real pitch. Correct that note, don't add a new one.
            self._current_midi = midi
            self._last_event.midi = midi
            return None
        return self._emit(candidate.start_time_s, midi, candidate.best_confidence)

    def _is_repluck(self, song_time_s: float, rms: float) -> bool:
        """Same note as before, but a sudden jump in loudness means a new pluck."""
        if not self._recent_rms:
            return False
        if song_time_s - self._last_onset_time_s < MIN_GAP_BETWEEN_NOTES_S:
            return False
        quietest_recent = min(self._recent_rms)
        return rms > REPLUCK_LOUDNESS_RATIO * max(quietest_recent, MIN_RMS)

    def _emit(self, song_time_s: float, midi: int, confidence: float) -> PlayedEvent:
        """Record that a note started and return it."""
        self._current_midi = midi
        self._last_onset_time_s = song_time_s
        self._last_event = PlayedEvent(
            song_time_s=song_time_s, midi=midi, confidence=confidence
        )
        return self._last_event


def _is_sounding(reading: PitchReading) -> bool:
    """True when the reading is loud and clear enough to be a played note."""
    if reading.freq_hz is None:
        return False
    if reading.confidence < MIN_CONFIDENCE:
        return False
    return reading.rms >= MIN_RMS


def find_onsets(
    timed_readings: Iterable[tuple[float, PitchReading]],
) -> list[PlayedEvent]:
    """Run a whole list of (song_time_s, reading) pairs and return every note played."""
    detector = OnsetDetector()
    events = []
    for song_time_s, reading in timed_readings:
        event = detector.update(song_time_s, reading)
        if event is not None:
            events.append(event)
    return events
