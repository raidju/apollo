"""
Practice history: remembers how every run went.

A run is one time through a section of a song (or the whole song) at one speed.
A loop played five times is five runs. The posters' scores, the best score of
each section, accuracy over time, and Continue are all worked out from the runs,
so nothing else has to be saved.

These functions take the contents of history.json. store.py does the reading and
writing. This module only uses plain Python, so it can be reused on any platform.
"""

from __future__ import annotations

from apollo.chords import group_strums
from apollo.practice import SPEEDS_PCT, PracticeClock
from apollo.scoring import HIT_GRADES, SessionScore, usual_timing_error_ms

# Section times this close together are the same section.
SAME_TIME_S = 0.01

# How a chart's chords are shown when its chord_mode isn't set.
FULL_CHORDS = "as_played"

# This many clean runs in a row bring up the offer of a faster speed.
RUNS_BEFORE_OFFER = 3

# A run is clean from this share of notes hit. It isn't higher because Apollo
# misses some notes that were played right, and more of them in chords.
CLEAN_SINGLE_NOTES_PCT = 85.0
CLEAN_CHORDS_PCT = 70.0

# This many rough runs in a row mean the player is struggling at this speed.
ROUGH_RUNS_BEFORE_OFFER = 2

# A run is rough when its share of notes hit is this far under a clean run's. That
# is about one note in three played wrong.
ROUGH_BELOW_CLEAN_PCT = 15.0


# ── saving a run ─────────────────────────────────────────────────────────


def is_worth_saving(score: SessionScore) -> bool:
    """False if no chart note was even tried, such as when only listening."""
    return any(result.played_midi is not None for result in score.results)


def make_run(
    chart: dict,
    score: SessionScore,
    start_s: float,
    end_s: float,
    played_at: str,
    clock: PracticeClock | None = None,
    target: str = "guitar",
    waited: bool = False,
    after_restart: bool = False,
) -> dict:
    """Turn the score of one run into the record that gets saved.

    chart is the one that was played: the practice clip's, along with its clock,
    or the song's own chart with no clock. start_s and end_s are the section in
    song time. played_at is a local ISO date and time. waited means practice
    stopped or went back for the player, so some notes had more than one try.
    after_restart means the player gave up on a try just before, well into it.
    """
    missed_ids = {r.note_id for r in score.results if r.grade not in HIT_GRADES}
    missed_at_s = [n["start_s"] for n in chart["notes"] if n["id"] in missed_ids]
    if clock is not None:
        missed_at_s = [round(clock.to_song_time(time_s), 3) for time_s in missed_at_s]

    return {
        "target": target,
        "start_s": start_s,
        "end_s": end_s,
        "speed_pct": clock.speed_pct if clock is not None else 100,
        "chord_mode": chart.get("chord_mode", FULL_CHORDS),
        "played_at": played_at,
        "finished": len(score.results) == len(chart["notes"]),
        "waited": waited,
        "after_restart": after_restart,
        "notes_graded": len(score.results),
        "hit_pct": score.hit_pct,
        "perfect_pct": score.perfect_pct,
        "usual_timing_error_ms": usual_timing_error_ms(score.results),
        "extra_notes": score.extra_notes,
        "missed_at_s": missed_at_s,
    }


def add_run(data: dict, run: dict) -> dict:
    """Add a run to the end of the list and give it a number."""
    run_id = max((old["run_id"] for old in data["runs"]), default=0) + 1
    return {**data, "runs": data["runs"] + [{"run_id": run_id, **run}]}


# ── looking back ─────────────────────────────────────────────────────────


def section_runs(
    data: dict, start_s: float, end_s: float, chord_mode: str | None = None
) -> list[dict]:
    """Every run of one section, oldest first. chord_mode None means any."""
    return [
        run
        for run in data["runs"]
        if abs(run["start_s"] - start_s) <= SAME_TIME_S
        and abs(run["end_s"] - end_s) <= SAME_TIME_S
        and chord_mode in (None, run["chord_mode"])
    ]


def best_run(runs: list[dict]) -> dict | None:
    """The best clean run: the most notes hit, or if equal, the faster one.

    A run that stopped early doesn't count: hitting the only two notes that went
    by isn't a 100% on the section. Neither does one that waited for the player,
    because its score is for the last try at each note.
    """
    clean = [run for run in runs if run["finished"] and not run["waited"]]
    return max(clean, key=lambda r: (r["hit_pct"], r["speed_pct"]), default=None)


def song_score(data: dict) -> float | None:
    """The average of each played section's best score, or None before the first."""
    best_runs: list[dict | None] = []
    waiting = data["runs"]
    while waiting:
        section = section_runs(
            {"runs": waiting}, waiting[0]["start_s"], waiting[0]["end_s"]
        )
        best_runs.append(best_run(section))
        waiting = [run for run in waiting if run not in section]
    scores = [run["hit_pct"] for run in best_runs if run is not None]
    return sum(scores) / len(scores) if scores else None


def last_run(data: dict) -> dict | None:
    """The newest run. Its section and speed are where Continue picks up."""
    return data["runs"][-1] if data["runs"] else None


def accuracy_by_day(runs: list[dict]) -> list[dict]:
    """The share of notes hit on each day played, oldest day first.

    Runs from several songs can be passed in together. Longer runs count for
    more, because every note counts once.
    """
    hits: dict[str, float] = {}
    notes: dict[str, int] = {}
    for run in runs:
        day = run["played_at"][:10]
        hits[day] = hits.get(day, 0.0) + run["hit_pct"] / 100 * run["notes_graded"]
        notes[day] = notes.get(day, 0) + run["notes_graded"]
    return [
        {"day": day, "hit_pct": 100 * hits[day] / notes[day]}
        for day in sorted(notes)
        if notes[day] > 0
    ]


# ── offering another speed ───────────────────────────────────────────────


def faster_speed_offer(data: dict, notes: list[dict]) -> int | None:
    """The speed to offer after the newest run, as in "Ready for 80%?", or None.

    notes are the chart notes of the section that was just played. The offer
    comes after every third clean run in a row at the same speed, so a player
    who ignores it isn't asked again after each run. Giving up well into a try
    starts the count again, or restarting would hide the tries that went badly.
    """
    newest = last_run(data)
    if newest is None:
        return None
    needed_pct = clean_run_pct(notes)

    clean_in_a_row = 0
    for run in _runs_like_the_newest(data):
        straight_through = run["finished"] and not run["waited"]
        same_speed = run["speed_pct"] == newest["speed_pct"]
        if not (straight_through and same_speed and run["hit_pct"] >= needed_pct):
            break
        clean_in_a_row += 1
        if run.get("after_restart", False):  # not in runs saved before this existed
            break

    if clean_in_a_row == 0 or clean_in_a_row % RUNS_BEFORE_OFFER != 0:
        return None
    faster = [speed for speed in SPEEDS_PCT if speed > newest["speed_pct"]]
    return min(faster, default=None)


def is_struggling(data: dict, notes: list[dict]) -> bool:
    """True if the newest runs were all rough, so a slower speed would help.

    notes are the chart notes of the section that was just played. Only runs that
    got to the end count, because one that stopped early may just be the player
    leaving.
    """
    newest = last_run(data)
    if newest is None:
        return False
    rough_pct = clean_run_pct(notes) - ROUGH_BELOW_CLEAN_PCT
    latest = _runs_like_the_newest(data)[:ROUGH_RUNS_BEFORE_OFFER]
    return len(latest) == ROUGH_RUNS_BEFORE_OFFER and all(
        run["finished"]
        and run["speed_pct"] == newest["speed_pct"]
        and run["hit_pct"] < rough_pct
        for run in latest
    )


def _runs_like_the_newest(data: dict) -> list[dict]:
    """Every run of the section and chords that were just played, newest first."""
    newest = data["runs"][-1]
    runs = section_runs(data, newest["start_s"], newest["end_s"], newest["chord_mode"])
    return [run for run in reversed(runs) if run["target"] == newest["target"]]


def clean_run_pct(notes: list[dict]) -> float:
    """The share of notes to hit for a clean run: lower the more notes are in chords."""
    if not notes:
        return CLEAN_SINGLE_NOTES_PCT
    in_chords = sum(len(strum) for strum in group_strums(notes) if len(strum) > 1)
    lower_by_pct = CLEAN_SINGLE_NOTES_PCT - CLEAN_CHORDS_PCT
    return CLEAN_SINGLE_NOTES_PCT - lower_by_pct * in_chords / len(notes)
