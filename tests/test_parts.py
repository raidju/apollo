"""
test_parts.py — splitting a song into parts and pieces, and saving the parts.
"""

import json

import pytest
from hypothesis import given
from hypothesis import strategies as st

from apollo import parts, practice
from apollo.chords import group_strums
from apollo.practice import Section
from apollo.store import SongStore
import itertools

SONG_ID = "a" * 16


def _note(note_id, start_s, end_s):
    return {
        "id": note_id,
        "start_s": start_s,
        "end_s": end_s,
        "midi": 64,
        "string": 5,
        "fret": 0,
        "chord": None,
    }


def _steady_notes(from_s, to_s, first_id=0):
    """A note every half second, each ringing until the next one."""
    count = int((to_s - from_s) * 2)
    return [
        _note(first_id + i, from_s + i / 2, from_s + i / 2 + 0.5) for i in range(count)
    ]


def _new_parts(notes):
    return {"schema_version": 1, "parts": parts.make_parts(notes)}


def _times(part_list):
    return [(part["start_s"], part["end_s"]) for part in part_list]


# Any mix of notes: strums, rests, notes ringing over others, up to 5 minutes.
random_notes = st.lists(
    st.tuples(
        st.floats(min_value=0, max_value=300),
        st.floats(min_value=0.05, max_value=6),
    ),
    min_size=1,
    max_size=150,
).map(lambda times: [_note(i, t, t + length) for i, (t, length) in enumerate(times)])


# ── splitting a song into parts ──────────────────────────────────────────


def test_cuts_at_the_longest_quiet_gap():
    """There is a short gap at 21 s and a longer one at 25 s."""
    notes = _steady_notes(0, 21) + _steady_notes(21.2, 25) + _steady_notes(26, 50)
    assert _times(parts.make_parts(notes))[:2] == [(0, 24.7), (26, 50)]


def test_parts_are_numbered_in_order():
    made = parts.make_parts(_steady_notes(0, 90))
    assert [p["name"] for p in made] == ["Part 1", "Part 2", "Part 3", "Part 4"]
    assert [p["part_id"] for p in made] == [1, 2, 3, 4]


def test_song_without_gaps_is_still_split():
    lengths = [
        end - start for start, end in _times(parts.make_parts(_steady_notes(0, 200)))
    ]
    assert all(20 <= length <= 30 for length in lengths[:-1])
    assert 10 <= lengths[-1] <= 30


def test_ringing_notes_cut_at_the_longest_wait_between_notes():
    """Every note rings into the next, so no gap is silent."""
    notes = [_note(i, float(i), i + 3.0) for i in range(24)]
    notes += [_note(100 + i, 26.0 + i, i + 29.0) for i in range(24)]
    assert _times(parts.make_parts(notes))[1][0] == 26.0


def test_long_rest_is_left_out_of_both_parts():
    notes = _steady_notes(0, 5) + _steady_notes(65, 80)
    assert _times(parts.make_parts(notes)) == [(0, 5), (65, 80)]


def test_short_song_is_one_part():
    assert _times(parts.make_parts(_steady_notes(3, 20))) == [(3, 20)]


def test_no_notes_means_no_parts():
    assert parts.make_parts([]) == []


@given(random_notes)
def test_every_note_is_in_exactly_one_part(notes):
    made = parts.make_parts(notes)
    for note in notes:
        homes = [p for p in made if p["start_s"] <= note["start_s"] < p["end_s"]]
        assert len(homes) == 1
    for before, after in itertools.pairwise(made):
        assert before["end_s"] <= after["start_s"]


@given(random_notes)
def test_parts_start_on_a_strum_and_can_be_selected_again(notes):
    """Dragging over a part gives the same part back, so its scores still match."""
    starts = [strum[0]["start_s"] for strum in group_strums(notes)]
    for start_s, end_s in _times(parts.make_parts(notes)):
        assert start_s in starts
        assert practice.snap_section(notes, start_s, end_s) == Section(start_s, end_s)


# ── pieces, for "back a bit" ─────────────────────────────────────────────


def test_pieces_start_on_notes_two_to_four_seconds_apart():
    notes = _steady_notes(10, 35)
    starts = parts.piece_starts(notes, Section(10, 35))
    assert starts[0] == 10
    assert set(starts) <= {note["start_s"] for note in notes}
    assert all(2 <= b - a <= 4 for a, b in itertools.pairwise(starts))


def test_pieces_stay_inside_the_part():
    starts = parts.piece_starts(_steady_notes(0, 60), Section(20, 30))
    assert min(starts) == 20
    assert max(starts) < 30


def test_back_a_bit_goes_to_the_start_of_this_piece():
    assert parts.back_a_bit([10.0, 13.0, 16.0], 15.5) == 13.0


def test_back_a_bit_just_after_a_piece_starts_goes_one_further():
    """Pressing it twice in a row goes back two pieces."""
    assert parts.back_a_bit([10.0, 13.0, 16.0], 13.4) == 10.0


def test_back_a_bit_stops_at_the_start_of_the_part():
    assert parts.back_a_bit([10.0, 13.0], 10.2) == 10.0
    assert parts.back_a_bit([10.0, 13.0], 8.5) == 10.0  # during the lead-in


# ── renaming, and the player's own parts ─────────────────────────────────


def test_rename_keeps_the_times():
    data = _new_parts(_steady_notes(0, 50))
    first = data["parts"][0]
    section = Section(first["start_s"], first["end_s"])
    renamed = parts.save_part(data, "  Intro ", section)
    assert renamed["parts"][0] == {**first, "name": "Intro"}
    assert renamed["parts"][1:] == data["parts"][1:]
    assert data["parts"][0]["name"] == "Part 1"  # the original is not changed


def test_new_times_add_a_part_in_song_order():
    data = _new_parts(_steady_notes(0, 50))
    added = parts.save_part(data, "Hard bit", Section(5.0, 9.0))
    assert [p["name"] for p in added["parts"]] == ["Part 1", "Hard bit", "Part 2"]
    assert added["parts"][1]["part_id"] == 3
    assert added["parts"][1]["made_by_player"] is True


def test_a_part_needs_a_name():
    data = _new_parts(_steady_notes(0, 50))
    with pytest.raises(ValueError, match="name"):
        parts.save_part(data, "   ", Section(5.0, 9.0))


def test_only_the_players_own_parts_can_be_deleted():
    data = _new_parts(_steady_notes(0, 50))
    added = parts.save_part(data, "Hard bit", Section(5.0, 9.0))
    assert parts.delete_part(added, 3) == data
    with pytest.raises(ValueError, match="own"):
        parts.delete_part(added, 1)
    with pytest.raises(KeyError):
        parts.delete_part(added, 99)


# ── saving ───────────────────────────────────────────────────────────────


def _store_with_chart(folder, notes):
    store = SongStore(folder)
    store.write_chart(SONG_ID, "guitar", {"schema_version": 1, "notes": notes})
    return store


def test_names_are_still_there_after_a_restart(tmp_path):
    store = _store_with_chart(tmp_path, _steady_notes(0, 50))
    data = store.load_parts(SONG_ID, "guitar")
    first = data["parts"][0]
    section = Section(first["start_s"], first["end_s"])
    store.write_parts(SONG_ID, "guitar", parts.save_part(data, "Intro", section))

    reopened = SongStore(tmp_path).load_parts(SONG_ID, "guitar")
    assert [p["name"] for p in reopened["parts"]] == ["Intro", "Part 2"]


def test_parts_do_not_move_when_the_chart_changes(tmp_path):
    """Scores are saved by a part's times, so the times must stay put."""
    store = _store_with_chart(tmp_path, _steady_notes(0, 50))
    before = store.load_parts(SONG_ID, "guitar")
    store.write_chart(
        SONG_ID, "guitar", {"schema_version": 1, "notes": _steady_notes(1, 70)}
    )
    assert store.load_parts(SONG_ID, "guitar") == before


def test_chart_without_notes_saves_nothing(tmp_path):
    """So the parts are made once the song has notes."""
    store = _store_with_chart(tmp_path, [])
    assert store.load_parts(SONG_ID, "guitar")["parts"] == []
    assert not store.parts_path(SONG_ID, "guitar").exists()


def test_parts_file_has_a_schema_version(tmp_path):
    store = _store_with_chart(tmp_path, _steady_notes(0, 50))
    store.load_parts(SONG_ID, "guitar")
    saved = json.loads(store.parts_path(SONG_ID, "guitar").read_text())
    assert saved["schema_version"] == 1
