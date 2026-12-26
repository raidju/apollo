"""The timing check: the math, and the whole check on a pretend sound card."""

import json
import sys
import types

import numpy as np
import pytest
from test_guitar_input import INTERFACE, PretendComputer
from test_live_practice import (
    INPUT_DELAY_S,
    OUTPUT_DELAY_S,
    CallbackStop,
    PretendSoundCard,
    play,
    wait_until,
)

from apollo.timing_check import (
    CLICK_GAP_S,
    CLICKS,
    ENOUGH_NOTES,
    FIRST_CLICK_S,
    SAMPLE_RATE,
    TimingCheck,
    click_track,
    measure,
)
from apollo.ui.api import Api

CLICK_TIMES = [FIRST_CLICK_S + i * CLICK_GAP_S for i in range(CLICKS)]
A3 = 57
HIDDEN_DELAY_S = 0.09
# A person is never exactly on the click.
WOBBLE_S = (0.02, -0.015, 0.01, 0.0, -0.02, 0.012, -0.008, 0.005)


def found(late_s: list[float | None]) -> int:
    return sum(late is not None for late in late_s)


@pytest.mark.parametrize("delay_s", [-0.1, 0.0, 0.09, 0.3])
def test_a_steady_delay_is_measured(delay_s: float) -> None:
    notes = [c + delay_s + w for c, w in zip(CLICK_TIMES, WOBBLE_S, strict=True)]
    late = measure(CLICK_TIMES, notes)
    assert found(late) == CLICKS
    assert np.median(late) == pytest.approx(delay_s, abs=0.01)


def test_missed_clicks_and_extra_notes_do_not_matter() -> None:
    notes = [c + 0.06 for c in CLICK_TIMES[2:]]
    notes += [CLICK_TIMES[0] - 0.3, CLICK_TIMES[3] + 0.25, CLICK_TIMES[5] - 0.2]
    late = measure(CLICK_TIMES, notes)
    assert late[:2] == [None, None]
    assert late[2:] == pytest.approx([0.06] * 6)


def test_notes_all_over_the_place_do_not_count() -> None:
    offsets = (-0.35, 0.3, -0.1, 0.12, 0.38, -0.22, 0.02, 0.21)
    notes = [c + o for c, o in zip(CLICK_TIMES, offsets, strict=True)]
    assert found(measure(CLICK_TIMES, notes)) < ENOUGH_NOTES


def test_no_notes() -> None:
    assert measure(CLICK_TIMES, []) == [None] * CLICKS


class PretendInterface(PretendSoundCard):
    """The same sound card, with a second plug, and speakers the mic can hear."""

    guitar_on_channel = 1
    speakers_heard = 0.0  # how loud the clicks are in the mic

    def __init__(self, channels, device=(None, None), **options) -> None:
        super().__init__(**options)
        self.device, self.channels = device, channels
        app, clicks = self._callback, click_track()[:, 0] * self.speakers_heard
        round_trip_s = INPUT_DELAY_S + OUTPUT_DELAY_S + self.hidden_delay_s
        echo = np.concatenate([np.zeros(int(round_trip_s * SAMPLE_RATE)), clicks])
        done = 0

        def with_every_channel(recorded, to_play, count, *rest) -> None:
            nonlocal done
            mic = np.zeros((count, channels[0]), dtype=np.float32)
            mic[:, self.guitar_on_channel - 1] = recorded[:, 0]
            heard = echo[done : done + count]
            mic[: len(heard)] += heard[:, None]
            done += count
            app(mic, to_play, count, *rest)

        self._callback = with_every_channel


@pytest.fixture
def sound_card(monkeypatch, tmp_path):
    """A player who plays an A on every click."""
    computer = PretendComputer()
    computer.Stream = PretendInterface
    computer.CallbackStop = CallbackStop
    monkeypatch.setitem(sys.modules, "sounddevice", computer)
    notes = [(c + w, A3) for c, w in zip(CLICK_TIMES, WOBBLE_S, strict=True)]
    monkeypatch.setattr(
        PretendSoundCard, "player", play(tmp_path, notes), raising=False
    )
    monkeypatch.setattr(PretendSoundCard, "heard", [], raising=False)
    monkeypatch.setattr(PretendSoundCard, "opened", [], raising=False)
    monkeypatch.setattr(PretendInterface, "hidden_delay_s", HIDDEN_DELAY_S)
    # It runs much faster than real time, so it has to wait there for the listener.
    monkeypatch.setattr(PretendSoundCard, "pause_at_s", CLICK_TIMES[-1] + 2.0)
    return PretendInterface


def run(check: TimingCheck) -> dict:
    check.start()
    wait_until(lambda: check.status()["finished"])
    check.stop()
    return check.status()


@pytest.mark.parametrize("speakers_heard", [0.0, 0.5])
def test_the_delay_the_driver_hides_is_measured(
    sound_card, monkeypatch, speakers_heard
) -> None:
    monkeypatch.setattr(sound_card, "speakers_heard", speakers_heard)
    saved = []
    status = run(TimingCheck(on_measured=saved.append))
    assert (status["error"], status["problem"]) == (None, None)
    assert status["latency_ms"] == pytest.approx(HIDDEN_DELAY_S * 1000, abs=15)
    assert saved == [status["latency_ms"]]
    assert found(status["late_ms"]) == CLICKS
    assert sound_card.opened[-1].closed


def test_hearing_only_the_clicks_changes_nothing(sound_card, monkeypatch) -> None:
    monkeypatch.setattr(sound_card, "speakers_heard", 0.5)
    monkeypatch.setattr(sound_card, "player", np.zeros(100, dtype=np.float32))
    saved = []
    status = run(TimingCheck(on_measured=saved.append))
    assert "0 of the 8 clicks" in status["problem"]
    assert status["latency_ms"] is None
    assert saved == []


def test_stopping_early_changes_nothing(sound_card, monkeypatch) -> None:
    monkeypatch.setattr(sound_card, "pause_at_s", 6.5)  # after enough clicks
    saved = []
    check = TimingCheck(on_measured=saved.append)
    check.start()
    wait_until(lambda: found(check.status()["late_ms"]) >= ENOUGH_NOTES)
    check.stop()
    assert saved == []


def test_an_unplugged_interface_is_explained(sound_card, monkeypatch) -> None:
    monkeypatch.setattr(sound_card, "unplug_after_s", 3.0)
    status = run(TimingCheck())
    assert "still plugged in" in status["error"]
    assert status["latency_ms"] is None


def test_no_sound_at_all_is_explained(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace())
    check = TimingCheck()
    check.start()
    assert check.status()["finished"]
    assert "Could not start the audio" in check.status()["error"]
    check.stop()


def test_the_screen_saves_it_on_the_chosen_plug(
    sound_card, monkeypatch, tmp_path
) -> None:
    monkeypatch.setattr(sound_card, "guitar_on_channel", 2)
    settings_file = tmp_path / "settings.json"
    settings_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "latency_ms": 5,
                "guitar_input": INTERFACE,
                "guitar_channel": 2,
            }
        )
    )
    api = Api(tmp_path / "songs")
    assert api.timing_status() is None
    assert api.timing_start()["error"] is None
    wait_until(lambda: api.timing_status()["finished"])
    measured = api.timing_status()["latency_ms"]
    assert measured == pytest.approx(HIDDEN_DELAY_S * 1000, abs=15)
    assert api.get_settings()["latency_ms"] == measured
    stream = sound_card.opened[-1]
    assert (stream.device, stream.channels) == ((1, None), (2, 2))
    api.timing_stop()
    assert api.timing_status() is None
