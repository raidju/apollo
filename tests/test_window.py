"""The screens, in a real browser and with the real api.py behind them.

Opens web/index.html in the Chrome or Edge that is already on this computer, without
showing it. Each test runs one function of window_checks.js, which presses the page's
buttons. Only the sound card is pretend. Skipped on a computer without those browsers.
"""

import http.server
import json
import mimetypes
import os
import pathlib
import queue
import shutil
import subprocess
import sys
import threading
import time

import pytest
import test_timing_check
from test_guitar_input import PretendComputer, PretendInput
from test_live_practice import CallbackStop
from test_playalong import RIFF, make_chart
from test_session import (  # noqa: F401
    SONG,
    add_the_guitars_own_track,
    play_only,
    sound_card,
    store,
)
from test_take_player import PretendSpeakers
from test_ui_practice import (  # noqa: F401
    api,
    part_times,
    practice_once,
    turn_recording_on,
)

from apollo import jobs
from apollo.settings import Settings, save_settings
from apollo.store import SongStore
from apollo.ui.api import Api
from apollo.ui.app import WEB_DIR

CHECKS = pathlib.Path(__file__).with_name("window_checks.js")
TIMEOUT_S = 120

# Where Windows and Mac keep them, for when they aren't on the path.
BROWSERS = (
    "google-chrome",
    "chromium",
    "msedge",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
    os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
)

# Stands in for pywebview: hands the page's calls to api.py over the network. Also
# counts the calls, and remembers mistakes that would only show in the console.
BEFORE_THE_PAGE = """<script>
window.pageErrors = [];
window.asked = {};
addEventListener("error", (e) => pageErrors.push(e.message));
addEventListener("unhandledrejection", (e) => pageErrors.push(String(e.reason?.stack || e.reason)));
window.pywebview = { api: new Proxy({}, { get: (_, name) => async (...args) => {
  asked[name] = (asked[name] || 0) + 1;
  const answer = await fetch("/" + name, { method: "POST", body: JSON.stringify(args) });
  if (!answer.ok) throw new Error(await answer.text());
  return answer.json();
} }) };
</script>"""


def make_handler(python: Api, done: queue.Queue) -> type:
    """A small web server for the page, its calls to Python, and the result."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            name = self.path.split("?")[0].lstrip("/") or "index.html"
            path = CHECKS if name == CHECKS.name else WEB_DIR / name
            if not path.is_file():
                return self.answer(404, b"", "text/plain")
            data = path.read_bytes()
            if name == "index.html":
                page = data.decode("utf-8")
                page = page.replace("<head>", "<head>" + BEFORE_THE_PAGE)
                page = page.replace(
                    "</body>", f'<script src="{CHECKS.name}"></script></body>'
                )
                data = page.encode("utf-8")
            # Windows may have another type for .js, and then the page doesn't run it
            kind = "text/javascript" if path.suffix == ".js" else None
            kind = kind or mimetypes.guess_type(path.name)[0] or "text/plain"
            return self.answer(200, data, kind)

        def do_POST(self) -> None:
            args = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            name = self.path.lstrip("/")
            if name == "done":
                done.put(args[0])
                return self.answer(200, b"null", "application/json")
            try:
                found = json.dumps(getattr(python, name)(*args), allow_nan=False)
            except Exception as problem:  # noqa: BLE001 - pywebview tells the page too
                return self.answer(500, repr(problem).encode(), "text/plain")
            return self.answer(200, found.encode(), "application/json")

        def answer(self, code: int, data: bytes, kind: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_args) -> None:
            pass

    return Handler


@pytest.fixture
def check(tmp_path):
    """check(api, name) opens the page and runs that function of window_checks.js."""
    browser = next(filter(None, map(shutil.which, BROWSERS)), None)
    if browser is None:
        pytest.skip("Chrome or Edge is not installed")
    close = []

    def run(python: Api, name: str) -> None:
        done: queue.Queue = queue.Queue()
        server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), make_handler(python, done)
        )
        close.append(server.server_close)
        close.append(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        options = [
            "--headless=new",
            f"--user-data-dir={tmp_path / 'browser'}",
            "--no-first-run",
            "--disable-gpu",
            "--disable-background-networking",
            "--window-size=1280,800",
        ]
        if sys.platform == "linux":
            options.append("--no-sandbox")  # it can't start as root with one
        window = subprocess.Popen(
            [browser, *options, f"http://127.0.0.1:{server.server_port}/#{name}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        close.append(window.wait)
        close.append(window.kill)
        try:
            problem = done.get(timeout=TIMEOUT_S)
        except queue.Empty:
            pytest.fail("the page never finished")
        assert problem is None, problem

    yield run
    for step in reversed(close):
        step()


@pytest.fixture
def computer(monkeypatch) -> PretendComputer:
    """A laptop with an interface plugged in. Use it after the sound card's fixture."""
    computer = PretendComputer()
    computer.Stream = sys.modules["sounddevice"].Stream
    computer.CallbackStop = CallbackStop
    computer.OutputStream = PretendSpeakers
    monkeypatch.setitem(sys.modules, "sounddevice", computer)
    monkeypatch.setattr(PretendInput, "broken", set(), raising=False)
    monkeypatch.setattr(PretendInput, "opened", [], raising=False)
    monkeypatch.setattr(PretendSpeakers, "opened", [], raising=False)
    return computer


@pytest.fixture
def ready(api, sound_card, computer) -> Api:  # noqa: F811
    """A player who has set everything up, and plays the song perfectly."""
    settings = Settings(guitar_asked=True, recording_asked=True, skip_launch=True)
    save_settings(settings, api._settings_path)
    return api


@pytest.mark.parametrize(
    "name",
    [
        "every_screen_opens_and_closes",
        "choosing_the_home_menu",
        "buttons_are_named_by_their_words",
        "practice_and_results",
        "leaving_right_as_practice_opens",
        "leaving_a_loop_keeps_the_results",
        "picking_the_guitar_with_a_double_click",
        "looking_for_inputs_again_asks_no_more_often",
        "renaming_a_part",
        "changing_the_lesson_plan",
        "removing_a_song_takes_two_presses",
    ],
)
def test_the_window(ready, check, name) -> None:
    check(ready, name)


def test_pausing_with_the_keyboard(ready, check, sound_card) -> None:  # noqa: F811
    sound_card.hold_at_song_s = 1.0  # it runs faster than real time, so wait there
    check(ready, "pausing_with_the_keyboard")


def test_losing_the_sound(ready, check, sound_card) -> None:  # noqa: F811
    sound_card.hold_at_song_s = 1.0
    turn_recording_on(ready)

    def unplug() -> None:
        audio = ready._practice._live._audio
        audio._on_finished()

    ready.unplug = unplug
    check(ready, "losing_the_sound_during_practice")


def test_a_tuner_without_a_mic(ready, check, computer) -> None:
    computer.plugged_in = [("Speakers", 0, 0)]
    computer._initialize()
    PretendInput.broken.add(None)
    check(ready, "a_tuner_without_a_mic")


def test_dragging_a_loop(ready, check, sound_card) -> None:  # noqa: F811
    sound_card.hold_at_song_s = 1.0
    check(ready, "dragging_a_loop_and_going_back")


def test_hearing_it_first(ready, check, sound_card) -> None:  # noqa: F811
    add_the_guitars_own_track(ready._store)
    sound_card.hold_at_song_s = 1.0
    check(ready, "hearing_it_first")


@pytest.mark.parametrize(
    ("name", "played"),
    [
        ("the_offer_to_slow_down", [0, 1]),
        ("looping_the_hardest_section_from_the_results", [0, 1, 2, 3, 8, 9, 10, 11]),
    ],
)
def test_when_it_goes_badly(
    ready,
    check,
    sound_card,  # noqa: F811
    monkeypatch,
    name,
    played,
) -> None:
    play_only(sound_card, monkeypatch, played)
    check(ready, name)


def test_the_first_time(ready, check) -> None:
    ready.remove_song(SONG)
    ready.remove_song("new")
    check(ready, "first_steps_without_songs")


def test_a_guitar_that_is_not_plugged_in(ready, check) -> None:
    settings = Settings(guitar_input="Gone Interface", guitar_asked=True)
    settings.recording_asked = settings.skip_launch = True
    save_settings(settings, ready._settings_path)
    check(ready, "a_guitar_that_is_not_plugged_in")


@pytest.mark.parametrize(
    "name", ["listening_and_then_the_tuner", "starring_a_recording"]
)
def test_recordings(ready, check, name) -> None:
    turn_recording_on(ready)
    practice_once(ready, **part_times(ready))
    # Listening back also plays the song as it was imported
    songs = ready._store
    shutil.copy(songs.backing_path(SONG, "guitar"), songs.mix_path(SONG))
    check(ready, name)


clicking_sound_card = test_timing_check.sound_card


@pytest.mark.parametrize("name", ["first_practice", "leaving_the_clicks_stops_them"])
def test_the_guitar_setup(api, clicking_sound_card, computer, check, name) -> None:  # noqa: F811
    save_settings(Settings(skip_launch=True), api._settings_path)
    check(api, name)


# ── the first hour ──────────────────────────────────────────────────────


SAMPLE_WAV = pathlib.Path(__file__).parent / "fixtures" / "sample.wav"


class RealTimeSpeakers(PretendSpeakers):
    """Speakers that play by themselves, as fast as real ones."""

    BLOCK = 2048

    def __init__(self, callback, channels, samplerate, **options) -> None:
        super().__init__(callback, channels, **options)
        self.latency = 0.05
        self._block_s = self.BLOCK / samplerate
        self._stopped = threading.Event()

    def start(self) -> None:
        super().start()
        threading.Thread(target=self._run, daemon=True).start()

    def abort(self) -> None:
        self._stopped.set()

    def _run(self) -> None:
        while not self._stopped.wait(self._block_s):
            self.hear(self.BLOCK)


class QuickPrep:
    """Stands in for the prep process. The song is ready after a few seconds."""

    def __init__(self, song_id: str, store: SongStore) -> None:  # noqa: F811
        self._song_id, self._store = song_id, store
        self._ready_at = time.monotonic() + 8
        progress = {"percent": 40, "step_pct": 44, "left_s": 118}
        store.write_prep_progress(song_id, progress)
        song = store.read_song(song_id)
        song["stages"]["separate"] = "running"
        store.write_song(song_id, song)

    @property
    def exitcode(self) -> int | None:
        if time.monotonic() < self._ready_at:
            return None
        song = self._store.read_song(self._song_id)
        song["stages"] = {
            "ingest": "done",
            "separate": "done",
            "transcribe": {"guitar": "done"},
            "chart": {"guitar": "done"},
        }
        self._store.write_chart(self._song_id, "guitar", make_chart(RIFF))
        self._store.write_song(self._song_id, song)
        return 0


def test_adding_songs_and_waiting(ready, check, tmp_path, monkeypatch) -> None:
    ready.remove_song(SONG)
    ready.remove_song("new")
    save_settings(Settings(recording_asked=True), ready._settings_path)
    broken = tmp_path / "broken.wav"
    broken.write_bytes(b"this is not audio")
    monkeypatch.setattr(ready, "pick_songs", lambda: [str(broken), str(SAMPLE_WAV)])
    monkeypatch.setattr(
        jobs, "start_prep", lambda song, _part, root: QuickPrep(song, SongStore(root))
    )
    check(ready, "adding_songs_and_waiting")


def test_the_sample_song(ready, check) -> None:
    ready.remove_song(SONG)
    ready.remove_song("new")
    check(ready, "the_sample_song")


def test_playing_without_any_input(ready, check, computer) -> None:
    def no_input(**_options) -> None:
        raise computer.PortAudioError("Error querying device -1")

    computer.plugged_in = [("Speakers", 0, 0)]
    computer._initialize()
    computer.Stream = no_input
    computer.OutputStream = RealTimeSpeakers
    save_settings(Settings(skip_launch=True), ready._settings_path)
    check(ready, "playing_without_any_input")
