"""
library.py: turns a song.json into the short summary the home menu shows.

Pure Python with no GUI or audio code, so it is easy to test and can be
carried to the iPhone version unchanged.
"""

from __future__ import annotations

from typing import Any

# The prep steps in the order they run, with the words a user sees.
# Each entry: (key in song.json "stages", sub-key or None, label while running)
PREP_STEPS = [
    ("ingest", None, "Importing"),
    ("separate", None, "Separating guitar"),
    ("transcribe", "guitar", "Finding notes"),
    ("chart", "guitar", "Writing tab"),
]

# Short names for each step, used in the flowchart of a song that is prepping.
STEP_NAMES = ["File", "Split", "Notes", "Tab"]


def step_states(song: dict[str, Any]) -> list[str]:
    """Return each prep step's state: pending, running, done or failed."""
    stages = song.get("stages", {})
    states = []
    for key, sub, _label in PREP_STEPS:
        value = stages.get(key, "pending")
        if sub is not None:
            value = value.get(sub, "pending") if isinstance(value, dict) else "pending"
        states.append(value)
    return states


def summarize(song: dict[str, Any]) -> dict[str, Any]:
    """Return what the home menu needs to list one song."""
    states = step_states(song)
    done = states.count("done")
    percent = round(100 * done / len(PREP_STEPS))

    if "failed" in states:
        failed = states.index("failed")
        status = "failed"
        status_text = f"{STEP_NAMES[failed]} step failed · Retry"
    elif done == len(PREP_STEPS):
        status = "ready"
        status_text = "Ready · 0 lessons"  # lessons arrive with the song screen
    else:
        # The first step that is not done is the one being worked on.
        current = next(i for i, s in enumerate(states) if s != "done")
        status = "prepping"
        status_text = f"Prepping · {percent}% · {PREP_STEPS[current][2]}"

    return {
        "id": song.get("song_id", ""),
        "title": song.get("title", "Untitled"),
        "status": status,
        "status_text": status_text,
        "percent": percent,
        "steps": [{"name": n, "state": s} for n, s in zip(STEP_NAMES, states)],
        "hue": cover_hue(song.get("song_id", "")),
        "error": song.get("error"),
    }


def cover_hue(song_id: str) -> int:
    """Pick a colour (0-359) from the song id, so a song keeps its colour."""
    return sum(ord(c) for c in song_id) * 37 % 360
