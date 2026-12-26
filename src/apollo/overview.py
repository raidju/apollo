"""
Works out what the Songs and Song screens show, from a song's saved files.

It turns the practice history into names and numbers for the player: which part
to practice next, how each part is going, and where Continue picks up.

This module only uses plain Python, so it can be reused on any platform.
"""

from __future__ import annotations

from datetime import datetime

from apollo import history, plan
from apollo.parts import part_at

# A part with a best score under this is still worth practicing next.
GOOD_ENOUGH_PCT = 80.0

WHOLE_SONG = "Whole song"

# Tonight's plan: how many parts it has, and about how long to spend on each.
PLAN_PARTS = 3
PLAN_MINUTES_PER_PART = 6

# How many more parts the lesson plan suggests.
SUGGESTIONS = 2


def place_name(parts: list[dict], start_s: float, end_s: float) -> str:
    """What to call a stretch of the song: a part's name, or its times."""
    part = part_at(parts, start_s, end_s)
    if part is not None:
        return part["name"]
    if is_whole_song(parts, start_s, end_s):
        return WHOLE_SONG
    return f"{_clock_time(start_s)} to {_clock_time(end_s)}"


def is_whole_song(parts: list[dict], start_s: float, end_s: float) -> bool:
    """True when a section covers every part of the song."""
    if not parts:
        return False
    song_start_s = min(part["start_s"] for part in parts)
    song_end_s = max(part["end_s"] for part in parts)
    return start_s <= song_start_s and end_s >= song_end_s


def _clock_time(seconds: float) -> str:
    """Seconds as minutes and seconds, so 75 gives "1:15"."""
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def part_rows(parts: list[dict], data: dict) -> list[dict]:
    """Every part with its best run, and how it was played last.

    A row can be passed to practice as it is, to play the part the same way again.
    """
    rows = []
    for part in parts:
        runs = history.section_runs(data, part["start_s"], part["end_s"])
        best = history.best_run(runs)
        place = _place(
            part["name"],
            part["start_s"],
            part["end_s"],
            history.last_run({"runs": runs}),
        )
        rows.append(
            {
                **part,
                **place,
                "times_played": len(runs),
                "best_hit_pct": best["hit_pct"] if best else None,
                # A best score can come from a slowed run or simpler chords, so
                # the screen has to show these next to it.
                "best_speed_pct": best["speed_pct"] if best else None,
                "best_chord_mode": best["chord_mode"] if best else None,
            }
        )
    return rows


def next_up(parts: list[dict], data: dict) -> dict | None:
    """What to practice next: the first part that isn't going well yet.

    When all of them are, it's the one with the lowest best score.
    """
    rows = part_rows(parts, data)
    if not rows:
        return None

    def best_pct(row: dict) -> float:
        """The best score of a part, or 0 if it has none yet."""
        return row["best_hit_pct"] or 0.0

    row = next((r for r in rows if best_pct(r) < GOOD_ENOUGH_PCT), None)
    row = row or min(rows, key=best_pct)
    return _planned_part(row)


def _planned_part(row: dict) -> dict:
    """What the lesson plan shows about a part, and what practice needs to play it."""
    to_play = ("name", "start_s", "end_s", "speed_pct", "chord_mode")
    to_show = ("best_hit_pct", "best_speed_pct", "best_chord_mode")
    return {name: row[name] for name in (*to_play, *to_show)}


def tonight(songs: list[dict]) -> dict:
    """Tonight's plan: what is next in up to three songs, and about how long it takes.

    The songs played last come first. Songs that were never played fill the rest,
    in the order they are given.
    """
    to_practice = [song for song in songs if song["next_up"] is not None]
    # Sorting keeps the order of songs that are equal, so the never played ones stay put.
    to_practice.sort(
        key=lambda song: _when(song["last_played_at"]) if song["last_played_at"] else 0,
        reverse=True,
    )
    chosen = [
        {"song_id": song["id"], **song["next_up"]} for song in to_practice[:PLAN_PARTS]
    ]
    return _plan_of(chosen, made_by_player=False)


def players_plan(songs: list[dict], entries: list[dict]) -> dict:
    """The plan the player put together, in their order.

    A part that is gone, or whose song isn't ready, is left out.
    """
    ready = {song["id"]: song for song in songs if song["status"] == "ready"}
    chosen = []
    for entry in entries:
        song = ready.get(entry["song_id"])
        row = part_at(song["parts"], entry["start_s"], entry["end_s"]) if song else None
        if row is not None:
            chosen.append({"song_id": song["id"], **_planned_part(row)})
    return _plan_of(chosen, made_by_player=True)


def _plan_of(chosen: list[dict], made_by_player: bool) -> dict:
    """A lesson plan with about how long it takes."""
    return {
        "parts": chosen,
        "minutes": PLAN_MINUTES_PER_PART * len(chosen),
        "made_by_player": made_by_player,
    }


def worth_adding(songs: list[dict], planned: list[dict]) -> list[dict]:
    """The weakest part of each song that was played, weakest first, for the plan.

    Only parts with a score that aren't in the plan yet.
    """
    weakest = []
    for song in songs:
        rows = [
            {"song_id": song["id"], **_planned_part(row)}
            for row in song["parts"]
            if row["best_hit_pct"] is not None and row["best_hit_pct"] < GOOD_ENOUGH_PCT
        ]
        rows = [r for r in rows if not any(plan.is_same(r, part) for part in planned)]
        if rows:
            weakest.append(min(rows, key=lambda row: row["best_hit_pct"]))
    return sorted(weakest, key=lambda row: row["best_hit_pct"])[:SUGGESTIONS]


def continue_at(parts: list[dict], data: dict) -> dict | None:
    """Where the player left off in this song, or None if it was never played."""
    newest = history.last_run(data)
    if newest is None:
        return None
    start_s, end_s = newest["start_s"], newest["end_s"]
    return _place(place_name(parts, start_s, end_s), start_s, end_s, newest)


def _place(name: str, start_s: float, end_s: float, run: dict | None) -> dict:
    """A place to practice, with the speed and chords of an earlier run of it."""
    return {
        "name": name,
        "start_s": start_s,
        "end_s": end_s,
        "speed_pct": run["speed_pct"] if run else 100,
        "chord_mode": run["chord_mode"] if run else history.FULL_CHORDS,
    }


def _scored_runs(parts: list[dict], data: dict) -> dict:
    """The runs that count for the song's score: of a part, or of the whole song.

    A few seconds the player picked to loop are left out. They are usually the
    hardest ones, so practicing them would pull the score down. To make a loop
    count, save it as a part.
    """
    if not parts:
        return data
    runs = [
        run
        for run in data["runs"]
        if part_at(parts, run["start_s"], run["end_s"]) is not None
        or is_whole_song(parts, run["start_s"], run["end_s"])
    ]
    return {**data, "runs": runs}


def song_progress(parts: list[dict], data: dict) -> dict:
    """What a song's poster shows, next to its title."""
    newest = history.last_run(data)
    return {
        "score_pct": history.song_score(_scored_runs(parts, data)),
        "last_played_at": newest["played_at"] if newest else None,
        "next_up": next_up(parts, data),
    }


def latest(items: list[dict]) -> dict | None:
    """The run or recording that was played last."""
    # Compared as dates, because the text sorts wrongly when the time zone changes.
    return max(items, key=lambda item: _when(item["played_at"]), default=None)


def _when(played_at: str) -> float:
    """A saved date as a number, so dates can be put in order."""
    return datetime.fromisoformat(played_at).timestamp()
