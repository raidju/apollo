# Credits

Apollo is built with the work of other people. This page lists what we use, who made it, and its license. The full license texts are in [licenses/](licenses).

Apollo is our own project. It isn't made or approved by anyone on this page.

## Song prep

These turn a song into separate instruments and a tab. They are installed separately and aren't inside the packaged app.

| What | Made by | License |
| --- | --- | --- |
| [Demucs](https://github.com/adefossez/demucs) code | Meta and Alexandre Défossez | [MIT](licenses/demucs-LICENSE.txt) |
| Demucs `htdemucs_6s` model, downloaded once | Meta and Alexandre Défossez | Not covered by the MIT license. Its author calls the license unclear and [likely non-commercial](https://github.com/adefossez/demucs#license) |
| [Basic Pitch](https://github.com/spotify/basic-pitch) code and model | Spotify | [Apache 2.0](licenses/basic-pitch-LICENSE.txt), [notice](licenses/basic-pitch-NOTICE.txt) |

The other libraries that Demucs and Basic Pitch install keep their own licenses, which are saved next to them when they are installed.

## Sound

| What | What it does | License |
| --- | --- | --- |
| [FFmpeg](https://ffmpeg.org) 7.1 | Opens MP3, MP4, and other files. It is a separate program that Apollo runs, and it comes with imageio-ffmpeg | GPL [version 3](licenses/ffmpeg-GPLv3.txt) on Windows, [version 2 or later](licenses/ffmpeg-GPLv2.txt) on Mac |
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) | Finds and runs FFmpeg | BSD 2-Clause |
| [libsndfile](https://github.com/libsndfile/libsndfile) | Reads and writes WAV files, through soundfile | [LGPL 2.1](licenses/libsndfile-LGPLv2.1.txt), with [parts under other licenses](licenses/libsndfile-parts.md) |
| [python-soundfile](https://github.com/bastibe/python-soundfile) | Connects libsndfile to Python | BSD 3-Clause |
| [PortAudio](https://www.portaudio.com) | Plays sound and hears the mic, through sounddevice | [MIT style](licenses/portaudio-LICENSE.txt) |
| [python-sounddevice](https://github.com/spatialaudio/python-sounddevice) | Connects PortAudio to Python | MIT |
| [python-stretch](https://pypi.org/project/python-stretch/) | Slows a song down without changing its pitch | MIT |

FFmpeg is used unchanged. Its source code is at <https://github.com/FFmpeg/FFmpeg/tree/n7.1>.

## The window

| What | What it does | License |
| --- | --- | --- |
| [pywebview](https://pywebview.flowrl.com) | Shows the screens in a desktop window | BSD 3-Clause |
| [Python](https://www.python.org) 3.12 | The language | [PSF](licenses/python-LICENSE.txt) |
| [NumPy](https://numpy.org) | Math | BSD 3-Clause and others |
| [PyInstaller](https://pyinstaller.org) | Packages the app | GPL, with an exception that lets apps packaged with it use any license |

## Fonts

All four use the SIL Open Font License 1.1. Apollo includes only the letters it needs, so these are changed versions.

| Font | Made by |
| --- | --- |
| [Dela Gothic One](https://github.com/syakuzen/DelaGothic) | [The Dela Gothic Project Authors](licenses/fonts/DelaGothicOne-OFL.txt) |
| [DotGothic16](https://github.com/fontworks-fonts/DotGothic16) | [The DotGothic16 Project Authors](licenses/fonts/DotGothic16-OFL.txt) |
| [Space Mono](https://github.com/googlefonts/spacemono) | [The Space Mono Project Authors](licenses/fonts/SpaceMono-OFL.txt) |
| [Zen Kaku Gothic New](https://github.com/googlefonts/zen-kakugothic) | [The Zen Kaku Gothic Project Authors](licenses/fonts/ZenKakuGothicNew-OFL.txt) |

## Sample song

The sample song was written for Apollo, and its sounds are made from scratch by [our own code](src/apollo/benchmark/make_sample_song.py). It has no recordings or music by anyone else.

## Test recordings

Apollo's scoring was checked on [GuitarSet](https://doi.org/10.5281/zenodo.3371780) by Q. Xi, R. Bittner, J. Pauwels, X. Ye, and J. P. Bello, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Apollo also learned from it which of the notes it hears were really played (`src/apollo/note_filter.json`). The recordings aren't part of Apollo.

## Everything else

`uv.lock` lists every library and its version. The packaged app also carries the license that each Python library came with, in that library's `.dist-info` folder.
