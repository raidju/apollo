"""Puts held notes back together.

The note finder often hears one long note as several short ones, mostly on
distorted and double-tracked guitars, where the sound wobbles while it rings.
A string that is really picked again makes a sudden burst of sound across many
pitches. So when the same note seems to repeat, this looks for that burst in
the audio, and joins the two notes when there isn't one.
"""

from __future__ import annotations

import librosa
import numpy as np

_SAMPLE_RATE = 22050
_FRAME = 1024
_HOP = 256  # one step is 12 ms
_BANDS = 40
_QUIETEST_DB = 60.0  # anything this far below the loudest moment counts as silence

_RISE_STEPS = 2  # how fast a pick gets loud: 23 ms
# A pick makes the bands at least this much louder on average. Measured on the
# benchmark clips and on recorded guitars: a ringing note stays near 1 dB.
_MIN_PICK_DB = 1.25
# Where to look for the pick, counted in steps from the note's start.
_STEPS_BEFORE = 4
_STEPS_AFTER = 5

_MAX_GAP_S = 0.08  # notes further apart than this are never joined


def join_held_notes(
    events: list[dict], audio: np.ndarray, sample_rate: int
) -> list[dict]:
    """Join same-pitch notes when no new pick can be heard between them.

    events must be sorted by start_s, and the result is too. audio is mono.
    A joined note runs from the first start to the last end and keeps the
    loudest amplitude.
    """
    picks = pick_strength(audio, sample_rate)
    joined: list[dict] = []
    last_by_midi: dict[int, dict] = {}
    for event in events:
        last = last_by_midi.get(event["midi"])
        if (
            last is not None
            and event["start_s"] - last["end_s"] <= _MAX_GAP_S
            and strongest_pick(picks, event["start_s"]) < _MIN_PICK_DB
        ):
            last["end_s"] = max(last["end_s"], event["end_s"])
            last["amplitude"] = max(last["amplitude"], event["amplitude"])
            continue
        event = dict(event)
        last_by_midi[event["midi"]] = event
        joined.append(event)
    return joined


def strongest_pick(picks: np.ndarray, start_s: float) -> float:
    """The strongest pick heard close to this moment, in decibels."""
    step = int(start_s * _SAMPLE_RATE / _HOP)
    nearby = picks[max(0, step - _STEPS_BEFORE) : step + _STEPS_AFTER + 1]
    return float(nearby.max(initial=0.0))


def pick_strength(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    """How sharply the sound gets louder at each step, in decibels.

    Only the peak of each rise is kept and the rest is 0, so one pick can't
    count again for a note that starts just after it.
    """
    if len(audio) < _FRAME:
        return np.zeros(0)
    audio = librosa.resample(audio, orig_sr=sample_rate, target_sr=_SAMPLE_RATE)
    bands = librosa.feature.melspectrogram(
        y=audio,
        sr=_SAMPLE_RATE,
        n_fft=_FRAME,
        hop_length=_HOP,
        n_mels=_BANDS,
    )
    loudness = librosa.power_to_db(bands, ref=np.max, top_db=_QUIETEST_DB)

    rise = np.zeros(loudness.shape[1])
    louder_by = loudness[:, _RISE_STEPS:] - loudness[:, :-_RISE_STEPS]
    rise[_RISE_STEPS:] = np.maximum(0, louder_by).mean(axis=0)

    padded = np.pad(rise, 2)
    neighbours = [padded[:-4], padded[1:-3], padded[3:-1], padded[4:]]
    return np.where(rise >= np.max(neighbours, axis=0), rise, 0.0)
