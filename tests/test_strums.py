"""Tests for hearing several notes at once, on built plucked-string sounds."""

import numpy as np
import pytest
from test_playalong import pluck

from apollo.audio_io import FRAME_SIZE, FrameSplitter
from apollo.onsets import PlayedEvent
from apollo.strums import StrumListener

SAMPLE_RATE = 44100
E_MAJOR = [40, 47, 52, 56, 59, 64]
A_MINOR = [45, 52, 57, 60, 64]
POWER_CHORD = [43, 50]


def strum(midis: list[int], length_s: float = 0.6) -> np.ndarray:
    """Several strings plucked 8 ms apart."""
    rng = np.random.default_rng(1)
    sound = np.zeros(int((length_s + 0.1) * SAMPLE_RATE))
    for i, midi in enumerate(midis):
        note = pluck(midi, length_s, rng)
        first = int(i * 0.008 * SAMPLE_RATE)
        sound[first : first + len(note)] += note
    fade = int(0.1 * SAMPLE_RATE)
    sound[-2 * fade :] *= np.concatenate([np.linspace(1, 0, fade), np.zeros(fade)])
    return sound


def at(sounds: list[tuple[float, np.ndarray]], length_s: float) -> np.ndarray:
    """Put sounds at the given times, over a little hiss."""
    audio = np.random.default_rng(2).normal(0, 0.001, int(length_s * SAMPLE_RATE))
    for start_s, sound in sounds:
        first = int(start_s * SAMPLE_RATE)
        audio[first : first + len(sound)] += sound
    return audio


def hear(audio: np.ndarray) -> list[PlayedEvent]:
    listener = StrumListener(SAMPLE_RATE, FRAME_SIZE)
    events = []
    for first, frame in FrameSplitter().add(audio.astype(np.float32)):
        events += listener.update(first / SAMPLE_RATE, frame)
    return events


@pytest.mark.parametrize("chord", [E_MAJOR, A_MINOR, POWER_CHORD, [64]])
def test_notes_of_a_strum_are_heard_at_the_right_time(chord: list[int]) -> None:
    events = hear(at([(0.5, strum(chord))], 1.5))
    assert events
    assert {event.midi for event in events} <= set(chord)
    assert all(abs(event.song_time_s - 0.5) < 0.05 for event in events)


@pytest.mark.parametrize("chord", [E_MAJOR, A_MINOR, POWER_CHORD, [64]])
def test_maybe_lists_the_chord_and_not_one_a_fret_away(chord: list[int]) -> None:
    maybe = set(hear(at([(0.5, strum(chord))], 1.5))[0].maybe)
    assert len(maybe & set(chord)) >= len(chord) / 2
    assert len(maybe & {midi + 1 for midi in chord}) < len(chord) / 2


def test_a_new_strum_is_heard_while_the_last_one_rings() -> None:
    events = hear(at([(0.5, strum(E_MAJOR, 1.5)), (1.0, strum(A_MINOR, 1.0))], 2.5))
    times = sorted({event.song_time_s for event in events})
    assert times == pytest.approx([0.5, 1.0], abs=0.05)
    second = {event.midi for event in events if event.song_time_s > 0.75}
    assert second & set(A_MINOR)


def test_a_quiet_microphone_hears_the_same_strum() -> None:
    audio = at([(0.5, strum(E_MAJOR))], 1.5)
    assert {e.midi for e in hear(audio * 0.05)} == {e.midi for e in hear(audio)}


def test_silence_and_hiss_are_not_strums() -> None:
    assert hear(np.zeros(SAMPLE_RATE * 2)) == []
    assert hear(np.random.default_rng(0).normal(0, 0.001, SAMPLE_RATE * 5)) == []
