"""
Splits a song into parts to practice, and remembers the player's names for them.

A part is 20 to 30 seconds of the song. It starts on a note, and the cut is made
where the guitar is quiet for longest. The parts start out as Part 1, Part 2 and
so on. The player can rename them, or add their own.

Each part is made of pieces, 2 to 4 seconds long. "Back a bit" jumps to the
start of a piece.

Parts are only made once per song and then saved. Practice scores are matched to
a part by its times, so the times must not move later.

This module only uses plain Python, so it can be reused on any platform.
"""

from __future__ import annotations

from apollo.chords import group_strums
from apollo.practice import Section, section_from_strums
import itertools

PART_SHORTEST_S = 20.0
PART_LONGEST_S = 30.0

PIECE_SHORTEST_S = 2.0
PIECE_LONGEST_S = 4.0

# Pressing "back a bit" this soon after a piece starts goes to the piece before it.
JUST_STARTED_S = 1.0

# Section times this close together are the same section.
SAME_TIME_S = 0.01


# ── splitting ────────────────────────────────────────────────────────────


def make_parts(notes: list[dict]) -> list[dict]:
    """Split a whole song into parts named Part 1, Part 2 and so on."""
    strums = group_strums(notes)
    firsts = _choose_cuts(strums, PART_SHORTEST_S, PART_LONGEST_S)
    parts = []
    for number, first in enumerate(firsts, start=1):
        # A part ends with the strum before the next part, or the song's last one.
        last = firsts[number] - 1 if number < len(firsts) else len(strums) - 1
        section = section_from_strums(strums, first, last)
        parts.append(_new_part(number, f"Part {number}", section, by_player=False))
    return parts


def piece_starts(notes: list[dict], section: Section) -> list[float]:
    """When each piece of a section starts, in song time."""
    inside = [n for n in notes if section.start_s <= n["start_s"] < section.end_s]
    strums = group_strums(inside)
    firsts = _choose_cuts(strums, PIECE_SHORTEST_S, PIECE_LONGEST_S)
    return [strums[first][0]["start_s"] for first in firsts]


def back_a_bit(starts: list[float], song_time_s: float) -> float:
    """Where "back a bit" jumps to. starts comes from piece_starts."""
    earlier = [start for start in starts if start <= song_time_s - JUST_STARTED_S]
    return earlier[-1] if earlier else starts[0]


def _choose_cuts(
    strums: list[list[dict]], shortest_s: float, longest_s: float
) -> list[int]:
    """Which strums start a new stretch. Returns their positions in the list.

    From each start, it looks at the strums between shortest_s and longest_s
    later, and cuts before the one with the longest quiet gap in front of it.
    """
    if not strums:
        return []
    starts = [strum[0]["start_s"] for strum in strums]
    gaps = _gaps_before(strums)

    cuts = [0]
    while starts[-1] - starts[cuts[-1]] > longest_s:
        from_s = starts[cuts[-1]]
        # Near the end of the song, cut early enough to leave a useful last stretch.
        latest_s = min(from_s + longest_s, starts[-1] - shortest_s / 2)
        choices = [
            i
            for i, start_s in enumerate(starts)
            if from_s + shortest_s <= start_s <= latest_s
        ]
        if not choices:  # a long rest: carry on where the guitar comes back
            choices = [
                next(i for i, s in enumerate(starts) if s >= from_s + shortest_s)
            ]
        cuts.append(max(choices, key=lambda i: gaps[i]))
    return cuts


def _gaps_before(strums: list[list[dict]]) -> list[tuple[float, float]]:
    """How quiet it is before each strum, as two numbers to compare in order.

    First the seconds of silence. If notes ring on until the strum, that is 0,
    and the seconds since the strum before it decide.
    """
    gaps = [(0.0, 0.0)]
    ringing_until_s = 0.0
    for before, strum in itertools.pairwise(strums):
        start_s = strum[0]["start_s"]
        ringing_until_s = max(ringing_until_s, *(note["end_s"] for note in before))
        silence_s = max(0.0, start_s - ringing_until_s)
        gaps.append((silence_s, start_s - before[0]["start_s"]))
    return gaps


# ── renaming, and the player's own parts ─────────────────────────────────
#
# These functions take the contents of a parts file and return the new contents.
# store.py does the reading and writing.


def save_part(data: dict, name: str, section: Section) -> dict:
    """Rename the part with these times, or add a new one if there isn't any.

    For a part the player drags, get the section from practice.snap_section.
    """
    name = name.strip()
    if not name:
        raise ValueError("A part needs a name.")

    parts = data["parts"]
    if any(_has_times(part, section) for part in parts):
        parts = [
            {**part, "name": name} if _has_times(part, section) else part
            for part in parts
        ]
    else:
        part_id = max((part["part_id"] for part in parts), default=0) + 1
        parts = parts + [_new_part(part_id, name, section, by_player=True)]
    return {**data, "parts": sorted(parts, key=lambda part: part["start_s"])}


def delete_part(data: dict, part_id: int) -> dict:
    """Remove a part the player made. The parts Apollo made cover the song, so they stay."""
    for part in data["parts"]:
        if part["part_id"] == part_id:
            if not part["made_by_player"]:
                raise ValueError("Only your own parts can be deleted.")
            return {**data, "parts": [p for p in data["parts"] if p is not part]}
    raise KeyError(f"No part with id {part_id}")


def _has_times(part: dict, section: Section) -> bool:
    return (
        abs(part["start_s"] - section.start_s) <= SAME_TIME_S
        and abs(part["end_s"] - section.end_s) <= SAME_TIME_S
    )


def _new_part(part_id: int, name: str, section: Section, by_player: bool) -> dict:
    return {
        "part_id": part_id,
        "name": name,
        "start_s": section.start_s,
        "end_s": section.end_s,
        "made_by_player": by_player,
    }
