"""
live_tuner.py: listens to the microphone and turns it into tuner readings.

The microphone part (sounddevice) is desktop-only. The pitch maths lives in
pitch.py and tuner.py, which stay pure so they can move to other platforms.
"""
from __future__ import annotations

import sys
import threading
from collections import deque
from typing import Any

import numpy as np

from apollo.pitch import detect
from apollo.tuner import Tuner

SAMPLE_RATE = 44100
FRAME_SIZE = 4096        # samples handed to pitch.detect() for each reading
BLOCK_SIZE = 2048        # samples per microphone callback
MIN_CONFIDENCE = 0.8     # quieter or noisier readings are ignored (same as the old GUI)


class LiveTuner:
    """Start, stop, and read the tuner. Safe to call from any thread."""

    def __init__(self) -> None:
        self._tuner = Tuner()
        self._buffer: deque[float] = deque(maxlen=FRAME_SIZE)
        self._lock = threading.Lock()
        self._stream: Any = None

    @property
    def running(self) -> bool:
        return self._stream is not None

    def start(self) -> str | None:
        """Open the microphone. Return None if it worked, or a message saying why not."""
        if self.running:
            return None
        try:
            import sounddevice as sd  # lazy: machines without PortAudio can still load this file
        except Exception as exc:  # noqa: BLE001
            return f"Could not load the audio library: {exc}"
        try:
            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                blocksize=BLOCK_SIZE,
                dtype="float32",
                callback=self._on_audio,
            )
            self._stream.start()
        except Exception as exc:  # noqa: BLE001
            self._stream = None
            if sys.platform == "darwin":
                return "macOS is blocking the mic. Allow Apollo in System Settings > Privacy > Microphone."
            return f"No input found. Plug in your interface or pick a mic. ({exc})"
        return None

    def stop(self) -> None:
        """Close the microphone and forget old readings."""
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:  # noqa: BLE001, S110
                pass
            self._stream = None
        with self._lock:
            self._buffer.clear()
        self._tuner.reset()

    def reading(self) -> dict[str, Any] | None:
        """Return the latest reading, or None when nothing clear is being played."""
        with self._lock:
            if len(self._buffer) < FRAME_SIZE:
                return None
            frame = np.array(self._buffer, dtype=np.float32)
        return self.reading_from_frame(frame)

    def reading_from_frame(self, frame: np.ndarray) -> dict[str, Any] | None:
        """Turn one frame of audio into a reading (split out so it can be tested without a mic)."""
        result = detect(frame, SAMPLE_RATE)
        if result.confidence < MIN_CONFIDENCE:
            return None
        display = self._tuner.update(result)
        if display is None:
            return None
        return {
            "note": display.note_name,
            "cents": round(display.cents, 1),
            "string": display.likely_string,
            "in_tune": display.in_tune,
        }

    def _on_audio(self, indata: np.ndarray, frames: int, time_info: object, status: object) -> None:
        # Runs on the audio thread: only copy samples, never do slow work here.
        with self._lock:
            self._buffer.extend(indata[:, 0])
