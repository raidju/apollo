"""Hands-free practice run live, against the pretend sound card from test_live_practice.

The mic hears a recording made up front, on its own clock: the player starts
when they like, stops, and starts again.
"""

import json
import sys
import time
import types

import numpy as np
import pytest
import soundfile
from test_live_practice import (
    INPUT_DELAY_S,
    OUTPUT_DELAY_S,
    CallbackStop,
    PretendSoundCard,
    play,
    wait_until,
)
from test_playalong import FIRST_NOTE_S, NOTE_GAP_S, RIFF, SAMPLE_RATE, make_chart

from apollo.__main__ import main as cli_main
from apollo.live_hands_free import LiveHandsFree
from apollo.practice import Section

ROUND_TRIP_S = INPUT_DELAY_S + OUTPUT_DELAY_S
SONG_END_S = FIRST_NOTE_S + len(RIFF) * NOTE_GAP_S
SECTION = Section(FIRST_NOTE_S, SONG_END_S)


class PatientSoundCard(PretendSoundCard):
    """Waits for the app to catch up, so the music starts as soon as it would live."""

    def __init__(self, *args, callback, **options) -> None:
        app_audio = callback.__self__

        def when_caught_up(*block) -> None:
            while app_audio._recorded.qsize() > 2 and not self._stop.is_set():
                time.sleep(0.0002)
            callback(*block)

        super().__init__(*args, callback=when_caught_up, **options)


@pytest.fixture
def sound_card(monkeypatch):
    fake = types.SimpleNamespace(Stream=PatientSoundCard, CallbackStop=CallbackStop)
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    monkeypatch.setattr(PretendSoundCard, "heard", [], raising=False)
    monkeypatch.setattr(PretendSoundCard, "opened", [], raising=False)
    return PretendSoundCard


@pytest.fixture
def track() -> np.ndarray:
    """A stereo backing track of noise, so any moment of it can be recognized."""
    samples = int(SONG_END_S * SAMPLE_RATE)
    return np.random.default_rng(3).uniform(-0.5, 0.5, (samples, 2)).astype(np.float32)


def riff_from(start_at_s: float, first: int = 0, last: int = len(RIFF)):
    """Notes first to last of the riff, in time, starting at this moment."""
    return [
        (start_at_s + i * NOTE_GAP_S, midi) for i, midi in enumerate(RIFF[first:last])
    ]


def run(practice: LiveHandsFree) -> dict:
    assert practice.start() is None
    wait_until(lambda: practice.status()["finished"])
    return practice.stop()


def test_the_song_comes_in_on_the_first_note_and_in_step(
    sound_card, track, tmp_path, monkeypatch
) -> None:
    started_at_s = 1.7
    monkeypatch.setattr(
        sound_card, "player", play(tmp_path, riff_from(started_at_s)), raising=False
    )
    status = run(
        LiveHandsFree(make_chart(RIFF), SECTION, lambda _speed: (track, SAMPLE_RATE))
    )
    assert status["error"] is None
    assert status["score"]["perfect_pct"] == 100
    assert (status["stops"], status["go_backs"]) == (0, 0)
    json.dumps(status)  # plain data, ready for any screen

    # Quiet until the note is heard, which takes one round trip and then a moment.
    heard = np.concatenate(sound_card.heard)
    first_sound = int(np.flatnonzero(np.abs(heard).max(axis=1))[0])
    joined_after_s = first_sound / SAMPLE_RATE - started_at_s
    assert ROUND_TRIP_S < joined_after_s < ROUND_TRIP_S + 0.2, joined_after_s

    # Which moment of the song came out one second after the player's first note?
    # It should be the moment one second after the song's first note.
    played = heard[round((started_at_s + 1) * SAMPLE_RATE) :][:500, 0]
    matches = np.correlate(track[:, 0], played, mode="valid")
    song_time_s = int(matches.argmax()) / SAMPLE_RATE
    assert song_time_s == pytest.approx(FIRST_NOTE_S + 1, abs=0.02)


def test_stopping_makes_it_wait_and_playing_again_finishes_the_song(
    sound_card, track, tmp_path, monkeypatch
) -> None:
    chart = make_chart(RIFF)
    practice = LiveHandsFree(chart, SECTION, lambda _speed: (track, SAMPLE_RATE))
    # Play 9 notes, stop for 3 seconds, and play again from where it went back to.
    first_missed_s = FIRST_NOTE_S + 9 * NOTE_GAP_S
    pieces = practice.status()["pieces"]
    back_to_s = next(p["start_s"] for p in pieces if p["end_s"] > first_missed_s)
    back_to = round((back_to_s - FIRST_NOTE_S) / NOTE_GAP_S)
    notes = riff_from(1.0, 0, 9) + riff_from(1.0 + 9 * NOTE_GAP_S + 3, back_to)
    monkeypatch.setattr(sound_card, "player", play(tmp_path, notes), raising=False)

    status = run(practice)
    assert status["stops"] == 1
    assert status["score"]["perfect_pct"] == 100
    assert len(status["score"]["results"]) == len(RIFF)

    # It was quiet while it waited.
    waiting_from_s = 1.0 + 9 * NOTE_GAP_S + 1.2 + 0.4
    heard = np.concatenate(sound_card.heard)
    waiting = heard[int(waiting_from_s * SAMPLE_RATE) :][: SAMPLE_RATE // 2]
    assert not waiting.any()


def test_a_hidden_delay_is_taken_out(sound_card, track, tmp_path, monkeypatch) -> None:
    """The song is started early enough to be heard in step with the player."""
    monkeypatch.setattr(
        sound_card, "player", play(tmp_path, riff_from(1.0)), raising=False
    )
    starts = {}
    for latency_ms in (0, 90):
        sound_card.heard.clear()
        run(
            LiveHandsFree(
                make_chart(RIFF),
                SECTION,
                lambda _speed: (track, SAMPLE_RATE),
                latency_ms=latency_ms,
            )
        )
        # Find which moment of the song was playing two seconds in.
        played = np.concatenate(sound_card.heard)[2 * SAMPLE_RATE :][:500, 0]
        matches = np.correlate(track[:, 0], played, mode="valid")
        starts[latency_ms] = int(matches.argmax()) / SAMPLE_RATE
    assert starts[90] - starts[0] == pytest.approx(0.09, abs=0.02)


def test_a_speed_that_cannot_be_made_is_reported(
    sound_card, track, tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(
        sound_card, "player", play(tmp_path, riff_from(1.0)), raising=False
    )

    def load(speed_pct: int):
        if speed_pct != 100:
            raise OSError("disk full")
        return track, SAMPLE_RATE

    practice = LiveHandsFree(make_chart(RIFF), SECTION, load)
    assert practice.start() is None
    practice.set_speed(70)
    wait_until(lambda: practice.status()["finished"])
    assert "disk full" in practice.stop()["error"]


def test_closing_the_app_does_not_wait_for_practice(
    sound_card, track, tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(
        sound_card, "player", play(tmp_path, riff_from(1.0)), raising=False
    )
    practice = LiveHandsFree(
        make_chart(RIFF), SECTION, lambda _speed: (track, SAMPLE_RATE)
    )
    assert practice.start() is None
    # Only daemon threads let Python exit while they are still running.
    app_threads = [practice._listener, practice._track_maker]
    practice.stop()  # before the check, so a failure can't leave the test run hanging
    assert all(thread.daemon for thread in app_threads)


def test_no_microphone_gives_a_message_not_a_crash(
    sound_card, track, monkeypatch, caplog
) -> None:
    def refuse(self) -> None:
        raise OSError("no default input device")

    monkeypatch.setattr(sound_card, "start", refuse)
    practice = LiveHandsFree(
        make_chart(RIFF), SECTION, lambda _speed: (track, SAMPLE_RATE)
    )
    assert "Could not start the audio. Check that a mic" in practice.start()
    assert "no default input device" in caplog.text
    assert practice.status()["finished"]
    assert practice.stop()["finished"]


def test_the_command(sound_card, track, tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sound_card, "player", play(tmp_path, riff_from(1.0)), raising=False
    )
    song = tmp_path / "songs" / "riff"
    (song / "chart").mkdir(parents=True)
    (song / "backing").mkdir()
    (song / "chart" / "guitar.json").write_text(json.dumps(make_chart(RIFF)))
    soundfile.write(str(song / "backing" / "guitar.wav"), track, SAMPLE_RATE)

    assert cli_main(["practice", "riff", "--hands-free"]) == 0
    printed = capsys.readouterr().out
    assert "Play the first note to start" in printed
    assert "Perfect:  100.0%" in printed

    saved = json.loads((song / "history.json").read_text())["runs"][0]
    assert (saved["hit_pct"], saved["speed_pct"], saved["start_s"]) == (100, 100, 0)
    assert saved["finished"]
    assert not saved["waited"]
