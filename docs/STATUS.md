# Status

## What works

- **Tuner** — live pitch detection (YIN algorithm), note name, cents sharp/flat, suggested guitar string. All open-string, silence, noise, and display tests pass (`tests/test_pitch_tuner.py`).
- **Song import** — WAV, MP3, MP4 accepted. Content-addressed by SHA-256 so importing the same file twice does nothing. Tested in `tests/test_prep.py`.
- **Instrument separation** — Demucs `htdemucs_6s` on CPU, offline after one model download. Real code in `src/apollo/separate.py`. Requires `uv sync --extra ml` and `uv run python -m apollo.separate --download` once per machine.
- **Transcription** — Basic Pitch turns the isolated stem into a note list. Real code in `src/apollo/transcribe.py`. Requires ML extras.
- **Chart building** — all five architecture guarantees enforced (sorted, valid times, pitch arithmetic, no string overlaps, unplayable notes dropped) and tested in `tests/test_chart_guarantees.py`. Ghost-note filtering, octave-shift deduplication, and string/fret assignment are real implementations. One exception: a song with `low_note_mode` set to `shift` moves low notes up an octave instead of dropping them. The default is `drop`.
- **Prep pipeline** — separate → transcribe → chart runs in a background process (`jobs.start_prep`). Updates `song.json` stages live so the Songs tab can show progress. Tested end-to-end in `tests/test_prep.py`.
- **Chart display** — scrollable guitar tab (Tkinter canvas), color-coded by string, fret numbers shown.
- **Scoring a recording** — `uv run python -m apollo score CHART.json RECORDING.wav` finds every note played in a WAV file (`onsets`), grades it against the chart (`scoring`: perfect, good, early, late, wrong_pitch, miss), and prints hit %, perfect %, average timing, and extra notes. `--latency-ms` removes a known audio delay; `--save` writes the full result as JSON. Runs about 10× faster than real time. Tested in `tests/test_onsets.py`, `tests/test_scoring.py`, `tests/test_playalong.py`.
- **Genre benchmark** — `uv run python -m apollo.benchmark.run` makes 11 short original clips in different styles (rock, downtuned metal, trance, chiptune and more) with known notes, runs them through the real prep code, and prints how many notes came out right. Needs the ML extras and the separation model. Scoring and clips are tested in `tests/test_benchmark.py`; rules checked on random notes are in `tests/test_note_rules.py`.
- **Backing track playback** — plays from the Chart tab with an animated play line and per-note highlight.
- **Windows exe** — PyInstaller build via `apollo.spec` produces `launch/Apollo.exe`.
- **Automatic checks** — every pull request, and every push to `main` or a `ryoko/` branch, runs the tests on Windows and an Apple Silicon Mac, plus a code check with Ruff (`.github/workflows/tests.yml`).

## What's next

- **Live play-along scoring** — the "Score my playing" button in the Chart tab is still disabled. Next: `audio_io` plays the backing track and records at the same time, then the button and a results screen.
- **Calibration** — latency measurement for fair timing. `src/apollo/settings.py` does not exist yet. A manual latency slider comes first.
- **Section looping** — not started.
- **Final UI framework** — current GUI is `dev_gui.py` (tkinter), marked temporary in the source. README says "UI framework: not chosen yet."

## Known issues

- Note finding is weak outside clean guitar parts. Measured by the genre benchmark: fast repeated notes are merged into one, chords lose their octave notes, notes below low E are dropped, and a synth lead is missed because only the guitar track is charted. The first three are marked as expected failures in `tests/test_note_rules.py`.
- Separating the same song twice gives slightly different notes, because Demucs starts at a random offset.
- UI is a temporary tkinter preview; production framework not chosen.
- ML extras (torch, Demucs, Basic Pitch) must be installed separately with `uv sync --extra ml`. The exe bundles everything except these song-prep packages (too large to bundle).
- Separation model (~55 MB) must be downloaded once per machine while online; prep fails offline until this is done.
- Notes are not grouped into chords yet; `chord` is always empty in the chart.
- The automatic checks skip the 7 tests that need the ML extras, so song prep is only tested on a computer that has them installed.
- unconfirmed: the window, microphone, sound, and song prep on an Apple Silicon Mac. The automatic checks there cover only the code behind them.
