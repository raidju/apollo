"""Finding the few seconds of a run that went worst."""

import pytest

from apollo.practice import Section
from apollo.trouble import find_trouble_spot

GAP_S = 0.5
# 40 single notes, half a second apart, from second 10 to second 30.
NOTES = [
    {"id": i, "start_s": 10 + i * GAP_S, "end_s": 10.4 + i * GAP_S, "midi": 60}
    for i in range(40)
]
SECTION = Section(10.0, 30.0)


def a_run(*missed: float, graded: int = 40) -> dict:
    """A run that missed the notes at these seconds. Fewer graded means it stopped early."""
    return {
        "missed_at_s": list(missed),
        "notes_graded": graded,
        "finished": graded == 40,
    }


def spot(*runs: dict, notes=NOTES, section=SECTION) -> tuple[float, float] | None:
    found = find_trouble_spot(notes, section, list(runs))
    return (found.start_s, found.end_s) if found else None


def test_it_finds_the_misses_with_a_note_on_each_side() -> None:
    assert spot(a_run(15.0, 15.5, 16.0, 16.5)) == pytest.approx((14.5, 17.4))


def test_the_place_with_the_most_misses_wins() -> None:
    more_later = a_run(11.0, 11.5, 12.0, 20.0, 20.5, 21.0, 21.5)
    assert spot(more_later) == pytest.approx((19.5, 22.4))
    equal = a_run(11.0, 11.5, 12.0, 20.0, 20.5, 21.0)
    assert spot(equal)[0] == pytest.approx(10.5)


def test_a_few_misses_here_and_there_are_not_a_trouble_spot() -> None:
    """Apollo misses some notes that were played right, so these mean nothing."""
    assert spot(a_run()) is None
    assert spot(a_run(20.0, 20.5)) is None
    assert spot(a_run(11.0, 14.0, 15.0, 18.0, 25.0)) is None


def test_a_place_that_went_right_last_time_is_not_a_trouble_spot() -> None:
    assert spot(a_run(15.0, 15.5, 16.0), a_run()) is None


def test_stopping_early_keeps_what_the_run_before_showed() -> None:
    """Pressing Finish at the start of the next loop must not lose the spot."""
    whole = a_run(20.0, 20.5, 21.0)
    assert spot(whole, a_run(graded=2)) == spot(whole)
    assert spot(whole, a_run(graded=30)) is None  # it got there, and played it right


def test_a_short_spot_gets_more_notes_around_it() -> None:
    fast = [
        {**note, "start_s": 10 + i / 8, "end_s": 10 + i / 8 + 0.1}
        for i, note in enumerate(NOTES)
    ]
    found = spot(a_run(12.0, 12.125, 12.25), notes=fast, section=Section(10.0, 15.0))
    assert 2.0 <= found[1] - found[0] <= 2.3
    assert found[0] < 12.0
    assert found[1] > 12.25


def test_it_stays_inside_the_section() -> None:
    assert spot(a_run(10.0, 10.5, 11.0))[0] == 10.0
    assert spot(a_run(28.5, 29.0, 29.5))[1] == pytest.approx(29.9)


def test_no_spot_when_it_is_most_of_what_is_looped_already() -> None:
    short = Section(14.0, 19.0)
    missed = (15.0, 15.5, 16.0, 16.5)
    assert spot(a_run(*missed, graded=10), section=short) is None


def test_strums_need_more_misses_and_each_one_counts_once() -> None:
    strums = [
        {**note, "id": 3 * note["id"] + string, "midi": 60 + 4 * string}
        for note in NOTES
        for string in range(3)
    ]

    def missed(count: int) -> dict:
        times = [20 + i * GAP_S for i in range(count) for _string in range(3)]
        return {"missed_at_s": times, "notes_graded": 120, "finished": True}

    assert spot(missed(5), notes=strums) is None
    assert spot(missed(6), notes=strums) == pytest.approx((19.5, 23.4))


def test_notes_that_moved_a_little_in_a_new_prep_still_match() -> None:
    assert spot(a_run(15.02, 15.48, 16.01)) is not None


def test_nothing_played_yet() -> None:
    assert spot() is None
    assert spot(a_run(), notes=[]) is None
