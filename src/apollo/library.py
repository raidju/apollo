"""
library.py: turns a song.json into the short summary the home menu shows.

Pure Python with no GUI or audio code, so it is easy to test and can be
carried to the iPhone version unchanged.
"""

from __future__ import annotations

import re
from typing import Any

# The prep steps in the order they run, with the words a user sees.
# Each entry: (key in song.json "stages", sub-key or None, label while running)
PREP_STEPS = [
    ("ingest", None, "Importing"),
    ("separate", None, "Separating guitar"),
    ("transcribe", "guitar", "Finding notes"),
    ("chart", "guitar", "Writing tab"),
]

# How much of the wait each step after importing takes, in percent. Measured on a
# 3 minute 20 song.
STEP_SHARES = {"separate": 90, "transcribe": 9, "chart": 1}

# Short names for each step, used in the flowchart of a song that is prepping.
STEP_NAMES = ["File", "Split", "Notes", "Tab"]

# A date and time, or an id: nobody names a song like that.
_LONG_NUMBER = re.compile(r"\d{8,}")
_WORDS_RUN_TOGETHER = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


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
    percent = sum(
        STEP_SHARES.get(key, 0)
        for (key, _sub, _label), state in zip(PREP_STEPS, states)
        if state == "done"
    )

    if "failed" in states:
        failed = states.index("failed")
        status = "failed"
        status_text = f"{STEP_NAMES[failed]} step failed · Retry"
    elif done == len(PREP_STEPS):
        status = "ready"
        status_text = "Ready"
    else:
        # The first step that is not done is the one being worked on.
        current = next(i for i, s in enumerate(states) if s != "done")
        status = "prepping"
        status_text = f"Prepping · {percent}% · {PREP_STEPS[current][2]}"

    return {
        "id": song.get("song_id", ""),
        "title": tidy_title(song.get("title", "Untitled")),
        "status": status,
        "status_text": status_text,
        "percent": percent,
        "steps": [{"name": n, "state": s} for n, s in zip(STEP_NAMES, states)],
        "hue": cover_hue(song.get("song_id", "")),
        "error": song.get("error"),
    }


def tidy_title(title: str) -> str:
    """Take the long numbers a recorder or a clip program adds out of a file name.

    "MedalTVRoblox20261030145216113-trim-1795271477599" becomes "Medal TV Roblox".
    A name without such a number stays as it is, and so does one that is only numbers.
    """
    if not _LONG_NUMBER.search(title):
        return title
    words = _LONG_NUMBER.sub(" ", title)
    words = _WORDS_RUN_TOGETHER.sub(" ", re.sub(r"[-_.]+", " ", words))
    words = re.sub(r"\btrim\b", " ", words, flags=re.IGNORECASE)
    tidy = " ".join(words.split())
    return tidy if re.search(r"[^\W\d]", tidy) else title


def cover_hue(song_id: str) -> int:
    """Pick a colour (0-359) from the song id, so a song keeps its colour."""
    return sum(ord(c) for c in song_id) * 37 % 360
