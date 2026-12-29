"""
live_tuner.py: listens to the microphone and turns it into tuner readings.

The microphone part (sounddevice) is desktop-only. The pitch maths lives in
pitch.py and tuner.py, which stay pure so they can move to other platforms.
"""

from __future__ import annotations

import logging
import sys
import threading
from collections import deque
from time import monotonic
from typing import Any

import numpy as np

from apollo.guitar_input import GuitarInput, InputNotFoundError, find_input
from apollo.letting_go import let_go
from apollo.pitch import detect
from apollo.tuner import Tuner

SAMPLE_RATE = 44100
FRAME_SIZE = 4096  # samples handed to pitch.detect() for each reading
BLOCK_SIZE = 2048  # samples per microphone callback
MIC_GONE_AFTER_S = 1.0  # sound normally comes in about 20 times a second


class LiveTuner:
    """Start, stop, and read the tuner. Safe to call from any thread."""

    def __init__(self) -> None:
        self._tuner = Tuner()
        self._buffer: deque[float] = deque(maxlen=FRAME_SIZE)
        self._lock = threading.Lock()
        self._stream: Any = None
        self._last_audio_at = 0.0
        self._switch_lock = threading.Lock()  # one start or stop at a time

    @property
    def running(self) -> bool:
        """True while the microphone is open."""
        return self._stream is not None

    def start(self, guitar_input: GuitarInput | None = None) -> str | None:
        """Open the microphone. Return None if it worked, or a message saying why not.

        Without guitar_input, it uses the computer's default.
        """
        with self._switch_lock:
            return self._open_mic(guitar_input or GuitarInput())

    def _open_mic(self, chosen: GuitarInput) -> str | None:
        """Does the work of start(), which makes sure only one runs at a time."""
        if self.running:
            return None
        try:
            import sounddevice as sd  # lazy: machines without PortAudio can still load this file
        except Exception as exc:  # noqa: BLE001
            return f"Could not load the audio library: {exc}"
        try:
            self._stream = sd.InputStream(
                device=find_input(chosen),
                samplerate=SAMPLE_RATE,
                channels=chosen.channel,
                blocksize=BLOCK_SIZE,
                dtype="float32",
                callback=self._on_audio,
            )
            self._stream.start()
        except InputNotFoundError as missing:
            return str(missing)
        except Exception as problem:  # noqa: BLE001
            logging.getLogger(__name__).warning("Could not open the mic: %s", problem)
            if self._stream is not None:  # it opened, but wouldn't start
                self._stream.close()
            self._stream = None
            if sys.platform == "darwin":
                return "macOS is blocking the mic. Allow Apollo in System Settings > Privacy > Microphone."
            return "No guitar or mic found. Plug one in, then open the tuner again."
        return None

    def stop(self) -> None:
        """Close the microphone and forget old readings."""
        with self._switch_lock:
            if self._stream is not None:
                let_go(self._stream.stop, self._stream.close)
                self._stream = None
        with self._lock:
            self._buffer.clear()
            self._tuner.reset()

    def reading(self) -> dict[str, Any] | None:
        """Return the latest reading, or None when nothing clear is being played.

        If the mic stopped sending sound, the reading only has an "error" to show.
        """
        with self._lock:
            if len(self._buffer) < FRAME_SIZE:
                return None
            if monotonic() - self._last_audio_at > MIC_GONE_AFTER_S:
                return {
                    "error": "The mic stopped. Check that it is plugged in, then open the tuner again."
                }
            frame = np.array(self._buffer, dtype=np.float32)
        return self.reading_from_frame(frame)

    def reading_from_frame(self, frame: np.ndarray) -> dict[str, Any] | None:
        """Turn one frame of audio into a reading (split out so it can be tested without a mic)."""
        result = detect(frame, SAMPLE_RATE)
        # so closing the tuner can't clear it halfway through an update
        with self._lock:
            display = self._tuner.update(result)
        if display is None:
            return None
        return {
            "note": display.note_name,
            "cents": round(display.cents),
            "string": display.likely_string,
            "in_tune": display.in_tune,
        }

    def _on_audio(
        self, indata: np.ndarray, frames: int, time_info: object, status: object
    ) -> None:
        """Keep the newest sound from the microphone."""
        # Runs on the audio thread: only copy samples, never do slow work here.
        with self._lock:
            self._buffer.extend(indata[:, -1])  # the last one opened is the guitar's
            self._last_audio_at = monotonic()
