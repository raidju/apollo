"""Tests for picking the track that a guitar chart is made from."""

import numpy as np
import soundfile as sf

from apollo.lead_track import choose_lead_stem, find_source_stem, loudness_db
from apollo.store import SongStore


def _loudness(guitar=-60.0, other=-60.0, piano=-60.0, bass=-24.0) -> dict[str, float]:
    return {"guitar": guitar, "other": other, "piano": piano, "bass": bass}


def test_rock_song_uses_the_guitar():
    assert choose_lead_stem(_loudness(guitar=-20, other=-32)) == "guitar"


def test_guitar_wins_over_a_slightly_louder_synth():
    assert choose_lead_stem(_loudness(guitar=-24, other=-20)) == "guitar"


def test_song_without_guitar_uses_the_synth_lead():
    assert choose_lead_stem(_loudness(guitar=-40, other=-21)) == "other"


def test_riff_that_landed_in_the_bass_track_is_found_there():
    assert choose_lead_stem(_loudness(bass=-18)) == "bass"


def test_other_targets_always_use_their_own_track(tmp_path):
    assert find_source_stem("no_song", "bass", SongStore(tmp_path)) == "bass"


def test_choice_is_made_from_the_audio_files(tmp_path):
    store = SongStore(tmp_path)
    tone = np.sin(np.linspace(0, 3000, 44100))
    levels = {"guitar": 0.001, "other": 0.3, "piano": 0.001, "bass": 0.2}
    for stem, level in levels.items():
        path = store.stem_path("song", stem)
        path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(path), level * tone, 44100)
    assert find_source_stem("song", "guitar", store) == "other"


def test_silent_and_missing_files_count_as_silence(tmp_path):
    silent = tmp_path / "silent.wav"
    sf.write(str(silent), np.zeros(1000), 44100)
    assert loudness_db(silent) == -120
    assert loudness_db(tmp_path / "missing.wav") == -120
