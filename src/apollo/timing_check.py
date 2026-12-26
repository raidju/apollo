"""
L1 · Calibrate once: the timing check.

Plays 8 clicks while the player plays a note on each one, and measures how late
the notes arrive. That is the latency_ms setting: the delay this computer adds
that the audio driver doesn't tell us about.

It hears the notes with the same code as practice (playalong.listen), so any
delay in there is measured too, and practice scores come out centered.

measure() is the math, in plain Python. TimingCheck plays and listens.
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from statistics import median
from typing import Any

import numpy as np

from apollo.audio_io import PlayOnCue, why_no_sound
from apollo.guitar_input import GuitarInput
from apollo.onsets import MIN_RMS, PlayedEvent
from apollo.playalong import listen

CLICKS = 8
CLICK_GAP_S = 0.8  # 75 beats a minute. Delays up to half of this can be measured.
FIRST_CLICK_S = 1.5  # time to get the hands on the guitar

# The check only counts when this many clicks have a note that is about equally
# late. Fewer means the player was lost, or something else was heard.
ENOUGH_NOTES = 5
STEADY_WITHIN_S = 0.075

SAMPLE_RATE = 44100

# A mic near the speakers hears the clicks too, and a click can pass for a pluck.
# A click is over at once, but a string rings: this long after it started, it still
# has this share of its loudness.
STILL_RINGS_AFTER_S = 0.08
STILL_RINGS_SHARE = 0.25

# A strum is reported a moment after it is played, so listen a little longer.
_LISTEN_LONGER_S = 0.3

# About 0.3 s of frames, enough to look back at how a strum started.
_REMEMBER_FRAMES = 26


def measure(clicks_s: list[float], notes_s: list[float]) -> list[float | None]:
    """How late the note on each click was, in seconds, or None without a note.

    Finds the delay that fits the most clicks, so notes in between and wrong
    starts don't count. The caller decides if there are enough.
    """
    late_by_click = [
        [note - click for note in notes_s if abs(note - click) <= CLICK_GAP_S / 2]
        for click in clicks_s
    ]

    def near(delay_s: float) -> list[float | None]:
        """For each click, the note closest to this delay."""
        closest = [
            min(late, key=lambda s: abs(s - delay_s), default=None)
            for late in late_by_click
        ]
        return [
            s if s is not None and abs(s - delay_s) <= STEADY_WITHIN_S else None
            for s in closest
        ]

    def fit(delay_s: float) -> tuple[int, float]:
        """More clicks is better, and then notes that are closer together."""
        found = [s for s in near(delay_s) if s is not None]
        return len(found), -sum(abs(s - delay_s) for s in found)

    delays = [s for late in late_by_click for s in late]
    if not delays:
        return [None] * len(clicks_s)
    return near(max(delays, key=fit))


def ringing_notes(
    heard: Iterable[tuple[float, list[PlayedEvent]]],
    loudness: deque[tuple[float, float]],
) -> Iterator[tuple[float, list[float]]]:
    """Leave out the notes that stop at once, because those were clicks.

    heard is from playalong.listen. loudness has the time and loudness of the latest
    frames. Gives back the time of each frame, and when the notes it settled started.
    """
    waiting: list[float] = []
    for time_s, notes in heard:
        waiting += [note.song_time_s for note in notes]
        ringing = []
        for start_s in [s for s in waiting if s + STILL_RINGS_AFTER_S <= time_s]:
            waiting.remove(start_s)
            attack = max(
                (rms for at_s, rms in loudness if at_s <= start_s + 0.03), default=0.0
            )
            later = next(
                rms for at_s, rms in loudness if at_s >= start_s + STILL_RINGS_AFTER_S
            )
            if later > max(MIN_RMS, STILL_RINGS_SHARE * attack):
                ringing.append(start_s)
        yield time_s, ringing


def click_track() -> np.ndarray:
    """The 8 clicks, in stereo."""
    length_s = FIRST_CLICK_S + CLICKS * CLICK_GAP_S
    track = np.zeros((int(length_s * SAMPLE_RATE), 2), dtype=np.float32)
    # A short tick, like a metronome's
    t = np.arange(int(0.012 * SAMPLE_RATE)) / SAMPLE_RATE
    noise = np.random.default_rng(1).uniform(-1, 1, len(t))
    tick = 0.6 * noise * np.exp(-t / 0.003)
    for i in range(CLICKS):
        first = int((FIRST_CLICK_S + i * CLICK_GAP_S) * SAMPLE_RATE)
        track[first : first + len(tick)] = tick[:, None]
    return track


def _measured(
    frames: Iterable[tuple[float, np.ndarray]], loudness: deque[tuple[float, float]]
) -> Iterator[tuple[float, np.ndarray]]:
    """Pass the frames on, and note how loud each one is."""
    for time_s, frame in frames:
        loudness.append((time_s, float(np.sqrt(np.mean(frame**2)))))
        yield time_s, frame


class TimingCheck:
    """One check. start(), then status() a few times a second, then stop().

    on_measured is called with the new latency_ms when it worked, to save it.
    """

    def __init__(
        self,
        guitar_input: GuitarInput | None = None,
        on_measured: Callable[[float], None] | None = None,
    ) -> None:
        self._guitar_input = guitar_input
        self._on_measured = on_measured
        self._audio: PlayOnCue | None = None
        self._listener: threading.Thread | None = None
        self._clicks_s: list[float] = []  # in mic time
        self._notes_s: list[float] = []
        self._stopped = False
        self._finished = False
        self._latency_ms: float | None = None
        self._late_s: list[float | None] | None = None  # set when it is over
        self._problem: str | None = None
        self._error: str | None = None

    def start(self) -> None:
        """Start the clicks and the mic. If it can't, status() says why."""
        try:
            audio = PlayOnCue(SAMPLE_RATE, 2, guitar_input=self._guitar_input)
            audio.start()
        except Exception as problem:  # noqa: BLE001 - shown to the player instead
            self._error = why_no_sound(problem)
            self._finished = True
            return
        self._audio = audio
        # The track starts right away. It is heard back one round trip later.
        audio.play(click_track(), 0.0, at_mic_time_s=audio.round_trip_s)
        self._clicks_s = [
            audio.round_trip_s + FIRST_CLICK_S + i * CLICK_GAP_S for i in range(CLICKS)
        ]
        self._listener = threading.Thread(target=self._listen, daemon=True)
        self._listener.start()

    def status(self) -> dict[str, Any]:
        """How the check is going.

        clicks is how many have sounded. late_ms has the note for each click, or
        None. latency_ms is the result, and problem says why there is none.
        """
        late_s = self._late_s
        if late_s is None:
            late_s = measure(self._clicks_s, list(self._notes_s))
        now_s = self._audio.now_s() if self._audio else 0.0
        return {
            "finished": self._finished,
            "clicks": sum(click <= now_s for click in self._clicks_s),
            "late_ms": [None if s is None else round(s * 1000) for s in late_s],
            "gap_ms": round(CLICK_GAP_S * 1000),
            "latency_ms": self._latency_ms,
            "problem": self._problem,
            "error": self._error,
        }

    def stop(self) -> None:
        """Stop, without saving anything if it wasn't over. Safe to call twice."""
        self._stopped = True
        if self._audio is not None:
            self._audio.stop()
        if self._listener is not None:
            self._listener.join()

    def _listen(self) -> None:
        """Runs on its own thread: find notes until the last click is over."""
        audio = self._audio
        over_at_s = self._clicks_s[-1] + CLICK_GAP_S / 2 + _LISTEN_LONGER_S
        try:
            loudness: deque[tuple[float, float]] = deque(maxlen=_REMEMBER_FRAMES)
            heard = listen(_measured(audio.frames(), loudness), audio.sample_rate)
            for mic_time_s, notes_s in ringing_notes(heard, loudness):
                self._notes_s += notes_s
                if mic_time_s >= over_at_s:
                    break
            self._error = audio.error
            if self._error is None and not self._stopped:
                self._work_out()
        except Exception as problem:  # noqa: BLE001 - shown to the player instead
            self._error = f"The timing check stopped unexpectedly. ({problem})"
        finally:
            audio.stop()
            self._finished = True

    def _work_out(self) -> None:
        """Turn the notes into the result, or say why that isn't possible."""
        self._late_s = measure(self._clicks_s, self._notes_s)
        found = [s for s in self._late_s if s is not None]
        if len(found) >= ENOUGH_NOTES:
            latency_ms = float(round(median(found) * 1000))
            if self._on_measured is not None:
                self._on_measured(latency_ms)
            self._latency_ms = latency_ms
            return
        clicks_with_a_note = sum(
            any(abs(note - click) <= CLICK_GAP_S / 2 for note in self._notes_s)
            for click in self._clicks_s
        )
        if clicks_with_a_note >= ENOUGH_NOTES:
            self._problem = (
                "Your notes were too uneven to measure. "
                "Play one short note right on each click."
            )
        else:
            self._problem = (
                f"Apollo heard a note on {clicks_with_a_note} of the {CLICKS} clicks. "
                "Turn your guitar up, or check that you picked the right input."
            )
