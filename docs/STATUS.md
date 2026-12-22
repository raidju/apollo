# Status

## What works

- **Tuner** — live pitch detection (YIN algorithm), note name, cents sharp/flat, suggested guitar string. All open-string, silence, noise, and display tests pass (`tests/test_pitch_tuner.py`).
- **Song import** — WAV, MP3, MP4 accepted. Content-addressed by SHA-256 so importing the same file twice does nothing. Tested in `tests/test_prep.py`.
- **Instrument separation** — Demucs `htdemucs_6s` on CPU, offline after one model download. Real code in `src/apollo/separate.py`. Requires `uv sync --extra ml` and `uv run python -m apollo.separate --download` once per machine.
- **Transcription** — Basic Pitch turns the isolated stem into a note list. Real code in `src/apollo/transcribe.py`. Requires ML extras.
- **Chart building** — all five architecture guarantees enforced (sorted, valid times, pitch arithmetic, no string overlaps, playable frets) and tested in `tests/test_chart_guarantees.py`. Ghost-note filtering, octave-shift deduplication, and string/fret assignment are real implementations.
- **Prep pipeline** — separate → transcribe → chart runs in a background process (`jobs.start_prep`). Updates `song.json` stages live so the Songs tab can show progress. Tested end-to-end in `tests/test_prep.py`.
- **Chart display** — scrollable guitar tab (Tkinter canvas), color-coded by string, fret numbers shown.
- **Scoring a recording** — `uv run python -m apollo score CHART.json RECORDING.wav` finds every note played in a WAV file (`onsets`), grades it against the chart (`scoring`: perfect, good, early, late, wrong_pitch, miss), and prints hit %, perfect %, average timing, and extra notes. `--latency-ms` removes a known audio delay; `--save` writes the full result as JSON. Runs about 10× faster than real time. Tested in `tests/test_onsets.py`, `tests/test_scoring.py`, `tests/test_playalong.py`.
- **Live play-along** — `uv run python -m apollo practice SONG_ID` plays the backing track, listens to the mic, and prints the score at the end. Stopping early only grades the notes that went by. It also prints how early or late the player usually was, and the command that corrects it. `src/apollo/live_practice.py` is what a screen will use. Tested in `tests/test_live_practice.py`.
- **Latency setting** — `uv run python -m apollo latency 40` saves this computer's extra audio delay in `settings.json`. Tested in `tests/test_settings.py`.
- **Backing track playback** — plays from the Chart tab with an animated play line and per-note highlight.
- **Windows exe** — PyInstaller build via `apollo.spec` produces `launch/Apollo.exe`.

## What's next

- **Play-along screen** — live scoring works from the command line but has no screen yet. "Score my playing" in the old Chart tab stays disabled.
- **Real-guitar check** — live scoring has been tested with a simulated sound card and a loopback, not yet with a guitar, a mic, and headphones.
- **Automatic calibration** — the latency setting is typed in by hand for now.
- **Section looping** — not started.
- **Final UI framework** — current GUI is `dev_gui.py` (tkinter), marked temporary in the source. README says "UI framework: not chosen yet."

## Known issues

- UI is a temporary tkinter preview; production framework not chosen.
- ML extras (torch, Demucs, Basic Pitch) must be installed separately with `uv sync --extra ml`. The exe bundles everything except torch and Demucs (too large to bundle).
- Separation model (~55 MB) must be downloaded once per machine while online; prep fails offline until this is done.
- unconfirmed: behaviour on Apple Silicon Mac — no CI runs against macOS.
