"""Copies the parts of Apollo that the iPhone test app uses into iphone/src.

The iPhone app runs the same listening and scoring code as the computer app, so
nothing is written twice. Run this again after that code changes:

  uv run python iphone/copy_core.py

It also turns the sample song into WAV files, which an iPhone can play.
"""

from __future__ import annotations

import ast
import shutil
from pathlib import Path

import soundfile

IPHONE = Path(__file__).parent
APOLLO = IPHONE.parent / "src" / "apollo"
CORE = IPHONE / "src" / "apollo"
RESOURCES = IPHONE / "src" / "apollo_iphone" / "resources"

# These only need Python and NumPy.
MODULES = ("pitch", "onsets", "strums", "scoring", "tuner", "playalong")

# The rest of audio_io.py needs desktop sound libraries, so only these come along.
FROM_AUDIO_IO = ("FRAME_SIZE", "HOP_SIZE", "FrameSplitter")


def main() -> None:
    """Copy the code and the sample song."""
    shutil.rmtree(CORE, ignore_errors=True)
    CORE.mkdir(parents=True)
    # Apollo's own __init__.py opens the desktop app, so this one stays empty.
    (CORE / "__init__.py").write_text("", encoding="utf-8")
    for name in MODULES:
        shutil.copy(APOLLO / f"{name}.py", CORE)
    audio_io = (APOLLO / "audio_io.py").read_text(encoding="utf-8")
    (CORE / "audio_io.py").write_text(pick_parts(audio_io), encoding="utf-8")

    RESOURCES.mkdir(parents=True, exist_ok=True)
    song = APOLLO / "sample_song_files"
    shutil.copy(song / "chart.json", RESOURCES)
    for name in ("band", "guitar"):
        audio, sample_rate = soundfile.read(song / f"{name}.ogg")
        soundfile.write(RESOURCES / f"{name}.wav", audio, sample_rate, "PCM_16")
    print(f"Copied {len(MODULES) + 1} modules and the sample song.")


def pick_parts(source: str) -> str:
    """The parts of audio_io.py that work without desktop sound libraries."""
    parts = []
    for node in ast.parse(source).body:
        name = getattr(node, "name", None)
        if isinstance(node, ast.Assign):
            name = node.targets[0].id
        if name in FROM_AUDIO_IO:
            parts.append(ast.get_source_segment(source, node))
    if len(parts) != len(FROM_AUDIO_IO):
        raise SystemExit("audio_io.py has changed: check FROM_AUDIO_IO.")
    header = (
        '"""Copied from Apollo\'s audio_io.py by copy_core.py."""\n\n'
        "from __future__ import annotations\n\n"
        "from collections.abc import Iterator\n\n"
        "import numpy as np\n\n"
    )
    return header + "\n\n".join(parts) + "\n"


if __name__ == "__main__":
    main()
