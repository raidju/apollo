"""Songs with a low-tuned guitar are listened to twice, the second time an octave higher.

On the guitar track, a note whose start is only faintly heard is left out.

The note finder itself is replaced here, so these tests run without the ML extras.
"""

import sys
from types import ModuleType, SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from apollo import transcribe as transcribe_module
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
    """Replace the note finder. Set .notes to what it hears; .lengths_s records the audio."""

    listens = SimpleNamespace(notes=[], lengths_s=[])

    def fake_note_finder(path, shortest_note_ms, min_start_sureness):
        listens.lengths_s.append(sf.info(str(path)).duration)
        return listens.notes[len(listens.lengths_s) - 1]

    monkeypatch.setattr(transcribe_module, "_run_note_finder", fake_note_finder)
    return listens


def _notes(pitches: list[int], step_s: float) -> list[tuple]:
    return [
        (i * step_s, (i + 0.8) * step_s, midi, 0.6) for i, midi in enumerate(pitches)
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
        for start, end, midi, _loudness in _notes(really_played, 1.0)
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


@pytest.fixture
def basic_pitch(monkeypatch):
    """Replace the Basic Pitch package with one that is less sure of each higher note."""
    note_starts = {40: 0.9, 45: 0.65, 52: 0.55}  # how sure it is of each start

    def fake_predict(path, model, onset_threshold=0.5, **_settings):
        sure = [
            midi
            for midi, sureness in note_starts.items()
            if sureness >= onset_threshold
        ]
        return None, None, _notes(sure, 1.0)

    package = ModuleType("basic_pitch")
    package.ICASSP_2022_MODEL_PATH = "model"
    inference = ModuleType("basic_pitch.inference")
    inference.predict = fake_predict
    monkeypatch.setitem(sys.modules, "basic_pitch", package)
    monkeypatch.setitem(sys.modules, "basic_pitch.inference", inference)


def test_a_guitar_note_whose_start_is_barely_heard_is_left_out(store, basic_pitch):
    transcribe("song", "guitar", store)
    assert [midi for _start, _end, midi in _written(store)] == [40, 45]


def test_faint_starts_are_kept_when_the_lead_is_not_a_guitar(store, basic_pitch):
    synth, sample_rate = sf.read(str(store.stem_path("song", "guitar")))
    sf.write(str(store.stem_path("song", "other")), synth, sample_rate)
    sf.write(str(store.stem_path("song", "guitar")), synth / 1000, sample_rate)
    transcribe("song", "guitar", store)
    assert [midi for _start, _end, midi in _written(store)] == [40, 45, 52]
