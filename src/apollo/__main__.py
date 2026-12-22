"""
Command line entry point.

  python -m apollo                                   open the app
  python -m apollo ui                                open the new GUI (test build)
  python -m apollo score CHART.json RECORDING.wav    score a recording
      [--latency-ms N] [--save RESULT.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _score_command(args: argparse.Namespace) -> int:
    """Score a recording against a chart and print the result."""
    from apollo.playalong import score_recording

    score = score_recording(
        Path(args.chart), Path(args.recording), args.latency_ms / 1000.0
    )
    _print_score(score)
    if args.save:
        Path(args.save).write_text(
            json.dumps(score.to_dict(), indent=2), encoding="utf-8"
        )
        print(f"Saved to {args.save}")
    return 0


def _print_score(score) -> None:
    """Print a short, readable summary."""
    print(f"Hit:      {score.hit_pct:.1f}%")
    print(f"Perfect:  {score.perfect_pct:.1f}%")
    print(f"Timing:   {score.mean_abs_timing_ms:.1f} ms off on average")
    print(f"Extra:    {score.extra_notes} notes not in the chart")
    counts: dict[str, int] = {}
    for result in score.results:
        counts[result.grade] = counts.get(result.grade, 0) + 1
    print(
        "Grades:   " + ", ".join(f"{grade} {n}" for grade, n in sorted(counts.items()))
    )


def main(argv: list[str] | None = None) -> int:
    """Open the app, or run a command if one is given."""
    parser = argparse.ArgumentParser(prog="apollo")
    commands = parser.add_subparsers(dest="command")

    score = commands.add_parser("score", help="score a recording against a chart")
    score.add_argument(
        "chart", help="chart JSON file, e.g. songs/<id>/chart/guitar.json"
    )
    score.add_argument("recording", help="WAV file of someone playing along")
    score.add_argument(
        "--latency-ms", type=float, default=0.0, help="audio delay to remove"
    )
    score.add_argument("--save", help="also save the full result as JSON here")

    commands.add_parser("ui", help="open the new GUI (test build)")

    args = parser.parse_args(argv)
    if args.command == "score":
        return _score_command(args)
    if args.command == "ui":
        from apollo.ui.app import main as open_ui

        open_ui()
        return 0

    from apollo import main as open_app

    open_app()
    return 0


if __name__ == "__main__":
    sys.exit(main())
