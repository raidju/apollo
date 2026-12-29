"""The screen of the test app. Plain on purpose: this is not the real design."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import traceback
from datetime import datetime

import numpy as np
import toga
from toga.style import Pack

from apollo import pitch
from apollo.audio_io import FrameSplitter
from apollo.tuner import Tuner
from apollo_iphone import take as takes

UPDATE_EVERY_S = 0.1
TUNER_FRAME = 4096  # the same as the computer version
TUNER_HOP = 2048
AFTER_SONG_S = 1.0  # keep listening this long, for the last note


class ApolloTest(toga.App):
    def startup(self) -> None:
        """Build the screen."""
        resources = self.paths.app / "resources"
        self.band = resources / "band.wav"
        self.guitar = resources / "guitar.wav"
        self.notes = takes.load_notes(resources / "chart.json")
        band, sample_rate = takes.read_wav(self.band)
        self.song_length_s = len(band) / sample_rate
        self.audio = None
        self.stop_asked = False
        self.last_result: dict | None = None
        self.delay_ms = self._load_delay()

        big = Pack(font_size=40, font_weight="bold", margin_top=8)
        plain = Pack(margin_top=8)
        self.tuner_button = toga.Button("Start tuner", on_press=self.press_tuner)
        self.tuner_note = toga.Label("-", style=big)
        self.tuner_cents = toga.Label("Play one string", style=plain)
        self.play_button = toga.Button("Play sample song", on_press=self.press_play)
        self.tab = toga.Label(
            takes.tab_lines(self.notes, 0.0),
            style=Pack(font_family="monospace", font_size=16, margin_top=8),
        )
        self.result = toga.Label(
            "Use wired headphones.\nYour playing is recorded and\nstays on this phone.",
            style=plain,
        )
        self.delay_button = toga.Button(
            "Fix the timing", on_press=self.press_delay, enabled=False
        )
        self.delay_label = toga.Label(self._delay_words(), style=plain)
        self.check_button = toga.Button("Check phone speed", on_press=self.press_check)
        self.buttons = [self.tuner_button, self.play_button, self.check_button]

        screen = toga.Box(
            children=[
                self.tuner_button,
                self.tuner_note,
                self.tuner_cents,
                toga.Divider(style=Pack(margin_top=12, margin_bottom=12)),
                self.play_button,
                self.tab,
                self.result,
                self.delay_button,
                self.delay_label,
                toga.Divider(style=Pack(margin_top=12, margin_bottom=12)),
                self.check_button,
            ],
            style=Pack(direction="column", margin=16),
        )
        self.main_window = toga.MainWindow(title="Apollo Test")
        self.main_window.content = toga.ScrollContainer(content=screen)
        self.main_window.show()

    async def on_running(self) -> None:
        """On a pretend iPhone there is no guitar, so run the checks by themselves."""
        if "SIMULATOR_UDID" in os.environ:
            await self.pretend_phone_check()

    # -- Tuner ---------------------------------------------------------------

    async def press_tuner(self, widget) -> None:
        """Start the tuner, or stop it."""
        if self.audio is not None:
            self.stop_asked = True
            return
        tuner = Tuner()
        splitter = FrameSplitter(TUNER_FRAME, TUNER_HOP)
        waiting: list[np.ndarray] = []
        if not await self._start(lambda _time_s, sound: waiting.append(sound)):
            return
        self._busy_with(self.tuner_button, "Stop tuner")
        try:
            while self._keep_going():
                while waiting:
                    for _first, frame in splitter.add(waiting.pop(0)):
                        shown = tuner.update(
                            pitch.detect(frame, self.audio.sample_rate)
                        )
                        self._show_tuner(shown)
                await asyncio.sleep(UPDATE_EVERY_S / 2)
        finally:
            self._stop_audio()
            self._ready_again()
            self._show_tuner(None)

    def _show_tuner(self, shown) -> None:
        """Put a tuner reading on the screen."""
        if shown is None:
            self.tuner_note.text = "-"
            self.tuner_cents.text = "Play one string"
            return
        self.tuner_note.text = shown.note_name
        if shown.in_tune:
            self.tuner_cents.text = "In tune"
        else:
            way = "sharp" if shown.cents > 0 else "flat"
            self.tuner_cents.text = f"{abs(round(shown.cents))} cents {way}"

    # -- Sample song ---------------------------------------------------------

    async def press_play(self, widget) -> None:
        """Play the sample song and score it, or stop early."""
        if self.audio is not None:
            self.stop_asked = True
            return
        # The take is made once the mic's sample rate is known.
        holder: dict[str, takes.Take] = {}

        def heard(time_s: float, sound: np.ndarray) -> None:
            holder["take"].add(time_s, sound)

        def make_take(sample_rate: int) -> None:
            holder["take"] = takes.Take(self.notes, sample_rate, self.delay_ms / 1000)

        if not await self._start(heard, self.band, make_take):
            return
        audio = self.audio
        self._busy_with(self.play_button, "Stop")
        self.result.text = "Recording"
        cut_off = False
        try:
            while audio.song_time_s() < self.song_length_s + AFTER_SONG_S:
                if not self._keep_going():
                    cut_off = not self.stop_asked
                    break
                self.tab.text = takes.tab_lines(self.notes, audio.song_time_s())
                await asyncio.sleep(UPDATE_EVERY_S)
        finally:
            self._stop_audio()
            self._ready_again()
        self.result.text = "Scoring"
        await asyncio.sleep(0)
        try:
            result = holder["take"].finish() | audio.details
        except Exception as problem:  # noqa: BLE001
            self._note(traceback.format_exc())
            self.result.text = f"Scoring broke:\n{type(problem).__name__}: {problem}"
            return
        result["phone_stopped_the_sound"] = cut_off
        self._show_result(result)
        self._save(holder["take"], result)

    def _show_result(self, result: dict) -> None:
        """Put the score on the screen, with what is needed to understand it."""
        self.last_result = result
        error = result["usual_timing_error_ms"]
        lines = [
            f"Notes hit: {result['hit_pct']}%",
            f"Perfect: {result['perfect_pct']}%",
            f"Notes reached: {result['notes_reached']} of {result['notes_in_song']}",
            f"Timing: {_timing_words(error)}",
            f"Phone busy: {result['busy_pct']}%",
            f"Mic: {', '.join(result['mic']) or 'none'}",
            f"Sound from: {', '.join(result['sound_from']) or 'none'}",
            f"Loudest: {round(100 * result['loudest'])}%",
        ]
        if result["holes"]:
            lines.append(f"Sound went missing {result['holes']} times")
        if result["phone_stopped_the_sound"]:
            lines.append("The phone stopped the sound")
        self.result.text = "\n".join(lines)
        self.delay_button.enabled = error is not None

    def press_delay(self, widget) -> None:
        """Take the usual timing error out of every run from now on."""
        self.delay_ms = round(
            self.delay_ms + self.last_result["usual_timing_error_ms"], 1
        )
        self.delay_button.enabled = False
        self.delay_label.text = self._delay_words()
        self._settings_file().write_text(
            json.dumps({"delay_ms": self.delay_ms}), encoding="utf-8"
        )

    def _delay_words(self) -> str:
        return f"Extra delay taken out: {self.delay_ms} ms"

    def _load_delay(self) -> float:
        """The saved delay, or 0 the first time."""
        try:
            saved = json.loads(self._settings_file().read_text(encoding="utf-8"))
            return float(saved["delay_ms"])
        except (OSError, ValueError, KeyError):
            return 0.0

    def _settings_file(self):
        return self._folder() / "settings.json"

    def _folder(self):
        """The folder that the Files app shows."""
        self.paths.data.mkdir(parents=True, exist_ok=True)
        return self.paths.data

    def _note(self, words: str) -> None:
        """Add to checks.txt, which can be read in the Files app."""
        with (self._folder() / "checks.txt").open("a", encoding="utf-8") as file:
            file.write(words + "\n")

    def _save(self, take: takes.Take, result: dict) -> None:
        """Keep the recording and the score, to look at on a computer."""
        name = datetime.now().astimezone().strftime("take-%Y-%m-%d-%H%M%S")
        take.save_sound(self._folder() / f"{name}.wav")
        (self._folder() / f"{name}.json").write_text(
            json.dumps(result, indent=2), encoding="utf-8"
        )

    # -- Speed check ---------------------------------------------------------

    async def press_check(self, widget) -> None:
        """Score the built-in recording, to see if the phone is fast enough."""
        self._busy_with(None, "")
        self.result.text = "Checking"
        await asyncio.sleep(0)
        loop = asyncio.get_running_loop()
        try:
            result = await loop.run_in_executor(
                None, takes.score_recording, self.notes, self.guitar
            )
        except Exception as problem:  # noqa: BLE001
            self._note(traceback.format_exc())
            self.result.text = f"The check broke:\n{type(problem).__name__}: {problem}"
            return
        finally:
            self._ready_again()
        self.result.text = (
            f"Recording scored: {result['hit_pct']}% hit\n"
            f"Phone busy: {result['busy_pct']}%"
        )
        self._note(f"SPEED CHECK {json.dumps(result)}")

    async def pretend_phone_check(self) -> None:
        """What a pretend iPhone can check: the scoring, and that the sound starts."""
        self._note(f"PYTHON {sys.version.split()[0]} NUMPY {np.__version__}")
        await self.press_check(None)
        checked = self.result.text
        playing = asyncio.ensure_future(self.press_play(None))
        await asyncio.sleep(8)
        self._note(f"TAB\n{self.tab.text}")
        self.stop_asked = True
        await playing
        self._note(f"SOUND CHECK {json.dumps(self.last_result)}\n{self.result.text}")
        self.result.text = f"{checked}\n{self.result.text}"
        self._note("CHECKS DONE")

    # -- Shared --------------------------------------------------------------

    async def _start(self, on_block, song=None, before_sound=None) -> bool:
        """Ask for the mic and start the sound. False, with a message, if it can't."""
        try:
            from apollo_iphone.ios_audio import PhoneAudio, SoundError, ask_for_mic
        except Exception as problem:  # noqa: BLE001
            self._note(traceback.format_exc())
            self.result.text = f"No iPhone sound here:\n{problem}"
            return False
        loop = asyncio.get_running_loop()
        answer = loop.create_future()
        ask_for_mic(
            lambda granted: loop.call_soon_threadsafe(answer.set_result, granted)
        )
        if not await answer:
            self.result.text = (
                "Apollo can't hear you.\nTurn on the mic in Settings,\n"
                "Privacy & Security, Microphone."
            )
            return False
        audio = PhoneAudio(on_block)
        try:
            sample_rate = audio.prepare()
            if before_sound is not None:
                before_sound(sample_rate)
            audio.start(song)
        except SoundError as problem:
            audio.stop()
            self.result.text = str(problem)
            return False
        except Exception as problem:  # noqa: BLE001
            self.result.text = f"The sound broke:\n{type(problem).__name__}: {problem}"
            self._note(traceback.format_exc())
            audio.stop()
            return False
        self.audio = audio
        self.stop_asked = False
        return True

    def _keep_going(self) -> bool:
        return not self.stop_asked and self.audio.running

    def _stop_audio(self) -> None:
        self.audio.stop()
        self.audio = None

    def _busy_with(self, button, words: str) -> None:
        """Only the button that stops this can be pressed."""
        for other in self.buttons:
            other.enabled = other is button
        if button is not None:
            button.text = words
        self.delay_button.enabled = False

    def _ready_again(self) -> None:
        """Every button works again."""
        self.tuner_button.text = "Start tuner"
        self.play_button.text = "Play sample song"
        for button in self.buttons:
            button.enabled = True


def _timing_words(error_ms: float | None) -> str:
    """A timing error in words."""
    if error_ms is None:
        return "no notes hit"
    if error_ms == 0:
        return "right on time"
    return f"{abs(error_ms)} ms {'late' if error_ms > 0 else 'early'}"


def main() -> ApolloTest:
    return ApolloTest("Apollo Test", "io.github.singularety.apollo-iphone")
