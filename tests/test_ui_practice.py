"""The calls the Songs, Song, Practice, Listen back and Settings screens make.

Everything given back has to be plain data, because it is sent to the page as JSON.
"""

import inspect
import json
import threading
import time

import pytest
from test_live_practice import wait_until
from test_session import (  # noqa: F401
    RIFF,
    SECTION,
    SONG,
    finished,
    play_only,
    sound_card,
    store,
)
from test_ui_api import write_song

from apollo.session import PracticeSession
from apollo.settings import SWITCHES, Settings, load_settings
from apollo.ui.api import Api

READY = {
    "ingest": "done",
    "separate": "done",
    "transcribe": {"guitar": "done"},
    "chart": {"guitar": "done"},
}


@pytest.fixture
def api(store):
    """The window's api, with one finished song and one still being prepped."""
    store.write_song(
        SONG,
        {
            "schema_version": 1,
            "song_id": SONG,
            "title": "The Riff",
            "stages": READY,
            "error": None,
        },
    )
    write_song(store.root, "new", "Not prepped")
    api = Api(store.root)
    yield api
    api._shutdown()


def turn_recording_on(api: Api) -> None:
    assert api.save_settings({"record_practice": True})["recording_asked"]


def practice_once(api: Api, **options) -> dict:
    opened = api.practice_open(SONG, {"loop": False, **options})
    assert opened.get("song_id") == SONG, opened
    wait_until(lambda: api.practice_status()["state"] == "finished")
    return api.practice_status()


def part_times(api: Api) -> dict:
    (part,) = api.song(SONG)["parts"]
    return {"start_s": part["start_s"], "end_s": part["end_s"]}


def test_playing_a_part_shows_up_everywhere(api, sound_card) -> None:
    before = api.home()
    assert before["continue"] is None
    assert before["last_recording"] is None
    assert {song["title"] for song in before["songs"]} == {"The Riff", "Not prepped"}

    turn_recording_on(api)
    status = practice_once(api, **part_times(api), chord_mode="roots")
    assert status["runs"][0]["hit_pct"] == 100

    home = api.home()
    json.dumps(home, allow_nan=False)
    riff = next(song for song in home["songs"] if song["id"] == SONG)
    assert riff["score_pct"] == 100
    assert riff["next_up"]["name"] == "Part 1"
    assert riff["next_up"]["best_hit_pct"] == 100
    assert riff["parts"] == api.song(SONG)["parts"]
    # The song that isn't ready has nothing to practice, so it is not in the plan
    assert [place["song_id"] for place in home["tonight"]["parts"]] == [SONG]
    assert home["tonight"]["minutes"] == 6
    assert home["continue"]["song_id"] == SONG
    assert home["continue"]["title"] == "The Riff"
    assert (home["continue"]["name"], home["continue"]["chord_mode"]) == (
        "Part 1",
        "roots",
    )
    assert home["last_recording"]["name"] == "Part 1"
    assert home["accuracy_by_day"][0]["hit_pct"] == 100

    song = api.song(SONG)
    json.dumps(song, allow_nan=False)
    assert song["parts"][0]["best_hit_pct"] == 100
    assert song["parts"][0]["times_played"] == 1
    assert song["takes"][0]["name"] == "Part 1"


def test_what_continue_gives_can_be_opened_as_it_is(api, sound_card) -> None:
    practice_once(api)
    place = api.home()["continue"]
    assert place["name"] == "Whole song"
    status = practice_once(api, **place)
    assert len(status["runs"]) == 1
    assert len(api.song(SONG)["accuracy_by_day"]) == 1


@pytest.mark.parametrize(
    "text",
    [
        "{half a fi",
        "[]",
        '{"schema_version": 1}',
        '{"schema_version": 1, "runs": [{}], "takes": [{}]}',
    ],
)
def test_a_damaged_history_does_not_hide_the_songs(api, store, text) -> None:
    store.history_path(SONG).write_text(text)
    store.takes_path(SONG).write_text(text)
    assert len(api.home()["songs"]) == 2
    assert api.song(SONG)["score_pct"] is None


def test_parts_can_be_renamed_added_and_deleted(api) -> None:
    times = part_times(api)
    song = api.save_part(SONG, "Intro", times["start_s"], times["end_s"])
    assert [part["name"] for part in song["parts"]] == ["Intro"]

    drag = api.snap_section(SONG, 1.2, 2.4)
    song = api.save_part(SONG, "Hard bit", drag["start_s"], drag["end_s"])
    assert [part["name"] for part in song["parts"]] == ["Intro", "Hard bit"]

    (mine,) = [part for part in song["parts"] if part["made_by_player"]]
    assert len(api.delete_part(SONG, mine["part_id"])["parts"]) == 1
    apollos = song["parts"][0]["part_id"]
    assert api.delete_part(SONG, apollos) == {
        "error": "Only your own parts can be deleted."
    }
    assert "no notes" in api.save_part(SONG, "Silence", 90, 95)["error"]


def test_lessons(api) -> None:
    song = api.save_lesson(SONG, "Slow riff", 0.5, 3.0, 70, "power")
    (lesson,) = song["lessons"]
    assert (lesson["name"], lesson["speed_pct"], lesson["chord_mode"]) == (
        "Slow riff",
        70,
        "power",
    )
    assert "Speed must be" in api.save_lesson(SONG, "Odd", 0.5, 3.0, 55)["error"]
    assert api.delete_lesson(SONG, lesson["lesson_id"])["lessons"] == []
    assert api.delete_lesson(SONG, 9) == {"error": "No lesson with id 9"}


def test_the_chart_with_simpler_chords(api, store) -> None:
    answer = api.get_chart(SONG, "roots")
    assert answer["chart"]["chord_mode"] == "roots"
    assert len(answer["chart"]["notes"]) == len(RIFF)
    assert answer["retune"] == ""
    assert "Chord setting" in api.get_chart(SONG, "jazz")["error"]

    low = store.read_chart(SONG, "guitar")
    store.write_chart(SONG, "guitar", {**low, "tuning": [38, 45, 50, 55, 59, 64]})
    assert "Drop D" in api.get_chart(SONG)["retune"]


def test_a_song_that_is_not_ready_says_so(api) -> None:
    not_ready = {"error": "This song isn't ready to practice yet."}
    assert api.get_chart("new") == not_ready
    assert api.practice_open("new") == not_ready
    assert api.song("new")["parts"] == []


def test_recordings_can_be_starred_heard_and_deleted(api, store, sound_card) -> None:
    turn_recording_on(api)
    practice_once(api)
    assert api.star_take(SONG, 1, True)["takes"][0]["starred"]
    assert api.listen_open(SONG, 9) == {"error": "No recording with id 9"}
    assert "missing" in api.listen_bars(SONG, 1)["error"]  # this song has no mix.wav
    assert api.listen_status() is None

    # The pretend sound card has no speakers of its own, so this can't play. It
    # still has to open, say why, and close when the recording is deleted.
    assert api.listen_open(SONG, 1, "just_me")["way_to_listen"] == "just_me"
    wait_until(lambda: api.listen_status()["state"] == "stopped")
    assert "Could not play" in api.listen_status()["error"]
    assert api.delete_take(SONG, 1)["takes"] == []
    assert api.listen_status() is None
    assert not store.take_path(SONG, 1).exists()


def test_only_one_thing_uses_the_mic(api, sound_card) -> None:
    turn_recording_on(api)
    sound_card.hold_at_song_s = 2.5
    api.practice_open(SONG)
    wait_until(lambda: len(api.practice_status()["grades"]) >= 3)
    assert "Finish practicing" in api.tuner_start()["error"]
    assert "Finish practicing" in api.listen_open(SONG, 1)["error"]
    assert "Finish practicing" in api.delete_every_take()["error"]
    assert "error" in api.remove_song(SONG)
    assert api.practice_status()["recording"]

    first = api._practice
    api.practice_open(SONG, {"speed_pct": 100})  # opening again saves the first one
    assert finished(first)
    assert len(api.song(SONG)["takes"]) == 1
    assert api.practice_do("finish")["state"] == "finished"
    assert "action" in api.practice_do("jump")["error"]


def test_closing_the_window_saves_the_run(api, store, sound_card) -> None:
    sound_card.hold_at_song_s = 2.5
    api.practice_open(SONG)
    wait_until(lambda: len(api.practice_status()["grades"]) >= 3)
    api._shutdown()
    assert len(store.read_history(SONG)["runs"]) == 1
    assert all(card.closed for card in sound_card.opened)


def test_settings_are_saved_and_used(api, store, sound_card) -> None:
    assert not api.get_settings()["hands_free"]
    changed = api.save_settings(
        {"latency_ms": 9000, "record_practice": False, "hands_free": True}
    )
    assert (changed["latency_ms"], changed["hands_free"]) == (500, True)
    assert 100 in changed["speeds_pct"]
    assert load_settings(store.root.parent / "settings.json") == Settings(
        latency_ms=500, recording_asked=True, hands_free=True
    )
    assert api.practice_open(SONG)["hands_free"]
    assert not api.practice_open(SONG, {"hands_free": False})["hands_free"]
    assert "error" in api.save_settings({"latency_ms": "a lot"})


def test_every_switch_can_be_flipped(api) -> None:
    before = api.get_settings()
    for name in SWITCHES:
        assert api.save_settings({name: not before[name]})[name] is not before[name]


def test_the_results_are_the_best_run(api, sound_card) -> None:
    assert api.practice_results() is None
    practice_once(api)
    first = api.practice_results()
    assert first["run"]["hit_pct"] == 100
    assert first["best_before_pct"] is None
    assert len(first["grades"]) == len(RIFF)
    practice_once(api)
    assert api.practice_results()["best_before_pct"] == 100


def test_the_plan_starts_from_apollos_pick_and_can_change(api) -> None:
    times = part_times(api)
    start_s, end_s = times["start_s"], times["end_s"]
    picked = api.home()["tonight"]
    assert (len(picked["parts"]), picked["made_by_player"]) == (1, False)

    mine = api.plan_remove(SONG, start_s, end_s)["tonight"]
    assert (mine["parts"], mine["made_by_player"]) == ([], True)
    (part,) = api.plan_add(SONG, start_s, end_s)["tonight"]["parts"]
    assert (part["song_id"], part["start_s"]) == (SONG, start_s)
    assert len(api.plan_move(SONG, start_s, end_s, 1)["tonight"]["parts"]) == 1
    assert "error" in api.plan_add(SONG, 90, 95)
    assert not api.plan_reset()["tonight"]["made_by_player"]


def test_a_damaged_plan_goes_back_to_apollos_pick(api, store) -> None:
    for text in ("{half a fi", '{"schema_version": 1, "parts": "none"}'):
        store.plan_path().write_text(text)
        assert not api.home()["tonight"]["made_by_player"]


def test_removing_a_song_deletes_everything_about_it(api, store, sound_card) -> None:
    turn_recording_on(api)
    practice_once(api)
    assert api.remove_song(SONG) is None
    assert not (store.root / SONG).exists()
    assert [song["id"] for song in api.home()["songs"]] == ["new"]


def test_the_launch_can_be_switched(api) -> None:
    assert api.get_settings()["launch"] == "rows"
    assert api.get_settings()["launches"] == ["rows", "slice", "roll"]
    assert api.save_settings({"launch": "slice"})["launch"] == "slice"
    assert api.save_settings({"launch_turns": True})["launch_turns"] is True
    assert "error" in api.save_settings({"launch": "zoom"})  # not earned yet
    assert "error" in api.save_settings({"launch": "no such launch"})
    assert api.get_settings()["launch"] == "slice"


def test_nothing_is_open_at_first(api) -> None:
    assert api.practice_status() is None
    assert api.practice_do("pause") is None
    assert api.listen_status() is None
    assert api.listen_do("pause") is None
    api.listen_close()


def test_the_page_can_reach_every_method() -> None:
    """pywebview only finds plain methods, so the error handling must not hide them."""
    names = [name for name in dir(Api) if not name.startswith("_")]
    assert len(names) > 25
    for name in names:
        assert inspect.isfunction(getattr(Api, name)), name


def test_looping_a_stretch_and_going_back(api, sound_card) -> None:
    assert api.practice_loop(1.2, 2.4) is None  # nothing is open
    practice_once(api, **part_times(api))
    whole = part_times(api)

    status = api.practice_loop(1.2, 2.4)
    drag = api.snap_section(SONG, 1.2, 2.4)
    assert (status["start_s"], status["end_s"]) == (drag["start_s"], drag["end_s"])
    assert status["came_from"] == whole
    status = api.practice_loop()
    assert (status["start_s"], status["end_s"]) == (whole["start_s"], whole["end_s"])
    assert status["came_from"] is None


def test_the_offer_to_slow_down_is_made_once_ever(api, sound_card, monkeypatch) -> None:
    play_only(sound_card, monkeypatch, [0, 1])
    api.practice_open(SONG, part_times(api))
    wait_until(lambda: api.practice_status()["slower_speed_pct"] == 90)
    assert api.get_settings()["slow_down_offered"]

    api.practice_open(SONG, part_times(api))
    wait_until(lambda: len(api.practice_status()["runs"]) >= 3)
    assert api.practice_do("finish")["slower_speed_pct"] is None
    api.save_settings({"slow_down_offered": False})  # to see it again
    assert not api.get_settings()["slow_down_offered"]


def test_a_loop_where_nothing_was_played_keeps_the_results(api, sound_card) -> None:
    """The run before the loop was saved, so leaving the loop still shows it."""
    practice_once(api, **part_times(api))
    before = api.practice_results()
    sound_card.playing_along = False
    assert not api.practice_loop(1.0, 2.0)["error"]
    api.practice_do("finish")
    assert api.practice_results() == before

    api.practice_open(SONG)
    api.practice_do("finish")
    assert api.practice_results() is None  # another practice starts with nothing


def test_finishing_while_a_loop_opens_ends_the_loop(
    api, sound_card, monkeypatch
) -> None:
    api.practice_open(SONG, part_times(api))
    opening, carry_on = threading.Event(), threading.Event()
    looping = PracticeSession.looping

    def loop_slowly(session, from_s, to_s):
        opening.set()
        carry_on.wait(10)
        return looping(session, from_s, to_s)

    monkeypatch.setattr(PracticeSession, "looping", loop_slowly)
    loop = threading.Thread(target=api.practice_loop, args=(1.0, 2.0))
    loop.start()
    assert opening.wait(10)
    finish = threading.Thread(target=api.practice_do, args=("finish",))
    finish.start()
    time.sleep(0.1)  # time for finish to get ahead, if nothing holds it back
    carry_on.set()
    loop.join()
    finish.join()
    assert api.practice_status()["state"] == "finished"


def test_a_removed_song_leaves_the_plan(api) -> None:
    """Left in, it would take up a place nobody sees when parts are moved."""
    api.plan_add(SONG, **part_times(api))
    assert api._saved_plan()
    api.remove_song(SONG)
    assert api._saved_plan() == []


def test_every_recording_is_deleted_even_with_a_damaged_list(api, store) -> None:
    for song_id, text in ((SONG, "{half a fi"), ("other", None)):
        sound = store.take_path(song_id, 1)
        sound.parent.mkdir(parents=True)
        sound.write_bytes(b"guitar")
        if text:
            store.takes_path(song_id).write_text(text)
    assert api.delete_every_take() == {"deleted": 2}
    assert not list(store.root.glob("*/takes/*.wav"))
