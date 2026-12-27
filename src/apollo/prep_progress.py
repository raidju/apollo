"""Works out how far song prep is and how long is left, while it runs.

Separating the guitar is nearly all of the wait, and Demucs says each time it has
finished a piece of the song. That gives the speed, and the speed gives the rest.
The numbers are saved in the song's folder every second, where the window reads
them. A file that stops changing means that nobody is preparing the song anymore.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from time import monotonic
from typing import Any, Self

from apollo.library import STEP_SHARES
from apollo.store import SongStore

SAVE_EVERY_S = 1.0


class PrepProgress:
    """The progress of one song. Use it in a with block around the prep steps."""

    def __init__(
        self,
        song_id: str,
        store: SongStore,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._song_id = song_id
        self._store = store
        self._clock = clock
        self._lock = threading.Lock()
        self._stopped = threading.Event()
        self._saver = threading.Thread(target=self._keep_saving, daemon=True)
        self._step_start = self._step_end = 0.0  # in percent of the whole wait
        self._percent = 0.0
        self._changed_at = clock()
        self._measured_from: tuple[float, float] | None = None  # time and percent
        self._percent_per_s = 0.0  # 0 until it can be measured

    def __enter__(self) -> Self:
        self._saver.start()
        return self

    def __exit__(self, *_problem: object) -> None:
        self._stopped.set()
        self._saver.join()
        self._store.clear_prep_progress(self._song_id)

    def start_step(self, name: str) -> None:
        """A prep step begins: "separate", "transcribe" or "chart"."""
        with self._lock:
            names = list(STEP_SHARES)
            before = names[: names.index(name)]
            self._step_start = sum(STEP_SHARES[step] for step in before)
            self._step_end = self._step_start + STEP_SHARES[name]
            self._move_to(self._step_start)

    def finished(self, share: float) -> None:
        """This much of the step is done, from 0 to 1. The first call starts the clock."""
        with self._lock:
            now = self._clock()
            self._move_to(
                self._step_start + share * (self._step_end - self._step_start)
            )
            if self._measured_from is None:
                self._measured_from = (now, self._percent)
            since, percent = self._measured_from
            if now > since and self._percent > percent:
                self._percent_per_s = (self._percent - percent) / (now - since)

    def now(self) -> dict[str, Any]:
        """The numbers for the page. left_s is None until the speed is known."""
        with self._lock:
            passed = self._clock() - self._changed_at
            # It moves on between two pieces, but never past the end of the step.
            percent = min(
                self._percent + self._percent_per_s * passed, self._step_end - 0.5
            )
            percent = max(percent, self._percent)
            step = self._step_end - self._step_start
            speed = self._percent_per_s
            return {
                "percent": round(percent, 1),
                "step_pct": round(100 * (percent - self._step_start) / step, 1)
                if step
                else 0,
                "left_s": round((100 - percent) / speed) if speed else None,
            }

    def _move_to(self, percent: float) -> None:
        self._percent = percent
        self._changed_at = self._clock()

    def _keep_saving(self) -> None:
        while True:
            try:
                self._store.write_prep_progress(self._song_id, self.now())
            except OSError:
                pass  # only the progress bar misses this one
            if self._stopped.wait(SAVE_EVERY_S):
                return
