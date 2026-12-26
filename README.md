# Apollo


![Apollo's home menu, with your songs on the left, the chosen song along the bottom, and tonight's plan on the right](docs/images/home.jpg)

![Practicing in Apollo: the tab scrolls past the line, and each note you hit turns green](docs/images/practice.jpg)

*The new window, shown with sample songs.*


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
| Playing along and getting a score | Works, not yet tried with a real guitar |
| Slowing down and looping a section | Works |
| Adjusting for a laptop's audio delay | Set by hand in Settings; an automatic test is planned |
| Scoring chords, fixing a tab by hand, piano, MIDI keyboards | Planned |

[docs/STATUS.md](docs/STATUS.md) has the details and known issues.


## What we built ourselves

| Part | What it does | Code |
| --- | --- | --- |
| Pitch detector | Works out which note is sounding, using a method called YIN. Ready-made versions don't install reliably on Windows | [pitch.py](src/apollo/pitch.py) |
| Note starts | Tells one held note from two quick ones | [onsets.py](src/apollo/onsets.py) |
| Tab writer | Cleans up the notes and picks a playable string and fret | [chart.py](src/apollo/chart.py) |
| Scoring | Matches what you played to the tab and grades each note | [scoring.py](src/apollo/scoring.py) |
| Steady tuner | Turns readings into a needle you can follow | [tuner.py](src/apollo/tuner.py) |
| Screens | The new window, in HTML, CSS, and JavaScript | [ui/web/](src/apollo/ui/web) |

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


