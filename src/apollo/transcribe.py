import soundfile as sf

from apollo.held_notes import join_held_notes
from apollo.lead_track import find_source_stem
from apollo.store import SongStore

# Basic Pitch skips notes shorter than 128 ms unless told otherwise, which
# loses fast picking. A sixteenth note at 180 BPM lasts 83 ms.
_SHORTEST_NOTE_MS = 50


def transcribe(song_id: str, target: str, store: SongStore) -> None:
    """Run Basic Pitch on the lead's stem and write notes/<target>.json.

    The stem is stems/<target>.wav, unless find_source_stem picks another one
    because the song has no guitar. Held notes that Basic Pitch heard in pieces
    are joined again before writing.

    Basic Pitch returns numpy types; every value is explicitly cast to a
    plain Python type before writing so the JSON serialiser doesn't fail.
    """
    from basic_pitch.inference import predict
    from basic_pitch import ICASSP_2022_MODEL_PATH

    stem = store.stem_path(song_id, find_source_stem(song_id, target, store))
    _model_output, _midi_data, note_events = predict(
        str(stem), ICASSP_2022_MODEL_PATH, minimum_note_length=_SHORTEST_NOTE_MS,
    )

    events = []
    for start_s, end_s, pitch_midi, amplitude, _bends in note_events:
        events.append({
            "start_s": float(start_s),
            "end_s": float(end_s),
            "midi": int(pitch_midi),
            "amplitude": float(amplitude),
        })

    events.sort(key=lambda e: e["start_s"])
    audio, sample_rate = sf.read(str(stem), dtype="float32", always_2d=True)
    events = join_held_notes(events, audio.mean(axis=1), sample_rate)

    store.write_notes(song_id, target, {
        "schema_version": 1,
        "target": target,
        "events": events,
    })
