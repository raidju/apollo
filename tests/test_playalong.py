"""End-to-end: a recording file goes in, a score comes out.

The recordings are made here in the test: each note is a plucked-string
sound (a fading note with overtones and a short noisy attack), so the whole
path (frames -> pitch -> note starts -> score) runs on real audio.
"""

import json

import numpy as np
import pytest
import soundfile

from apollo.__main__ import main as cli_main
from apollo.playalong import played_notes_from_file, score_recording

SAMPLE_RATE = 44100

# A short riff: open strings, then a few fretted notes, with repeated notes.
RIFF = [40, 45, 50, 55, 59, 64, 64, 64, 52, 47, 43, 60, 60]
NOTE_GAP_S = 0.4
FIRST_NOTE_S = 0.5


def pluck(midi: int, length_s: float, rng: np.random.Generator) -> np.ndarray:
    """One plucked-string note."""
    freq_hz = 440.0 * 2 ** ((midi - 69) / 12)
    t = np.arange(int(length_s * SAMPLE_RATE)) / SAMPLE_RATE
    sound = np.zeros_like(t)
    for harmonic, loudness in [(1, 1.0), (2, 0.5), (3, 0.3), (4, 0.2), (5, 0.1)]:
        sound += (
            loudness
            * np.sin(2 * np.pi * freq_hz * harmonic * t)
            * np.exp(-t * (2 + harmonic))
        )
    attack = 200
    sound[:attack] += rng.normal(0, 0.3, attack) * np.linspace(1, 0, attack)
    return 0.3 * sound


def make_chart(midis: list[int]) -> dict:
    notes = []
    for i, midi in enumerate(midis):
        start_s = FIRST_NOTE_S + i * NOTE_GAP_S
        notes.append(
            {
                "id": i,
                "start_s": start_s,
                "end_s": start_s + 0.35,
                "midi": midi,
                "string": 0,
                "fret": 0,
                "chord": None,
            }
        )
    return {
        "schema_version": 1,
        "instrument": "guitar",
        "tuning": [40, 45, 50, 55, 59, 64],
        "capo": 0,
        "notes": notes,
    }


def make_recording(path, played: list[tuple[float, int]]) -> None:
    """Write a WAV of the given (start_s, midi) notes, with a little background hiss."""
    rng = np.random.default_rng(7)
    length_s = max(start for start, _ in played) + 1.0
    audio = rng.normal(0, 0.002, int(length_s * SAMPLE_RATE))
    for start_s, midi in played:
        sound = pluck(midi, 0.35, rng)
        first = int(start_s * SAMPLE_RATE)
        audio[first : first + len(sound)] += sound
    soundfile.write(str(path), audio.astype(np.float32), SAMPLE_RATE)


@pytest.fixture
def chart_file(tmp_path):
    path = tmp_path / "chart.json"
    path.write_text(json.dumps(make_chart(RIFF)))
    return path


def chart_times() -> list[tuple[float, int]]:
    return [(FIRST_NOTE_S + i * NOTE_GAP_S, midi) for i, midi in enumerate(RIFF)]


@pytest.mark.parametrize("late_ms", [0, 3, 6, 9])
def test_replucked_note_is_not_timed_early(tmp_path, late_ms):
    """Plucking a note that is still ringing, right on the beat, scores as on the beat.

    Readings are 12 ms apart, so the four offsets try a pluck between them.
    """
    second_s = 1.0 + late_ms / 1000
    rng = np.random.default_rng(3)
    audio = rng.normal(0, 0.0005, int(1.5 * SAMPLE_RATE))
    for start_s, length_s in [(0.3, second_s - 0.3), (second_s, 0.35)]:
        sound = pluck(57, length_s, rng)
        first = int(start_s * SAMPLE_RATE)
        audio[first : first + len(sound)] += sound
    path = tmp_path / "repluck.wav"
    soundfile.write(str(path), audio.astype(np.float32), SAMPLE_RATE)

    # Each pluck can be reported twice, by the two ways of listening.
    played = played_notes_from_file(path)
    assert {note.midi for note in played} == {57}
    second_pluck = [note.song_time_s for note in played if note.song_time_s > 0.6]
    assert second_pluck
    assert all(abs(time_s - second_s) < 0.025 for time_s in second_pluck)


def test_playing_the_chart_exactly_scores_full_marks(tmp_path, chart_file) -> None:
    recording = tmp_path / "take.wav"
    make_recording(recording, chart_times())
    score = score_recording(chart_file, recording)
    assert score.hit_pct == 100.0
    assert score.perfect_pct == 100.0
    assert score.mean_abs_timing_ms < 20
    assert score.extra_notes == 0


def test_playing_late_is_caught_and_latency_setting_fixes_it(
    tmp_path, chart_file
) -> None:
    recording = tmp_path / "late.wav"
    make_recording(recording, [(start + 0.08, midi) for start, midi in chart_times()])

    late = score_recording(chart_file, recording)
    assert late.perfect_pct < 50
    assert all(r.timing_error_ms > 0 for r in late.results)

    corrected = score_recording(chart_file, recording, latency_s=0.08)
    assert corrected.perfect_pct == 100.0


def test_missed_and_wrong_notes(tmp_path, chart_file) -> None:
    played = chart_times()
    played[2] = (played[2][0], played[2][1] + 2)  # wrong note
    del played[5]  # skipped note
    recording = tmp_path / "mistakes.wav"
    make_recording(recording, played)

    grades = [r.grade for r in score_recording(chart_file, recording).results]
    assert grades[2] == "wrong_pitch"
    assert grades[5] == "miss"
    assert grades.count("perfect") == len(RIFF) - 2


@pytest.mark.parametrize("start_midi", [33, 47, 61, 75])
def test_every_note_on_the_neck_is_heard_at_the_right_pitch(
    tmp_path, start_midi
) -> None:
    # Low A on a tuned-down guitar up to the 24th fret of the high E string.
    scale = list(range(start_midi, start_midi + 14))
    chart = tmp_path / "chart.json"
    chart.write_text(json.dumps(make_chart(scale)))
    recording = tmp_path / "scale.wav"
    make_recording(
        recording, [(FIRST_NOTE_S + i * NOTE_GAP_S, m) for i, m in enumerate(scale)]
    )
    score = score_recording(chart, recording)
    assert [r.played_midi for r in score.results] == scale


def test_low_notes_are_heard_in_a_high_rate_recording(tmp_path, chart_file) -> None:
    recording = tmp_path / "take.wav"
    make_recording(recording, chart_times())
    audio, _rate = soundfile.read(str(recording))
    twice_as_many = np.interp(
        np.arange(len(audio) * 2) / 2, np.arange(len(audio)), audio
    )
    soundfile.write(str(recording), twice_as_many, SAMPLE_RATE * 2)
    assert score_recording(chart_file, recording).perfect_pct == 100.0


def test_strummed_chords_score_as_played(tmp_path) -> None:
    # E major, A minor, G major, then E major again, 0.8 s apart.
    chords = [[40, 47, 52, 56, 59, 64], [45, 52, 57, 60, 64], [43, 47, 50, 55, 59, 67]]
    chords.append(chords[0])
    notes = [
        (0.5 + 0.8 * beat + 0.01 * string, midi)
        for beat, chord in enumerate(chords)
        for string, midi in enumerate(chord)
    ]
    chart = make_chart([midi for _start_s, midi in notes])
    for note, (start_s, _midi) in zip(chart["notes"], notes, strict=True):
        note["start_s"], note["end_s"] = start_s, start_s + 0.35
    chart_path = tmp_path / "chart.json"
    chart_path.write_text(json.dumps(chart))
    recording = tmp_path / "strums.wav"
    make_recording(recording, notes)

    score = score_recording(chart_path, recording)
    assert score.hit_pct == 100.0
    assert score.perfect_pct == 100.0


def test_score_command_prints_and_saves(tmp_path, chart_file, capsys) -> None:
    recording = tmp_path / "take.wav"
    make_recording(recording, chart_times())
    saved = tmp_path / "result.json"

    exit_code = cli_main(
        ["score", str(chart_file), str(recording), "--save", str(saved)]
    )

    assert exit_code == 0
    assert "Hit:      100.0%" in capsys.readouterr().out
    assert json.loads(saved.read_text())["schema_version"] == 1
