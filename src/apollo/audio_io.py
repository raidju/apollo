"""
L2 · Play and listen (and T1 for the tuner).

This first version only does the "listen to a recording" half: it reads a WAV
file and hands it out in small overlapping frames, each stamped with its song
time, exactly the way the live microphone will. Feeding a recording through the
same path as the mic gives repeatable tests and a backup demo for a loud room.

Live playback + recording through sounddevice comes in a later change.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import soundfile

# 2048 samples is about 46 ms at 44.1 kHz: long enough to hold two cycles of
# low E (82 Hz), which the pitch detector needs.
FRAME_SIZE = 2048

# A new frame every 512 samples (about 12 ms). Smaller hops give finer note
# timing; the perfect window is 50 ms, so readings need to be well under that.
HOP_SIZE = 512


def frames_from_file(
    path: Path, frame_size: int = FRAME_SIZE, hop_size: int = HOP_SIZE
) -> tuple[int, Iterator[tuple[float, np.ndarray]]]:
    """Open a recording. Return its sample rate and a stream of (song_time_s, frame).

    song_time_s is the time of the start of the frame, counted from the start
    of the file. Stereo files are mixed down to mono.
    """
    audio, sample_rate = soundfile.read(str(path), dtype="float32", always_2d=True)
    mono = audio.mean(axis=1)
    return sample_rate, _split_into_frames(mono, sample_rate, frame_size, hop_size)


def _split_into_frames(
    mono: np.ndarray, sample_rate: int, frame_size: int, hop_size: int
) -> Iterator[tuple[float, np.ndarray]]:
    """Slide a window along the audio, one hop at a time."""
    last_start = len(mono) - frame_size
    for start in range(0, last_start + 1, hop_size):
        song_time_s = start / sample_rate
        yield song_time_s, mono[start : start + frame_size]
