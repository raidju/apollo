"""What earns each achievement, what doesn't, and that earned ones stay."""

import json
import pathlib

import pytest

from apollo import achievements, ui
from apollo.achievements import SongPractice
from apollo.settings import LAUNCHES
from apollo.store import SongStore
from apollo.ui.api import Api

WEB = pathlib.Path(ui.__file__).parent / "web" / "js"

NOTHING = {"schema_version": 1, "earned": {}}

PARTS = [
    {"part_id": 1, "name": "Part 1", "start_s": 0.0, "end_s": 10.0},
    {"part_id": 2, "name": "Part 2", "start_s": 10.0, "end_s": 20.0},
]
PART_1 = (0.0, 10.0)
PART_2 = (10.0, 20.0)
WHOLE_SONG = (0.0, 21.5)


def note(number: int, start_s: float, string: int = 0) -> dict:
    return {
        "id": number,
        "start_s": start_s,
        "end_s": start_s + 0.4,
        "midi": [40, 45, 50, 55, 59, 64][string],
        "string": string,
        "fret": 0,
        "chord": None,
    }


# One note a second, so 10 in each part.
SINGLE_NOTES = {
    "schema_version": 1,
    "instrument": "guitar",
    "tuning": [40, 45, 50, 55, 59, 64],
    "capo": 0,
    "notes": [note(i, float(i)) for i in range(20)],
}
CHORDS = {
    **SINGLE_NOTES,
    "notes": [
        {**note(3 * i + string, float(i), string), "chord": i}
        for i in range(20)
        for string in range(3)
    ],
}


def run(section=PART_1, day=1, **changes) -> dict:
    return {
        "run_id": day,
        "target": "guitar",
        "start_s": section[0],
        "end_s": section[1],
        "speed_pct": 100,
        "chord_mode": "as_played",
        "played_at": f"2027-01-{day:02d}T18:00:00-07:00",
        "finished": True,
        "waited": False,
        "notes_graded": 10,
        "hit_pct": 90.0,
        "missed_at_s": [],
        **changes,
    }


def song(*runs, chart=SINGLE_NOTES, parts=PARTS) -> SongPractice:
    return SongPractice(list(runs), parts, chart)


def earned(*songs) -> set[str]:
    return set(achievements.update(NOTHING, list(songs))["earned"])


def row(name: str, *songs) -> dict:
    rows = achievements.rows(NOTHING, list(songs))
    return next(r for r in rows if r["id"] == name)


def test_nothing_is_earned_before_playing() -> None:
    assert earned() == set()
    assert earned(song()) == set()


def test_first_take_needs_a_run_that_got_to_the_end() -> None:
    assert "first_take" not in earned(song(run(finished=False)))
    assert "first_take" in earned(song(run(hit_pct=20.0)))


@pytest.mark.parametrize(
    "changes",
    [
        {"hit_pct": 84.0},
        {"finished": False},
        {"waited": True},
        {"section": (0.0, 9.0)},  # not a part
    ],
)
def test_not_a_clean_part(changes) -> None:
    assert "clean_part" not in earned(song(run(**changes)))


def test_a_clean_part_counts_at_any_speed() -> None:
    assert "clean_part" in earned(song(run(speed_pct=50, hit_pct=85.0)))


def test_chords_need_fewer_notes_to_be_clean() -> None:
    assert "clean_part" in earned(song(run(hit_pct=70.0), chart=CHORDS))
    assert "clean_part" not in earned(song(run(hit_pct=69.0), chart=CHORDS))


def test_a_few_notes_are_too_short_to_be_clean() -> None:
    short = [{"part_id": 1, "name": "Part 1", "start_s": 0.0, "end_s": 7.0}]
    assert "clean_part" not in earned(song(run((0.0, 7.0)), parts=short))


def test_three_songs() -> None:
    assert row("three_songs", song(run(), run()), song(run()))["have"] == 2
    assert "three_songs" in earned(song(run()), song(run()), song(run()))


def test_turned_around_needs_the_same_speed() -> None:
    bad = run(hit_pct=60.0)
    assert "turned_around" in earned(song(bad, run()))
    assert "turned_around" not in earned(song(bad, run(speed_pct=70)))
    assert "turned_around" not in earned(song(bad, run(PART_2)))
    assert "turned_around" not in earned(song(run(hit_pct=80.0), run()))
    assert "turned_around" not in earned(song(run(), bad))


def test_up_to_speed_needs_the_slow_one_first() -> None:
    slow = run(speed_pct=70)
    assert "up_to_speed" in earned(song(slow, run()))
    assert "up_to_speed" not in earned(song(run(), slow))
    assert "up_to_speed" not in earned(song(slow, run(speed_pct=90)))
    assert "up_to_speed" not in earned(song(run(speed_pct=70, hit_pct=50.0), run()))


def test_full_chords_needs_chords() -> None:
    runs = (run(chord_mode="roots"), run())
    assert "full_chords" in earned(song(*runs, chart=CHORDS))
    assert "full_chords" not in earned(song(*runs, chart=SINGLE_NOTES))
    assert "full_chords" not in earned(song(run(), chart=CHORDS))


def test_every_part_shows_the_song_that_is_closest() -> None:
    halfway = song(run(PART_1), run(PART_1))
    assert (row("every_part", song(), halfway)["have"]) == 1
    assert "every_part" not in earned(halfway)
    assert "every_part" in earned(halfway, song(run(PART_1), run(PART_2)))
    assert "every_part" not in earned(song(run(PART_1), parts=PARTS[:1]))


def test_start_to_finish_is_at_full_speed_and_as_written() -> None:
    assert "start_to_finish" in earned(song(run(WHOLE_SONG)))
    assert "start_to_finish" not in earned(song(run(WHOLE_SONG, speed_pct=90)))
    assert "start_to_finish" not in earned(song(run(WHOLE_SONG, chord_mode="roots")))
    assert "start_to_finish" not in earned(song(run(PART_1)))


def test_days_do_not_have_to_be_in_a_row() -> None:
    days = [run(day=day) for day in (1, 1, 4, 9, 20)]
    assert row("five_days", song(*days))["have"] == 4
    data = achievements.update(NOTHING, [song(*days), song(run(day=25))])
    assert data["earned"]["five_days"]["earned_at"] == "2027-01-25T18:00:00-07:00"
    assert "twenty_days" not in data["earned"]
    assert "twenty_days" in earned(song(*[run(day=day) for day in range(1, 21)]))


def test_minutes_count_the_time_it_really_took() -> None:
    # 10 seconds of song at half speed is 20 seconds of playing
    slow = [run(speed_pct=50) for _ in range(359)]
    assert row("two_hours", song(*slow))["have"] == 119
    assert "two_hours" in earned(song(*slow, run(speed_pct=50)))


def test_a_song_without_a_chart_still_counts_for_days_and_songs() -> None:
    no_chart = song(run(), chart=None, parts=[])
    assert earned(no_chart) == {"first_take"}
    assert row("five_days", no_chart)["have"] == 1


def test_an_earned_one_stays_when_its_song_is_deleted() -> None:
    data = achievements.update(NOTHING, [song(run())])
    later = achievements.update(data, [])
    assert later == data
    first = next(r for r in achievements.rows(later, []) if r["id"] == "first_take")
    assert (first["have"], first["need"]) == (1, 1)
    assert first["is_new"]
    seen = achievements.rows(achievements.mark_seen(later), [])
    assert not any(r["is_new"] for r in seen)


def test_each_achievement_opens_its_own_launch() -> None:
    launches = achievements.launches(NOTHING)
    assert [x["id"] for x in launches if x["unlocked"]] == ["rows", "slice", "roll"]
    assert len({x["id"] for x in launches}) == 14
    data = achievements.update(NOTHING, [song(run(hit_pct=20.0))])
    opened = [x["id"] for x in achievements.launches(data) if x["unlocked"]]
    assert opened == ["rows", "slice", "roll", "letters"]


# ── through the window's calls ───────────────────────────────────────────


def save_song(root, *runs) -> SongStore:
    store = SongStore(root)
    done = {"guitar": "done"}
    store.write_song(
        "aaa",
        {
            "schema_version": 1,
            "song_id": "aaa",
            "title": "First",
            "stages": {
                "ingest": "done",
                "separate": "done",
                "transcribe": done,
                "chart": done,
            },
            "error": None,
        },
    )
    store.write_chart("aaa", "guitar", SINGLE_NOTES)
    store.write_parts("aaa", "guitar", {"schema_version": 1, "parts": PARTS})
    for saved in runs:
        store.add_run("aaa", saved)
    return store


def new_ones(api: Api) -> list[str]:
    answer = api.list_achievements()
    json.dumps(answer)  # it is sent to the page
    return [r["id"] for r in answer["achievements"] if r["is_new"]]


def test_the_page_hears_about_a_new_one_once(tmp_path) -> None:
    store = save_song(tmp_path, run())
    api = Api(tmp_path)
    assert new_ones(api) == ["first_take", "clean_part"]
    assert new_ones(api) == ["first_take", "clean_part"]  # until the page says so
    api.achievements_seen()
    assert new_ones(api) == []
    store.add_run("aaa", run(PART_2))
    assert new_ones(api) == ["every_part"]
    assert [s["title"] for s in api.list_songs()] == ["First"]


@pytest.mark.parametrize("text", ["not json", '{"schema_version": 1, "earned": [1]}'])
def test_a_damaged_file_is_worked_out_again(tmp_path, text) -> None:
    store = save_song(tmp_path, run())
    store.achievements_path().write_text(text, encoding="utf-8")
    assert new_ones(Api(tmp_path)) == ["first_take", "clean_part"]


def test_a_launch_can_be_picked_once_it_is_earned(tmp_path) -> None:
    save_song(tmp_path / "songs", run(hit_pct=20.0))
    api = Api(tmp_path / "songs")
    assert api.get_settings()["launches"] == ["rows", "slice", "roll"]
    assert "error" in api.save_settings({"launch": "letters"})
    api.list_achievements()
    assert api.get_settings()["launches"] == ["rows", "slice", "roll", "letters"]
    assert api.save_settings({"launch": "letters"})["launch"] == "letters"
    assert "error" in api.save_settings({"launch": "line"})


def test_every_launch_is_in_the_app() -> None:
    """The page draws them, so a missing one would only show when it is picked."""
    ids = [launch["id"] for launch in achievements.launches(NOTHING)]
    assert ids == list(LAUNCHES)
    drawn = "".join(
        (WEB / name).read_text(encoding="utf-8")
        for name in ("launch.js", "launches-earned.js")
    )
    assert all(f"\n    {launch}(scene, t, exit) {{" in drawn for launch in ids)


def test_no_songs_folder_yet(tmp_path) -> None:
    assert new_ones(Api(tmp_path / "missing")) == []
    assert not (tmp_path / "missing").exists()
