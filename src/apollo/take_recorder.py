"""
Saves what the mic hears during a practice run, for listening back later.

Only the parts where the song plays are kept, so waiting for the player in
hands-free practice doesn't fill the disk. Each kept part is a piece, which
remembers which moment of the song goes with it.

A problem with saving, such as a full disk, never stops practice. It is kept in
error for the screen to show.
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Iterable, Iterator
from pathlib import Path

import numpy as np
import soundfile

from apollo.audio_io import HOP_SIZE

# Keep this much from before the song comes in, so the first pluck isn't cut off.
BEFORE_SONG_S = 0.5

# While waiting, remember this much. The song can come in a moment after the
# player's first note, and that note has to be in the recording.
REMEMBER_S = 2.0


class TakeRecorder:
    """Records one run into a WAV file. Make a new one for each run.

    song_starts() and song_stops() can be called from any thread.
    """

    def __init__(self, path: Path, sample_rate: int) -> None:
        self.path = path
        self.error: str | None = None
        self.pieces: list[dict] = []
        self._sample_rate = sample_rate
        self._samples_saved = 0
        self._now_s: float | None = None  # mic time of the end of the last sound heard
        self._keeping = False
        # Called for before the mic gave any sound: (at_mic_time_s, song_s, speed_pct)
        self._first_start: tuple[float, float, int] | None = None
        # The last sounds heard while waiting, as (mic time, samples)
        self._remembered: deque[tuple[float, np.ndarray]] = deque()
        self._file: soundfile.SoundFile | None = None
        self._lock = threading.RLock()
        self._open_file()

    def _open_file(self) -> None:
        """Start an empty file, writing over the last one."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._file = soundfile.SoundFile(
                str(self.path),
                "w",
                self._sample_rate,
                channels=1,
                format="WAV",
                subtype="PCM_16",
            )
        except (OSError, RuntimeError) as problem:
            self._give_up(problem)

    @property
    def duration_s(self) -> float:
        """How long the recording is so far."""
        return self._samples_saved / self._sample_rate

    def listen_in(
        self, frames: Iterable[tuple[float, np.ndarray]]
    ) -> Iterator[tuple[float, np.ndarray]]:
        """Pass frames through unchanged, recording them on the way."""
        for mic_time_s, frame in frames:
            # Frames overlap. Only the first part of each one is new here.
            self._hear(mic_time_s, frame[:HOP_SIZE])
            yield mic_time_s, frame

    def song_starts(self, at_mic_time_s: float, song_s: float, speed_pct: int) -> None:
        """The song is playing, and this moment of it belongs at this mic time.

        The mic time can be a moment ago, or a moment from now when there is a lead-in.
        """
        with self._lock:
            if self._now_s is None:
                self._first_start = (at_mic_time_s, song_s, speed_pct)
                return
            starts_at_s = min(at_mic_time_s, self._now_s)
            if not self._keeping:
                self._save_remembered(from_s=starts_at_s - BEFORE_SONG_S)
            self._keeping = True
            self._start_piece(starts_at_s, at_mic_time_s, song_s, speed_pct)

    def song_stops(self) -> None:
        """The song went quiet, so stop keeping what the mic hears."""
        with self._lock:
            if self._keeping:
                self._end_piece(self.duration_s)
            self._keeping = False

    def start_over(self) -> None:
        """Throw away what was recorded so far, and keep listening."""
        with self._lock:
            if self._file is None:  # already closed, or it can't be saved
                return
            self.close()
            self.pieces = []
            self._samples_saved = 0
            if self.error is None:
                self._open_file()

    def close(self) -> None:
        """Finish the file. Safe to call twice."""
        with self._lock:
            self.song_stops()
            if self._file is not None:
                try:
                    self._file.close()
                except (OSError, RuntimeError) as problem:
                    self.error = _explain(problem)
                self._file = None

    def discard(self) -> None:
        """Throw this recording away."""
        self.close()
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass  # the next run writes over it

    # ── pieces ───────────────────────────────────────────────────────────

    def _start_piece(
        self, starts_at_s: float, at_mic_time_s: float, song_s: float, speed_pct: int
    ) -> None:
        """Begin a piece at this mic time, which is now or a moment ago."""
        at_s = self.duration_s - (self._now_s - starts_at_s)
        if at_s < 0:  # the song started before the recording did
            starts_at_s -= at_s
            at_s = 0.0
        self._end_piece(at_s)
        song_s += (starts_at_s - at_mic_time_s) * speed_pct / 100
        self.pieces.append(
            {"at_s": at_s, "length_s": 0.0, "song_s": song_s, "speed_pct": speed_pct}
        )

    def _end_piece(self, end_s: float) -> None:
        """Set the length of the last piece, unless it has already ended."""
        if self._keeping and self.pieces:
            piece = self.pieces[-1]
            piece["length_s"] = max(0.0, end_s - piece["at_s"])

    # ── sound ────────────────────────────────────────────────────────────

    def _hear(self, mic_time_s: float, samples: np.ndarray) -> None:
        """Save new sound while the song plays, or remember it for a moment while waiting."""
        with self._lock:
            self._now_s = mic_time_s + len(samples) / self._sample_rate
            if self._keeping:
                self._save(samples)
            else:
                self._remembered.append((mic_time_s, samples.copy()))
                while self._remembered[0][0] < self._now_s - REMEMBER_S:
                    self._remembered.popleft()
            if self._first_start is not None:
                start, self._first_start = self._first_start, None
                self.song_starts(*start)

    def _save_remembered(self, from_s: float) -> None:
        """Save the remembered sound from this mic time on, and forget the rest."""
        for mic_time_s, samples in self._remembered:
            if mic_time_s >= from_s:
                self._save(samples)
        self._remembered.clear()

    def _save(self, samples: np.ndarray) -> None:
        """Add sound to the end of the file."""
        self._samples_saved += len(samples)
        if self._file is None:
            return
        try:
            self._file.write(samples)
        except (OSError, RuntimeError) as problem:
            self._give_up(problem)

    def _give_up(self, problem: Exception) -> None:
        """Stop recording but let practice go on, keeping the reason in error."""
        self.error = _explain(problem)
        self._file = None


def _explain(problem: Exception) -> str:
    """The message to show when a run could not be saved."""
    return f"This run could not be recorded. ({problem})"
