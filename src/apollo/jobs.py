"""Runs song prep in the background, so the window never freezes.

Prep has three steps: separate, transcribe, and chart. They run in a process of
their own, and song.json always says how far they got. Importing the song
(ingest) comes first, and is done by whoever calls start_prep.
"""

from __future__ import annotations

import contextlib
import errno
import multiprocessing
import os
import pathlib
import subprocess
import sys

from apollo.paths import is_packaged, project_root
from apollo.prep_progress import PrepProgress
from apollo.store import SongStore

# Stops Windows opening a black console window while prep runs.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

DISK_FULL = "This computer's disk is full. Free some space, then try again."
OUT_OF_MEMORY = (
    "Song prep stopped before it finished. The computer may have run"
    " out of memory. Close other apps and try again."
)


class NoNotesError(ValueError):
    """There is nothing to play in this song. The message is for the player."""


def start_prep(
    song_id: str,
    target: str,
    store_root: pathlib.Path | str,
) -> multiprocessing.process.BaseProcess | _SubprocWrapper:
    """Start the prep pipeline in a background process and return it.

    The caller is responsible for calling .join() or polling .exitcode.
    store_root is passed as a plain Path (not a SongStore) so it
    serialises cleanly across the process boundary.

    When running as a frozen exe, spawns the venv Python directly via
    subprocess so it can import torch/demucs from the venv site-packages.
    """
    store_root = pathlib.Path(store_root)
    _clear_old_failure(song_id, target, SongStore(store_root))

    # Write a diagnostic line from the parent process so we can confirm
    # which path is taken even if the child crashes silently.
    log_path = store_root / song_id / "prep.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    ml_python = _find_ml_python()
    log_path.write_text(
        f"start_prep: frozen={getattr(sys, 'frozen', False)!r}"
        f"  ml_python={ml_python!r}\n",
        encoding="utf-8",
    )

    if ml_python:
        # Frozen exe: spawn the venv Python directly so it can import torch.
        # Use a bootstrap -c script that adds src/ to sys.path explicitly,
        # avoiding reliance on the editable-install -m apollo.jobs mechanism.
        src_dir = str(project_root() / "src")
        bootstrap = (
            "import sys, pathlib; "
            f"sys.path.insert(0, {src_dir!r}); "
            "from apollo.jobs import _run_prep; "
            f"_run_prep({song_id!r}, {target!r}, pathlib.Path({str(store_root)!r}))"
        )
        # Strip PyInstaller's temp dir from PATH before spawning. The frozen
        # exe adds _MEIPASS to PATH, and the subprocess inheriting that PATH
        # loads PyInstaller-bundled DLLs instead of system ones, which causes
        # torch's c10.dll initialization to fail with WinError 1114.
        env = os.environ.copy()
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            env["PATH"] = os.pathsep.join(
                p for p in env.get("PATH", "").split(os.pathsep) if p != meipass
            )
        log_file = open(log_path, "a", encoding="utf-8", buffering=1)
        proc = subprocess.Popen(
            [ml_python, "-c", bootstrap],
            stdout=log_file,
            stderr=log_file,
            env=env,
            creationflags=NO_WINDOW,
        )
        log_file.close()  # child has its own inherited handle
        return _SubprocWrapper(proc)

    # Always start from a clean process. Linux would otherwise copy this one,
    # and torch freezes in a copy if it has already run here. Windows and Mac
    # start a clean process by default.
    proc = multiprocessing.get_context("spawn").Process(
        target=_run_prep_with_log,
        args=(song_id, target, store_root, log_path),
        daemon=False,  # must not be a daemon so it can spawn child workers later
    )
    proc.start()
    return proc


class _SubprocWrapper:
    """Exposes the same .exitcode property as multiprocessing.Process."""

    def __init__(self, proc: subprocess.Popen) -> None:
        self._proc = proc

    @property
    def exitcode(self) -> int | None:
        """How the process ended (0 is success), or None while it still runs."""
        self._proc.poll()
        return self._proc.returncode

    def terminate(self) -> None:
        """Stop the process now."""
        self._proc.terminate()

    def join(self) -> None:
        """Wait until the process has ended."""
        self._proc.wait()


def _find_ml_python() -> str | None:
    """Return a Python executable that has the ML extras installed.

    When running frozen the child process re-enters the frozen exe, which
    never has torch. Use the project venv Python so the child gets a full
    site-packages with torch and demucs.
    Returns None when not frozen; ordinary multiprocessing behaviour is fine.
    Also returns None when the app was moved out of the project folder: prep
    then runs inside the app and its first step is marked failed, because
    the ML extras are not bundled.
    """
    root = project_root() if is_packaged() else None
    if root is None:
        return None
    for rel in [
        pathlib.Path(".venv") / "Scripts" / "python.exe",  # Windows
        pathlib.Path(".venv") / "bin" / "python",  # macOS/Linux
    ]:
        if (root / rel).exists():
            return str(root / rel)
    return None


def _run_prep_with_log(
    song_id: str, target: str, store_root: pathlib.Path, log_path: pathlib.Path
) -> None:
    """Run prep with everything it prints, including errors, added to prep.log."""
    with (
        open(log_path, "a", encoding="utf-8", buffering=1) as log_file,
        contextlib.redirect_stdout(log_file),
        contextlib.redirect_stderr(log_file),
    ):
        _run_prep(song_id, target, store_root)


def _run_prep(song_id: str, target: str, store_root: pathlib.Path) -> None:
    """Run separate → transcribe → chart inside the child process.

    Updates song.json before and after each step so the UI can show
    live progress. On any error, marks the failing stage as 'failed',
    saves the reason as the song's "error", and exits with a non-zero code.
    Steps that finished in an earlier try are not done again.
    """
    # Import here so the imports only happen inside the child process.
    from apollo.chart import build_chart
    from apollo.separate import separate
    from apollo.transcribe import transcribe

    store = SongStore(store_root)

    def write_tab() -> None:
        """The last step. A song with an empty tab would look ready to play."""
        if build_chart(song_id, target, store) == 0:
            raise NoNotesError("Apollo found no guitar notes in this song.")

    progress = PrepProgress(song_id, store)
    steps = [
        ("separate", lambda: separate(song_id, target, store, progress.finished), None),
        ("transcribe", lambda: transcribe(song_id, target, store), target),
        ("chart", write_tab, target),
    ]

    stages = store.read_song(song_id)["stages"]
    left = [step for step in steps if _state(stages, step[0], step[2]) != "done"]

    with progress:
        for stage_key, fn, sub in left or steps:
            try:
                _set_stage(song_id, stage_key, "running", store, sub=sub)
                print(f"[prep] {stage_key}: running", flush=True)
                progress.start_step(stage_key)
                fn()
                _set_stage(song_id, stage_key, "done", store, sub=sub)
                print(f"[prep] {stage_key}: done", flush=True)
            except Exception as exc:
                reason = explain_failure(exc)
                _set_stage(song_id, stage_key, "failed", store, sub=sub, error=reason)
                print(f"[prep] {stage_key}: failed — {exc!r}", flush=True)
                sys.exit(1)


def _state(stages: dict, stage: str, sub: str | None) -> str:
    """One step's state in song.json."""
    return stages[stage] if sub is None else stages[stage][sub]


def explain_failure(problem: Exception) -> str:
    """Say what went wrong and what to do, for the player. prep.log has the details."""
    from apollo.separate import ModelNotDownloadedError

    text = str(problem).lower()
    if isinstance(problem, (ModelNotDownloadedError, NoNotesError)):
        return str(problem)
    if isinstance(problem, ImportError):
        return (
            "The song preparation tools aren't installed on this computer."
            " The README says how to install them."
        )
    if isinstance(problem, OSError) and problem.errno == errno.ENOSPC:
        return DISK_FULL
    if isinstance(problem, MemoryError) or "not enough memory" in text:
        return OUT_OF_MEMORY
    return "Apollo could not finish preparing this song. Try again, or add it from another file."


def _clear_old_failure(song_id: str, target: str, store: SongStore) -> None:
    """Forget how the last prep ended, so a retry doesn't look failed while it runs.

    A step still marked "running" was cut off, for example when the app closed.
    Steps that finished stay done, because their files are still there.
    """
    data = store.read_song(song_id)
    stages = data["stages"]
    if stages["separate"] != "done":
        stages["separate"] = "pending"
    for stage in ("transcribe", "chart"):
        if stages[stage][target] != "done":
            stages[stage][target] = "pending"
    data["error"] = None
    store.write_song(song_id, data)


def mark_if_cut_off(song_id: str, target: str, store: SongStore) -> None:
    """Mark the unfinished step as failed. Call it once the prep process has ended.

    A process the system closes, such as when memory runs out, can't do it itself,
    and the song would look like it is still prepping forever.
    """
    stages = store.read_song(song_id)["stages"]
    steps = [
        ("separate", None, stages["separate"]),
        ("transcribe", target, stages["transcribe"][target]),
        ("chart", target, stages["chart"][target]),
    ]
    if any(state == "failed" for _stage, _sub, state in steps):
        return
    for stage, sub, state in steps:
        if state != "done":
            _set_stage(song_id, stage, "failed", store, sub=sub, error=OUT_OF_MEMORY)
            return


def _set_stage(
    song_id: str,
    stage: str,
    value: str,
    store: SongStore,
    sub: str | None = None,
    error: str | None = None,
) -> None:
    """Read song.json, update one stage value, write it back atomically.

    error is the reason a stage failed. Any other update clears the last one.
    """
    data = store.read_song(song_id)
    if sub is None:
        data["stages"][stage] = value
    else:
        # stages like transcribe and chart are dicts keyed by target name.
        data["stages"][stage][sub] = value
    data["error"] = error
    store.write_song(song_id, data)


if __name__ == "__main__":
    _run_prep(sys.argv[1], sys.argv[2], pathlib.Path(sys.argv[3]))
