"""
Hear it first: a section of the song with the real guitar in it.

The backing track has no guitar, so the guitar's own track is added back, a bit
louder than the band. Both came from the same split, so they line up exactly.
Only the section is slowed down, which takes a second or so for most parts.
"""

from __future__ import annotations

import numpy as np
import soundfile

from apollo.hands_free import HEAR_LEAD_IN_S
from apollo.lead_track import find_source_stem
from apollo.listen_back import read_part
from apollo.practice import TAIL_S, Section
from apollo.store import SongStore

# How loud the band is next to the guitar the player wants to hear.
BAND_LEVEL = 0.6


def read_guided(
    store: SongStore, song_id: str, target: str, section: Section, speed_pct: int
) -> np.ndarray:
    """The section at this speed, one row per sample, at the backing's sample rate.

    It begins HEAR_LEAD_IN_S before the section, and ends TAIL_S after it.
    """
    guitar_path = store.stem_path(song_id, find_source_stem(song_id, target, store))
    if not guitar_path.exists():
        raise FileNotFoundError("Its guitar track is missing.")
    backing_path = store.backing_path(song_id, target)
    sample_rate = soundfile.info(str(backing_path)).samplerate

    from_s = section.start_s - HEAR_LEAD_IN_S * speed_pct / 100
    section_s = (section.end_s - section.start_s) * 100 / speed_pct
    samples = round((HEAR_LEAD_IN_S + section_s + TAIL_S) * sample_rate)
    band, guitar = (
        read_part(path, from_s, samples, speed_pct, sample_rate)
        for path in (backing_path, guitar_path)
    )
    mix = band * BAND_LEVEL + guitar
    return mix / max(1.0, float(np.abs(mix).max(initial=0.0)))
