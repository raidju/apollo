"""
store.py — the only module that knows where every file lives.

All other modules call these functions to read and write. Nothing else
touches the songs/ folder directly.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from typing import Any

from apollo import history, takes
from apollo.parts import make_parts

SCHEMA_VERSION = 1

# What every row in these files needs. Without it, no screen can show the song.
_PART_NEEDS = {"part_id", "name", "start_s", "end_s"}
_TAKE_NEEDS = {
    "take_id",
    "target",
    "start_s",
    "end_s",
    "played_at",
    "starred",
    "hit_pct",
    "pieces",
}
_RUN_NEEDS = {
    "run_id",
    "target",
    "start_s",
    "end_s",
    "speed_pct",
    "chord_mode",
    "played_at",
    "finished",
    "waited",
    "notes_graded",
    "hit_pct",
    "missed_at_s",
}

# How long to keep trying when another program has a file open.
_BUSY_WAIT_S = 0.01

# Prep saves how far it is every second. Quiet for this long means that it has ended.
_PREP_IS_QUIET_S = 15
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
        # Hold this to change a file that depends on what is already in it. A run
        # can be saved at the same moment the player stars a recording.
        self.lock = threading.RLock()

    # ── directory helpers ──────────────────────────────────────────────

    def song_dir(self, song_id: str) -> pathlib.Path:
        """The folder that holds everything about one song."""
        return self.root / song_id

    # ── path helpers ───────────────────────────────────────────────────

    def song_path(self, song_id: str) -> pathlib.Path:
        """The title, the length, and which prep steps are done."""
        return self.song_dir(song_id) / "song.json"

    def mix_path(self, song_id: str) -> pathlib.Path:
        """The full song."""
        return self.song_dir(song_id) / "mix.wav"

    def stem_path(self, song_id: str, stem: str) -> pathlib.Path:
        """One separated instrument, such as "guitar" or "drums"."""
        return self.song_dir(song_id) / "stems" / f"{stem}.wav"

    def backing_path(self, song_id: str, target: str) -> pathlib.Path:
        """The song without the instrument the player is learning."""
        return self.song_dir(song_id) / "backing" / f"{target}.wav"

    def prep_progress_path(self, song_id: str) -> pathlib.Path:
        """How far prep is. Only there while the song is being prepared."""
        return self.song_dir(song_id) / "prep_progress.json"

    def notes_path(self, song_id: str, target: str) -> pathlib.Path:
        """The raw notes, before the chart is made."""
        return self.song_dir(song_id) / "notes" / f"{target}.json"

    def chart_path(self, song_id: str, target: str) -> pathlib.Path:
        """The finished tab."""
        return self.song_dir(song_id) / "chart" / f"{target}.json"

    def slowed_path(self, song_id: str, target: str, speed_pct: int) -> pathlib.Path:
        """The backing track slowed down to this speed."""
        return self.song_dir(song_id) / "slowed" / f"{target}_{speed_pct}.wav"

    def clip_path(self, song_id: str, target: str) -> pathlib.Path:
        """The section being practiced right now."""
        return self.song_dir(song_id) / "clip" / f"{target}.wav"

    def lessons_path(self, song_id: str) -> pathlib.Path:
        """The player's saved lessons."""
        return self.song_dir(song_id) / "lessons.json"

    def parts_path(self, song_id: str, target: str) -> pathlib.Path:
        """The parts the song is split into, and their names."""
        return self.song_dir(song_id) / "parts" / f"{target}.json"

    def history_path(self, song_id: str) -> pathlib.Path:
        """How every practice run went."""
        return self.song_dir(song_id) / "history.json"

    def takes_path(self, song_id: str) -> pathlib.Path:
        """The list of recorded practice runs."""
        return self.song_dir(song_id) / "takes.json"

    def take_path(self, song_id: str, take_id: int) -> pathlib.Path:
        """The sound of one recorded run."""
        return self.song_dir(song_id) / "takes" / f"{take_id}.wav"

    def new_take_path(self, song_id: str) -> pathlib.Path:
        """Where a run is recorded until save_take gives it a number."""
        return self.song_dir(song_id) / "takes" / "new.wav"

    def achievements_path(self) -> pathlib.Path:
        """What the player has earned, over all songs."""
        return self.root / "achievements.json"

    def plan_path(self) -> pathlib.Path:
        """The lesson plan the player put together, over all songs."""
        return self.root / "plan.json"

    # ── JSON read/write ────────────────────────────────────────────────

    def read_song(self, song_id: str) -> dict[str, Any]:
        """The song's title, length, and prep steps."""
        return self._read_json(self.song_path(song_id))

    def write_song(self, song_id: str, data: dict[str, Any]) -> None:
        """Save the song's title, length, and prep steps."""
        self._atomic_write(self.song_path(song_id), data)

    def read_prep_progress(self, song_id: str) -> dict[str, Any] | None:
        """How far prep is, or None if no Apollo is preparing this song right now."""
        path = self.prep_progress_path(song_id)
        try:
            if time.time() - path.stat().st_mtime > _PREP_IS_QUIET_S:
                return None
            return self._read_json(path)
        except (OSError, ValueError):
            return None

    def write_prep_progress(self, song_id: str, progress: dict[str, Any]) -> None:
        """Save how far prep is."""
        path = self.prep_progress_path(song_id)
        self._atomic_write(path, {"schema_version": SCHEMA_VERSION, **progress})

    def clear_prep_progress(self, song_id: str) -> None:
        """Prep has stopped or finished."""
        path = self.prep_progress_path(song_id)
        _when_not_busy(lambda: path.unlink(missing_ok=True))

    def read_notes(self, song_id: str, target: str) -> dict[str, Any]:
        """The raw notes, before the chart is made."""
        return self._read_json(self.notes_path(song_id, target))

    def write_notes(self, song_id: str, target: str, data: dict[str, Any]) -> None:
        """Save the raw notes, for the chart to be made from."""
        self._atomic_write(self.notes_path(song_id, target), data)

    def read_chart(self, song_id: str, target: str) -> dict[str, Any]:
        """The finished tab."""
        return self._read_json(self.chart_path(song_id, target))

    def write_chart(self, song_id: str, target: str, data: dict[str, Any]) -> None:
        """Save the finished tab."""
        self._atomic_write(self.chart_path(song_id, target), data)

    def read_lessons(self, song_id: str) -> dict[str, Any]:
        """The song's saved lessons. A song without any gives an empty list."""
        path = self.lessons_path(song_id)
        if not path.exists():
            return {"schema_version": SCHEMA_VERSION, "lessons": []}
        return self._read_json(path)

    def write_lessons(self, song_id: str, data: dict[str, Any]) -> None:
        """Save the whole list of the song's lessons."""
        self._atomic_write(self.lessons_path(song_id), data)

    def load_parts(self, song_id: str, target: str) -> dict[str, Any]:
        """The song's parts. The first time, they are made from the chart and saved."""
        with self.lock:
            path = self.parts_path(song_id, target)
            if path.exists():
                return self._read_rows(path, "parts", _PART_NEEDS)
            notes = self.read_chart(song_id, target)["notes"]
            data = {"schema_version": SCHEMA_VERSION, "parts": make_parts(notes)}
            if data["parts"]:
                self.write_parts(song_id, target, data)
            return data

    def write_parts(self, song_id: str, target: str, data: dict[str, Any]) -> None:
        """Save the whole list of the song's parts."""
        self._atomic_write(self.parts_path(song_id, target), data)

    def read_history(self, song_id: str) -> dict[str, Any]:
        """Every saved practice run of the song. A new song gives an empty list."""
        path = self.history_path(song_id)
        if not path.exists():
            return {"schema_version": SCHEMA_VERSION, "runs": []}
        return self._read_rows(path, "runs", _RUN_NEEDS)

    def add_run(self, song_id: str, run: dict[str, Any]) -> None:
        """Save one practice run (from history.make_run) at the end of the list."""
        with self.lock:
            data = history.add_run(self.read_history(song_id), run)
            self._atomic_write(self.history_path(song_id), data)

    def read_achievements(self) -> dict[str, Any]:
        """What the player has earned. Before the first one, nothing."""
        path = self.achievements_path()
        if not path.exists():
            return {"schema_version": SCHEMA_VERSION, "earned": {}}
        return self._read_json(path)

    def write_achievements(self, data: dict[str, Any]) -> None:
        """Save everything the player has earned."""
        self._atomic_write(self.achievements_path(), data)

    def read_plan(self) -> dict[str, Any] | None:
        """The player's own lesson plan, or None while Apollo picks it."""
        path = self.plan_path()
        return self._read_json(path) if path.exists() else None

    def write_plan(self, parts: list[dict[str, Any]]) -> None:
        """Save the whole lesson plan, in order."""
        self._atomic_write(
            self.plan_path(), {"schema_version": SCHEMA_VERSION, "parts": parts}
        )

    def forget_plan(self) -> None:
        """Delete the player's plan, so Apollo picks one again."""
        self.plan_path().unlink(missing_ok=True)

    def delete_song(self, song_id: str) -> None:
        """Delete everything about one song. The file it was imported from stays."""
        folder = self.song_dir(song_id)
        # The id becomes a folder to delete, so it must be one song and nothing else.
        if folder.parent != self.root or not self.song_path(song_id).is_file():
            raise KeyError("There is no song with that id.")
        _when_not_busy(lambda: shutil.rmtree(folder))

    def read_takes(self, song_id: str) -> dict[str, Any]:
        """The song's saved recordings. A song without any gives an empty list."""
        path = self.takes_path(song_id)
        if not path.exists():
            return {"schema_version": SCHEMA_VERSION, "takes": []}
        return self._read_rows(path, "takes", _TAKE_NEEDS)

    def save_take(self, song_id: str, take: dict[str, Any]) -> int:
        """Keep the run recorded at new_take_path. Returns its number.

        take is from takes.make_take. The oldest recordings are deleted if there
        are now too many.
        """
        with self.lock:
            data = takes.add_take(self.read_takes(song_id), take)
            take_id = data["takes"][-1]["take_id"]
            recorded = self.new_take_path(song_id)
            numbered = self.take_path(song_id, take_id)
            _when_not_busy(lambda: os.replace(recorded, numbered))
            self._write_takes(song_id, data)
            return take_id

    def star_take(self, song_id: str, take_id: int, starred: bool = True) -> None:
        """Star a recording so it is never deleted to make room, or take the star off."""
        with self.lock:
            data = takes.star_take(self.read_takes(song_id), take_id, starred)
            self._write_takes(song_id, data)

    def delete_take(self, song_id: str, take_id: int) -> None:
        """Delete a recording and take it off the list."""
        with self.lock:
            data = takes.delete_take(self.read_takes(song_id), take_id)
            self._write_takes(song_id, data)

    def delete_every_take(self) -> int:
        """Delete every recording of every song, starred ones too. Returns how many."""
        deleted = 0
        with self.lock:
            # Counts the sounds, not the lists, so a damaged list keeps none of them.
            for song_id in {p.parent.name for p in self.root.glob("*/takes")}:
                folder = self.song_dir(song_id) / "takes"
                deleted += len(list(folder.glob("[0-9]*.wav")))
                self._write_takes(
                    song_id, {"schema_version": SCHEMA_VERSION, "takes": []}
                )
            for unfinished in self.root.glob("*/takes/new.wav"):
                unfinished.unlink(missing_ok=True)
        return deleted

    # ── internals ─────────────────────────────────────────────────────

    def _write_takes(self, song_id: str, data: dict[str, Any]) -> None:
        """Save the list, then delete every numbered recording that isn't on it."""
        self._atomic_write(self.takes_path(song_id), data)
        listed = {self.take_path(song_id, take["take_id"]) for take in data["takes"]}
        for path in (self.song_dir(song_id) / "takes").glob("[0-9]*.wav"):
            if path not in listed:
                try:
                    path.unlink()
                except OSError:
                    pass  # open in a player on Windows; the next change tries again

    def _read_json(self, path: pathlib.Path) -> dict[str, Any]:
        """Read a file, refusing one in a format this version doesn't know."""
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

    def _read_rows(
        self, path: pathlib.Path, name: str, needed: set[str]
    ) -> dict[str, Any]:
        """Read a file that holds a list of rows, and check that they can be used."""
        data = self._read_json(path)
        rows = data.get(name)
        if not isinstance(rows, list) or not all(
            isinstance(row, dict) and needed <= row.keys() for row in rows
        ):
            raise SchemaError(f"{path.name} doesn't hold a list of {name}")
        return data

    def _check_schema(self, data: Any) -> None:
        """Raise SchemaError if the file was written in a different format."""
        if not isinstance(data, dict):
            raise SchemaError("Expected a JSON object")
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
