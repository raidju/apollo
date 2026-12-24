"""Tests for L5 grading."""

import json
import pathlib

import pytest

from apollo.onsets import PlayedEvent
from apollo.scoring import score_session

FIXTURES = pathlib.Path(__file__).parent / "fixtures"


def chart_note(note_id: int, start_s: float, midi: int, chord=None) -> dict:
    return {
        "id": note_id,
        "start_s": start_s,
        "end_s": start_s + 0.3,
        "midi": midi,
        "string": 0,
        "fret": 0,
        "chord": chord,
    }


def played(time_s: float, midi: int) -> PlayedEvent:
    return PlayedEvent(song_time_s=time_s, midi=midi, confidence=0.9)


@pytest.mark.parametrize(
    "offset_ms, grade",
    [
        (0, "perfect"),
        (-50, "perfect"),
        (49, "perfect"),
        (80, "good"),
        (-99, "good"),
        (-120, "early"),
        (140, "late"),
    ],
)
def test_timing_grades(offset_ms: float, grade: str) -> None:
    score = score_session(
        [chart_note(0, 2.0, 64)], [played(2.0 + offset_ms / 1000, 64)]
    )
    assert score.results[0].grade == grade
    assert score.results[0].timing_error_ms == pytest.approx(offset_ms, abs=0.1)


def test_too_far_off_is_a_miss_and_an_extra() -> None:
    score = score_session([chart_note(0, 2.0, 64)], [played(2.2, 64)])
    assert score.results[0].grade == "miss"
    assert score.extra_notes == 1


def test_wrong_pitch() -> None:
    score = score_session([chart_note(0, 2.0, 64)], [played(2.01, 65)])
    assert score.results[0].grade == "wrong_pitch"
    assert score.results[0].played_midi == 65


def test_nothing_played_is_a_miss() -> None:
    score = score_session([chart_note(0, 1.0, 40)], [])
    assert score.results[0].grade == "miss"
    assert score.hit_pct == 0.0


def test_extra_notes_do_not_cost_points() -> None:
    notes = [chart_note(0, 1.0, 40)]
    score = score_session(notes, [played(1.0, 40), played(3.0, 50), played(4.0, 52)])
    assert score.hit_pct == 100.0
    assert score.extra_notes == 2


def test_any_note_of_a_chord_counts_for_the_chord() -> None:
    notes = [
        chart_note(0, 1.0, 40, chord=0),
        chart_note(1, 1.0, 47, chord=0),
        chart_note(2, 1.0, 52, chord=0),
    ]
    score = score_session(notes, [played(1.02, 47)])
    assert [r.grade for r in score.results] == ["perfect"] * 3


def test_a_strum_without_chord_numbers_counts_as_one_chord() -> None:
    # Charts made from real songs don't number their chords yet.
    notes = [chart_note(0, 1.0, 40), chart_note(1, 1.012, 47), chart_note(2, 1.023, 52)]
    score = score_session(notes, [played(1.01, 47)])
    assert score.hit_pct == 100.0


def test_a_slow_strum_is_still_one_strum() -> None:
    # Real strums take up to about 0.1 s to cross the strings.
    notes = [chart_note(i, 1.0 + 0.03 * i, 40 + 5 * i) for i in range(4)]
    score = score_session(notes, [played(1.09, 55)])
    assert [r.grade for r in score.results] == ["perfect"] * 4
    assert score.results[0].timing_error_ms == 0.0


def test_a_strum_that_is_heard_as_several_notes_is_not_extra() -> None:
    heard = [played(1.0, 40), played(1.01, 47), played(1.0, 52)]
    score = score_session([chart_note(0, 1.0, 40), chart_note(1, 1.0, 52)], heard)
    assert score.hit_pct == 100.0
    assert score.extra_notes == 0


def test_an_uncharted_strum_is_one_extra() -> None:
    heard = [played(3.0, 40), played(3.0, 47), played(3.0, 52)]
    score = score_session([chart_note(0, 1.0, 40)], heard)
    assert score.results[0].grade == "miss"
    assert score.extra_notes == 1


def test_leftover_notes_of_a_matched_strum_are_not_a_wrong_note() -> None:
    # The second note was never played. The strum before it isn't a wrong try at it.
    heard = [played(1.0, 40), played(1.0, 47)]
    score = score_session([chart_note(0, 1.0, 40), chart_note(1, 1.1, 64)], heard)
    assert [r.grade for r in score.results] == ["perfect", "miss"]


def test_one_pluck_cannot_hit_two_chart_notes() -> None:
    # The same pluck can be heard twice, a few milliseconds apart.
    chart = [chart_note(0, 1.0, 60), chart_note(1, 1.125, 60)]
    score = score_session(chart, [played(1.0, 60), played(1.005, 60)])
    assert [r.grade for r in score.results] == ["perfect", "miss"]


def test_strumming_a_broken_chord_only_hits_its_first_note() -> None:
    chart = [chart_note(0, 1.0, 60), chart_note(1, 1.125, 64), chart_note(2, 1.25, 67)]
    score = score_session(chart, [played(1.0, midi) for midi in (60, 64, 67)])
    assert [r.grade for r in score.results] == ["perfect", "miss", "miss"]


def test_a_slow_strum_heard_as_two_plucks_has_no_extras() -> None:
    chart = [
        chart_note(i, 1.0 + 0.035 * i, midi) for i, midi in enumerate((48, 52, 55, 60))
    ]
    score = score_session(chart, [played(1.0, 48), played(1.1, 60)])
    assert score.hit_pct == 100.0
    assert score.extra_notes == 0


def test_fast_single_notes_are_not_a_strum() -> None:
    notes = [chart_note(0, 1.0, 40), chart_note(1, 1.075, 47)]
    score = score_session(notes, [played(1.0, 40)])
    assert [r.grade for r in score.results] == ["perfect", "miss"]


def test_a_played_note_goes_to_the_chart_note_it_is_closest_to() -> None:
    # Two quick E notes, but only the second was played (a little early).
    notes = [chart_note(0, 1.0, 64), chart_note(1, 1.1, 64)]
    score = score_session(notes, [played(1.09, 64)])
    assert [r.grade for r in score.results] == ["miss", "perfect"]


def test_right_note_beats_a_closer_wrong_note() -> None:
    notes = [chart_note(0, 1.0, 64)]
    score = score_session(notes, [played(1.0, 60), played(1.06, 64)])
    assert score.results[0].grade == "good"
    assert score.extra_notes == 1


def test_summary_numbers() -> None:
    notes = [chart_note(i, float(i), 60) for i in range(4)]
    plays = [played(0.0, 60), played(1.07, 60), played(2.0, 61)]
    score = score_session(notes, plays)
    assert [r.grade for r in score.results] == [
        "perfect",
        "good",
        "wrong_pitch",
        "miss",
    ]
    assert score.hit_pct == 50.0
    assert score.perfect_pct == 25.0
    assert score.mean_abs_timing_ms == pytest.approx(35.0)


def test_a_fast_run_of_single_notes_is_not_one_strum() -> None:
    # Each note follows the last one closely, but together they take too long.
    chart = [chart_note(i, 1.0 + i * 0.035, 60 + i) for i in range(5)]
    score = score_session(chart, [played(1.0, 60)])
    assert [r.grade for r in score.results] == ["perfect"] * 4 + ["miss"]


def test_notes_marked_as_one_chord_are_graded_together() -> None:
    # The chart says it's one chord, even though the second note starts later.
    chart = [chart_note(0, 1.0, 40, chord=0), chart_note(1, 1.2, 47, chord=0)]
    score = score_session(chart, [played(1.0, 40)])
    assert [r.grade for r in score.results] == ["perfect", "perfect"]


def test_saved_shape_matches_fixture() -> None:
    fixture = json.loads((FIXTURES / "session_score.json").read_text())
    saved = score_session([chart_note(0, 1.0, 64)], [played(1.0, 64)]).to_dict()
    assert saved["schema_version"] == 1
    assert set(fixture) <= set(saved)
    assert set(fixture["results"][0]) == set(saved["results"][0])
