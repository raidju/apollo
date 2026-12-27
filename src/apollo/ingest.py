"""Adds a song to the library: copies or converts the file, and writes its song.json.

Whatever the file type, the rest of the app only ever sees mix.wav.
"""

from __future__ import annotations

import hashlib
import pathlib
import shutil
import subprocess

import soundfile

from apollo.store import SongStore

_WAV_FORMATS = {".wav"}
_CONVERTIBLE_FORMATS = {".mp3", ".mp4", ".m4a", ".flac", ".ogg", ".aac"}


def ingest(source_path: str | pathlib.Path, store: SongStore) -> str:
    """Import a song file and return its song_id.

    Accepts WAV, MP3, MP4, and other common formats. Non-WAV files are
    decoded to 44.1 kHz stereo 16-bit WAV via the ffmpeg binary bundled
    with imageio-ffmpeg. WAV files are copied as-is.

    A file that was imported before keeps its title and its finished prep steps.
    """
    source_path = pathlib.Path(source_path)
    suffix = source_path.suffix.lower()

    if suffix not in _WAV_FORMATS | _CONVERTIBLE_FORMATS:
        raise ValueError(
            f"Apollo can't open {suffix or 'this kind of'} files. Use an MP3, WAV or MP4 file."
        )

    if not source_path.is_file():
        raise ValueError(f"{source_path.name} is not a file.")

    # song_id is the first 16 hex characters of the file's SHA-256 hash.
    # The same file always gets the same ID, so a second import has nothing to do.
    # song.json is written last, so if it exists the import was finished.
    try:
        song_id = _sha256_prefix(source_path)
    except OSError as error:
        raise ValueError(f"{source_path.name} can't be opened.") from error
    if store.song_path(song_id).exists():
        return song_id

    # Create the song directory (safe to call again if already exists).
    store.song_dir(song_id).mkdir(parents=True, exist_ok=True)
    try:
        duration_s = _copy_sound(source_path, store.mix_path(song_id))
    except (OSError, ValueError):
        # Don't leave a copy of a file that never became a song.
        shutil.rmtree(store.song_dir(song_id), ignore_errors=True)
        raise

    # Write the initial song.json with ingest marked done and the rest pending.
    song_data = {
        "schema_version": 1,
        "song_id": song_id,
        "title": source_path.stem,
        "duration_s": round(duration_s, 2),
        "low_note_mode": "drop",
        "stages": {
            "ingest": "done",
            "separate": "pending",
            "transcribe": {"guitar": "pending"},
            "chart": {"guitar": "pending"},
        },
        "error": None,
    }
    store.write_song(song_id, song_data)

    return song_id


def _copy_sound(source_path: pathlib.Path, mix_path: pathlib.Path) -> float:
    """Save the file's sound as mix.wav. Returns its length in seconds."""
    is_wav = source_path.suffix.lower() in _WAV_FORMATS
    if not is_wav or _is_surround(source_path):
        convert_to_wav(source_path, mix_path)
    else:
        shutil.copy2(source_path, mix_path)

    try:
        duration_s = soundfile.info(str(mix_path)).duration
    except soundfile.LibsndfileError as error:
        raise ValueError(f"{source_path.name} can't be read as audio.") from error
    if duration_s == 0:
        raise ValueError(f"{source_path.name} has no sound in it.")
    return duration_s


def _is_surround(path: pathlib.Path) -> bool:
    """True for a WAV with more than two channels.

    The separation only listens to the first two, so it would miss the middle speaker.
    """
    try:
        return soundfile.info(str(path)).channels > 2
    except soundfile.LibsndfileError:
        return False


def convert_to_wav(
    source_path: pathlib.Path, dest_path: pathlib.Path, sample_rate: int = 44100
) -> None:
    """Decode source_path to a stereo 16-bit WAV at dest_path."""
    import imageio_ffmpeg  # bundled ffmpeg binary — no system install needed

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(source_path),
            "-vn",  # strip video track (for MP4)
            "-ar",
            str(sample_rate),
            "-ac",
            "2",
            "-sample_fmt",
            "s16",
            str(dest_path),
        ],
        capture_output=True,
        # no console flash on Windows
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode != 0:
        # ffmpeg's own message is a page long, so it is only kept for the error trace.
        details = RuntimeError(result.stderr.decode(errors="replace"))
        raise ValueError(f"{source_path.name} can't be read as audio.") from details


def _sha256_prefix(path: pathlib.Path) -> str:
    """Return the first 16 hex chars of the SHA-256 hash of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]
