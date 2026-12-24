"""A packaged app finds its songs and the project's Python wherever it is started from."""

import pathlib
import sys

from apollo import jobs, paths


def pretend_packaged(monkeypatch, exe: pathlib.Path) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))


def make_project(root: pathlib.Path) -> pathlib.Path:
    (root / "src" / "apollo").mkdir(parents=True)
    (root / "pyproject.toml").touch()
    python = root / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.touch()
    return python


def test_from_source_uses_the_current_folder() -> None:
    assert paths.songs_root() == pathlib.Path("songs")


def test_packaged_inside_the_project(tmp_path, monkeypatch) -> None:
    python = make_project(tmp_path)
    mac_app = (
        tmp_path
        / "launch"
        / "ApolloPreview.app"
        / "Contents"
        / "MacOS"
        / "ApolloPreview"
    )
    pretend_packaged(monkeypatch, mac_app)
    assert paths.songs_root() == tmp_path.resolve() / "songs"
    assert jobs._find_ml_python() == str(
        tmp_path.resolve() / python.relative_to(tmp_path)
    )


def test_packaged_and_moved_out_of_the_project(tmp_path, monkeypatch) -> None:
    pretend_packaged(monkeypatch, tmp_path / "Desktop" / "ApolloPreview.exe")
    assert paths.songs_root() == paths.user_data_dir() / "songs"
    assert jobs._find_ml_python() is None


def test_settings_are_kept_next_to_the_songs(monkeypatch, tmp_path) -> None:
    assert paths.settings_file() == pathlib.Path("settings.json")
    monkeypatch.setattr(paths, "songs_root", lambda: tmp_path / "songs")
    assert paths.settings_file() == tmp_path / "settings.json"
