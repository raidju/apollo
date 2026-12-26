"""Song files that can't be used, and saved files another program has open."""

import os
import threading

import numpy as np
import pytest
import soundfile

from apollo import listen_back
from apollo.__main__ import main as cli_main
from apollo.ingest import ingest
from apollo.store import SongStore


@pytest.mark.parametrize("name", ["broken.mp3", "broken.mp4"])
def test_a_broken_file_gives_one_short_sentence(tmp_path, name) -> None:
    broken = tmp_path / name
    broken.write_bytes(b"this is not audio" * 100)
    with pytest.raises(ValueError, match=name) as problem:
        ingest(broken, SongStore(tmp_path / "songs"))
    assert len(str(problem.value)) < 120


def test_a_file_with_no_sound_in_it_is_refused(tmp_path) -> None:
    empty = tmp_path / "empty.wav"
    soundfile.write(str(empty), np.zeros(0), 44100)
    with pytest.raises(ValueError, match=r"empty\.wav has no sound"):
        ingest(empty, SongStore(tmp_path / "songs"))


def test_saving_waits_while_the_file_is_open_elsewhere(tmp_path, monkeypatch) -> None:
    """Windows refuses to replace a file that is open, such as while the home menu reads it."""
    store = SongStore(tmp_path)
    really_replace = os.replace
    refusals = iter([True, True, False])

    def busy_at_first(source, target) -> None:
        if next(refusals):
            raise PermissionError("open in another program")
        really_replace(source, target)

    monkeypatch.setattr(os, "replace", busy_at_first)
    store.write_song("a", {"schema_version": 1, "title": "Saved"})
    assert store.read_song("a")["title"] == "Saved"


def test_reading_and_saving_at_the_same_time(tmp_path) -> None:
    """The window reads song.json while prep saves it. Neither may fail."""
    store = SongStore(tmp_path)
    store.write_song("a", {"schema_version": 1, "step": -1})
    problems: list[Exception] = []
    done = threading.Event()

    def keep_reading() -> None:
        while not done.is_set():
            try:
                store.read_song("a")
            except Exception as problem:  # noqa: BLE001 - reported below
                problems.append(problem)

    reader = threading.Thread(target=keep_reading)
    reader.start()
    try:
        for step in range(300):
            store.write_song("a", {"schema_version": 1, "step": step})
    finally:
        done.set()
        reader.join()
    assert problems == []
    assert store.read_song("a")["step"] == 299


def test_a_recording_is_kept_when_its_file_is_busy_for_a_moment(
    tmp_path, monkeypatch
) -> None:
    """A virus scanner often opens a new file as soon as it is written."""
    store = SongStore(tmp_path)
    recorded = store.new_take_path("a")
    recorded.parent.mkdir(parents=True)
    recorded.write_bytes(b"guitar")
    really_replace = os.replace
    refusals = iter([True, True])

    def busy_at_first(source, target) -> None:
        if next(refusals, False):
            raise PermissionError("open in another program")
        really_replace(source, target)

    monkeypatch.setattr(os, "replace", busy_at_first)
    take_id = store.save_take("a", {"starred": False})
    assert store.take_path("a", take_id).read_bytes() == b"guitar"


def test_commands_name_a_file_or_folder_that_is_not_there(tmp_path, capsys) -> None:
    chart = tmp_path / "chart.json"
    chart.write_text("{}")
    missing = tmp_path / "missing"
    assert cli_main(["score", str(chart), str(missing)]) == 1
    assert str(missing) in capsys.readouterr().out
    options = ["--take", "1", "--save", str(missing / "out.wav")]
    assert listen_back.main(["a", "--songs", str(tmp_path), *options]) == 1
    assert str(missing) in capsys.readouterr().out
