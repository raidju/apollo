"""Tests for working out how low a song's guitar is tuned."""

from apollo.tuning import STANDARD, detect_tuning, retune_message, tuning_name


def _notes(*pitches: int) -> list[dict]:
    return [{"midi": midi} for midi in pitches]


def test_normal_song_stays_in_standard():
    assert detect_tuning(_notes(40, 43, 45, 52, 57, 64)) == STANDARD
    assert detect_tuning([]) == STANDARD


def test_riff_on_a_low_d_is_drop_d():
    tuning = detect_tuning(_notes(38, 38, 38, 45, 50, 41, 48, 53))
    assert tuning_name(tuning) == "Drop D"


def test_riff_on_a_low_c_sharp_is_c_sharp_standard():
    tuning = detect_tuning(_notes(37, 40, 42, 37, 44, 49))
    assert tuning_name(tuning) == "C# standard"


def test_one_stray_low_note_does_not_change_the_tuning():
    assert detect_tuning(_notes(38, *[45, 48, 50, 52] * 5)) == STANDARD


def test_high_melody_with_leaked_bass_stays_in_standard():
    assert detect_tuning(_notes(*[36] * 3, *[72, 76, 79, 74] * 5)) == STANDARD


def test_stray_note_below_the_riff_does_not_set_the_tuning():
    tuning = detect_tuning(_notes(34, *[38, 38, 45, 50] * 10))
    assert tuning_name(tuning) == "Drop D"


def test_the_player_is_told_to_retune_for_a_low_song() -> None:
    assert retune_message(STANDARD) == ""
    drop_c = [36, 43, 48, 53, 57, 62]
    assert retune_message(drop_c) == "Tune your guitar to Drop C: C G C F A D"
