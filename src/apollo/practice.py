"""
Practice tools: pick a section of a song, slow it down, save it as a lesson.

This module does the choosing and the time math. stretch.py makes the audio.

Two clocks are used here:
  - Song time: seconds from the start of the song, at normal speed.
  - Clip time: seconds from the start of a practice clip. A clip is a short
    lead-in, then the section at the chosen speed, then a short tail.

At 50% speed, two notes 1 second apart in the song are 2 seconds apart in the
clip. The chart is moved into clip time before scoring, so 50 ms late is 50 ms
late at every speed.

This module only uses plain Python, so it can be reused on any platform.
"""

from __future__ import annotations

from dataclasses import dataclass

from apollo.chords import check_chord_mode, group_strums

# The speeds the player can pick, in percent of normal speed.
SPEEDS_PCT = (50, 60, 70, 75, 80, 90, 100)

# Time to get ready before the first note. The song plays during it.
LEAD_IN_S = 2.0

# Time after the last note, so a note played late can still be graded.
TAIL_S = 0.5

# How far a note can move when a song is prepped again. The note finder works in
# steps of about 12 ms, and nearly every note stays within two of them.
MOVED_NOTE_S = 0.03


@dataclass(frozen=True)
class Section:
    """A part of a song, in song time."""

    start_s: float
    end_s: float


@dataclass(frozen=True)
class PracticeClock:
    """Converts between song time and clip time for one practice clip."""

    section_start_s: float
    speed_pct: int

    def __post_init__(self) -> None:
        check_speed(self.speed_pct)

    def to_clip_time(self, song_time_s: float) -> float:
        """When a moment in the song is heard in the clip."""
        since_section_start_s = song_time_s - self.section_start_s
        return LEAD_IN_S + since_section_start_s * 100 / self.speed_pct

    def to_song_time(self, clip_time_s: float) -> float:
        """Which moment in the song the clip is playing. Used to move the tab."""
        since_section_start_s = (clip_time_s - LEAD_IN_S) * self.speed_pct / 100
        return self.section_start_s + since_section_start_s


def check_speed(speed_pct: int) -> None:
    """Stop with a clear message if the speed isn't one the player can pick."""
    if speed_pct not in SPEEDS_PCT:
        raise ValueError(f"Speed must be one of {SPEEDS_PCT}, got {speed_pct}")


# ── choosing a section ───────────────────────────────────────────────────


def snap_section(notes: list[dict], from_s: float, to_s: float) -> Section:
    """Turn a rough drag over the tab into a section that never cuts a note.

    The start moves to the nearest note. The end moves to where the last
    chosen note stops, or to the next note if that comes first.
    """
    strums = group_strums(notes)
    if not strums:
        raise ValueError("This chart has no notes to practice.")
    from_s, to_s = min(from_s, to_s), max(from_s, to_s)

    starts = [strum[0]["start_s"] for strum in strums]
    first = min(range(len(starts)), key=lambda i: abs(starts[i] - from_s))
    last = first
    while last + 1 < len(starts) and starts[last + 1] < to_s:
        last += 1

    return section_from_strums(strums, first, last)


def section_from_strums(strums: list[list[dict]], first: int, last: int) -> Section:
    """The section holding the strums from position first to position last.

    It ends where the last note stops, or at the next strum if that comes first.
    """
    chosen = [note for strum in strums[first : last + 1] for note in strum]
    end_s = max(note["end_s"] for note in chosen)
    if last + 1 < len(strums):
        end_s = min(end_s, strums[last + 1][0]["start_s"])
    return Section(strums[first][0]["start_s"], end_s)


def fit_section(notes: list[dict], section: Section) -> Section:
    """Fit a saved section to a chart whose notes may have moved a little since.

    Prepping a song again moves some notes slightly. Without this, a section could
    lose its first note, or pick up the first note after it. The saved times stay as
    they are, because practice scores are matched to them.
    """
    starts = [strum[0]["start_s"] for strum in group_strums(notes)]
    if not starts:
        return section

    start_s = section.start_s
    nearest_s = min(starts, key=lambda s: abs(s - start_s))
    if start_s - MOVED_NOTE_S <= nearest_s < start_s:
        start_s = nearest_s

    end_s = section.end_s
    for note in notes:
        starts_before_end_s = section.end_s - note["start_s"]
        rings_after_end_s = note["end_s"] - section.end_s
        # A short last note also starts just before the end, but it stops there too.
        if 0 < starts_before_end_s <= min(MOVED_NOTE_S, rings_after_end_s):
            end_s = min(end_s, note["start_s"])
    return Section(start_s, end_s) if start_s < end_s else section


def practice_chart(chart: dict, section: Section, clock: PracticeClock) -> dict:
    """Copy the chart, keeping only the section's notes, moved into clip time.

    Note ids stay the same, so grades still point at the right notes in the song.
    Notes of one strum get the same chord number and start, because slowing them
    down would otherwise spread them out until they looked like separate notes.
    """
    chosen = [
        note
        for note in chart["notes"]
        if section.start_s <= note["start_s"] < section.end_s
    ]
    moved = []
    for number, strum in enumerate(group_strums(chosen)):
        chord = number if len(strum) > 1 else None
        start_s = clock.to_clip_time(strum[0]["start_s"])
        for note in strum:
            end_s = clock.to_clip_time(note["end_s"])
            moved.append({**note, "start_s": start_s, "end_s": end_s, "chord": chord})
    return {**chart, "notes": moved}


# ── lessons ──────────────────────────────────────────────────────────────
#
# A lesson is a named section with a speed and a chord setting. These functions
# take the contents of lessons.json and return the new contents. store.py does
# the reading and writing.


def add_lesson(
    data: dict,
    name: str,
    target: str,
    section: Section,
    speed_pct: int,
    created_at: str,
    chord_mode: str = "as_played",
) -> dict:
    """Add a lesson to the end of the list. created_at is an ISO date and time."""
    check_speed(speed_pct)
    check_chord_mode(chord_mode)
    if not name.strip():
        raise ValueError("A lesson needs a name.")

    used_ids = [lesson["lesson_id"] for lesson in data["lessons"]]
    lesson = {
        "lesson_id": max(used_ids, default=0) + 1,
        "name": name.strip(),
        "target": target,
        "start_s": section.start_s,
        "end_s": section.end_s,
        "speed_pct": speed_pct,
        "chord_mode": chord_mode,
        "created_at": created_at,
    }
    return {**data, "lessons": data["lessons"] + [lesson]}


def delete_lesson(data: dict, lesson_id: int) -> dict:
    """Remove one lesson."""
    find_lesson(data, lesson_id)
    kept = [lesson for lesson in data["lessons"] if lesson["lesson_id"] != lesson_id]
    return {**data, "lessons": kept}


def find_lesson(data: dict, lesson_id: int) -> dict:
    """Look up one lesson by its id."""
    for lesson in data["lessons"]:
        if lesson["lesson_id"] == lesson_id:
            return lesson
    raise KeyError(f"No lesson with id {lesson_id}")
