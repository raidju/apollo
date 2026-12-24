"""
api.py: the only Python the screens can call.

From the web page:   await pywebview.api.list_songs()
Every method here just passes data to and from Apollo's modules (store,
ingest, jobs, library, live_tuner). No decisions are made here, so the
logic stays testable and portable. Names starting with _ are hidden from
the page.

Methods marked PLANNED return a "planned" note until their screen is built.
"""
from __future__ import annotations

import pathlib
import threading
from typing import Any

from apollo import jobs, library
from apollo.live_tuner import LiveTuner
from apollo.store import SongStore

SUPPORTED_FILES = ("Audio and video (*.wav;*.mp3;*.mp4;*.m4a;*.flac;*.ogg;*.aac)",)


def _planned(when: str) -> dict[str, str]:
    """What a not-yet-built method returns, so the page can show a friendly note."""
    return {"planned": when}


class Api:
    def __init__(self, songs_root: pathlib.Path | str = "songs") -> None:
        self._store = SongStore(songs_root)
        self._tuner = LiveTuner()
        self._window: Any = None   # set by app.py; used to open the file picker
        self._jobs: dict[str, Any] = {}   # song id -> its prep process
        self._waiting: list[str] = []     # songs to prep next, in order
        self._jobs_lock = threading.RLock()   # the page's calls run on several threads

    # ── Shelf ────────────────────────────────────────────────────────

    def list_songs(self) -> list[dict[str, Any]]:
        """Every imported song, newest first, as Shelf sleeves."""
        root = self._store.root
        if not root.exists():
            return []
        self._update_jobs()
        songs = []
        for folder in root.iterdir():
            try:
                changed_at = (folder / "song.json").stat().st_mtime
                songs.append((changed_at, self._store.read_song(folder.name)))
            except (OSError, ValueError):
                continue   # not a song, or a damaged one: still show the others
        songs.sort(key=lambda pair: pair[0], reverse=True)
        return [self._sleeve(song) for _changed_at, song in songs]

    def song_status(self, song_id: str) -> dict[str, Any]:
        """One song's sleeve, for polling while it preps."""
        self._update_jobs()
        return self._sleeve(self._store.read_song(song_id))

    def import_song(self) -> dict[str, Any] | None:
        """Open the file picker, then import and start prepping the chosen file."""
        import webview  # only needed when the window is open

        chosen = self._window.create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=False, file_types=SUPPORTED_FILES
        )
        if not chosen:
            return None
        return self.import_path(chosen[0])

    def import_path(self, path: str) -> dict[str, Any]:
        """Import a file by path and prep it in the background, unless that's done or running."""
        from apollo.ingest import ingest

        song_id = ingest(path, self._store)
        song = self.song_status(song_id)
        if song["status"] == "ready":
            return song
        return self.retry_prep(song_id)

    def retry_prep(self, song_id: str) -> dict[str, Any]:
        """Prep a song, after the ones before it. Does nothing if it is already in line."""
        with self._jobs_lock:
            if song_id not in self._jobs and song_id not in self._waiting:
                self._waiting.append(song_id)
        return self.song_status(song_id)

    def _update_jobs(self) -> None:
        """Clear finished preps, and start the next one.

        Only one runs at a time, because each needs about 2 GB of memory.
        """
        with self._jobs_lock:
            for song_id, job in list(self._jobs.items()):
                if job.exitcode is not None:
                    del self._jobs[song_id]
                    jobs.mark_if_cut_off(song_id, "guitar", self._store)
            if self._waiting and not self._jobs:
                song_id = self._waiting.pop(0)
                self._jobs[song_id] = jobs.start_prep(song_id, "guitar", self._store.root)

    def _sleeve(self, song: dict[str, Any]) -> dict[str, Any]:
        """A song's summary, and if this window is prepping it or about to.

        A song can be half prepped and not in_hand: the app was closed too early,
        or the other window is working on it.
        """
        sleeve = library.summarize(song)
        waiting = sleeve["id"] in self._waiting
        if waiting:
            sleeve |= {"status": "prepping", "status_text": "Waiting for another song"}
        return {**sleeve, "in_hand": waiting or sleeve["id"] in self._jobs}

    # ── Tuner panel ──────────────────────────────────────────────────

    def tuner_start(self) -> dict[str, str | None]:
        """Open the microphone. error is None when it worked."""
        return {"error": self._tuner.start()}

    def tuner_stop(self) -> None:
        self._tuner.stop()

    def tuner_reading(self) -> dict[str, Any] | None:
        """The latest note and cents, or None when nothing clear is playing."""
        return self._tuner.reading()

    # ── Workbench (PLANNED, Jan 4 to 10) ─────────────────────────────

    def get_chart(self, song_id: str) -> dict[str, str]:
        return _planned("Jan 4 to 10")

    def list_lessons(self, song_id: str) -> dict[str, str]:
        return _planned("Jan 4 to 10")

    def save_lesson(self, song_id: str, start_bar: int, end_bar: int, speed: float, target: float) -> dict[str, str]:
        return _planned("Jan 11 to 17")

    # ── Stage and Practice report (PLANNED, Jan 11 to 17) ────────────

    def start_practice(self, song_id: str, start_bar: int, end_bar: int, speed: float) -> dict[str, str]:
        return _planned("Jan 11 to 17")

    def stop_practice(self) -> dict[str, str]:
        return _planned("Jan 11 to 17")

    # ── Settings (PLANNED, Jan 18 to 20) ─────────────────────────────

    def list_audio_devices(self) -> dict[str, str]:
        return _planned("Jan 18 to 20")

    def run_calibration(self) -> dict[str, str]:
        return _planned("Jan 18 to 20")

    # ── Window ───────────────────────────────────────────────────────

    def _shutdown(self) -> None:
        """Called by app.py when the window closes: release the microphone."""
        self._tuner.stop()
