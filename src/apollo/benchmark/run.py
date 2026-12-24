"""Runs the genre benchmark: uv run python -m apollo.benchmark.run

Every clip goes through the app's own prep code twice:
- "lead alone": the lead with no band, so only note finding is tested;
- "full song": the whole mix, so separation and note finding are tested together.

Separated tracks are kept in benchmark_output/ and used again next time, because
separation is the slow part. Use --fresh after changing separation or a clip.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import pathlib
import random
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict

import numpy as np
import soundfile as sf

from apollo.benchmark.accuracy import DEFAULT_WINDOW_S, NoteAccuracy, compare_notes
from apollo.benchmark.clips import RECIPES, Clip, ClipRecipe, make_clip
from apollo.benchmark.instruments import SAMPLE_RATE
from apollo.chart import build_chart
from apollo.lead_track import find_source_stem
from apollo.separate import separate
from apollo.store import SongStore
from apollo.transcribe import transcribe

TARGET = "guitar"  # the app's chart, whichever track it decides to read it from
MELODY_STEMS = ("guitar", "other", "piano", "bass", "vocals")


def run_clip(
    recipe: ClipRecipe, store: SongStore, window_s: float, fresh: bool
) -> dict:
    """Prep one clip both ways and return every measurement for it."""
    clip = make_clip(recipe)
    real_notes = clip.real_notes

    lead_id = f"{recipe.name}_lead_alone"
    _write_audio(store.stem_path(lead_id, TARGET), clip.lead)
    lead_raw, lead_chart = _find_notes(lead_id, TARGET, store)

    song_id = f"{recipe.name}_full_song"
    if fresh or not store.stem_path(song_id, TARGET).exists():
        _write_audio(store.mix_path(song_id), clip.mix)
        # separation starts at a random offset, which changes the notes found
        random.seed(0)
        separate(song_id, TARGET, store)

    def score(notes: list[dict]) -> NoteAccuracy:
        """Compare found notes with the ones really in this clip."""
        return compare_notes(real_notes, notes, window_s)

    by_stem = {}
    for stem in MELODY_STEMS:
        stem_raw, stem_chart = _find_notes(song_id, stem, store)
        by_stem[stem] = {
            "raw": _as_dict(score(stem_raw)),
            "chart": _as_dict(score(stem_chart)),
        }

    return {
        "name": recipe.name,
        "style": recipe.style,
        "like": recipe.like,
        "lead_alone": {
            "raw": _as_dict(score(lead_raw)),
            "chart": _as_dict(score(lead_chart)),
        },
        "full_song": by_stem,
        "picked_stem": find_source_stem(song_id, TARGET, store),
        "lead_share_by_stem": _lead_share_by_stem(clip, song_id, store),
    }


def run_all(
    recipes: list[ClipRecipe],
    output: pathlib.Path,
    window_s: float,
    fresh: bool,
    workers: int,
) -> list[dict]:
    """Run several clips at once, each in its own process, and keep them in order."""
    # One thread per process, or the processes slow each other down.
    # Set before the workers start, because the models read it when they load.
    os.environ["OMP_NUM_THREADS"] = "1"
    start_fresh_processes = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(workers, mp_context=start_fresh_processes) as pool:
        jobs = [
            pool.submit(run_clip, recipe, SongStore(output), window_s, fresh)
            for recipe in recipes
        ]
        return [job.result() for job in jobs]


def _find_notes(
    song_id: str, stem: str, store: SongStore
) -> tuple[list[dict], list[dict]]:
    """Run the app's note finding and chart building. Returns (raw notes, chart notes)."""
    store.write_song(
        song_id, {"schema_version": 1, "song_id": song_id, "low_note_mode": "drop"}
    )
    transcribe(song_id, stem, store)
    build_chart(song_id, stem, store)
    return store.read_notes(song_id, stem)["events"], store.read_chart(song_id, stem)[
        "notes"
    ]


def _lead_share_by_stem(clip: Clip, song_id: str, store: SongStore) -> dict[str, float]:
    """How much of the lead ended up in each separated track, in percent.

    Compares the waveforms directly: 100 means the whole lead is in that track.
    """
    lead = clip.lead.mean(axis=1)
    mix = clip.mix.mean(axis=1)
    whole = _overlap(lead, mix)
    shares = {}
    for stem in (*MELODY_STEMS, "drums"):
        audio, _rate = sf.read(str(store.stem_path(song_id, stem)))
        shares[stem] = 100 * _overlap(lead, audio.mean(axis=1)) / whole
    return shares


def _overlap(lead: np.ndarray, other: np.ndarray) -> float:
    """How alike two tracks are. Close to 0 means they share no sound."""
    length = min(len(lead), len(other))
    return float(np.dot(lead[:length], other[:length]))


def _write_audio(path: pathlib.Path, audio: np.ndarray) -> None:
    """Save a track as a WAV file, making the folder if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), audio, samplerate=SAMPLE_RATE, subtype="PCM_16")


def _as_dict(accuracy: NoteAccuracy) -> dict:
    """The counts and percentages of one result, ready to save as JSON."""
    result = asdict(accuracy)
    result["found_pct"] = accuracy.found_pct
    result["trust_pct"] = accuracy.trust_pct
    result["score"] = accuracy.score
    return result


# ── printing ───────────────────────────────────────────────────────────


def print_results(results: list[dict]) -> None:
    """Print a table with one line per style."""
    print(
        "\nScore runs from 0 to 100. 'heard' is how many real notes the note finder got right;"
    )
    print(
        "'charted' is how many are right in the finished guitar chart. 'picked' is the track"
    )
    print("the app read that chart from.\n")
    print(
        f"{'':<30}{'':>6} |{'lead alone':^22} |{"full song, app's guitar chart":^50} |"
    )
    print(
        f"{'style':<30}{'notes':>6} |{'heard':>7}{'charted':>8}{'score':>7} |"
        f"{'heard':>7}{'charted':>8}{'octave':>7}{'wrong':>6}{'missed':>7}{'extra':>6}{'score':>7}   |"
        f" picked   | best other track | lead went to"
    )
    for row in results:
        print(_result_line(row))


def _result_line(row: dict) -> str:
    """One line of the table that print_results makes."""
    alone = row["lead_alone"]
    song = row["full_song"][TARGET]
    chart = song["chart"]
    others = [stem for stem in row["full_song"] if stem != TARGET]
    best_stem = max(others, key=lambda stem: row["full_song"][stem]["chart"]["score"])
    best_score = row["full_song"][best_stem]["chart"]["score"]
    shares = sorted(row["lead_share_by_stem"].items(), key=lambda item: -item[1])
    where = ", ".join(f"{stem} {share:.0f}%" for stem, share in shares[:2])
    return (
        f"{row['style']:<30}{chart['real_notes']:>6} |"
        f"{alone['raw']['correct']:>7}{alone['chart']['correct']:>8}{alone['chart']['score']:>7.0f} |"
        f"{song['raw']['correct']:>7}{chart['correct']:>8}{chart['wrong_octave']:>7}"
        f"{chart['wrong_note']:>6}{chart['missed']:>7}{chart['extra']:>6}{chart['score']:>7.0f}   |"
        f" {row['picked_stem']:<8} | {best_stem:<8}{best_score:>5.0f}    | {where}"
    )


def main() -> None:
    """The command line for the benchmark."""
    parser = argparse.ArgumentParser(
        description="Measure note finding in different styles of music."
    )
    parser.add_argument(
        "--output", type=pathlib.Path, default=pathlib.Path("benchmark_output")
    )
    parser.add_argument(
        "--only", nargs="+", metavar="CLIP", help="run just these clips"
    )
    parser.add_argument(
        "--fresh", action="store_true", help="separate every clip again"
    )
    parser.add_argument(
        "--window-ms",
        type=float,
        default=1000 * DEFAULT_WINDOW_S,
        help="how far off in time a note may be and still count",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=min(4, os.cpu_count() or 1),
        help="clips to run at once (each needs about 1.5 GB of memory)",
    )
    args = parser.parse_args()

    names = [recipe.name for recipe in RECIPES]
    unknown = [name for name in args.only or [] if name not in names]
    if unknown:
        parser.error(f"unknown clip {unknown[0]}. Choose from: {', '.join(names)}")

    recipes = [
        recipe for recipe in RECIPES if not args.only or recipe.name in args.only
    ]
    results = run_all(
        recipes, args.output, args.window_ms / 1000, args.fresh, args.workers
    )

    print_results(results)
    results_path = args.output / "results.json"
    results_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nEvery measurement is saved in {results_path}")


if __name__ == "__main__":
    main()
