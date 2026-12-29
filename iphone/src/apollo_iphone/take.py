"""One time through the sample song: takes in sound, gives back a score.

Nothing here knows about the iPhone, so it can be tested on any computer.
"""

from __future__ import annotations

import json
import queue
import threading
import time
import wave
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from apollo import playalong
from apollo.audio_io import FRAME_SIZE, HOP_SIZE, FrameSplitter
from apollo.scoring import score_session, usual_timing_error_ms

# Sound can go missing when the phone is busy. Holes longer than this are filled
# with silence, so everything after them keeps its place in the song.
SMALLEST_HOLE_S = 0.02


class Take:
    """Listens on its own thread while the song plays.

    add() can be called from the thread that delivers the sound: it only puts the
    sound in a queue. All times are song time in seconds, with the phone's own delay
    already taken out. delay_s is any delay left over after that.
    """

    def __init__(self, notes: list[dict], sample_rate: int, delay_s: float = 0.0):
        self.sample_rate = sample_rate
        self.delay_s = delay_s
        self.holes = 0
        self.first_sample_s: float | None = None
        self._notes = notes
        self._blocks: queue.SimpleQueue = queue.SimpleQueue()
        self._kept: list[np.ndarray] = []
        self._samples = 0
        self._busy_s = 0.0
        self._played: list = []
        self._problem: Exception | None = None
        self._thread = threading.Thread(target=self._listen, daemon=True)
        self._thread.start()

    def add(self, song_time_s: float, block: np.ndarray) -> None:
        """Take in a block of sound that started at this moment of the song."""
        self._blocks.put((song_time_s, block))

    def finish(self) -> dict:
        """Wait for the listening to catch up, and return the result."""
        self._blocks.put(None)
        self._thread.join()
        if self._problem is not None:
            raise self._problem
        # A take that was stopped early is only graded on the notes it reached.
        end_s = (self.first_sample_s or 0.0) + self._samples / self.sample_rate
        reached = [n for n in self._notes if n["start_s"] < end_s - self.delay_s - 0.2]
        score = score_session(reached, self._played)
        length_s = self._samples / self.sample_rate
        grades = [result.grade for result in score.results]
        return {
            "hit_pct": score.hit_pct,
            "perfect_pct": score.perfect_pct,
            "notes_in_song": len(self._notes),
            "notes_reached": len(reached),
            "grades": {grade: grades.count(grade) for grade in sorted(set(grades))},
            "extra_notes": score.extra_notes,
            "usual_timing_error_ms": usual_timing_error_ms(score.results),
            "delay_ms": round(self.delay_s * 1000, 1),
            "length_s": round(length_s, 2),
            # How much of the time the phone was busy listening. Over 100 is too slow.
            "busy_pct": round(100 * self._busy_s / length_s, 1) if length_s else 0.0,
            "loudest": round(max((_peak(b) for b in self._kept), default=0.0), 3),
            "holes": self.holes,
            "sample_rate": self.sample_rate,
            "first_sample_s": self.first_sample_s,
        }

    def save_sound(self, path: Path) -> None:
        """Write everything that was heard to a WAV file. Call after finish()."""
        sound = np.concatenate(self._kept) if self._kept else np.zeros(0)
        save_wav(path, sound, self.sample_rate)

    def _listen(self) -> None:
        """Runs on its own thread until finish() is called."""
        try:
            for _time_s, notes in playalong.listen(
                self._frames(), self.sample_rate, self.delay_s
            ):
                self._played.extend(notes)
        except Exception as problem:  # noqa: BLE001
            self._problem = problem

    def _frames(self) -> Iterator[tuple[float, np.ndarray]]:
        """Cut the sound into the frames that the pitch detector wants."""
        scale = max(1, round(self.sample_rate / 44100))
        splitter = FrameSplitter(FRAME_SIZE * scale, HOP_SIZE * scale)
        while (item := self._blocks.get()) is not None:
            started = time.perf_counter()
            for sound in self._fill_holes(*item):
                self._kept.append(sound)
                self._samples += len(sound)
                for first_sample, frame in splitter.add(sound):
                    yield self.first_sample_s + first_sample / self.sample_rate, frame
            self._busy_s += time.perf_counter() - started

    def _fill_holes(self, song_time_s: float, block: np.ndarray) -> list[np.ndarray]:
        """The block, with silence before it if some sound went missing."""
        if self.first_sample_s is None:
            self.first_sample_s = song_time_s
        expected_s = self.first_sample_s + self._samples / self.sample_rate
        missing_s = song_time_s - expected_s
        if missing_s < SMALLEST_HOLE_S:
            return [block]
        self.holes += 1
        silence = np.zeros(round(missing_s * self.sample_rate), dtype=np.float32)
        return [silence, block]


def _peak(sound: np.ndarray) -> float:
    """The loudest moment, where 1.0 is the most the phone can record."""
    return float(np.abs(sound).max()) if len(sound) else 0.0


def load_notes(chart_path: Path) -> list[dict]:
    """The notes of the sample song."""
    return json.loads(chart_path.read_text(encoding="utf-8"))["notes"]


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    """Read a 16-bit WAV file as mono. Return (sound, sample rate)."""
    with wave.open(str(path)) as file:
        whole = np.frombuffer(file.readframes(file.getnframes()), dtype=np.int16)
        channels, sample_rate = file.getnchannels(), file.getframerate()
    sound = whole.reshape(-1, channels).mean(axis=1) / 32768
    return sound.astype(np.float32), sample_rate


def save_wav(path: Path, sound: np.ndarray, sample_rate: int) -> None:
    """Write mono sound to a 16-bit WAV file."""
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(sample_rate)
        file.writeframes((np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes())


def score_recording(notes: list[dict], path: Path) -> dict:
    """Score a recording that starts when the song does, as fast as possible."""
    sound, sample_rate = read_wav(path)
    # Silence at the end, so a note right before the end can still be heard.
    sound = np.pad(sound, (0, sample_rate // 5))
    take = Take(notes, sample_rate)
    size = sample_rate // 10  # an iPhone hands over about this much at a time
    for start in range(0, len(sound), size):
        take.add(start / sample_rate, sound[start : start + size])
    return take.finish()


def tab_lines(
    notes: list[dict], song_time_s: float, width: int = 27, seconds: float = 4.0
) -> str:
    """The tab around this moment as six lines of text. Play the notes at the |."""
    now = 5  # how many letters from the left the | is
    per_letter_s = seconds / width
    rows = [["-"] * width for _ in range(6)]
    for row in rows:
        row[now] = "|"
    for note in notes:
        column = now + round((note["start_s"] - song_time_s) / per_letter_s)
        fret = str(note["fret"])
        if 0 <= column <= width - len(fret):
            row = rows[5 - note["string"]]  # the lowest string is drawn last
            row[column : column + len(fret)] = fret
    names = "eBGDAE"
    return "\n".join(name + "".join(row) for name, row in zip(names, rows, strict=True))
