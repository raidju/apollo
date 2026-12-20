"""
Connects the live steps: audio frames (L2) -> pitch (L3) -> note starts (L4)
-> score (L5).

The same functions run for a recording file and, later, for the live mic, so
anything tested on recordings behaves the same way live.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

import numpy as np

from apollo import audio_io, pitch
from apollo.onsets import OnsetDetector, PlayedEvent
from apollo.scoring import SessionScore, score_session


def played_notes_from_frames(
    frames: Iterable[tuple[float, np.ndarray]], sample_rate: int, latency_s: float = 0.0
) -> list[PlayedEvent]:
    """Run pitch detection and note-start finding over a stream of timed frames.

    latency_s is the measured delay of this computer's audio setup. It is
    subtracted so a note played exactly on the beat scores as on time.
    """
    detector = OnsetDetector()
    played = []
    for song_time_s, frame in frames:
        reading = pitch.detect(frame, sample_rate)
        event = detector.update(song_time_s - latency_s, reading)
        if event is not None:
            played.append(event)
    return played


def played_notes_from_file(
    recording: Path, latency_s: float = 0.0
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
