"""Learns which heard notes were really played, and writes note_filter.json.

    uv run python -m apollo.benchmark.learn_notes FOLDER

FOLDER has a recording NAME.wav and its notes NAME.json for every example. The
wav holds only the guitar, the way the app gets it after splitting a song. The
json looks like this:

    {"player": "p0", "counts": 1, "notes": [{"start_s": 0.51, "end_s": 0.93, "midi": 64}, ...]}

"counts" is how much the example matters next to the others. "player" is who
plays. Before writing the file, this learns from every player but one, tests on
the one left out, and does that for each of them. The result is a fair number,
because nobody is tested on their own playing.

The recordings are not part of Apollo. The real ones came from GuitarSet, see
CREDITS.md.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf
from sklearn.ensemble import HistGradientBoostingClassifier

from apollo import note_filter
from apollo.benchmark.accuracy import compare_notes, find_correct
from apollo.transcribe import find_faint_notes, listen

_TREES = 150
_LEAVES_PER_TREE = 15


@dataclass
class Example:
    """One recording: what was heard, and which of those notes are real."""

    player: str
    counts: float
    real_notes: list[dict]
    events: list[dict]
    facts: np.ndarray
    played: np.ndarray


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()

    examples = [read_example(path) for path in sorted(args.folder.glob("*.json"))]
    print(f"{len(examples)} examples")
    test_on_new_players(examples)
    save(learn(examples))
    print(f"Wrote {note_filter.LEARNED_FILE}")


def read_example(notes_file: Path) -> Example:
    """Listen to one recording and mark which of the heard notes are real."""
    written = json.loads(notes_file.read_text(encoding="utf-8"))
    recording = notes_file.with_suffix(".wav")
    stereo, sample_rate = sf.read(str(recording), dtype="float32", always_2d=True)
    events, facts = find_faint_notes(
        listen(recording), stereo.mean(axis=1), sample_rate
    )
    real = find_correct(written["notes"], events)
    played = np.array([number in real for number in range(len(events))])
    return Example(
        written["player"], written["counts"], written["notes"], events, facts, played
    )


def test_on_new_players(examples: list[Example]) -> None:
    """Print how well each player's notes are found after learning from the others."""
    for player in sorted({example.player for example in examples}):
        others = [example for example in examples if example.player != player]
        with_others = export(learn(others))
        found = []
        for example in examples:
            if example.player == player:
                kept = note_filter.keep_played_notes(
                    example.events, example.facts, with_others
                )
                found.append(compare_notes(example.real_notes, kept))
        real = sum(result.real_notes for result in found)
        correct = sum(result.correct for result in found)
        detected = sum(result.detected_notes for result in found)
        print(
            f"{player}: found {correct / real:.0%} of the real notes, "
            f"{(detected - correct) / real:.0%} extra, "
            f"score {200 * correct / (real + detected):.1f}"
        )


def learn(examples: list[Example]) -> HistGradientBoostingClassifier:
    """Fit the trees to every heard note in the examples."""
    model = HistGradientBoostingClassifier(
        max_iter=_TREES,
        learning_rate=0.08,
        max_leaf_nodes=_LEAVES_PER_TREE,
        min_samples_leaf=40,
        early_stopping=False,
        random_state=0,
    )
    return model.fit(
        np.vstack([example.facts for example in examples]),
        np.concatenate([example.played for example in examples]),
        sample_weight=np.concatenate(
            [np.full(len(example.events), example.counts) for example in examples]
        ),
    )


def export(model: HistGradientBoostingClassifier) -> dict:
    """The trees as plain lists, in the layout note_filter reads."""
    trees = []
    for (predictor,) in model._predictors:
        nodes = predictor.nodes
        leaf = nodes["is_leaf"].astype(bool)
        trees.append(
            {
                "fact": np.where(leaf, -1, nodes["feature_idx"]).tolist(),
                "limit": [
                    round(float(x), 5)
                    for x in np.where(leaf, 0, nodes["num_threshold"])
                ],
                "if_low": np.where(leaf, 0, nodes["left"]).tolist(),
                "if_high": np.where(leaf, 0, nodes["right"]).tolist(),
                "adds": [round(float(x), 5) for x in np.where(leaf, nodes["value"], 0)],
            }
        )
    return {"start": float(model._baseline_prediction.item()), "trees": trees}


def save(model: HistGradientBoostingClassifier) -> None:
    learned = export(model)
    lines = ",\n".join(
        json.dumps(tree, separators=(",", ":")) for tree in learned["trees"]
    )
    note_filter.LEARNED_FILE.write_text(
        f'{{"facts": {json.dumps(note_filter.FACTS)},\n'
        f'"start": {learned["start"]:.5f},\n"trees": [\n{lines}\n]}}\n',
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
