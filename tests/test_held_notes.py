"""A held note must come out as one note, and real repeats must stay apart."""

import numpy as np
import pytest

from apollo.benchmark.instruments import SAMPLE_RATE, distort, plucked_string
from apollo.held_notes import join_held_notes


def _picks(
    times_s: list[float], midi: int, ring_s: float, length_s: float = 2.0
) -> np.ndarray:
    """A distorted low string picked at each time, ringing for ring_s."""
    rng = np.random.default_rng(1)
    track = np.zeros(int(length_s * SAMPLE_RATE))
    for time_s in times_s:
        sound = plucked_string(midi, ring_s, rng)
        start = int(time_s * SAMPLE_RATE)
        end = min(start + len(sound), len(track))
        track[start:end] += sound[: end - start]
    return distort(track, 18)


def _note(start_s: float, end_s: float, midi: int = 40, amplitude: float = 0.6) -> dict:
    return {"start_s": start_s, "end_s": end_s, "midi": midi, "amplitude": amplitude}


def test_held_note_heard_in_pieces_becomes_one_note():
    audio = _picks([0.2], 40, ring_s=1.5)
    pieces = [_note(0.2, 0.6), _note(0.6, 1.0, amplitude=0.7), _note(1.02, 1.6)]
    assert join_held_notes(pieces, audio, SAMPLE_RATE) == [
        _note(0.2, 1.6, amplitude=0.7)
    ]


def test_note_picked_again_stays_separate():
    times = [0.2, 0.6, 1.0]
    audio = _picks(times, 40, ring_s=0.4)
    repeats = [_note(time, time + 0.4) for time in times]
    assert join_held_notes(repeats, audio, SAMPLE_RATE) == repeats


def test_fast_picked_lead_stays_separate():
    times = [0.2 + 0.1 * i for i in range(8)]
    audio = _picks(times, 69, ring_s=0.1)
    repeats = [_note(time, time + 0.1, midi=69) for time in times]
    assert join_held_notes(repeats, audio, SAMPLE_RATE) == repeats


def test_same_answer_when_the_song_is_quieter():
    audio = _picks([0.2, 1.0], 40, ring_s=0.8)
    events = [_note(0.2, 0.6), _note(0.6, 1.0), _note(1.0, 1.7)]
    expected = [_note(0.2, 1.0), _note(1.0, 1.7)]
    assert join_held_notes(events, audio, SAMPLE_RATE) == expected
    assert join_held_notes(events, 0.05 * audio, SAMPLE_RATE) == expected


def test_different_pitches_and_far_apart_notes_are_never_joined():
    audio = _picks([0.2], 40, ring_s=1.5)
    events = [_note(0.2, 0.6), _note(0.6, 1.0, midi=47), _note(1.2, 1.5)]
    assert join_held_notes(events, audio, SAMPLE_RATE) == events


@pytest.mark.parametrize("audio", [np.zeros(0), np.zeros(100), np.zeros(SAMPLE_RATE)])
def test_empty_or_silent_audio_does_not_crash(audio):
    assert join_held_notes([], audio, SAMPLE_RATE) == []
    assert (
        len(join_held_notes([_note(0.0, 0.5), _note(3.0, 4.0)], audio, SAMPLE_RATE))
        == 2
    )


def test_input_notes_are_not_changed():
    audio = _picks([0.2], 40, ring_s=1.5)
    pieces = [_note(0.2, 0.6), _note(0.6, 1.0)]
    join_held_notes(pieces, audio, SAMPLE_RATE)
    assert pieces == [_note(0.2, 0.6), _note(0.6, 1.0)]
