"""Devices that are unplugged while they play, and never answer again."""

import threading
import time

import numpy as np
import pytest

from apollo import audio_io, letting_go
from apollo.guitar_input import notice_new_devices
from apollo.letting_go import is_stuck, let_go


@pytest.fixture
def gone(monkeypatch):
    """A device that doesn't answer until the test is over."""
    monkeypatch.setattr(letting_go, "GIVE_UP_AFTER_S", 0.05)
    monkeypatch.setattr(letting_go, "_stuck", [])
    answers = threading.Event()
    yield answers
    answers.set()


def test_every_step_runs_even_after_a_problem() -> None:
    done = []

    def fail() -> None:
        raise OSError("the driver said no")

    let_go(fail, lambda: done.append("closed"))
    assert done == ["closed"]
    assert not is_stuck()


def test_a_device_that_is_gone_is_not_waited_for(gone) -> None:
    started = time.monotonic()
    let_go(gone.wait)
    assert time.monotonic() - started < 5
    assert is_stuck()
    gone.set()
    letting_go._stuck[0].join(5)
    assert not is_stuck()


def test_the_audio_library_is_left_alone_meanwhile(gone, monkeypatch) -> None:
    calls = []

    class Library:
        _terminate = staticmethod(lambda: calls.append("off"))
        _initialize = staticmethod(lambda: calls.append("on"))

    monkeypatch.setitem(__import__("sys").modules, "sounddevice", Library)
    let_go(gone.wait)
    notice_new_devices()
    assert calls == []
    gone.set()
    letting_go._stuck[0].join(5)
    notice_new_devices()
    assert calls == ["off", "on"]


def test_practice_notices_that_no_sound_comes_in(monkeypatch) -> None:
    monkeypatch.setattr(audio_io, "SOUND_GONE_AFTER_S", 0.05)
    audio = audio_io.PlayOnCue(44100, 2)
    block = np.zeros((4096, 1), dtype=np.float32)
    audio._on_audio(block, np.zeros((4096, 2), dtype=np.float32), 4096, None, None)
    assert len(list(audio.frames())) > 0  # it ends by itself
    assert "still plugged in" in audio.error
