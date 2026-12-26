"""
Achievements: what the player has done in practice, and the launches it opens.

Every achievement is worked out from the saved practice history, so nothing is
counted while the player is playing. Each one opens one more launch, the animation
that plays when a song opens. Three launches are open from the start.

Once earned, an achievement is saved with its date and stays, even if the song it
was earned on is deleted.

This module only uses plain Python, so it can be reused on any platform.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import NamedTuple

from apollo import history
from apollo.chords import simplify_chart
from apollo.overview import is_whole_song
from apollo.parts import part_at

# A section with fewer notes than this is too short for a clean run to mean much.
MIN_NOTES = 8

FULL_SPEED_PCT = 100

# The launches everyone has, by the names the page uses. The first is the default.
OPEN_LAUNCHES = {"rows": "Rows", "slice": "Slice", "roll": "Roll"}


@dataclass
class SongPractice:
    """One song's saved practice. chart is None when it can't be read.

    What is worked out about a section is the same for all its runs, so it is
    remembered.
    """

    runs: list[dict]
    parts: list[dict]
    chart: dict | None
    _charts: dict[str, list[dict]] = field(default_factory=dict)  # by chord mode
    _sections: dict[tuple, list[dict]] = field(default_factory=dict)
    _clean_from: dict[tuple, float] = field(default_factory=dict)

    def notes_in(
        self, start_s: float, end_s: float, chord_mode: str = history.FULL_CHORDS
    ) -> list[dict]:
        """The chart notes of a section, with its chords as they were played."""
        if self.chart is None:
            return []
        if chord_mode not in self._charts:
            self._charts[chord_mode] = simplify_chart(self.chart, chord_mode)["notes"]
        section = (start_s, end_s, chord_mode)
        if section not in self._sections:
            self._sections[section] = [
                note
                for note in self._charts[chord_mode]
                if start_s <= note["start_s"] < end_s
            ]
        return self._sections[section]

    def is_long_enough(self, place: dict) -> bool:
        """True if a part, or the section of a run, has enough notes to count."""
        return len(self.notes_in(place["start_s"], place["end_s"])) >= MIN_NOTES

    def clean_from_pct(self, run: dict) -> float:
        """The share of notes to hit for this run to be clean."""
        section = (run["start_s"], run["end_s"], run["chord_mode"])
        if section not in self._clean_from:
            self._clean_from[section] = history.clean_run_pct(self.notes_in(*section))
        return self._clean_from[section]

    def is_clean(self, run: dict) -> bool:
        """True if the run went straight through with most of its notes right."""
        return (
            run["finished"]
            and not run["waited"]
            and self.is_long_enough(run)
            and run["hit_pct"] >= self.clean_from_pct(run)
        )

    def is_rough(self, run: dict) -> bool:
        """True if the run got to the end, but far from clean."""
        rough_below_pct = self.clean_from_pct(run) - history.ROUGH_BELOW_CLEAN_PCT
        return (
            run["finished"]
            and self.is_long_enough(run)
            and run["hit_pct"] < rough_below_pct
        )

    def has_chords(self, run: dict) -> bool:
        """True if the run's section has chords in it as written."""
        as_written = self.clean_from_pct({**run, "chord_mode": history.FULL_CHORDS})
        return as_written < history.CLEAN_SINGLE_NOTES_PCT


@dataclass(frozen=True)
class Progress:
    """How far along an achievement is.

    steps are the dates of the runs that counted, oldest first. It is earned when
    there are as many as it needs.
    """

    steps: list[str]
    need: int = 1

    @property
    def have(self) -> int:
        """How many steps are done, never more than it needs."""
        return min(len(self.steps), self.need)

    @property
    def earned_at(self) -> str | None:
        """When the last step it needed was done, or None if it isn't earned."""
        return self.steps[self.need - 1] if self.have == self.need else None


# ── what each one looks for ──────────────────────────────────────────────


def _first_take(songs: list[SongPractice]) -> Progress:
    """Any run that got to the end."""
    return Progress(
        _in_order(r["played_at"] for song in songs for r in song.runs if r["finished"])
    )


def _clean_part(songs: list[SongPractice]) -> Progress:
    """A clean run of one of the song's parts."""
    return Progress(
        _in_order(
            run["played_at"]
            for song in songs
            for run in song.runs
            if part_at(song.parts, run["start_s"], run["end_s"]) and song.is_clean(run)
        )
    )


def _three_songs(songs: list[SongPractice]) -> Progress:
    """The first practice of each song."""
    return Progress(
        _in_order(
            _in_order(r["played_at"] for r in s.runs)[0] for s in songs if s.runs
        ),
        need=3,
    )


class _Kind(NamedTuple):
    """All that matters about an earlier run, for the achievements that compare two."""

    speed_pct: int
    chord_mode: str
    clean: bool
    rough: bool


def _turned_around(songs: list[SongPractice]) -> Progress:
    """A clean run of something that was rough before, at the same speed."""
    return _clean_after(
        songs,
        lambda before, now: (
            before.rough
            and before.speed_pct == now["speed_pct"]
            and before.chord_mode == now["chord_mode"]
        ),
    )


def _up_to_speed(songs: list[SongPractice]) -> Progress:
    """A clean run at full speed of something that was clean at a slower one."""
    return _clean_after(
        songs,
        lambda before, now: (
            now["speed_pct"] == FULL_SPEED_PCT
            and before.speed_pct < FULL_SPEED_PCT
            and before.chord_mode == now["chord_mode"]
            and before.clean
        ),
    )


def _full_chords(songs: list[SongPractice]) -> Progress:
    """A clean run as written of something that was clean with easier chords.

    Sections with no chords are left out: easier chords change nothing there.
    """
    with_chords = [
        SongPractice([r for r in s.runs if s.has_chords(r)], s.parts, s.chart)
        for s in songs
    ]
    return _clean_after(
        with_chords,
        lambda before, now: (
            now["chord_mode"] == history.FULL_CHORDS
            and before.chord_mode != history.FULL_CHORDS
            and before.clean
        ),
    )


def _every_part(songs: list[SongPractice]) -> Progress:
    """The first clean run of each part, for the song that is closest to done.

    A song with only one part is left out, because that is the same as Clean part.
    """
    closest = Progress([], need=2)
    for song in songs:
        parts = [part for part in song.parts if song.is_long_enough(part)]
        if len(parts) < 2:
            continue
        first_clean = []
        for part in parts:
            runs = history.section_runs(
                {"runs": song.runs}, part["start_s"], part["end_s"]
            )
            clean = _in_order(run["played_at"] for run in runs if song.is_clean(run))
            first_clean += clean[:1]
        progress = Progress(_in_order(first_clean), need=len(parts))
        if progress.have / progress.need > closest.have / closest.need:
            closest = progress
    return closest


def _start_to_finish(songs: list[SongPractice]) -> Progress:
    """A clean run of a whole song, at full speed and as written."""
    return Progress(
        _in_order(
            run["played_at"]
            for song in songs
            for run in song.runs
            if run["speed_pct"] == FULL_SPEED_PCT
            and run["chord_mode"] == history.FULL_CHORDS
            and is_whole_song(song.parts, run["start_s"], run["end_s"])
            and song.is_clean(run)
        )
    )


def _days(songs: list[SongPractice], need: int) -> Progress:
    """The first practice of each day. The days don't have to be in a row."""
    first_of_day: dict[str, str] = {}
    for played_at in _in_order(r["played_at"] for song in songs for r in song.runs):
        first_of_day.setdefault(played_at[:10], played_at)
    return Progress(list(first_of_day.values()), need)


def _minutes(songs: list[SongPractice], need: int) -> Progress:
    """Every full minute played. Runs that stopped early don't say how long they were."""
    runs = [run for song in songs for run in song.runs if run["finished"]]
    steps: list[str] = []
    played_s = 0.0
    for run in sorted(runs, key=lambda run: _when(run["played_at"])):
        played_s += (run["end_s"] - run["start_s"]) * 100 / run["speed_pct"]
        steps += [run["played_at"]] * (int(played_s // 60) - len(steps))
    return Progress(steps, need)


def _clean_after(
    songs: list[SongPractice], counts: Callable[[_Kind, dict], bool]
) -> Progress:
    """The first clean run in each song that came after another run of its section.

    counts gets the kind of an earlier run, and the clean run, and says if that
    earlier run is what is looked for.
    """
    steps = []
    for song in songs:
        # Only the kinds are kept, so a section played hundreds of times stays quick.
        earlier: dict[tuple[float, float], set[_Kind]] = {}
        for run in song.runs:
            before = earlier.setdefault((run["start_s"], run["end_s"]), set())
            clean = song.is_clean(run)
            if clean and any(counts(kind, run) for kind in before):
                steps.append(run["played_at"])
                break
            before.add(
                _Kind(run["speed_pct"], run["chord_mode"], clean, song.is_rough(run))
            )
    return Progress(_in_order(steps))


def _in_order(dates: Iterable[str]) -> list[str]:
    """Dates from oldest to newest."""
    # Compared as dates, because the text sorts wrongly when the time zone changes.
    return sorted(dates, key=_when)


def _when(played_at: str) -> float:
    """A saved date as a number, so dates can be put in order."""
    return datetime.fromisoformat(played_at).timestamp()


# ── the list ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Achievement:
    """One achievement, and the launch it opens."""

    id: str  # saved in achievements.json, so never change it
    name: str
    how: str
    launch: str
    launch_name: str
    progress: Callable[[list[SongPractice]], Progress]


ACHIEVEMENTS = (
    Achievement(
        "first_take",
        "First take",
        "Play any part of a song to the end.",
        "letters",
        "Letters drop",
        _first_take,
    ),
    Achievement(
        "clean_part",
        "Clean part",
        "Play one whole part clean, at any speed.",
        "line",
        "Line",
        _clean_part,
    ),
    Achievement(
        "three_songs",
        "Three songs",
        "Practice three different songs.",
        "echo",
        "Echo",
        _three_songs,
    ),
    Achievement(
        "turned_around",
        "Turned around",
        "Get a part clean after it went badly at the same speed.",
        "shatter",
        "Shatter",
        _turned_around,
    ),
    Achievement(
        "up_to_speed",
        "Up to speed",
        "Get a part clean slowed down, then at full speed.",
        "reels",
        "Reels",
        _up_to_speed,
    ),
    Achievement(
        "full_chords",
        "Full chords",
        "Get a part clean with easier chords, then as written.",
        "slabs",
        "Slabs",
        _full_chords,
    ),
    Achievement(
        "every_part",
        "Every part",
        "Get every part of one song clean.",
        "stretch",
        "Stretch",
        _every_part,
    ),
    Achievement(
        "start_to_finish",
        "Start to finish",
        "Play a whole song clean, at full speed and as written.",
        "mix",
        "All three in one",
        _start_to_finish,
    ),
    Achievement(
        "five_days",
        "Five days",
        "Practice on 5 different days.",
        "wave",
        "Wave",
        lambda songs: _days(songs, 5),
    ),
    Achievement(
        "two_hours",
        "Two hours",
        "Practice for two hours in all.",
        "zoom",
        "Fly through",
        lambda songs: _minutes(songs, 120),
    ),
    Achievement(
        "twenty_days",
        "Twenty days",
        "Practice on 20 different days.",
        "tunnel",
        "Tunnel",
        lambda songs: _days(songs, 20),
    ),
)


# ── what is saved, and what the screens show ─────────────────────────────


def is_valid(data: dict) -> bool:
    """False if someone edited achievements.json into something that can't be used."""
    earned = data.get("earned")
    return isinstance(earned, dict) and all(
        isinstance(saved, dict) and {"earned_at", "seen"} <= saved.keys()
        for saved in earned.values()
    )


def update(data: dict, songs: list[SongPractice]) -> dict:
    """The contents of achievements.json, with everything earned since added."""
    earned = dict(data["earned"])
    for achievement in ACHIEVEMENTS:
        if achievement.id not in earned:
            earned_at = achievement.progress(songs).earned_at
            if earned_at is not None:
                earned[achievement.id] = {"earned_at": earned_at, "seen": False}
    return {**data, "earned": earned}


def mark_seen(data: dict) -> dict:
    """The same contents, with nothing new to tell the player about."""
    earned = {name: {**saved, "seen": True} for name, saved in data["earned"].items()}
    return {**data, "earned": earned}


def rows(data: dict, songs: list[SongPractice]) -> list[dict]:
    """Every achievement for the screen: how to earn it and how far along it is."""
    result = []
    for achievement in ACHIEVEMENTS:
        saved = data["earned"].get(achievement.id)
        progress = achievement.progress(songs)
        result.append(
            {
                "id": achievement.id,
                "name": achievement.name,
                "how": achievement.how,
                "launch": achievement.launch,
                "launch_name": achievement.launch_name,
                "have": progress.need if saved else progress.have,
                "need": progress.need,
                "earned_at": saved["earned_at"] if saved else None,
                "is_new": saved is not None and not saved["seen"],
            }
        )
    return result


def unlocked_launches(data: dict) -> list[str]:
    """The launches the player can pick, by the names the page uses."""
    return [launch["id"] for launch in launches(data) if launch["unlocked"]]


def launches(data: dict) -> list[dict]:
    """Every launch for the Appearance screen, and what opens the locked ones."""
    always_open = [
        {"id": launch, "name": name, "unlocked": True, "unlocked_by": None}
        for launch, name in OPEN_LAUNCHES.items()
    ]
    earned_ones = [
        {
            "id": achievement.launch,
            "name": achievement.launch_name,
            "unlocked": achievement.id in data["earned"],
            "unlocked_by": achievement.name,
        }
        for achievement in ACHIEVEMENTS
    ]
    return always_open + earned_ones
