"""
window.py: how big Apollo's window opens, and its icon.

The screens are designed for 1280 x 800. A small laptop has less room than that, and so
does a bigger one where Windows is set to 150%. There the window fills the screen, or
its title bar and bottom buttons would end up outside it.
"""

from __future__ import annotations

import pathlib
import sys
from typing import Any

SIZE = (1280, 800)
SMALLEST = (1100, 700)

ICON_DIR = pathlib.Path(__file__).parent / "icon"

# With its own name, Windows shows Apollo's icon in the taskbar and not Python's.
WINDOWS_APP_ID = "Raidju.Apollo"


def icon_file() -> str:
    """Apollo's icon, in the format this system uses."""
    name = "apollo.icns" if sys.platform == "darwin" else "apollo.ico"
    return str(ICON_DIR / name)


def use_own_taskbar_icon() -> None:
    """Call it before the window opens. Only Windows needs it."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(WINDOWS_APP_ID)


def opening_size(room: tuple[int, int] | None) -> dict[str, Any]:
    """The size options for the window. room is what free_room() gave."""
    if room is None:
        room = SIZE
    return {
        "width": min(SIZE[0], room[0]),
        "height": min(SIZE[1], room[1]),
        "min_size": (min(SMALLEST[0], room[0]), min(SMALLEST[1], room[1])),
        "maximized": room[0] < SIZE[0] or room[1] < SIZE[1],
    }


def free_room() -> tuple[int, int] | None:
    """The width and height of the main screen without the taskbar or menu bar.

    In the same units as the window's size, so a screen at 150% counts as smaller.
    None where it isn't known.
    """
    try:
        if sys.platform == "win32":
            return _free_room_on_windows()
        if sys.platform == "darwin":
            return _free_room_on_mac()
    except Exception:  # noqa: BLE001 - the window must open anyway
        return None
    return None


def _free_room_on_windows() -> tuple[int, int] | None:
    import ctypes
    from ctypes import wintypes

    get_work_area = 0x0030
    area = wintypes.RECT()
    user32 = ctypes.windll.user32
    if not user32.SystemParametersInfoW(get_work_area, 0, ctypes.byref(area), 0):
        return None
    scale = user32.GetDpiForSystem() / 96
    return int((area.right - area.left) / scale), int((area.bottom - area.top) / scale)


def _free_room_on_mac() -> tuple[int, int]:
    import AppKit

    size = AppKit.NSScreen.mainScreen().visibleFrame().size
    return int(size.width), int(size.height)
