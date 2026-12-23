"""Tests that a failed prep step says why, without running the real prep steps."""
import pathlib

import pytest

from apollo import chart, jobs, separate, transcribe
from apollo.ingest import ingest
from apollo.store import SongStore

SAMPLE_WAV = pathlib.Path(__file__).parent / "fixtures" / "sample.wav"


def _do_nothing(*_args) -> None:
    pass


def _fail(*_args) -> None:
    raise RuntimeError("the disk is full")


@pytest.fixture
def song(tmp_path, monkeypatch) -> tuple[SongStore, str]:
    """An imported song, with every prep step replaced by one that does nothing."""
    monkeypatch.setattr(separate, "separate", _do_nothing)
    monkeypatch.setattr(transcribe, "transcribe", _do_nothing)
    monkeypatch.setattr(chart, "build_chart", _do_nothing)
    store = SongStore(tmp_path)
    return store, ingest(SAMPLE_WAV, store)


def test_a_failed_step_saves_the_reason_and_ends_in_failure(song, monkeypatch) -> None:
    store, song_id = song
    monkeypatch.setattr(transcribe, "transcribe", _fail)

    with pytest.raises(SystemExit) as stopped:
        jobs._run_prep(song_id, "guitar", store.root)

    assert stopped.value.code == 1
    saved = store.read_song(song_id)
    assert saved["stages"]["transcribe"]["guitar"] == "failed"
    assert saved["stages"]["chart"]["guitar"] == "pending"
    assert saved["error"] == "the disk is full"


def test_the_reason_is_cleared_when_prep_works_again(song, monkeypatch) -> None:
    store, song_id = song
    with monkeypatch.context() as broken:
        broken.setattr(separate, "separate", _fail)
        with pytest.raises(SystemExit):
            jobs._run_prep(song_id, "guitar", store.root)

    jobs._run_prep(song_id, "guitar", store.root)

    assert store.read_song(song_id)["error"] is None
