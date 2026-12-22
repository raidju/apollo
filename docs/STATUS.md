# Status

## What works

- **Tuner** — live pitch detection (YIN algorithm), note name, cents sharp/flat, suggested guitar string. The display is smoothed so it stays steady: it averages the last 0.3 s, ignores the first moment of a pluck, holds the last note for 0.5 s when the sound fades, and shows whole cents. Tested in `tests/test_pitch_tuner.py` and `tests/test_tuner_steady.py`.
- **Song import** — WAV, MP3, MP4 accepted. Content-addressed by SHA-256 so importing the same file twice does nothing. Tested in `tests/test_prep.py`.
- **Instrument separation** — Demucs `htdemucs_6s` on CPU, offline after one model download. Real code in `src/apollo/separate.py`. Requires `uv sync --extra ml` and `uv run python -m apollo.separate --download` once per machine.
- **Transcription** — Basic Pitch turns the isolated stem into a note list. Real code in `src/apollo/transcribe.py`. Requires ML extras.
- **Chart building** — all five architecture guarantees enforced (sorted, valid times, pitch arithmetic, no string overlaps, unplayable notes dropped) and tested in `tests/test_chart_guarantees.py`. Ghost-note filtering, octave-shift deduplication, and string/fret assignment are real implementations. One exception: a song with `low_note_mode` set to `shift` moves low notes up an octave instead of dropping them. The default is `drop`.
- **Prep pipeline** — separate → transcribe → chart runs in a background process (`jobs.start_prep`). Updates `song.json` stages live so the Songs tab can show progress. Tested end-to-end in `tests/test_prep.py`.
- **Chart display** — scrollable guitar tab (Tkinter canvas), color-coded by string, fret numbers shown.
- **Scoring a recording** — `uv run python -m apollo score CHART.json RECORDING.wav` finds every note played in a WAV file (`onsets`), grades it against the chart (`scoring`: perfect, good, early, late, wrong_pitch, miss), and prints hit %, perfect %, average timing, and extra notes. `--latency-ms` removes a known audio delay; `--save` writes the full result as JSON. Runs about 10× faster than real time. Tested in `tests/test_onsets.py`, `tests/test_scoring.py`, `tests/test_playalong.py`.
- **Songs without a guitar** — when the guitar track is nearly silent, the chart is made from the track that holds the lead, such as a synth (`src/apollo/lead_track.py`).
- **Low tunings** — a song that keeps going below low E gets a chart in the matching tuning, from Eb standard down to Drop A (`src/apollo/tuning.py`). Setting `low_note_mode` to `shift` keeps standard tuning and moves the low notes up an octave instead.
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

- Note finding is still weakest on octave-down riffs, slow downtuned metal, and heavy electronic metal, mostly because separation mixes the guitar with the bass. The genre benchmark shows the current scores.
- A guitar tuned lower than Drop C is below what live pitch detection hears (about 65 Hz), so practice scoring can miss its lowest notes.
- Separating the same song twice gives slightly different notes, because Demucs starts at a random offset.
- UI is a temporary tkinter preview; production framework not chosen.
- ML extras (torch, Demucs, Basic Pitch) must be installed separately with `uv sync --extra ml`. The exe bundles everything except these song-prep packages (too large to bundle).
- Separation model (~55 MB) must be downloaded once per machine while online; prep fails offline until this is done.
- Notes are not grouped into chords yet; `chord` is always empty in the chart.
- The automatic checks skip the 7 tests that need the ML extras, so song prep is only tested on a computer that has them installed.
- unconfirmed: the window, microphone, sound, and song prep on an Apple Silicon Mac. The automatic checks there cover only the code behind them.
