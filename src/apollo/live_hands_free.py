"""
Runs hands-free practice live: hands_free.py decides, and this plays and listens.

A screen calls start(), then status() a few times a second, then stop(). The
player's keys call play(), pause(), restart(), go_back(), set_speed() and hear().
Everything it gets back is plain data, so any GUI can use it.

The mic stays on while the song waits. When the player plays the first note, the
song comes in about a quarter of a second later, already in step with them.

Slower versions of the song take a few seconds to make, so the next one down is
made on another thread before it is needed.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from apollo.audio_io import PlayOnCue, why_no_sound
from apollo.guitar_input import GuitarInput
from apollo.hands_free import (
    FINISHED,
    HEAR_LEAD_IN_S,
    HEARING,
    PLAYING,
    WAITING,
    HandsFree,
    HandsFreeSettings,
)
from apollo.playalong import listen
from apollo.practice import Section, check_speed, fit_section
from apollo.scoring import SessionScore, score_session
from apollo.take_recorder import TakeRecorder

# Gives the backing track at a speed, as (audio, sample rate).
LoadTrack = Callable[[int], tuple[np.ndarray, int]]

# Gives a section at a speed with the real guitar in it. See guided.py.
LoadGuided = Callable[[Section, int], np.ndarray]

# How long after a recorded guitar ends its last note can still start the song.
_LAST_NOTE_S = 1.0


class LiveHandsFree:
    """One hands-free practice session. Make a new one for each section or loop.

    load_recording gives a guitar to use in place of the mic, at a sample rate. It
    plays from start() on, and the song comes in on its first note. Practice ends if
    the song is waiting once the recording is over.

    record_to is a file to save the player's own guitar in, without the waiting.
    guitar_input is the input to listen to, or None for the computer's default.
    load_guided gives the section with the real guitar in it, for hear().
    slowed is what still_slowed gave at the end of the last loop.
    """

    def __init__(
        self,
        chart: dict[str, Any],
        section: Section,
        load_track: LoadTrack,
        speed_pct: int = 100,
        latency_ms: float = 0.0,
        settings: HandsFreeSettings | None = None,
        load_recording: Callable[[int], np.ndarray] | None = None,
        record_to: Path | None = None,
        guitar_input: GuitarInput | None = None,
        load_guided: LoadGuided | None = None,
        slowed: tuple[int, int] | None = None,
    ) -> None:
        section = fit_section(chart["notes"], section)
        self._practice = HandsFree(chart, section, speed_pct, settings, slowed)
        self._load_guided = load_guided
        self._guided: tuple[int, np.ndarray] | None = None  # its speed and audio
        self._hear_request = 0  # goes up when the player does something else
        self._loading_guided = False
        self._hear_problem: str | None = None
        self._load_recording = load_recording
        self._guitar_input = guitar_input
        self._recording_ends_s = float("inf")  # in mic time
        # A recorded guitar isn't the player, so it is never saved as a take.
        self._record_to = record_to if load_recording is None else None
        self.recorder: TakeRecorder | None = None  # what was saved of this session
        # A recording doesn't go through the mic, so it has no delay to take out.
        self._latency_s = latency_ms / 1000.0 if load_recording is None else 0.0
        self._load_track = load_track
        self._tracks: dict[int, np.ndarray] = {}  # speed -> audio
        self._audio: PlayOnCue | None = None
        self._listener: threading.Thread | None = None
        self._track_maker: threading.Thread | None = None
        self._tracks_wanted = threading.Event()
        self._ended = False
        self._error: str | None = None
        self._last_run = 0
        self._last_speed_pct = self._practice.speed_pct
        # Guards everything above that more than one thread changes.
        self._lock = threading.RLock()

    # ── for the screen ───────────────────────────────────────────────────

    def start(self) -> str | None:
        """Turn on the mic and wait for the player. Return None, or what went wrong.

        Loads the song first, so a speed that isn't saved yet takes a few seconds.
        """
        try:
            # The player can pick another speed while this one is loading.
            speed_pct = self._practice.speed_pct
            track, sample_rate = self._load_track(speed_pct)
            self._tracks[speed_pct] = track
            recording = None
            if self._load_recording is not None:
                recording = self._load_recording(sample_rate)
                self._recording_ends_s = len(recording) / sample_rate
        except Exception as problem:  # noqa: BLE001 - shown to the player instead
            self._ended = True
            self._error = f"Could not get the song ready. ({problem})"
            return self._error

        try:
            self._audio = PlayOnCue(
                sample_rate, track.shape[1], recording, self._guitar_input
            )
            self._audio.start()
        except Exception as problem:  # noqa: BLE001 - shown to the player instead
            self._audio = None
            self._ended = True
            self._error = why_no_sound(problem)
            return self._error

        if self._record_to is not None:
            self.recorder = TakeRecorder(self._record_to, sample_rate)
        self._listener = threading.Thread(target=self._listen, daemon=True)
        self._listener.start()
        self._track_maker = threading.Thread(target=self._make_tracks, daemon=True)
        self._track_maker.start()
        if not self._practice.settings.start_on_first_note:
            self.play()
        return None

    def play(self) -> None:
        """Start without waiting for a note, after a 2 second lead-in."""
        with self._lock:
            self._forget_hearing()
            if self._track_ready():
                self._practice.play(self._now_s())
                self._follow()

    def pause(self) -> None:
        """Go quiet until play() is called."""
        self._do(self._practice.pause)

    def restart(self) -> None:
        """Back to the beginning, with a new score. Waits for the first note."""

        def start_over(now_s: float) -> None:
            """Clear the score, and the recording with it."""
            self._practice.restart(now_s)
            if self.recorder is not None:
                self.recorder.start_over()

        self._do(start_over)

    def go_back(self) -> None:
        """Back one piece. Waits for the first note of it."""
        self._do(self._practice.go_back)

    def hear(self) -> None:
        """Play the real guitar from the current piece. Again to stop it.

        Practice pauses while the sound is made, which can take a few seconds.
        """
        with self._lock:
            if self._ended or self._load_guided is None:
                return
            if self._practice.state == HEARING or self._loading_guided:
                self._forget_hearing()
                if self._practice.state != HEARING:
                    return
                self._practice.stop_hearing(self._now_s())
                self._follow()
                return
            self._do(self._practice.pause)
            self._loading_guided = True
            self._hear_problem = None
            request = self._hear_request
        threading.Thread(target=self._hear, args=(request,), daemon=True).start()

    def _hear(self, request: int) -> None:
        """Runs on its own thread: get the real guitar, then play it."""
        speed_pct = self._practice.speed_pct
        problem = None
        try:
            if self._guided is None or self._guided[0] != speed_pct:
                audio = self._load_guided(self._practice.section, speed_pct)
                self._guided = (speed_pct, audio)
        except Exception as error:  # noqa: BLE001 - shown to the player instead
            problem = f"The guitar for this song can't be played. ({error})"
        with self._lock:
            if self._ended or request != self._hear_request:
                return  # the player did something else in the meantime
            self._loading_guided = False
            self._hear_problem = problem
            if problem is None:
                self._practice.hear(self._now_s())
                self._follow()

    def _forget_hearing(self) -> None:
        """The player did something else, so a guitar that is loading isn't wanted."""
        self._hear_request += 1
        self._loading_guided = False

    def set_speed(self, speed_pct: int) -> None:
        """Change the speed. Waits at the start of the current piece."""
        check_speed(speed_pct)
        self._do(lambda now_s: self._practice.set_speed(speed_pct, now_s))

    def stop(self) -> dict[str, Any]:
        """End practice and return the final status."""
        self._ended = True
        self._tracks_wanted.set()
        if self._audio is not None:
            self._audio.stop()
        if self._listener is not None:
            self._listener.join()
        return self.status()

    def status(self) -> dict[str, Any]:
        """How practice is going. Call it as often as the screen redraws."""
        with self._lock:
            practice = self._practice
            now_s = self._now_s()
            no_input = self._audio is not None and self._audio.no_input
            pieces = practice.pieces_so_far()
            if no_input:  # nobody could have hit anything, so nothing is a miss
                pieces = [{**p, "hit_pct": None, "state": "new"} for p in pieces]
            score = score_session([], []) if no_input else practice.score()
            return {
                "state": practice.state,
                "reason": None if practice.state == PLAYING else practice.reason,
                "getting_ready": not self._ended
                and (self._loading_guided or not self._track_ready()),
                "song_time_s": practice.song_time_s(now_s),
                "speed_pct": practice.speed_pct,
                "piece": practice.piece_at(now_s),
                "pieces": pieces,
                "next_note_ids": [note["id"] for note in practice.next_notes()],
                "stops": practice.stops,
                "go_backs": practice.go_backs,
                "finished": self._ended or practice.state == FINISHED,
                "error": self._error,
                "hear_problem": self._hear_problem,
                "from_recording": self._load_recording is not None,
                "no_input": no_input,
                # The latest try at every note, and how the first tries went.
                "score": score.to_dict(),
                "first_try_hit_pct": practice.first_try_score().hit_pct,
            }

    @property
    def is_over(self) -> bool:
        """True once practice has ended. Much quicker than asking for the status."""
        with self._lock:
            return self._ended or self._practice.state == FINISHED

    @property
    def is_waiting(self) -> bool:
        """True while the song is ready and waits for the player's first note."""
        with self._lock:
            return self._practice.state == WAITING and self._track_ready()

    @property
    def still_slowed(self) -> tuple[int, int] | None:
        """The slower speed the next loop should start with, and what it is for."""
        with self._lock:
            return self._practice.still_slowed()

    @property
    def score(self) -> SessionScore:
        """The latest try at every note so far."""
        with self._lock:
            return self._practice.score()

    @property
    def first_try_score(self) -> SessionScore:
        """The first try at every note so far. Save this one in the history."""
        with self._lock:
            return self._practice.first_try_score()

    # ── listening ────────────────────────────────────────────────────────

    def _listen(self) -> None:
        """Runs on its own thread: hear the player and do what hands_free.py decides."""
        audio = self._audio
        frames = audio.frames()
        if self.recorder is not None:
            frames = self.recorder.listen_in(frames)
        try:
            for mic_time_s, notes in listen(frames, audio.sample_rate):
                with self._lock:
                    self._practice.update(mic_time_s, notes, self._track_ready())
                    self._follow()
                    if self._practice.state == FINISHED or (
                        self._practice.state == WAITING
                        and mic_time_s > self._recording_ends_s + _LAST_NOTE_S
                    ):
                        break
            self._error = self._error or audio.error
        except Exception as problem:  # noqa: BLE001 - shown to the player instead
            self._error = f"Listening stopped unexpectedly. ({problem})"
        finally:
            self._ended = True
            self._tracks_wanted.set()
            audio.stop()
            if self.recorder is not None:
                self.recorder.close()

    def _do(self, action: Callable[[float], None]) -> None:
        """Do something the player asked for by hand."""
        with self._lock:
            self._forget_hearing()
            if not self._ended:
                action(self._now_s())
                self._follow()

    def _follow(self) -> None:
        """Make the sound match what hands_free.py decided."""
        practice = self._practice
        if practice.speed_pct != self._last_speed_pct:
            self._last_speed_pct = practice.speed_pct
            self._tracks_wanted.set()
        if practice.state not in (PLAYING, HEARING):
            if self._audio is not None:
                self._audio.go_quiet()
            if self.recorder is not None:
                self.recorder.song_stops()
        elif practice.run_number != self._last_run:
            self._last_run = practice.run_number
            piece_start_s = practice.pieces[practice.piece].start_s
            if practice.state == HEARING:
                begins_s = practice.section.start_s
                into_it_s = (piece_start_s - begins_s) * 100 / practice.speed_pct
                self._audio.play(
                    self._guided[1],
                    track_time_s=HEAR_LEAD_IN_S + into_it_s,
                    at_mic_time_s=practice.first_note_at_s - self._latency_s,
                )
                if self.recorder is not None:
                    self.recorder.song_stops()
                return
            self._audio.play(
                self._tracks[practice.speed_pct],
                # A slowed track is longer, so the same moment comes later in it.
                track_time_s=piece_start_s * 100 / practice.speed_pct,
                at_mic_time_s=practice.first_note_at_s - self._latency_s,
            )
            if self.recorder is not None:
                self.recorder.song_starts(
                    practice.first_note_at_s, piece_start_s, practice.speed_pct
                )

    def _now_s(self) -> float:
        """The mic time that matches the sound the player is hearing now."""
        return self._audio.now_s() + self._latency_s if self._audio else 0.0

    # ── slower versions of the song ──────────────────────────────────────

    def _track_ready(self) -> bool:
        """True when the backing track is loaded at the current speed."""
        return self._practice.speed_pct in self._tracks

    def _make_tracks(self) -> None:
        """Runs on its own thread: get the current speed and the next one down."""
        while not self._ended:
            self._tracks_wanted.clear()
            for speed_pct in self._speeds_to_have():
                if speed_pct in self._tracks or self._ended:
                    continue
                try:
                    track, _sample_rate = self._load_track(speed_pct)
                except Exception as problem:  # noqa: BLE001 - shown to the player instead
                    if speed_pct != self._practice.speed_pct:
                        continue  # not needed yet, so try again when it is
                    self._error = f"Could not change the speed. ({problem})"
                    self._audio.stop()
                    return
                with self._lock:
                    self._tracks[speed_pct] = track
                    self._forget_other_speeds()
            self._tracks_wanted.wait()

    def _speeds_to_have(self) -> list[int]:
        """The current speed first, then the ones it could change to by itself."""
        with self._lock:
            speeds = [self._practice.speed_pct, self._practice.chosen_speed_pct]
            settings = self._practice.settings
            if settings.slow_down and settings.go_back_on_misses:
                speeds.append(self._practice.next_speed_down())
            return speeds

    def _forget_other_speeds(self) -> None:
        """Each track is about 60 MB, so only keep the ones that may be needed."""
        keep = self._speeds_to_have()
        for speed_pct in list(self._tracks):
            if speed_pct not in keep:
                del self._tracks[speed_pct]
