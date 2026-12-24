"""Tests for L4 note-start finding, using hand-made pitch readings."""

from apollo.onsets import REPLUCK_HEARD_LATER_S, PlayedEvent, find_onsets
from apollo.pitch import PitchReading

STEP_S = 0.012  # about one reading every 12 ms, like the real stream


def note(midi: float, rms: float = 0.1, confidence: float = 0.95) -> PitchReading:
    freq_hz = 440.0 * 2 ** ((midi - 69) / 12)
    return PitchReading(freq_hz=freq_hz, midi=midi, confidence=confidence, rms=rms)


def silence() -> PitchReading:
    return PitchReading(freq_hz=None, midi=0.0, confidence=0.0, rms=0.0)


def timed(
    readings: list[PitchReading], start_s: float = 0.0
) -> list[tuple[float, PitchReading]]:
    return [(start_s + i * STEP_S, r) for i, r in enumerate(readings)]


def test_held_note_counts_once() -> None:
    readings = [silence()] * 5 + [note(64.1)] * 60
    events = find_onsets(timed(readings))
    assert len(events) == 1
    assert events[0].midi == 64
    assert abs(events[0].song_time_s - 5 * STEP_S) < 1e-9


def test_two_plucks_with_a_gap_count_twice() -> None:
    readings = [note(40)] * 20 + [silence()] * 5 + [note(40)] * 20
    events = find_onsets(timed(readings))
    assert [e.midi for e in events] == [40, 40]


def test_repluck_without_silence_counts_twice() -> None:
    # The note dies down, then gets suddenly louder: the string was hit again.
    fading = [note(45, rms=0.2 * 0.9**i) for i in range(30)]
    replucked = [note(45, rms=0.25)] * 10
    events = find_onsets(timed(fading + replucked))
    assert len(events) == 2
    plucked_at_s = 30 * STEP_S + REPLUCK_HEARD_LATER_S
    assert abs(events[1].song_time_s - plucked_at_s) < 1e-9


def test_note_change_counts_as_new_note() -> None:
    readings = [note(52)] * 20 + [note(55)] * 20
    events = find_onsets(timed(readings))
    assert [e.midi for e in events] == [52, 55]
    assert abs(events[1].song_time_s - 20 * STEP_S) < 1e-9


def test_one_stray_reading_is_ignored() -> None:
    readings = [note(50)] * 20 + [note(62)] + [note(50)] * 20
    events = find_onsets(timed(readings))
    assert [e.midi for e in events] == [50]


def test_pluck_settling_onto_its_pitch_is_one_note() -> None:
    # A pluck can read a note off for its first moment, then settle.
    readings = [silence()] * 3 + [note(51)] * 3 + [note(52)] * 30
    events = find_onsets(timed(readings))
    assert len(events) == 1


def test_pluck_that_settles_late_is_corrected_to_its_real_pitch() -> None:
    # The attack reads an octave high long enough to be believed, then settles.
    readings = [silence()] * 3 + [note(64)] * 4 + [note(52)] * 30
    events = find_onsets(timed(readings))
    assert [e.midi for e in events] == [52]


def test_quiet_or_unclear_readings_are_not_notes() -> None:
    readings = (
        [note(60, rms=0.001)] * 20 + [note(60, confidence=0.2)] * 20 + [silence()] * 20
    )
    assert find_onsets(timed(readings)) == []


def test_event_shape_matches_fixture() -> None:
    event = find_onsets(timed([note(64)] * 10))[0]
    assert isinstance(event, PlayedEvent)
    assert set(vars(event)) == {"song_time_s", "midi", "confidence", "maybe"}
    assert isinstance(event.midi, int)
