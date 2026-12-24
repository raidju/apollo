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
from typing import Any

from apollo import library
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
        self._jobs: dict[str, Any] = {}

    # ── Shelf ────────────────────────────────────────────────────────

    def list_songs(self) -> list[dict[str, Any]]:
        """Every imported song, newest first, as Shelf sleeves."""
        root = self._store.root
        if not root.exists():
            return []
        songs = []
        for folder in root.iterdir():
            song_file = folder / "song.json"
            if song_file.exists():
                songs.append((song_file.stat().st_mtime, self._store.read_song(folder.name)))
        songs.sort(key=lambda pair: pair[0], reverse=True)
        return [library.summarize(song) for _mtime, song in songs]

    def song_status(self, song_id: str) -> dict[str, Any]:
        """One song's sleeve, for polling while it preps."""
        return library.summarize(self._store.read_song(song_id))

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
        from apollo import jobs
        from apollo.ingest import ingest

        song_id = ingest(path, self._store)
        song = self.song_status(song_id)
        job = self._jobs.get(song_id)
        if song["status"] == "ready" or (job is not None and job.exitcode is None):
            return song

        self._jobs[song_id] = jobs.start_prep(song_id, "guitar", self._store.root)
        return self.song_status(song_id)

    def retry_prep(self, song_id: str) -> dict[str, Any]:
        """Run prep again after a failed step."""
        from apollo import jobs

        self._jobs[song_id] = jobs.start_prep(song_id, "guitar", self._store.root)
        return self.song_status(song_id)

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
