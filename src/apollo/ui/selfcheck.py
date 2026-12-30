"""
selfcheck.py: opens the real window, checks that it works, and closes it.

    ApolloPreview --self-check report.json

Used after packaging, because a packaged app can build fine and still be
missing a file. The report lists each check with what it found.
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import time
from typing import Any

PAGE_TIMEOUT_S = 40
FRAME_TEST_S = 3

# home.js says so once it has drawn the songs, even when there are none.
HOME_IS_DRAWN = "document.getElementById('home').dataset.drawn === 'yes'"

# Ask the page which data it is using, and count the frames it draws.
START_PAGE_CHECKS = """
window.selfCheck = { frames: 0 };
Bridge.ready.then((mode) => { window.selfCheck.mode = mode; });
(function count() { window.selfCheck.frames += 1; requestAnimationFrame(count); })();
"""


def run(window: Any, report_path: str) -> None:
    """Run every check, write the report, then close the window."""
    started = time.monotonic()
    report: dict[str, Any] = {}
    try:
        report["page"] = _check_page(window)
        report["page"]["seconds_to_ready"] = round(time.monotonic() - started, 1)
        report["window"] = _check_window(window)
        report["ffmpeg"] = _check_ffmpeg()
        report["audio"] = _check_audio()
        report["practice"] = _check_practice()
        report["ok"] = (
            report["page"]["data"] == "python"
            and report["page"]["home_drawn"]
            and report["page"]["fonts"] > 0
        )
    except Exception as exc:  # noqa: BLE001
        report["ok"] = False
        report["error"] = f"{type(exc).__name__}: {exc}"
    pathlib.Path(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    window.destroy()


def _check_page(window: Any) -> dict[str, Any]:
    """Wait for the home menu to draw, then read what the page is showing."""
    deadline = time.monotonic() + PAGE_TIMEOUT_S
    while not window.evaluate_js(HOME_IS_DRAWN):
        if time.monotonic() > deadline:
            raise TimeoutError("the home menu never appeared")
        time.sleep(0.2)
    window.evaluate_js(START_PAGE_CHECKS)
    time.sleep(FRAME_TEST_S)
    return {
        "title": window.evaluate_js("document.title"),
        "data": window.evaluate_js("window.selfCheck.mode"),
        "home_drawn": window.evaluate_js(HOME_IS_DRAWN),
        "songs": window.evaluate_js("document.querySelectorAll('.song-row').length"),
        "fonts": window.evaluate_js(
            "[...document.fonts].filter((f) => f.status === 'loaded').length"
        ),
        "frames_per_second": round(
            window.evaluate_js("window.selfCheck.frames") / FRAME_TEST_S
        ),
        "browser": window.evaluate_js("navigator.userAgent"),
    }


def _check_window(window: Any) -> dict[str, Any]:
    """How much room the screen has, the page's size, and on Windows its icon."""
    from apollo.ui.window import free_room

    found: dict[str, Any] = {
        "free_room": free_room(),
        "page_size": window.evaluate_js("[innerWidth, innerHeight]"),
    }
    if sys.platform == "win32":
        icon = window.native.Icon.ToBitmap()
        edge = icon.GetPixel(2, icon.Height // 2)  # Apollo's icon is blue there
        found["icon_edge_color"] = [edge.R, edge.G, edge.B]
    return found


def _check_ffmpeg() -> str:
    """The bundled ffmpeg runs, so MP3 and video imports can work."""
    import imageio_ffmpeg

    result = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-version"], capture_output=True, check=True
    )
    return result.stdout.decode(errors="replace").splitlines()[0]


def _check_audio() -> dict[str, Any]:
    """The audio libraries load. No microphone is opened."""
    import sounddevice
    import soundfile

    return {
        "portaudio": sounddevice.get_portaudio_version()[1],
        "libsndfile": soundfile.__libsndfile_version__,
        "devices": len(sounddevice.query_devices()),
    }


def _check_practice() -> dict[str, Any]:
    """Everything the practice screens need loads, and slowing a song down works."""
    import numpy as np

    from apollo import session, take_player  # noqa: F401
    from apollo.stretch import slow_down

    one_second = np.zeros((44100, 2), dtype=np.float32)
    return {"seconds_at_half_speed": len(slow_down(one_second, 44100, 50)) / 44100}
