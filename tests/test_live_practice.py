"""Live play-along, run against a pretend sound card.

The pretend sound card behaves like a real one: it asks for sound in blocks on
its own thread, and what the player hears and plays comes back through the mic
one round trip later. It just runs faster than real time.
"""

import json
import sys
import threading
import time
import types

import numpy as np
import pytest
import soundfile
from test_playalong import (
    FIRST_NOTE_S,
    NOTE_GAP_S,
    RIFF,
    SAMPLE_RATE,
    chart_times,
    make_chart,
    make_recording,
)

from apollo.__main__ import main as cli_main
from apollo.live_practice import LivePractice
from apollo.store import SongStore

BLOCK = 700  # not a multiple of the frame size, on purpose
INPUT_DELAY_S = 0.05
OUTPUT_DELAY_S = 0.07


class CallbackStop(Exception):
    """Same name as in sounddevice: the callback raises it to end the stream."""


class PretendSoundCard:
    """Stands in for sounddevice.Stream."""

    player: np.ndarray  # what the player plays, on the song's clock
    hidden_delay_s = 0.0  # delay the driver doesn't admit to
    unplug_after_s: float | None = None
    pause_at_s: float | None = None
    heard: list[np.ndarray]
    opened: list["PretendSoundCard"]

    def __init__(self, samplerate, callback, finished_callback, **_options) -> None:
        self.latency = (INPUT_DELAY_S, OUTPUT_DELAY_S)
        self.closed = False
        self._rate = samplerate
        self._callback = callback
        self._finished_callback = finished_callback
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        PretendSoundCard.opened.append(self)

    def start(self) -> None:
        self._thread.start()

    def abort(self) -> None:
        self._stop.set()
        self._thread.join()

    def close(self) -> None:
        self.closed = True

    def _run(self) -> None:
        delay_s = INPUT_DELAY_S + OUTPUT_DELAY_S + self.hidden_delay_s
        mic = np.concatenate([np.zeros(int(delay_s * self._rate)), self.player])
        position = 0
        while not self._stop.is_set():
            now_s = position / self._rate
            if self.unplug_after_s is not None and now_s > self.unplug_after_s:
                break
            if self.pause_at_s is not None and now_s > self.pause_at_s:
                self._stop.wait()
                break
            block = mic[position : position + BLOCK]
            recorded = np.zeros((BLOCK, 1), dtype=np.float32)
            recorded[: len(block), 0] = block
            to_play = np.full((BLOCK, 2), np.nan, dtype=np.float32)
            position += BLOCK
            try:
                self._callback(recorded, to_play, BLOCK, None, None)
            except CallbackStop:
                break
            finally:
                self.heard.append(to_play)
        self._finished_callback()


@pytest.fixture
def sound_card(monkeypatch, tmp_path):
    """Install the pretend sound card, with a player who plays the riff perfectly."""
    fake = types.SimpleNamespace(Stream=PretendSoundCard, CallbackStop=CallbackStop)
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    monkeypatch.setattr(
        PretendSoundCard, "player", play(tmp_path, chart_times()), raising=False
    )
    monkeypatch.setattr(PretendSoundCard, "heard", [], raising=False)
    monkeypatch.setattr(PretendSoundCard, "opened", [], raising=False)
    return PretendSoundCard


@pytest.fixture
def backing(tmp_path):
    """A stereo backing track that ends 0.1 s after the last chart note starts."""
    length_s = FIRST_NOTE_S + (len(RIFF) - 1) * NOTE_GAP_S + 0.1
    path = tmp_path / "backing.wav"
    noise = np.random.default_rng(3).uniform(
        -0.5, 0.5, (int(length_s * SAMPLE_RATE), 2)
    )
    soundfile.write(str(path), noise, SAMPLE_RATE, subtype="FLOAT")
    return path


def play(tmp_path, notes: list[tuple[float, int]]) -> np.ndarray:
    path = tmp_path / "player.wav"
    make_recording(path, notes)
    return soundfile.read(str(path), dtype="float32")[0]


def run_to_end(practice: LivePractice) -> dict:
    assert practice.start() is None
    wait_until(lambda: practice.status()["finished"])
    return practice.stop()


def wait_until(condition) -> None:
    deadline = time.monotonic() + 30
    while not condition():
        assert time.monotonic() < deadline, "took too long"
        time.sleep(0.005)


def grades(status: dict) -> list[str]:
    return [result["grade"] for result in status["score"]["results"]]


def test_playing_in_time_with_the_track_is_all_perfect(sound_card, backing) -> None:
    status = run_to_end(LivePractice(make_chart(RIFF), backing))
    assert grades(status) == ["perfect"] * len(RIFF)  # including the very last note
    assert status["score"]["mean_abs_timing_ms"] < 20
    assert status["score"]["extra_notes"] == 0
    assert status["error"] is None
    json.dumps(status)  # plain data, ready for any screen


def test_the_backing_track_is_played_unchanged_then_silence(
    sound_card, backing
) -> None:
    run_to_end(LivePractice(make_chart(RIFF), backing))
    heard = np.concatenate(sound_card.heard)
    track = soundfile.read(str(backing), dtype="float32")[0]
    np.testing.assert_array_equal(heard[: len(track)], track)
    assert not heard[len(track) :].any()


def test_latency_setting_removes_a_delay_the_driver_hides(
    sound_card, backing, monkeypatch
) -> None:
    monkeypatch.setattr(sound_card, "hidden_delay_s", 0.09)
    late = run_to_end(LivePractice(make_chart(RIFF), backing))
    assert "perfect" not in grades(late)

    fixed = run_to_end(LivePractice(make_chart(RIFF), backing, latency_ms=90))
    assert grades(fixed) == ["perfect"] * len(RIFF)


def test_last_note_is_graded_with_the_largest_latency(
    sound_card, backing, monkeypatch
) -> None:
    monkeypatch.setattr(sound_card, "hidden_delay_s", 0.5)
    status = run_to_end(LivePractice(make_chart(RIFF), backing, latency_ms=500))
    assert grades(status) == ["perfect"] * len(RIFF)


def test_stopping_early_does_not_count_the_rest_as_misses(
    sound_card, backing, monkeypatch
) -> None:
    monkeypatch.setattr(sound_card, "pause_at_s", 2.5)
    practice = LivePractice(make_chart(RIFF), backing)
    practice.start()
    wait_until(lambda: len(grades(practice.status())) >= 4)
    status = practice.stop()

    assert set(grades(status)) == {"perfect"}
    assert len(grades(status)) < len(RIFF)
    assert status["finished"]
    assert status["error"] is None
    assert all(stream.closed for stream in sound_card.opened)


def test_the_same_run_can_start_again_for_a_loop(sound_card, backing) -> None:
    practice = LivePractice(make_chart(RIFF), backing)
    for _ in range(3):
        assert grades(run_to_end(practice)) == ["perfect"] * len(RIFF)
    assert all(stream.closed for stream in sound_card.opened)


def test_closing_the_app_does_not_wait_for_practice(sound_card, backing) -> None:
    practice = LivePractice(make_chart(RIFF), backing)
    assert practice.start() is None
    practice.stop()
    # Only daemon threads let Python exit while they are still running.
    assert practice._listener.daemon


def test_unplugging_mid_song_is_reported(sound_card, backing, monkeypatch) -> None:
    monkeypatch.setattr(sound_card, "unplug_after_s", 2.0)
    status = run_to_end(LivePractice(make_chart(RIFF), backing))
    assert "plugged in" in status["error"]
    assert "miss" not in grades(status)


def test_no_microphone_gives_a_message_not_a_crash(
    sound_card, backing, monkeypatch, caplog
) -> None:
    def refuse(self) -> None:
        raise OSError("no default input device")

    monkeypatch.setattr(sound_card, "start", refuse)
    practice = LivePractice(make_chart(RIFF), backing)
    assert "Could not start the audio. Check that a mic" in practice.start()
    assert "no default input device" in caplog.text
    assert practice.stop()["finished"]


def test_practice_and_latency_commands(
    sound_card, backing, tmp_path, monkeypatch, capsys
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sound_card, "hidden_delay_s", 0.09)
    song = tmp_path / "songs" / "riff"
    (song / "chart").mkdir(parents=True)
    (song / "backing").mkdir()
    (song / "chart" / "guitar.json").write_text(json.dumps(make_chart(RIFF)))
    backing.rename(song / "backing" / "guitar.wav")

    assert cli_main(["practice", "riff"]) == 0
    printed = capsys.readouterr().out
    assert "Perfect:  0.0%" in printed
    suggested = printed.strip().split()[-1]
    assert float(suggested) == pytest.approx(90, abs=15)

    assert cli_main(["latency", suggested]) == 0
    assert cli_main(["practice", "riff"]) == 0
    assert "Perfect:  100.0%" in capsys.readouterr().out

    runs = SongStore(tmp_path / "songs").read_history("riff")["runs"]
    assert [run["perfect_pct"] for run in runs] == [0.0, 100.0]
    assert all(run["finished"] for run in runs)

    assert cli_main(["practice", "nope"]) == 1


def test_the_command_says_how_to_tune_for_a_low_song(
    sound_card, backing, tmp_path, monkeypatch, capsys
) -> None:
    song = tmp_path / "songs" / "low"
    (song / "chart").mkdir(parents=True)
    (song / "backing").mkdir()
    chart = make_chart(RIFF) | {"tuning": [38, 45, 50, 55, 59, 64]}
    (song / "chart" / "guitar.json").write_text(json.dumps(chart))
    backing.rename(song / "backing" / "guitar.wav")

    monkeypatch.chdir(tmp_path)
    assert cli_main(["practice", "low"]) == 0
    assert "Tune your guitar to Drop D: D A D G B E" in capsys.readouterr().out


def test_the_command_refuses_what_it_cannot_do(
    sound_card, backing, tmp_path, monkeypatch, capsys
) -> None:
    song = tmp_path / "songs" / "empty"
    (song / "chart").mkdir(parents=True)
    (song / "backing").mkdir()
    (song / "chart" / "guitar.json").write_text(json.dumps(make_chart([])))
    backing.rename(song / "backing" / "guitar.wav")
    monkeypatch.chdir(tmp_path)

    # Without --hands-free the song would play at full speed anyway.
    with pytest.raises(SystemExit):
        cli_main(["practice", "empty", "--speed", "70"])
    assert "--hands-free" in capsys.readouterr().err

    assert cli_main(["practice", "empty"]) == 1
    assert "no notes to practice" in capsys.readouterr().out
    assert sound_card.opened == []
