"""The iPhone's sound: hears the mic, and plays the song at the same time.

Uses AVAudioEngine, Apple's own sound engine, through rubicon-objc. Everything that
only works on an iPhone is in this file.
"""

from __future__ import annotations

import ctypes
from collections.abc import Callable
from pathlib import Path

import numpy as np
from rubicon.objc import Block, ObjCClass, ObjCInstance
from rubicon.objc.api import ObjCBoundMethod
from rubicon.objc.runtime import load_library, objc_id, send_message

load_library("AVFoundation")
load_library("AVFAudio")

AVAudioApplication = ObjCClass("AVAudioApplication")
AVAudioEngine = ObjCClass("AVAudioEngine")
AVAudioFile = ObjCClass("AVAudioFile")
AVAudioPlayerNode = ObjCClass("AVAudioPlayerNode")
AVAudioSession = ObjCClass("AVAudioSession")
AVAudioTime = ObjCClass("AVAudioTime")
NSURL = ObjCClass("NSURL")

# Settings for the audio session, with Apple's names for them.
PLAY_AND_RECORD = "AVAudioSessionCategoryPlayAndRecord"
MEASUREMENT = "AVAudioSessionModeMeasurement"  # turns off the voice filters
DEFAULT_TO_SPEAKER = 0x8
ALLOW_BLUETOOTH_A2DP = 0x20  # Bluetooth headphones, without using their mic

# The song starts this long after the engine, so the start is never cut off.
WAIT_BEFORE_SONG_S = 0.5
BLOCK_SIZE = 4096

_libc = ctypes.CDLL(None)
_libc.mach_absolute_time.restype = ctypes.c_uint64
_Floats = ctypes.POINTER(ctypes.c_float)


class SoundError(Exception):
    """The sound could not be started. The message is for the player."""


def _get(thing, name: str):
    """Read a value from one of Apple's objects.

    Rubicon sees some of them as plain values and others as functions to call.
    """
    value = getattr(thing, name)
    return value() if isinstance(value, ObjCBoundMethod) else value


def ask_for_mic(on_answer: Callable[[bool], None]) -> None:
    """Ask to use the mic. on_answer runs on another thread, with yes or no."""

    def answered(granted: ctypes.c_bool) -> None:
        on_answer(bool(granted))

    AVAudioApplication.requestRecordPermissionWithCompletionHandler_(Block(answered))


class PhoneAudio:
    """Hands every block of mic sound to on_block(time_s, sound).

    With a song, time_s is the moment of the song that the player was hearing.
    Without one, it only counts up. on_block runs on the sound thread.
    """

    def __init__(self, on_block: Callable[[float, np.ndarray], None]) -> None:
        self._on_block = on_block
        self._engine = None
        self._player = None
        self._tap = None
        self._starts_at_s = 0.0
        self._delay_s = 0.0
        self.sample_rate = 0
        self.details: dict = {}

    def prepare(self) -> int:
        """Set up the mic. Return its sample rate."""
        session = AVAudioSession.sharedInstance()
        self._check(
            lambda problem: session.setCategory_mode_options_error_(
                PLAY_AND_RECORD,
                MEASUREMENT,
                DEFAULT_TO_SPEAKER | ALLOW_BLUETOOTH_A2DP,
                problem,
            )
        )
        self._check(lambda problem: session.setActive_error_(True, problem))
        self._engine = AVAudioEngine.alloc().init()
        sound_format = _get(self._engine, "inputNode").outputFormatForBus_(0)
        self.sample_rate = round(_get(sound_format, "sampleRate"))
        # Without this check, a phone with no mic would crash the app.
        if self.sample_rate == 0 or _get(sound_format, "channelCount") == 0:
            raise SoundError("No mic was found.")
        return self.sample_rate

    def start(self, song: Path | None = None) -> None:
        """Start listening, and play the song if there is one."""
        engine = self._engine

        def heard(buffer: objc_id, when: objc_id) -> None:
            self._heard(buffer, when)

        self._tap = Block(heard)
        _get(engine, "inputNode").installTapOnBus_bufferSize_format_block_(
            0, BLOCK_SIZE, None, self._tap
        )
        if song is not None:
            self._load_song(song)
        engine.prepare()
        self._check(engine.startAndReturnError_)

        session = AVAudioSession.sharedInstance()
        now = _libc.mach_absolute_time()
        start = now + AVAudioTime.hostTimeForSeconds_(WAIT_BEFORE_SONG_S)
        self._starts_at_s = AVAudioTime.secondsForHostTime_(start)
        if self._player is not None:
            self._player.playAtTime_(AVAudioTime.timeWithHostTime_(start))
        route = _get(session, "currentRoute")
        mic_delay_s = _get(session, "inputLatency")
        sound_delay_s = _get(session, "outputLatency")
        self._delay_s = mic_delay_s + sound_delay_s
        self.details = {
            "mic": [str(_get(port, "portName")) for port in _get(route, "inputs")],
            "sound_from": [
                str(_get(port, "portName")) for port in _get(route, "outputs")
            ],
            "mic_delay_ms": round(mic_delay_s * 1000, 1),
            "sound_delay_ms": round(sound_delay_s * 1000, 1),
        }

    @property
    def running(self) -> bool:
        """False once the phone stopped the sound, like when headphones come out."""
        return self._engine is not None and bool(_get(self._engine, "isRunning"))

    def song_time_s(self) -> float:
        """The moment of the song that the player hears right now."""
        now_s = AVAudioTime.secondsForHostTime_(_libc.mach_absolute_time())
        return now_s - self._starts_at_s - self.details["sound_delay_ms"] / 1000

    def stop(self) -> None:
        """Turn off the mic and the song."""
        if self._engine is None:
            return
        _get(self._engine, "inputNode").removeTapOnBus_(0)
        if self._player is not None:
            self._player.stop()
        self._engine.stop()
        self._engine = self._player = None

    def _load_song(self, song: Path) -> None:
        """Get the song ready to play."""
        url = NSURL.fileURLWithPath_(str(song))
        file = self._check(
            lambda problem: AVAudioFile.alloc().initForReading_error_(url, problem)
        )
        self._player = AVAudioPlayerNode.alloc().init()
        self._engine.attachNode_(self._player)
        self._engine.connect_to_format_(
            self._player,
            _get(self._engine, "mainMixerNode"),
            _get(file, "processingFormat"),
        )
        self._player.scheduleFile_atTime_completionHandler_(file, None, None)

    def _heard(self, buffer: objc_id, when: objc_id) -> None:
        """Runs on the sound thread for every block from the mic."""
        count = send_message(buffer, "frameLength", restype=ctypes.c_uint32)
        channels = send_message(
            buffer, "floatChannelData", restype=ctypes.POINTER(_Floats)
        )
        sound = np.ctypeslib.as_array(channels[0], (count,)).copy()
        host_time = send_message(when, "hostTime", restype=ctypes.c_uint64)
        heard_at_s = AVAudioTime.secondsForHostTime_(host_time)
        self._on_block(heard_at_s - self._starts_at_s - self._delay_s, sound)

    @staticmethod
    def _check(call: Callable):
        """Run something that can fail the way Apple's code does."""
        problem = objc_id()
        worked = call(ctypes.byref(problem))
        if worked:
            return worked
        reason = (
            _get(ObjCInstance(problem), "localizedDescription") if problem.value else ""
        )
        raise SoundError(f"The phone could not start the sound. {reason}")
