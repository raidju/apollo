"""
paths.py: where Apollo keeps its files, from source or as a packaged app.

From source, songs go in "songs/" in the folder you run from. A packaged app
can be started from anywhere (Finder starts it in "/"), so it looks for the
project folder it was built in, and uses the user's own data folder if there
isn't one.
"""

from __future__ import annotations

import os
import pathlib
import sys


def is_packaged() -> bool:
    """True inside a PyInstaller build."""
    return bool(getattr(sys, "frozen", False))


def project_root() -> pathlib.Path | None:
    """The project folder this packaged app sits in, or None if it was moved out."""
    for folder in pathlib.Path(sys.executable).resolve().parents:
        if (folder / "pyproject.toml").exists() and (
            folder / "src" / "apollo"
        ).is_dir():
            return folder
    return None


def user_data_dir() -> pathlib.Path:
    """The normal place for an app's files on this system."""
    home = pathlib.Path.home()
    if sys.platform == "win32":
        base = pathlib.Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
    elif sys.platform == "darwin":
        base = home / "Library" / "Application Support"
    else:
        base = pathlib.Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share"))
    return base / "Apollo"


def songs_root() -> pathlib.Path:
    """The folder that holds every imported song."""
    if not is_packaged():
        return pathlib.Path("songs")
    return (project_root() or user_data_dir()) / "songs"


def settings_file() -> pathlib.Path:
    """This computer's saved settings, next to the songs folder."""
    return songs_root().parent / "settings.json"
