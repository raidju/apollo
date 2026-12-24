"""
store.py — the only module that knows where every file lives.

All other modules call these functions to read and write. Nothing else
touches the songs/ folder directly.
"""
from __future__ import annotations

import json
import os
import pathlib
import tempfile
import time
from collections.abc import Callable
from typing import Any

from apollo import history
from apollo.parts import make_parts

SCHEMA_VERSION = 1

# How long to keep trying when another program has a file open.
_BUSY_WAIT_S = 0.01
_BUSY_TRIES = 200


class SchemaError(ValueError):
    """Raised when a JSON file has the wrong schema_version."""


class SongStore:
    """Reads and writes every file in the song folder layout.

    Pass the songs root as a parameter so tests can use a temp folder
    instead of the real songs/ directory.
    """

    def __init__(self, root: pathlib.Path | str) -> None:
        self.root = pathlib.Path(root)

    # ── directory helpers ──────────────────────────────────────────────

    def song_dir(self, song_id: str) -> pathlib.Path:
        return self.root / song_id

    # ── path helpers ───────────────────────────────────────────────────

    def song_path(self, song_id: str) -> pathlib.Path:
        return self.song_dir(song_id) / "song.json"

    def mix_path(self, song_id: str) -> pathlib.Path:
        return self.song_dir(song_id) / "mix.wav"

    def stem_path(self, song_id: str, stem: str) -> pathlib.Path:
        return self.song_dir(song_id) / "stems" / f"{stem}.wav"

    def backing_path(self, song_id: str, target: str) -> pathlib.Path:
        return self.song_dir(song_id) / "backing" / f"{target}.wav"

    def notes_path(self, song_id: str, target: str) -> pathlib.Path:
        return self.song_dir(song_id) / "notes" / f"{target}.json"

    def chart_path(self, song_id: str, target: str) -> pathlib.Path:
        return self.song_dir(song_id) / "chart" / f"{target}.json"

    def slowed_path(self, song_id: str, target: str, speed_pct: int) -> pathlib.Path:
        return self.song_dir(song_id) / "slowed" / f"{target}_{speed_pct}.wav"

    def clip_path(self, song_id: str, target: str) -> pathlib.Path:
        return self.song_dir(song_id) / "clip" / f"{target}.wav"

    def lessons_path(self, song_id: str) -> pathlib.Path:
        return self.song_dir(song_id) / "lessons.json"

    def parts_path(self, song_id: str, target: str) -> pathlib.Path:
        return self.song_dir(song_id) / "parts" / f"{target}.json"

    def history_path(self, song_id: str) -> pathlib.Path:
        return self.song_dir(song_id) / "history.json"

    # ── JSON read/write ────────────────────────────────────────────────

    def read_song(self, song_id: str) -> dict[str, Any]:
        return self._read_json(self.song_path(song_id))

    def write_song(self, song_id: str, data: dict[str, Any]) -> None:
        self._atomic_write(self.song_path(song_id), data)

    def read_notes(self, song_id: str, target: str) -> dict[str, Any]:
        return self._read_json(self.notes_path(song_id, target))

    def write_notes(self, song_id: str, target: str, data: dict[str, Any]) -> None:
        self._atomic_write(self.notes_path(song_id, target), data)

    def read_chart(self, song_id: str, target: str) -> dict[str, Any]:
        return self._read_json(self.chart_path(song_id, target))

    def write_chart(self, song_id: str, target: str, data: dict[str, Any]) -> None:
        self._atomic_write(self.chart_path(song_id, target), data)

    def read_lessons(self, song_id: str) -> dict[str, Any]:
        """The song's saved lessons. A song without any gives an empty list."""
        path = self.lessons_path(song_id)
        if not path.exists():
            return {"schema_version": SCHEMA_VERSION, "lessons": []}
        return self._read_json(path)

    def write_lessons(self, song_id: str, data: dict[str, Any]) -> None:
        self._atomic_write(self.lessons_path(song_id), data)

    def load_parts(self, song_id: str, target: str) -> dict[str, Any]:
        """The song's parts. The first time, they are made from the chart and saved."""
        path = self.parts_path(song_id, target)
        if path.exists():
            return self._read_json(path)
        notes = self.read_chart(song_id, target)["notes"]
        data = {"schema_version": SCHEMA_VERSION, "parts": make_parts(notes)}
        if data["parts"]:
            self.write_parts(song_id, target, data)
        return data

    def write_parts(self, song_id: str, target: str, data: dict[str, Any]) -> None:
        self._atomic_write(self.parts_path(song_id, target), data)

    def read_history(self, song_id: str) -> dict[str, Any]:
        """Every saved practice run of the song. A new song gives an empty list."""
        path = self.history_path(song_id)
        if not path.exists():
            return {"schema_version": SCHEMA_VERSION, "runs": []}
        return self._read_json(path)

    def add_run(self, song_id: str, run: dict[str, Any]) -> None:
        """Save one practice run (from history.make_run) at the end of the list."""
        data = history.add_run(self.read_history(song_id), run)
        self._atomic_write(self.history_path(song_id), data)

    # ── internals ─────────────────────────────────────────────────────

    def _read_json(self, path: pathlib.Path) -> dict[str, Any]:
        text = _when_not_busy(lambda: path.read_text(encoding="utf-8"))
        data = json.loads(text)
        self._check_schema(data)
        return data

    def _atomic_write(self, path: pathlib.Path, data: dict[str, Any]) -> None:
        """Write data to path atomically: temp file then rename.

        A crash during the write never leaves a half-written file.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(data, indent=2)
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            _when_not_busy(lambda: os.replace(tmp, path))
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def _check_schema(self, data: dict[str, Any]) -> None:
        if data.get("schema_version") != SCHEMA_VERSION:
            raise SchemaError(
                f"Expected schema_version {SCHEMA_VERSION}, "
                f"got {data.get('schema_version')!r}"
            )


def _when_not_busy[T](action: Callable[[], T]) -> T:
    """Do something with a file, trying again for up to 2 seconds if it is in use.

    Windows doesn't let one program replace a file while another has it open. The
    window reads song.json all through prep, so the two can meet.
    """
    for _ in range(_BUSY_TRIES - 1):
        try:
            return action()
        except PermissionError:
            time.sleep(_BUSY_WAIT_S)
    return action()
