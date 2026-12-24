"""
test_practice.py — choosing a section, moving between song time and clip time,
and saving lessons. No audio in here.
"""

import pytest

from apollo import practice
from apollo.practice import PracticeClock, Section


def _note(note_id, start_s, end_s, midi=64):
    return {
        "id": note_id,
        "start_s": start_s,
        "end_s": end_s,
        "midi": midi,
        "string": 5,
        "fret": 0,
        "chord": None,
    }


# Four notes a second apart, each half a second long.
NOTES = [_note(i, float(i + 1), i + 1.5) for i in range(4)]
NO_LESSONS = {"schema_version": 1, "lessons": []}
CHART = {
    "schema_version": 1,
    "instrument": "guitar",
    "tuning": [40, 45, 50, 55, 59, 64],
    "capo": 0,
    "notes": NOTES,
}


# ── choosing a section ───────────────────────────────────────────────────


def test_section_edges_move_to_whole_notes():
    """A rough drag from 2.1 s to 3.2 s means notes 2 and 3, uncut."""
    assert practice.snap_section(NOTES, 2.1, 3.2) == Section(2.0, 3.5)


def test_dragging_right_to_left_gives_the_same_section():
    assert practice.snap_section(NOTES, 3.2, 2.1) == Section(2.0, 3.5)


def test_tiny_drag_still_holds_one_note():
    assert practice.snap_section(NOTES, 2.9, 2.91) == Section(3.0, 3.5)


def test_section_never_splits_a_strum():
    """Strings of one strum start a few ms apart. All of them stay in."""
    strum = [_note(0, 1.00, 2.0), _note(1, 1.02, 2.0), _note(2, 1.04, 2.0)]
    after = [_note(3, 3.0, 3.5)]
    assert practice.snap_section(strum + after, 1.03, 1.035) == Section(1.0, 2.0)


def test_section_stops_before_the_next_note_when_a_note_rings_on():
    ringing = [_note(0, 1.0, 5.0), _note(1, 2.0, 2.5)]
    assert practice.snap_section(ringing, 1.0, 1.5) == Section(1.0, 2.0)


def test_section_needs_notes():
    with pytest.raises(ValueError, match="no notes"):
        practice.snap_section([], 0.0, 1.0)


# ── song time and clip time ──────────────────────────────────────────────


def test_first_note_comes_right_after_the_lead_in():
    clock = PracticeClock(section_start_s=30.0, speed_pct=50)
    assert clock.to_clip_time(30.0) == pytest.approx(practice.LEAD_IN_S)


def test_half_speed_doubles_the_gap_between_notes():
    clock = PracticeClock(section_start_s=30.0, speed_pct=50)
    gap = clock.to_clip_time(31.0) - clock.to_clip_time(30.0)
    assert gap == pytest.approx(2.0)


@pytest.mark.parametrize("speed_pct", practice.SPEEDS_PCT)
def test_clip_time_converts_back_to_song_time(speed_pct):
    clock = PracticeClock(section_start_s=12.5, speed_pct=speed_pct)
    assert clock.to_song_time(clock.to_clip_time(17.3)) == pytest.approx(17.3)


def test_speed_not_on_the_list_is_refused():
    with pytest.raises(ValueError, match="Speed"):
        PracticeClock(section_start_s=0.0, speed_pct=0)


def test_practice_chart_keeps_only_the_section_and_the_note_ids():
    section = Section(2.0, 3.5)
    clock = PracticeClock(section.start_s, 50)
    moved = practice.practice_chart(CHART, section, clock)

    assert [n["id"] for n in moved["notes"]] == [1, 2]
    assert [n["start_s"] for n in moved["notes"]] == pytest.approx([2.0, 4.0])
    assert [n["end_s"] for n in moved["notes"]] == pytest.approx([3.0, 5.0])
    assert moved["tuning"] == CHART["tuning"]
    assert CHART["notes"][1]["start_s"] == 2.0  # the song's own chart is untouched


def test_slowed_strum_is_still_one_strum():
    """At 50%, strings 40 ms apart would spread to 80 ms and look like two notes."""
    strum = [_note(0, 1.00, 2.0, 40), _note(1, 1.04, 2.0, 47)]
    chart = {**CHART, "notes": strum + [_note(2, 3.0, 3.5)]}
    section = Section(1.0, 3.5)
    moved = practice.practice_chart(chart, section, PracticeClock(1.0, 50))["notes"]

    assert moved[0]["chord"] is not None
    assert moved[0]["chord"] == moved[1]["chord"]
    assert moved[0]["start_s"] == moved[1]["start_s"] == practice.LEAD_IN_S
    assert moved[2]["chord"] is None


# ── lessons ──────────────────────────────────────────────────────────────


def _one_lesson():
    return practice.add_lesson(
        NO_LESSONS,
        name="  Intro riff ",
        target="guitar",
        section=Section(2.0, 3.5),
        speed_pct=70,
        created_at="2026-12-22T16:00:00",
    )


def test_lesson_keeps_its_name_section_and_speed():
    lesson = _one_lesson()["lessons"][0]
    assert lesson["name"] == "Intro riff"
    assert (lesson["start_s"], lesson["end_s"], lesson["speed_pct"]) == (2.0, 3.5, 70)


def test_lesson_remembers_its_chord_setting():
    data = practice.add_lesson(
        NO_LESSONS, "Verse", "guitar", Section(2.0, 3.5), 70, "now", chord_mode="power"
    )
    assert data["lessons"][0]["chord_mode"] == "power"
    assert _one_lesson()["lessons"][0]["chord_mode"] == "as_played"


def test_lesson_refuses_an_unknown_chord_setting():
    with pytest.raises(ValueError, match="Chord setting"):
        practice.add_lesson(
            NO_LESSONS, "Verse", "guitar", Section(2.0, 3.5), 70, "now", chord_mode="x"
        )


def test_lesson_needs_a_name():
    with pytest.raises(ValueError, match="name"):
        practice.add_lesson(NO_LESSONS, "  ", "guitar", Section(2.0, 3.5), 70, "now")


def test_deleted_lesson_id_is_not_mixed_up_with_another():
    data = _one_lesson()
    data = practice.add_lesson(data, "Solo", "guitar", Section(1.0, 1.5), 50, "now")
    data = practice.delete_lesson(data, 1)
    assert [lesson["name"] for lesson in data["lessons"]] == ["Solo"]
    assert data["lessons"][0]["lesson_id"] == 2


def test_unknown_lesson_is_refused():
    with pytest.raises(KeyError):
        practice.delete_lesson(NO_LESSONS, 9)


# ── a saved section, after the song was prepped again ────────────────────


def _moved(notes, by_s):
    """The same notes as a second prep would find them: a tiny bit off."""
    return [
        {**note, "start_s": note["start_s"] + by_s, "end_s": note["end_s"] + by_s}
        for note in notes
    ]


@pytest.mark.parametrize("by_s", [-0.024, -0.012, 0.0, 0.012, 0.024])
def test_a_saved_section_keeps_its_notes_when_they_move_a_little(by_s) -> None:
    notes = [_note(i, 1 + i * 0.5, 1.5 + i * 0.5) for i in range(8)]
    saved = practice.snap_section(notes, 2.0, 3.4)
    section = practice.fit_section(_moved(notes, by_s), saved)
    chart = {"notes": _moved(notes, by_s)}
    clock = practice.PracticeClock(section.start_s, 50)
    clip = practice.practice_chart(chart, section, clock)
    assert [note["id"] for note in clip["notes"]] == [2, 3, 4]


def test_a_section_that_still_fits_is_left_alone() -> None:
    # The last note is very short, and ends with the section.
    notes = [_note(0, 1.0, 1.5), _note(1, 1.5, 1.52), _note(2, 4.0, 4.5)]
    for section in (Section(1.0, 1.52), Section(0.0, 10.0), Section(2.0, 3.0)):
        assert practice.fit_section(notes, section) == section
    assert practice.fit_section([], Section(1.0, 2.0)) == Section(1.0, 2.0)
