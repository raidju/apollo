"""What a new player meets first: waiting for a song, closing Apollo, and the sample song."""

import json
import os
import pathlib
import time

import pytest
import soundfile

from apollo import jobs, playalong, sample_song
from apollo.audio_io import FrameSplitter
from apollo.ingest import ingest
from apollo.prep_progress import PrepProgress
from apollo.scoring import score_session
from apollo.separate import ModelNotDownloadedError
from apollo.store import SongStore
from apollo.ui.api import Api

SAMPLE_WAV = pathlib.Path(__file__).parent / "fixtures" / "sample.wav"


class FakePrep:
    """Stands in for the prep process."""

    def __init__(self) -> None:
        self.exitcode: int | None = None

    def terminate(self) -> None:
        self.exitcode = -15

    def join(self) -> None:
        pass


@pytest.fixture
def preps(monkeypatch) -> dict[str, FakePrep]:
    """Replace the real prep process. Holds each song that was started, in order."""
    started: dict[str, FakePrep] = {}

    def fake_start_prep(song_id, _target, _store_root):
        started[song_id] = FakePrep()
        return started[song_id]

    monkeypatch.setattr(jobs, "start_prep", fake_start_prep)
    return started


# ── how far it is ───────────────────────────────────────────────────────


def _progress(tmp_path) -> tuple[PrepProgress, list[float]]:
    now_s = [100.0]
    return PrepProgress("song", SongStore(tmp_path), clock=lambda: now_s[0]), now_s


def test_the_time_left_comes_from_the_speed_so_far(tmp_path) -> None:
    progress, now_s = _progress(tmp_path)
    progress.start_step("separate")
    assert progress.now()["left_s"] is None
    now_s[0] += 5  # loading the model doesn't count
    progress.finished(0)
    now_s[0] += 9
    progress.finished(0.1)  # 9% of everything in 9 seconds
    assert progress.now() == {"percent": 9, "step_pct": 10, "left_s": 91}


def test_the_bar_moves_between_pieces_but_not_past_its_step(tmp_path) -> None:
    progress, now_s = _progress(tmp_path)
    progress.start_step("separate")
    progress.finished(0)
    now_s[0] += 9
    progress.finished(0.1)
    now_s[0] += 9
    assert progress.now()["percent"] == 18
    now_s[0] += 900
    assert progress.now()["percent"] < 90
    progress.start_step("transcribe")
    assert progress.now()["percent"] == 90


def test_the_window_sees_the_progress(tmp_path, preps) -> None:
    api = Api(tmp_path)
    song_id = api.import_path(str(SAMPLE_WAV))["id"]
    store = SongStore(tmp_path)
    store.write_prep_progress(song_id, {"percent": 42, "step_pct": 47, "left_s": 80})
    song = api.list_songs()[0]
    assert (song["percent"], song["step_pct"], song["left_s"]) == (42, 47, 80)


# ── closing Apollo while it prepares a song ─────────────────────────────


def test_closing_stops_the_prep_and_the_next_start_continues(tmp_path, preps) -> None:
    first = Api(tmp_path)
    song_id = first.import_path(str(SAMPLE_WAV))["id"]
    first._shutdown()
    assert preps.pop(song_id).exitcode is not None

    again = Api(tmp_path)
    again._continue_preps()
    assert list(preps) == [song_id]
    assert again.list_songs()[0]["status"] == "prepping"


def test_a_song_another_apollo_prepares_is_not_started_twice(tmp_path, preps) -> None:
    store = SongStore(tmp_path)
    song_id = ingest(SAMPLE_WAV, store)
    store.write_prep_progress(song_id, {"percent": 5, "step_pct": 6, "left_s": 9})
    api = Api(tmp_path)
    api._continue_preps()
    assert not preps
    assert api.list_songs()[0]["in_hand"]

    # It went quiet, so nobody is working on it anymore
    long_ago = time.time() - 60
    os.utime(store.prep_progress_path(song_id), (long_ago, long_ago))
    api._continue_preps()
    assert list(preps) == [song_id]


def test_a_new_try_skips_the_steps_that_worked(tmp_path, monkeypatch) -> None:
    from apollo import chart, separate, transcribe

    done = []
    for module, name in (
        (separate, "separate"),
        (transcribe, "transcribe"),
        (chart, "build_chart"),
    ):
        monkeypatch.setattr(module, name, lambda *_args, name=name: done.append(name))
    store = SongStore(tmp_path)
    song_id = ingest(SAMPLE_WAV, store)
    song = store.read_song(song_id)
    song["stages"]["separate"] = "done"
    store.write_song(song_id, song)
    jobs._run_prep(song_id, "guitar", tmp_path)
    assert done == ["transcribe", "build_chart"]
    assert not store.prep_progress_path(song_id).exists()


def test_a_song_without_notes_does_not_look_ready(tmp_path, monkeypatch) -> None:
    from apollo import separate, transcribe

    monkeypatch.setattr(separate, "separate", lambda *_args: None)
    empty = {"schema_version": 1, "target": "guitar", "events": []}
    monkeypatch.setattr(
        transcribe,
        "transcribe",
        lambda song_id, target, store: store.write_notes(song_id, target, empty),
    )
    song_id = ingest(SAMPLE_WAV, SongStore(tmp_path))
    with pytest.raises(SystemExit):
        jobs._run_prep(song_id, "guitar", tmp_path)
    song = Api(tmp_path).song_status(song_id)
    assert song["status"] == "failed"
    assert "no guitar notes" in song["error"]


# ── what goes wrong ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("problem", "words"),
    [
        (ModuleNotFoundError("No module named 'yaml'"), "aren't installed"),
        (ModelNotDownloadedError("Separation model not downloaded."), "not downloaded"),
        (RuntimeError("DefaultCPUAllocator: not enough memory"), "memory"),
        (jobs.NoNotesError("Apollo found no guitar notes in this song."), "no guitar"),
        (IndexError("index 3 is out of bounds"), "could not finish"),
    ],
)
def test_failures_are_told_in_plain_words(problem, words) -> None:
    message = jobs.explain_failure(problem)
    assert words in message
    assert "yaml" not in message and "bounds" not in message


def test_a_folder_or_a_missing_file_is_refused(tmp_path) -> None:
    (tmp_path / "folder.wav").mkdir()
    api = Api(tmp_path / "songs")
    for name in ("folder.wav", "gone.mp3"):
        answer = api.import_path(str(tmp_path / name))
        assert answer == {"error": f"{name} is not a file."}


# ── the sample song ─────────────────────────────────────────────────────


def test_the_sample_song_can_be_played_right_away(tmp_path) -> None:
    api = Api(tmp_path)
    assert api.add_sample_song()["status"] == "ready"
    assert api.add_sample_song()["id"] == sample_song.SONG_ID  # not a second one
    song = api.home()["songs"][0]
    assert [part["name"] for part in song["parts"]] == [
        "Riff",
        "Melody",
        "Power chords",
        "Ending",
    ]
    store = SongStore(tmp_path)
    for path in (
        store.mix_path(song["id"]),
        store.backing_path(song["id"], "guitar"),
        store.stem_path(song["id"], "guitar"),
    ):
        assert soundfile.info(str(path)).duration > 40


def test_the_sample_songs_tab_matches_its_sound() -> None:
    chart = json.loads((sample_song.FILES / "chart.json").read_text(encoding="utf-8"))
    guitar, rate = soundfile.read(
        str(sample_song.FILES / "guitar.ogg"), dtype="float32"
    )
    frames = ((first / rate, frame) for first, frame in FrameSplitter().add(guitar))
    played = playalong.played_notes_from_frames(frames, rate)
    assert score_session(chart["notes"], played).hit_pct == 100
    # Every note is in one of the parts
    parts = [(start, end) for _name, start, end in sample_song.PARTS]
    for note in chart["notes"]:
        assert any(start <= note["start_s"] < end for start, end in parts)


def test_a_removed_sample_song_can_come_back(tmp_path) -> None:
    api = Api(tmp_path)
    api.add_sample_song()
    api.remove_song(sample_song.SONG_ID)
    assert api.list_songs() == []
    assert api.add_sample_song()["status"] == "ready"
