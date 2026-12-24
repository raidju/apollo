"""Tests for saved practice results: what is kept, and what counts as a best score."""

import pytest

from apollo import history
from apollo.practice import PracticeClock, Section, practice_chart
from apollo.scoring import NoteResult, SessionScore, score_session
from apollo.store import SongStore

EMPTY = {"schema_version": 1, "runs": []}
SONG_CHART = {
    "notes": [
        {"id": i, "start_s": float(i), "end_s": i + 0.5, "midi": 60, "chord": None}
        for i in range(10)
    ]
}


def make_score(grades: list[str], first_id: int = 0) -> SessionScore:
    """A score with these grades. The timing error is 20 ms late for every hit."""
    results = []
    for note_id, grade in enumerate(grades, start=first_id):
        hit = grade == "perfect"
        results.append(
            NoteResult(note_id, grade, 20.0 if hit else None, 60 if hit else None)
        )
    hit_pct = 100.0 * grades.count("perfect") / len(grades)
    return SessionScore(hit_pct, hit_pct, 20.0, 1, results)


def a_run(
    hits: int = 4,
    day: int = 1,
    speed_pct: int = 100,
    notes: int = 4,
    start_s: float = 0.0,
):
    """A run over a 4-note section, with this many hits. notes=2 means it stopped early."""
    section = Section(start_s, start_s + 4.0)
    clock = PracticeClock(start_s, speed_pct)
    chart = practice_chart(SONG_CHART, section, clock)
    grades = ["perfect"] * hits + ["miss"] * (notes - hits)
    score = make_score(grades, first_id=int(start_s))
    played_at = f"2026-12-{day:02d}T16:00:00"
    return history.make_run(
        chart, score, section.start_s, section.end_s, played_at, clock
    )


def saved(*runs: dict) -> dict:
    data = EMPTY
    for run in runs:
        data = history.add_run(data, run)
    return data


def test_a_run_remembers_what_was_played_and_how_it_went() -> None:
    clock = PracticeClock(3.0, 75)
    chart = practice_chart(SONG_CHART, Section(3.0, 7.0), clock)
    chart["chord_mode"] = "roots"
    score = make_score(["perfect", "miss", "perfect", "miss"], first_id=3)
    run = history.make_run(chart, score, 3.0, 7.0, "2026-12-23T16:00:00", clock)
    assert run == {
        "target": "guitar",
        "start_s": 3.0,
        "end_s": 7.0,
        "speed_pct": 75,
        "chord_mode": "roots",
        "played_at": "2026-12-23T16:00:00",
        "finished": True,
        "waited": False,
        "after_restart": False,
        "notes_graded": 4,
        "hit_pct": 50.0,
        "perfect_pct": 50.0,
        "usual_timing_error_ms": 20.0,
        "extra_notes": 1,
        "missed_at_s": [4.0, 6.0],
    }


def test_a_run_through_the_whole_song_needs_no_clock() -> None:
    score = make_score(["perfect"] * 9 + ["miss"])
    run = history.make_run(SONG_CHART, score, 0.0, 12.0, "2026-12-23T16:00:00")
    assert (run["speed_pct"], run["chord_mode"]) == (100, "as_played")
    assert run["missed_at_s"] == [9.0]
    assert run["finished"]


def test_a_run_that_stopped_early_is_not_finished() -> None:
    assert not a_run(hits=2, notes=2)["finished"]


def test_adding_a_run_numbers_it_and_leaves_the_old_data_alone() -> None:
    data = saved(a_run(), a_run())
    assert [run["run_id"] for run in data["runs"]] == [1, 2]
    assert EMPTY["runs"] == []


def test_listening_without_playing_is_not_worth_saving() -> None:
    chart_notes = [{"id": 0, "start_s": 0.0, "midi": 60, "chord": None}]
    assert not history.is_worth_saving(score_session([], []))
    assert not history.is_worth_saving(score_session(chart_notes, []))
    assert history.is_worth_saving(make_score(["perfect", "miss"]))


def test_best_run_is_the_highest_finished_score() -> None:
    stopped_early = a_run(hits=2, notes=2)  # 100% of the two notes that went by
    data = saved(a_run(hits=2), a_run(hits=3), stopped_early, a_run(hits=1))
    assert history.best_run(data["runs"])["hit_pct"] == 75.0
    assert history.best_run([stopped_early]) is None


def test_a_run_that_waited_for_the_player_is_not_a_best_score() -> None:
    score = make_score(["perfect"] * 10)
    run = history.make_run(
        SONG_CHART, score, 0.0, 12.0, "2026-12-23T16:00:00", waited=True
    )
    assert run["finished"]
    assert run["waited"]
    assert history.best_run([run]) is None


def test_equal_scores_go_to_the_faster_run() -> None:
    data = saved(a_run(speed_pct=50), a_run(speed_pct=90), a_run(speed_pct=70))
    assert history.best_run(data["runs"])["speed_pct"] == 90


def test_runs_of_one_section() -> None:
    data = saved(a_run(start_s=0.0), a_run(start_s=4.0), a_run(start_s=0.0))
    assert [r["run_id"] for r in history.section_runs(data, 0.0, 4.0)] == [1, 3]
    roots = {**a_run(), "chord_mode": "roots"}
    data = history.add_run(data, roots)
    assert [r["run_id"] for r in history.section_runs(data, 0.0, 4.0, "roots")] == [4]
    # Times that went through a screen and back can be off by a hair.
    assert [r["run_id"] for r in history.section_runs(data, 4.001, 7.999)] == [2]


def test_song_score_is_the_average_of_each_sections_best() -> None:
    data = saved(a_run(hits=1), a_run(hits=4), a_run(hits=2, start_s=4.0))
    assert history.song_score(data) == pytest.approx(75.0)
    assert history.song_score(EMPTY) is None


def test_song_score_counts_a_section_once_even_if_its_times_are_off_by_a_hair() -> None:
    first_try = {**a_run(hits=1), "start_s": 0.004}
    data = saved(first_try, {**a_run(hits=4), "start_s": 0.006})
    assert history.song_score(data) == pytest.approx(100.0)


def test_last_run_is_the_newest() -> None:
    before_clock_change = {**a_run(), "played_at": "2026-11-01T01:50:00-06:00"}
    after_clock_change = {
        **a_run(speed_pct=80),
        "played_at": "2026-11-01T01:10:00-07:00",
    }
    data = saved(before_clock_change, after_clock_change)
    assert history.last_run(data)["speed_pct"] == 80
    assert history.last_run(EMPTY) is None


def test_accuracy_by_day_counts_every_note_once() -> None:
    # Day 1: 2 of 2 notes, then 1 of 4 notes. That is 3 of 6, not the average of 100% and 25%.
    data = saved(a_run(day=2), a_run(hits=2, notes=2, day=1), a_run(hits=1, day=1))
    assert history.accuracy_by_day(data["runs"]) == [
        {"day": "2026-12-01", "hit_pct": pytest.approx(50.0)},
        {"day": "2026-12-02", "hit_pct": pytest.approx(100.0)},
    ]


def test_history_survives_closing_the_app(tmp_path) -> None:
    assert SongStore(tmp_path).read_history("song") == EMPTY
    SongStore(tmp_path).add_run("song", a_run(hits=3))
    SongStore(tmp_path).add_run("song", a_run(hits=4))
    runs = SongStore(tmp_path).read_history("song")["runs"]
    assert [run["hit_pct"] for run in runs] == [75.0, 100.0]


# ── offering a faster speed ──────────────────────────────────────────────

SINGLE_NOTES = SONG_CHART["notes"][:4]
CHORDS = [
    {"id": i, "start_s": float(i // 2), "end_s": i // 2 + 0.5, "midi": 60 + i}
    for i in range(4)
]


def clean(speed_pct: int = 75, **changes) -> dict:
    return {**a_run(speed_pct=speed_pct), **changes}


def test_three_clean_runs_in_a_row_offer_the_next_speed() -> None:
    data = saved(clean(), clean())
    assert history.faster_speed_offer(data, SINGLE_NOTES) is None
    data = history.add_run(data, clean())
    assert history.faster_speed_offer(data, SINGLE_NOTES) == 80


def test_an_offer_the_player_ignores_comes_back_three_clean_runs_later() -> None:
    offers = [
        history.faster_speed_offer(saved(*[clean()] * count), SINGLE_NOTES)
        for count in range(1, 8)
    ]
    assert offers == [None, None, 80, None, None, 80, None]


@pytest.mark.parametrize(
    "not_clean",
    [
        clean(hit_pct=84.0),
        clean(finished=False),
        clean(waited=True),  # this is also how hands-free saves a run it slowed down
        clean(speed_pct=80),
        clean(speed_pct=70),
    ],
)
def test_the_count_starts_over_after_a_run_that_does_not_count(not_clean) -> None:
    data = saved(clean(), clean(), not_clean, clean())
    assert history.faster_speed_offer(data, SINGLE_NOTES) is None
    data = saved(clean(), clean(), not_clean, clean(), clean(), clean())
    assert history.faster_speed_offer(data, SINGLE_NOTES) == 80


@pytest.mark.parametrize(
    "change", [{"start_s": 4.0}, {"chord_mode": "roots"}, {"target": "bass"}]
)
def test_other_sections_and_chord_settings_are_counted_on_their_own(change) -> None:
    data = saved(clean(), clean(), clean(**change), clean())
    assert history.faster_speed_offer(data, SINGLE_NOTES) == 80
    data = saved(clean(), clean(), clean(**change))
    assert history.faster_speed_offer(data, SINGLE_NOTES) is None


def test_no_offer_at_full_speed_or_before_the_first_run() -> None:
    full_speed = saved(*[clean(speed_pct=100)] * 3)
    assert history.faster_speed_offer(full_speed, SINGLE_NOTES) is None
    assert history.faster_speed_offer(EMPTY, SINGLE_NOTES) is None


def test_chords_need_a_lower_score_because_they_are_harder_to_hear() -> None:
    data = saved(*[clean(hit_pct=72.0)] * 3)
    assert history.faster_speed_offer(data, SINGLE_NOTES) is None
    assert history.faster_speed_offer(data, CHORDS) == 80


def test_the_score_needed_depends_on_how_many_notes_are_in_chords() -> None:
    assert history.clean_run_pct(SINGLE_NOTES) == 85.0
    assert history.clean_run_pct(CHORDS) == 70.0
    half_chords = CHORDS[:2] + SINGLE_NOTES[2:]
    assert history.clean_run_pct(half_chords) == pytest.approx(77.5)


def test_giving_up_well_into_a_try_starts_the_count_of_clean_runs_again() -> None:
    gave_up_before = clean(after_restart=True)
    data = saved(clean(), clean(), gave_up_before)
    assert history.faster_speed_offer(data, SINGLE_NOTES) is None
    data = saved(clean(), clean(), gave_up_before, clean(), clean())
    assert history.faster_speed_offer(data, SINGLE_NOTES) == 80


def test_runs_saved_before_restarts_were_kept_still_count() -> None:
    old = clean()
    old.pop("after_restart", None)
    assert history.faster_speed_offer(saved(old, old, old), SINGLE_NOTES) == 80


# ── struggling ───────────────────────────────────────────────────────────


def rough(**changes) -> dict:
    return clean(**{"hit_pct": 40.0, **changes})


def test_two_rough_runs_in_a_row_mean_the_player_is_struggling() -> None:
    assert not history.is_struggling(EMPTY, SINGLE_NOTES)
    assert not history.is_struggling(saved(rough()), SINGLE_NOTES)
    assert history.is_struggling(saved(rough(), rough()), SINGLE_NOTES)
    # It doesn't matter if the player paused or went back.
    assert history.is_struggling(saved(rough(waited=True), rough()), SINGLE_NOTES)


@pytest.mark.parametrize(
    "other", [clean(), rough(finished=False), rough(speed_pct=90), rough(start_s=4.0)]
)
def test_not_struggling_if_either_run_was_something_else(other) -> None:
    assert not history.is_struggling(saved(rough(), other), SINGLE_NOTES)
    assert not history.is_struggling(saved(other, rough()), SINGLE_NOTES)


def test_a_middling_run_is_neither_clean_nor_rough() -> None:
    middling = saved(*[clean(hit_pct=75.0)] * 3)
    assert not history.is_struggling(middling, SINGLE_NOTES)
    assert history.faster_speed_offer(middling, SINGLE_NOTES) is None
