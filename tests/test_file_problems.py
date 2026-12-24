"""Song files that can't be used, and saved files another program has open."""
import os
import threading

import numpy as np
import pytest
import soundfile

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
    """Windows refuses to replace a file that is open, such as while the Shelf reads it."""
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
