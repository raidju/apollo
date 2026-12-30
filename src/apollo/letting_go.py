"""
letting_go.py: closes audio devices, even ones that no longer answer.

When an interface or headphones are unplugged while they play, closing them can wait
forever. Then practice would never end, and Apollo's window could not be closed.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

GIVE_UP_AFTER_S = 2.0

_stuck: list[threading.Thread] = []


def let_go(*steps: Callable[[], object]) -> None:
    """Run the steps that close a device, but don't wait long for one that is gone."""

    def run() -> None:
        """Do each step, also when the one before it went wrong."""
        for step in steps:
            try:
                step()
            except Exception as problem:  # noqa: BLE001 - it is being closed anyway
                logging.getLogger(__name__).warning("Closing the audio: %s", problem)

    closing = threading.Thread(target=run, daemon=True)
    closing.start()
    closing.join(GIVE_UP_AFTER_S)
    if closing.is_alive():
        _stuck.append(closing)


def is_stuck() -> bool:
    """True while a device that is gone still hasn't closed."""
    return any(thread.is_alive() for thread in _stuck)
