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
- **Slow-down** — `src/apollo/stretch.py` makes a slowed copy of the backing track (50 to 90%) with the pitch kept. Hear it on any WAV file: `uv run python -m apollo.stretch IN.wav OUT.wav --speed 75`. Not on a screen yet. Tested in `tests/test_stretch.py`.
- **Sections and lessons** — `src/apollo/practice.py` turns a rough drag into a section that never cuts a note, and saves it as a named lesson with a speed and a history of passes. `stretch.prepare_clip` makes the audio and chart for looping it. Not on a screen yet. Tested in `tests/test_practice.py`.
- **Backing track playback** — plays from the Chart tab with an animated play line and per-note highlight.
- **Windows exe** — PyInstaller build via `apollo.spec` produces `launch/Apollo.exe`.

## What's next

- **Live play-along scoring** — the "Score my playing" button in the Chart tab is still disabled. Next: `audio_io` plays the backing track and records at the same time, then the button and a results screen.
- **Calibration** — latency measurement for fair timing. `src/apollo/settings.py` does not exist yet. A manual latency slider comes first.
- **Slow-down and looping screens** — the logic is done; the controls to pick a speed, drag a section, and open a lesson are not built.
- **Final UI framework** — current GUI is `dev_gui.py` (tkinter), marked temporary in the source. README says "UI framework: not chosen yet."

## Known issues

- UI is a temporary tkinter preview; production framework not chosen.
- ML extras (torch, Demucs, Basic Pitch) must be installed separately with `uv sync --extra ml`. The exe bundles everything except torch and Demucs (too large to bundle).
- Separation model (~55 MB) must be downloaded once per machine while online; prep fails offline until this is done.
- unconfirmed: behaviour on Apple Silicon Mac — no CI runs against macOS.
