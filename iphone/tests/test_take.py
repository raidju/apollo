"""The listening and scoring, fed the way an iPhone would feed it."""

import numpy as np
import pytest
from apollo_iphone import take as takes


@pytest.fixture
def notes(resources):
    return takes.load_notes(resources / "chart.json")


@pytest.fixture
def guitar(resources):
    return takes.read_wav(resources / "guitar.wav")


def play(notes, sound, sample_rate, late_s=0.0, delay_s=0.0, starts_at_s=0.0):
    """Feed a recording in blocks of 0.1 s. late_s shifts it, like a slow phone."""
    take = takes.Take(notes, sample_rate, delay_s)
    size = sample_rate // 10
    for start in range(0, len(sound), size):
        time_s = starts_at_s + start / sample_rate + late_s
        take.add(time_s, sound[start : start + size])
    return take


def test_the_sample_guitar_scores_well(notes, resources):
    result = takes.score_recording(notes, resources / "guitar.wav")
    assert result["hit_pct"] > 95
    assert result["notes_reached"] == len(notes)


def test_iphone_sample_rate_scores_the_same(notes, guitar):
    sound, rate = guitar
    old = np.arange(len(sound)) / rate
    new = np.arange(int(len(sound) * 48000 / rate)) / 48000
    at_48k = np.interp(new, old, sound).astype(np.float32)
    assert play(notes, at_48k, 48000).finish()["hit_pct"] > 95


def test_silence_scores_nothing(notes):
    result = play(notes, np.zeros(44100 * 10, dtype=np.float32), 44100).finish()
    assert result["hit_pct"] == 0
    assert result["usual_timing_error_ms"] is None


def test_the_timing_fix_takes_out_a_steady_delay(notes, guitar):
    sound, rate = guitar
    sound = sound[: rate * 13]
    late = play(notes, sound, rate, late_s=0.08).finish()
    error = late["usual_timing_error_ms"]
    assert error == pytest.approx(80, abs=15)
    fixed = play(notes, sound, rate, late_s=0.08, delay_s=error / 1000).finish()
    assert abs(fixed["usual_timing_error_ms"]) < 5
    assert fixed["perfect_pct"] > late["perfect_pct"]


def test_stopping_early_only_grades_what_was_reached(notes, guitar):
    sound, rate = guitar
    result = play(notes, sound[: rate * 9], rate).finish()
    assert 0 < result["notes_reached"] < 20
    assert result["hit_pct"] > 90


def test_missing_sound_does_not_shift_the_rest(notes, guitar):
    sound, rate = guitar
    take = takes.Take(notes, rate)
    size = rate // 10
    for number, start in enumerate(range(0, len(sound), size)):
        if number not in (1, 2, 3):  # nothing is played there
            take.add(start / rate, sound[start : start + size])
    result = take.finish()
    assert result["holes"] == 1
    assert result["hit_pct"] > 95


def test_no_sound_at_all_still_gives_a_result(notes):
    assert takes.Take(notes, 48000).finish()["notes_reached"] == 0


def test_the_recording_is_saved(notes, guitar, tmp_path):
    sound, rate = guitar
    take = play(notes, sound[:rate], rate)
    take.finish()
    take.save_sound(tmp_path / "take.wav")
    saved, saved_rate = takes.read_wav(tmp_path / "take.wav")
    assert saved_rate == rate
    assert np.allclose(saved, sound[:rate], atol=0.001)


def test_the_tab_puts_a_note_on_the_line_when_it_is_due(notes):
    lines = takes.tab_lines(notes, notes[0]["start_s"]).split("\n")
    assert len(lines) == 6
    assert lines[5].startswith("E-----0")
    assert {len(line) for line in lines} == {31}
