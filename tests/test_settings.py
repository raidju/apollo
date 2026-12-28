"""Tests for the saved latency setting."""

import json

import pytest

from apollo.settings import Settings, load_settings, save_settings


def test_saved_latency_comes_back(tmp_path) -> None:
    path = tmp_path / "settings.json"
    save_settings(Settings(latency_ms=42.0), path)
    assert load_settings(path).latency_ms == 42.0
    assert json.loads(path.read_text())["schema_version"] == 1
    assert list(tmp_path.iterdir()) == [path]  # no temp file left behind


def test_no_file_yet_gives_zero(tmp_path) -> None:
    assert load_settings(tmp_path / "settings.json").latency_ms == 0.0


@pytest.mark.parametrize(
    "text",
    [
        "",
        "{half a fi",
        "[]",
        '{"schema_version": 1}',
        '{"schema_version": 9, "latency_ms": 5}',
    ],
)
def test_damaged_file_gives_zero_instead_of_crashing(tmp_path, text: str) -> None:
    path = tmp_path / "settings.json"
    path.write_text(text)
    assert load_settings(path).latency_ms == 0.0


def test_silly_values_are_limited(tmp_path) -> None:
    path = tmp_path / "settings.json"
    save_settings(Settings(latency_ms=99999), path)
    assert load_settings(path).latency_ms == 500.0
    save_settings(Settings(latency_ms=-99999), path)
    assert load_settings(path).latency_ms == -500.0


def test_the_offer_to_slow_down_is_remembered(tmp_path) -> None:
    path = tmp_path / "settings.json"
    # saved by an older Apollo
    path.write_text('{"schema_version": 1, "latency_ms": 5}')
    assert not load_settings(path).slow_down_offered
    save_settings(Settings(slow_down_offered=True), path)
    assert load_settings(path).slow_down_offered


def test_the_launch_is_remembered(tmp_path) -> None:
    path = tmp_path / "settings.json"
    # saved by an older Apollo
    path.write_text('{"schema_version": 1, "latency_ms": 5}')
    assert load_settings(path).launch == "rows"
    assert not load_settings(path).launch_turns
    save_settings(Settings(launch="roll", launch_turns=True), path)
    assert load_settings(path) == Settings(launch="roll", launch_turns=True)


def test_the_home_menu_is_remembered(tmp_path) -> None:
    path = tmp_path / "settings.json"
    # saved while the big songs were what everyone started with
    path.write_text('{"schema_version": 1, "latency_ms": 5, "songs_on_side": false}')
    assert not load_settings(path).big_songs
    save_settings(Settings(big_songs=True), path)
    assert load_settings(path).big_songs


def test_an_unknown_launch_becomes_the_first_one(tmp_path) -> None:
    path = tmp_path / "settings.json"
    path.write_text('{"schema_version": 1, "latency_ms": 5, "launch": ["rows", 1]}')
    assert load_settings(path) == Settings(latency_ms=5, launch="rows")
