"""Works out which note is sounding in a short piece of audio.

It uses a known method called YIN. A steady note repeats the same wave over and
over. YIN slides a copy of the sound along itself and looks for the shift (the
"lag", counted in samples) where the two line up best. That shift is the length
of one cycle, and sample rate / cycle length is the frequency.

The tuner and the play-along scoring both use detect().
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

import numpy as np


@dataclass
class PitchReading:
    """What was heard in one frame of audio.

    freq_hz is None when the frame was too quiet to hear a note. midi is the note
    number with decimals, so 69.1 is a little sharp of A4. confidence goes from
    0 to 1, and rms is how loud the frame was.
    """

    freq_hz: Optional[float]
    midi: float
    confidence: float
    rms: float


_SILENCE_RMS = 1e-4
_THRESHOLD = 0.10
_CLOSE_TO_BEST = 0.10  # a dip this close to the deepest one counts as just as good
_NEAR_PERFECT = 0.03  # a dip this deep is trusted as one whole cycle
_OCTAVE_RATIO = 0.25  # twice the period wins if its dip is under this share of the first one


def _pick_period(cmndf: np.ndarray, tau_min: int, tau_max: int) -> int:
    """Choose the lag that is one whole cycle of the note. Lower dip = better match.

    Two, three or four cycles match about as well as one, so the first good dip
    wins, not the deepest. That keeps a high note from being read too low.
    """
    deepest = float(np.min(cmndf[tau_min : tau_max + 1]))
    good_enough = max(_THRESHOLD, deepest + _CLOSE_TO_BEST)
    tau = tau_min
    while cmndf[tau] >= good_enough:
        tau += 1
    # Walk down to the bottom of this dip.
    while tau + 1 <= tau_max and cmndf[tau + 1] < cmndf[tau]:
        tau += 1
    if cmndf[tau] < _NEAR_PERFECT:
        return tau

    # A bright string can look like it repeats after half a cycle. If twice as long
    # matches far better, that was only half, and the note is an octave lower.
    margin = max(2, round(0.06 * tau))
    first, last = 2 * tau - margin, min(2 * tau + margin, tau_max - 1)
    if first <= last:
        double = first + int(np.argmin(cmndf[first : last + 1]))
        if cmndf[double] < _OCTAVE_RATIO * cmndf[tau]:
            return double
    return tau


def detect(
    frame: np.ndarray,
    sample_rate: int = 44100,
    tau_min: Optional[int] = None,
    tau_max: Optional[int] = None,
) -> PitchReading:
    """Return a PitchReading for one mono float32 audio frame using the YIN algorithm."""
    if tau_min is None:
        tau_min = sample_rate // 400
    if tau_max is None:
        tau_max = sample_rate // 65

    frame = np.asarray(frame, dtype=np.float64)

    rms = float(np.sqrt(np.mean(frame ** 2)))
    if rms < _SILENCE_RMS:
        return PitchReading(freq_hz=None, midi=0.0, confidence=0.0, rms=rms)

    half = len(frame) // 2
    tau_max = min(tau_max, half - 1)

    # --- Step 1: Difference function ---
    # d(tau) = sum_j ( x[j] - x[j+tau] )^2
    # Starts at 1, not tau_min: step 2 averages over every shorter lag. Leaving them
    # out makes high notes look unclear, so they get read an octave or more too low.
    diff = np.zeros(tau_max + 1)
    for tau in range(1, tau_max + 1):
        delta = frame[:half] - frame[tau: tau + half]
        diff[tau] = float(np.dot(delta, delta))

    # --- Step 2: Cumulative mean normalised difference function (CMNDF) ---
    # d'(0) = 1; d'(tau) = d(tau) * tau / sum_{j=1}^{tau} d(j)
    cmndf = np.ones(tau_max + 1)
    running_sum = 0.0
    for tau in range(1, tau_max + 1):
        running_sum += diff[tau]
        if running_sum > 0.0:
            cmndf[tau] = diff[tau] * tau / running_sum
        else:
            cmndf[tau] = 1.0

    # --- Step 3: Pick the period ---
    tau_est = _pick_period(cmndf, tau_min, tau_max)

    # --- Step 4: Parabolic interpolation ---
    # Refine tau_est to sub-sample accuracy.
    tau_star = float(tau_est)
    if tau_min < tau_est < tau_max:
        a = cmndf[tau_est - 1]
        b = cmndf[tau_est]
        c = cmndf[tau_est + 1]
        denom = 2.0 * (a - 2.0 * b + c)
        if abs(denom) > 1e-10:
            tau_star = tau_est + (a - c) / denom

    freq_hz = sample_rate / tau_star
    midi = 69.0 + 12.0 * math.log2(freq_hz / 440.0)
    confidence = max(0.0, min(1.0, 1.0 - float(cmndf[tau_est])))

    return PitchReading(freq_hz=freq_hz, midi=midi, confidence=confidence, rms=rms)
