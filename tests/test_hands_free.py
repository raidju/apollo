"""Hands-free practice, the deciding part. No audio: notes are typed in by hand."""

import pytest

from apollo.hands_free import (
    FINISHED,
    HEARING,
    PAUSED,
    PLAYING,
    WAITING,
    HandsFree,
    HandsFreeSettings,
    next_speed_down,
    split_into_pieces,
)
from apollo.onsets import PlayedEvent
from apollo.practice import Section

STEP_S = 0.02
HEARD_AFTER_S = 0.1  # notes are reported a moment after they are played


def make_chart(starts: list[float], midi: int = 60, length_s: float = 0.3) -> dict:
    notes = [
        {
            "id": i,
            "start_s": start_s,
            "end_s": start_s + length_s,
            "midi": midi + i % 5,
            "string": 0,
            "fret": 0,
            "chord": None,
        }
        for i, start_s in enumerate(starts)
    ]
    return {"schema_version": 1, "instrument": "guitar", "notes": notes}


EVEN = [1.0 + 0.5 * i for i in range(40)]  # a note every half second, 1 s to 20.5 s


class Player:
    """Plays the chart in step with whatever the song is doing."""

    def __init__(self, chart: dict, end_s: float = 21.0, **settings) -> None:
        self.chart = chart
        section = Section(chart["notes"][0]["start_s"], end_s)
        self.practice = HandsFree(
            chart, section, settings=HandsFreeSettings(**settings)
        )
        self.now_s = 0.0
        self.not_heard_yet: list[PlayedEvent] = []

    def hear(self, midi: int) -> None:
        note = PlayedEvent(self.now_s, midi, 1.0)
        self.now_s += HEARD_AFTER_S
        self.practice.update(self.now_s, [note])

    def play_first_note(self) -> None:
        self.hear(self.practice.next_notes()[0]["midi"])

    def go_on(self, until_song_s: float, fret_offset: int = 0, silent=False) -> None:
        """Play every note up to a moment in the song, or until it stops playing."""
        practice = self.practice
        coming = [
            note
            for note in self.chart["notes"]
            if practice.song_time_s(self.now_s) < note["start_s"] < until_song_s
        ]
        while (
            practice.state == PLAYING
            and practice.song_time_s(self.now_s) < until_song_s
        ):
            self.now_s += STEP_S
            while coming and coming[0]["start_s"] <= practice.song_time_s(self.now_s):
                note = coming.pop(0)
                if not silent:
                    event = PlayedEvent(self.now_s, note["midi"] + fret_offset, 1.0)
                    self.not_heard_yet.append(event)
            heard = [
                event
                for event in self.not_heard_yet
                if event.song_time_s + HEARD_AFTER_S <= self.now_s
            ]
            self.not_heard_yet = self.not_heard_yet[len(heard) :]
            practice.update(self.now_s, heard)


def test_it_waits_as_long_as_it_takes_for_the_first_note() -> None:
    player = Player(make_chart(EVEN))
    for _ in range(500):
        player.now_s += STEP_S
        player.practice.update(player.now_s, [])
    assert (player.practice.state, player.practice.reason) == (WAITING, "first_note")

    played_at_s = player.now_s
    player.play_first_note()
    assert player.practice.state == PLAYING
    # The song started when the note was played, not when it was heard.
    assert player.practice.first_note_at_s == played_at_s
    assert player.practice.song_time_s(player.now_s) == pytest.approx(1.1)


def test_only_the_right_first_note_starts_it_in_any_octave() -> None:
    player = Player(make_chart(EVEN))
    player.hear(61)
    assert player.practice.state == WAITING
    player.hear(48)
    assert player.practice.state == PLAYING

    anything = Player(make_chart(EVEN), start_needs_right_note=False)
    anything.hear(61)
    assert anything.practice.state == PLAYING


def test_playing_it_right_goes_to_the_end_without_stopping() -> None:
    player = Player(make_chart(EVEN))
    player.play_first_note()
    player.go_on(22)
    practice = player.practice
    assert practice.state == FINISHED
    assert (practice.stops, practice.go_backs) == (0, 0)
    assert practice.score().hit_pct == 100
    assert len(practice.score().results) == 40
    assert {piece["state"] for piece in practice.pieces_so_far()} == {"clean"}


def test_a_long_rest_is_not_stopping() -> None:
    player = Player(make_chart([1.0, 1.5, 2.0, 12.0, 12.5, 13.0]), end_s=14)
    player.play_first_note()
    player.go_on(15)
    assert player.practice.state == FINISHED
    assert player.practice.stops == 0


def test_stopping_waits_at_the_start_of_that_piece() -> None:
    player = Player(make_chart(EVEN))
    player.play_first_note()
    player.go_on(8.1)
    player.go_on(99, silent=True)
    practice = player.practice
    assert (practice.state, practice.reason, practice.stops) == (WAITING, "stopped", 1)
    # The first note not played was at 8.5 s.
    piece = practice.pieces[practice.piece]
    assert piece.start_s <= 8.5 < piece.end_s
    assert practice.song_time_s(player.now_s) == piece.start_s
    # The notes that went by in silence are not misses.
    assert practice.score().hit_pct == 100

    player.play_first_note()
    player.go_on(22)
    assert practice.state == FINISHED
    assert len(practice.score().results) == 40


def test_stopping_is_noticed_in_time() -> None:
    player = Player(make_chart(EVEN))
    player.play_first_note()
    player.go_on(8.1)
    song_time_s = player.practice.song_time_s(player.now_s)
    started_waiting_s = player.now_s
    player.go_on(99, silent=True)
    first_missed_after_s = 8.5 - song_time_s
    waited_s = player.now_s - started_waiting_s - first_missed_after_s
    assert waited_s == pytest.approx(1.2, abs=0.05)


def test_one_note_left_out_is_not_stopping() -> None:
    """In a slow part, one note that wasn't heard doesn't stop the song."""
    player = Player(make_chart([1.0, 4.0, 7.0, 10.0]), end_s=12)
    player.play_first_note()
    player.go_on(5, silent=True)
    player.go_on(13)
    assert player.practice.state == FINISHED


def test_misses_go_back_one_piece() -> None:
    player = Player(make_chart(EVEN))
    player.play_first_note()
    player.go_on(8.1)
    player.go_on(99, fret_offset=1)
    practice = player.practice
    assert (practice.state, practice.reason) == (WAITING, "missed")
    assert (practice.go_backs, practice.speed_pct) == (1, 100)
    trouble = next(
        i
        for i, piece in enumerate(practice.pieces)
        if piece.start_s <= 8.5 < piece.end_s
    )
    assert practice.piece == trouble - 1


def test_notes_still_being_played_when_it_goes_back_dont_start_it() -> None:
    player = Player(make_chart(EVEN))
    player.play_first_note()
    player.go_on(99, fret_offset=1)
    player.play_first_note()
    assert player.practice.state == WAITING
    player.now_s += 1.0
    player.play_first_note()
    assert player.practice.state == PLAYING


def fail_same_place(player: Player) -> None:
    player.now_s += 2.0
    player.play_first_note()
    player.go_on(8.1)
    player.go_on(99, fret_offset=1)


def test_the_same_trouble_twice_slows_down_and_then_lets_the_player_past() -> None:
    player = Player(make_chart(EVEN))
    history = []
    for _ in range(5):
        fail_same_place(player)
        history.append((player.practice.reason, player.practice.speed_pct))
    assert history[:4] == [
        ("missed", 100),
        ("slowed", 90),
        ("missed", 90),
        ("slowed", 80),
    ]
    # The fifth time it carried on past that piece, and stopped at a later one.
    first_trouble = player.practice.pieces[player.practice.piece]
    assert first_trouble.end_s > 8.5


def slow_down_at_the_same_place(**settings) -> Player:
    player = Player(make_chart(EVEN), **settings)
    for _ in range(2):
        fail_same_place(player)
    assert player.practice.speed_pct == 90
    player.now_s += 2.0
    player.play_first_note()
    return player


def test_after_a_clean_pass_the_speed_comes_back_at_the_next_wait() -> None:
    player = slow_down_at_the_same_place()
    player.go_on(14.1)
    assert player.practice.speed_pct == 90  # never changes while it plays
    player.go_on(99, silent=True)
    assert (player.practice.reason, player.practice.speed_pct) == ("stopped", 100)


def test_stopping_inside_the_hard_piece_keeps_it_slow() -> None:
    player = slow_down_at_the_same_place()
    player.go_on(8.1)  # the piece runs from 7 to 9 s
    player.go_on(99, silent=True)
    assert (player.practice.reason, player.practice.speed_pct) == ("stopped", 90)


def test_the_next_loop_starts_slow_until_the_hard_piece_goes_well() -> None:
    player = slow_down_at_the_same_place()
    slowed = player.practice.still_slowed()
    assert slowed is not None

    chart = make_chart(EVEN)
    next_loop = Player(chart)
    next_loop.practice = HandsFree(chart, Section(1.0, 21.0), slowed=slowed)
    assert next_loop.practice.speed_pct == 90
    next_loop.play_first_note()
    next_loop.go_on(22)
    assert next_loop.practice.state == FINISHED
    assert next_loop.practice.speed_pct == 90  # never changes while it plays
    assert next_loop.practice.still_slowed() is None


def test_hearing_a_piece_comes_back_to_it_without_grading() -> None:
    player = Player(make_chart(EVEN))
    player.play_first_note()
    player.go_on(8.1)
    practice = player.practice
    piece, graded = practice.piece, len(practice.score().results)
    practice.hear(player.now_s)
    heard_from = practice.piece
    assert heard_from > piece
    assert practice.state == HEARING

    player.now_s += 3.0
    practice.update(player.now_s, [])
    assert practice.song_time_s(player.now_s) == pytest.approx(
        practice.pieces[heard_from].start_s + 2.5
    )
    assert len(practice.score().results) == graded
    player.now_s += 30.0
    practice.update(player.now_s, [])
    assert (practice.state, practice.piece) == (WAITING, heard_from)

    # Every other key also starts from the piece they asked to hear
    for key, expected in (
        (practice.stop_hearing, (WAITING, heard_from)),
        (practice.pause, (PAUSED, heard_from)),
        (practice.play, (PLAYING, heard_from)),
        (practice.go_back, (WAITING, heard_from - 1)),
    ):
        practice.hear(player.now_s)
        player.now_s += 5.0
        key(player.now_s)
        assert (practice.state, practice.piece) == expected
        practice.pause(player.now_s)


def test_speeding_back_up_can_be_turned_off() -> None:
    player = slow_down_at_the_same_place(speed_back_up=False)
    player.go_on(14.1)
    player.go_on(99, silent=True)
    assert player.practice.speed_pct == 90


def test_restart_goes_back_to_the_speed_the_player_chose() -> None:
    player = slow_down_at_the_same_place()
    player.practice.restart(player.now_s)
    assert player.practice.speed_pct == 100


def test_after_slowing_down_playing_in_step_still_scores_perfect() -> None:
    player = Player(make_chart(EVEN))
    for _ in range(2):
        fail_same_place(player)
    assert player.practice.speed_pct == 90
    player.now_s += 2.0
    player.play_first_note()
    player.go_on(22)
    assert player.practice.state == FINISHED
    assert player.practice.score().perfect_pct == 100


def test_going_back_does_not_hide_the_first_try() -> None:
    player = Player(make_chart(EVEN))
    player.play_first_note()
    player.go_on(8.1)
    player.go_on(99, fret_offset=1)
    player.now_s += 2.0
    player.play_first_note()
    player.go_on(22)
    assert player.practice.score().hit_pct == 100
    assert player.practice.first_try_score().hit_pct == 90  # 4 of 40 missed


def test_stopping_is_not_a_failed_first_try() -> None:
    player = Player(make_chart(EVEN))
    player.play_first_note()
    player.go_on(8.1)
    player.go_on(99, silent=True)
    player.play_first_note()
    player.go_on(22)
    assert player.practice.first_try_score().hit_pct == 100


def test_each_part_can_be_turned_off() -> None:
    no_waiting = Player(make_chart(EVEN), wait_when_stopped=False)
    no_waiting.play_first_note()
    no_waiting.go_on(22, silent=True)
    assert no_waiting.practice.state == FINISHED

    no_going_back = Player(make_chart(EVEN), go_back_on_misses=False)
    no_going_back.play_first_note()
    no_going_back.go_on(22, fret_offset=1)
    assert no_going_back.practice.state == FINISHED

    no_slowing = Player(make_chart(EVEN), slow_down=False)
    for _ in range(4):
        fail_same_place(no_slowing)
    assert no_slowing.practice.speed_pct == 100


def test_strums_get_more_patience_than_single_notes() -> None:
    chart = make_chart([start_s for start_s in EVEN for _string in range(3)])
    chart["notes"] = [{**n, "midi": 60 + n["id"] % 3 * 4} for n in chart["notes"]]
    player = Player(chart)
    player.play_first_note()
    player.go_on(8.1)
    player.go_on(99, fret_offset=1)
    # Six strums wrong, from 8.5 to 11.0 s, and then a moment to grade the last.
    assert player.practice.reason == "missed"
    assert player.practice.go_backs == 1


@pytest.mark.parametrize(
    ("maybe", "goes_back"),
    [((60, 64), False), ((60, 61, 65), True), ((), True)],
)
def test_strums_that_may_have_been_right_dont_go_back(maybe, goes_back) -> None:
    chart = make_chart([start_s for start_s in EVEN for _string in range(3)])
    chart["notes"] = [{**n, "midi": 60 + n["id"] % 3 * 4} for n in chart["notes"]]
    player = Player(chart)
    player.play_first_note()
    # Every strum is misheard as one low note.
    for start_s in EVEN[1:]:
        if player.practice.state != PLAYING:
            break
        misheard = PlayedEvent(player.now_s + 0.4, 45, 1.0, maybe)
        player.now_s += 0.5
        player.practice.update(player.now_s, [misheard])
    assert (player.practice.go_backs > 0) == goes_back
    assert player.practice.score().hit_pct < 20  # they still count as missed


def test_ending_while_it_waits_keeps_the_score() -> None:
    player = Player(make_chart(EVEN))
    player.play_first_note()
    player.go_on(2.1)
    player.go_on(99, silent=True)
    practice = player.practice
    assert (practice.state, practice.reason) == (WAITING, "stopped")
    assert practice.score().hit_pct == 100
    assert len(practice.score().results) == 3
    assert practice.pieces_so_far()[0]["state"] == "new"  # to be played again


def test_keys() -> None:
    player = Player(make_chart(EVEN))
    practice = player.practice
    player.play_first_note()
    player.go_on(8.1)

    practice.pause(player.now_s)
    piece = practice.piece
    player.play_first_note()
    assert practice.state == PAUSED  # a note doesn't end a pause
    practice.play(player.now_s)
    assert practice.state == PLAYING
    # The song leads in for 2 seconds before the first note.
    lead_in_from_s = practice.pieces[piece].start_s - 2
    assert practice.song_time_s(player.now_s) == pytest.approx(lead_in_from_s)

    practice.go_back(player.now_s)
    assert (practice.state, practice.reason) == (WAITING, "by_hand")
    assert practice.piece == piece - 1  # the lead-in belongs to the piece after it

    practice.set_speed(70, player.now_s)
    assert (practice.piece, practice.speed_pct) == (piece - 1, 70)

    practice.restart(player.now_s)
    assert practice.piece == 0
    assert practice.score().results == []


def test_it_does_not_start_before_the_slower_song_is_ready() -> None:
    player = Player(make_chart(EVEN))
    note = PlayedEvent(1.0, 60, 1.0)
    player.practice.update(1.1, [note], can_start=False)
    assert player.practice.state == WAITING


def test_pieces_start_on_notes_and_cover_the_section() -> None:
    chart = make_chart([1, 1.5, 2, 2.5, 4.2, 4.7, 5.2, 14.0, 14.5, 15])
    pieces = split_into_pieces(chart["notes"], Section(1, 16))
    # Cut after the rest at 2.5, and before the long rest's far side.
    assert [piece.start_s for piece in pieces] == [1, 4.2, 14.0]
    assert [piece.end_s for piece in pieces] == [4.2, 14.0, 16]


def test_a_section_without_notes_is_refused() -> None:
    with pytest.raises(ValueError, match="no notes"):
        split_into_pieces(make_chart([1.0])["notes"], Section(5, 9))


@pytest.mark.parametrize(
    ("speed_pct", "expected"),
    [(100, 90), (90, 80), (80, 70), (75, 60), (60, 50), (50, 50)],
)
def test_next_speed_down(speed_pct, expected) -> None:
    assert next_speed_down(speed_pct, 10, 50) == expected
