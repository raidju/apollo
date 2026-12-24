"""
Slows a backing track down without changing its pitch, and cuts practice clips.

Playing a recording slower normally makes it sound lower, so it would no
longer match a tuned guitar. A time-stretch library (Signalsmith Stretch, from
the python-stretch package) makes it longer and keeps the pitch.

The slowed track is made once and saved, not made while playing. A 3 minute
song takes a few seconds, so call this from a background thread.

To hear it on any WAV file:
  uv run python -m apollo.stretch IN.wav OUT.wav --speed 75
"""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile

from apollo import chords, practice
from apollo.practice import PracticeClock, Section
from apollo.store import SongStore

# The clip fades in over this long, so it doesn't start with a click.
FADE_IN_S = 0.25


@dataclass
class PracticeClip:
    """Everything needed to play and score one section at one speed."""

    audio_path: Path
    chart: dict  # note times are in clip time
    clock: PracticeClock  # turns clip time back into song time


def slow_down(audio: np.ndarray, sample_rate: int, speed_pct: int) -> np.ndarray:
    """Stretch audio to speed_pct of its speed, keeping the pitch.

    audio has one row per sample and one column per channel, as soundfile
    reads it. The result has the same layout.
    """
    from python_stretch import Signalsmith

    stretcher = Signalsmith.Stretch()
    stretcher.preset(audio.shape[1], sample_rate)
    stretcher.setTimeFactor(speed_pct / 100)
    by_channel = np.ascontiguousarray(audio.T, dtype=np.float32)
    slowed = stretcher.process(by_channel).T

    slowed = _set_length(slowed, round(len(audio) * 100 / speed_pct))
    return _turn_down_if_too_loud(slowed)


def _set_length(audio: np.ndarray, length: int) -> np.ndarray:
    """Trim the end, or add silence to it, to get exactly this many samples."""
    missing = max(0, length - len(audio))
    return np.pad(audio[:length], ((0, missing), (0, 0)))


def _turn_down_if_too_loud(audio: np.ndarray) -> np.ndarray:
    """Stretching can push peaks past full volume, which would distort."""
    peak = np.abs(audio).max(initial=0.0)
    return audio / peak if peak > 1.0 else audio


def slowed_backing(store: SongStore, song_id: str, target: str, speed_pct: int) -> Path:
    """The backing track at this speed. Makes it if it isn't saved already.

    Only one slowed track is kept per instrument, because each one is as big
    as the song. A track older than the backing track is made again.
    """
    practice.check_speed(speed_pct)
    backing = store.backing_path(song_id, target)
    if speed_pct == 100:
        return backing

    slowed = store.slowed_path(song_id, target, speed_pct)
    if slowed.exists() and slowed.stat().st_mtime_ns > backing.stat().st_mtime_ns:
        return slowed

    audio, sample_rate = soundfile.read(str(backing), dtype="float32", always_2d=True)
    _write_wav(slowed, slow_down(audio, sample_rate, speed_pct), sample_rate)
    for other_speed in practice.SPEEDS_PCT:
        if other_speed != speed_pct:
            store.slowed_path(song_id, target, other_speed).unlink(missing_ok=True)
    return slowed


def read_backing(
    store: SongStore, song_id: str, target: str, speed_pct: int
) -> tuple[np.ndarray, int]:
    """The backing track at this speed, as (audio, sample rate). For hands-free practice."""
    path = slowed_backing(store, song_id, target, speed_pct)
    return soundfile.read(str(path), dtype="float32", always_2d=True)


def prepare_clip(
    store: SongStore,
    song_id: str,
    target: str,
    section: Section,
    speed_pct: int,
    chord_mode: str = "as_played",
) -> PracticeClip:
    """Make the audio and chart for practicing one section at one speed.

    Stop playback first: the clip replaces the last one, and Windows can't
    replace a file that is still open.
    """
    chords.check_chord_mode(chord_mode)
    chart = store.read_chart(song_id, target)
    section = practice.fit_section(chart["notes"], section)
    clock = PracticeClock(section.start_s, speed_pct)
    slowed = slowed_backing(store, song_id, target, speed_pct)
    audio, sample_rate = _cut_clip(slowed, section, clock)

    clip_path = store.clip_path(song_id, target)
    _write_wav(clip_path, audio, sample_rate)
    chart = chords.simplify_chart(chart, chord_mode)
    chart = practice.practice_chart(chart, section, clock)
    return PracticeClip(clip_path, chart, clock)


def _cut_clip(
    slowed: Path, section: Section, clock: PracticeClock
) -> tuple[np.ndarray, int]:
    """Read the lead-in, section, and tail out of the slowed track.

    If the lead-in begins before the song does, that part is silence.
    """
    sample_rate = soundfile.info(str(slowed)).samplerate
    clip_length_s = clock.to_clip_time(section.end_s) + practice.TAIL_S
    # Clip time and the slowed track run at the same speed, so the only
    # difference between them is where they start.
    clip_start_s = clock.section_start_s * 100 / clock.speed_pct - practice.LEAD_IN_S
    first = round(clip_start_s * sample_rate)
    length = round(clip_length_s * sample_rate)

    silence = max(0, -first)
    audio, _ = soundfile.read(
        str(slowed),
        start=max(0, first),
        frames=max(0, length - silence),
        dtype="float32",
        always_2d=True,
    )
    audio = np.pad(audio, ((silence, 0), (0, 0)))
    return _fade_edges(_set_length(audio, length), sample_rate), sample_rate


def _fade_edges(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    """Fade the clip in, and fade it out over the tail."""
    fade_in = round(FADE_IN_S * sample_rate)
    fade_out = round(practice.TAIL_S * sample_rate)
    faded = audio.copy()
    faded[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32)[:, None]
    faded[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)[:, None]
    return faded


def _write_wav(path: Path, audio: np.ndarray, sample_rate: int) -> None:
    """Write to a temp file, then rename, so a crash never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    try:
        soundfile.write(str(temp), audio, sample_rate, format="WAV", subtype="PCM_16")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def main() -> None:
    """Slow down one WAV file, to hear how it sounds."""
    parser = argparse.ArgumentParser(description="Slow a WAV file, keeping its pitch.")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--speed", type=int, choices=practice.SPEEDS_PCT, default=75)
    args = parser.parse_args()

    audio, sample_rate = soundfile.read(
        str(args.source), dtype="float32", always_2d=True
    )
    _write_wav(args.output, slow_down(audio, sample_rate, args.speed), sample_rate)
    print(f"Saved {args.output} at {args.speed}% speed.")


if __name__ == "__main__":
    main()
