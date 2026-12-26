"""
Plays a saved practice run back in one of three ways:

  full_song   the player with the whole song, original guitar included
  just_me     only the player
  band        the player with the song, original guitar taken out

All three are the same length and line up exactly, so a screen can switch
between them and carry on from the same moment.

The song is slowed to match the take if it was played slowly. Only the part that
was played is slowed. A whole song still takes a few seconds, so call this from
a background thread.

To try it without a screen:
  uv run python -m apollo.listen_back SONG_ID
  uv run python -m apollo.listen_back SONG_ID --take 3 --hear band --save OUT.wav
  uv run python -m apollo.listen_back SONG_ID --take 3 --star
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

import numpy as np
import soundfile

from apollo.ingest import convert_to_wav
from apollo.store import SongStore
from apollo.stretch import slow_down
from apollo.takes import find_take

FULL_SONG = "full_song"
JUST_ME = "just_me"
BAND = "band"
WAYS_TO_LISTEN = (FULL_SONG, JUST_ME, BAND)

# Mics and cables record at very different levels, so the player's loud notes are
# brought to this level. 1.0 is the loudest a file can hold.
PLAYER_LEVEL = 0.5
# Never raise it more than this, or a silent recording would become loud hiss.
MAX_BOOST = 20.0

# The song fades in and out this fast, so it never clicks.
FADE_S = 0.01

# Slow down this much extra song on each side, then cut it off, because the
# edges of slowed sound are less clean.
EXTRA_S = 0.5


def mix_take(
    store: SongStore,
    song_id: str,
    take_id: int,
    way_to_listen: str,
    player_volume: float = 1.0,
) -> tuple[np.ndarray, int]:
    """One take, ready to play, as (audio, sample rate).

    player_volume makes the player louder or quieter next to the song.
    """
    if way_to_listen not in WAYS_TO_LISTEN:
        raise ValueError(f"Choose one of {WAYS_TO_LISTEN}, got {way_to_listen}")
    take = find_take(store.read_takes(song_id), take_id)
    guitar, sample_rate = soundfile.read(
        str(store.take_path(song_id, take_id)), dtype="float32", always_2d=True
    )
    mix = _even_out(guitar) * player_volume
    if way_to_listen != JUST_ME:
        song = _song_under(
            store, song_id, take, way_to_listen, len(guitar), sample_rate
        )
        mix = mix + song
    return _turn_down_if_too_loud(mix), sample_rate


def take_layers(
    store: SongStore, song_id: str, take_id: int, way_to_listen: str
) -> tuple[np.ndarray, np.ndarray | None, int]:
    """The two sounds of a take, as (player, song, sample rate).

    Added together they are the same as mix_take. Apart, the player's volume can
    change while it plays. The song is None when only the player is heard.
    """
    player, sample_rate = mix_take(store, song_id, take_id, JUST_ME)
    if way_to_listen == JUST_ME:
        return player, None, sample_rate
    take = find_take(store.read_takes(song_id), take_id)
    song = _song_under(store, song_id, take, way_to_listen, len(player), sample_rate)
    # Loud enough to crackle with the player at full volume, or without them.
    peak = max(
        1.0,
        float(np.abs(player + song).max(initial=0.0)),
        float(np.abs(song).max(initial=0.0)),
    )
    return player / peak, song / peak, sample_rate


def loudness_bars(
    store: SongStore, song_id: str, take_id: int, count: int = 90
) -> dict[str, list[float]]:
    """How loud the band, the song's guitar and the player are, to draw as bars.

    Each is a list of numbers from 0 to 1, spread evenly over the take. The song is
    read at its own speed, so this is quick even for a slowed take.
    """
    take = find_take(store.read_takes(song_id), take_id)
    guitar, sample_rate = soundfile.read(
        str(store.take_path(song_id, take_id)), dtype="float32", always_2d=True
    )
    bar_s = len(guitar) / sample_rate / count
    player = [_loudness(part) for part in np.array_split(guitar, count)]
    band = _song_loudness(
        store.backing_path(song_id, take["target"]), take, bar_s, count
    )
    everything = _song_loudness(store.mix_path(song_id), take, bar_s, count)
    # The full song is the band plus the guitar, so what is left over is the guitar.
    song_guitar = [max(0.0, a**2 - b**2) ** 0.5 for a, b in zip(everything, band)]
    return {
        "band": _from_0_to_1(band),
        "song_guitar": _from_0_to_1(song_guitar),
        "player": _from_0_to_1(player),
    }


def _song_loudness(path: Path, take: dict, bar_s: float, count: int) -> list[float]:
    """How loud a file of the song is during each bar. Silent while it waited."""
    sample_rate = soundfile.info(str(path)).samplerate
    bars = []
    for i in range(count):
        at_s = i * bar_s
        middle_s = at_s + bar_s / 2
        loudness = 0.0
        for piece in take["pieces"]:
            if piece["at_s"] <= middle_s < piece["at_s"] + piece["length_s"]:
                speed = piece["speed_pct"] / 100
                song_s = piece["song_s"] + (at_s - piece["at_s"]) * speed
                samples = max(1, round(bar_s * speed * sample_rate))
                loudness = _loudness(
                    _read_padded(path, round(song_s * sample_rate), samples)
                )
        bars.append(loudness)
    return bars


def _loudness(audio: np.ndarray) -> float:
    """The average loudness of some sound."""
    return float(np.sqrt(np.mean(np.square(audio)))) if audio.size else 0.0


def _from_0_to_1(bars: list[float]) -> list[float]:
    """The bars with the loudest one at 1."""
    loudest = max(bars, default=0.0)
    return [round(bar / loudest, 3) if loudest > 0 else 0.0 for bar in bars]


def _even_out(guitar: np.ndarray) -> np.ndarray:
    """Bring the player to the same level, whatever mic or cable was used."""
    if not guitar.size:
        return guitar
    # Not the single loudest sample, which could be a bump against the mic.
    loud = float(np.percentile(np.abs(guitar), 99.5))
    boost = min(MAX_BOOST, PLAYER_LEVEL / loud) if loud > 0 else 1.0
    return guitar * boost


def _turn_down_if_too_loud(audio: np.ndarray) -> np.ndarray:
    """Make the sound quieter if its loudest moment would crackle."""
    peak = float(np.abs(audio).max(initial=0.0))
    return audio / peak if peak > 1.0 else audio


def _song_under(
    store: SongStore,
    song_id: str,
    take: dict,
    way_to_listen: str,
    length: int,
    sample_rate: int,
) -> np.ndarray:
    """The song as it goes with the take: the right parts, at the right moments."""
    backing_path = store.backing_path(song_id, take["target"])
    if way_to_listen == BAND:
        return _lay_out(backing_path, take["pieces"], length, sample_rate)

    song_path = store.mix_path(song_id)
    if soundfile.info(str(song_path)).samplerate == sample_rate:
        return _lay_out(song_path, take["pieces"], length, sample_rate)
    # An imported WAV keeps its own sample rate, which can differ from the backing's.
    with tempfile.TemporaryDirectory() as folder:
        converted = Path(folder) / "song.wav"
        convert_to_wav(song_path, converted, sample_rate)
        return _lay_out(converted, take["pieces"], length, sample_rate)


def _lay_out(
    path: Path, pieces: list[dict], length: int, sample_rate: int
) -> np.ndarray:
    """Put each piece of the song at its place in the take, with silence between."""
    song = np.zeros((length, soundfile.info(str(path)).channels), dtype=np.float32)
    for piece in pieces:
        first = round(piece["at_s"] * sample_rate)
        wanted = min(round(piece["length_s"] * sample_rate), length - first)
        if wanted > 0:
            part = _read_part(
                path, piece["song_s"], wanted, piece["speed_pct"], sample_rate
            )
            song[first : first + wanted] = _fade_edges(part, sample_rate)
    return song


def _read_part(
    path: Path, song_s: float, wanted: int, speed_pct: int, sample_rate: int
) -> np.ndarray:
    """This many samples of the song at this speed, starting at song_s."""
    first = round(song_s * sample_rate)
    if speed_pct == 100:
        return _read_padded(path, first, wanted)

    extra = round(EXTRA_S * sample_rate)
    song_samples = round(wanted * speed_pct / 100)
    part = _read_padded(path, first - extra, song_samples + 2 * extra)
    slowed = slow_down(part, sample_rate, speed_pct)
    skip = round(extra * 100 / speed_pct)
    return slowed[skip : skip + wanted]


def _read_padded(path: Path, first: int, count: int) -> np.ndarray:
    """Samples of a file, with silence for any before its start or after its end."""
    total = soundfile.info(str(path)).frames
    start = min(max(first, 0), total)
    stop = min(max(first + count, start), total)
    audio, _sample_rate = soundfile.read(
        str(path), start=start, stop=stop, dtype="float32", always_2d=True
    )
    before = min(count, max(0, -first))
    return np.pad(audio, ((before, count - before - len(audio)), (0, 0)))


def _fade_edges(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    """Fade in and out very quickly, so the sound does not click."""
    fade = min(len(audio) // 2, round(FADE_S * sample_rate))
    if fade == 0:
        return audio
    faded = audio.copy()
    ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)[:, None]
    faded[:fade] *= ramp
    faded[-fade:] *= ramp[::-1]
    return faded


# ── trying it without a screen ───────────────────────────────────────────


def _print_takes(takes: list[dict]) -> None:
    """List the recordings of a song, with a star by the ones that are kept."""
    if not takes:
        print("No recordings of this song yet.")
    for take in takes:
        star = "*" if take["starred"] else " "
        print(
            f"{star} {take['take_id']:>3}  {take['played_at'][:16].replace('T', ' ')}  "
            f"{take['start_s']:.0f} to {take['end_s']:.0f} s  "
            f"{take['speed_pct']}% speed  {take['hit_pct']:.0f}% hit"
        )


def main(argv: list[str] | None = None) -> int:
    """The command line for listing, mixing, starring, and deleting recordings."""
    parser = argparse.ArgumentParser(description="Listen back to recorded practice.")
    parser.add_argument("song_id")
    parser.add_argument("--songs", default="songs", help="where songs are kept")
    parser.add_argument("--take", type=int, help="number of the recording")
    parser.add_argument("--hear", choices=WAYS_TO_LISTEN, default=BAND)
    parser.add_argument("--volume", type=float, default=1.0, help="how loud you are")
    parser.add_argument("--save", type=Path, help="save it as this WAV file")
    change = parser.add_mutually_exclusive_group()
    change.add_argument("--star", action="store_true", help="keep this recording")
    change.add_argument("--unstar", action="store_true")
    change.add_argument("--delete", action="store_true")
    args = parser.parse_args(argv)

    if args.save and not args.save.absolute().parent.is_dir():
        print(f"There is no folder {args.save.parent} to save in")
        return 1
    store = SongStore(args.songs)
    if args.take is None:
        _print_takes(store.read_takes(args.song_id)["takes"])
        return 0
    try:
        if args.star or args.unstar:
            store.star_take(args.song_id, args.take, starred=args.star)
        elif args.delete:
            store.delete_take(args.song_id, args.take)
        elif args.save:
            audio, sample_rate = mix_take(
                store, args.song_id, args.take, args.hear, args.volume
            )
            soundfile.write(str(args.save), audio, sample_rate)
            print(f"Saved {args.save}")
        else:
            parser.error("add --save, --star, --unstar, or --delete")
    except KeyError as problem:
        print(problem.args[0])
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
