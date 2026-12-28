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

> **This step is required** if you want to prep songs (separate stems, generate charts). Without it, preparing a song stops at "Separating the guitar" with "The song preparation tools aren't installed on this computer."

### Download the separation model (once, while online)

The model that splits out the guitar (about 55 MB) isn't part of the install. Download it once on each machine:

```bash
uv run python -m apollo.separate --download
```

After that, song prep never goes online, so it works with no internet. If you skip this step, the "Separating the guitar" step fails and `prep.log` shows `Separation model not downloaded`, along with the command above.


## Running the app

After [Setup](#setup), open Apollo with:

```bash
uv run python -m apollo ui
```

### First practice

1. **Add a song.** Click "Add a sample song" for a short song that can be played right away, or "Add songs" and pick one or more files, such as an MP3, WAV, or MP4. Apollo prepares it by itself, which takes a few minutes. See [While a song is prepared](#while-a-song-is-prepared).
2. **Tune.** Click "Tuner", or press `T`, and play one string at a time. It shows the note and how sharp or flat it is.
3. **Play.** Choose the song and press "Play" to start the part Apollo suggests, or click any part along the bottom. "All parts" opens the song, where you can also change the chords or play from the start.
4. **Set up the guitar.** This opens by itself before the first practice, and later from Settings. Play a few notes and choose the input that moves. Then play a note on each of 8 clicks, so Apollo can measure this computer's audio delay.
5. **Choose if Apollo records.** Recording is off until you say yes. You can change it in Settings.
6. **Finish.** Press `Esc` to stop and see the results, with the notes that were early, on time, late, or missed. From there you can play again, loop the hardest section, or listen back if the run was recorded.

Wear headphones if you can, so the mic hears the guitar and not the song.

### The screens

| Screen | What it is for |
| --- | --- |
| Songs | The home menu: your songs on the left, the chosen song and its parts along the bottom, and tonight's plan on the right |
| An open song | Its parts as columns, each filled up to its best score, with recordings and accuracy over time. Click a part to choose it. The bar along the bottom then plays it, adds it to the plan, or renames it |
| Practice | The scrolling tab, with speed, pause, restart, and go back. Drag over the tab or press a numbered piece to loop it. Hear it plays the song's own guitar |
| Lesson plan | The parts to work on. Apollo picks them until you change the plan. Choose a part to move or remove it |
| Achievements | What you have earned, and the launch animation each one unlocks |
| Settings | Guitar input, timing, recording, hands-free practice, shortcut keys, and privacy |
| Appearance | Opens from Settings. The home menu (a song list or big songs), the launch animation, and background motion. Any launch can be previewed, even a locked one |

### Keys

| Key | What it does |
| --- | --- |
| Arrow keys, `Space` | Choose a song and play it |
| `Tab`, `Enter` | Reach and press any button |
| `T` | Open or close the tuner |
| `Esc` | Close what is open, or finish practicing |
| In practice: `Space`, `R`, `←`, `S` | Pause, restart, go back, slow down |
| In practice: `H`, `L` | Hear it with the song's guitar, loop the hardest section or go back to the whole part |

`T`, `R`, `S`, `H` and `L` can be turned off with "Shortcut keys" in Settings.

### While a song is prepared

Open the song to see its four steps, with a progress bar along the bottom:

| Step | What it does | How long |
| --- | --- | --- |
| Copying your file | Converts it to a standard WAV file | A few seconds |
| Separating the guitar | Splits the guitar from the rest of the band | The longest step, usually a few minutes |
| Finding the notes | Lists every note in the guitar track | Much quicker than separating |
| Writing the tab | Cleans up the notes and picks a string and fret for each | A few seconds |

The time left shows once the first piece of the song is separated. You can play other songs or set up your guitar in the meantime. Songs are prepared one at a time. If you close Apollo too early, it continues the next time it opens. If a step fails, open the song and press "Try again".

### Demo song

Our demo song is **"Blackbird" by The Beatles**. Use your own copy of the recording. Audio files are never committed, and the `songs/` folder is gitignored.

### Work on the screens

The screens are plain HTML, CSS and JavaScript in `src/apollo/ui/web/`, shown in a window by pywebview. The only Python they can call is `src/apollo/ui/api.py`.

To try them without Python or a mic, open `src/apollo/ui/web/index.html` in Chrome or Edge. It uses the pretend songs, practice and tuner in `js/fake.js`. Add one of these to the address: `#no-songs` (before the first song), `#ask` (the recording question), `#hands-free` (practice that waits), `#new-guitar` (the guitar setup), or `#no-input` (no mic found). Which way the background shifts is set in `js/look.js`. On Linux, pywebview also needs GTK or Qt installed (see the pywebview docs).

### Package the app (Windows and Mac)

Each system has to build its own version:

```bash
uv sync --locked
uv run pyinstaller apollo-gui.spec --distpath launch --noconfirm
```

The first command removes the ML extras. Install them again afterward with `uv sync --locked --extra ml`.

- **Windows:** open `launch/ApolloPreview/ApolloPreview.exe`. Keep the whole `ApolloPreview` folder together.
- **Mac:** open `launch/ApolloPreview.app` and allow the microphone when it asks.

While the app stays inside the project folder, it uses the project's `songs/` folder and the ML extras you installed. If you move it out, everything works except preparing new songs. That stops at "Separating the guitar", because the ML extras are not bundled. Its songs then go in your user folder (`%LOCALAPPDATA%\Apollo` on Windows, `~/Library/Application Support/Apollo` on Mac).

GitHub also builds both versions after a change to the app: open the latest "Build app" run on the Actions tab and download the one you need. The apps are not signed, so unblock a download before opening it:

- **Windows:** right-click the zip, choose Properties, tick Unblock, then extract it.
- **Mac:** after extracting, run `xattr -dr com.apple.quarantine ApolloPreview.app` in Terminal.

To check a build, run it with `--self-check report.json`. It opens the window, tests the page, ffmpeg and audio libraries, writes the report, and closes.

### The older preview window

Before the current screens, Apollo had a simpler window with three tabs: Tuner, Songs, and Chart. It stays until the new window has been tried with a real guitar. It has no scoring. Open it with:

```bash
uv run python -m apollo.dev_gui
```

Import and prepare a song on the Songs tab, then click "Open in Chart tab" and "Play backing" to see the tab move with the music.

To build it as one Windows file, `launch/Apollo.exe`, run this in PowerShell. It needs the ML extras for preparing songs, like the packaged app above:

```powershell
uv sync --locked
Get-ChildItem -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
Remove-Item -Recurse -Force build -ErrorAction SilentlyContinue
uv run pyinstaller apollo.spec --distpath launch
```


## Troubleshooting

### The app won't start at all

**Missing Python or packages** — make sure you ran `uv sync --locked` from the project root. If you see an import error, run it again.

**TensorFlow error at install time** — your uv is too old. Upgrade it and re-run `uv sync --locked`:
```bash
uv self update
uv sync --locked
```

### "The song preparation tools aren't installed on this computer"

The ML extras are not installed. Run:
```bash
uv sync --locked --extra ml
```

### Preparing a song fails partway through

Open the song to see which step stopped and why, and press "Try again" once it's fixed. For details, open `prep.log` in that song's folder. Settings → Privacy shows where the songs are kept. The most common causes:

- **Separation fails** — `torch` or `demucs` not installed, or the separation model was never downloaded (see [Download the separation model](#download-the-separation-model-once-while-online)).
- **Crashes with "OpenBLAS error: Memory allocation" or "access violation"** — the computer ran out of memory. Close other apps, especially browsers, and try again.
- **"Apollo found no guitar notes in this song"** — the song has no guitar or other lead that Apollo can write a tab for. Try another song.
- **Very short file** — files under about 10 seconds may not have enough audio for the model to work with.
- **Corrupted file** — try a different copy of the song.

### There is no guitar or mic

Press "Play without scores" before the first practice. The song and the tab play as usual, and "Hear it" plays the guitar part. Nothing is graded or saved.

### Apollo can't hear the guitar

Open Settings and press "Change" next to "Guitar input". Play a few notes and choose the input that moves. If you just plugged something in, press "Look again". If nothing moves:

- **Windows** — make sure your microphone is not disabled in Settings → System → Sound → Input.
- **macOS** — Terminal (or your IDE) needs microphone permission: System Settings → Privacy & Security → Microphone.

### The chart has a stray very high note (fret 12 and up)

Basic Pitch sometimes hears the ring of an open string two or three octaves up and reports it as a separate note. The chart step now removes these. A song prepped before that fix still has its old chart, so remove it and add it again to rebuild it. This also deletes its scores and recordings.

### The chart uses a different string than the real song

The chart picks the lowest fret that fits near your hand, so a note may land on a different string than the original recording uses. For example, in "Blackbird" some melody notes show on the high e string, while the real song plays them higher up the B string. The notes are the same pitch and still score correctly; only the fingering differs.

### The tab looks very short compared to the song

The guitar may be very quiet in the recording, or missing for most of the song. Try a different recording of it.
