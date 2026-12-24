"""
Gets a recorded guitar ready to use in place of the mic.

This is the backup for when the guitar or cable fails. The recording goes through
the same listening and scoring as a live player.

A recording rarely starts at the same moment as the song, so load_in_step finds
where it belongs: it listens to the start of it, and looks for the shift that
puts the most notes on their place in the chart.
"""

from __future__ import annotations

import tempfile
from bisect import bisect_left, bisect_right
from pathlib import Path

import numpy as np
import soundfile

from apollo.audio_io import FrameSplitter
from apollo.ingest import convert_to_wav
from apollo.onsets import PlayedEvent
from apollo.playalong import played_notes_from_frames
from apollo.scoring import SAME_PLUCK_S

# How much of the recording to listen to. Takes a few seconds.
LISTEN_TO_S = 30.0

# Notes this far from where the shift puts them still count as lined up.
CLOSE_S = 0.06

# Fewer plucks than this, or less than this share of them, could be luck.
MIN_PLUCKS = 4
MIN_SHARE = 0.4


def load_guitar(path: Path, sample_rate: int) -> np.ndarray:
    """Read any common audio file as mono sound at this sample rate."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"There is no file at {path}")
    if path.suffix.lower() == ".wav" and soundfile.info(str(path)).samplerate == (
        sample_rate
    ):
        return _read_mono(path)
    with tempfile.TemporaryDirectory() as folder:
        converted = Path(folder) / "guitar.wav"
        convert_to_wav(path, converted, sample_rate)
        return _read_mono(converted)


def load_in_step(path: Path, chart: dict, backing_path: Path) -> np.ndarray:
    """Read a recorded guitar and shift it to be in step with the backing track.

    For a slowed section, pass the practice clip's chart and audio, and a recording
    played at that speed.
    """
    sample_rate = soundfile.info(str(backing_path)).samplerate
    recording = load_guitar(path, sample_rate)
    beginning = recording[: int(LISTEN_TO_S * sample_rate)]
    frames = (
        (first_sample / sample_rate, frame)
        for first_sample, frame in FrameSplitter().add(beginning)
    )
    played = played_notes_from_frames(frames, sample_rate)
    shift = round(find_shift_s(chart["notes"], played) * sample_rate)
    if shift >= 0:
        return np.pad(recording, (shift, 0))
    return recording[-shift:]


def find_shift_s(chart_notes: list[dict], played: list[PlayedEvent]) -> float:
    """How much later to start the recording, so its notes land on the chart.

    Negative means it has to start earlier. Raises an error if nothing fits.
    """
    # Every way to put a played note on a chart note of the same pitch.
    shifts = sorted(
        (note["start_s"] - event.song_time_s, index)
        for index, event in enumerate(played)
        for note in chart_notes
        if note["midi"] == event.midi
    )
    times = [shift_s for shift_s, _index in shifts]

    best: list[tuple[float, int]] = []
    best_rank = (0, 0.0)
    for shift_s in times:
        first = bisect_left(times, shift_s)
        last = bisect_right(times, shift_s + 2 * CLOSE_S)
        lined_up = len({index for _shift, index in shifts[first:last]})
        # A repeating riff fits in several places. If equal, move it the least.
        rank = (lined_up, -abs(shift_s))
        if rank > best_rank:
            best, best_rank = shifts[first:last], rank

    # A strum is heard as several notes, some of them wrong, so count it once.
    plucks = {round(event.song_time_s / SAME_PLUCK_S) for event in played}
    lined_up_plucks = {
        round(played[index].song_time_s / SAME_PLUCK_S) for _shift, index in best
    }
    if len(lined_up_plucks) < max(MIN_PLUCKS, MIN_SHARE * len(plucks)):
        raise ValueError("It doesn't sound like this part of this song.")
    return float(np.median([shift_s for shift_s, _index in best]))


def _read_mono(path: Path) -> np.ndarray:
    """Read an audio file, mixing stereo down to one channel."""
    audio, _sample_rate = soundfile.read(str(path), dtype="float32", always_2d=True)
    return audio.mean(axis=1)
