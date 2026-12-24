"""
Takes: the player's own recordings of their practice runs.

A take is one run's guitar, saved alone, plus where the song was playing under
it. The song itself isn't saved again: listen_back.py adds it when the player
listens.

These functions take the contents of takes.json and return the new contents.
store.py does the reading and writing. This module only uses plain Python, so
it can be reused on any platform.
"""

from __future__ import annotations

# How many takes each song keeps. Starred ones are kept on top of these.
KEEP_NEWEST = 5

# What a take copies from its run in the practice history.
_FROM_RUN = (
    "target",
    "start_s",
    "end_s",
    "speed_pct",
    "chord_mode",
    "played_at",
    "finished",
    "waited",
    "hit_pct",
)


def make_take(run: dict, pieces: list[dict], duration_s: float) -> dict:
    """Describe a recording. run is from history.make_run, pieces from TakeRecorder."""
    copied = {key: run[key] for key in _FROM_RUN}
    return {**copied, "duration_s": duration_s, "starred": False, "pieces": pieces}


def add_take(data: dict, take: dict, keep_newest: int = KEEP_NEWEST) -> dict:
    """Add a take to the end of the list, number it, and drop the oldest extras."""
    take_id = max((old["take_id"] for old in data["takes"]), default=0) + 1
    all_takes = data["takes"] + [{"take_id": take_id, **take}]
    not_starred = [t["take_id"] for t in all_takes if not t["starred"]]
    dropped = not_starred[: max(0, len(not_starred) - keep_newest)]
    kept = [t for t in all_takes if t["take_id"] not in dropped]
    return {**data, "takes": kept}


def star_take(data: dict, take_id: int, starred: bool = True) -> dict:
    """Star a take to keep it, or take the star off.

    Taking the star off deletes nothing until the next take is added, so a
    wrong click can be undone.
    """
    find_take(data, take_id)
    changed = [
        {**take, "starred": starred} if take["take_id"] == take_id else take
        for take in data["takes"]
    ]
    return {**data, "takes": changed}


def delete_take(data: dict, take_id: int) -> dict:
    """Remove one take, starred or not."""
    find_take(data, take_id)
    kept = [take for take in data["takes"] if take["take_id"] != take_id]
    return {**data, "takes": kept}


def find_take(data: dict, take_id: int) -> dict:
    """Look up one take by its id."""
    for take in data["takes"]:
        if take["take_id"] == take_id:
            return take
    raise KeyError(f"No recording with id {take_id}")
