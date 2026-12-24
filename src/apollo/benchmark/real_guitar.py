"""Checks play-along scoring on real guitar: uv run python -m apollo.benchmark.real_guitar

GuitarSet is a set of recordings of real players, with every note they played
written down. Here the written notes are used as the chart, so the player
followed the chart exactly and every note should score as a hit. Whatever
doesn't is a mistake in Apollo's hearing or scoring.

Each recording is also scored against a wrong chart, with every note one fret
too high. That should score close to zero. Without this check, a scorer that
says "hit" to everything would look perfect.

The recordings (about 700 MB) are downloaded once into benchmark_output/guitarset/.
GuitarSet: Q. Xi, R. Bittner, J. Pauwels, X. Ye, J. P. Bello, ISMIR 2018,
https://doi.org/10.5281/zenodo.3371780, license CC BY 4.0.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import multiprocessing
import os
import shutil
import urllib.request
import zipfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from apollo.playalong import played_notes_from_file
from apollo.scoring import HIT_GRADES, SessionScore, score_session

# An exact copy of the two files needed from the official Zenodo download.
DOWNLOAD_FROM = "https://huggingface.co/datasets/Emulated-Inc/guitar-tablature-transcription/resolve/main"
NOTES_ZIP = "annotation.zip"
AUDIO_ZIP = "audio_mono-mic.zip"
SHA256 = {
    NOTES_ZIP: "8daa02e6417ccca1685feb44b135e95928ad7037e5032ecb326b5791856fda99",
    AUDIO_ZIP: "237cdc58353d25c3c9683f4565a0f1cf2db30a9051abca545a919f8f1296dc28",
}

# Players 0 to 3 were used to tune the scoring. Players 4 and 5 were not, so
# only they give a fair number.
FAIR_PLAYERS = (4, 5)

# How GuitarSet names its two kinds of recording.
STYLES = {"solo": "Single-note solos", "comp": "Strummed chords"}


@dataclass
class ClipResult:
    """How one recording scored."""

    name: str
    notes: int
    hits: int
    perfects: int
    wrong_chart_hits: int


def check_clip(folder: Path, name: str) -> ClipResult:
    """Score one recording against its own notes, then against a wrong chart."""
    with zipfile.ZipFile(folder / NOTES_ZIP) as notes_zip:
        chart_notes = read_notes(json.loads(notes_zip.read(f"{name}.jams")))
    with zipfile.ZipFile(folder / AUDIO_ZIP) as audio_zip:
        recording = io.BytesIO(audio_zip.read(f"{name}_mic.wav"))

    played = played_notes_from_file(recording)
    score = score_session(chart_notes, played)
    wrong_chart = [{**note, "midi": note["midi"] + 1} for note in chart_notes]
    return ClipResult(
        name=name,
        notes=len(chart_notes),
        hits=count_hits(score),
        perfects=sum(result.grade == "perfect" for result in score.results),
        wrong_chart_hits=count_hits(score_session(wrong_chart, played)),
    )


def read_notes(annotations: dict) -> list[dict]:
    """Turn GuitarSet's notes, listed string by string, into chart notes."""
    strings = [
        part for part in annotations["annotations"] if part["namespace"] == "note_midi"
    ]
    notes = [
        {
            "start_s": note["time"],
            "end_s": note["time"] + note["duration"],
            "midi": round(note["value"]),
            "string": string,
            "chord": None,
        }
        for string, part in enumerate(strings)
        for note in part["data"]
    ]
    notes.sort(key=lambda note: note["start_s"])
    return [{"id": note_id, **note} for note_id, note in enumerate(notes)]


def count_hits(score: SessionScore) -> int:
    """How many notes were graded as hit."""
    return sum(result.grade in HIT_GRADES for result in score.results)


def list_clips(folder: Path, players: list[int], style: str) -> list[str]:
    """Names of the recordings by these players in this style."""
    with zipfile.ZipFile(folder / NOTES_ZIP) as notes_zip:
        names = [name.removesuffix(".jams") for name in notes_zip.namelist()]
    return sorted(
        name for name in names if name.endswith(style) and int(name[:2]) in players
    )


def download(folder: Path) -> None:
    """Download the recordings, unless they are already there and complete."""
    folder.mkdir(parents=True, exist_ok=True)
    for file_name, expected in SHA256.items():
        path = folder / file_name
        if path.exists():
            continue
        print(f"Downloading {file_name}...")
        partial_path = path.with_suffix(".part")
        url = f"{DOWNLOAD_FROM}/{file_name}"
        with urllib.request.urlopen(url) as response, open(partial_path, "wb") as file:
            shutil.copyfileobj(response, file)
        with open(partial_path, "rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != expected:
                raise SystemExit(f"{file_name} did not download correctly. Try again.")
        partial_path.rename(path)


def print_results(style: str, results: list[ClipResult]) -> None:
    """Print the totals for one style, and its weakest recording."""
    notes = sum(result.notes for result in results)

    def percent(count: int) -> str:
        """A count as a share of all the notes, ready to print."""
        return f"{100 * count / notes:.1f}%"

    worst = min(results, key=lambda result: result.hits / result.notes)
    print(f"\n{STYLES[style]}: {len(results)} recordings, {notes} notes")
    print(f"  Scored as a hit:       {percent(sum(r.hits for r in results))}")
    print(f"  Scored as perfect:     {percent(sum(r.perfects for r in results))}")
    print(
        f"  Hits on a wrong chart: {percent(sum(r.wrong_chart_hits for r in results))}"
    )
    print(
        f"  Weakest recording:     {worst.name}, {100 * worst.hits / worst.notes:.0f}% hit"
    )


def main() -> None:
    """The command line for this check."""
    parser = argparse.ArgumentParser(
        description="Check play-along scoring on real guitar."
    )
    parser.add_argument(
        "--folder", type=Path, default=Path("benchmark_output/guitarset")
    )
    parser.add_argument(
        "--players",
        type=int,
        nargs="+",
        default=list(FAIR_PLAYERS),
        choices=range(6),
        help="which players to use",
    )
    parser.add_argument(
        "--every",
        type=int,
        default=1,
        metavar="N",
        help="only use every Nth recording, for a quick look",
    )
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    args = parser.parse_args()

    download(args.folder)
    # One thread per process, or the processes slow each other down.
    os.environ["OMP_NUM_THREADS"] = os.environ["OPENBLAS_NUM_THREADS"] = "1"
    fresh_processes = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(args.workers, mp_context=fresh_processes) as pool:
        for style in STYLES:
            names = list_clips(args.folder, args.players, style)[:: args.every]
            print_results(
                style, list(pool.map(partial(check_clip, args.folder), names))
            )


if __name__ == "__main__":
    main()
