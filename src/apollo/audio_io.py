"""
L2 · Play and listen.

Three ways to get audio, all giving the same thing: small overlapping frames,
each stamped with a time.

  frames_from_file  reads a recording, for tests and as a backup demo
  PlayAndRecord     plays the backing track once and records the player live
  PlayOnCue         records the whole time, and plays or goes quiet when told to

Playing and recording go through one audio connection, so both share a clock
and can't drift apart during a song.

Both live classes can take a recorded guitar in place of the mic, for when the
guitar or cable fails. It is played out loud with the song, and everything after
this step works the same as with a real player.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any, BinaryIO

import numpy as np
import soundfile

from apollo.guitar_input import (
    GuitarInput,
    InputNotFoundError,
    find_input,
    has_any_input,
)
from apollo.letting_go import let_go

# 2048 samples is about 46 ms at 44.1 kHz: long enough to hold two cycles of
# low E (82 Hz), which the pitch detector needs.
FRAME_SIZE = 2048

# A new frame every 512 samples (about 12 ms). Smaller hops give finer note
# timing; the perfect window is 50 ms, so readings need to be well under that.
HOP_SIZE = 512

DEVICE_STOPPED = "The audio device stopped. Check that it is still plugged in."

# Sound comes in many times a second, also while nothing is played. This long without
# any means that the device is gone. Bluetooth headphones can take a while to begin.
FIRST_SOUND_WITHIN_S = 10.0
SOUND_GONE_AFTER_S = 3.0


def frames_from_file(
    path: Path | BinaryIO,
) -> tuple[int, Iterator[tuple[float, np.ndarray]]]:
    """Open a recording. Return its sample rate and a stream of (song_time_s, frame).

    song_time_s is the time of the start of the frame, counted from the start
    of the file. Stereo files are mixed down to mono.
    """
    audio, sample_rate = soundfile.read(path, dtype="float32", always_2d=True)
    # A little silence at the end, so a strum right before the end can still be heard.
    mono = np.pad(audio.mean(axis=1), (0, int(0.2 * sample_rate)))
    return sample_rate, _split_into_frames(mono, sample_rate)


def _split_into_frames(
    mono: np.ndarray, sample_rate: int
) -> Iterator[tuple[float, np.ndarray]]:
    """Slide a window along the audio, one hop at a time."""
    # A 96 kHz recording needs twice the samples to cover the same length of time.
    scale = max(1, round(sample_rate / 44100))
    splitter = FrameSplitter(FRAME_SIZE * scale, HOP_SIZE * scale)
    for first_sample, frame in splitter.add(mono):
        yield first_sample / sample_rate, frame


class FrameSplitter:
    """Cuts audio that arrives in blocks of any size into overlapping frames."""

    def __init__(self, frame_size: int = FRAME_SIZE, hop_size: int = HOP_SIZE) -> None:
        self._frame_size = frame_size
        self._hop_size = hop_size
        self._waiting = np.zeros(0, dtype=np.float32)
        self._first_waiting_sample = 0

    def add(self, block: np.ndarray) -> Iterator[tuple[int, np.ndarray]]:
        """Take more audio. Yield (number of the first sample, frame) for each full frame."""
        self._waiting = np.concatenate([self._waiting, block])
        while len(self._waiting) >= self._frame_size:
            yield self._first_waiting_sample, self._waiting[: self._frame_size]
            self._waiting = self._waiting[self._hop_size :]
            self._first_waiting_sample += self._hop_size


class _RecordedGuitar:
    """Stands in for the mic: hands out a recording, and plays it out loud too."""

    # Two loud sounds are added together, so each is turned down.
    VOLUME = 0.7

    def __init__(self, recording: np.ndarray, on_audio: Any) -> None:
        self._recording = recording
        self._on_audio = on_audio
        self._samples_done = 0

    def on_output(self, to_play: np.ndarray, count: int, time, status) -> None:
        """Runs on the audio thread, in place of a callback with a mic."""
        guitar = np.zeros((count, 1), dtype=np.float32)
        block = self._recording[self._samples_done : self._samples_done + count]
        guitar[: len(block), 0] = block
        self._samples_done += count
        self._on_audio(guitar, to_play, count, time, status)
        to_play[:] = np.clip((to_play + guitar) * self.VOLUME, -1.0, 1.0)


def _open_stream(
    sample_rate: int,
    channels: int,
    on_audio: Any,
    on_finished: Any,
    recording: np.ndarray | None,
    guitar_input: GuitarInput | None,
) -> tuple[Any, float, float]:
    """Open the audio device. Return (stream, input delay, output delay) in seconds.

    With a recording, no mic is needed.
    """
    # Imported here so machines without audio can still use the rest of the app.
    import sounddevice

    options = {
        "samplerate": sample_rate,
        "dtype": "float32",
        # The bigger, safer buffer. The delay it adds is known, so it is
        # taken out of the timing and doesn't affect the score.
        "latency": "high",
        "finished_callback": on_finished,
    }
    if recording is None:
        chosen = guitar_input or GuitarInput()
        device = find_input(chosen)

        def on_audio_from_input(recorded, *rest) -> None:
            """Hand over the sound with the guitar's channel first."""
            on_audio(recorded[:, chosen.channel - 1 :], *rest)

        stream = sounddevice.Stream(
            device=(device, None),  # None is the computer's default
            channels=(chosen.channel, channels),
            callback=on_audio if chosen.channel == 1 else on_audio_from_input,
            **options,
        )
        return stream, *stream.latency

    guitar = _RecordedGuitar(recording, on_audio)
    stream = sounddevice.OutputStream(
        channels=channels, callback=guitar.on_output, **options
    )
    # The guitar and the song leave together, so there is no round trip to take out.
    return stream, -stream.latency, stream.latency


def why_no_sound(problem: Exception) -> str:
    """What to tell the player when the audio device could not be opened."""
    if isinstance(problem, InputNotFoundError):
        return str(problem)
    logging.getLogger(__name__).warning("Could not start the audio: %s", problem)
    return (
        "Could not start the audio. Check that a mic or interface and "
        "headphones are connected and allowed."
    )


# Keep recording this long after the track ends. Leaves room for the last note
# to be heard and graded even with the largest latency setting (0.5 s).
TAIL_S = 1.0


class PlayAndRecord:
    """Plays a backing track and records the player at the same time.

    start() opens the audio device, frames() hands out what was recorded until
    the song ends, and stop() ends it early.

    recording is a guitar to use in place of the mic, starting when the track does.
    guitar_input is the input to record, or None for the computer's default.
    """

    def __init__(
        self,
        backing_path: Path,
        recording: np.ndarray | None = None,
        guitar_input: GuitarInput | None = None,
    ) -> None:
        self._recording = recording
        self._guitar_input = guitar_input
        self._backing, self.sample_rate = soundfile.read(
            str(backing_path), dtype="float32", always_2d=True
        )
        self.duration_s = len(self._backing) / self.sample_rate
        self.error: str | None = None
        self._samples_played = 0
        self._samples_to_run = len(self._backing)
        self._output_delay_s = 0.0
        self._round_trip_s = 0.0
        self._stopped = False
        self._stop_lock = threading.Lock()
        self._stream: Any = None
        # Recorded blocks, in order. None means the recording is over.
        self._recorded: queue.SimpleQueue[np.ndarray | None] = queue.SimpleQueue()

    def start(self) -> None:
        """Open the audio device and start playing. Raises an error if it can't."""
        import sounddevice

        self._callback_stop = sounddevice.CallbackStop
        self._stream, input_delay_s, self._output_delay_s = _open_stream(
            self.sample_rate,
            self._backing.shape[1],
            self._on_audio,
            self._on_finished,
            self._recording,
            self._guitar_input,
        )
        self._round_trip_s = input_delay_s + self._output_delay_s
        extra_s = self._round_trip_s + TAIL_S
        self._samples_to_run += int(extra_s * self.sample_rate)

        try:
            self._stream.start()
        except Exception:
            self._stream.close()
            self._stream = None
            raise

    def frames(self) -> Iterator[tuple[float, np.ndarray]]:
        """Yield (song_time_s, frame) as audio comes in, until the song ends.

        song_time_s is the moment in the song the player was hearing. Sound
        takes one round trip to leave the speakers and come back through the
        mic, so what arrives now belongs to a slightly earlier moment.
        """
        splitter = FrameSplitter()
        while (block := self._recorded.get()) is not None:
            for first_sample, frame in splitter.add(block):
                yield first_sample / self.sample_rate - self._round_trip_s, frame

    def heard_time_s(self) -> float:
        """The moment in the song coming out of the speakers now."""
        heard_s = self._samples_played / self.sample_rate - self._output_delay_s
        return max(0.0, min(self.duration_s, heard_s))

    def stop(self) -> None:
        """Stop at once and let go of the audio device. Safe to call twice, from any thread."""
        with self._stop_lock:
            self._stopped = True
            if self._stream is not None:
                let_go(self._stream.abort, self._stream.close)
                self._stream = None
        self._recorded.put(None)

    def _on_audio(
        self, recorded: np.ndarray, to_play: np.ndarray, count: int, _time, _status
    ) -> None:
        """Swap one block of audio with the device.

        Runs on the audio thread, so it only copies. Slow work here would make
        the sound crackle.
        """
        first = self._samples_played
        block = self._backing[first : first + count]
        to_play[: len(block)] = block
        to_play[len(block) :] = 0.0

        self._recorded.put(recorded[:, 0].copy())
        self._samples_played += count
        if self._samples_played >= self._samples_to_run:
            raise self._callback_stop

    def _on_finished(self) -> None:
        """Runs when the device stops, for any reason."""
        finished_early = self._samples_played < self._samples_to_run
        if finished_early and not self._stopped:
            self.error = DEVICE_STOPPED
        self._recorded.put(None)


# How long the sound takes to come in or go quiet, so it never clicks.
FADE_S = 0.01


class PlayOnCue:
    """Records the player the whole time, and plays a track only when told to.

    Its clock is mic time: seconds since the mic was turned on. It keeps going
    while nothing plays, so the player can be heard before the music starts.

    start() opens the audio device, frames() hands out what was recorded until
    stop() is called, and play() and go_quiet() can be called at any time.

    recording is a guitar to use in place of the mic. It plays from start() on.
    guitar_input is the input to record, or None for the computer's default. On a
    computer without any input, the music still plays and nothing is heard.
    """

    def __init__(
        self,
        sample_rate: int,
        channels: int,
        recording: np.ndarray | None = None,
        guitar_input: GuitarInput | None = None,
    ) -> None:
        self._recording = recording
        self._guitar_input = guitar_input
        self.sample_rate = sample_rate
        self.channels = channels
        self.error: str | None = None
        self.no_input = False  # known once it has started
        self.round_trip_s = 0.0
        self._output_delay_s = 0.0
        self._samples_done = 0
        # The track being played, and which of its samples belongs at sample 0 of
        # the recording. None when quiet. Replaced as one value, never changed,
        # so the audio thread can't see half of an update.
        self._playing: tuple[np.ndarray, int] | None = None
        self._last_playing: tuple[np.ndarray, int] | None = None
        self._stopped = False
        self._stop_lock = threading.Lock()
        self._stream: Any = None
        # Recorded blocks, in order. None means the recording is over.
        self._recorded: queue.SimpleQueue[np.ndarray | None] = queue.SimpleQueue()

    def start(self) -> None:
        """Open the audio device, playing nothing. Raises an error if it can't."""
        try:
            opened = self._open(self._recording)
        except Exception:
            chosen = self._guitar_input is not None and self._guitar_input.name
            if self._recording is not None or chosen or has_any_input():
                raise
            opened = self._open(np.zeros(0, dtype=np.float32))  # a silent guitar
            self.no_input = True
        self._stream, input_delay_s, self._output_delay_s = opened
        self.round_trip_s = input_delay_s + self._output_delay_s
        try:
            self._stream.start()
        except Exception:
            self._stream.close()
            self._stream = None
            raise

    def _open(self, recording: np.ndarray | None) -> tuple[Any, float, float]:
        """Open the audio device, with a recorded guitar or with the mic."""
        return _open_stream(
            self.sample_rate,
            self.channels,
            self._on_audio,
            self._on_finished,
            recording,
            self._guitar_input,
        )

    def play(
        self, track: np.ndarray, track_time_s: float, at_mic_time_s: float
    ) -> None:
        """Play a track so that this moment of it is heard at this mic time.

        The mic time can be a moment ago. Then the track comes in partway, already
        in step with the player.
        """
        # What is played now comes back through the mic one round trip later.
        played_at_s = at_mic_time_s - self.round_trip_s
        first = round((track_time_s - played_at_s) * self.sample_rate)
        self._playing = (track, first)

    def go_quiet(self) -> None:
        """Stop playing, but keep listening."""
        self._playing = None

    def frames(self) -> Iterator[tuple[float, np.ndarray]]:
        """Yield (mic_time_s, frame) as audio comes in, until stop() is called."""
        splitter = FrameSplitter()
        wait_s = FIRST_SOUND_WITHIN_S
        while True:
            try:
                block = self._recorded.get(timeout=wait_s)
            except queue.Empty:
                # Some devices go silent without a word when they are unplugged.
                self.error = DEVICE_STOPPED
                return
            if block is None:
                return
            wait_s = SOUND_GONE_AFTER_S
            for first_sample, frame in splitter.add(block):
                yield first_sample / self.sample_rate, frame

    def now_s(self) -> float:
        """The mic time that matches the sound coming out of the speakers now."""
        return self._samples_done / self.sample_rate + (
            self.round_trip_s - self._output_delay_s
        )

    def stop(self) -> None:
        """Stop at once and let go of the audio device. Safe to call twice, from any thread."""
        with self._stop_lock:
            self._stopped = True
            if self._stream is not None:
                let_go(self._stream.abort, self._stream.close)
                self._stream = None
        self._recorded.put(None)

    def _on_audio(
        self, recorded: np.ndarray, to_play: np.ndarray, count: int, _time, _status
    ) -> None:
        """Swap one block of audio with the device. Runs on the audio thread."""
        playing = self._playing
        to_play[:] = self._block_of(playing, count)
        if playing is not self._last_playing:
            fade_samples = min(count, int(FADE_S * self.sample_rate))
            fade_in = np.linspace(0, 1, fade_samples, dtype=np.float32)[:, None]
            before = self._block_of(self._last_playing, count)[:fade_samples]
            to_play[:fade_samples] *= fade_in
            to_play[:fade_samples] += before * (1 - fade_in)
            self._last_playing = playing

        self._recorded.put(recorded[:, 0].copy())
        self._samples_done += count

    def _block_of(
        self, playing: tuple[np.ndarray, int] | None, count: int
    ) -> np.ndarray:
        """The next samples of a track. Silence before it begins and after it ends."""
        block = np.zeros((count, self.channels), dtype=np.float32)
        if playing is None:
            return block
        track, first = playing
        start = first + self._samples_done
        wanted = track[max(0, start) : max(0, start + count)]
        silence = max(0, -start)
        block[silence : silence + len(wanted)] = wanted
        return block

    def _on_finished(self) -> None:
        """Runs when the device stops, for any reason."""
        if not self._stopped:
            self.error = DEVICE_STOPPED
        self._recorded.put(None)
