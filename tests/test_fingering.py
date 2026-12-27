"""Every note gets a string and fret that a hand can really play."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from apollo.fingering import place_notes
from apollo.tuning import STANDARD

# Shapes every guitar book uses, low E first. "x" is a string that isn't played.
OPEN_CHORDS = {
    "G": "320003",
    "D": "xx0232",
    "C": "x32010",
    "Am": "x02210",
    "Em": "022000",
    "E": "022100",
}


def _shape(frets: str) -> list[tuple[int, int]]:
    return [(string, int(fret)) for string, fret in enumerate(frets) if fret != "x"]


def _notes(pitches: list[int], step_s: float = 0.0, start_s: float = 0.0) -> list[dict]:
    return [
        {
            "midi": midi,
            "start_s": start_s + i * step_s,
            "end_s": start_s + i * step_s + 0.4,
        }
        for i, midi in enumerate(pitches)
    ]


def _places(placed: list[dict]) -> list[tuple[int, int]]:
    return [(note["string"], note["fret"]) for note in placed]


@pytest.mark.parametrize("name", OPEN_CHORDS)
def test_open_chords_use_the_shape_players_know(name):
    shape = _shape(OPEN_CHORDS[name])
    placed = place_notes(_notes([STANDARD[s] + f for s, f in shape]), STANDARD)
    assert _places(placed) == shape


def test_the_hand_looks_ahead():
    """A run up from low on the neck starts where the hand can also reach its end."""
    run = [57, 59, 60, 62, 64, 65, 67, 69]
    frets = [
        fret
        for _string, fret in _places(place_notes(_notes(run, 0.5), STANDARD))
        if fret
    ]
    assert max(frets) - min(frets) <= 4


def test_a_note_ends_when_its_string_is_played_again():
    first, second = place_notes(
        [
            {"midi": 40, "start_s": 0.0, "end_s": 3.0},
            {"midi": 42, "start_s": 1.0, "end_s": 2.0},
        ],
        STANDARD,
    )
    assert first["string"] == second["string"] == 0
    assert first["end_s"] == 1.0


def test_notes_ringing_together_get_their_own_strings():
    """An Em picked one string at a time, with every note left to ring."""
    shape = _shape(OPEN_CHORDS["Em"])
    notes = _notes([STANDARD[s] + f for s, f in shape], 0.2)
    placed = place_notes([{**note, "end_s": 3.0} for note in notes], STANDARD)
    assert _places(placed) == shape
    assert all(note["end_s"] == 3.0 for note in placed)


def test_a_chord_too_wide_for_a_hand_loses_only_what_it_must():
    placed = place_notes(
        _notes([41, 42, 57]), STANDARD
    )  # 41 and 42 both need the low string
    assert len(placed) == 2


def test_other_fields_are_kept_and_the_input_is_not_changed():
    notes = [{"midi": 45, "start_s": 0.0, "end_s": 1.0, "amplitude": 0.7}]
    assert place_notes(notes, STANDARD)[0]["amplitude"] == 0.7
    assert "string" not in notes[0]


def test_no_notes():
    assert place_notes([], STANDARD) == []


notes_of_any_kind = st.lists(
    st.tuples(st.integers(30, 95), st.integers(0, 60), st.integers(1, 40)), max_size=40
)


@settings(max_examples=150, deadline=None)
@given(notes_of_any_kind)
def test_any_notes_come_out_playable(raw):
    notes = sorted(
        (
            {"midi": m, "start_s": s / 50, "end_s": (s + length) / 50}
            for m, s, length in raw
        ),
        key=lambda note: note["start_s"],
    )
    placed = place_notes(notes, STANDARD)

    strings: dict[int, float] = {}
    for note in placed:
        assert STANDARD[note["string"]] + note["fret"] == note["midi"]
        assert 0 <= note["fret"] <= 24
        assert note["end_s"] > note["start_s"]
        assert note["start_s"] >= strings.get(note["string"], 0.0)
        strings[note["string"]] = note["end_s"]
    for note in placed:
        together = [
            n["fret"] for n in placed if n["start_s"] == note["start_s"] and n["fret"]
        ]
        assert not together or max(together) - min(together) <= 4
