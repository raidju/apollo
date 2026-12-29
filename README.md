# Apollo

Apollo is a desktop app for practicing guitar with your own songs. It turns a recording into a guitar tab and a backing track, listens while you play along, and scores each note for pitch and timing.

![Apollo's home menu, with the songs on the left, the chosen song and its parts along the bottom, and tonight's lesson plan on the right](docs/images/home.jpg)

![The practice screen, with the tab scrolling past the play line and correct notes turning green](docs/images/practice.jpg)

*Shown with sample songs.*


## Features

- **Song import:** makes a tab and a backing track from an audio file or an MP4 video
- **Sample song:** comes with Apollo and can be played right away
- **Scored practice:** grades each note as perfect, good, early, late, wrong, or missed
- **Practice tools:** loops any section, slows it to as little as 50% speed without changing the pitch, and simplifies chords
- **Hands-free mode:** starts when you play, waits when you stop, and goes back after repeated mistakes
- **Progress:** keeps best scores, accuracy over time, a lesson plan, and optional recordings of your playing
- **Tuner:** shows the nearest note and how sharp or flat it is
- **Guitar setup:** helps you choose the right input and measures the computer's audio delay

Songs and recordings stay on your computer. Once Apollo is installed, it works without an internet connection.


## How it works

```mermaid
flowchart LR
  subgraph PREP["Preparing a song (once)"]
    A["Import<br/>FFmpeg"] --> B["Separate instruments<br/>Demucs"] --> C["Find notes<br/>Basic Pitch"] --> D["Write the tab"]
  end
  subgraph LIVE["Practicing"]
    E["Play and listen"] --> F["Detect notes"] --> G["Score"] --> H["Show results"]
  end
  B -- "backing track" --> E
  D -- "tab" --> G
```

### Preparing a song

This runs once per song, in a background process, and usually takes a few minutes.

1. **Import.** FFmpeg converts the file to a standard WAV.
2. **Separate.** Demucs splits the song into guitar, bass, drums, vocals, piano, and everything else. The backing track is the full mix without the guitar.
3. **Find notes.** Basic Pitch lists the notes in the guitar track, with the start and end time of each one.
4. **Write the tab.** Apollo removes likely false notes, works out the tuning, and gives each note a string and fret that keep the hand from jumping around the neck.

If a song has no guitar, the tab is made from the track that carries the lead, such as a synth.

### Practicing

1. **Play and listen.** Apollo plays the backing track and records the guitar over one audio connection, so both share the same clock.
2. **Detect notes.** The YIN algorithm finds the pitch of single notes about 86 times a second. A second detector finds the notes in strummed chords.
3. **Score.** Each note is matched to the tab. A correct note within 50 ms is perfect, and within 100 ms is good. Hearing one correct note of a chord counts for the whole chord.
4. **Show results.** Apollo shows the score, the notes that were missed, and the section that needs the most work.

### Code layout

| Part | Code |
| --- | --- |
| Song preparation | [ingest.py](src/apollo/ingest.py), [separate.py](src/apollo/separate.py), [transcribe.py](src/apollo/transcribe.py), [note_filter.py](src/apollo/note_filter.py), [clean.py](src/apollo/clean.py), [chart.py](src/apollo/chart.py), [fingering.py](src/apollo/fingering.py) |
| Playback and recording | [audio_io.py](src/apollo/audio_io.py) |
| Pitch and note detection | [pitch.py](src/apollo/pitch.py), [onsets.py](src/apollo/onsets.py), [strums.py](src/apollo/strums.py) |
| Scoring | [scoring.py](src/apollo/scoring.py) |
| Practice sessions | [session.py](src/apollo/session.py), [hands_free.py](src/apollo/hands_free.py) |
| Saved files | [store.py](src/apollo/store.py) |
| Screens, in HTML, CSS, and JavaScript | [ui/web/](src/apollo/ui/web) |

The screens reach Python only through [ui/api.py](src/apollo/ui/api.py). [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) describes every module and file format.


## Libraries

Apollo is written in Python 3.12.

| Library | Used for |
| --- | --- |
| [Demucs](https://github.com/adefossez/demucs) | Separating a song into instruments, with a trained model |
| [PyTorch](https://pytorch.org/) | Running the Demucs model |
| [Basic Pitch](https://github.com/spotify/basic-pitch) | Finding the notes in the guitar track, with a trained model |
| [ONNX Runtime](https://onnxruntime.ai/) | Running the Basic Pitch model |
| [librosa](https://librosa.org/) | Resampling audio and measuring its loudness by frequency while finding notes |
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) | Converting imported files, with its own copy of FFmpeg |
| [sounddevice](https://python-sounddevice.readthedocs.io/) | Playing sound and recording the guitar |
| [soundfile](https://python-soundfile.readthedocs.io/) | Reading and writing WAV files |
| [python-stretch](https://pypi.org/project/python-stretch/) | Slowing songs down without changing the pitch |
| [NumPy](https://numpy.org/) | Audio math, including pitch and chord detection |
| [pywebview](https://pywebview.flowrl.com/) | Showing the HTML screens in a desktop window |

Development tools: [uv](https://docs.astral.sh/uv/) installs the locked library versions, [pytest](https://docs.pytest.org/) and [Hypothesis](https://hypothesis.readthedocs.io/) run the tests, [Ruff](https://docs.astral.sh/ruff/) checks and formats the code, and [PyInstaller](https://pyinstaller.org/) packages the app.

[CREDITS.md](CREDITS.md) lists authors and licenses.


## Running Apollo

### Requirements

- Windows (64-bit Intel or AMD) or a Mac with Apple silicon
- [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.12.19 or newer, which also installs Python 3.12
- [Git](https://git-scm.com/)
- A microphone or an audio interface. Headphones are recommended, so the microphone doesn't pick up the song

### Install

```bash
git clone https://github.com/raidju/apollo.git
cd apollo
uv sync --locked --extra ml
uv run python -m apollo.separate --download
```

The last command downloads the separation model (about 55 MB). It is only needed once.

### Start

```bash
uv run python -m apollo ui
```

### Preview the screens without installing

Download the repository and open `src/apollo/ui/web/index.html` in Chrome or Edge. The preview uses sample songs and simulated playing.

### Run the tests

```bash
uv run pytest
uv run ruff check
```


## Documentation

- [User guide](docs/GUIDE.md): installation help, packaged builds, and troubleshooting
- [Architecture](docs/ARCHITECTURE.md): modules, data flow, and file formats
- [Status](docs/STATUS.md): test results and known issues. Scoring has been tested on recordings of real guitarists, but not yet with a live guitar
