"""A recorded guitar in place of the mic, on a pretend sound card that has no mic."""

import json
import sys
import time
import types

import numpy as np
import pytest
import soundfile
from test_live_practice import (
    CallbackStop,
    PretendSoundCard,
    backing,  # noqa: F401 - a fixture
    grades,
    play,
    run_to_end,
    wait_until,
)
from test_playalong import RIFF, SAMPLE_RATE, chart_times, make_chart, make_recording

from apollo.__main__ import main as cli_main
from apollo.live_hands_free import LiveHandsFree
from apollo.live_practice import LivePractice
from apollo.onsets import PlayedEvent
from apollo.practice import Section
from apollo.recorded_guitar import find_shift_s, load_guitar, load_in_step


class SpeakersOnly(PretendSoundCard):
    """Stands in for sounddevice.OutputStream."""

    player = np.zeros(0, dtype=np.float32)

    def __init__(self, samplerate, callback, finished_callback, channels, **_options):
        app_audio = callback.__self__._on_audio.__self__

        def without_mic(_recorded, to_play, count, now, status) -> None:
            # Wait for the app to catch up, or it would hear minutes of silence.
            while app_audio._recorded.qsize() > 2 and not self._stop.is_set():
                time.sleep(0.0002)
            callback(to_play, count, now, status)

        super().__init__(samplerate, without_mic, finished_callback)
        self.latency = 0.07


def no_mic(**_options):
    raise OSError("no default input device")


@pytest.fixture(autouse=True)
def speakers(monkeypatch):
    fake = types.SimpleNamespace(
        Stream=no_mic, OutputStream=SpeakersOnly, CallbackStop=CallbackStop
    )
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    monkeypatch.setattr(PretendSoundCard, "heard", [], raising=False)
    monkeypatch.setattr(PretendSoundCard, "opened", [], raising=False)
    return SpeakersOnly


def test_it_scores_like_a_live_player_and_is_heard(tmp_path, backing) -> None:  # noqa: F811
    guitar = play(tmp_path, chart_times())
    # The latency setting is for the mic, so it must not matter here.
    practice = LivePractice(make_chart(RIFF), backing, latency_ms=200, recording=guitar)
    status = run_to_end(practice)
    assert grades(status) == ["perfect"] * len(RIFF)
    assert status["error"] is None
    assert status["from_recording"]

    heard = np.concatenate(PretendSoundCard.heard)[: SAMPLE_RATE * 3]
    track = soundfile.read(str(backing), dtype="float32")[0][: len(heard)]
    both = np.clip((track + guitar[: len(heard), None]) * 0.7, -1, 1)
    np.testing.assert_allclose(heard, both, atol=1e-6)

    assert grades(run_to_end(practice)) == ["perfect"] * len(RIFF)  # a loop


@pytest.mark.parametrize("moved_s", [1.3, -0.45])
def test_a_recording_that_starts_at_another_time_is_lined_up(
    tmp_path,
    backing,  # noqa: F811
    moved_s,
) -> None:
    path = tmp_path / "guitar.wav"
    make_recording(path, [(at_s + moved_s, midi) for at_s, midi in chart_times()])
    recording = load_in_step(path, make_chart(RIFF), backing)
    status = run_to_end(LivePractice(make_chart(RIFF), backing, recording=recording))
    assert grades(status) == ["perfect"] * len(RIFF)


def test_the_wrong_song_is_refused() -> None:
    played = [PlayedEvent(0.31 * i, 41 + i * 5 % 13, 1.0) for i in range(12)]
    with pytest.raises(ValueError, match="this song"):
        find_shift_s(make_chart(RIFF)["notes"], played)
    with pytest.raises(ValueError, match="this song"):
        find_shift_s(make_chart(RIFF)["notes"], [])


def test_a_repeating_riff_is_moved_as_little_as_possible() -> None:
    chart = make_chart([40, 43, 45, 47] * 6)
    played = [
        PlayedEvent(note["start_s"] + 0.1, note["midi"], 1.0)
        for note in chart["notes"][:8]
    ]
    assert find_shift_s(chart["notes"], played) == pytest.approx(-0.1)


def test_other_sample_rates_are_converted(tmp_path) -> None:
    path = tmp_path / "phone.wav"
    tone = np.sin(2 * np.pi * 440 * np.arange(48000) / 48000)
    soundfile.write(str(path), np.stack([tone, tone], axis=1) * 0.5, 48000)
    guitar = load_guitar(path, 44100)
    assert guitar.ndim == 1
    assert len(guitar) == pytest.approx(44100, abs=50)
    peak_hz = np.abs(np.fft.rfft(guitar)).argmax() * 44100 / len(guitar)
    assert peak_hz == pytest.approx(440, abs=1.5)


def test_hands_free_starts_on_the_recordings_first_note(tmp_path) -> None:
    guitar = play(tmp_path, [(at_s + 1.1, midi) for at_s, midi in chart_times()])
    track = np.zeros((6 * SAMPLE_RATE, 2), dtype=np.float32)
    practice = LiveHandsFree(
        make_chart(RIFF),
        Section(0.0, 6.0),
        lambda _speed: (track, SAMPLE_RATE),
        load_recording=lambda _rate: guitar,
    )
    assert practice.start() is None
    wait_until(lambda: practice.status()["finished"])
    status = practice.stop()
    assert status["score"]["perfect_pct"] == 100
    assert status["from_recording"]


def test_hands_free_ends_when_the_recording_runs_out(tmp_path) -> None:
    """Nobody is left to play the next note, so it must not wait for one forever."""
    first_notes = [(at_s, midi) for at_s, midi in chart_times()][:3]
    guitar = play(tmp_path, first_notes)
    track = np.zeros((6 * SAMPLE_RATE, 2), dtype=np.float32)
    practice = LiveHandsFree(
        make_chart(RIFF),
        Section(0.0, 6.0),
        lambda _speed: (track, SAMPLE_RATE),
        load_recording=lambda _rate: guitar,
    )
    assert practice.start() is None
    wait_until(lambda: practice.status()["finished"])
    status = practice.stop()
    assert status["error"] is None
    assert status["stops"] == 1
    assert status["first_try_hit_pct"] == 100  # only the notes it got to


def test_a_missing_recording_is_not_blamed_on_the_mic() -> None:
    track = np.zeros((SAMPLE_RATE, 2), dtype=np.float32)
    practice = LiveHandsFree(
        make_chart(RIFF),
        Section(0.0, 6.0),
        lambda _speed: (track, SAMPLE_RATE),
        load_recording=lambda rate: load_guitar("nope.wav", rate),
    )
    message = practice.start()
    assert "There is no file" in message
    assert "mic" not in message


def test_the_command(tmp_path, backing, monkeypatch, capsys) -> None:  # noqa: F811
    monkeypatch.chdir(tmp_path)
    song = tmp_path / "songs" / "riff"
    (song / "chart").mkdir(parents=True)
    (song / "backing").mkdir()
    (song / "chart" / "guitar.json").write_text(json.dumps(make_chart(RIFF)))
    backing.rename(song / "backing" / "guitar.wav")
    make_recording(tmp_path / "us.wav", [(t + 0.8, midi) for t, midi in chart_times()])

    assert cli_main(["practice", "riff", "--recording", "us.wav"]) == 0
    printed = capsys.readouterr().out
    assert "a recorded guitar, not a live one" in printed
    assert "Perfect:  100.0%" in printed
    assert not (song / "history.json").exists()

    assert cli_main(["practice", "riff", "--recording", "nope.wav"]) == 1
    assert "There is no file" in capsys.readouterr().out
