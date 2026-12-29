"""
Which input is the guitar: lists the computer's inputs, shows how loud each one
is, and finds the chosen one again later.

InputMeters is for the "Guitar input" screen. It listens to every
input at once, so the player can strum and see which one jumps. Nothing it hears
is kept.

find_input is for everything that opens the mic. It looks the input up by name,
because the numbers change whenever something is plugged in.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

import numpy as np

from apollo.letting_go import is_stuck, let_go

# Windows cuts names to this length in the list Apollo uses.
SHORT_NAME_LENGTH = 31

# Not real inputs: Windows's own names for "whichever one is the default".
STAND_INS = ("Microsoft Sound Mapper", "Primary Sound Capture Driver")

# An audio interface can have many inputs. The guitar is in one of the first ones.
MOST_CHANNELS = 8

# The bar is empty at the first of these and full at the second.
QUIETEST_DB = -48.0
LOUDEST_DB = -6.0

# How long the bar takes to fall to half after a note.
BAR_HALVES_AFTER_S = 0.15

# The guitar is on another channel than the first only if that one is this many
# times louder. A laptop mic has two channels that are about the same.
CLEARLY_LOUDER = 3.0


@dataclass(frozen=True)
class GuitarInput:
    """The player's choice. An empty name is the computer's default input."""

    name: str = ""
    channel: int = 1  # which plug on the interface, counted from 1


class InputNotFoundError(ValueError):
    """The chosen input isn't connected. The message is for the player."""


@dataclass(frozen=True)
class _Device:
    """One input of this computer."""

    index: int
    name: str
    channels: int
    sample_rate: float
    is_default: bool


def find_input(chosen: GuitarInput) -> int | None:
    """The number of the chosen input, or None for the computer's default.

    Raises InputNotFoundError if it isn't connected. Only call this while no
    sound is open, because it may have to look for new devices.
    """
    if not chosen.name:
        return None
    import sounddevice  # here, so machines without audio can load this file

    device = _named(chosen.name, _list_devices(sounddevice))
    if device is None:
        # It may have been plugged in after Apollo opened.
        _look_again(sounddevice)
        device = _named(chosen.name, _list_devices(sounddevice))
    if device is None:
        raise InputNotFoundError(
            f"Your guitar input, {chosen.name}, isn't connected. "
            "Plug it in, or choose another one in Settings."
        )
    # The channel may be gone too, when a device changes how it shows up.
    if chosen.channel > device.channels:
        raise InputNotFoundError(
            f"{chosen.name} has no input {chosen.channel} any more. "
            "Choose your guitar input again in Settings."
        )
    return device.index


def has_any_input() -> bool:
    """False on a computer with nothing to listen with. Only call it while no sound is open."""
    import sounddevice

    if not _list_devices(sounddevice):
        _look_again(sounddevice)
    return bool(_list_devices(sounddevice))


def notice_new_devices() -> None:
    """Call it before practice, the tuner or a recording opens, while no sound is open.

    The audio library only looks for devices once. Without this, headphones plugged in
    after Apollo opened would stay silent, and the song would play somewhere else.
    """
    try:
        import sounddevice

        _look_again(sounddevice)
    except Exception:  # noqa: BLE001, S110 - opening the sound tells what is wrong
        pass


def _look_again(sounddevice: Any) -> None:
    """Make the audio library notice what was plugged in or out since it loaded."""
    if is_stuck():
        return  # it would wait for the device that is gone
    # sounddevice has no public way to do this.
    sounddevice._terminate()
    sounddevice._initialize()


def _list_devices(sounddevice: Any) -> list[_Device]:
    """Every real input, once.

    Windows lists each device again for each of its audio systems. Playing and
    recording have to use the same one, so only the default system counts.
    """
    everything = list(sounddevice.query_devices())
    try:
        default = sounddevice.query_devices(kind="input")["index"]
        system = everything[default]["hostapi"]
    except (sounddevice.PortAudioError, ValueError):  # no default input
        default = None
        system = sounddevice.default.hostapi
    full_names = [d["name"] for d in everything if d["max_input_channels"] > 0]
    return [
        _Device(
            index=d["index"],
            name=_full_name(d["name"], full_names),
            channels=d["max_input_channels"],
            sample_rate=d["default_samplerate"],
            is_default=d["index"] == default,
        )
        for d in everything
        if d["hostapi"] == system
        and d["max_input_channels"] > 0
        and not d["name"].startswith(STAND_INS)
    ]


def _full_name(name: str, names: list[str]) -> str:
    """A cut-off name in full, taken from the list of another audio system."""
    if len(name) < SHORT_NAME_LENGTH:
        return name
    return max((n for n in names if n.startswith(name)), key=len, default=name)


def _named(name: str, devices: list[_Device]) -> _Device | None:
    """The device with this name, or with the same name on another USB port."""
    for device in devices:
        if device.name == name:
            return device
    for device in devices:
        if _without_port(device.name) == _without_port(name):
            return device
    return None


def _without_port(name: str) -> str:
    """Windows calls the same interface "2- USB Audio" when it moves to another port."""
    return re.sub(r"\b\d+- ", "", name)


class InputMeters:
    """Listens to every input at once. open(), then levels() a few times a second."""

    def __init__(self) -> None:
        self._meters: list[_Meter] = []

    def open(self) -> None:
        """Turn every input on. Raises InputNotFoundError if there is none."""
        self.close()
        import sounddevice

        _look_again(sounddevice)
        self._meters = [_Meter(d) for d in _list_devices(sounddevice)]
        for meter in self._meters:
            meter.open(sounddevice)
        if not self._meters:
            raise InputNotFoundError(
                "Apollo can't find a guitar or a mic. Plug one in, "
                "then press Look again."
            )

    def levels(self) -> list[dict[str, Any]]:
        """Each input's name and how loud it is now, from 0 to 1.

        channel is the plug the guitar seems to be in. works is false for an
        input that could not be turned on.
        """
        return [
            {
                "name": meter.device.name,
                "is_default": meter.device.is_default,
                "level": round(meter.level(), 3),
                "channel": meter.heard_channel() or 1,
                "works": meter.works,
            }
            for meter in self._meters
        ]

    def choice(self, name: str, before: GuitarInput | None = None) -> GuitarInput:
        """The input with this name, on the plug where something was played.

        before is the choice until now. If nothing was played, the same input stays
        on the plug it was on.
        """
        for meter in self._meters:
            if meter.device.name == name:
                channel = meter.heard_channel()
                if (
                    channel is None
                    and before is not None
                    and _without_port(before.name) == _without_port(name)
                ):
                    channel = min(before.channel, meter.device.channels)
                return GuitarInput(name, channel or 1)
        raise InputNotFoundError("That input isn't connected any more.")

    def close(self) -> None:
        """Turn every input off."""
        for meter in self._meters:
            meter.close()
        self._meters = []


class _Meter:
    """Measures how loud one input is."""

    def __init__(self, device: _Device) -> None:
        self.device = device
        self.works = False
        self._channels = min(device.channels, MOST_CHANNELS)
        self._stream: Any = None
        self._bar = 0.0
        self._loudest = np.zeros(self._channels)  # of each channel, since it opened

    def open(self, sounddevice: Any) -> None:
        """Turn the input on. One that another program is using just stays quiet."""
        try:
            self._stream = sounddevice.InputStream(
                device=self.device.index,
                channels=self._channels,
                samplerate=self.device.sample_rate,
                dtype="float32",
                callback=self._on_audio,
            )
            self._stream.start()
            self.works = True
        except Exception:  # noqa: BLE001 - the other inputs still work
            self.close()

    def close(self) -> None:
        """Turn the input off."""
        if self._stream is not None:
            let_go(self._stream.close)
            self._stream = None

    def level(self) -> float:
        """How full the bar is, from 0 to 1."""
        if self._bar <= 0:
            return 0.0
        loudness_db = 20 * math.log10(self._bar)
        full = (loudness_db - QUIETEST_DB) / (LOUDEST_DB - QUIETEST_DB)
        return max(0.0, min(1.0, full))

    def heard_channel(self) -> int | None:
        """The channel the guitar seems to be on, counted from 1. None if it was quiet."""
        loudest = int(np.argmax(self._loudest))
        heard_db = 20 * math.log10(max(self._loudest[loudest], 1e-9))
        if heard_db <= QUIETEST_DB:
            return None
        if self._loudest[loudest] > CLEARLY_LOUDER * self._loudest[0]:
            return loudest + 1
        return 1

    def _on_audio(self, recorded: np.ndarray, count: int, _time, _status) -> None:
        """Runs on the audio thread. Only the loudest moment is kept, not the sound."""
        peaks = np.abs(recorded).max(axis=0)
        self._loudest = np.maximum(self._loudest, peaks)
        faded = self._bar * 0.5 ** (
            count / self.device.sample_rate / BAR_HALVES_AFTER_S
        )
        self._bar = max(float(peaks.max()), faded)
