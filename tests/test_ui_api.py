"""The GUI bridge works without opening a window or a microphone."""

import math

import numpy as np

from apollo.live_tuner import FRAME_SIZE, SAMPLE_RATE, LiveTuner
from apollo.store import SongStore
from apollo.ui.api import Api


def write_song(root, song_id, title):
    SongStore(root).song_dir(song_id).mkdir(parents=True)
    SongStore(root).write_song(
        song_id,
        {
            "schema_version": 1,
            "song_id": song_id,
            "title": title,
            "stages": {
                "ingest": "done",
                "separate": "pending",
                "transcribe": {"guitar": "pending"},
                "chart": {"guitar": "pending"},
            },
            "error": None,
        },
    )


def test_list_songs_empty_when_no_folder(tmp_path) -> None:
    assert Api(tmp_path / "missing").list_songs() == []


def test_list_songs_returns_a_summary(tmp_path) -> None:
    write_song(tmp_path, "aaa", "First")
    songs = Api(tmp_path).list_songs()
    assert [s["title"] for s in songs] == ["First"]
    assert songs[0]["status"] == "prepping"


def test_planned_methods_say_when(tmp_path) -> None:
    assert Api(tmp_path).run_calibration() == {"planned": "Jan 11 to 14"}


def test_tuner_reading_from_a_frame() -> None:
    t = np.arange(FRAME_SIZE) / SAMPLE_RATE
    frame = np.sin(2 * math.pi * 110.0 * t).astype(np.float32)  # A2, the A string
    reading = LiveTuner().reading_from_frame(frame)
    assert reading is not None
    assert reading["note"] == "A2"
    assert reading["string"] == 1
    assert reading["in_tune"]


def test_tuner_reading_is_none_before_any_audio() -> None:
    assert LiveTuner().reading() is None
