"""
L1 · Saved device settings.

latency_ms is the extra audio delay of this computer. The timing check measures it
(timing_check.py), and the player can also change it by hand in Settings. If notes
played on the beat keep scoring as late, raise it. If they keep scoring as early,
lower it.

guitar_input is the name of the input the guitar is plugged into, and guitar_channel
which plug on it. No name means the computer's default. guitar_asked says whether the
player has been shown the choice yet. It comes up once, before the first practice.

record_practice says whether practice runs are recorded for listening back. It starts
off, and stays off until the player says yes. recording_asked says whether the
practice screen has asked them yet. It asks once, before the first practice.

hands_free says whether practice waits for the player by itself. It starts off,
until it has been tried with a real guitar.

start_on_first_note, wait_when_stopped, go_back_on_misses and slow_down are the four
things hands-free practice does by itself. They only matter while hands_free is on.

slow_down_offered says whether practice has offered to slow down yet. It only ever
offers once. After that the player uses the Slow down button.

launch is the animation that plays when a song starts. launch_turns says whether a
different one plays each time instead, and skip_launch that none plays at all.

songs_on_side picks the home menu that lists the songs down the left edge, instead of
the one with the songs in the middle.

still_background stops the moving background. letter_keys says whether single letters
(T, R, S, H and L) are shortcuts. Someone who controls the computer by voice needs them off,
because spoken words can arrive as letters.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from apollo.guitar_input import GuitarInput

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
    guitar_input: str = ""
    guitar_channel: int = 1
    guitar_asked: bool = False
    record_practice: bool = False
    recording_asked: bool = False
    hands_free: bool = False
    start_on_first_note: bool = True
    wait_when_stopped: bool = True
    go_back_on_misses: bool = True
    slow_down: bool = True
    slow_down_offered: bool = False
    launch: str = LAUNCHES[0]
    launch_turns: bool = False
    skip_launch: bool = False
    songs_on_side: bool = False
    still_background: bool = False
    letter_keys: bool = True

    def guitar(self) -> GuitarInput:
        """The input to listen to."""
        return GuitarInput(self.guitar_input, self.guitar_channel)


# The settings that are only on or off, and what each one is until it is changed.
SWITCHES = {
    field.name: field.default
    for field in fields(Settings)
    if isinstance(field.default, bool)
}


def load_settings(path: Path) -> Settings:
    """Read the saved settings. A missing file gives the defaults.

    A damaged file does too.
    """
    if not path.exists():
        return Settings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["schema_version"] != SCHEMA_VERSION:
            return Settings()
        settings = Settings(
            latency_ms=clamp_latency(float(data["latency_ms"])),
            # Files saved before these settings existed don't have them.
            guitar_input=str(data.get("guitar_input", "")),
            guitar_channel=max(1, int(data.get("guitar_channel", 1))),
            launch=known_launch(data.get("launch")),
            **{name: data.get(name, usual) is True for name, usual in SWITCHES.items()},
        )
        # Recording used to be on without asking, and that isn't a yes.
        settings.record_practice = settings.record_practice and settings.recording_asked
        return settings
    except (OSError, ValueError, KeyError, TypeError):
        return Settings()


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
