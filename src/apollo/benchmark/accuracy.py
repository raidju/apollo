"""Compares a list of detected notes with the notes that were really played.

Pure Python, no audio and no models, so it can be tested on its own.
Every note is a dict with "start_s" and "midi", the same as in a chart.
"""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_WINDOW_S = 0.05  # the app's own "perfect" timing window


@dataclass
class NoteAccuracy:
    """What happened to every real note, plus how many notes were invented."""

    real_notes: int
    correct: int
    wrong_octave: int
    wrong_note: int
    missed: int
    extra: int
    mean_timing_error_ms: float | None

    @property
    def found_pct(self) -> float:
        """Share of the real notes that were found at the right pitch and time."""
        return _percent(self.correct, self.real_notes)

    @property
    def detected_notes(self) -> int:
        """How many notes were found, right or wrong."""
        return self.correct + self.wrong_octave + self.wrong_note + self.extra

    @property
    def trust_pct(self) -> float:
        """Share of the detected notes that are really in the song."""
        return _percent(self.correct, self.detected_notes)

    @property
    def score(self) -> float:
        """One number from 0 to 100 that is only high when both shares are high."""
        total = self.real_notes + self.detected_notes
        return _percent(2 * self.correct, total)


def compare_notes(
    real_notes: list[dict],
    detected_notes: list[dict],
    window_s: float = DEFAULT_WINDOW_S,
) -> NoteAccuracy:
    """Pair every real note with at most one detected note and count the results.

    Pairs are made in three rounds, so a correct note is never used up by a
    worse match: first the exact pitch, then the same note in another octave,
    then any note at the right time.
    """
    unmatched_real = set(range(len(real_notes)))
    unmatched_detected = set(range(len(detected_notes)))
    counts = []
    timing_errors: list[float] = []

    for pitches_agree in (_same_pitch, _same_note_any_octave, _any_pitch):
        pairs = _pair_up(
            real_notes,
            detected_notes,
            unmatched_real,
            unmatched_detected,
            pitches_agree,
            window_s,
        )
        if pitches_agree is _same_pitch:
            timing_errors = [
                detected_notes[d]["start_s"] - real_notes[r]["start_s"]
                for r, d in pairs
            ]
        counts.append(len(pairs))

    mean_timing_error_ms = None
    if timing_errors:
        mean_timing_error_ms = 1000 * sum(timing_errors) / len(timing_errors)

    return NoteAccuracy(
        real_notes=len(real_notes),
        correct=counts[0],
        wrong_octave=counts[1],
        wrong_note=counts[2],
        missed=len(unmatched_real),
        extra=len(unmatched_detected),
        mean_timing_error_ms=mean_timing_error_ms,
    )


def find_correct(
    real_notes: list[dict],
    detected_notes: list[dict],
    window_s: float = DEFAULT_WINDOW_S,
) -> set[int]:
    """Which detected notes, by their place in the list, were really played."""
    pairs = _pair_up(
        real_notes,
        detected_notes,
        set(range(len(real_notes))),
        set(range(len(detected_notes))),
        _same_pitch,
        window_s,
    )
    return {detected for _real, detected in pairs}


def _pair_up(
    real_notes: list[dict],
    detected_notes: list[dict],
    unmatched_real: set[int],
    unmatched_detected: set[int],
    pitches_agree,
    window_s: float,
) -> list[tuple[int, int]]:
    """Pair notes that agree, closest in time first, and mark them as matched."""
    candidates = []
    for r in unmatched_real:
        for d in unmatched_detected:
            gap_s = abs(real_notes[r]["start_s"] - detected_notes[d]["start_s"])
            if gap_s <= window_s and pitches_agree(
                real_notes[r]["midi"], detected_notes[d]["midi"]
            ):
                candidates.append((gap_s, r, d))

    pairs = []
    for _gap_s, r, d in sorted(candidates):
        if r in unmatched_real and d in unmatched_detected:
            unmatched_real.remove(r)
            unmatched_detected.remove(d)
            pairs.append((r, d))
    return pairs


def _same_pitch(real_midi: int, detected_midi: int) -> bool:
    """The strictest match: exactly the same note."""
    return real_midi == detected_midi


def _same_note_any_octave(real_midi: int, detected_midi: int) -> bool:
    """Matches the right note name even in the wrong octave."""
    return (real_midi - detected_midi) % 12 == 0


def _any_pitch(real_midi: int, detected_midi: int) -> bool:
    """Matches any two notes, so only the timing counts."""
    return True


def _percent(part: int, whole: int) -> float:
    """part out of whole as a percentage, or 0 when there is nothing to count."""
    if whole == 0:
        return 0.0
    return 100.0 * part / whole
