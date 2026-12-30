"""Finds the notes in the separated guitar track.

The listening is done by Basic Pitch, a trained model made by Spotify. This
module sets it up for guitar, adds a second listen for low tunings, and removes
the notes nobody played.
"""

from __future__ import annotations

import pathlib
import tempfile

import librosa
import numpy as np
import soundfile as sf

from apollo.clean import clean_notes
from apollo.held_notes import join_held_notes, pick_strength
from apollo.lead_track import GUITAR, find_source_stem
from apollo.note_filter import (
    FAINTEST_START,
    describe_notes,
    in_range,
    keep_played_notes,
)
from apollo.store import SongStore
from apollo.tuning import STANDARD, detect_tuning

# Basic Pitch skips notes shorter than 128 ms unless told otherwise, which
# loses fast picking. A sixteenth note at 180 BPM lasts 83 ms.
_SHORTEST_NOTE_MS = 50
# How sure Basic Pitch has to be that a note starts, from 0 to 1. Its own
# setting is 0.5. On a guitar track a bit more leaves out many notes nobody
# played and loses few real ones, measured on made-up songs and on recorded
# guitars. Synths start notes more softly, so they keep Basic Pitch's setting.
_GUITAR_START_SURENESS = 0.6
_OTHER_START_SURENESS = 0.5
# How sure it has to be of a pitch for the note to keep sounding. Its own setting.
_MIN_PITCH_SURENESS = 0.3

_OCTAVE = 12


def transcribe(song_id: str, target: str, store: SongStore) -> None:
    """Find the notes in the lead's stem and write notes/<target>.json.

    The stem is stems/<target>.wav, unless find_source_stem picks another one
    because the song has no guitar.

    A guitar in standard tuning goes through keep_played_notes, which learned from
    real guitarists. Everything else is cleaned with the rules in clean_notes.

    Basic Pitch often hears an overtone instead of a very low string. So when a
    guitar turns out to be tuned low, it listens again with the audio an octave
    higher, where it hears those strings better, and those notes are used.
    """
    source = find_source_stem(song_id, target, store)
    sureness = _GUITAR_START_SURENESS if source == GUITAR else _OTHER_START_SURENESS
    stem = store.stem_path(song_id, source)
    stereo, sample_rate = sf.read(str(stem), dtype="float32", always_2d=True)
    audio = stereo.mean(axis=1)

    heard = listen(stem)
    found = _find_notes(heard, _SHORTEST_NOTE_MS, sureness)
    events = clean_notes(join_held_notes(found, audio, sample_rate))
    if target == GUITAR and detect_tuning(events) != STANDARD:
        found = _hear_octave_higher(audio, sample_rate, sureness)
        events = clean_notes(join_held_notes(found, audio, sample_rate))
    elif source == GUITAR:
        events = keep_played_notes(*find_faint_notes(heard, audio, sample_rate))

    store.write_notes(
        song_id,
        target,
        {
            "schema_version": 1,
            "target": target,
            "events": events,
        },
    )


def _hear_octave_higher(
    audio: np.ndarray,
    sample_rate: int,
    min_start_sureness: float,
) -> list[dict]:
    """Find the notes with the audio played at double speed, which raises it an octave.

    The notes are returned at their real pitch and time.
    """
    double_speed = librosa.resample(
        audio, orig_sr=sample_rate, target_sr=sample_rate / 2
    )
    with tempfile.TemporaryDirectory() as folder:
        path = pathlib.Path(folder) / "octave_higher.wav"
        sf.write(str(path), double_speed, sample_rate)
        events = _find_notes(listen(path), _SHORTEST_NOTE_MS / 2, min_start_sureness)
    return [
        {
            **event,
            "start_s": 2 * event["start_s"],
            "end_s": 2 * event["end_s"],
            "midi": event["midi"] - _OCTAVE,
        }
        for event in events
    ]


def listen(path: pathlib.Path) -> dict[str, np.ndarray]:
    """Run Basic Pitch on an audio file.

    "onset" and "note" say how sure it is, from 0 to 1, that a note starts and that
    it sounds, for every moment (row) and piano key (column).
    """
    from basic_pitch import ICASSP_2022_MODEL_PATH
    from basic_pitch.inference import run_inference

    return run_inference(str(path), ICASSP_2022_MODEL_PATH)


def find_faint_notes(
    heard: dict[str, np.ndarray], audio: np.ndarray, sample_rate: int
) -> tuple[list[dict], np.ndarray]:
    """Every note a guitar might have played, and what describe_notes says of each."""
    from basic_pitch.note_creation import model_frames_to_time

    found = _find_notes(heard, _SHORTEST_NOTE_MS, FAINTEST_START)
    events = in_range(join_held_notes(found, audio, sample_rate))
    facts = describe_notes(
        events,
        heard["onset"],
        heard["note"],
        model_frames_to_time(len(heard["note"])),
        pick_strength(audio, sample_rate),
    )
    return events, facts


def _find_notes(
    heard: dict[str, np.ndarray],
    shortest_note_ms: float,
    min_start_sureness: float,
) -> list[dict]:
    """Turn what listen returned into notes, sorted by start."""
    from basic_pitch.constants import AUDIO_SAMPLE_RATE, FFT_HOP
    from basic_pitch.note_creation import model_output_to_notes

    frames_per_second = AUDIO_SAMPLE_RATE / FFT_HOP
    _midi_data, notes = model_output_to_notes(
        heard,
        onset_thresh=min_start_sureness,
        frame_thresh=_MIN_PITCH_SURENESS,
        min_note_len=round(shortest_note_ms / 1000 * frames_per_second),
    )
    return _as_events(notes)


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
