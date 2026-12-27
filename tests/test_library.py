import pytest

from apollo.library import cover_hue, step_states, summarize, tidy_title


def song(separate="done", transcribe="done", chart="done"):
    return {
        "schema_version": 1,
        "song_id": "abc123",
        "title": "Blackbird",
        "stages": {
            "ingest": "done",
            "separate": separate,
            "transcribe": {"guitar": transcribe},
            "chart": {"guitar": chart},
        },
        "error": None,
    }


def test_ready_song() -> None:
    s = summarize(song())
    assert s["status"] == "ready"
    assert s["percent"] == 100
    assert [step["state"] for step in s["steps"]] == ["done"] * 4


def test_prepping_names_the_current_step() -> None:
    s = summarize(song(separate="running", transcribe="pending", chart="pending"))
    assert s["status"] == "prepping"
    assert s["percent"] == 0
    assert s["status_text"] == "Prepping · 0% · Separating guitar"


def test_failed_step_offers_retry() -> None:
    s = summarize(song(transcribe="failed", chart="pending"))
    assert s["status"] == "failed"
    assert s["status_text"] == "Notes step failed · Retry"


def test_missing_stage_counts_as_pending() -> None:
    data = song()
    del data["stages"]["chart"]
    assert step_states(data) == ["done", "done", "done", "pending"]


def test_cover_colour_is_stable() -> None:
    assert cover_hue("abc123") == cover_hue("abc123")
    assert 0 <= cover_hue("abc123") < 360


@pytest.mark.parametrize(
    ("title", "tidy"),
    [
        ("MedalTVRoblox20261030145216113-trim-1795271477599", "Medal TV Roblox"),
        ("riff_take_20261030", "riff take"),
        (
            "McCartney - Blackbird (2009 remaster)",
            "McCartney - Blackbird (2009 remaster)",
        ),
        ("20261030145216", "20261030145216"),
        ("Sultans-of_Swing", "Sultans-of_Swing"),
    ],
)
def test_long_numbers_leave_the_title(title: str, tidy: str) -> None:
    assert tidy_title(title) == tidy
