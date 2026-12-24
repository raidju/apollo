"""The tuner display stays steady through a pluck, a fading note, and a near-miss.

The audio is built here to behave like a real plucked string: it starts sharp and
settles, its overtones fade faster than the note itself, and there is room noise.
"""

import numpy as np

from apollo.pitch import PitchReading, detect
from apollo.tuner import STANDARD_TUNING, Tuner

SAMPLE_RATE = 44100
FRAME_SIZE = 4096
READING_STEP = SAMPLE_RATE // 20  # the screens ask for a reading 20 times a second


def plucked_string(midi: float, seconds: float = 3.0) -> np.ndarray:
    """One pluck: 25 cents sharp at first, settling to `midi` while it fades out."""
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    midi_over_time = midi + 0.25 * np.exp(-t / 0.08)
    freq = 440.0 * 2 ** ((midi_over_time - 69) / 12)
    phase = 2 * np.pi * np.cumsum(freq) / SAMPLE_RATE
    sound = np.zeros_like(t)
    for overtone in range(1, 6):
        sound += np.sin(overtone * phase) / overtone * np.exp(-t * overtone / 0.9)
    noise = np.random.default_rng(1).standard_normal(len(t)) * 0.0015
    return (0.2 * sound + noise).astype(np.float32)


def displays_for(audio: np.ndarray) -> list:
    """Feed audio to the tuner the way the screens do and collect what it shows."""
    tuner = Tuner()
    ends = range(FRAME_SIZE, len(audio), READING_STEP)
    return [tuner.update(detect(audio[end - FRAME_SIZE : end])) for end in ends]


def reading(midi: float, confidence: float = 0.95, rms: float = 0.05) -> PitchReading:
    return PitchReading(
        freq_hz=440.0 * 2 ** ((midi - 69) / 12),
        midi=midi,
        confidence=confidence,
        rms=rms,
    )


def show_steady_note(tuner: Tuner, midi: float, count: int = 20):
    """Hold one note long enough for the display to settle; return what it shows."""
    for _ in range(count):
        display = tuner.update(reading(midi))
    return display


def test_the_strings_are_tuned_to_the_right_notes() -> None:
    # Written out here on purpose, so a typo in the app's own list is caught.
    assert STANDARD_TUNING == [40, 45, 50, 55, 59, 64]
    names = [show_steady_note(Tuner(), midi).note_name for midi in STANDARD_TUNING]
    assert names == ["E2", "A2", "D3", "G3", "B3", "E4"]


def test_every_open_string_is_steady_once_settled() -> None:
    for string, midi in enumerate(STANDARD_TUNING):
        silence = np.zeros(SAMPLE_RATE // 4, dtype=np.float32)
        displays = displays_for(np.concatenate([silence, plucked_string(midi)]))
        first = next(i for i, d in enumerate(displays) if d is not None)
        # from 0.5 s to 1.5 s after it appears
        settled = displays[first + 10 : first + 30]
        assert None not in settled, f"string {string} blinked"
        assert {d.likely_string for d in settled} == {string}
        cents = [d.cents for d in settled]
        assert max(cents) - min(cents) <= 4.0, (
            f"string {string} moved {min(cents)} to {max(cents)}"
        )
        assert all(d.in_tune for d in settled)


def test_new_pluck_does_not_swing_the_needle() -> None:
    tuner = Tuner()
    before = show_steady_note(tuner, 45.0)
    # The first moment of a new pluck: quickly getting louder, and 30 cents sharp.
    during = [tuner.update(reading(45.3, rms=rms)) for rms in (0.1, 0.3, 0.5)]
    assert during == [before] * 3


def test_short_dropout_keeps_the_last_reading() -> None:
    tuner = Tuner()
    before = show_steady_note(tuner, 45.1)
    for _ in range(8):  # 0.4 s
        assert tuner.update(reading(38.0, confidence=0.3)) == before


def test_long_silence_clears_the_display() -> None:
    tuner = Tuner()
    show_steady_note(tuner, 45.0)
    silent = PitchReading(freq_hz=None, midi=0.0, confidence=0.0, rms=0.0)
    for _ in range(15):
        display = tuner.update(silent)
    assert display is None


def test_note_does_not_flip_when_halfway_between_two() -> None:
    tuner = Tuner()
    show_steady_note(tuner, 45.4)
    names = {tuner.update(reading(midi)).note_name for midi in [45.45, 45.55] * 20}
    assert names == {"A2"}


def test_one_wild_reading_does_not_change_the_note() -> None:
    tuner = Tuner()
    show_steady_note(tuner, 45.0)
    display = tuner.update(reading(57.0))
    assert display.note_name == "A2"
    assert abs(display.cents) < 1


def test_a_different_string_shows_up_quickly() -> None:
    tuner = Tuner()
    show_steady_note(tuner, 45.0)
    display = show_steady_note(tuner, 50.1, count=5)  # a quarter second
    assert display.note_name == "D3"
    assert abs(display.cents - 10) < 1


def test_in_tune_light_has_a_wider_way_out_than_way_in() -> None:
    tuner = Tuner()
    assert not show_steady_note(tuner, 45.05).in_tune  # 5 cents off: not in tune yet
    assert show_steady_note(tuner, 45.02).in_tune  # 2 cents off: turns green
    assert show_steady_note(tuner, 45.05).in_tune  # back to 5: stays green
    assert not show_steady_note(tuner, 45.08).in_tune  # 8 cents off: goes out


def test_a_bump_before_the_pluck_does_not_linger() -> None:
    # Touching the strings can sound like a note for a moment. It should be gone
    # by the time the real note is played.
    tuner = Tuner()
    for _ in range(3):
        tuner.update(reading(52.0))
    for _ in range(4):
        display = tuner.update(reading(38.0, confidence=0.3))
    assert display is None
    display = show_steady_note(tuner, 40.0, count=1)
    assert display.note_name == "E2"


def test_a_long_fade_stays_on_screen_while_the_pitch_holds() -> None:
    tuner = Tuner()
    before = show_steady_note(tuner, 45.0)
    # The note gets less clear as it dies away, but it is still the same note.
    for _ in range(30):  # 1.5 s
        assert tuner.update(reading(45.2, confidence=0.6)) == before


def test_a_brief_note_does_not_get_the_long_fade() -> None:
    tuner = Tuner()
    show_steady_note(tuner, 52.0, count=3)
    for _ in range(10):
        display = tuner.update(reading(52.0, confidence=0.6))
    assert display is None
