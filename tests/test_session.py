"""A practice session: loops, the player's keys, and what gets saved.

The pretend player here follows the song: they play along with whatever the app
is playing, wherever it is, so nothing depends on how fast the test runs.
"""

import json
import sys
import threading
import time
import types

import numpy as np
import pytest
import soundfile
from test_live_practice import (
    BLOCK,
    INPUT_DELAY_S,
    OUTPUT_DELAY_S,
    CallbackStop,
    PretendSoundCard,
    wait_until,
)
from test_playalong import (
    FIRST_NOTE_S,
    NOTE_GAP_S,
    RIFF,
    SAMPLE_RATE,
    chart_times,
    make_chart,
    make_recording,
)

from apollo import audio_io
from apollo.guided import read_guided
from apollo.hands_free import HEAR_LEAD_IN_S
from apollo.live_hands_free import LiveHandsFree
from apollo.practice import Section
from apollo.session import PracticeSession, SpeedTracks
from apollo.settings import Settings
from apollo.store import SongStore

SONG = "riff"
SONG_END_S = FIRST_NOTE_S + len(RIFF) * NOTE_GAP_S
SECTION = Section(FIRST_NOTE_S, SONG_END_S)
ROUND_TRIP = round((INPUT_DELAY_S + OUTPUT_DELAY_S) * SAMPLE_RATE)


class FollowingSoundCard(PretendSoundCard):
    """The player plays along with the song as they hear it."""

    playing_along = True
    hold_at_song_s: float | None = None  # stop the clock here, to press a key
    player_at: dict[int, np.ndarray]  # length of the track -> the player's guitar

    def _run(self) -> None:
        app = self._callback.__self__
        position = 0
        while not self._stop.is_set():
            song = app._playing
            recorded = np.zeros((BLOCK, 1), dtype=np.float32)
            if song is not None:
                track, first = song
                now = first + position
                hold_at_s = type(self).hold_at_song_s
                if hold_at_s is not None and now > hold_at_s * SAMPLE_RATE:
                    time.sleep(0.001)
                    continue
                # A track of another length is the real guitar, so they only listen
                guitar = self.player_at.get(len(track))
                if self.playing_along and guitar is not None:
                    start = now - ROUND_TRIP
                    block = guitar[max(0, start) : max(0, start + BLOCK)]
                    silence = max(0, -start)
                    recorded[silence : silence + len(block), 0] = block
            else:
                time.sleep(0.001)  # quiet, so wait for the app
            if app._recorded.qsize() > 2:
                time.sleep(0.0002)
                continue
            self._callback(
                recorded, np.zeros((BLOCK, 2), np.float32), BLOCK, None, None
            )
            position += BLOCK
        self._finished_callback()


@pytest.fixture
def sound_card(monkeypatch, tmp_path):
    fake = types.SimpleNamespace(Stream=FollowingSoundCard, CallbackStop=CallbackStop)
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    monkeypatch.setattr(PretendSoundCard, "opened", [], raising=False)
    monkeypatch.setattr(FollowingSoundCard, "player_at", {}, raising=False)
    monkeypatch.setattr(FollowingSoundCard, "hold_at_song_s", None)
    # Holding the clock sends no sound, which would look like an unplugged device
    monkeypatch.setattr(audio_io, "SOUND_GONE_AFTER_S", 60)
    monkeypatch.setattr(FollowingSoundCard, "playing_along", True)
    for speed_pct in (100, 50):
        path = tmp_path / f"player_{speed_pct}.wav"
        slower = 100 / speed_pct
        make_recording(path, [(at_s * slower, midi) for at_s, midi in chart_times()])
        track_length = round(int(SONG_END_S * SAMPLE_RATE) * slower)
        FollowingSoundCard.player_at[track_length] = soundfile.read(
            str(path), dtype="float32"
        )[0]
    return FollowingSoundCard


@pytest.fixture
def store(tmp_path) -> SongStore:
    """One finished song."""
    store = SongStore(tmp_path / "songs")
    backing = store.backing_path(SONG, "guitar")
    backing.parent.mkdir(parents=True)
    band = np.random.default_rng(3).uniform(
        -0.2, 0.2, (int(SONG_END_S * SAMPLE_RATE), 2)
    )
    soundfile.write(str(backing), band, SAMPLE_RATE)
    store.write_chart(SONG, "guitar", make_chart(RIFF))
    return store


RECORDING = Settings(record_practice=True, recording_asked=True)


@pytest.fixture
def open_session(store, sound_card):
    """Start sessions that are always closed again, even when a test fails."""
    opened = []

    def start(**options) -> PracticeSession:
        session = PracticeSession(
            store, SONG, SECTION, **{"settings": RECORDING, **options}
        )
        opened.append(session)
        session.start()
        return session

    yield start
    sound_card.hold_at_song_s = None
    for session in opened:
        session.finish()


def play_only(sound_card, monkeypatch, notes: list[int]) -> None:
    """The player only gets these notes of the riff, by position."""
    for length, guitar in list(sound_card.player_at.items()):
        slower = length / int(SONG_END_S * SAMPLE_RATE)
        quiet = np.zeros_like(guitar)
        for note in notes:
            start_s = (chart_times()[note][0] - 0.05) * slower
            start = round(start_s * SAMPLE_RATE)
            end = round((start_s + NOTE_GAP_S * slower) * SAMPLE_RATE)
            quiet[start:end] = guitar[start:end]
        monkeypatch.setitem(sound_card.player_at, length, quiet)


def finished(session: PracticeSession) -> bool:
    return session.status()["state"] == "finished"


def saved_runs(store: SongStore) -> list[dict]:
    return store.read_history(SONG)["runs"]


def hold_in_the_middle(sound_card, session: PracticeSession) -> None:
    """Let the player get a few notes in, then stop the clock."""
    sound_card.hold_at_song_s = 2.5
    wait_until(lambda: len(session.status()["grades"]) >= 3)


def test_one_time_through_is_scored_and_saved(open_session, store, sound_card) -> None:
    session = open_session(loop=False)
    wait_until(lambda: finished(session))
    status = session.status()
    assert status["error"] is None
    assert status["save_problem"] is None
    assert status["hit_pct"] == 100
    assert set(status["grades"]) == set(range(len(RIFF)))
    json.dumps(status, allow_nan=False)  # plain data, ready for any screen

    (run,) = saved_runs(store)
    assert run["hit_pct"] == 100
    assert run["finished"]
    assert not run["waited"]
    assert (run["start_s"], run["end_s"]) == (SECTION.start_s, SECTION.end_s)
    (take,) = store.read_takes(SONG)["takes"]
    assert status["runs"][0]["take_id"] == take["take_id"]
    assert all(card.closed for card in sound_card.opened)


def test_it_loops_and_offers_a_faster_speed_after_three_clean_runs(
    open_session, store
) -> None:
    session = open_session(speed_pct=50)
    wait_until(lambda: len(session.status()["runs"]) == 3)
    status = session.status()
    assert [run["speed_pct"] for run in status["runs"]] == [50, 50, 50]
    assert all(run["hit_pct"] == 100 for run in status["runs"])
    assert status["faster_speed_pct"] == 60
    assert status["state"] != "finished"  # it goes on until the player is done
    session.finish()
    assert len(saved_runs(store)) == len(session.status()["runs"])


def test_finishing_early_saves_what_was_played(open_session, store, sound_card) -> None:
    session = open_session()
    hold_in_the_middle(sound_card, session)
    session.finish()
    (run,) = saved_runs(store)
    assert run["hit_pct"] == 100
    assert not run["finished"]
    assert 3 <= run["notes_graded"] < len(RIFF)


def test_restart_throws_the_try_away_and_its_recording(
    open_session, store, sound_card
) -> None:
    session = open_session(loop=False)
    hold_in_the_middle(sound_card, session)
    session.do("restart")
    assert session.status()["grades"] == {}
    sound_card.hold_at_song_s = None
    wait_until(lambda: finished(session))

    (run,) = saved_runs(store)
    assert run["hit_pct"] == 100
    assert not run["waited"]
    (take,) = store.read_takes(SONG)["takes"]
    assert len(take["pieces"]) == 1  # only the try that counted
    length_s = soundfile.info(str(store.take_path(SONG, 1))).duration
    assert length_s == pytest.approx(take["duration_s"], abs=0.01)
    assert length_s < SONG_END_S + 4


def test_pausing_stays_quiet_until_play_and_never_counts_as_straight_through(
    open_session, store, sound_card
) -> None:
    session = open_session(loop=False)
    hold_in_the_middle(sound_card, session)
    session.do("pause")
    sound_card.hold_at_song_s = None
    time.sleep(0.2)  # several checks: nothing may start it again
    assert session.status()["state"] == "paused"
    session.do("play")
    wait_until(lambda: finished(session))
    (run,) = saved_runs(store)
    assert run["finished"]
    assert run["waited"]


def test_going_back_plays_the_piece_before_without_waiting(
    open_session, sound_card
) -> None:
    session = open_session(loop=False)
    sound_card.hold_at_song_s = 4.5
    wait_until(lambda: session.status()["piece"] > 0)
    piece = session.status()["piece"]
    session.do("go_back")
    sound_card.hold_at_song_s = 2.6
    wait_until(lambda: session.status()["state"] == "playing")
    assert session.status()["piece"] < piece


def test_changing_the_speed(open_session, sound_card) -> None:
    session = open_session()
    hold_in_the_middle(sound_card, session)
    session.do("slower")
    assert session.status()["speed_pct"] == 90
    session.do("set_speed", 50)
    assert session.status()["speed_pct"] == 50
    session.do("slower")  # already the slowest
    assert session.status()["speed_pct"] == 50
    session.do("faster")
    assert session.status()["speed_pct"] == 60
    with pytest.raises(ValueError, match="Speed must be"):
        session.do("set_speed", 55)
    with pytest.raises(ValueError, match="action"):
        session.do("jump")


def test_a_new_speed_and_a_restart_count_as_straight_through(
    open_session, store, sound_card
) -> None:
    """How the player says yes to a faster speed in the middle of the next loop."""
    session = open_session(loop=False)
    hold_in_the_middle(sound_card, session)
    session.do("set_speed", 50)
    session.do("restart")
    sound_card.hold_at_song_s = None
    wait_until(lambda: finished(session))
    (run,) = saved_runs(store)
    assert (run["speed_pct"], run["waited"], run["hit_pct"]) == (50, False, 100)


def test_hands_free_waits_for_the_player_and_by_hand_does_not(
    open_session, sound_card
) -> None:
    sound_card.playing_along = False
    session = open_session(hands_free=True)
    wait_until(lambda: session.status()["state"] == "waiting")
    time.sleep(0.2)
    status = session.status()
    assert (status["state"], status["reason"]) == ("waiting", "first_note")
    session.finish()

    session = open_session(hands_free=False)
    wait_until(lambda: session.status()["state"] == "playing")


def test_hands_free_can_leave_out_one_automatic_part(open_session, sound_card) -> None:
    sound_card.playing_along = False
    settings = Settings(start_on_first_note=False, wait_when_stopped=False)
    session = open_session(hands_free=True, settings=settings)
    wait_until(lambda: session.status()["state"] == "playing")


def test_a_silent_run_is_not_saved(open_session, store, sound_card) -> None:
    sound_card.playing_along = False
    session = open_session(loop=False)
    wait_until(lambda: finished(session))
    assert session.status()["runs"] == []
    assert saved_runs(store) == []
    assert not store.new_take_path(SONG).exists()


def test_recording_can_be_off(open_session, store) -> None:
    session = open_session(loop=False, settings=Settings())
    wait_until(lambda: finished(session))
    assert session.status()["runs"][0]["take_id"] is None
    assert not store.takes_path(SONG).exists()


def test_the_suggested_latency_takes_out_a_late_habit(
    open_session, sound_card, monkeypatch
) -> None:
    late = round(0.06 * SAMPLE_RATE)
    for length, guitar in list(sound_card.player_at.items()):
        monkeypatch.setitem(
            sound_card.player_at, length, np.concatenate([np.zeros(late), guitar])
        )
    session = open_session(loop=False, settings=Settings(latency_ms=0))
    wait_until(lambda: finished(session))
    assert session.status()["suggested_latency_ms"] == pytest.approx(60, abs=20)


def test_a_history_that_cannot_be_saved_does_not_stop_practice(
    open_session, store
) -> None:
    store.history_path(SONG).write_text("{half a fi")
    session = open_session()
    wait_until(lambda: len(session.status()["runs"]) >= 2)
    assert "could not be saved" in session.status()["save_problem"]
    assert session.status()["error"] is None


def test_no_mic_ends_with_a_message(
    open_session, sound_card, monkeypatch, caplog
) -> None:
    def refuse(self) -> None:
        raise OSError("no default input device")

    monkeypatch.setattr(sound_card, "start", refuse)
    session = open_session()
    wait_until(lambda: finished(session))
    assert "Could not start the audio. Check that a mic" in session.status()["error"]
    assert "no default input device" in caplog.text


def test_a_part_without_notes_is_refused_right_away(store) -> None:
    with pytest.raises(ValueError, match="no notes"):
        PracticeSession(store, SONG, Section(100.0, 110.0))


def test_simpler_chords_are_saved_with_the_run(open_session, store) -> None:
    session = open_session(loop=False, chord_mode="power")
    wait_until(lambda: finished(session))
    assert session.status()["chord_mode"] == "power"
    assert saved_runs(store)[0]["chord_mode"] == "power"


def test_tracks_are_kept_so_a_loop_does_not_make_them_again(store, monkeypatch) -> None:
    made = []

    def read(_store, _song_id, _target, speed_pct):
        made.append(speed_pct)
        return np.zeros((1, 2)), SAMPLE_RATE

    monkeypatch.setattr("apollo.session.read_backing", read)
    tracks = SpeedTracks(store, SONG)
    for speed_pct in (80, 70, 80, 70, 60, 80):
        tracks.load(speed_pct)
    assert made == [80, 70, 60]
    tracks.load(50)  # a fourth one: the one used longest ago is dropped
    tracks.load(70)
    assert made == [80, 70, 60, 50, 70]


def test_starring_while_a_run_is_saved_loses_neither(store) -> None:
    """Both change takes.json, so they have to take turns."""
    new_take = store.new_take_path(SONG)
    new_take.parent.mkdir(parents=True)
    take = {
        "target": "guitar",
        "start_s": 0.0,
        "end_s": 1.0,
        "played_at": "2027-01-01T18:00:00-07:00",
        "starred": False,
        "hit_pct": 90.0,
        "pieces": [],
    }

    def save() -> None:
        new_take.write_bytes(b"sound")
        store.save_take(SONG, take)

    save()
    for _ in range(20):
        star = threading.Thread(target=store.star_take, args=(SONG, 1))
        star.start()
        save()
        star.join()
    takes = store.read_takes(SONG)["takes"]
    assert takes[0] == {**take, "take_id": 1, "starred": True}
    assert takes[-1]["take_id"] == 21


def test_a_full_run_still_counts_after_the_song_is_prepped_again(
    open_session, store
) -> None:
    """The first note moves to just before the part's saved start."""
    chart = store.read_chart(SONG, "guitar")
    for note in chart["notes"]:
        note["start_s"] -= 0.012
        note["end_s"] -= 0.012
    store.write_chart(SONG, "guitar", chart)

    session = open_session(loop=False)
    wait_until(lambda: finished(session))
    (run,) = saved_runs(store)
    assert run["notes_graded"] == len(RIFF)
    assert run["finished"]
    assert (run["start_s"], run["end_s"]) == (SECTION.start_s, SECTION.end_s)


def test_a_speed_picked_while_the_song_loads_is_the_speed_that_plays(
    open_session, monkeypatch
) -> None:
    loading, carry_on = threading.Event(), threading.Event()
    load = SpeedTracks.load

    def load_slowly(tracks, speed_pct):
        if speed_pct == 100:
            loading.set()
            carry_on.wait(10)
        return load(tracks, speed_pct)

    monkeypatch.setattr(SpeedTracks, "load", load_slowly)
    session = open_session(loop=False)
    assert loading.wait(10)
    session.do("set_speed", 50)
    carry_on.set()

    wait_until(lambda: finished(session))
    status = session.status()
    assert status["error"] is None
    assert [run["speed_pct"] for run in status["runs"]] == [50]
    # The pretend player follows the sound, so this fails if it plays at full speed.
    assert status["runs"][0]["hit_pct"] == 100


def test_it_offers_to_slow_down_once_after_two_rough_loops(
    open_session, sound_card, monkeypatch
) -> None:
    play_only(sound_card, monkeypatch, [0, 1])
    asked = []
    session = open_session(on_slow_down_offer=lambda: asked.append(True))
    wait_until(lambda: len(session.status()["runs"]) == 1)
    assert session.status()["slower_speed_pct"] is None
    wait_until(lambda: session.status()["slower_speed_pct"] == 90)
    assert len(session.status()["runs"]) == 2
    # Playing on is a no, and it never asks again.
    wait_until(lambda: len(session.status()["runs"]) >= 5)
    assert session.status()["slower_speed_pct"] is None
    assert asked == [True]


def test_saying_yes_to_slowing_down(open_session, sound_card, monkeypatch) -> None:
    play_only(sound_card, monkeypatch, [0, 1])
    session = open_session()
    wait_until(lambda: session.status()["slower_speed_pct"] == 90)
    sound_card.playing_along = False
    session.do("set_speed", 90)
    session.do("restart")
    status = session.status()
    assert (status["speed_pct"], status["slower_speed_pct"]) == (90, None)


@pytest.mark.parametrize(
    "options",
    [
        {"settings": Settings(slow_down_offered=True)},
        {"hands_free": True},
        {"speed_pct": 50},  # nothing slower to offer
    ],
)
def test_when_it_does_not_offer_to_slow_down(
    store, sound_card, monkeypatch, options
) -> None:
    asked = []
    session = PracticeSession(
        store, SONG, SECTION, on_slow_down_offer=lambda: asked.append(True), **options
    )
    monkeypatch.setattr("apollo.session.history.is_struggling", lambda *_: True)
    speed_pct = options.get("speed_pct", 100)
    data = {"runs": [{"speed_pct": speed_pct}]}
    assert session._slower_speed_offer(data, []) is None
    assert asked == []


def test_a_trouble_spot_can_be_looped_and_left_again(
    store, open_session, sound_card, monkeypatch
) -> None:
    # The riff is too short to have a spot of its own, so this one is made up.
    spot = Section(chart_times()[1][0], chart_times()[3][0])
    monkeypatch.setattr("apollo.session.find_trouble_spot", lambda *_: spot)
    session = open_session()
    wait_until(lambda: session.status()["trouble_spot"] is not None)
    found = session.status()["trouble_spot"]
    json.dumps(session.status(), allow_nan=False)
    session.finish()

    loop = session.looping(found["start_s"], found["end_s"])
    status = loop.status()
    assert status["start_s"] == spot.start_s
    assert status["came_from"] == {"start_s": SECTION.start_s, "end_s": SECTION.end_s}
    # Picking a stretch inside a stretch still goes back to where it began.
    again = loop.looping(spot.start_s, spot.start_s + 0.1)
    assert again.status()["came_from"] == status["came_from"]
    back = again.going_back().status()
    assert (back["start_s"], back["end_s"]) == (SECTION.start_s, SECTION.end_s)
    assert back["came_from"] is None


def test_a_picked_loop_keeps_the_players_choices(store, sound_card) -> None:
    session = PracticeSession(
        store, SONG, SECTION, 70, "power", hands_free=True, loop=False
    )
    status = session.looping(1.2, 2.4).status()
    assert (status["speed_pct"], status["chord_mode"]) == (70, "power")
    assert status["hands_free"]
    assert status["loop"]
    starts = [start_s for start_s, _midi in chart_times()]
    assert status["start_s"] in starts


def test_giving_up_late_is_remembered_but_an_early_restart_is_not(
    open_session, store, sound_card
) -> None:
    for hold_at_s, at_least, late in ((2.5, 1, False), (SONG_END_S - 0.2, 8, True)):
        session = open_session(loop=False)
        sound_card.hold_at_song_s = hold_at_s
        wait_until(lambda s=session, n=at_least: len(s.status()["grades"]) >= n)
        session.do("restart")
        sound_card.hold_at_song_s = None
        wait_until(lambda s=session: finished(s))
        assert saved_runs(store)[-1]["after_restart"] is late


def add_the_guitars_own_track(store: SongStore) -> None:
    guitar = store.stem_path(SONG, "guitar")
    guitar.parent.mkdir(parents=True)
    make_recording(guitar, chart_times())


def test_hearing_it_first_and_then_playing_it(open_session, store, sound_card) -> None:
    add_the_guitars_own_track(store)
    session = open_session(loop=False)
    hold_in_the_middle(sound_card, session)
    session.do("restart")
    session.do("hear")
    wait_until(lambda: session.status()["state"] == "hearing")
    assert session.status()["grades"] == {}
    sound_card.hold_at_song_s = None
    # It starts by itself when the real guitar is done, and still counts
    wait_until(lambda: finished(session))
    assert session.status()["hear_problem"] is None
    (run,) = saved_runs(store)
    assert (run["hit_pct"], run["waited"]) == (100, False)


def test_a_song_without_its_guitar_track_says_so(
    open_session, store, sound_card
) -> None:
    session = open_session()
    hold_in_the_middle(sound_card, session)
    session.do("hear")
    wait_until(lambda: session.status()["hear_problem"])
    assert "missing" in session.status()["hear_problem"]
    assert session.status()["state"] == "paused"
    sound_card.hold_at_song_s = None
    session.do("play")
    wait_until(lambda: session.status()["runs"])


def test_the_real_guitar_starts_at_the_right_moment(store, sound_card) -> None:
    add_the_guitars_own_track(store)
    band = np.zeros((int(SONG_END_S * SAMPLE_RATE), 2))
    soundfile.write(str(store.backing_path(SONG, "guitar")), band, SAMPLE_RATE)
    section = Section(chart_times()[3][0], SONG_END_S)
    for speed_pct in (100, 50):
        heard = read_guided(store, SONG, "guitar", section, speed_pct)[:, 0]
        first = round(HEAR_LEAD_IN_S * SAMPLE_RATE)
        around = round(0.04 * SAMPLE_RATE)
        before = np.abs(heard[first - 3 * around : first - around]).max()
        after = np.abs(heard[first : first + 2 * around]).max()
        assert after > 3 * before


def test_a_slow_down_goes_on_in_the_next_loop(
    open_session, sound_card, monkeypatch
) -> None:
    """Hands-free practice slowed down, and that piece hasn't gone well yet."""
    session = open_session(hands_free=False)
    monkeypatch.setattr(LiveHandsFree, "still_slowed", (50, 1))
    wait_until(lambda: session.status()["runs"])
    wait_until(lambda: session.status()["speed_pct"] == 50)
    monkeypatch.setattr(LiveHandsFree, "still_slowed", None)
    wait_until(lambda: len(session.status()["runs"]) == 3)
    assert [run["speed_pct"] for run in session.status()["runs"]] == [100, 50, 100]
