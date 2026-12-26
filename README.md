# Apollo

**Practice guitar with the songs you already love, and see which notes to work on.**

![Apollo's home menu, with your songs on the left, the chosen song along the bottom, and tonight's plan on the right](docs/images/home.jpg)

![Practicing in Apollo: the tab scrolls past the line, and each note you hit turns green](docs/images/practice.jpg)

*Shown with sample songs.*


## Who it helps

Apollo is for people learning guitar who want to practice their own songs, not only the ones a lesson app offers.

**The problem:** when you practice alone, nobody tells you which notes you missed, or if you played them early or late. Many songs also have no good tab, or are too fast to learn at full speed.

**What Apollo does:** it turns a recording you already have into a lesson. You get the tab, the band without the guitar, and a score for every note you play. You can slow down a hard part, loop it, and watch your accuracy change over time.

After setup it works with no internet, and your songs and playing stay on your computer.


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
| Playing along and getting a score | Works on recordings of real guitarists. Not yet tried live with a guitar |
| Scoring strummed chords | Works, but less reliably than single notes. One heard note counts for the whole chord |
| Slowing down and looping a section | Works |
| Easier chords: root notes or power chords | Works |
| Best scores, accuracy over time, and a lesson plan | Works |
| Recording your practice and listening back | Works, and is off until you say yes. Not yet tried with a guitar |
| Adjusting for a laptop's audio delay | Set by hand in Settings; an automatic test is planned |
| Fixing a tab by hand, piano, MIDI keyboards | Planned |

We checked the scoring on 120 recordings of real guitarists. It counted 96.3% of correctly played solo notes and 78.5% of correctly strummed notes. The recordings were made close to the guitar, with no song playing.

[docs/STATUS.md](docs/STATUS.md) has the details and known issues.


## What we built ourselves

| Part | What it does | Code |
| --- | --- | --- |
| Pitch detector | Works out which note is sounding, using a method called YIN. Ready-made versions don't install reliably on Windows | [pitch.py](src/apollo/pitch.py) |
| Note starts | Tells one held note from two quick ones | [onsets.py](src/apollo/onsets.py) |
| Tab writer | Cleans up the notes and picks a playable string and fret | [chart.py](src/apollo/chart.py) |
| Scoring | Matches what you played to the tab and grades each note | [scoring.py](src/apollo/scoring.py) |
| Steady tuner | Turns readings into a needle you can follow | [tuner.py](src/apollo/tuner.py) |
| Screens | Everything you see in the window, in HTML, CSS, and JavaScript | [ui/web/](src/apollo/ui/web) |

### Libraries we use

Demucs and Basic Pitch are trained models made by other people. [CREDITS.md](CREDITS.md) lists everything we use and its license.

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
| [pywebview](https://pywebview.flowrl.com/) | Shows the screens, built from HTML and CSS, in a desktop window |
| [python-stretch](https://pypi.org/project/python-stretch/) | Slows a song down without changing its pitch |


## Try it

**See the look in 10 seconds:** download this repo and open `src/apollo/ui/web/index.html` in Chrome or Edge. Nothing to install. It uses sample songs and pretend playing.

**Run the real app:** install [uv](https://docs.astral.sh/uv/) 0.12.19 or newer, then run:

```bash
git clone https://github.com/raidju/apollo.git
cd apollo
uv sync --locked --extra ml
uv run python -m apollo.separate --download
uv run python -m apollo ui
```

The third line installs everything. The fourth downloads the model that splits songs (about 55 MB, once). The last opens Apollo. An older preview window is still there too: leave `ui` off the last line to open it.

The [user guide](docs/GUIDE.md) covers each step, the double-click versions, and what to do if something goes wrong.


