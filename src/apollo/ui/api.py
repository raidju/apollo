"""
api.py: the only Python the screens can call.

From the web page:   await pywebview.api.list_songs()
Every method here just passes data to and from Apollo's modules (store,
session, overview, take_player, live_tuner and others). No decisions are made
here, so the logic stays testable and portable. Names starting with _ are
hidden from the page. docs/ARCHITECTURE.md lists what each method gives back.

When something goes wrong that the player can fix, a method returns only
{"error": "what to tell them"}.

Only one thing uses the mic and the speakers at a time: opening practice closes
the tuner, the guitar setup and any recording that is playing.
"""

from __future__ import annotations

import errno
import functools
import json
import pathlib
import threading
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from typing import Any

import soundfile

from apollo import (
    achievements,
    chords,
    history,
    jobs,
    library,
    listen_back,
    overview,
    parts,
    plan,
    practice,
    sample_song,
)
from apollo.guitar_input import GuitarInput, InputMeters, notice_new_devices
from apollo.live_tuner import LiveTuner
from apollo.practice import Section
from apollo.session import FINISHED, TARGET, PracticeSession
from apollo.settings import (
    LAUNCHES,
    SWITCHES,
    clamp_latency,
    load_settings,
    save_settings,
)
from apollo.store import SCHEMA_VERSION, SchemaError, SongStore
from apollo.take_player import TakePlayer
from apollo.timing_check import TimingCheck
from apollo.tuning import retune_message

SUPPORTED_FILES = ("Audio and video (*.wav;*.mp3;*.mp4;*.m4a;*.flac;*.ogg;*.aac)",)


def _explain_problems(method: Callable) -> Callable:
    """Turn a problem the player can fix into {"error": ...} for the page."""

    @functools.wraps(method)
    def with_explanation(*args: Any, **kwargs: Any) -> Any:
        """Run the method, and turn a problem into a message."""
        try:
            return method(*args, **kwargs)
        except FileNotFoundError:
            return {"error": "This song isn't ready to practice yet."}
        except (json.JSONDecodeError, SchemaError):
            return {"error": "One of this song's files is damaged."}
        except soundfile.LibsndfileError:
            return {"error": "One of this song's sound files is missing or damaged."}
        except KeyError as problem:
            return {"error": str(problem.args[0])}
        except (OSError, ValueError) as problem:
            if getattr(problem, "errno", None) == errno.ENOSPC:
                return {"error": jobs.DISK_FULL}
            return {"error": str(problem)}

    return with_explanation


class Api:
    """Everything the page can ask Python to do. docs/ARCHITECTURE.md lists the calls.

    pywebview runs each call on its own thread, so anything shared needs a lock.
    """

    def __init__(self, songs_root: pathlib.Path | str = "songs") -> None:
        self._store = SongStore(songs_root)
        self._settings_path = self._store.root.parent / "settings.json"
        self._tuner = LiveTuner()
        self._meters = InputMeters()
        self._timing: TimingCheck | None = None
        self._practice: PracticeSession | None = None
        # How it went before the player picked a loop, in case nothing is played in it.
        self._results_before: dict[str, Any] | None = None
        self._player: TakePlayer | None = None
        # one start or stop of any of those at a time
        self._sound_lock = threading.RLock()
        self._settings_lock = threading.Lock()  # one change to the settings at a time
        self._window: Any = None  # set by app.py; used to open the file picker
        self._jobs: dict[str, Any] = {}  # song id -> its prep process
        self._waiting: list[str] = []  # songs to prep next, in order
        self._jobs_lock = threading.RLock()  # the page's calls run on several threads

    # ── Songs ────────────────────────────────────────────────────────

    def list_songs(self) -> list[dict[str, Any]]:
        """Every imported song, newest first, in short."""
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
                continue  # not a song, or a damaged one: still show the others
        songs.sort(key=lambda pair: pair[0], reverse=True)
        return [self._sleeve(song) for _changed_at, song in songs]

    def song_status(self, song_id: str) -> dict[str, Any]:
        """One song in short, for polling while it preps."""
        self._update_jobs()
        return self._sleeve(self._store.read_song(song_id))

    def pick_songs(self) -> list[str]:
        """Open the file picker. The paths the player chose, for import_path."""
        import webview  # only needed when the window is open

        chosen = self._window.create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=True, file_types=SUPPORTED_FILES
        )
        return list(chosen or [])

    @_explain_problems
    def add_sample_song(self) -> dict[str, Any]:
        """Add the song that comes with Apollo. It is ready to play at once."""
        return self.song_status(sample_song.add(self._store))

    @_explain_problems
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

    @_explain_problems
    def remove_song(self, song_id: str) -> None:
        """Delete a song with its tab, scores and recordings, and stop prepping it.

        The file it was imported from is never touched. What the player earned stays.
        """
        with self._sound_lock, self._jobs_lock:
            if self._is_practicing():
                raise ValueError("Finish practicing before you remove a song.")
            self._close_player()
            if song_id in self._waiting:
                self._waiting.remove(song_id)
            job = self._jobs.pop(song_id, None)
            if job is not None:
                job.terminate()
                job.join()
            self._store.delete_song(song_id)
            self._forget_planned(song_id)

    def _update_jobs(self) -> None:
        """Clear finished preps, and start the next one.

        Only one runs at a time, because each needs about 2 GB of memory.
        """
        with self._jobs_lock:
            for song_id, job in list(self._jobs.items()):
                if job.exitcode is not None:
                    del self._jobs[song_id]
                    jobs.mark_if_cut_off(song_id, "guitar", self._store)
            while self._waiting and not self._jobs:
                song_id = self._waiting.pop(0)
                if self._store.read_prep_progress(song_id):
                    continue  # another Apollo is working on it already
                self._jobs[song_id] = jobs.start_prep(
                    song_id, "guitar", self._store.root
                )

    def _continue_preps(self) -> None:
        """Called by app.py at the start: prepare what was not ready when Apollo closed."""
        for song in reversed(self.list_songs()):
            if song["status"] == "prepping" and not song["in_hand"]:
                self.retry_prep(song["id"])

    def _stop_preps(self) -> None:
        """Stop preparing songs. Without this Apollo would keep running, unseen."""
        with self._jobs_lock:
            self._waiting.clear()
            for song_id, job in self._jobs.items():
                job.terminate()
                job.join()
                self._store.clear_prep_progress(song_id)
            self._jobs.clear()

    def _sleeve(self, song: dict[str, Any]) -> dict[str, Any]:
        """A song's summary, how far its prep is, and if anyone is working on it.

        A song can be half prepped and not in_hand, when Apollo was cut off.
        """
        sleeve = library.summarize(song)
        waiting = sleeve["id"] in self._waiting
        if waiting:
            sleeve |= {"status": "prepping", "status_text": "Waiting for another song"}
        progress = None
        if sleeve["status"] == "prepping" and not waiting:
            progress = self._store.read_prep_progress(sleeve["id"])
        if progress:
            sleeve["percent"] = progress["percent"]
        return {
            **sleeve,
            "step_pct": progress["step_pct"] if progress else 0,
            "left_s": progress["left_s"] if progress else None,
            "in_hand": bool(waiting or sleeve["id"] in self._jobs or progress),
        }

    # ── Home menu ────────────────────────────────────────────────────

    def home(self) -> dict[str, Any]:
        """Every song with its parts and progress, tonight's plan, and what Continue opens."""
        songs = []
        left_off: list[dict[str, Any]] = []
        recordings: list[dict[str, Any]] = []
        all_runs: list[dict[str, Any]] = []
        for sleeve in self.list_songs():
            files = self._practice_files(sleeve)
            progress = overview.song_progress(files["parts"], files["history"])
            rows = overview.part_rows(files["parts"], files["history"])
            songs.append({**sleeve, **progress, "parts": rows})
            all_runs += files["history"]["runs"]
            here = {"song_id": sleeve["id"], "title": sleeve["title"]}
            place = overview.continue_at(files["parts"], files["history"])
            if place is not None and sleeve["status"] == "ready":
                left_off.append(
                    {**here, **place, "played_at": progress["last_played_at"]}
                )
            recordings += [{**here, **take} for take in self._named_takes(files)]
        return {
            "songs": songs,
            **self._lesson_plan(songs),
            "continue": overview.latest(left_off),
            "last_recording": overview.latest(recordings),
            "accuracy_by_day": history.accuracy_by_day(all_runs),
        }

    def _practice_files(self, sleeve: dict[str, Any]) -> dict[str, Any]:
        """A song's parts, history and recordings.

        A damaged file counts as empty, so one bad song never hides the others.
        """
        song_id = sleeve["id"]
        no_problem = (OSError, ValueError)
        files: dict[str, Any] = {"parts": [], "history": {"runs": []}, "takes": []}
        if sleeve["status"] == "ready":
            try:
                files["parts"] = self._store.load_parts(song_id, TARGET)["parts"]
            except no_problem:
                pass
        try:
            files["history"] = self._store.read_history(song_id)
        except no_problem:
            pass
        try:
            files["takes"] = self._store.read_takes(song_id)["takes"]
        except no_problem:
            pass
        return files

    def _named_takes(self, files: dict[str, Any]) -> list[dict[str, Any]]:
        """The recordings, newest first, with the name of the part that was played."""
        return [
            {
                **take,
                "name": overview.place_name(
                    files["parts"], take["start_s"], take["end_s"]
                ),
            }
            for take in reversed(files["takes"])
        ]

    # ── Lesson plan ──────────────────────────────────────────────────

    def _lesson_plan(self, songs: list[dict[str, Any]]) -> dict[str, Any]:
        """The player's plan, or the one Apollo picks, and what else to add to it."""
        saved = self._saved_plan()
        if saved is None:
            tonight = overview.tonight(songs)
        else:
            tonight = overview.players_plan(songs, saved)
        return {
            "tonight": tonight,
            "worth_adding": overview.worth_adding(songs, tonight["parts"]),
        }

    def _forget_planned(self, song_id: str) -> None:
        """Take a removed song out of the player's plan."""
        with self._store.lock:
            saved = self._saved_plan() or []
            kept = [entry for entry in saved if entry["song_id"] != song_id]
            if kept != saved:
                self._store.write_plan(kept)

    def _saved_plan(self) -> list[dict[str, Any]] | None:
        """The plan the player made. None if there is none, or if it is damaged."""
        try:
            data = self._store.read_plan()
        except (OSError, ValueError):
            return None
        return data["parts"] if data is not None and plan.is_valid(data) else None

    @_explain_problems
    def plan_add(self, song_id: str, start_s: float, end_s: float) -> dict[str, Any]:
        """Put a part at the end of the plan. These four give back home()."""
        self._checked_section(song_id, start_s, end_s)
        return self._change_plan(plan.add, song_id, start_s, end_s)

    @_explain_problems
    def plan_remove(self, song_id: str, start_s: float, end_s: float) -> dict[str, Any]:
        """Take a part out of the plan."""
        return self._change_plan(plan.remove, song_id, start_s, end_s)

    @_explain_problems
    def plan_move(
        self, song_id: str, start_s: float, end_s: float, by: int
    ) -> dict[str, Any]:
        """Move a part of the plan earlier (by -1) or later (by 1)."""
        return self._change_plan(
            lambda entries, place: plan.move(entries, place, by),
            song_id,
            start_s,
            end_s,
        )

    @_explain_problems
    def plan_reset(self) -> dict[str, Any]:
        """Forget the player's plan, so Apollo picks one again."""
        self._store.forget_plan()
        return self.home()

    def _change_plan(
        self,
        change: Callable[[list[dict], dict], list[dict]],
        song_id: str,
        start_s: float,
        end_s: float,
    ) -> dict[str, Any]:
        """Change the plan and save it. The first change starts from Apollo's pick."""
        place = {"song_id": song_id, "start_s": start_s, "end_s": end_s}
        with self._store.lock:
            entries = self._saved_plan()
            if entries is None:
                entries = []
                for part in self.home()["tonight"]["parts"]:
                    entries = plan.add(entries, part)
            self._store.write_plan(change(entries, place))
        return self.home()

    # ── Song screen ──────────────────────────────────────────────────

    @_explain_problems
    def song(self, song_id: str) -> dict[str, Any]:
        """One song: its parts with best scores, lessons, recordings and accuracy."""
        sleeve = self.song_status(song_id)
        files = self._practice_files(sleeve)
        song_parts, data = files["parts"], files["history"]
        return {
            **sleeve,
            **overview.song_progress(song_parts, data),
            "parts": overview.part_rows(song_parts, data),
            "accuracy_by_day": history.accuracy_by_day(data["runs"]),
            "takes": self._named_takes(files),
            "lessons": self._store.read_lessons(song_id)["lessons"],
        }

    @_explain_problems
    def get_chart(self, song_id: str, chord_mode: str = "as_played") -> dict[str, Any]:
        """The notes of the tab, and how to tune for it (empty for standard tuning)."""
        chart = chords.simplify_chart(
            self._store.read_chart(song_id, TARGET), chord_mode
        )
        return {"chart": chart, "retune": retune_message(chart["tuning"])}

    @_explain_problems
    def snap_section(
        self, song_id: str, from_s: float, to_s: float
    ) -> dict[str, float]:
        """Turn a rough drag over the tab into a section that never cuts a note."""
        notes = self._store.read_chart(song_id, TARGET)["notes"]
        return asdict(practice.snap_section(notes, from_s, to_s))

    @_explain_problems
    def save_part(
        self, song_id: str, name: str, start_s: float, end_s: float
    ) -> dict[str, Any]:
        """Rename the part with these times, or add one. Gives back the song.

        For a new part, get the times from snap_section.
        """
        section = self._checked_section(song_id, start_s, end_s)
        with self._store.lock:
            data = self._store.load_parts(song_id, TARGET)
            data = parts.save_part(data, name, section)
            self._store.write_parts(song_id, TARGET, data)
        return self.song(song_id)

    @_explain_problems
    def delete_part(self, song_id: str, part_id: int) -> dict[str, Any]:
        """Delete a part the player made. Gives back the song."""
        with self._store.lock:
            data = parts.delete_part(self._store.load_parts(song_id, TARGET), part_id)
            self._store.write_parts(song_id, TARGET, data)
        return self.song(song_id)

    @_explain_problems
    def save_lesson(
        self,
        song_id: str,
        name: str,
        start_s: float,
        end_s: float,
        speed_pct: int = 100,
        chord_mode: str = "as_played",
    ) -> dict[str, Any]:
        """Save a section with its speed and chords. Gives back the song."""
        section = self._checked_section(song_id, start_s, end_s)
        created_at = datetime.now().astimezone().isoformat(timespec="seconds")
        with self._store.lock:
            data = practice.add_lesson(
                self._store.read_lessons(song_id),
                name,
                TARGET,
                section,
                speed_pct,
                created_at,
                chord_mode,
            )
            self._store.write_lessons(song_id, data)
        return self.song(song_id)

    @_explain_problems
    def delete_lesson(self, song_id: str, lesson_id: int) -> dict[str, Any]:
        """Delete a lesson. Gives back the song."""
        with self._store.lock:
            data = practice.delete_lesson(self._store.read_lessons(song_id), lesson_id)
            self._store.write_lessons(song_id, data)
        return self.song(song_id)

    def _checked_section(self, song_id: str, start_s: float, end_s: float) -> Section:
        """A section with at least one note in it."""
        notes = self._store.read_chart(song_id, TARGET)["notes"]
        if not any(start_s <= note["start_s"] < end_s for note in notes):
            raise ValueError("There are no notes in this part of the song.")
        return Section(start_s, end_s)

    # ── Practice screen ──────────────────────────────────────────────

    @_explain_problems
    def practice_open(
        self, song_id: str, options: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Start practicing. Gives back the first practice_status().

        Every option can be left out: start_s and end_s (the whole song),
        speed_pct (100), chord_mode ("as_played"), hands_free (from the settings),
        loop (on), and stretch, a few seconds of the section to loop right away.
        """
        options = options or {}
        settings = load_settings(self._settings_path)
        with self._sound_lock:
            self._stop_sound()
            notice_new_devices()
            self._results_before = None
            session = PracticeSession(
                self._store,
                song_id,
                self._section_from(song_id, options),
                options.get("speed_pct", 100),
                options.get("chord_mode", "as_played"),
                options.get("hands_free", settings.hands_free),
                options.get("loop", True),
                settings,
                self._remember_slow_down_offer,
            )
            stretch = options.get("stretch")
            if stretch is not None:
                session = session.looping(stretch["start_s"], stretch["end_s"])
            self._practice = session
            self._practice.start()
            return self._practice.status()

    @_explain_problems
    def practice_loop(
        self, from_s: float | None = None, to_s: float | None = None
    ) -> dict[str, Any] | None:
        """Loop a stretch of the open song, at the same speed. Gives back the status.

        The times can be a rough drag over the tab, or the status's trouble_spot.
        Without times, it goes back to the section practice was opened with.
        """
        with self._sound_lock:
            if self._practice is None:
                return None
            self._stop_sound()
            self._results_before = self.practice_results()
            if from_s is None or to_s is None:
                self._practice = self._practice.going_back()
            else:
                self._practice = self._practice.looping(from_s, to_s)
            self._practice.start()
            return self._practice.status()

    def _remember_slow_down_offer(self) -> None:
        """Called by the session when it offers to slow down, so it never asks again."""
        with self._settings_lock:
            settings = load_settings(self._settings_path)
            settings.slow_down_offered = True
            try:
                save_settings(settings, self._settings_path)
            except OSError:
                pass  # practice goes on, and it asks once more another day

    def _section_from(self, song_id: str, options: dict[str, Any]) -> Section:
        """The section the page asked for, or the whole song if it named none."""
        if "start_s" in options and "end_s" in options:
            return self._checked_section(song_id, options["start_s"], options["end_s"])
        backing = self._store.backing_path(song_id, TARGET)
        if not backing.exists():
            raise FileNotFoundError(backing)
        return Section(0.0, soundfile.info(str(backing)).duration)

    def practice_status(self) -> dict[str, Any] | None:
        """How practice is going, or None if it was never opened.

        After it finishes, this keeps giving the last status, for the results.
        """
        return self._practice.status() if self._practice else None

    @_explain_problems
    def practice_do(
        self, action: str, speed_pct: int | None = None
    ) -> dict[str, Any] | None:
        """play, pause, restart, go_back, hear, slower, faster, set_speed or finish."""
        if action == "finish":
            with self._sound_lock:  # a loop may be opening at the same moment
                if self._practice is not None:
                    self._practice.finish()
        elif self._practice is not None:
            self._practice.do(action, speed_pct)
        return self.practice_status()

    def practice_results(self) -> dict[str, Any] | None:
        """The best run of the last practice, for the results. None if there is none.

        After a loop where nothing was played, it is the best run from before it.
        """
        results = self._practice.results() if self._practice else None
        return results or self._results_before

    def _is_practicing(self) -> bool:
        """True while practice is open and has not finished."""
        return (
            self._practice is not None and self._practice.status()["state"] != FINISHED
        )

    # ── Recordings ───────────────────────────────────────────────────

    @_explain_problems
    def star_take(self, song_id: str, take_id: int, starred: bool) -> dict[str, Any]:
        """Keep a recording for good, or stop keeping it. Gives back the song."""
        self._store.star_take(song_id, take_id, starred)
        return self.song(song_id)

    @_explain_problems
    def delete_take(self, song_id: str, take_id: int) -> dict[str, Any]:
        """Delete a recording. Gives back the song."""
        with self._sound_lock:
            status = self.listen_status()
            if status and (status["song_id"], status["take_id"]) == (song_id, take_id):
                self._close_player()
            self._store.delete_take(song_id, take_id)
        return self.song(song_id)

    @_explain_problems
    def delete_every_take(self) -> dict[str, int]:
        """Delete the recordings of every song. Gives back how many there were."""
        with self._sound_lock:
            if self._is_practicing():
                raise ValueError("Finish practicing before you delete recordings.")
            self._close_player()
            return {"deleted": self._store.delete_every_take()}

    @_explain_problems
    def listen_open(
        self, song_id: str, take_id: int, way_to_listen: str = "band"
    ) -> dict[str, Any]:
        """Play a recording: full_song, just_me or band. Gives back listen_status()."""
        with self._sound_lock:
            if self._is_practicing():
                return {"error": "Finish practicing before you listen back."}
            player = TakePlayer(self._store, song_id, take_id, way_to_listen)
            self._stop_sound()
            notice_new_devices()
            self._player = player
            self._player.start()
            return self._player.status()

    def listen_status(self) -> dict[str, Any] | None:
        """Where the recording is, or None when none is open."""
        player = self._player
        return player.status() if player else None

    @_explain_problems
    def listen_do(
        self, action: str, value: float | str | None = None
    ) -> dict[str, Any] | None:
        """play, pause, seek (to a second), listen_to (another way) or volume (0 to 100)."""
        if self._player is not None:
            self._player.do(action, value)
        return self.listen_status()

    @_explain_problems
    def listen_bars(self, song_id: str, take_id: int) -> dict[str, list[float]]:
        """How loud the band, the song's guitar and the player are, to draw."""
        return listen_back.loudness_bars(self._store, song_id, take_id)

    def listen_close(self) -> None:
        """Stop the recording and let go of the speakers."""
        with self._sound_lock:
            self._close_player()

    def _close_player(self) -> None:
        """Close the recording that is open, if there is one."""
        if self._player is not None:
            self._player.close()
            self._player = None

    # ── Tuner panel ──────────────────────────────────────────────────

    def tuner_start(self) -> dict[str, str | None]:
        """Open the microphone. error is None when it worked."""
        with self._sound_lock:
            if self._is_practicing():
                return {"error": "Finish practicing before you open the tuner."}
            self._close_setup()
            self._close_player()
            if not self._tuner.running:
                notice_new_devices()
            guitar = load_settings(self._settings_path).guitar()
            return {"error": self._tuner.start(guitar)}

    def tuner_stop(self) -> None:
        """Close the microphone."""
        self._tuner.stop()

    def tuner_reading(self) -> dict[str, Any] | None:
        """The latest note and cents, or None when nothing clear is playing."""
        return self._tuner.reading()

    # ── Guitar setup ─────────────────────────────────────────────────

    @_explain_problems
    def inputs_open(self) -> dict[str, Any]:
        """Listen to every input at once. Gives back inputs_levels()."""
        with self._sound_lock:
            if self._is_practicing():
                raise ValueError("Finish practicing before you set up your guitar.")
            self._stop_sound()
            self._meters.open()
            return self.inputs_levels()

    def inputs_levels(self) -> dict[str, Any]:
        """Every input that is open, with how loud it is now."""
        return {"inputs": self._meters.levels()}

    @_explain_problems
    def inputs_pick(self, name: str) -> dict[str, Any]:
        """Use this input for the guitar from now on. Gives back the settings."""
        with self._sound_lock:
            before = load_settings(self._settings_path).guitar()
            guitar = self._meters.choice(name, before)
            self._save_guitar(guitar)
            self._meters.close()
        return self.get_settings()

    def inputs_close(self) -> None:
        """Stop listening to the inputs."""
        with self._sound_lock:
            self._meters.close()

    def _save_guitar(self, guitar: GuitarInput) -> None:
        """Remember which input the guitar is on."""
        with self._settings_lock:
            settings = load_settings(self._settings_path)
            settings.guitar_input = guitar.name
            settings.guitar_channel = guitar.channel
            settings.guitar_asked = True
            save_settings(settings, self._settings_path)

    def _save_latency(self, latency_ms: float) -> None:
        """Called by the timing check with what it measured."""
        with self._settings_lock:
            settings = load_settings(self._settings_path)
            settings.latency_ms = clamp_latency(latency_ms)
            save_settings(settings, self._settings_path)

    @_explain_problems
    def timing_start(self) -> dict[str, Any]:
        """Start the timing check: 8 clicks to play along with. Gives back timing_status().

        When it works, the new timing is saved right away.
        """
        with self._sound_lock:
            if self._is_practicing():
                raise ValueError("Finish practicing before you check your timing.")
            self._stop_sound()
            notice_new_devices()
            guitar = load_settings(self._settings_path).guitar()
            self._timing = TimingCheck(guitar, self._save_latency)
            self._timing.start()
            return self._timing.status()

    def timing_status(self) -> dict[str, Any] | None:
        """How the timing check is going, or None if there is none."""
        timing = self._timing
        return timing.status() if timing else None

    def timing_stop(self) -> None:
        """Stop the timing check. If it wasn't over, the timing stays as it was."""
        with self._sound_lock:
            self._close_timing()

    def _close_timing(self) -> None:
        """Close the timing check, if there is one."""
        if self._timing is not None:
            self._timing.stop()
            self._timing = None

    def _close_setup(self) -> None:
        """Close whatever the guitar setup has open."""
        self._meters.close()
        self._close_timing()

    # ── Achievements ─────────────────────────────────────────────────

    @_explain_problems
    def list_achievements(self) -> dict[str, Any]:
        """Every achievement and every launch, with what has been earned so far."""
        songs = self._practiced_songs()
        with self._store.lock:
            before = self._read_achievements()
            data = achievements.update(before, songs)
            if data != before:
                self._store.write_achievements(data)
        return {
            "achievements": achievements.rows(data, songs),
            "launches": achievements.launches(data),
        }

    @_explain_problems
    def achievements_seen(self) -> None:
        """The player has been told about the new ones, so they stop being new."""
        with self._store.lock:
            data = self._read_achievements()
            self._store.write_achievements(achievements.mark_seen(data))

    def _read_achievements(self) -> dict[str, Any]:
        """What was earned. A damaged file is worked out again from the history."""
        try:
            data = self._store.read_achievements()
            if achievements.is_valid(data):
                return data
        except ValueError:
            pass
        return {"schema_version": SCHEMA_VERSION, "earned": {}}

    def _practiced_songs(self) -> list[achievements.SongPractice]:
        """The saved practice of every song that has been played."""
        songs = []
        for sleeve in self.list_songs():
            files = self._practice_files(sleeve)
            runs = files["history"]["runs"]
            if not runs:
                continue
            try:
                chart = self._store.read_chart(sleeve["id"], TARGET)
            except (OSError, ValueError):
                chart = None
            songs.append(achievements.SongPractice(runs, files["parts"], chart))
        return songs

    # ── Settings ─────────────────────────────────────────────────────

    def get_settings(self) -> dict[str, Any]:
        """This computer's settings, and the choices the player can pick from."""
        return {
            **asdict(load_settings(self._settings_path)),
            "speeds_pct": list(practice.SPEEDS_PCT),
            "chord_modes": list(chords.CHORD_MODES),
            "launches": achievements.unlocked_launches(self._read_achievements()),
            "songs_folder": str(self._store.root.resolve()),
        }

    @_explain_problems
    def save_settings(self, changes: dict[str, Any]) -> dict[str, Any]:
        """Change any of the settings in settings.py.

        Gives back the settings. The ones about practice count from the next time it
        is opened.
        """
        with self._settings_lock:
            settings = load_settings(self._settings_path)
            if "latency_ms" in changes:
                settings.latency_ms = clamp_latency(float(changes["latency_ms"]))
            for name in SWITCHES:
                if name in changes:
                    setattr(settings, name, bool(changes[name]))
            if "record_practice" in changes:
                settings.recording_asked = True  # the player just answered
            if "launch" in changes:
                if changes["launch"] not in LAUNCHES:
                    raise ValueError("There is no launch with that name.")
                open_now = achievements.unlocked_launches(self._read_achievements())
                if changes["launch"] not in open_now:
                    raise ValueError("That launch isn't unlocked yet.")
                settings.launch = changes["launch"]
            save_settings(settings, self._settings_path)
        return self.get_settings()

    # ── Window ───────────────────────────────────────────────────────

    def _shutdown(self) -> None:
        """Called by app.py when the window closes: save, and stop everything."""
        self._stop_preps()
        with self._sound_lock:
            self._stop_sound()

    def _stop_sound(self) -> None:
        """Close whatever uses the mic or the speakers. Practice is saved first."""
        self._tuner.stop()
        self._close_setup()
        self._close_player()
        if self._practice is not None:
            self._practice.finish()
