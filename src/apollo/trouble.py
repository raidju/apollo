"""
Finds the few seconds of a run that went worst, so the player can loop just those.

Apollo sometimes misses a note that was played right, and those misses are spread
out. So a trouble spot is several misses in a row, not just a missed note.

This module only uses plain Python, so it can be reused on any platform.
"""

from __future__ import annotations

from apollo.chords import group_strums
from apollo.practice import MOVED_NOTE_S, Section, section_from_strums

# It takes this many misses in one place to be a trouble spot. Strums need more,
# because Apollo misses more of the ones that were played right.
ENOUGH_NOTES_MISSED = 3
ENOUGH_STRUMS_MISSED = 6

# A section counts as strummed when at least this share of it is chords.
STRUMMED_SHARE = 0.25

# At least this share of the notes from the first miss to the last was missed.
MISSED_SHARE = 0.9

# The misses of one trouble spot all start within this time.
MISSES_WITHIN_S = 6.0

# A shorter loop is over before it's any use, so it gets more of the notes around it.
SPOT_SHORTEST_S = 2.0

# A spot that is most of what is being looped already isn't worth its own loop.
LARGEST_SHARE = 0.5


def find_trouble_spot(
    notes: list[dict], section: Section, runs: list[dict]
) -> Section | None:
    """The stretch of a section that was missed most, or None if nothing stands out.

    notes are the song's chart notes. runs are the saved runs of this section
    with the same chord setting, oldest first. The stretch also has a note before
    and after the misses, because the trouble is often in getting there.
    """
    strums = group_strums(
        [n for n in notes if section.start_s <= n["start_s"] < section.end_s]
    )
    worst = _worst_stretch(strums, _missed_last_time(strums, runs))
    if worst is None:
        return None

    spot = _add_notes_around(strums, *worst)
    if spot.end_s - spot.start_s > LARGEST_SHARE * (section.end_s - section.start_s):
        return None
    return spot


def _missed_last_time(strums: list[list[dict]], runs: list[dict]) -> list[bool]:
    """For each strum, True if it was missed the last time the player got to it."""
    missed = []
    notes_so_far = 0
    for strum in strums:
        notes_so_far += len(strum)
        # A run that stopped early says nothing about the notes it didn't get to.
        last_try = next(
            (
                run
                for run in reversed(runs)
                if run["finished"] or run["notes_graded"] >= notes_so_far
            ),
            None,
        )
        # A little room, because notes move slightly when a song is prepped again.
        from_s = strum[0]["start_s"] - MOVED_NOTE_S
        to_s = strum[-1]["start_s"] + MOVED_NOTE_S
        missed.append(
            last_try is not None
            and any(from_s <= missed_s <= to_s for missed_s in last_try["missed_at_s"])
        )
    return missed


def _worst_stretch(
    strums: list[list[dict]], missed: list[bool]
) -> tuple[int, int] | None:
    """The first and last strum of the stretch with the most misses.

    If two are equal, it's the shorter one, and then the earlier one.
    """
    chords = sum(len(strum) > 1 for strum in strums)
    is_strummed = chords >= max(1, STRUMMED_SHARE * len(strums))
    enough = ENOUGH_STRUMS_MISSED if is_strummed else ENOUGH_NOTES_MISSED
    positions = [i for i, was_missed in enumerate(missed) if was_missed]
    choices = []
    for first in positions:
        start_s = strums[first][0]["start_s"]
        for last in positions:
            length_s = strums[last][0]["start_s"] - start_s
            if last < first or length_s > MISSES_WITHIN_S:
                continue
            count = sum(missed[first : last + 1])
            if count >= enough and count / (last + 1 - first) >= MISSED_SHARE:
                choices.append((-count, length_s, first, last))
    if not choices:
        return None
    _count, _length_s, first, last = min(choices)
    return first, last


def _add_notes_around(strums: list[list[dict]], first: int, last: int) -> Section:
    """One strum more on each side, then the nearest ones until it's long enough."""
    first, last = max(0, first - 1), min(len(strums) - 1, last + 1)
    spot = section_from_strums(strums, first, last)
    while spot.end_s - spot.start_s < SPOT_SHORTEST_S:
        before_s = after_s = float("inf")
        if first > 0:
            before_s = strums[first][0]["start_s"] - strums[first - 1][0]["start_s"]
        if last + 1 < len(strums):
            after_s = strums[last + 1][0]["start_s"] - strums[last][0]["start_s"]
        if before_s == after_s == float("inf"):
            break
        if before_s <= after_s:
            first -= 1
        else:
            last += 1
        spot = section_from_strums(strums, first, last)
    return spot
