"""
L4 · Hear strums.

onsets.py follows one pitch at a time, so it gets lost when several strings ring
together. This module listens to whole plucks instead: it waits for a sudden
attack, then looks at which notes are in the sound right after it.

How it finds the notes in a pluck:
  1. A string rings at its own pitch plus overtones at 2x, 3x, 4x... that pitch.
  2. Every guitar note gets a score: how strong the sound is at all its overtones.
  3. The best note is kept, its overtones are turned down, and the rest are
     scored again, until nothing strong is left.

It reports one PlayedEvent per note, all with the time of the attack.

This module only uses plain Python and numpy, so it can be reused on any platform.
"""

from __future__ import annotations

from collections import deque

import numpy as np

from apollo.onsets import MIN_RMS, PlayedEvent

# ── Finding attacks ──────────────────────────────────────────────────

# How much the sound has to jump between two frames to be an attack, and how
# much more than the recent jumps.
ATTACK_JUMP = 0.08
JUMP_OVER_RECENT = 1.5
RECENT_FRAMES = 15

# An attack is the biggest jump among this many frames on each side.
FRAMES_EACH_SIDE = 2

# Attacks closer together than this are the same strum.
MIN_GAP_S = 0.06

# If the sound is this much quieter after the attack than before it, that was the
# noise of a string being muted, not a pluck.
QUIETER_IS_NOT_A_PLUCK = 0.35

# Loudness is judged against the loudest recent sound, so a quiet mic works as
# well as a loud one. That memory fades by this much every frame (12 ms).
LOUDEST_FADE = 0.997
LOUDEST_FLOOR = 0.002

# Each frame starts a quarter of a frame after the last one (see audio_io.py).
FRAMES_OVERLAP = 4

# ── Finding the notes in an attack ───────────────────────────────────

# Low A on a tuned-down guitar, up to the 24th fret of the high E string.
LOWEST_MIDI = 33
HIGHEST_MIDI = 88

OVERTONES = 10
HIGHEST_OVERTONE_HZ = 5000.0
MAX_NOTES = 6  # a guitar has six strings

# A note has to score this well, and this well next to the best note.
MIN_SCORE = 1.5
MIN_SHARE_OF_BEST = 0.35

# A note may be in the pluck if it scores this well next to the best note, before
# any overtones are turned down.
MAYBE_SHARE_OF_BEST = 0.65

# Listen from just after the pick noise, for about 140 ms (times at 44.1 kHz).
SKIP_SAMPLES = 200
LISTEN_SAMPLES = 6144
SPECTRUM_SAMPLES = 16384


class StrumListener:
    """Feed it the same frames as the pitch detector, in time order.

    update() returns the notes of a pluck once enough of it has been heard,
    about 0.15 s after it happened. Most of the time it returns an empty list.
    """

    def __init__(self, sample_rate: int, frame_size: int) -> None:
        self._sample_rate = sample_rate
        self._frame_size = frame_size
        self._hop_size = frame_size // FRAMES_OVERLAP
        # Sample counts above are for 44.1 kHz. Faster recordings need more.
        self._scale = max(1, round(sample_rate / 44100))
        self._note_finder = _NoteFinder(sample_rate, self._scale)

        self._loudest = LOUDEST_FLOOR
        self._last_spectrum: np.ndarray | None = None
        self._jumps: deque[float] = deque(maxlen=RECENT_FRAMES + 2 * FRAMES_EACH_SIDE)
        self._last_attack_sample = float("-inf")
        self._last_attack_jump = 0.0

        # The most recent audio, and the number of its first sample.
        self._audio = np.zeros(0, dtype=np.float32)
        self._audio_start = 0
        self._waiting_attacks: deque[tuple[int, float]] = deque()

    def update(self, song_time_s: float, frame: np.ndarray) -> list[PlayedEvent]:
        """Take one frame stamped with its song time. Return the notes of a finished pluck."""
        frame_start = self._remember(frame)
        self._jumps.append(self._jump(frame))
        self._check_for_attack(frame_start, song_time_s, frame)

        if not self._waiting_attacks:
            return []
        attack_sample, attack_time_s = self._waiting_attacks[0]
        first = attack_sample + SKIP_SAMPLES * self._scale - self._audio_start
        last = first + LISTEN_SAMPLES * self._scale
        if last > len(self._audio):
            return []  # not enough of it heard yet
        self._waiting_attacks.popleft()
        sound = self._audio[first:last]
        before = self._audio[
            max(0, attack_sample - self._audio_start - self._frame_size) :
        ]
        if _loudness(sound) < QUIETER_IS_NOT_A_PLUCK * _loudness(
            before[: self._frame_size // 2]
        ):
            return []
        notes = self._note_finder.find(sound)
        maybe = self._note_finder.maybe(sound) if notes else ()
        return [PlayedEvent(attack_time_s, midi, share, maybe) for midi, share in notes]

    def _remember(self, frame: np.ndarray) -> int:
        """Add the new part of the frame to the recent audio. Returns its first sample."""
        is_first = len(self._audio) == 0
        new_part = frame if is_first else frame[-self._hop_size :]
        self._audio = np.concatenate([self._audio, new_part])

        keep = 2 * LISTEN_SAMPLES * self._scale
        drop = max(0, len(self._audio) - keep)
        self._audio = self._audio[drop:]
        self._audio_start += drop
        return self._audio_start + len(self._audio) - self._frame_size

    def _jump(self, frame: np.ndarray) -> float:
        """How much louder the newest half of this frame is than the last one, over all pitches."""
        newest = frame[len(frame) // 2 :]
        spectrum = np.abs(np.fft.rfft(newest * np.hanning(len(newest))))
        spectrum = spectrum[1:200] * 2 / len(newest)

        previous = self._last_spectrum
        self._last_spectrum = spectrum
        self._loudest = max(spectrum.max(), self._loudest * LOUDEST_FADE, LOUDEST_FLOOR)
        if previous is None:
            return 0.0
        louder = np.log1p(100 * spectrum / self._loudest)
        louder -= np.log1p(100 * previous / self._loudest)
        return float(np.maximum(louder, 0).mean())

    def _check_for_attack(
        self, frame_start: int, song_time_s: float, frame: np.ndarray
    ) -> None:
        """Decide if the frame a couple of frames ago was an attack."""
        jumps = list(self._jumps)
        if len(jumps) < 2 * FRAMES_EACH_SIDE + 1:
            return
        middle = len(jumps) - 1 - FRAMES_EACH_SIDE
        jump = jumps[middle]
        recent = jumps[:middle]

        if jump < max(jumps[middle - FRAMES_EACH_SIDE :]):
            return
        if jump < max(ATTACK_JUMP, JUMP_OVER_RECENT * float(np.median(recent)) + 0.02):
            return
        if _loudness(frame) < MIN_RMS:
            return

        # The jump was measured in the newest half of its frame, so the attack is
        # three quarters of the way through that frame.
        offset = self._frame_size * 3 // 4 - FRAMES_EACH_SIDE * self._hop_size
        attack_sample = frame_start + offset
        if attack_sample - self._last_attack_sample < MIN_GAP_S * self._sample_rate:
            # One pluck can jump twice: the finger or pick touches the string,
            # then lets it ring. The bigger jump is the note.
            if jump <= self._last_attack_jump:
                return
            self._waiting_attacks.pop()
        self._last_attack_sample = attack_sample
        self._last_attack_jump = jump
        attack_time_s = song_time_s + offset / self._sample_rate
        self._waiting_attacks.append((attack_sample, attack_time_s))


class _NoteFinder:
    """Works out which guitar notes are in a short piece of sound."""

    def __init__(self, sample_rate: int, scale: int) -> None:
        self._spectrum_samples = SPECTRUM_SAMPLES * scale
        self._midis = np.arange(LOWEST_MIDI, HIGHEST_MIDI + 1)
        hz_per_step = sample_rate / self._spectrum_samples

        # For each note and overtone, the part of the spectrum where it would be:
        # within 0.4 of a semitone either way.
        note_hz = 440.0 * 2 ** ((self._midis - 69) / 12)
        overtone_hz = note_hz[:, None] * np.arange(1, OVERTONES + 1)
        self._starts = (overtone_hz * 2 ** (-0.4 / 12) / hz_per_step).astype(int) + 1
        self._ends = (overtone_hz * 2 ** (0.4 / 12) / hz_per_step).astype(int) + 2

        # Higher overtones say less about the note, so they count less.
        weights = 1 / (1 + 0.5 * np.arange(OVERTONES))
        weights = np.where(overtone_hz < HIGHEST_OVERTONE_HZ, weights, 0.0)
        self._weights = weights / weights.sum(axis=1, keepdims=True)

    def find(self, sound: np.ndarray) -> list[tuple[int, float]]:
        """Return (midi, score compared to the best note), best first."""
        spectrum = self._even_spectrum(sound)
        notes: list[tuple[int, float]] = []
        best_score = 0.0
        while len(notes) < MAX_NOTES:
            scores = self._score_every_note(spectrum)
            best = int(scores.argmax())
            best_score = best_score or scores[best]
            if scores[best] < max(MIN_SCORE, MIN_SHARE_OF_BEST * best_score):
                break
            notes.append((int(self._midis[best]), float(scores[best] / best_score)))
            self._turn_down(spectrum, best)
        return notes

    def maybe(self, sound: np.ndarray) -> tuple[int, ...]:
        """Every note that could be in the sound, even if find() leaves it out.

        find() sometimes picks a note an octave or more too low, because the notes
        of a chord can look like its overtones. Turning those down then hides the
        real notes. Here nothing is turned down, so the real notes are listed too,
        along with some that weren't played.
        """
        scores = self._score_every_note(self._even_spectrum(sound))
        middle, below, above = scores[1:-1], scores[:-2], scores[2:]
        is_peak = (middle >= below) & (middle >= above)
        is_strong = middle >= MAYBE_SHARE_OF_BEST * scores.max()
        return tuple(int(midi) for midi in self._midis[1:-1][is_peak & is_strong])

    def _even_spectrum(self, sound: np.ndarray) -> np.ndarray:
        """How far each frequency stands out from the ones around it.

        Without this, loud low strings would hide quiet high ones.
        """
        spectrum = np.abs(
            np.fft.rfft(sound * np.hanning(len(sound)), self._spectrum_samples)
        )
        nearby = _moving_average(spectrum, 201)
        stands_out = spectrum / (nearby + 0.02 * spectrum.max() + 1e-9)
        return np.minimum(stands_out, 12.0)

    def _score_every_note(self, spectrum: np.ndarray) -> np.ndarray:
        """For every guitar note, the average strength of its overtones."""
        # reduceat takes the maximum of each start:end slice. It also returns the
        # slices in between, which [::2] skips.
        edges = np.stack([self._starts, self._ends], axis=-1).ravel()
        edges = np.minimum(edges, len(spectrum) - 1)
        strengths = np.maximum.reduceat(spectrum, edges)[::2].reshape(
            self._starts.shape
        )
        return (strengths * self._weights).sum(axis=1)

    def _turn_down(self, spectrum: np.ndarray, note: int) -> None:
        """Quiet a found note's overtones, so the next note can be heard."""
        for start, end in zip(self._starts[note], self._ends[note], strict=True):
            spectrum[max(0, start - 22) : end + 22] *= 0.1


def _loudness(sound: np.ndarray) -> float:
    """The average level of a piece of sound (RMS)."""
    return float(np.sqrt(np.mean(sound**2))) if len(sound) else 0.0


def _moving_average(values: np.ndarray, width: int) -> np.ndarray:
    """The average of the values around each value. Shorter at the two ends."""
    totals = np.concatenate([[0.0], np.cumsum(values)])
    positions = np.arange(len(values))
    first = np.maximum(positions - width // 2, 0)
    last = np.minimum(positions + width // 2 + 1, len(values))
    return (totals[last] - totals[first]) / (last - first)
