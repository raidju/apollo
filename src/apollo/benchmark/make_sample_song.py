"""Makes the song that comes with Apollo: uv run python -m apollo.benchmark.make_sample_song

The tune was written for Apollo, and the sounds are made from scratch like the
benchmark clips, so nobody else owns any of it. Run this only to change the song.
"""

from __future__ import annotations

import tempfile

import numpy as np
import soundfile

from apollo.benchmark.clips import ClipRecipe, LeadNote, make_clip
from apollo.benchmark.instruments import SAMPLE_RATE
from apollo.chart import build_chart
from apollo.sample_song import FILES, TARGET, TITLE
from apollo.store import SCHEMA_VERSION, SongStore

STEPS_PER_BAR = 16
E2, G2, A2, B2, D3, E3, G3, A3, B3, D4, E4 = 40, 43, 45, 47, 50, 52, 55, 57, 59, 62, 64

# One bar each: (step in the bar, length in steps, notes)
RIFF = [(0, 4, E2), (4, 2, E2), (6, 2, B2), (8, 4, D3), (12, 4, B2)]
TURN = [(0, 4, A2), (4, 2, A2), (6, 2, E3), (8, 4, D3), (12, 4, G2)]
TUNE = [
    [(0, 4, B3), (4, 4, D4), (8, 6, E4), (14, 2, D4)],
    [(0, 4, B3), (4, 4, A3), (8, 8, G3)],
    [(0, 4, A3), (4, 4, B3), (8, 6, D4), (14, 2, B3)],
    [(0, 8, A3), (8, 8, E3)],
]


def _power_chords(first: int, second: int) -> list[LeadNote]:
    """Two power chords in one bar, each a root and its fifth."""
    return [(0, 7, (first, first + 7)), (8, 7, (second, second + 7))]


BARS = [
    [],  # the drums and the bass start alone
    *(RIFF, RIFF, TURN, RIFF),
    *TUNE,
    *(_power_chords(E2, E2), _power_chords(G2, A2)),
    *(_power_chords(E2, E2), _power_chords(D3, A2)),
    *(RIFF, TURN, RIFF),
    [(0, 14, (E2, E2 + 7))],
]
# E, A, D and G, low on the bass
BASS = [28, 28, 28, 33, 28, 28, 31, 33, 28, 28, 31, 28, 26, 28, 33, 28, 28]


def _lead() -> list[LeadNote]:
    """Every bar in a row, with the step counted from the start of the song."""
    return [
        (
            bar * STEPS_PER_BAR + step,
            length,
            notes if type(notes) is tuple else (notes,),
        )
        for bar, bar_notes in enumerate(BARS)
        for step, length, notes in bar_notes
    ]


def main() -> None:
    """Make the sound and the tab, and save them next to sample_song.py."""
    clip = make_clip(
        ClipRecipe(
            "sample_song",
            "Sample song",
            "",
            96,
            len(BARS),
            _lead(),
            "drive",
            BASS,
            pad_chords=[(root + 24, root + 31, root + 36) for root in BASS],
        )
    )
    # The lead was saved at its own level; find how loud it is in the mix
    level = float(np.sum(clip.mix * clip.lead) / np.sum(clip.lead**2))
    lead = level * clip.lead
    FILES.mkdir(exist_ok=True)
    for name, audio in (
        ("mix", clip.mix),
        ("band", clip.mix - lead),
        ("guitar", lead.mean(axis=1)),
    ):
        soundfile.write(str(FILES / f"{name}.ogg"), audio, SAMPLE_RATE)

    with tempfile.TemporaryDirectory() as folder:
        store = SongStore(folder)
        store.write_song(TITLE, {"schema_version": SCHEMA_VERSION})
        events = [{**note, "amplitude": 0.8} for note in clip.real_notes]
        store.write_notes(
            TITLE, TARGET, {"schema_version": SCHEMA_VERSION, "events": events}
        )
        build_chart(TITLE, TARGET, store)
        chart = store.chart_path(TITLE, TARGET).read_text(encoding="utf-8")
    (FILES / "chart.json").write_text(chart + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
