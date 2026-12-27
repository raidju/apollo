"""
Hands-free practice: decides when the song should play, wait, go back, or slow down.

The player has both hands on the guitar, so practice runs itself:
  - The song starts on the player's first note.
  - If the player stops, it goes back to the start of that piece and waits.
  - After several misses in a row, it goes back one piece and waits. Strums that
    were probably played right, but not heard right, don't count.
  - If the same piece goes wrong again, it also slows down. Once that piece has been
    played cleanly, the speed comes back the next time the song waits.
Each of these can be turned off or adjusted in HandsFreeSettings.

The player can also ask to hear a piece first. Then the real guitar plays from
there, nothing is graded, and practice waits at the same piece afterward.

How it tells a rest from the player stopping: silence alone never counts. The
player has stopped only when the chart had notes to play and none were heard. In
a rest, or while a long note rings, there is nothing to play, so nothing happens.

A "piece" is a few seconds of the song that starts on a note. Apollo doesn't know
where the bars are, so pieces are what the song goes back by.

Two clocks are used here:
  - Song time: seconds from the start of the song, at normal speed.
  - Mic time: seconds since the mic was turned on. It never stops or jumps.
Each time the song starts, the chart is moved into mic time, so 50 ms late is
50 ms late at every speed.

This module only decides. live_hands_free.py plays the sound and listens. It only
uses plain Python, so it can be reused on any platform.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from apollo import practice
from apollo.chords import group_strums
from apollo.onsets import PlayedEvent
from apollo.practice import LEAD_IN_S, PracticeClock, Section
from apollo.scoring import (
    GRADE_AFTER_S,
    HIT_GRADES,
    TIMING_WINDOW_MS,
    NoteResult,
    SessionScore,
    score_session,
    summarize,
)

# What practice is doing.
WAITING = "waiting"  # quiet, and starts when the player plays
PLAYING = "playing"
PAUSED = "paused"  # quiet, and only play() starts it
HEARING = "hearing"  # the real guitar plays, for the player to listen to
FINISHED = "finished"

# Why it is waiting.
FIRST_NOTE = "first_note"
STOPPED = "stopped"
MISSED = "missed"
SLOWED = "slowed"
BY_HAND = "by_hand"

# Pieces are this long, unless a long rest or a long note makes one longer.
SHORTEST_PIECE_S = 2.0
LONGEST_PIECE_S = 4.0

# A piece counts as clean when at least this share of it was hit. Not 100,
# because some notes that are played right aren't heard.
CLEAN_PCT = 80.0

# A strum that was graded as a miss still sounded right when a pluck this close to
# it may have had this share of its notes. See _sounded_right().
SOUNDED_RIGHT_S = 0.08
SOUNDED_RIGHT_SHARE = 0.5

# How long after the player asks to hear a piece its first note comes.
HEAR_LEAD_IN_S = 0.5

_EARLY_S = TIMING_WINDOW_MS / 1000.0
_RECENT_S = 0.5


@dataclass(frozen=True)
class HandsFreeSettings:
    """Every part of hands-free practice, and the numbers to adjust."""

    # Start on the first note. When off, the song starts after a short lead-in.
    start_on_first_note: bool = True
    # When on, only the right first note (in any octave) starts the song, so
    # noodling doesn't. When off, any note does.
    start_needs_right_note: bool = True

    # Wait when the player stops.
    wait_when_stopped: bool = True
    # No note for this long after one was due, and this many notes gone by.
    stopped_after_s: float = 1.2
    stopped_after_notes: int = 2

    # Go back one piece after this many misses in a row.
    go_back_on_misses: bool = True
    misses_to_go_back: int = 4
    # Strums need more, because strums played right are sometimes not heard right.
    strum_misses_to_go_back: int = 6
    # After this many tries at the same piece, let the player carry on.
    tries_before_moving_on: int = 4
    # The player may still be playing when the song goes back. Notes this soon
    # after don't start it again.
    ignore_after_go_back_s: float = 1.0

    # Slow down when going back to the same piece again. Needs go_back_on_misses.
    slow_down: bool = True
    tries_before_slowing: int = 2
    slow_down_by_pct: int = 10
    slowest_pct: int = 50
    # Return to the player's speed after a clean pass of the piece that was slowed.
    speed_back_up: bool = True


def split_into_pieces(notes: list[dict], section: Section) -> list[Section]:
    """Cut a section into pieces of about 2 to 4 seconds, each starting on a note.

    A cut goes after the longest gap it can find, so it lands between phrases.
    """
    starts = [strum[0]["start_s"] for strum in _strums_in(notes, section)]
    if not starts:
        raise ValueError("This section has no notes to practice.")

    cuts = [0]  # positions in starts
    while True:
        piece_start_s = starts[cuts[-1]]
        later = range(cuts[-1] + 1, len(starts))
        choices = [
            i
            for i in later
            if SHORTEST_PIECE_S <= starts[i] - piece_start_s <= LONGEST_PIECE_S
        ]
        if not choices:
            choices = [i for i in later if starts[i] - piece_start_s > LONGEST_PIECE_S]
            choices = choices[:1]
        if not choices:
            break
        # Rounded, so tiny differences between even notes don't matter.
        cuts.append(max(choices, key=lambda i: round(starts[i] - starts[i - 1], 1)))

    edges = [starts[cut] for cut in cuts] + [section.end_s]
    return [Section(edges[i], edges[i + 1]) for i in range(len(cuts))]


def next_speed_down(speed_pct: int, by_pct: int, slowest_pct: int) -> int:
    """The speed to drop to: at least by_pct slower, but not below slowest_pct."""
    slower = [s for s in practice.SPEEDS_PCT if slowest_pct <= s <= speed_pct - by_pct]
    return max(slower, default=speed_pct)


class HandsFree:
    """Feed it every note heard, with update(). It keeps track of what to do.

    After each call, read state, piece and speed_pct. When run_number has gone
    up, the song has just started again: note number one of the current piece
    belongs at first_note_at_s, in mic time.

    slowed carries a slow-down over from the last loop: what still_slowed() gave.
    """

    def __init__(
        self,
        chart: dict,
        section: Section,
        speed_pct: int = 100,
        settings: HandsFreeSettings | None = None,
        slowed: tuple[int, int] | None = None,
    ) -> None:
        practice.check_speed(speed_pct)
        self.settings = settings or HandsFreeSettings()
        self.section = section
        self.pieces = split_into_pieces(chart["notes"], section)
        self.speed_pct = speed_pct
        self.chosen_speed_pct = speed_pct  # what the player picked
        self.run_number = 0
        self.first_note_at_s = 0.0
        self._chart = chart
        self._forget_everything()
        if slowed is not None:
            self.speed_pct, self._slowed_for = slowed
        self._hold(WAITING, FIRST_NOTE, piece=0, now_s=float("-inf"))

    def _forget_everything(self) -> None:
        """Clear every count and grade, for a run from the beginning."""
        self.stops = 0
        self.go_backs = 0
        self._tries: Counter[int] = Counter()  # piece -> times it went wrong
        # Grades from earlier runs, for the part of the song before this run.
        self._kept: dict[int, NoteResult] = {}
        self._kept_extras = 0
        # The last grades of notes that are to be played again.
        self._before_going_back: dict[int, NoteResult] = {}
        self._first_tries: dict[int, NoteResult] = {}
        # The piece it slowed down for, until that has been played cleanly.
        self._slowed_for: int | None = None
        self._run_score = score_session([], [])

    # ── what the player does by hand ─────────────────────────────────────

    def play(self, now_s: float) -> None:
        """Start without waiting for a note, after a short lead-in."""
        if self.state == HEARING:
            self._hold(WAITING, BY_HAND, self.piece, now_s)
        if self.state in (WAITING, PAUSED):
            self._start(now_s + LEAD_IN_S)

    def pause(self, now_s: float) -> None:
        """Stop at the current piece until play() is called."""
        if self.state in (WAITING, PLAYING, HEARING):
            self._hold(PAUSED, BY_HAND, self._piece_to_play(now_s), now_s)

    def hear(self, now_s: float) -> None:
        """Play the real guitar from the current piece on, without grading."""
        if self.state == FINISHED:
            return
        self._hold(HEARING, BY_HAND, self._piece_to_play(now_s), now_s)
        self.run_number += 1
        self.first_note_at_s = now_s + HEAR_LEAD_IN_S
        self._clock = PracticeClock(self.pieces[self.piece].start_s, self.speed_pct)

    def stop_hearing(self, now_s: float) -> None:
        """Wait at the piece the player asked to hear, so they can play it."""
        if self.state == HEARING:
            self._hold(WAITING, BY_HAND, self.piece, now_s)
            # The end of the real guitar can still ring in the mic.
            self._listen_from_s = now_s + self.settings.ignore_after_go_back_s

    def restart(self, now_s: float) -> None:
        """Go back to the beginning of the section and forget the score."""
        self._forget_everything()
        self.speed_pct = self.chosen_speed_pct
        self._hold(WAITING, BY_HAND, 0, now_s)

    def go_back(self, now_s: float) -> None:
        """Go back one piece and wait."""
        piece = max(0, self._piece_to_play(now_s) - 1)
        self._hold(WAITING, BY_HAND, piece, now_s)

    def set_speed(self, speed_pct: int, now_s: float) -> None:
        """Change the speed, and wait at the start of the current piece."""
        practice.check_speed(speed_pct)
        piece = self._piece_to_play(now_s)
        self.speed_pct = speed_pct
        self.chosen_speed_pct = speed_pct
        self._slowed_for = None
        self._hold(WAITING, BY_HAND, piece, now_s)

    # ── what the mic hears ───────────────────────────────────────────────

    def update(
        self, now_s: float, notes: Sequence[PlayedEvent], can_start: bool = True
    ) -> None:
        """Take the notes heard since the last call. now_s is the mic time.

        can_start is False while the sound for a new speed is being made.
        """
        self._heard += notes
        if self.state == WAITING and can_start:
            self._start_if_played(now_s)
        elif self.state == PLAYING:
            self._grade(now_s)
            self._check_run(now_s)
        elif self.state == HEARING and self.song_time_s(now_s) >= self.section.end_s:
            self.stop_hearing(now_s)

    def _start_if_played(self, now_s: float) -> None:
        """Start the song at the moment the player played its first note."""
        # Notes from a moment ago are looked at again, because the pitch of a note
        # can still be corrected just after it was heard.
        self._heard = [n for n in self._heard if n.song_time_s >= now_s - _RECENT_S]
        for note in self._heard:
            if note.song_time_s < self._listen_from_s:
                continue
            if self.settings.start_needs_right_note and not self._is_first_note(note):
                continue
            self._start(note.song_time_s)
            return

    def _is_first_note(self, note: PlayedEvent) -> bool:
        """True if it is one of the notes that start this piece, in any octave."""
        return any(
            (note.midi - expected["midi"]) % 12 == 0 for expected in self.next_notes()
        )

    def _check_run(self, now_s: float) -> None:
        """Decide if the song should stop playing."""
        settings = self.settings
        if settings.wait_when_stopped:
            stopped_at = self._where_player_stopped(now_s)
            if stopped_at is not None:
                self.stops += 1
                self._save_first_tries(before_note_id=stopped_at["id"])
                self._hold(WAITING, STOPPED, self._piece_of(stopped_at), now_s)
                return

        if settings.go_back_on_misses:
            trouble = self._where_misses_began()
            if trouble is not None:
                self._go_back_for_misses(self._piece_of(trouble), now_s)
                return

        if now_s >= self._end_at_s + practice.TAIL_S:
            self.state = FINISHED

    def _where_player_stopped(self, now_s: float) -> dict | None:
        """The first note the player didn't play, if they have stopped."""
        last_heard_s = max(
            (note.song_time_s for note in self._heard), default=float("-inf")
        )
        # A note played just now may not have been heard yet, so leave some time.
        due_by_s = now_s - GRADE_AFTER_S
        not_played = [
            strum[0]
            for strum in self._run_strums
            if last_heard_s + _EARLY_S < strum[0]["start_s"] <= due_by_s
        ]
        if len(not_played) < max(1, self.settings.stopped_after_notes):
            return None
        if now_s - not_played[0]["start_s"] < self.settings.stopped_after_s:
            return None
        return not_played[0]

    def _where_misses_began(self) -> dict | None:
        """The first note of the latest misses in a row, if there are too many."""
        graded = self._run_strums[: self._graded_strums]
        limit = max(1, self.settings.misses_to_go_back)
        if any(len(strum) > 1 for strum in graded[-limit:]):
            limit = max(1, self.settings.strum_misses_to_go_back)
        latest = graded[-limit:]
        if len(latest) < limit:
            return None
        grades = {result.note_id: result.grade for result in self._run_score.results}
        if any(grades[strum[0]["id"]] in HIT_GRADES for strum in latest):
            return None
        # Playing nothing is stopping, not missing. That has its own setting.
        if not any(
            note.song_time_s >= latest[-1][0]["start_s"] - _EARLY_S
            for note in self._heard
        ):
            return None
        if any(self._sounded_right(strum) for strum in latest):
            return None
        return latest[0][0]

    def _sounded_right(self, strum: list[dict]) -> bool:
        """True if a strum graded as a miss was probably played right.

        Ringing strings can make a right chord sound like some other note. Going
        back would then interrupt someone playing well, so before that, this checks
        if the notes on the chart could have been in the sound. Grades don't change.
        """
        wanted = {note["midi"] for note in strum}
        return any(
            abs(played.song_time_s - strum[0]["start_s"]) < SOUNDED_RIGHT_S
            and len(wanted & set(played.maybe)) >= SOUNDED_RIGHT_SHARE * len(wanted)
            for played in self._heard
        )

    def _go_back_for_misses(self, piece: int, now_s: float) -> None:
        """Go back to the piece before the trouble, slower if it keeps happening."""
        settings = self.settings
        if self._tries[piece] >= settings.tries_before_moving_on:
            return
        self._tries[piece] += 1
        self.go_backs += 1
        self._speed_back_up_if_clean()

        reason = MISSED
        if settings.slow_down and (
            self._tries[piece] % max(1, settings.tries_before_slowing) == 0
        ):
            slower_pct = self.next_speed_down()
            if slower_pct < self.speed_pct:
                self.speed_pct = slower_pct
                self._slowed_for = piece
                reason = SLOWED
        self._hold(WAITING, reason, max(0, piece - 1), now_s)
        self._listen_from_s = now_s + settings.ignore_after_go_back_s

    def _speed_back_up_if_clean(self) -> None:
        """Return to the player's speed if the slowed piece has gone well since."""
        if self.settings.speed_back_up and self.still_slowed() is None:
            self.speed_pct = self.chosen_speed_pct
            self._slowed_for = None

    def still_slowed(self) -> tuple[int, int] | None:
        """The slower speed and the piece it is for, until that piece goes well.

        Give it to the next loop, so it doesn't start too fast again.
        """
        if self._slowed_for is None:
            return None
        is_clean = self.pieces_so_far()[self._slowed_for]["state"] == "clean"
        if is_clean and self.settings.speed_back_up:
            return None
        return self.speed_pct, self._slowed_for

    # ── starting and holding ─────────────────────────────────────────────

    def _start(self, first_note_at_s: float) -> None:
        """Play from the current piece, with its first note at this mic time."""
        self.state = PLAYING
        self.run_number += 1
        self.first_note_at_s = first_note_at_s
        self._run_piece = self.piece

        rest_of_section = Section(self.pieces[self.piece].start_s, self.section.end_s)
        self._clock = PracticeClock(rest_of_section.start_s, self.speed_pct)
        chart = practice.practice_chart(self._chart, rest_of_section, self._clock)
        shift_s = first_note_at_s - LEAD_IN_S
        self._run_strums = group_strums(
            [
                {
                    **note,
                    "start_s": note["start_s"] + shift_s,
                    "end_s": note["end_s"] + shift_s,
                }
                for note in chart["notes"]
            ]
        )
        self._end_at_s = self._clock.to_clip_time(self.section.end_s) + shift_s
        self._heard = [
            note
            for note in self._heard
            if note.song_time_s >= first_note_at_s - _EARLY_S
        ]
        self._graded_strums = 0
        self._graded_counts = (0, 0)

    def _hold(self, state: str, reason: str, piece: int, now_s: float) -> None:
        """Go quiet at the start of a piece."""
        self._speed_back_up_if_clean()
        self._save_first_tries()
        self._keep_grades_before(piece)
        self.state = state
        self.reason = reason
        self.piece = piece
        self._listen_from_s = now_s
        self._heard: list[PlayedEvent] = []
        self._run_strums: list[list[dict]] = []
        self._graded_strums = 0
        self._run_score = score_session([], [])

    # ── grades ───────────────────────────────────────────────────────────

    def _grade(self, now_s: float) -> None:
        """Grade the notes of this run that have gone by."""
        while self._graded_strums < len(self._run_strums):
            strum = self._run_strums[self._graded_strums]
            if strum[-1]["start_s"] + GRADE_AFTER_S > now_s:
                break
            self._graded_strums += 1

        counts = (self._graded_strums, len(self._heard))
        if counts != self._graded_counts:
            self._graded_counts = counts
            self._run_score = score_session(self._gone_by(), self._heard)

    def _gone_by(self) -> list[dict]:
        """The notes of this run that can be graded."""
        return [
            note for strum in self._run_strums[: self._graded_strums] for note in strum
        ]

    def _keep_grades_before(self, piece: int) -> None:
        """Save this run's grades up to a piece. The rest will be played again."""
        results = self._grades_since_going_back()
        self._before_going_back |= results
        again = Section(self.pieces[piece].start_s, self.section.end_s)
        for strum in _strums_in(self._chart["notes"], again):
            for note in strum:
                results.pop(note["id"], None)
        self._kept = results
        self._kept_extras += self._run_score.extra_notes

    def _save_first_tries(self, before_note_id: float = float("inf")) -> None:
        """Save the grades of notes played for the first time in this run.

        After stopping, before_note_id leaves out the notes that went by unplayed.
        """
        played = [r for r in self._run_score.results if r.note_id < before_note_id]
        self._run_score.results = played
        for result in played:
            self._first_tries.setdefault(result.note_id, result)

    def first_try_score(self) -> SessionScore:
        """The first try at every note so far. Going back can't raise this one."""
        latest = {r.note_id: r for r in self._run_score.results}
        first = latest | self._first_tries
        in_order = [first[note_id] for note_id in sorted(first)]
        return summarize(in_order, self._kept_extras + self._run_score.extra_notes)

    def score(self) -> SessionScore:
        """The latest try at every note so far.

        Notes that are waiting to be played again keep their last grade until then.
        """
        latest = self._before_going_back | self._grades_since_going_back()
        in_order = [latest[note_id] for note_id in sorted(latest)]
        return summarize(in_order, self._kept_extras + self._run_score.extra_notes)

    def _grades_since_going_back(self) -> dict[int, NoteResult]:
        """The latest grades, without the notes that are to be played again."""
        return self._kept | {r.note_id: r for r in self._run_score.results}

    # ── what to show ─────────────────────────────────────────────────────

    def song_time_s(self, now_s: float) -> float:
        """Where in the song the player is."""
        if self.state == FINISHED:
            return self.section.end_s
        if self.state not in (PLAYING, HEARING):
            return self.pieces[self.piece].start_s
        song_time_s = self._clock.to_song_time(now_s - self.first_note_at_s + LEAD_IN_S)
        return min(song_time_s, self.section.end_s)

    def piece_at(self, now_s: float) -> int:
        """Which piece is being played, or waited at."""
        song_time_s = self.song_time_s(now_s)
        begun = [i for i, p in enumerate(self.pieces) if p.start_s <= song_time_s]
        # The lead-in comes from the piece before, but this is where the run starts
        return max([self.piece, *begun])

    def _piece_to_play(self, now_s: float) -> int:
        """Where the player is. Hearing the guitar play on doesn't move them."""
        return self.piece if self.state == HEARING else self.piece_at(now_s)

    def next_notes(self) -> list[dict]:
        """The note or strum that starts the current piece."""
        return _strums_in(self._chart["notes"], self.pieces[self.piece])[0]

    def next_speed_down(self) -> int:
        """The speed it would slow down to next. The same speed if it can't."""
        return next_speed_down(
            self.speed_pct, self.settings.slow_down_by_pct, self.settings.slowest_pct
        )

    def pieces_so_far(self) -> list[dict]:
        """Every piece with its share of notes hit, and "new", "clean" or "missed".

        A piece stays "new" until all of it has been played.
        """
        grades = self._grades_since_going_back()
        rows = []
        for piece in self.pieces:
            strums = _strums_in(self._chart["notes"], piece)
            results = [grades.get(note["id"]) for strum in strums for note in strum]
            hit_pct, state = None, "new"
            if None not in results:
                hit_pct = summarize(results, 0).hit_pct
                state = "clean" if hit_pct >= CLEAN_PCT else "missed"
            rows.append(
                {
                    "start_s": piece.start_s,
                    "end_s": piece.end_s,
                    "hit_pct": hit_pct,
                    "state": state,
                }
            )
        return rows

    def _piece_of(self, run_note: dict) -> int:
        """The piece a note of this run belongs to."""
        return self.piece_at(run_note["start_s"] + 0.001)


def _strums_in(notes: list[dict], section: Section) -> list[list[dict]]:
    """The strums that start inside a section."""
    return group_strums(
        [n for n in notes if section.start_s <= n["start_s"] < section.end_s]
    )
