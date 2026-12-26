# User guide

How to install, run, and fix Apollo. For a two-minute overview, see the [README](../README.md).

- [Setup](#setup)
- [Running the app](#running-the-app)
- [Troubleshooting](#troubleshooting)

## Setup

You need [uv](https://docs.astral.sh/uv/) **0.12.19 or newer** installed first.

**Windows** — run this in PowerShell, then restart PowerShell:
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

**macOS** — run this in Terminal:
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then clone the repo and install:
```bash
git clone https://github.com/raidju/apollo.git
cd apollo
uv sync --locked
```

`--locked` ensures you get the exact same versions as everyone else. If `uv.lock` is out of date it will tell you instead of quietly changing versions.

### Install the ML dependencies (required for Prep)

Separation and transcription use Demucs and Basic Pitch, which live in a separate optional group so the app still loads on machines that don't need them. Install them with:

```bash
uv sync --locked --extra ml
```

> Running plain `uv sync --locked` later removes these packages. If prep stops working after that, run the command above again.

> **This step is required** if you want to prep songs (separate stems, generate charts). Without it, clicking "Prep selected" will fail with a "No module named 'torch'" error.

### Download the separation model (once, while online)

The model that splits out the guitar (about 55 MB) isn't part of the install. Download it once on each machine:

```bash
uv run python -m apollo.separate --download
```

After that, song prep never goes online, so it works with no internet. If you skip this step, the "Split instruments" step fails and `prep.log` shows `Separation model not downloaded`, along with the command above.


## Running the app

There are two windows for now. The **preview window** has every step: tuner, songs, and chart. The **new GUI** will replace it, and so far has the home menu and the tuner.

### Preview window

#### Option 1: double-click exe (Windows)

Build it once:
```powershell
uv sync --locked
Get-ChildItem -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
Remove-Item -Recurse -Force build -ErrorAction SilentlyContinue
uv run pyinstaller apollo.spec --distpath launch
```

That produces `launch/Apollo.exe` (~138 MB, single file, no console window). Double-click it to launch. You can move or copy it anywhere — it is self-contained.

> **Prep still needs the ML extras.** The exe bundles everything except torch and Demucs (too large). If you click "Prep selected" and it fails, see [Install the ML dependencies](#install-the-ml-dependencies-required-for-prep).

#### Option 2: run from source

```bash
uv run python -m apollo.dev_gui
```

Opens the same window directly from the source tree. Use this during development.

### Quick walkthrough of the preview window

1. **Tuner tab** — Click Start, play a note, see the note name and how many cents sharp or flat you are.
2. **Songs tab** — Click "Import song…" to load a WAV, MP3, or MP4 file. Select it in the list and click "Prep selected" to separate the stems and build the chart. Prep takes a few minutes; see [While prep runs](#while-prep-runs) below.
3. **Chart tab** — Once prep finishes, click "Open in Chart tab" on the Songs tab. Click "Play backing" to start the backing track and watch the play line move through the chart.

### Demo song

Our demo song is **"Blackbird" by The Beatles**. Use your own copy of the recording. Audio files are never committed, and the `songs/` folder is gitignored. Import it on the Songs tab and prep it like any other song.

### While prep runs

A progress bar appears at the top of the Songs tab with one block per step:

| Step | What it does | How long |
| --- | --- | --- |
| Split instruments | Separates the guitar from the rest of the band | The longest step, usually a few minutes |
| Find notes | Lists every note in the guitar track | Much quicker than splitting |
| Build chart | Cleans up the notes and picks a string and fret for each | A few seconds |

- The step that's running is blue, with a light stripe sliding across it so you can see the app is still working.
- Finished steps turn green with a ✓. A failed step turns red with a ✗.
- The line under the bar says which step is running (for example "Step 1 of 3") and how long prep has been going.
- When prep ends, it shows the total time or which step failed.

The bar shows which step is running, not a percentage. The prep steps don't report how far along they are, so the bar doesn't guess. You can keep using the Tuner tab while prep runs.

### New GUI (test build)

```bash
uv sync --locked
uv run python -m apollo ui
```

Opens the new pywebview window. The home menu has your songs on the left, the chosen song along the bottom, and tonight's plan on the right. The screens are plain HTML, CSS and JavaScript in `src/apollo/ui/web/`; the only Python they can call is `src/apollo/ui/api.py`.

| Key | What it does |
| --- | --- |
| Arrow keys, `Space` | Choose a song and play it |
| `Tab`, `Enter` | Reach and press any button |
| `T` | Open or close the tuner |
| `Esc` | Close what is open, or finish practicing |
| In practice: `Space`, `R`, `←`, `S` | Pause, restart, go back a bit, slow down |

`T`, `R` and `S` can be turned off in Settings. In practice, drag over the tab or press a numbered piece to loop it.

To work on the look without Python or a mic, open `src/apollo/ui/web/index.html` in Chrome or Edge. It uses the pretend songs, practice and tuner in `js/fake.js`. Add one of these to the address: `#no-songs` (before the first song), `#ask` (the recording question), or `#hands-free` (practice that waits). Which way the background shifts is set in `js/look.js`. On Linux, pywebview also needs GTK or Qt installed (see the pywebview docs).

#### Package the new GUI (Windows and Mac)

Each system has to build its own version:

```bash
uv sync --locked
uv run pyinstaller apollo-gui.spec --distpath launch --noconfirm
```

- **Windows:** open `launch/ApolloPreview/ApolloPreview.exe`. Keep the whole `ApolloPreview` folder together.
- **Mac:** open `launch/ApolloPreview.app` and allow the microphone when it asks.

While the app stays inside the project folder, it uses the project's `songs/` folder and the ML extras you installed. If you move it out, the home menu, importing and the tuner still work, but prep stops at the Split step because the ML extras are not bundled. Its songs then go in your user folder (`%LOCALAPPDATA%\Apollo` on Windows, `~/Library/Application Support/Apollo` on Mac).

GitHub also builds both versions after a change to the app: open the latest "Build app" run on the Actions tab and download the one you need. The apps are not signed, so unblock a download before opening it:

- **Windows:** right-click the zip, choose Properties, tick Unblock, then extract it.
- **Mac:** after extracting, run `xattr -dr com.apple.quarantine ApolloPreview.app` in Terminal.

To check a build, run it with `--self-check report.json`. It opens the window, tests the page, ffmpeg and audio libraries, writes the report, and closes.


## Troubleshooting

### The app won't start at all

**Missing Python or packages** — make sure you ran `uv sync --locked` from the project root. If you see an import error, run it again.

**TensorFlow error at install time** — your uv is too old. Upgrade it and re-run `uv sync --locked`:
```bash
uv self update
uv sync --locked
```

### "No module named 'torch'" when clicking Prep

The ML extras are not installed. Run:
```bash
uv sync --locked --extra ml
```

### Prep fails partway through

The progress bar on the Songs tab turns the failed step red, and the list's stage columns show it too. For details, open `prep.log` inside that song's folder in the app's store directory — it records each step and any error. The most common causes:

- **Separation fails** — `torch` or `demucs` not installed, or the separation model was never downloaded (see [Download the separation model](#download-the-separation-model-once-while-online)).
- **Crashes with "OpenBLAS error: Memory allocation" or "access violation"** — the computer ran out of memory. Close other apps, especially browsers, and try again.
- **Very short file** — files under about 10 seconds may not have enough audio for the model to work with.
- **Corrupted file** — try a different copy of the song.

### Audio device errors in the Tuner tab

- **Windows** — make sure your microphone is not disabled in Settings → System → Sound → Input.
- **macOS** — Terminal (or your IDE) needs microphone permission: System Settings → Privacy & Security → Microphone.

### The chart has a stray very high note (fret 12 and up)

Basic Pitch sometimes hears the ring of an open string two or three octaves up and reports it as a separate note. The chart step now removes these. A song prepped before that fix still has its old chart, so select it and click "Prep selected" again to rebuild it.

### The chart uses a different string than the real song

The chart picks the lowest fret that fits near your hand, so a note may land on a different string than the original recording uses. For example, in "Blackbird" some melody notes show on the high e string, while the real song plays them higher up the B string. The notes are the same pitch and still score correctly; only the fingering differs.

### The chart looks very short compared to the song length

The chart was most likely built from a stub or a very quiet recording. Re-import the song and run Prep again. The status bar on the Chart tab will warn you if the chart covers less than 30% of the backing track's length.
