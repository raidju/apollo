"""Tests for importing a song: its length, and importing the same file twice."""

import pathlib
import shutil

import numpy as np
import pytest
import soundfile

from apollo import jobs
from apollo.ingest import ingest
from apollo.store import SongStore
from apollo.ui.api import Api

SAMPLE_WAV = pathlib.Path(__file__).parent / "fixtures" / "sample.wav"  # 3 seconds long


class _FakePrep:
    """Stands in for the prep process. exitcode is None while it runs."""

    exitcode = None


def _finish_prep(store: SongStore, song_id: str) -> None:
    """Mark every prep step done, and give the song a new title."""
    song = store.read_song(song_id)
    song["title"] = "My title"
    song["stages"] = {
        "ingest": "done",
        "separate": "done",
        "transcribe": {"guitar": "done"},
        "chart": {"guitar": "done"},
    }
    store.write_song(song_id, song)


@pytest.fixture
def prep_starts(monkeypatch) -> list[str]:
    """Replace the real prep process, and list the songs it was started for."""
    started = []

    def fake_start_prep(song_id, _target, _store_root):
        started.append(song_id)
        return _FakePrep()

    monkeypatch.setattr(jobs, "start_prep", fake_start_prep)
    return started


def test_import_saves_the_length_of_the_song(tmp_path) -> None:
    store = SongStore(tmp_path)
    song_id = ingest(SAMPLE_WAV, store)
    assert store.read_song(song_id)["duration_s"] == pytest.approx(3.0, abs=0.01)


def test_importing_the_same_file_again_changes_nothing(tmp_path) -> None:
    store = SongStore(tmp_path / "songs")
    song_id = ingest(SAMPLE_WAV, store)
    _finish_prep(store, song_id)
    before = store.read_song(song_id)

    renamed_copy = tmp_path / "another name.wav"
    shutil.copy2(SAMPLE_WAV, renamed_copy)

    assert ingest(renamed_copy, store) == song_id
    assert store.read_song(song_id) == before


def test_a_file_that_is_not_audio_adds_no_song(tmp_path) -> None:
    broken = tmp_path / "broken.wav"
    broken.write_bytes(b"this is not audio")
    api = Api(tmp_path / "songs")
    with pytest.raises(ValueError, match=r"broken\.wav"):
        api.import_path(str(broken))
    assert api.list_songs() == []
    assert list((tmp_path / "songs").iterdir()) == []  # not even a copy of the file


def test_a_surround_file_keeps_the_middle_speaker(tmp_path) -> None:
    """The separation only hears two channels, and singers and solos are in the middle."""
    surround = np.zeros((44100, 6))
    surround[:, 2] = 0.5 * np.sin(np.arange(44100) * 0.06)
    source = tmp_path / "surround.wav"
    soundfile.write(str(source), surround, 44100)
    store = SongStore(tmp_path / "songs")
    mix, _rate = soundfile.read(str(store.mix_path(ingest(source, store))))
    assert mix.shape[1] == 2
    assert np.abs(mix).max(axis=0).min() > 0.1


def test_new_gui_does_not_prep_a_finished_song_again(tmp_path, prep_starts) -> None:
    api = Api(tmp_path)
    song_id = api.import_path(str(SAMPLE_WAV))["id"]
    _finish_prep(SongStore(tmp_path), song_id)

    assert api.import_path(str(SAMPLE_WAV))["status"] == "ready"
    assert prep_starts == [song_id]


def test_new_gui_does_not_start_prep_twice_at_once(tmp_path, prep_starts) -> None:
    api = Api(tmp_path)
    api.import_path(str(SAMPLE_WAV))
    api.import_path(str(SAMPLE_WAV))
    assert len(prep_starts) == 1


def test_new_gui_preps_a_song_whose_prep_was_cut_off(tmp_path, prep_starts) -> None:
    Api(tmp_path).import_path(str(SAMPLE_WAV))
    # The app was closed before prep finished, then opened again.
    Api(tmp_path).import_path(str(SAMPLE_WAV))
    assert len(prep_starts) == 2
