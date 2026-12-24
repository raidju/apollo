"""Decides which separated track holds the part the player wants to learn.

Usually that is the guitar track. Songs without a guitar (trance, game music,
a lot of j-pop) have their lead in another track, and the guitar track is then
nearly silent. How loud each track is tells the two cases apart.
"""

from __future__ import annotations

import math
import pathlib

import numpy as np
import soundfile as sf

from apollo.store import SongStore

GUITAR = "guitar"
_LEAD_STEMS = ("guitar", "other", "piano")  # tracks that can hold a melody
_BASS = "bass"

# The guitar track is used unless another one is louder by more than this.
_GUITAR_MAX_GAP_DB = 8.0
# If even the loudest lead track is this far below the bass, the riff was put
# in the bass track. Guitars played through an octave-down pedal do this.
_BASS_ONLY_GAP_DB = 30.0
_SILENCE_DB = -120.0


def find_source_stem(song_id: str, target: str, store: SongStore) -> str:
    """Return the name of the stem that notes for `target` should come from.

    Only a guitar chart can come from another track. Any other target is
    always read from its own stem.
    """
    if target != GUITAR:
        return target
    stems = (*_LEAD_STEMS, _BASS)
    return choose_lead_stem(
        {stem: loudness_db(store.stem_path(song_id, stem)) for stem in stems}
    )


def choose_lead_stem(loudness: dict[str, float]) -> str:
    """Pick the lead stem from how loud each one is, in decibels."""
    loudest = max(_LEAD_STEMS, key=lambda stem: loudness[stem])
    if loudness[_BASS] - loudness[loudest] > _BASS_ONLY_GAP_DB:
        return _BASS
    if loudness[loudest] - loudness[GUITAR] <= _GUITAR_MAX_GAP_DB:
        return GUITAR
    return loudest


def loudness_db(path: pathlib.Path) -> float:
    """Average loudness of an audio file in decibels. Silent or missing is -120."""
    if not path.exists():
        return _SILENCE_DB
    audio, _sample_rate = sf.read(str(path), dtype="float32")
    average = float(np.sqrt(np.mean(np.square(audio)))) if audio.size else 0.0
    if average <= 0:
        return _SILENCE_DB
    return max(_SILENCE_DB, 20 * math.log10(average))
