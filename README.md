# Apollo

**Practice guitar with your own songs.** Give Apollo a recording you already have. It takes the guitar out, writes the guitar part as a tab (which string and fret to play), and plays the rest of the band while you play the part yourself. Then it shows which notes you hit and how early or late you were.

It's a desktop app for Windows and Apple Silicon Macs. It listens through a built-in mic, a USB guitar cable, or an audio interface. After setup, it works with no internet.

We're still building it: scoring runs from the command line today, and its screen comes next.

![Apollo's new window, with a shelf of songs and a button to add one](docs/images/shelf.jpg)

*The new window, shown with sample songs. It has the song shelf and the tuner so far. The older preview window also shows the tab.*


## How it works

1. **Import.** Pick an MP3, WAV, or MP4 file.
2. **Split.** Apollo separates the guitar from the rest of the band.
3. **Write the tab.** It finds each guitar note, removes likely mistakes, and picks a string and fret for it.
4. **Play.** Apollo plays the band and listens to you through the microphone. It compares each note you play with the tab.

Steps 1 to 3 happen once per song and take a few minutes. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) has the full diagram.


## What works today

| Feature | Status |
| --- | --- |
| Tuner | Works |
| Import a song, split it, and get a tab | Works |
| Tabs for songs played in a lower tuning | Works |
| Backing track with the tab moving along | Works |
| Playing along and getting a score | Works from the command line, not yet tried with a real guitar; its screen is next |
| Slowing down and looping a section | The logic works; its screen is next |
| Adjusting for a laptop's audio delay | Set by hand; an automatic test is planned |
| Scoring chords, fixing a tab by hand, piano, MIDI keyboards | Planned |

[docs/STATUS.md](docs/STATUS.md) has the details and known issues.

Apollo doesn't work with streaming services, because their rules forbid analyzing their audio.


## What we built ourselves

| Part | What it does | Code |
| --- | --- | --- |
| Pitch detector | Works out which note is sounding, using a method called YIN. Ready-made versions don't install reliably on Windows | [pitch.py](src/apollo/pitch.py) |
| Note starts | Tells one held note from two quick ones | [onsets.py](src/apollo/onsets.py) |
| Tab writer | Cleans up the notes and picks a playable string and fret | [chart.py](src/apollo/chart.py) |
| Scoring | Matches what you played to the tab and grades each note | [scoring.py](src/apollo/scoring.py) |
| Steady tuner | Turns jumpy readings into a needle you can follow | [tuner.py](src/apollo/tuner.py) |
| Screens | The new window, in HTML, CSS, and JavaScript | [ui/web/](src/apollo/ui/web) |

### Libraries we use

Demucs and Basic Pitch are trained models made by other people. We didn't train them. Our code cleans up and uses what they produce.

| Library | What it does |
| --- | --- |
| Python 3.12 | The language, pinned in `.python-version` |
| [uv](https://docs.astral.sh/uv/) | Installs the same library versions on every computer |
| [Demucs](https://github.com/adefossez/demucs) | Splits a song into one track per instrument |
| [Basic Pitch](https://github.com/spotify/basic-pitch) | Lists the notes in the guitar track |
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) | Decodes MP3, MP4, and other formats to WAV — includes its own ffmpeg binary |
| [sounddevice](https://python-sounddevice.readthedocs.io/) | Plays the backing track and records the mic |
| [soundfile](https://python-soundfile.readthedocs.io/) | Reads and writes WAV files |
| [numpy](https://numpy.org/) | Math for the pitch detector |
| [pywebview](https://pywebview.flowrl.com/) | Shows the new GUI, built from HTML and CSS, in a desktop window |
| [python-stretch](https://pypi.org/project/python-stretch/) | Slows a song down without changing its pitch |


## Try it

**See the look in 10 seconds:** download this repo and open `src/apollo/ui/web/index.html` in Chrome or Edge. Nothing to install. It uses sample songs and a pretend tuner.

**Run the real app:** install [uv](https://docs.astral.sh/uv/) 0.12.19 or newer, then run:

```bash
git clone https://github.com/raidju/apollo.git
cd apollo
uv sync --locked --extra ml
uv run python -m apollo.separate --download
uv run python -m apollo
```

The third line installs everything. The fourth downloads the model that splits songs (about 55 MB, once). The last opens the preview window, which has a tuner, your songs, and the tab. To open the new window instead, add `ui` to the last line.

The [user guide](docs/GUIDE.md) covers each step, the double-click versions, and what to do if something goes wrong.


## Finding your way around

| Folder or file | What's in it |
| --- | --- |
| [src/apollo/](src/apollo) | The app, one file per job |
| [tests/](tests) | Automatic tests. GitHub runs them on Windows and Mac for every change |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the parts fit together |
| [docs/DECISIONS.md](docs/DECISIONS.md) | What the team decided, and why |
| [docs/STATUS.md](docs/STATUS.md) | What works, what's next, and known issues |
| [docs/GUIDE.md](docs/GUIDE.md) | Setup, daily use, and troubleshooting |


## Working on Apollo

1. Pick an issue from the project board, open one, or tell the team what you're working on.
2. Make a branch off `main`, one per change. Don't commit directly to `main`.
3. Run the checks before pushing:

```bash
uv run pytest
uv run ruff check
```

Tests that need the song-splitting packages are skipped if you haven't installed them.
