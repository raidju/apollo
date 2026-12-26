"""What the Songs and Song screens show."""

import pytest

from apollo import overview


def part(part_id: int, start_s: float, end_s: float, name: str | None = None) -> dict:
    return {
        "part_id": part_id,
        "name": name or f"Part {part_id}",
        "start_s": start_s,
        "end_s": end_s,
        "made_by_player": False,
    }


PARTS = [part(1, 0.5, 20.0), part(2, 21.0, 45.0), part(3, 46.0, 70.0)]


def run(start_s: float, end_s: float, hit_pct: float, **changes) -> dict:
    return {
        "start_s": start_s,
        "end_s": end_s,
        "hit_pct": hit_pct,
        "speed_pct": 100,
        "chord_mode": "as_played",
        "played_at": "2026-12-24T10:00:00-07:00",
        "finished": True,
        "waited": False,
        **changes,
    }


def history(*runs: dict) -> dict:
    return {"runs": list(runs)}


@pytest.mark.parametrize(
    ("start_s", "end_s", "name"),
    [
        (21.0, 45.0, "Part 2"),
        (0.0, 72.5, "Whole song"),
        (61.2, 65.9, "1:01 to 1:05"),
    ],
)
def test_a_stretch_of_the_song_gets_a_name(start_s, end_s, name) -> None:
    assert overview.place_name(PARTS, start_s, end_s) == name


def test_part_rows_show_the_best_run_with_its_speed_and_chords() -> None:
    data = history(
        run(21.0, 45.0, 60.0),
        run(21.0, 45.0, 90.0, speed_pct=70, chord_mode="power"),
        run(21.0, 45.0, 99.0, finished=False),
    )
    first, second, _third = overview.part_rows(PARTS, data)
    assert (first["times_played"], first["best_hit_pct"]) == (0, None)
    assert second["times_played"] == 3
    assert second["best_hit_pct"] == 90.0
    assert (second["best_speed_pct"], second["best_chord_mode"]) == (70, "power")


def test_next_up_is_the_first_part_not_going_well() -> None:
    new_song = overview.next_up(PARTS, history())
    assert (new_song["name"], new_song["speed_pct"]) == ("Part 1", 100)

    data = history(run(0.5, 20.0, 85.0), run(21.0, 45.0, 60.0, speed_pct=70))
    place = overview.next_up(PARTS, data)
    assert (place["name"], place["speed_pct"]) == ("Part 2", 70)


def test_next_up_is_the_weakest_part_once_all_are_going_well() -> None:
    data = history(run(0.5, 20.0, 95.0), run(21.0, 45.0, 90.0), run(46.0, 70.0, 82.0))
    assert overview.next_up(PARTS, data)["name"] == "Part 3"
    assert overview.next_up([], data) is None


def test_continue_goes_back_to_the_last_run() -> None:
    assert overview.continue_at(PARTS, history()) is None
    data = history(
        run(0.5, 20.0, 95.0), run(21.0, 45.0, 60.0, speed_pct=75, chord_mode="roots")
    )
    assert overview.continue_at(PARTS, data) == {
        "name": "Part 2",
        "start_s": 21.0,
        "end_s": 45.0,
        "speed_pct": 75,
        "chord_mode": "roots",
    }


def test_latest_understands_different_time_zones() -> None:
    evening = {"played_at": "2026-12-24T20:00:00-07:00"}  # 03:00 in London
    earlier = {"played_at": "2026-12-25T01:00:00+00:00"}
    assert overview.latest([evening, earlier]) is evening
    assert overview.latest([]) is None


def test_looping_a_hard_bit_never_changes_the_songs_score() -> None:
    part_run = run(21.0, 45.0, 90.0)
    hard_bit = run(30.0, 34.0, 20.0)
    both = overview.song_progress(PARTS, history(part_run, hard_bit))
    assert both["score_pct"] == 90.0
    assert overview.song_progress(PARTS, history(hard_bit))["score_pct"] is None

    saved_as_a_part = [*PARTS, part(4, 30.0, 34.0, "Hard bit")]
    counted = overview.song_progress(saved_as_a_part, history(part_run, hard_bit))
    assert counted["score_pct"] == 55.0

    whole_song = run(0.0, 72.5, 70.0)
    assert overview.song_progress(PARTS, history(whole_song))["score_pct"] == 70.0


def song(song_id: str, last_played_at: str | None, **changes) -> dict:
    """A song on the home menu, with only what the plan looks at."""
    return {
        "id": song_id,
        "last_played_at": last_played_at,
        "next_up": {"name": "Part 1", "start_s": 0.5, "end_s": 20.0},
        **changes,
    }


def test_tonight_starts_with_the_songs_played_last() -> None:
    plan = overview.tonight(
        [
            song("new", None),
            song("monday", "2026-12-21T20:00:00-07:00"),
            song("not ready", None, next_up=None),
            song("newer", None),
            # Earlier than it looks: this is 19:00 in Denver
            song("abroad", "2026-12-22T03:00:00+01:00"),
        ]
    )
    assert [place["song_id"] for place in plan["parts"]] == ["monday", "abroad", "new"]
    assert plan["parts"][0]["name"] == "Part 1"
    assert plan["minutes"] == 18


def test_tonight_is_empty_without_songs() -> None:
    plan = overview.tonight([])
    assert (plan["parts"], plan["minutes"]) == ([], 0)


def ready_song(song_id: str, *scores: float | None) -> dict:
    rows = overview.part_rows(
        PARTS,
        history(
            *(
                run(part["start_s"], part["end_s"], score)
                for part, score in zip(PARTS, scores)
                if score is not None
            )
        ),
    )
    return {"id": song_id, "status": "ready", "parts": rows}


def test_the_players_plan_keeps_its_order_and_leaves_out_what_is_gone() -> None:
    songs = [ready_song("a", 60), {**ready_song("b"), "status": "prepping"}]
    entries = [
        {"song_id": "a", "start_s": 46.0, "end_s": 70.0},
        {"song_id": "a", "start_s": 0.5, "end_s": 20.0},
        {"song_id": "a", "start_s": 1.0, "end_s": 2.0},
        {"song_id": "b", "start_s": 0.5, "end_s": 20.0},
        {"song_id": "gone", "start_s": 0.5, "end_s": 20.0},
    ]
    plan = overview.players_plan(songs, entries)
    assert [part["name"] for part in plan["parts"]] == ["Part 3", "Part 1"]
    assert plan["minutes"] == 12


def test_worth_adding_is_the_weakest_part_of_each_song() -> None:
    songs = [ready_song("a", 60, 40), ready_song("b", 95), ready_song("c", 30)]
    both = overview.worth_adding(songs, [])
    assert [(row["song_id"], row["name"]) for row in both] == [
        ("c", "Part 1"),
        ("a", "Part 2"),
    ]
    left = overview.worth_adding(songs, [both[0]])
    assert [row["song_id"] for row in left] == ["a"]
