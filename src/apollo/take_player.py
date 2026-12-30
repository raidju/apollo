"""
Plays one recorded practice run, for the Listen back screen.

A screen calls start(), then status() a few times a second, and do() for its
buttons. listen_back.py mixes the sound on another thread, because a slowed run
takes a few seconds. Switching between the ways to listen carries on from the
same moment.
"""

from __future__ import annotations

import threading
from typing import Any

import numpy as np

from apollo.letting_go import let_go
from apollo.listen_back import WAYS_TO_LISTEN, take_layers
from apollo.store import SongStore
from apollo.takes import find_take

LOADING = "loading"
PLAYING = "playing"
PAUSED = "paused"
FINISHED = "finished"  # reached the end, and play starts it again
STOPPED = "stopped"  # closed, or something went wrong

ACTIONS = ("play", "pause", "seek", "listen_to", "volume")


class TakePlayer:
    """Make a new one for each recording. Raises KeyError if there is no such take."""

    def __init__(
        self, store: SongStore, song_id: str, take_id: int, way_to_listen: str
    ) -> None:
        _check_way(way_to_listen)
        self._store = store
        self._song_id = song_id
        self._take_id = take_id
        self._way = way_to_listen
        self._duration_s = find_take(store.read_takes(song_id), take_id)["duration_s"]
        # way to listen -> the player's sound, and the song's (None for just the player)
        self._mixes: dict[str, tuple[np.ndarray, np.ndarray | None]] = {}
        self._volume = 1.0  # how loud the player is next to the song
        self._sample_rate = 44100
        self._position = 0  # the next sample to play
        self._playing = True
        self._closed = False
        self._error: str | None = None
        self._stream: Any = None
        self._lock = threading.RLock()

    # ── for the screen ───────────────────────────────────────────────────

    def start(self) -> None:
        """Start mixing. It plays by itself when the sound is ready."""
        threading.Thread(target=self._load, args=(self._way,), daemon=True).start()

    def do(self, action: str, value: float | str | None = None) -> None:
        """play, pause, seek (to a second), listen_to (a way), or volume (0 to 100)."""
        if action not in ACTIONS:
            raise ValueError(f"The action must be one of {ACTIONS}, got {action!r}")
        with self._lock:
            if action == "play":
                if self._at_end():
                    self._position = 0
                self._playing = True
            elif action == "pause":
                self._playing = False
            elif action == "seek":
                seconds = max(0.0, min(self._duration_s, float(value or 0.0)))
                self._position = round(seconds * self._sample_rate)
            elif action == "volume":
                self._volume = max(0.0, min(1.0, float(value or 0.0) / 100))
            else:
                self._listen_to(value)

    def status(self) -> dict[str, Any]:
        """What the Listen back screen shows. See docs/ARCHITECTURE.md."""
        with self._lock:
            if self._closed:
                state = STOPPED
            elif self._way not in self._mixes:
                state = LOADING
            elif self._at_end():
                state = FINISHED
            else:
                state = PLAYING if self._playing else PAUSED
            return {
                "song_id": self._song_id,
                "take_id": self._take_id,
                "way_to_listen": self._way,
                "state": state,
                "time_s": min(self._duration_s, self._position / self._sample_rate),
                "duration_s": self._duration_s,
                "volume": round(self._volume * 100),
                "error": self._error,
            }

    def close(self) -> None:
        """Stop the sound and let go of the audio device. Safe to call twice."""
        with self._lock:
            self._closed = True
            stream, self._stream = self._stream, None
        # Outside the lock, because the audio thread may be waiting for it.
        if stream is not None:
            let_go(stream.abort, stream.close)

    # ── sound ────────────────────────────────────────────────────────────

    def _listen_to(self, way_to_listen: Any) -> None:
        """Switch to another mix, making it first if needed."""
        _check_way(way_to_listen)
        self._way = way_to_listen
        if way_to_listen not in self._mixes:
            self.start()

    def _load(self, way_to_listen: str) -> None:
        """Runs on its own thread: mix one way to listen, then make sure it plays."""
        try:
            player, song, sample_rate = take_layers(
                self._store, self._song_id, self._take_id, way_to_listen
            )
            stream = None
            with self._lock:
                self._mixes[way_to_listen] = (player, song)
                self._sample_rate = sample_rate
                self._duration_s = len(player) / sample_rate
                if self._stream is None and not self._closed:
                    stream = self._stream = self._new_stream()
            # Outside the lock, because the audio thread needs it to get going.
            if stream is not None:
                stream.start()
        except Exception as problem:  # noqa: BLE001 - shown to the player instead
            if not self._closed:
                self._error = f"Could not play this recording. ({problem})"
            self.close()

    def _new_stream(self) -> Any:
        """Open the speakers."""
        # Imported here so machines without audio can still use the rest of the app.
        import sounddevice

        # Always stereo, because one way to listen can be mono and another stereo.
        return sounddevice.OutputStream(
            samplerate=self._sample_rate,
            channels=2,
            dtype="float32",
            callback=self._on_audio,
        )

    def _on_audio(self, to_play: np.ndarray, count: int, _time, _status) -> None:
        """Hand over the next block. Runs on the audio thread, so it only copies."""
        to_play[:] = 0.0
        with self._lock:
            player, song = self._mixes.get(self._way, (None, None))
            if player is None or not self._playing:
                return
            here = slice(self._position, self._position + count)
            block = player[here] * self._volume
            to_play[: len(block)] = block  # a mono block fills both sides
            if song is not None:
                to_play[: len(block)] += song[here]
            self._position += len(block)

    def _at_end(self) -> bool:
        """True when the current mix has played to its last sample."""
        player, _song = self._mixes.get(self._way, (None, None))
        return player is not None and self._position >= len(player)


def _check_way(way_to_listen: Any) -> None:
    """Refuse a way to listen that does not exist."""
    if way_to_listen not in WAYS_TO_LISTEN:
        raise ValueError(f"Choose one of {WAYS_TO_LISTEN}, got {way_to_listen!r}")
