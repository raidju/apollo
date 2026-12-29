"""Presses the app's buttons, with a pretend phone in place of the real sound."""

import asyncio
import os
import sys
import types

os.environ["TOGA_BACKEND"] = "toga_dummy"

import pytest
from apollo_iphone import take as takes
from apollo_iphone.app import ApolloTest


class PretendAudio:
    """Hands over the sample guitar much faster than real time."""

    guitar = None
    cut_off_after_s = 1000.0

    def __init__(self, on_block):
        self.on_block = on_block
        self.sample_rate = 44100
        self.details = {"mic": ["Pretend mic"], "sound_from": ["Pretend headphones"]}
        self.at = 0

    def prepare(self):
        return self.sample_rate

    def start(self, song=None):
        self.song = song

    @property
    def running(self):
        return self.at / 44100 < self.cut_off_after_s

    def song_time_s(self):
        self.step()
        return self.at / 44100

    def step(self):
        block = self.guitar[self.at : self.at + 88200]
        if len(block):
            self.on_block(self.at / 44100, block)
        self.at += 88200

    def stop(self):
        self.stopped = True


@pytest.fixture
def app(monkeypatch, tmp_path, resources):
    module = types.ModuleType("apollo_iphone.ios_audio")
    module.PhoneAudio = PretendAudio
    module.SoundError = type("SoundError", (Exception,), {})
    module.ask_for_mic = lambda on_answer: on_answer(True)
    monkeypatch.setitem(sys.modules, "apollo_iphone.ios_audio", module)
    monkeypatch.setattr("apollo_iphone.app.UPDATE_EVERY_S", 0.001)
    PretendAudio.guitar = takes.read_wav(resources / "guitar.wav")[0]
    monkeypatch.setattr(ApolloTest, "_folder", lambda self: tmp_path)
    app = ApolloTest("Apollo Test", "io.github.singularety.apollo-iphone")
    app.folder = tmp_path
    app.fake = module
    return app


def run(coroutine):
    return asyncio.new_event_loop().run_until_complete(coroutine)


def test_playing_gives_a_score_and_saves_it(app):
    run(app.press_play(None))
    assert "Notes reached: 66 of 66" in app.result.text
    assert app.last_result["hit_pct"] > 95
    assert len(list(app.folder.glob("take-*.wav"))) == 1
    assert len(list(app.folder.glob("take-*.json"))) == 1
    assert app.play_button.text == "Play sample song"
    assert app.tuner_button.enabled


def test_fixing_the_timing_is_remembered(app):
    app.last_result = {"usual_timing_error_ms": 42.5}
    app.press_delay(None)
    assert app.delay_ms == 42.5
    assert app._load_delay() == 42.5
    app.press_delay(None)
    assert app.delay_ms == 85.0


def test_headphones_coming_out_is_shown(app, monkeypatch):
    monkeypatch.setattr(PretendAudio, "cut_off_after_s", 10.0)
    run(app.press_play(None))
    assert "The phone stopped the sound" in app.result.text


def test_saying_no_to_the_mic_explains_what_to_do(app):
    app.fake.ask_for_mic = lambda on_answer: on_answer(False)
    run(app.press_play(None))
    assert "Turn on the mic in Settings" in app.result.text
    assert app.audio is None


def test_the_tuner_stops_when_asked(app):
    async def use_tuner():
        tuning = asyncio.ensure_future(app.press_tuner(None))
        while app.audio is None:
            await asyncio.sleep(0)
        for _ in range(2):
            app.audio.step()
        await asyncio.sleep(0.05)
        await app.press_tuner(None)
        await tuning

    run(use_tuner())
    assert app.audio is None
    assert app.tuner_note.text == "-"
    assert app.tuner_button.text == "Start tuner"


def test_the_speed_check_works_without_a_mic(app):
    run(app.press_check(None))
    assert "Recording scored" in app.result.text
