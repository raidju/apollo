"""
test_chords.py — finding the root of a strum, and making chords easier to play.
"""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from apollo import chords

STANDARD = [40, 45, 50, 55, 59, 64]
DROP_D = [38, 45, 50, 55, 59, 64]

# Chords as (string, fret) pairs, low string first.
OPEN_G = [(0, 3), (1, 2), (2, 0), (3, 0), (4, 0), (5, 3)]
OPEN_C = [(1, 3), (2, 2), (3, 0), (4, 1), (5, 0)]
C_OVER_G = [(0, 3), (1, 3), (2, 2), (3, 0), (4, 1), (5, 0)]
TOP_OF_G = [(3, 0), (4, 0), (5, 3)]  # an upstroke that only catches the high strings
B_DIMINISHED = [(1, 2), (2, 3), (3, 4)]


def _notes(shape, start_s, tuning=STANDARD, first_id=0, length_s=0.4):
    """One strum: each string starts 5 ms after the one before it."""
    return [
        {
            "id": first_id + i,
            "start_s": start_s + 0.005 * i,
            "end_s": start_s + length_s,
            "midi": tuning[string] + fret,
            "string": string,
            "fret": fret,
            "chord": None,
        }
        for i, (string, fret) in enumerate(shape)
    ]


def _chart(notes, tuning=STANDARD):
    return {
        "schema_version": 1,
        "instrument": "guitar",
        "tuning": list(tuning),
        "capo": 0,
        "notes": notes,
    }


def _simplify(shape, mode, tuning=STANDARD):
    chart = _chart(_notes(shape, 1.0, tuning), tuning)
    return chords.simplify_chart(chart, mode)["notes"]


# ── root notes ───────────────────────────────────────────────────────────


def test_root_notes_keeps_one_note_per_strum():
    notes = _simplify(OPEN_G, "roots")
    assert [(n["string"], n["fret"]) for n in notes] == [(0, 3)]
    assert notes[0]["start_s"] == 1.0
    assert notes[0]["chord"] is None


def test_root_is_found_when_another_note_is_lower():
    """C with a G in the bass is still a C chord."""
    notes = _simplify(C_OVER_G, "roots")
    assert [n["midi"] for n in notes] == [48]


def test_partial_strum_keeps_the_chord_it_belongs_to():
    """An upstroke on the high strings of a G chord is still G."""
    down = _notes(OPEN_G, 1.0)
    up = _notes(TOP_OF_G, 1.5, first_id=6)
    notes = chords.simplify_chart(_chart(down + up), "roots")["notes"]
    assert [n["midi"] for n in notes] == [43, 43]
    assert notes[1]["id"] in (6, 7, 8)


def test_an_old_chord_is_forgotten():
    down = _notes(OPEN_G, 1.0)
    much_later = _notes([(3, 0), (5, 3)], 9.0, first_id=6)
    notes = chords.simplify_chart(_chart(down + much_later), "roots")["notes"]
    assert [n["midi"] for n in notes] == [43, 55]


# ── power chords ─────────────────────────────────────────────────────────


def test_power_chord_is_root_and_fifth_on_neighboring_strings():
    notes = _simplify(OPEN_G, "power")
    assert [(n["string"], n["fret"]) for n in notes] == [(0, 3), (1, 5)]
    assert notes[0]["chord"] is not None
    assert notes[0]["chord"] == notes[1]["chord"]
    assert notes[0]["start_s"] == notes[1]["start_s"]
    assert len({n["id"] for n in notes}) == 2


def test_power_chord_in_drop_d_is_one_finger():
    notes = _simplify([(0, 3), (1, 3), (2, 3)], "power", DROP_D)
    assert [(n["string"], n["fret"]) for n in notes] == [(0, 3), (1, 3)]


def test_diminished_chord_becomes_its_root():
    """It has no normal fifth, so a power chord would clash with the song."""
    notes = _simplify(B_DIMINISHED, "power")
    assert [n["midi"] for n in notes] == [47]


# ── both settings ────────────────────────────────────────────────────────


@pytest.mark.parametrize("mode", ["roots", "power"])
def test_single_notes_are_left_alone(mode):
    melody = [note for i in range(4) for note in _notes([(5, i)], 1.0 + i, first_id=i)]
    assert chords.simplify_chart(_chart(melody), mode)["notes"] == melody


def test_as_played_keeps_every_note():
    chart = _chart(_notes(OPEN_C, 1.0))
    assert chords.simplify_chart(chart, "as_played")["notes"] == chart["notes"]


@pytest.mark.parametrize("mode", chords.CHORD_MODES)
def test_chart_says_which_setting_made_it(mode):
    """A 95% on root notes isn't the same as a 95% on the full chords."""
    assert chords.simplify_chart(_chart([]), mode)["chord_mode"] == mode


def test_the_song_chart_is_not_changed():
    chart = _chart(_notes(OPEN_C, 1.0) + _notes([(1, 0)], 1.2, first_id=5))
    before = [dict(note) for note in chart["notes"]]
    chords.simplify_chart(chart, "power")
    assert chart["notes"] == before


def test_unknown_setting_is_refused():
    with pytest.raises(ValueError, match="Chord setting"):
        chords.simplify_chart(_chart([]), "easy")


def test_a_very_fast_run_is_not_one_long_strum():
    """Notes 30 ms apart for half a second can't all be one strum."""
    run = [_notes([(0, i)], 1.0 + 0.03 * i, first_id=i)[0] for i in range(16)]
    assert len(chords.group_strums(run)) > 1


_random_notes = st.lists(
    st.tuples(
        st.integers(0, 5),  # string
        st.integers(0, 24),  # fret
        st.integers(0, 400),  # start, in hundredths of a second
        st.integers(5, 200),  # length, in hundredths of a second
    ),
    max_size=40,
)


@settings(max_examples=150, deadline=None)
@given(_random_notes, st.sampled_from(["roots", "power"]))
def test_simpler_charts_keep_the_chart_guarantees(raw, mode):
    """The five guarantees in docs/ARCHITECTURE.md hold for any chart."""
    notes = [
        {
            "id": i,
            "start_s": start / 100,
            "end_s": (start + length) / 100,
            "midi": STANDARD[string] + fret,
            "string": string,
            "fret": fret,
            "chord": None,
        }
        for i, (string, fret, start, length) in enumerate(raw)
    ]
    simpler = chords.simplify_chart(_chart(notes), mode)["notes"]

    assert len({n["id"] for n in simpler}) == len(simpler) <= len(notes)
    starts = [n["start_s"] for n in simpler]
    assert starts == sorted(starts)
    string_free_at = [0.0] * 6
    for note in simpler:
        assert note["end_s"] > note["start_s"]
        assert STANDARD[note["string"]] + note["fret"] == note["midi"]
        assert 0 <= note["fret"] <= 24
        assert note["start_s"] >= string_free_at[note["string"]]
        string_free_at[note["string"]] = note["end_s"]
