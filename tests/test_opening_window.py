"""How big the window opens, and its icon."""

import json
import os
import struct
import subprocess
import sys

import pytest

from apollo.ui.window import free_room, icon_file, opening_size


@pytest.mark.parametrize(
    ("room", "size", "smallest", "fills_the_screen"),
    [
        (None, (1280, 800), (1100, 700), False),
        ((1920, 1032), (1280, 800), (1100, 700), False),
        ((1366, 720), (1280, 720), (1100, 700), True),  # a small laptop
        ((1280, 672), (1280, 672), (1100, 672), True),  # 1920 x 1080 at 150%
        ((1024, 720), (1024, 720), (1024, 700), True),
    ],
)
def test_the_window_fits_on_the_screen(room, size, smallest, fills_the_screen) -> None:
    options = opening_size(room)
    assert (options["width"], options["height"]) == size
    assert options["min_size"] == smallest
    assert options["maximized"] is fills_the_screen


@pytest.mark.skipif(sys.platform == "linux", reason="only known on Windows and Mac")
def test_the_room_on_this_screen() -> None:
    width, height = free_room()
    assert 600 <= width <= 10000
    assert 400 <= height <= 10000


def test_the_icon_has_every_size_windows_asks_for() -> None:
    folder = os.path.dirname(icon_file())
    with open(os.path.join(folder, "apollo.ico"), "rb") as file:
        data = file.read()
    count = struct.unpack("<H", data[4:6])[0]
    sizes = {data[6 + 16 * i] or 256 for i in range(count)}
    assert {16, 24, 32, 48, 256} <= sizes
    with open(os.path.join(folder, "apollo.icns"), "rb") as file:
        assert file.read(4) == b"icns"


@pytest.mark.skipif(
    sys.platform != "win32" or "CI" not in os.environ,
    reason="opens a real window, so only on GitHub's Windows machine",
)
def test_the_real_window(tmp_path) -> None:
    report = tmp_path / "report.json"
    code = f"from apollo.ui.app import main; main({str(report)!r})"
    subprocess.run([sys.executable, "-c", code], cwd=tmp_path, timeout=120, check=True)
    found = json.loads(report.read_text(encoding="utf-8"))
    assert found["ok"], found
    red, _green, blue = found["window"]["icon_edge_color"]
    assert blue > 200 > red, found["window"]
    room, page = found["window"]["free_room"], found["window"]["page_size"]
    assert page[0] <= room[0], found["window"]
    assert page[1] <= room[1], found["window"]
