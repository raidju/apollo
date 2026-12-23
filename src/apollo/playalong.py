"""
Connects the live steps: audio frames (L2) -> pitch (L3) -> note starts (L4)
-> score (L5).

The same functions run for a recording file and for the live mic, so
anything tested on recordings behaves the same way live.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import BinaryIO

import numpy as np

from apollo import audio_io, pitch
from apollo.onsets import OnsetDetector, PlayedEvent
from apollo.scoring import SessionScore, score_session
from apollo.strums import StrumListener

# The pitch range to listen for: from the lowest string of a tuned-down guitar
# to past the highest fret. The pitch detector's own range is set for the tuner,
# which only needs open strings.
LOWEST_HZ = 50
HIGHEST_HZ = 2400


def listen(
    frames: Iterable[tuple[float, np.ndarray]], sample_rate: int, latency_s: float = 0.0
) -> Iterator[tuple[float, list[PlayedEvent]]]:
    """Find played notes in a stream of timed frames, one frame at a time.

    Yields the song time of each frame, with the notes found there, if any. Single
    notes and strums are listened for separately, so the same note can be found by
    both, and the notes of a strum come about 0.15 s after it was played.
    latency_s is the extra delay of this computer's audio setup. It is
    subtracted so a note played exactly on the beat scores as on time.
    """
    single_notes = OnsetDetector()
    strums: StrumListener | None = None
    for frame_time_s, frame in frames:
        song_time_s = frame_time_s - latency_s
        if strums is None:
            strums = StrumListener(sample_rate, len(frame))
        reading = pitch.detect(
            frame,
            sample_rate,
            tau_min=sample_rate // HIGHEST_HZ,
            tau_max=sample_rate // LOWEST_HZ,
        )
        note = single_notes.update(song_time_s, reading)
        notes = strums.update(song_time_s, frame)
        yield song_time_s, notes if note is None else [note, *notes]


def played_notes_from_frames(
    frames: Iterable[tuple[float, np.ndarray]], sample_rate: int, latency_s: float = 0.0
) -> list[PlayedEvent]:
    """Every note played in a stream of timed frames."""
    heard = listen(frames, sample_rate, latency_s)
    return [note for _song_time_s, notes in heard for note in notes]


def played_notes_from_file(
    recording: Path | BinaryIO, latency_s: float = 0.0
) -> list[PlayedEvent]:
    """Every note played in a recording file."""
    sample_rate, frames = audio_io.frames_from_file(recording)
    return played_notes_from_frames(frames, sample_rate, latency_s)


def score_recording(
    chart_path: Path, recording: Path, latency_s: float = 0.0
) -> SessionScore:
    """Score a recording against a chart file."""
    chart = json.loads(Path(chart_path).read_text(encoding="utf-8"))
    played = played_notes_from_file(recording, latency_s)
    return score_session(chart["notes"], played)
