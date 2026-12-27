"""Adds the song that comes with Apollo, so there is something to play right away.

It was written for Apollo and made with benchmark/make_sample_song.py, so it is ours,
and its tab is exact. It goes in the songs folder like any other song.
"""

from __future__ import annotations

import json
import pathlib

import soundfile

from apollo.store import SCHEMA_VERSION, SongStore

SONG_ID = "samplesong"
TITLE = "Sample song"
TARGET = "guitar"
# Each part is four bars. Named here, because we know where the music changes.
PARTS = (
    ("Riff", 2.5, 12.45),
    ("Melody", 12.5, 22.45),
    ("Power chords", 22.5, 32.45),
    ("Ending", 32.5, 42.19),
)
FILES = pathlib.Path(__file__).parent / "sample_song_files"


def add(store: SongStore) -> str:
    """Put the sample song in the songs folder, unless it is there. Returns its id."""
    if store.song_path(SONG_ID).exists():
        return SONG_ID
    for name, path in (
        ("mix.ogg", store.mix_path(SONG_ID)),
        ("band.ogg", store.backing_path(SONG_ID, TARGET)),
        ("guitar.ogg", store.stem_path(SONG_ID, TARGET)),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        audio, sample_rate = soundfile.read(str(FILES / name), dtype="float32")
        soundfile.write(str(path), audio, sample_rate, subtype="PCM_16")
    chart = json.loads((FILES / "chart.json").read_text(encoding="utf-8"))
    store.write_chart(SONG_ID, TARGET, chart)

    parts = [
        {
            "part_id": number,
            "name": name,
            "start_s": start_s,
            "end_s": end_s,
            "made_by_player": False,
        }
        for number, (name, start_s, end_s) in enumerate(PARTS, start=1)
    ]
    store.write_parts(
        SONG_ID, TARGET, {"schema_version": SCHEMA_VERSION, "parts": parts}
    )

    # song.json goes last, because a folder with one is a finished song
    store.write_song(
        SONG_ID,
        {
            "schema_version": SCHEMA_VERSION,
            "song_id": SONG_ID,
            "title": TITLE,
            "duration_s": round(soundfile.info(str(FILES / "mix.ogg")).duration, 2),
            "low_note_mode": "drop",
            "stages": {
                "ingest": "done",
                "separate": "done",
                "transcribe": {TARGET: "done"},
                "chart": {TARGET: "done"},
            },
            "error": None,
        },
    )
    return SONG_ID
