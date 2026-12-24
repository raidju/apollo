"""Tests for the genre benchmark itself: the scoring rules and the clip recipes."""

import numpy as np

from apollo.benchmark.accuracy import compare_notes
from apollo.benchmark.clips import RECIPES, _real_notes, make_clip


def _note(start_s: float, midi: int) -> dict:
    return {"start_s": start_s, "midi": midi}


REAL = [_note(0.0, 45), _note(0.5, 48), _note(1.0, 50)]


def test_perfect_copy_scores_100():
    result = compare_notes(REAL, REAL)
    assert result.correct == 3
    assert result.score == 100


def test_octave_slip_is_counted_apart_from_a_wrong_note():
    detected = [_note(0.0, 33), _note(0.5, 49), _note(1.0, 50)]
    result = compare_notes(REAL, detected)
    assert result.correct == 1
    assert result.wrong_octave == 1
    assert result.wrong_note == 1


def test_missed_and_extra_notes():
    detected = [_note(0.0, 45), _note(0.7, 60)]
    result = compare_notes(REAL, detected)
    assert result.missed == 2
    assert result.extra == 1


def test_note_outside_the_timing_window_does_not_count():
    result = compare_notes([_note(1.0, 45)], [_note(1.06, 45)], window_s=0.05)
    assert result.correct == 0
    assert result.missed == 1


def test_correct_note_is_not_used_up_by_a_closer_octave_slip():
    detected = [_note(0.001, 57), _note(0.03, 45)]
    result = compare_notes([_note(0.0, 45)], detected)
    assert result.correct == 1
    assert result.extra == 1


def test_nothing_detected_scores_zero():
    result = compare_notes(REAL, [])
    assert result.score == 0
    assert result.missed == 3


def test_every_recipe_fits_its_bars_and_has_a_unique_name():
    names = [recipe.name for recipe in RECIPES]
    assert len(names) == len(set(names))
    for recipe in RECIPES:
        last_step = recipe.bars * 16
        assert len(recipe.bass_roots) == recipe.bars, recipe.name
        assert recipe.pad_chords is None or len(recipe.pad_chords) == recipe.bars, (
            recipe.name
        )
        for step, length, _pitches in recipe.lead_notes:
            assert step + length <= last_step, recipe.name


def test_clip_is_the_same_every_time():
    recipe = next(recipe for recipe in RECIPES if recipe.name == "chiptune")
    first, second = make_clip(recipe), make_clip(recipe)
    assert np.array_equal(first.mix, second.mix)
    assert first.real_notes == second.real_notes == _real_notes(recipe)
