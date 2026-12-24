"""
One live play-along run: plays the backing track, listens to the player, and
keeps the score up to date.

A screen calls start(), then status() a few times a second, then stop().
Everything it gets back is plain data, so any GUI can use it.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import numpy as np

from apollo.audio_io import PlayAndRecord
from apollo.onsets import PlayedEvent
from apollo.playalong import listen
from apollo.scoring import SessionScore, notes_to_grade, score_session


class LivePractice:
    """Call start() again for another run of the same track, such as a loop.

    recording is a guitar to use in place of the mic, already in step with the
    track. See recorded_guitar.py.
    """

    def __init__(
        self,
        chart: dict[str, Any],
        backing_path: Path,
        latency_ms: float = 0.0,
        recording: np.ndarray | None = None,
    ) -> None:
        self._chart_notes = chart["notes"]
        self._backing_path = backing_path
        self._recording = recording
        # A recording doesn't go through the mic, so it has no delay to take out.
        self._latency_s = latency_ms / 1000.0 if recording is None else 0.0
        self._lock = threading.Lock()
        self._reset()

    def _reset(self) -> None:
        """Forget the last run."""
        self._audio: PlayAndRecord | None = None
        self._listener: threading.Thread | None = None
        self._finished = False
        self._error: str | None = None

        # Written by the listening thread, read by status(), guarded by the lock.
        self._played: list[PlayedEvent] = []
        self._listened_to_s = float("-inf")

        # The last score, kept until there is something new to grade.
        self._score: SessionScore = score_session([], [])
        self._scored_counts = (0, 0)

    def start(self) -> str | None:
        """Start the music and the mic. Return None if it worked, or why it didn't."""
        self.stop()
        self._reset()
        try:
            self._audio = PlayAndRecord(self._backing_path, self._recording)
            self._audio.start()
        except Exception as problem:  # noqa: BLE001 - shown to the player instead
            self._audio = None
            self._finished = True
            self._error = (
                "Could not start the audio. Check that a mic or interface and "
                f"headphones are connected and allowed. ({problem})"
            )
            return self._error

        self._listener = threading.Thread(target=self._listen, daemon=True)
        self._listener.start()
        return None

    def status(self) -> dict[str, Any]:
        """How the run is going. Cheap enough to call many times a second."""
        return {
            "song_time_s": self._audio.heard_time_s() if self._audio else 0.0,
            "duration_s": self._audio.duration_s if self._audio else 0.0,
            "finished": self._finished,
            "error": self._error,
            "from_recording": self._recording is not None,
            "score": self._current_score().to_dict(),
        }

    def stop(self) -> dict[str, Any]:
        """End the run and return the final status."""
        if self._audio is not None:
            self._audio.stop()
        if self._listener is not None:
            self._listener.join()
        return self.status()

    @property
    def score(self) -> SessionScore:
        """The score of every note that has gone by so far."""
        return self._current_score()

    @property
    def error(self) -> str | None:
        """What went wrong, or None."""
        return self._error

    def _listen(self) -> None:
        """Runs on its own thread: find notes until the audio ends."""
        audio = self._audio
        try:
            for song_time_s, notes in listen(
                audio.frames(), audio.sample_rate, self._latency_s
            ):
                with self._lock:
                    self._listened_to_s = song_time_s
                    self._played += notes
            self._error = audio.error
        except Exception as problem:  # noqa: BLE001 - shown to the player instead
            self._error = f"Listening stopped unexpectedly. ({problem})"
        finally:
            audio.stop()
            self._finished = True

    def _current_score(self) -> SessionScore:
        """Score the notes that have gone by, reusing the last score if nothing changed."""
        with self._lock:
            notes = notes_to_grade(self._chart_notes, self._listened_to_s)
            counts = (len(notes), len(self._played))
            if counts != self._scored_counts:
                self._score = score_session(notes, self._played)
                self._scored_counts = counts
            return self._score
