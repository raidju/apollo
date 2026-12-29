"""Songs with a low-tuned guitar are listened to twice, the second time an octave higher.

A guitar in standard tuning goes through the note filter. Everything else is
cleaned with simple rules.

Basic Pitch itself is replaced here, so these tests run without the ML extras.
"""

from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from apollo import transcribe as transcribe_module
from apollo.note_filter import FAINTEST_START
from apollo.store import SongStore
from apollo.transcribe import transcribe

SAMPLE_RATE = 44100
SONG_LENGTH_S = 8.0


@pytest.fixture
def store(tmp_path):
    store = SongStore(tmp_path)
    audio = np.random.default_rng(0).normal(0, 0.1, int(SONG_LENGTH_S * SAMPLE_RATE))
    for stem in ("guitar", "bass"):
        path = store.stem_path("song", stem)
        path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(path), audio, SAMPLE_RATE)
    return store


@pytest.fixture
def listens(monkeypatch):
    """Replace Basic Pitch. Set .notes to what it hears, one list for each listen.

    .lengths_s records the audio it got. A note is (start, end, midi, loudness, and
    how sure it is that the note starts).
    """

    listens = SimpleNamespace(notes=[], lengths_s=[])

    def fake_listen(path):
        listens.lengths_s.append(sf.info(str(path)).duration)
        return listens.notes[len(listens.lengths_s) - 1]

    def fake_find_notes(heard, shortest_note_ms, min_start_sureness):
        return transcribe_module._as_events(
            [note[:4] for note in heard if note[4] >= min_start_sureness]
        )

    monkeypatch.setattr(transcribe_module, "listen", fake_listen)
    monkeypatch.setattr(transcribe_module, "_find_notes", fake_find_notes)
    return listens


@pytest.fixture(autouse=True)
def filtered(monkeypatch):
    """Skip the note filter. The list says how many faint notes it was given."""
    filtered = []

    def fake_find_faint_notes(heard, audio, sample_rate):
        events = transcribe_module._find_notes(heard, 50, FAINTEST_START)
        filtered.append(len(events))
        return events, None

    monkeypatch.setattr(transcribe_module, "find_faint_notes", fake_find_faint_notes)
    monkeypatch.setattr(
        transcribe_module, "keep_played_notes", lambda events, facts: events
    )
    return filtered


def _notes(pitches: list[int], step_s: float, sureness: float = 0.9) -> list[tuple]:
    return [
        (i * step_s, (i + 0.8) * step_s, midi, 0.6, sureness)
        for i, midi in enumerate(pitches)
    ]


def _written(store, target="guitar") -> list[tuple]:
    events = store.read_notes("song", target)["events"]
    return [(round(e["start_s"], 3), round(e["end_s"], 3), e["midi"]) for e in events]


def test_low_song_uses_the_notes_heard_an_octave_higher(store, listens):
    heard_wrong = [36, 55, 36, 55, 36, 43]  # two open low strings heard as 55
    really_played = [36, 36, 36, 36, 36, 43]
    listens.notes = [
        _notes(heard_wrong, 1.0),
        _notes([midi + 12 for midi in really_played], 0.5),  # higher, and twice as fast
    ]
    transcribe("song", "guitar", store)

    assert listens.lengths_s == pytest.approx(
        [SONG_LENGTH_S, SONG_LENGTH_S / 2], abs=0.01
    )
    assert _written(store) == [
        (round(start, 3), round(end, 3), midi)
        for start, end, midi, *_ in _notes(really_played, 1.0)
    ]


def test_song_in_standard_tuning_is_heard_once_and_unchanged(store, listens):
    listens.notes = [_notes([40, 47, 52, 55, 59, 64], 1.0)]
    transcribe("song", "guitar", store)
    assert len(listens.lengths_s) == 1
    assert [midi for _start, _end, midi in _written(store)] == [40, 47, 52, 55, 59, 64]


def test_only_guitar_charts_get_the_second_listen(store, listens):
    listens.notes = [_notes([28, 28, 33, 35], 1.0)]
    transcribe("song", "bass", store)
    assert len(listens.lengths_s) == 1


def test_no_notes_at_all_is_fine(store, listens):
    listens.notes = [[]]
    transcribe("song", "guitar", store)
    assert _written(store) == []


def test_a_guitar_goes_through_the_note_filter_with_its_faint_notes(
    store, listens, filtered
):
    listens.notes = [_notes([40, 47], 1.0) + _notes([64, 67], 1.0, sureness=0.4)]
    transcribe("song", "guitar", store)
    assert filtered == [4]


def test_a_low_guitar_does_not_go_through_the_note_filter(store, listens, filtered):
    low = [36, 36, 36, 36, 36, 43]
    listens.notes = [_notes(low, 1.0), _notes([midi + 12 for midi in low], 0.5)]
    transcribe("song", "guitar", store)
    assert filtered == []


def test_a_synth_keeps_notes_that_are_half_sure_and_skips_the_filter(
    store, listens, filtered
):
    synth, sample_rate = sf.read(str(store.stem_path("song", "guitar")))
    sf.write(str(store.stem_path("song", "other")), synth, sample_rate)
    sf.write(str(store.stem_path("song", "guitar")), synth / 1000, sample_rate)
    listens.notes = [_notes([45, 52], 1.0, sureness=0.55) + _notes([60], 1.0, 0.45)]
    transcribe("song", "guitar", store)
    assert [midi for _start, _end, midi in _written(store)] == [45, 52]
    assert filtered == []
