from __future__ import annotations

import pathlib
import tempfile

import librosa
import numpy as np
import soundfile as sf

from apollo.chart import clean_notes
from apollo.held_notes import join_held_notes
from apollo.lead_track import GUITAR, find_source_stem
from apollo.store import SongStore
from apollo.tuning import STANDARD, detect_tuning

# Basic Pitch skips notes shorter than 128 ms unless told otherwise, which
# loses fast picking. A sixteenth note at 180 BPM lasts 83 ms.
_SHORTEST_NOTE_MS = 50

_OCTAVE = 12


def transcribe(song_id: str, target: str, store: SongStore) -> None:
    """Find the notes in the lead's stem and write notes/<target>.json.

    The stem is stems/<target>.wav, unless find_source_stem picks another one
    because the song has no guitar.

    Basic Pitch often hears an overtone instead of a very low string. So when a
    guitar turns out to be tuned low, it listens again with the audio an octave
    higher, where it hears those strings better, and those notes are used.
    """
    stem = store.stem_path(song_id, find_source_stem(song_id, target, store))
    stereo, sample_rate = sf.read(str(stem), dtype="float32", always_2d=True)
    audio = stereo.mean(axis=1)

    events = join_held_notes(_hear(stem), audio, sample_rate)
    if target == GUITAR and _is_tuned_low(events):
        events = join_held_notes(_hear_octave_higher(audio, sample_rate), audio, sample_rate)

    store.write_notes(song_id, target, {
        "schema_version": 1,
        "target": target,
        "events": events,
    })


def _is_tuned_low(events: list[dict]) -> bool:
    return detect_tuning(clean_notes(events)) != STANDARD


def _hear(path: pathlib.Path) -> list[dict]:
    """Return the notes in an audio file, sorted by start."""
    return _as_events(_run_note_finder(path, _SHORTEST_NOTE_MS))


def _hear_octave_higher(audio: np.ndarray, sample_rate: int) -> list[dict]:
    """Find the notes with the audio played at double speed, which raises it an octave.

    The notes are returned at their real pitch and time.
    """
    double_speed = librosa.resample(audio, orig_sr=sample_rate, target_sr=sample_rate / 2)
    with tempfile.TemporaryDirectory() as folder:
        path = pathlib.Path(folder) / "octave_higher.wav"
        sf.write(str(path), double_speed, sample_rate)
        events = _as_events(_run_note_finder(path, _SHORTEST_NOTE_MS / 2))
    return [
        {
            **event,
            "start_s": 2 * event["start_s"],
            "end_s": 2 * event["end_s"],
            "midi": event["midi"] - _OCTAVE,
        }
        for event in events
    ]


def _run_note_finder(path: pathlib.Path, shortest_note_ms: float) -> list[tuple]:
    """Run Basic Pitch. Returns (start_s, end_s, midi, amplitude, bends) for each note."""
    from basic_pitch.inference import predict
    from basic_pitch import ICASSP_2022_MODEL_PATH

    _model_output, _midi_data, notes = predict(
        str(path), ICASSP_2022_MODEL_PATH, minimum_note_length=shortest_note_ms,
    )
    return notes


def _as_events(notes: list[tuple]) -> list[dict]:
    """Turn Basic Pitch's notes into the format of notes/<target>.json.

    Basic Pitch returns numpy types; every value is explicitly cast to a
    plain Python type so the JSON serialiser doesn't fail.
    """
    events = [
        {
            "start_s": float(start_s),
            "end_s": float(end_s),
            "midi": int(pitch_midi),
            "amplitude": float(amplitude),
        }
        for start_s, end_s, pitch_midi, amplitude, *_bends in notes
    ]
    return sorted(events, key=lambda e: e["start_s"])
