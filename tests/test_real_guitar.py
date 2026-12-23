"""Tests for the real-guitar check, with a tiny stand-in for GuitarSet."""

import io
import json
import zipfile

import soundfile
from test_playalong import RIFF, chart_times, make_recording

from apollo.benchmark.real_guitar import (
    AUDIO_ZIP,
    NOTES_ZIP,
    check_clip,
    list_clips,
    read_notes,
)


def guitarset_notes() -> dict:
    """The riff written the way GuitarSet does it: string by string, pitches in between frets."""
    strings: list[list[dict]] = [[], []]
    for i, (start_s, midi) in enumerate(chart_times()):
        note = {"time": start_s, "duration": 0.35, "value": midi + 0.12}
        strings[i % 2].append(note)
    parts = [{"namespace": "note_midi", "data": data} for data in strings]
    return {"annotations": [{"namespace": "pitch_contour", "data": []}, *parts]}


def test_notes_become_a_chart_in_time_order() -> None:
    notes = read_notes(guitarset_notes())
    assert [note["midi"] for note in notes] == RIFF
    assert [note["id"] for note in notes] == list(range(len(RIFF)))
    assert [note["string"] for note in notes[:3]] == [0, 1, 0]


def test_a_well_played_clip_hits_its_own_chart_and_not_a_wrong_one(tmp_path) -> None:
    name = "04_Rock1-90-C_solo"
    make_recording(tmp_path / "take.wav", chart_times())
    audio, sample_rate = soundfile.read(str(tmp_path / "take.wav"))
    wav = io.BytesIO()
    soundfile.write(wav, audio, sample_rate, format="WAV")
    with zipfile.ZipFile(tmp_path / AUDIO_ZIP, "w") as audio_zip:
        audio_zip.writestr(f"{name}_mic.wav", wav.getvalue())
    with zipfile.ZipFile(tmp_path / NOTES_ZIP, "w") as notes_zip:
        notes_zip.writestr(f"{name}.jams", json.dumps(guitarset_notes()))

    assert list_clips(tmp_path, [4], "solo") == [name]
    assert list_clips(tmp_path, [5], "solo") == []
    result = check_clip(tmp_path, name)
    assert result.hits == result.notes == len(RIFF)
    assert result.wrong_chart_hits == 0
