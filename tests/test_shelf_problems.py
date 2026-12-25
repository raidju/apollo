"""What the home menu and the tuner do when something goes wrong."""

import pathlib
import shutil

import numpy as np
import pytest

from apollo import jobs, live_tuner
from apollo.live_tuner import FRAME_SIZE, LiveTuner
from apollo.store import SongStore
from apollo.ui.api import Api

SAMPLE_WAV = pathlib.Path(__file__).parent / "fixtures" / "sample.wav"


class FakePrep:
    """Stands in for the prep process. exitcode is None while it runs."""

    def __init__(self) -> None:
        self.exitcode: int | None = None


@pytest.fixture
def preps(monkeypatch) -> dict[str, FakePrep]:
    """Replace the real prep process. Holds each song that was started."""
    started: dict[str, FakePrep] = {}

    def fake_start_prep(song_id, target, store_root):
        jobs._clear_old_failure(song_id, target, SongStore(store_root))
        started[song_id] = FakePrep()
        return started[song_id]

    monkeypatch.setattr(jobs, "start_prep", fake_start_prep)
    return started


@pytest.fixture
def two_songs(tmp_path) -> list[str]:
    """Two different song files."""
    paths = []
    for name in ("one", "two"):
        path = tmp_path / f"{name}.wav"
        shutil.copy2(SAMPLE_WAV, path)
        with open(path, "ab") as f:
            f.write(name.encode())  # so they get different ids
        paths.append(str(path))
    return paths


def test_one_damaged_song_does_not_hide_the_others(tmp_path, preps) -> None:
    api = Api(tmp_path)
    song_id = api.import_path(str(SAMPLE_WAV))["id"]
    (tmp_path / "damaged").mkdir()
    (tmp_path / "damaged" / "song.json").write_text("{")
    assert [song["id"] for song in api.list_songs()] == [song_id]


def test_prep_that_crashes_shows_as_failed_and_can_be_retried(tmp_path, preps) -> None:
    api = Api(tmp_path)
    song_id = api.import_path(str(SAMPLE_WAV))["id"]
    song = SongStore(tmp_path).read_song(song_id)
    song["stages"]["separate"] = "running"
    SongStore(tmp_path).write_song(song_id, song)

    preps[song_id].exitcode = -9  # the system closed it, for example out of memory
    shown = api.list_songs()[0]
    assert shown["status"] == "failed"
    assert "stopped" in shown["error"]

    assert api.retry_prep(song_id)["status"] == "prepping"
    assert preps[song_id].exitcode is None


def test_pressing_retry_twice_starts_prep_once(tmp_path, preps) -> None:
    api = Api(tmp_path)
    song_id = api.import_path(str(SAMPLE_WAV))["id"]
    first = preps[song_id]
    api.retry_prep(song_id)
    assert preps[song_id] is first


def test_songs_are_prepped_one_at_a_time(tmp_path, two_songs, preps) -> None:
    api = Api(tmp_path / "songs")
    first = api.import_path(two_songs[0])["id"]
    waiting = api.import_path(two_songs[1])
    assert list(preps) == [first]
    assert waiting["status"] == "prepping"
    assert "Waiting" in waiting["status_text"]

    preps[first].exitcode = 1
    api.list_songs()  # the home menu asks every second
    assert list(preps) == [first, waiting["id"]]


def test_it_says_if_this_window_is_prepping_the_song(tmp_path, preps) -> None:
    assert Api(tmp_path).import_path(str(SAMPLE_WAV))["in_hand"]
    # The app was closed before prep finished, then opened again.
    assert not Api(tmp_path).list_songs()[0]["in_hand"]


def test_tuner_says_so_when_the_mic_goes_away(monkeypatch) -> None:
    now_s = [100.0]
    monkeypatch.setattr(live_tuner, "monotonic", lambda: now_s[0])
    tuner = LiveTuner()
    a_string = np.sin(2 * np.pi * 110 * np.arange(FRAME_SIZE) / live_tuner.SAMPLE_RATE)
    tuner._on_audio(a_string[:, None], FRAME_SIZE, None, None)
    assert tuner.reading()["note"] == "A2"

    now_s[0] += 5
    assert "stopped" in tuner.reading()["error"]
