# Status

## What works

- **Slow-down** — `src/apollo/stretch.py` makes a slowed copy of the backing track (50 to 90%) with the pitch kept. Hear it on any WAV file: `uv run python -m apollo.stretch IN.wav OUT.wav --speed 75`. Not on a screen yet. Tested in `tests/test_stretch.py`.
- **Sections and lessons** — `src/apollo/practice.py` turns a rough drag into a section that never cuts a note, and saves it as a named lesson with a speed and a chord setting. `stretch.prepare_clip` makes the audio and chart for looping it. Not on a screen yet. Tested in `tests/test_practice.py`.
- **Song parts** — `src/apollo/parts.py` splits a chart into parts of about 20 to 30 seconds, cut where the guitar is quiet for longest, and saves them so they can be renamed. The player can add their own. The parts have not been checked on a whole real song yet. Not on a screen yet. Tested in `tests/test_parts.py`.
- **Simpler chords** — `src/apollo/chords.py` turns every strum in a chart into its root note, or into a power chord (root and fifth). Single notes stay as they are. On the 180 GuitarSet recordings of strummed chords, using the notes the players really played, it finds the root of the written chord in 78% of strums for four of the players and 64% for the other two (always taking the lowest note gives 57% and 52%). Not on a screen yet. Tested in `tests/test_chords.py`.
- **Tuner** — live pitch detection (YIN algorithm), note name, cents sharp/flat, suggested guitar string. The display is smoothed so it stays steady: it averages the last 0.3 s, ignores the first moment of a pluck, holds the last note for 0.5 s when the sound fades, and shows whole cents. Tested in `tests/test_pitch_tuner.py` and `tests/test_tuner_steady.py`.
- **Song import** — WAV, MP3, MP4 accepted. Content-addressed by SHA-256 so importing the same file twice keeps its title and finished prep. Tested in `tests/test_import.py`.
- **Instrument separation** — Demucs `htdemucs_6s` on CPU, offline after one model download. Real code in `src/apollo/separate.py`. Requires `uv sync --extra ml` and `uv run python -m apollo.separate --download` once per machine.
- **Transcription** — Basic Pitch turns the isolated stem into a note list. Real code in `src/apollo/transcribe.py`. Requires ML extras. A held note that comes out in pieces is joined again unless a new pick can be heard in the audio (`src/apollo/held_notes.py`, tested in `tests/test_held_notes.py`).
- **Chart building** — all five architecture guarantees enforced (sorted, valid times, pitch arithmetic, no string overlaps, unplayable notes dropped) and tested in `tests/test_chart_guarantees.py`. Ghost-note filtering, octave-shift deduplication, and string/fret assignment are real implementations. One exception: a song with `low_note_mode` set to `shift` moves low notes up an octave instead of dropping them. The default is `drop`. Notes much quieter than the rest of their song are dropped as false.
- **Prep pipeline** — separate → transcribe → chart runs in a background process (`jobs.start_prep`). Updates `song.json` stages live so the Songs tab can show progress. Each step, and the reason if one fails, is written to `prep.log` in the song's folder. Tested end-to-end in `tests/test_prep.py`.
- **Chart display** — scrollable guitar tab (Tkinter canvas), color-coded by string, fret numbers shown.
- **Scoring a recording** — `uv run python -m apollo score CHART.json RECORDING.wav` finds every note played in a WAV file (`onsets` for single notes, `strums` for several strings at once), grades it against the chart (`scoring`: perfect, good, early, late, wrong_pitch, miss), and prints hit %, perfect %, average timing, and extra notes. `--latency-ms` removes a known audio delay; `--save` writes the full result as JSON. Runs faster than real time. Tested in `tests/test_onsets.py`, `tests/test_strums.py`, `tests/test_scoring.py`, `tests/test_playalong.py`.
- **Scoring accuracy on real guitar** — `uv run python -m apollo.benchmark.real_guitar` scores 120 recordings of real players from GuitarSet, where every note is written down. Each player's own notes are the chart, so every note should be a hit. On two players who were not used to tune the scoring (December 2026):

  | | Scored as a hit | Before `strums` | Hits on a chart one fret too high (should be near 0) |
  |---|---|---|---|
  | Single-note solos, 4,763 notes | 96.3% | 88.2% | 7.4% |
  | Strummed chords, 14,205 notes | 78.5% | 15.3% | 2.9% |

  Hearing one note of a chord counts for the whole chord. The recordings were made close to the guitar, with no backing track playing. The recordings are a 700 MB download and are not in the repo. GuitarSet is by Q. Xi, R. Bittner, J. Pauwels, X. Ye, and J. P. Bello (CC BY 4.0). Tested in `tests/test_real_guitar.py`.
- **Live play-along** — `uv run python -m apollo practice SONG_ID` plays the backing track, listens to the mic, and prints the score at the end. Stopping early only grades the notes that went by. It also prints how early or late the player usually was, and the command that corrects it. `src/apollo/live_practice.py` is what a screen will use. Tested in `tests/test_live_practice.py`.
- **Hands-free practice** — `uv run python -m apollo practice SONG_ID --hands-free` starts the song on the player's first note, waits when they stop, goes back a few seconds after several misses, and slows down when the same part goes wrong again. After a clean pass of that part, the speed comes back the next time it waits. A rest never counts as stopping, because it only waits when the chart had notes to play. The run is saved in the history with the first try at every note. Each part can be turned off or adjusted in `HandsFreeSettings` (`src/apollo/hands_free.py`). Not on a screen yet. Checked on 120 GuitarSet recordings (an hour of correct playing, players not used to adjust it): it never stopped a player who was still playing. It never went back during solos, and went back wrongly 12 times in 30 minutes of strummed chords. Tested in `tests/test_hands_free.py` and `tests/test_live_hands_free.py`.
- **Recorded guitar in place of the mic** — `uv run python -m apollo practice SONG_ID --recording GUITAR.wav` plays a recorded guitar out loud with the song and scores it live, for when the guitar or cable fails. It needs no mic, takes any common audio file, and lines the recording up with the song by itself. On 120 GuitarSet recordings moved by a random amount, that worked for all 60 solos and 41 of 60 strummed ones, and it never accepted the wrong song. Most of the others were refused with a message, and one was placed 0.4 s off. Works with `--hands-free` too. These runs are not saved in the history. Tested in `tests/test_recorded_guitar.py`.
- **Practice history** — every run of `python -m apollo practice` is saved in the song's `history.json` with its date, section, speed, and score. `src/apollo/history.py` works out each section's best score, the song's score, the last run, and accuracy by day. No screen shows them yet. Tested in `tests/test_history.py`.
- **Recording practice** — every run of `python -m apollo practice` saves the player's own sound, and each song keeps its 5 newest recordings plus any starred ones. `uv run python -m apollo.listen_back SONG_ID` lists them, and `--take 1 --hear full_song --save OUT.wav` mixes one to listen to: `full_song`, `just_me`, or `band` (original guitar taken out). `uv run python -m apollo record off` turns recording off. Not on a screen yet, and not tried with a real guitar. `just_me` needs headphones or a cable, or the mic also hears the song. Tested in `tests/test_takes.py`.
- **Latency setting** — `uv run python -m apollo latency 40` saves this computer's extra audio delay in `settings.json`. Tested in `tests/test_settings.py`.
- **Songs without a guitar** — when the guitar track is nearly silent, the chart is made from the track that holds the lead, such as a synth (`src/apollo/lead_track.py`).
- **Low tunings** — a song that keeps going below low E gets a chart in the matching tuning, from Eb standard down to Drop A (`src/apollo/tuning.py`). Setting `low_note_mode` to `shift` keeps standard tuning and moves the low notes up an octave instead.
- **Genre benchmark** — `uv run python -m apollo.benchmark.run` makes 11 short original clips in different styles (rock, downtuned metal, trance, chiptune and more) with known notes, runs them through the real prep code, and prints how many notes came out right. Needs the ML extras and the separation model. Scoring and clips are tested in `tests/test_benchmark.py`; rules checked on random notes are in `tests/test_note_rules.py`.
- **Backing track playback** — plays from the Chart tab with an animated play line and per-note highlight.
- **Windows exe** — PyInstaller build via `apollo.spec` produces `launch/Apollo.exe`.
- **Automatic checks** — every pull request, and every push to `main` or a `ryoko/` branch, runs the tests on Windows and an Apple Silicon Mac, plus a code check with Ruff (`.github/workflows/tests.yml`).

## What's next

- **Slow-down and looping screens** — the logic is done; the controls to pick a speed, drag a section, and open a lesson are not built.
- **Play-along screen** — live scoring works from the command line but has no screen yet. "Score my playing" in the old Chart tab stays disabled.
- **Real-guitar check** — scoring has been checked on recordings of real guitars, but live play-along has not been tried with a guitar, a mic, and headphones.
- **Hands-free practice with a real guitar** — tried on recordings only. It needs headphones or a cable: through speakers, the mic hears the song and may not notice the player stopping.
- **Automatic calibration** — the latency setting is typed in by hand for now.
- **Finish the new GUI** — built with pywebview: HTML and CSS screens in a desktop window (`src/apollo/ui/`). It has the song shelf and the tuner so far. `python -m apollo` still opens the old tkinter window (`dev_gui.py`) until the new one can do everything.
- **First-open warm-up (new GUI)**: the app plays one hidden launch zoom at startup, under a plain cover for about 1.3 s, so the first song should open without a freeze. Not yet confirmed on a real PC.

## Known issues

- Parts are cut at quiet spots, not at the verse or chorus, and not always at the start of a bar. Beat finding with librosa was tried on 16 songs with written-down beats (December 2026): it got 53% of beats and 40% of bar starts right on average, which is too low to use.
- About 1 in 5 strummed chords played correctly is still not scored as a hit, and the weakest recording got 29%. Single notes are much more reliable.
- Note finding is still weakest on octave-down riffs, slow downtuned metal, and heavy electronic metal, mostly because separation mixes the guitar with the bass. The genre benchmark shows the current scores.
- On some very low guitar sounds (around Drop C and lower) the note finder hears an overtone, so an open low string can come out as a wrong, higher note.
- Very fast, unmuted picking of one low note on a heavily distorted guitar can be joined into a single long note.
- The tuner hears down to about 65 Hz, so it can't show the lowest string of a guitar tuned below Drop C. Practice scoring listens down to 50 Hz, which covers every tuning Apollo writes tabs in.
- Separating the same song twice gives slightly different notes, because Demucs starts at a random offset.
- There are two windows for now: the old tkinter preview and the new GUI (`python -m apollo ui`). Only the old one shows the tab.
- ML extras (torch, Demucs, Basic Pitch) must be installed separately with `uv sync --extra ml`. The exe bundles everything except these song-prep packages (too large to bundle).
- Separation model (~55 MB) must be downloaded once per machine while online; prep fails offline until this is done.
- Notes are not grouped into chords yet; `chord` is always empty in the chart.
- The automatic checks skip the 7 tests that need the ML extras, so song prep is only tested on a computer that has them installed.
- unconfirmed: the window, microphone, sound, and song prep on an Apple Silicon Mac. The automatic checks there cover only the code behind them.
