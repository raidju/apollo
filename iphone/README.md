# Apollo iPhone test app

A plain app that answers one question: can an iPhone hear a real guitar well enough to score it? It has a tuner, the sample song, and a score. The design comes later.

## How it works

- `copy_core.py` copies Apollo's own listening and scoring code from `src/apollo`, so both versions score the same way. It also turns the sample song into WAV files.
- `src/apollo_iphone/ios_audio.py` plays the song and hears the mic, with Apple's AVAudioEngine.
- `src/apollo_iphone/take.py` listens to one run through the song and scores it.
- `src/apollo_iphone/app.py` is the screen.

Each run saves a recording and its score. They are in the Files app, under On My iPhone, Apollo Test.

## Libraries

- [BeeWare Briefcase](https://briefcase.beeware.org) builds the iPhone app, and [Toga](https://toga.beeware.org) draws the buttons.
- [rubicon-objc](https://rubicon-objc.readthedocs.io) lets Python use Apple's sound code.
- [NumPy](https://numpy.org) does the math.

## Run it

This needs a Mac with Xcode, and [uv](https://docs.astral.sh/uv/). From the repo's folder:

```
uv venv --python 3.14 .iphone
uv pip install --python .iphone briefcase==0.4.8 soundfile numpy==2.6.0
.iphone/bin/python iphone/copy_core.py
cd iphone
../.iphone/bin/briefcase run iOS
```

That opens it on a pretend iPhone, which checks the scoring by itself. For a real iPhone, end the last line with `-d` and pick the phone. [Briefcase's guide](https://briefcase.beeware.org/en/stable/how-to/code-signing/iOS/) covers setting up the phone. A free Apple ID is enough, and the app has to be installed again after 7 days.

## Tests

```
uv pip install --python .iphone pytest toga-core==0.6.0 toga-dummy==0.6.0
.iphone/bin/python -m pytest iphone/tests
```
