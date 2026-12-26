"""
L1 · Saved device settings.

latency_ms is the extra audio delay of this computer that the player sets by
hand. If notes played on the beat keep scoring as late, raise it. If they keep
scoring as early, lower it.

record_practice says whether practice runs are recorded for listening back.

hands_free says whether practice waits for the player by itself. It starts off,
until it has been tried with a real guitar.

slow_down_offered says whether practice has offered to slow down yet. It only ever
offers once. After that the player uses the Slow down button.

launch is the animation that plays when a song starts. launch_turns says whether a
different one plays each time instead.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

SCHEMA_VERSION = 1

# Anything outside this range is a typo, not a real audio delay.
MIN_LATENCY_MS = -500.0
MAX_LATENCY_MS = 500.0

# The launches in the app. The first is used until the player picks another.
# ui/web/js/launch.js draws them, and achievements.py says which are unlocked.
LAUNCHES = (
    "rows",
    "slice",
    "roll",
    "letters",
    "line",
    "echo",
    "shatter",
    "reels",
    "slabs",
    "stretch",
    "mix",
    "wave",
    "zoom",
    "tunnel",
)


@dataclass
class Settings:
    """Everything the app remembers about this computer."""

    latency_ms: float = 0.0
    record_practice: bool = True
    hands_free: bool = False
    slow_down_offered: bool = False
    launch: str = LAUNCHES[0]
    launch_turns: bool = False


def load_settings(path: Path) -> Settings:
    """Read the saved settings. A missing file gives the defaults.

    A damaged file does too, except that recording is off, because the player may
    have turned it off.
    """
    if not path.exists():
        return Settings()
    unreadable = Settings(record_practice=False)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["schema_version"] != SCHEMA_VERSION:
            return unreadable
        return Settings(
            latency_ms=clamp_latency(float(data["latency_ms"])),
            # Files saved before these settings existed don't have them.
            record_practice=data.get("record_practice", True) is True,
            hands_free=data.get("hands_free", False) is True,
            slow_down_offered=data.get("slow_down_offered", False) is True,
            launch=known_launch(data.get("launch")),
            launch_turns=data.get("launch_turns", False) is True,
        )
    except (OSError, ValueError, KeyError, TypeError):
        return unreadable


def save_settings(settings: Settings, path: Path) -> None:
    """Write the settings to a temp file, then rename, so a crash can't damage them."""
    data = {"schema_version": SCHEMA_VERSION, **asdict(settings)}
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(path.name + ".tmp")
    temp_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(temp_path, path)


def clamp_latency(latency_ms: float) -> float:
    """Keep a latency value inside the allowed range."""
    return max(MIN_LATENCY_MS, min(MAX_LATENCY_MS, latency_ms))


def known_launch(name: object) -> str:
    """The launch with this name, or the first one if there is none."""
    return name if name in LAUNCHES else LAUNCHES[0]
