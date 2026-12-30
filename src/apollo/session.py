"""
One practice session: plays a part of a song over and over, and saves every run.

A screen calls start(), then status() a few times a second, and do() for the
player's keys. It never waits for sound to be made, except in finish().
Everything it gets back is plain data, so any GUI can use it.

live_hands_free.py plays and listens, one object for each time through the part.
This module starts the next loop, saves the score and the recording of the last
one, and works out what to offer next: a faster speed, a slower one (only once
ever), or a loop of the few seconds that went worst.

Without hands-free, the same code runs with its automatic parts turned off: the
song starts by itself and only stops when the player says so.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import datetime
from typing import Any

import numpy as np

from apollo import chords, history
from apollo.guided import read_guided
from apollo.hands_free import BY_HAND, PLAYING, HandsFreeSettings, next_speed_down
from apollo.live_hands_free import LiveHandsFree
from apollo.practice import (
    SPEEDS_PCT,
    PracticeClock,
    Section,
    check_speed,
    fit_section,
    practice_chart,
    snap_section,
)
from apollo.settings import Settings, clamp_latency
from apollo.store import SongStore
from apollo.stretch import read_backing
from apollo.takes import make_take
from apollo.trouble import find_trouble_spot

TARGET = "guitar"

# The session's own states, next to the ones in hands_free.py.
LOADING = "loading"  # getting the sound ready, or about to start the next loop
FINISHED = "finished"

ACTIONS = (
    "play",
    "pause",
    "restart",
    "go_back",
    "hear",
    "slower",
    "faster",
    "set_speed",
    "finish",
)

# Hands-free practice with every automatic part turned off.
BY_HAND_ONLY = HandsFreeSettings(
    start_on_first_note=False,
    wait_when_stopped=False,
    go_back_on_misses=False,
    slow_down=False,
)

# The one-time offer to slow down is for a speed at least this much slower.
SLOW_DOWN_BY_PCT = 10

# Giving up on a try after this share of its notes counts as a try that went badly.
LATE_RESTART_SHARE = 0.5

# How often to check on the song.
_CHECK_EVERY_S = 0.05


class PracticeSession:
    """Make a new one each time the player opens practice.

    Raises ValueError right away if the section, speed or chord setting is wrong.
    With loop off, it finishes after one time through.

    on_slow_down_offer is called when the player is offered a slower speed, so the
    app can remember that it has asked. came_from is the longer section to return
    to, when this is a short loop picked out of it.
    """

    def __init__(
        self,
        store: SongStore,
        song_id: str,
        section: Section,
        speed_pct: int = 100,
        chord_mode: str = "as_played",
        hands_free: bool = False,
        loop: bool = True,
        settings: Settings | None = None,
        on_slow_down_offer: Callable[[], None] | None = None,
        came_from: Section | None = None,
    ) -> None:
        self._store = store
        self._song_id = song_id
        self._section = section
        self._speed_pct = speed_pct  # what the player picked
        self._hands_free = hands_free
        self._loop = loop
        self._settings = settings or Settings()
        self._on_slow_down_offer = on_slow_down_offer
        self._came_from = came_from
        self._chart = chords.simplify_chart(
            store.read_chart(song_id, TARGET), chord_mode
        )
        self._tracks = SpeedTracks(store, song_id)

        self._ready = False  # the sound is loaded and the mic is on
        self._closing = threading.Event()
        self._finished = False
        self._error: str | None = None
        self._save_problem: str | None = None
        self._interrupted = False  # the player paused, went back or changed speed
        self._runs: list[dict] = []
        self._grades: list[dict[int, str]] = []  # note id -> grade, for each run
        self._best_before_pct = self._best_score_pct()
        self._faster_speed_pct: int | None = None
        slows_by_itself = hands_free and self._settings.slow_down
        self._may_offer_slow_down = not (
            slows_by_itself or self._settings.slow_down_offered
        )
        self._slower_speed_pct: int | None = None
        self._trouble_spot: Section | None = None
        self._restarted_late = False  # the player gave up well into the last try
        self._thread: threading.Thread | None = None
        # Guards everything above that more than one thread changes.
        self._lock = threading.RLock()
        self._live = self._new_live()

    # ── for the screen ───────────────────────────────────────────────────

    def start(self) -> None:
        """Start getting the sound ready. Practice begins by itself when it is."""
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def do(self, action: str, speed_pct: int | None = None) -> None:
        """Do what the player asked for. set_speed also needs the speed.

        While the sound is loading, only the speed and finish do anything.
        """
        if action not in ACTIONS:
            raise ValueError(f"The action must be one of {ACTIONS}, got {action!r}")
        if action == "finish":
            self.finish()
        elif action in ("slower", "faster", "set_speed"):
            self._change_speed(action, speed_pct)
        else:
            self._press(action)

    def finish(self) -> None:
        """End practice and save what was played. Safe to call twice.

        Takes a few seconds if a slower version of the song is being made.
        """
        self._closing.set()
        if self._thread is not None:
            self._thread.join()
        self._finished = True

    def looping(self, from_s: float, to_s: float) -> PracticeSession:
        """A new session that loops a stretch of the song, with the same choices.

        from_s and to_s can be a rough drag over the tab. Finish this one first.
        """
        section = snap_section(self._chart["notes"], from_s, to_s)
        return self._continued(section, self._came_from or self._section)

    def going_back(self) -> PracticeSession:
        """A new session with the section practiced before a stretch was picked."""
        return self._continued(self._came_from or self._section, None)

    def _continued(
        self, section: Section, came_from: Section | None
    ) -> PracticeSession:
        """A new session of another section that keeps everything the player chose."""
        settings = self._settings
        if not self._may_offer_slow_down:
            settings = replace(settings, slow_down_offered=True)
        return PracticeSession(
            self._store,
            self._song_id,
            section,
            self._speed_pct,
            self._chart["chord_mode"],
            self._hands_free,
            settings=settings,
            on_slow_down_offer=self._on_slow_down_offer,
            came_from=came_from,
        )

    def status(self) -> dict[str, Any]:
        """How practice is going. Call it as often as the screen redraws."""
        with self._lock:
            live = self._live.status()
            state = live["state"]
            if self._finished:
                state = FINISHED
            elif not self._ready or live["finished"]:
                state = LOADING
            return {
                "song_id": self._song_id,
                "start_s": self._section.start_s,
                "end_s": self._section.end_s,
                "hands_free": self._hands_free,
                "loop": self._loop,
                "chord_mode": self._chart["chord_mode"],
                "state": state,
                "reason": live["reason"] if state == live["state"] else None,
                "getting_ready": live["getting_ready"],
                "no_input": live["no_input"],
                "song_time_s": live["song_time_s"],
                "speed_pct": live["speed_pct"],
                "piece": live["piece"],
                "pieces": live["pieces"],
                "next_note_ids": live["next_note_ids"],
                "stops": live["stops"],
                "go_backs": live["go_backs"],
                "hit_pct": live["score"]["hit_pct"],
                "grades": {r["note_id"]: r["grade"] for r in live["score"]["results"]},
                "runs": list(self._runs),
                "faster_speed_pct": self._faster_speed_pct,
                "slower_speed_pct": self._slower_speed_pct,
                "trouble_spot": asdict(self._trouble_spot)
                if self._trouble_spot
                else None,
                "hear_problem": live["hear_problem"],
                "recording": self._ready
                and self._live.recorder is not None
                and not live["no_input"],
                "came_from": asdict(self._came_from) if self._came_from else None,
                "suggested_latency_ms": self._suggested_latency_ms(),
                "error": self._error,
                "save_problem": self._save_problem,
            }

    def results(self) -> dict[str, Any] | None:
        """How the best run of this session went, or None if nothing was played.

        A run that counts as a best score comes before one that doesn't.
        """
        with self._lock:
            if not self._runs:
                return None

            def how_good(run: dict) -> tuple:
                """Puts a run that counts first, then the one with the most hits."""
                counts = run["finished"] and not run["waited"]
                return counts, run["hit_pct"], run["speed_pct"]

            best = max(range(len(self._runs)), key=lambda i: how_good(self._runs[i]))
            return {
                "song_id": self._song_id,
                "run": self._runs[best],
                "grades": self._grades[best],
                "best_before_pct": self._best_before_pct,
            }

    def _best_score_pct(self) -> float | None:
        """The best score of this section so far, from the saved history."""
        try:
            data = self._store.read_history(self._song_id)
        except (OSError, ValueError):
            return None
        section = self._section
        runs = history.section_runs(data, section.start_s, section.end_s)
        best = history.best_run(runs)
        return best["hit_pct"] if best else None

    def _automatic_parts(self) -> HandsFreeSettings:
        """What practice does by itself, from the player's settings."""
        if not self._hands_free:
            return BY_HAND_ONLY
        return HandsFreeSettings(
            start_on_first_note=self._settings.start_on_first_note,
            wait_when_stopped=self._settings.wait_when_stopped,
            go_back_on_misses=self._settings.go_back_on_misses,
            slow_down=self._settings.slow_down,
        )

    # ── what the player does by hand ─────────────────────────────────────

    def _press(self, action: str) -> None:
        """Play, pause, restart, go back or hear it. Ignored until the song is loaded."""
        with self._lock:
            if not self._ready or self._closing.is_set():
                return
            if action == "restart":
                # This try is thrown away, so it isn't saved or graded.
                self._restarted_late = self._restarted_late or self._is_well_into_it()
                self._interrupted = False
                self._live.restart()
            elif action == "play":
                self._live.play()
            else:
                self._note_interruption()
                if action == "pause":
                    self._live.pause()
                elif action == "hear":
                    self._live.hear()
                else:
                    self._live.go_back()

    def _change_speed(self, action: str, speed_pct: int | None) -> None:
        """Go one speed slower or faster, or to a certain speed."""
        with self._lock:
            now_pct = self._live.status()["speed_pct"]
            if action == "slower":
                speed_pct = max((s for s in SPEEDS_PCT if s < now_pct), default=now_pct)
            elif action == "faster":
                speed_pct = min((s for s in SPEEDS_PCT if s > now_pct), default=now_pct)
            check_speed(speed_pct)
            self._speed_pct = speed_pct
            self._faster_speed_pct = None
            self._slower_speed_pct = None
            if speed_pct != now_pct:
                self._note_interruption()
                self._live.set_speed(speed_pct)

    def _note_interruption(self) -> None:
        """Remember that this run isn't being played straight through."""
        if self._live.status()["state"] == PLAYING:
            self._interrupted = True

    def _is_well_into_it(self) -> bool:
        """True when at least half of the section's notes have gone by."""
        section = self._section
        notes = [
            note
            for note in self._chart["notes"]
            if section.start_s <= note["start_s"] < section.end_s
        ]
        return len(self._live.score.results) >= LATE_RESTART_SHARE * len(notes)

    # ── running the loops ────────────────────────────────────────────────

    def _run(self) -> None:
        """Runs on its own thread: one loop after another, until the player is done."""
        try:
            while not self._closing.is_set():
                self._error = self._live.start()
                if self._error is None:
                    with self._lock:
                        self._ready = True
                    self._wait_for_the_end()
                    self._error = self._live.stop()["error"]
                    self._save_run()
                if self._error is not None or not self._loop:
                    break
                with self._lock:
                    self._ready = False
                    self._interrupted = False
                    if not self._closing.is_set():
                        self._live = self._new_live(self._live.still_slowed)
        except Exception as problem:  # noqa: BLE001 - shown to the player instead
            self._error = f"Practice stopped unexpectedly. ({problem})"
            self._live.stop()
        finally:
            self._finished = True

    def _new_live(self, slowed: tuple[int, int] | None = None) -> LiveHandsFree:
        """Set up the next loop, with the current speed and settings.

        slowed is a slow-down that the last loop made and that is still needed.
        """
        record = self._settings.record_practice
        return LiveHandsFree(
            self._chart,
            self._section,
            self._tracks.load,
            self._speed_pct,
            self._settings.latency_ms,
            self._automatic_parts(),
            record_to=self._store.new_take_path(self._song_id) if record else None,
            guitar_input=self._settings.guitar(),
            load_guided=self._tracks.load_guided,
            slowed=slowed,
        )

    def _wait_for_the_end(self) -> None:
        """Wait until this loop is over. Without hands-free, keep the song going."""
        while not self._closing.wait(_CHECK_EVERY_S):
            with self._lock:
                if self._live.is_over:
                    return
                if self._live.is_waiting and self._counts_in():
                    self._live.play()

    def _counts_in(self) -> bool:
        """True when the song should start by itself, without a note from the player.

        Always without hands-free. With it, only when the player turned off starting
        on the first note, and never after the song stopped or went back for them.
        """
        if not self._hands_free:
            return True
        by_hand = self._live.status()["reason"] == BY_HAND
        return by_hand and not self._settings.start_on_first_note

    # ── saving ───────────────────────────────────────────────────────────

    def _save_run(self) -> None:
        """Save the score and the recording of the loop that just ended.

        A problem here never stops practice. The screen shows save_problem.
        """
        live = self._live
        # The first try at every note, so going back can't raise the score.
        score = live.first_try_score
        if not history.is_worth_saving(score):
            if live.recorder is not None:
                live.recorder.discard()
            return

        status = live.status()
        section = self._section
        # The notes that were played. The run itself is saved with the part's own times.
        played = fit_section(self._chart["notes"], section)
        clock = PracticeClock(played.start_s, status["speed_pct"])
        chart = practice_chart(self._chart, played, clock)
        run = history.make_run(
            chart,
            score,
            section.start_s,
            section.end_s,
            datetime.now().astimezone().isoformat(timespec="seconds"),
            clock,
            TARGET,
            waited=self._interrupted or status["stops"] > 0 or status["go_backs"] > 0,
            after_restart=self._restarted_late,
        )
        problem = None
        faster_pct = None
        slower_pct = None
        trouble_spot = None
        try:
            self._store.add_run(self._song_id, run)
            data = self._store.read_history(self._song_id)
            faster_pct = history.faster_speed_offer(data, chart["notes"])
            if faster_pct is not None and faster_pct <= self._speed_pct:
                faster_pct = None  # hands-free slowed down, and speeds up by itself
            slower_pct = self._slower_speed_offer(data, chart["notes"])
            trouble_spot = find_trouble_spot(
                self._chart["notes"],
                section,
                history.section_runs(
                    data, section.start_s, section.end_s, run["chord_mode"]
                ),
            )
        except (OSError, ValueError) as error:
            problem = f"This run could not be saved. ({error})"
        take_id = None
        if live.recorder is not None:
            take_id, take_problem = self._save_take(run)
            problem = problem or take_problem
        with self._lock:
            self._runs.append({**run, "take_id": take_id})
            self._grades.append({r.note_id: r.grade for r in score.results})
            self._faster_speed_pct = faster_pct
            self._slower_speed_pct = slower_pct
            self._trouble_spot = trouble_spot
            self._restarted_late = False
            self._save_problem = problem

    def _slower_speed_offer(self, data: dict, notes: list[dict]) -> int | None:
        """The speed for the one-time offer to slow down, or None.

        Hands-free practice slows down by itself, so it never asks. Neither does
        the last loop, because the player would be leaving as the message appears.
        """
        if not self._may_offer_slow_down or not self._loop or self._closing.is_set():
            return None
        speed_pct = data["runs"][-1]["speed_pct"]
        slower_pct = next_speed_down(speed_pct, SLOW_DOWN_BY_PCT, min(SPEEDS_PCT))
        # If the player just picked another speed, the offer would be out of date.
        if slower_pct == speed_pct or speed_pct != self._speed_pct:
            return None
        if not history.is_struggling(data, notes):
            return None
        self._may_offer_slow_down = False
        if self._on_slow_down_offer is not None:
            self._on_slow_down_offer()
        return slower_pct

    def _save_take(self, run: dict) -> tuple[int | None, str | None]:
        """Keep the recording of a run. Returns its number, and what went wrong."""
        recorder = self._live.recorder
        if recorder.error:
            recorder.discard()
            return None, recorder.error
        take = make_take(run, recorder.pieces, recorder.duration_s)
        try:
            return self._store.save_take(self._song_id, take), None
        except (OSError, ValueError) as problem:
            return None, f"The recording could not be saved. ({problem})"

    def _suggested_latency_ms(self) -> float | None:
        """The latency setting that would put the last run's timing in the middle."""
        if not self._runs or self._runs[-1]["usual_timing_error_ms"] is None:
            return None
        usually_off_ms = self._runs[-1]["usual_timing_error_ms"]
        return round(clamp_latency(self._settings.latency_ms + usually_off_ms))


class SpeedTracks:
    """Loads the backing track at any speed, and remembers the last few.

    Only one slowed track is kept on disk, so without this each loop would make
    its slowed tracks again, which takes a few seconds.
    """

    # The current speed, the player's own speed, and the next one down.
    KEEP = 3

    # Shared by every session: the last one may still be making a track when the
    # next one opens, and both write to the same files.
    _one_at_a_time = threading.Lock()

    def __init__(self, store: SongStore, song_id: str) -> None:
        self._store = store
        self._song_id = song_id
        self._loaded: dict[int, tuple[np.ndarray, int]] = {}  # last used is last
        self._guided: tuple[Section, int, np.ndarray] | None = None

    def load(self, speed_pct: int) -> tuple[np.ndarray, int]:
        """The backing track at this speed, as (audio, sample rate)."""
        with self._one_at_a_time:
            track = self._loaded.pop(speed_pct, None)
            if track is None:
                track = read_backing(self._store, self._song_id, TARGET, speed_pct)
            self._loaded[speed_pct] = track
            while len(self._loaded) > self.KEEP:
                del self._loaded[next(iter(self._loaded))]
            return track

    def load_guided(self, section: Section, speed_pct: int) -> np.ndarray:
        """The section with the real guitar in it. Remembers the last one made."""
        with self._one_at_a_time:
            if self._guided is None or self._guided[:2] != (section, speed_pct):
                audio = read_guided(
                    self._store, self._song_id, TARGET, section, speed_pct
                )
                self._guided = (section, speed_pct, audio)
            return self._guided[2]
