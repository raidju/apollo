"""Choosing the guitar input, with pretend devices like a Windows laptop's."""

import sys
import types

import numpy as np
import pytest

from apollo.guitar_input import (
    GuitarInput,
    InputMeters,
    InputNotFoundError,
    find_input,
)
from apollo.live_tuner import LiveTuner
from apollo.settings import Settings, load_settings, save_settings
from apollo.ui.api import Api

INTERFACE = "Microphone (Scarlett 2i2 USB Audio Device)"
LAPTOP = "Microphone Array (Realtek)"
BLOCK = 441


class PortAudioError(Exception):
    """Same name as in sounddevice."""


class PretendInput:
    """Stands in for sounddevice.InputStream. The test sends the sound."""

    broken: set[int]
    opened: list["PretendInput"]

    def __init__(self, device, channels, samplerate, callback, **_options) -> None:
        if device in self.broken:
            raise PortAudioError("Device unavailable")
        self.device, self.channels = device, channels
        self.is_on = False
        self._callback = callback
        PretendInput.opened.append(self)

    def start(self) -> None:
        self.is_on = True

    def stop(self) -> None:
        self.is_on = False

    def close(self) -> None:
        self.is_on = False

    def hear(self, *loudness: float) -> None:
        """Send one block, with how loud each channel is."""
        block = np.zeros((BLOCK, self.channels), dtype=np.float32)
        block[::2] = loudness
        self._callback(block, BLOCK, None, None)


class PretendComputer:
    """The parts of sounddevice that list devices."""

    PortAudioError = PortAudioError
    InputStream = PretendInput

    def __init__(self) -> None:
        self.default = types.SimpleNamespace(hostapi=0)
        self.default_name: str | None = LAPTOP
        self.plugged_in = [
            ("Microsoft Sound Mapper - Input", 0, 2),
            (INTERFACE[:31], 0, 2),  # this audio system cuts names off
            (LAPTOP, 0, 2),
            ("Speakers", 0, 0),
            (INTERFACE, 1, 2),
            (LAPTOP, 1, 2),
        ]
        self._initialize()

    def _terminate(self) -> None:
        self._known = []

    def _initialize(self) -> None:
        self._known = list(self.plugged_in)  # what is plugged in later isn't noticed

    def unplug(self, name: str) -> None:
        self.plugged_in = [d for d in self.plugged_in if d[0] not in name]

    def query_devices(self, kind=None):
        devices = [
            {
                "index": i,
                "name": name,
                "hostapi": system,
                "max_input_channels": channels,
                "default_samplerate": 44100.0,
            }
            for i, (name, system, channels) in enumerate(self._known)
        ]
        if kind is None:
            return devices
        for device in devices:
            if device["name"] == self.default_name:
                return device
        raise PortAudioError("No default input")


@pytest.fixture
def computer(monkeypatch) -> PretendComputer:
    monkeypatch.setattr(PretendInput, "broken", set(), raising=False)
    monkeypatch.setattr(PretendInput, "opened", [], raising=False)
    computer = PretendComputer()
    monkeypatch.setitem(sys.modules, "sounddevice", computer)
    return computer


def test_each_input_is_listed_once_with_its_full_name(computer) -> None:
    meters = InputMeters()
    meters.open()
    inputs = meters.levels()
    assert [i["name"] for i in inputs] == [INTERFACE, LAPTOP]
    assert [i["is_default"] for i in inputs] == [False, True]


def test_the_bar_of_the_guitar_jumps_and_falls(computer) -> None:
    meters = InputMeters()
    meters.open()
    interface, laptop = PretendInput.opened
    interface.hear(0.4, 0.0)
    laptop.hear(0.002, 0.002)
    guitar, room = (i["level"] for i in meters.levels())
    assert guitar > 0.8
    assert room < 0.1
    for _ in range(100):  # a second of silence
        interface.hear(0.0, 0.0)
    assert meters.levels()[0]["level"] < 0.1


def test_the_second_plug_is_found_by_playing(computer) -> None:
    meters = InputMeters()
    meters.open()
    interface, laptop = PretendInput.opened
    interface.hear(0.001, 0.3)
    laptop.hear(0.2, 0.25)  # both channels of a laptop mic hear the same
    assert meters.choice(INTERFACE) == GuitarInput(INTERFACE, 2)
    assert meters.choice(LAPTOP) == GuitarInput(LAPTOP, 1)


def test_an_input_that_is_in_use_does_not_stop_the_others(computer) -> None:
    PretendInput.broken.add(1)
    meters = InputMeters()
    meters.open()
    assert [i["works"] for i in meters.levels()] == [False, True]


def test_closing_turns_every_input_off(computer) -> None:
    meters = InputMeters()
    meters.open()
    meters.close()
    assert not any(stream.is_on for stream in PretendInput.opened)
    assert meters.levels() == []


def test_no_input_at_all_says_what_to_do(computer) -> None:
    computer.plugged_in = [("Speakers", 0, 0)]
    with pytest.raises(InputNotFoundError, match="Plug one in"):
        InputMeters().open()


def test_the_choice_is_found_by_name_after_the_numbers_change(computer) -> None:
    assert find_input(GuitarInput(INTERFACE)) == 1
    computer.plugged_in.insert(0, ("Webcam", 0, 1))
    computer._initialize()
    assert find_input(GuitarInput(INTERFACE)) == 2


def test_no_choice_is_the_default_input(computer) -> None:
    assert find_input(GuitarInput()) is None


def test_an_interface_plugged_in_late_is_found(computer) -> None:
    everything = computer.plugged_in
    computer.unplug(INTERFACE)
    computer._initialize()
    computer.plugged_in = everything
    assert find_input(GuitarInput(INTERFACE)) == 1


def test_an_interface_on_another_port_is_the_same_one(computer) -> None:
    computer.plugged_in[1] = ("Microphone (2- Scarlett)", 0, 2)
    computer._initialize()
    assert find_input(GuitarInput("Microphone (Scarlett)")) == 1


def test_an_unplugged_guitar_is_named(computer) -> None:
    computer.unplug(INTERFACE)
    computer._initialize()
    with pytest.raises(InputNotFoundError, match="Scarlett 2i2.*isn't connected"):
        find_input(GuitarInput(INTERFACE))
    with pytest.raises(InputNotFoundError, match="no input 3"):
        find_input(GuitarInput(LAPTOP, 3))


def test_the_tuner_listens_to_the_chosen_plug(computer) -> None:
    tuner = LiveTuner()
    assert tuner.start(GuitarInput(INTERFACE, 2)) is None
    stream = PretendInput.opened[-1]
    assert (stream.device, stream.channels) == (1, 2)
    stream.hear(0.0, 0.5)
    assert max(tuner._buffer) == 0.5
    tuner.stop()
    computer.unplug(INTERFACE)
    computer._initialize()
    assert "isn't connected" in tuner.start(GuitarInput(INTERFACE, 2))
    assert not tuner.running


def test_the_choice_is_saved(tmp_path) -> None:
    path = tmp_path / "settings.json"
    path.write_text('{"schema_version": 1, "latency_ms": 5}')  # from an older Apollo
    assert load_settings(path).guitar() == GuitarInput()
    assert not load_settings(path).guitar_asked
    save_settings(Settings(guitar_input=INTERFACE, guitar_channel=2), path)
    assert load_settings(path).guitar() == GuitarInput(INTERFACE, 2)


def test_picking_on_the_screen(computer, tmp_path) -> None:
    api = Api(tmp_path / "songs")
    assert len(api.inputs_open()["inputs"]) == 2
    PretendInput.opened[0].hear(0.0, 0.3)
    settings = api.inputs_pick(INTERFACE)
    assert (settings["guitar_input"], settings["guitar_channel"]) == (INTERFACE, 2)
    assert settings["guitar_asked"]
    assert not any(stream.is_on for stream in PretendInput.opened)
    assert api.inputs_levels() == {"inputs": []}

    api.inputs_open()
    assert "error" in api.inputs_pick("Something else")
    assert api.tuner_start() == {"error": None}
    on = [stream.device for stream in PretendInput.opened if stream.is_on]
    assert on == [1]  # only the tuner, on the interface
    api._shutdown()


def test_picking_the_same_input_in_silence_keeps_the_plug(computer, tmp_path) -> None:
    api = Api(tmp_path / "songs")
    on_another_port = INTERFACE.replace("(", "(2- ")
    api._save_guitar(GuitarInput(on_another_port, 2))
    api.inputs_open()
    assert api.inputs_pick(INTERFACE)["guitar_channel"] == 2

    api.inputs_open()
    PretendInput.opened[-2].hear(0.3, 0.0)
    assert api.inputs_pick(INTERFACE)["guitar_channel"] == 1  # it was moved

    api._save_guitar(GuitarInput(INTERFACE, 2))
    api.inputs_open()
    assert api.inputs_pick(LAPTOP)["guitar_channel"] == 1


def test_the_tuner_closes_a_recording_first(computer, tmp_path) -> None:
    """Looking for the guitar can restart the audio library, with nothing else open."""
    api = Api(tmp_path / "songs")
    closed = []
    api._player = types.SimpleNamespace(close=lambda: closed.append(True))
    assert api.tuner_start() == {"error": None}
    assert closed == [True]
    assert api._player is None
    api._shutdown()


def test_what_is_plugged_in_later_counts_the_next_time(computer, tmp_path) -> None:
    """Also without a chosen input, and for headphones, which nobody picks in Apollo."""
    api = Api(tmp_path / "songs")
    computer.plugged_in.append(("Headphones", 0, 0))

    def known() -> list[str]:
        return [d["name"] for d in computer.query_devices()]

    assert "Headphones" not in known()
    api.tuner_start()
    assert "Headphones" in known()

    computer.unplug("Headphones")
    api.tuner_start()  # it is open already, so the audio library must be left alone
    assert "Headphones" in known()
    api._shutdown()
