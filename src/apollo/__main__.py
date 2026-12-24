"""
Command line entry point.

  python -m apollo                                   open the app
  python -m apollo ui                                open the new GUI (test build)
  python -m apollo score CHART.json RECORDING.wav    score a recording
      [--latency-ms N] [--save RESULT.json]
  python -m apollo practice SONG_ID                  play along live and get a score
      [--latency-ms N] [--songs FOLDER]
      [--hands-free] [--speed N]                     wait for the player, go back, slow down
      [--recording GUITAR.wav]                       use a recorded guitar, not the mic
  python -m apollo latency N                         save this computer's audio delay
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from functools import partial
from pathlib import Path

from apollo.history import is_worth_saving, make_run
from apollo.practice import SPEEDS_PCT, PracticeClock, Section, practice_chart
from apollo.scoring import usual_timing_error_ms
from apollo.settings import clamp_latency, load_settings, save_settings
from apollo.tuning import retune_message

SETTINGS_FILE = Path("settings.json")  # next to the songs folder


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


def _practice_command(args: argparse.Namespace) -> int:
    """Play a prepped song's backing track, listen to the mic, and print the score."""
    from apollo.live_practice import LivePractice
    from apollo.store import SongStore

    store = SongStore(args.songs)
    if not store.chart_path(args.song_id, "guitar").exists():
        print(f"No finished guitar chart for song {args.song_id} in {args.songs}")
        return 1

    chart = store.read_chart(args.song_id, "guitar")
    if not chart["notes"]:
        print("This chart has no notes to practice.")
        return 1
    retune = retune_message(chart["tuning"])
    if retune:
        print(retune)

    latency_ms = args.latency_ms
    if latency_ms is None:
        latency_ms = load_settings(SETTINGS_FILE).latency_ms

    if args.hands_free:
        return _practice_hands_free(
            store, args.song_id, latency_ms, args.speed, args.recording
        )

    recording = None
    if args.recording:
        from apollo.recorded_guitar import load_in_step

        print("Lining up the recording with the song...")
        try:
            recording = load_in_step(
                args.recording, chart, store.backing_path(args.song_id, "guitar")
            )
        except (OSError, RuntimeError, ValueError) as problem:
            print(f"Could not use this recording. {problem}")
            print("With --hands-free, it doesn't need lining up.")
            return 1
    practice = LivePractice(
        chart,
        store.backing_path(args.song_id, "guitar"),
        latency_ms,
        recording,
    )
    error = practice.start()
    if error:
        print(error)
        return 1

    print(f"Playing{_from(args.recording)}. Press Ctrl+C to stop early.")
    try:
        while not practice.status()["finished"]:
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    status = practice.stop()

    if practice.error:
        print(practice.error)
    _print_score(practice.score)
    if args.recording:
        return 0  # not a practice run, so it stays out of the history
    _print_timing_tip(practice.score, latency_ms)
    _save_run(store, args.song_id, chart, practice.score, status["duration_s"])
    return 0


def _from(recording: Path | None) -> str:
    """Say so whenever the guitar isn't live."""
    return " a recorded guitar, not a live one" if recording else ""


# What to tell the player when hands-free practice waits.
WAITING_MESSAGES = {
    "first_note": "Waiting. Play the first note to start.",
    "stopped": "You stopped, so it went back a little. Play to go again.",
    "missed": "A few misses, so it went back a little. Play to go again.",
    "slowed": "Same part again, so it is slower now. Play to go again.",
}


def _practice_hands_free(
    store, song_id: str, latency_ms: float, speed_pct: int, recording: Path | None
) -> int:
    """Practice a whole song without touching the computer, and print the score."""
    import soundfile

    from apollo.live_hands_free import LiveHandsFree
    from apollo.recorded_guitar import load_guitar
    from apollo.stretch import read_backing

    chart = store.read_chart(song_id, "guitar")
    song_length_s = soundfile.info(str(store.backing_path(song_id, "guitar"))).duration
    whole_song = Section(0.0, song_length_s)
    practice = LiveHandsFree(
        chart,
        whole_song,
        lambda speed: read_backing(store, song_id, "guitar", speed),
        speed_pct,
        latency_ms,
        load_recording=partial(load_guitar, recording) if recording else None,
    )
    error = practice.start()
    if error:
        print(error)
        return 1

    if recording:
        print(f"Playing{_from(recording)}. Press Ctrl+C to stop.")
    else:
        print("Use headphones. Press Ctrl+C to stop.")
    shown = None
    try:
        while not (status := practice.status())["finished"]:
            news = (status["state"], status["reason"], status["stops"], status["go_backs"])
            if news != shown:
                shown = news
                _print_hands_free_news(status)
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    status = practice.stop()

    if status["error"]:
        print(status["error"])
    _print_score(practice.score)
    print(f"First try: {status['first_try_hit_pct']:.1f}% hit")
    print(f"Waited after a stop: {status['stops']}, went back: {status['go_backs']}")
    if recording:
        return 0  # not a practice run, so it stays out of the history

    # Saved with the first try at every note, so going back can't raise the score.
    clock = PracticeClock(whole_song.start_s, status["speed_pct"])
    _save_run(
        store,
        song_id,
        practice_chart(chart, whole_song, clock),
        practice.first_try_score,
        song_length_s,
        clock,
        waited=status["stops"] > 0 or status["go_backs"] > 0,
    )
    return 0


def _print_hands_free_news(status: dict) -> None:
    """Say what just changed."""
    at = f"{status['song_time_s']:.1f} s, {status['speed_pct']}% speed"
    if status["state"] == "waiting":
        print(f"[{at}] {WAITING_MESSAGES[status['reason']]}")
    elif status["state"] == "playing":
        print(f"[{at}] Playing.")


def _save_run(
    store,
    song_id: str,
    chart: dict,
    score,
    duration_s: float,
    clock: PracticeClock | None = None,
    waited: bool = False,
) -> None:
    """Add this run through the whole song to its history."""
    if not is_worth_saving(score):
        return
    played_at = datetime.now().astimezone().isoformat(timespec="seconds")
    run = make_run(chart, score, 0.0, duration_s, played_at, clock, waited=waited)
    try:
        store.add_run(song_id, run)
    except (OSError, ValueError) as problem:
        print(f"Could not save this run. ({problem})")


def _print_timing_tip(score, latency_ms: float) -> None:
    """Say how early or late the player usually was, to help set the latency."""
    offset_ms = usual_timing_error_ms(score.results)
    if offset_ms is None:
        return
    side = "late" if offset_ms > 0 else "early"
    print(f"Usually:  {abs(offset_ms):.0f} ms {side}")
    print(
        "If that felt on time, run: "
        f"python -m apollo latency {clamp_latency(latency_ms + offset_ms):.0f}"
    )


def _latency_command(args: argparse.Namespace) -> int:
    """Save the latency setting."""
    settings = load_settings(SETTINGS_FILE)
    settings.latency_ms = clamp_latency(args.ms)
    save_settings(settings, SETTINGS_FILE)
    print(f"Latency set to {settings.latency_ms:.0f} ms")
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

    practice = commands.add_parser("practice", help="play along live and get a score")
    practice.add_argument("song_id", help="name of the song's folder inside songs/")
    practice.add_argument("--songs", default="songs", help="where songs are kept")
    practice.add_argument(
        "--latency-ms", type=float, help="use this instead of the saved latency"
    )
    practice.add_argument(
        "--recording",
        type=Path,
        help="use this recorded guitar in place of the mic",
    )
    practice.add_argument(
        "--hands-free",
        action="store_true",
        help="start on the first note, wait when you stop, go back after misses",
    )
    practice.add_argument(
        "--speed",
        type=int,
        default=100,
        choices=SPEEDS_PCT,
        help="starting speed for --hands-free",
    )

    latency = commands.add_parser("latency", help="save this computer's audio delay")
    latency.add_argument("ms", type=float, help="milliseconds, -500 to 500")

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
    if args.command == "practice":
        if args.speed != 100 and not args.hands_free:
            parser.error("--speed only works together with --hands-free")
        return _practice_command(args)
    if args.command == "latency":
        return _latency_command(args)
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
