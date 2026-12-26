"""Listening back to a recording, against a pretend pair of speakers."""

import sys
import types

import numpy as np
import pytest
from test_live_practice import wait_until
from test_playalong import SAMPLE_RATE
from test_takes import SONG, add_take, store, write_song  # noqa: F401

from apollo.listen_back import loudness_bars, mix_take
from apollo.take_player import TakePlayer

LENGTH_S = 2.0
PIECE = {"at_s": 0.0, "length_s": LENGTH_S, "song_s": 0.0, "speed_pct": 100}


class PretendSpeakers:
    """Stands in for sounddevice.OutputStream. The test asks for each block."""

    opened: list["PretendSpeakers"]

    def __init__(self, callback, channels, **_options) -> None:
        self._callback = callback
        self._channels = channels
        self.started = self.closed = False
        PretendSpeakers.opened.append(self)

    def start(self) -> None:
        self.started = True

    def abort(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True

    def hear(self, count: int) -> np.ndarray:
        block = np.full((count, self._channels), np.nan, dtype=np.float32)
        self._callback(block, count, None, None)
        return block


@pytest.fixture
def player(store, monkeypatch):
    fake = types.SimpleNamespace(OutputStream=PretendSpeakers)
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    monkeypatch.setattr(PretendSpeakers, "opened", [], raising=False)
    write_song(store, LENGTH_S)
    guitar = np.random.default_rng(5).uniform(-0.5, 0.5, round(LENGTH_S * SAMPLE_RATE))
    add_take(store, guitar, [PIECE])
    player = TakePlayer(store, SONG, 1, "band")
    yield player
    player.close()


def speakers(player: TakePlayer) -> PretendSpeakers:
    wait_until(lambda: PretendSpeakers.opened and PretendSpeakers.opened[0].started)
    return PretendSpeakers.opened[0]


def test_it_plays_the_mix_to_the_end_and_again(player, store) -> None:
    assert player.status()["state"] == "loading"
    player.start()
    out = speakers(player)
    mix, _rate = mix_take(store, SONG, 1, "band")
    np.testing.assert_array_equal(out.hear(1000), mix[:1000])
    assert player.status()["state"] == "playing"

    out.hear(len(mix))
    status = player.status()
    assert status["state"] == "finished"
    assert status["time_s"] == pytest.approx(LENGTH_S)
    player.do("play")
    np.testing.assert_array_equal(out.hear(500), mix[:500])


def test_switching_what_you_hear_carries_on_from_the_same_moment(player, store) -> None:
    player.start()
    out = speakers(player)
    out.hear(3000)
    player.do("listen_to", "just_me")
    wait_until(lambda: player.status()["state"] == "playing")
    only_me, _rate = mix_take(store, SONG, 1, "just_me")
    heard = out.hear(1000)
    # One recorded channel comes out of both speakers.
    np.testing.assert_array_equal(heard[:, 0], only_me[3000:4000, 0])
    np.testing.assert_array_equal(heard[:, 1], only_me[3000:4000, 0])
    assert len(PretendSpeakers.opened) == 1


def test_pause_and_seek(player, store) -> None:
    player.start()
    out = speakers(player)
    player.do("pause")
    assert not out.hear(1000).any()
    assert player.status()["state"] == "paused"
    player.do("seek", 1.5)
    assert player.status()["time_s"] == pytest.approx(1.5)
    player.do("play")
    mix, _rate = mix_take(store, SONG, 1, "band")
    first = round(1.5 * SAMPLE_RATE)
    np.testing.assert_array_equal(out.hear(800), mix[first : first + 800])
    player.do("seek", 99)
    assert player.status()["state"] == "finished"


def test_the_players_volume_only_changes_the_player(player, store) -> None:
    player.start()
    out = speakers(player)
    player.do("volume", 0)
    assert player.status()["volume"] == 0
    player.do("listen_to", "just_me")
    wait_until(lambda: player.status()["state"] == "playing")
    assert not out.hear(1000).any()
    player.do("listen_to", "band")
    wait_until(lambda: player.status()["state"] == "playing")
    assert out.hear(1000).any()


def test_the_bars_show_how_loud_each_layer_is(store, player) -> None:
    bars = loudness_bars(store, SONG, 1)
    assert set(bars) == {"band", "song_guitar", "player"}
    assert all(0 <= level <= 1 for row in bars.values() for level in row)
    assert len({len(row) for row in bars.values()}) == 1


def test_closing_lets_go_of_the_speakers(player) -> None:
    player.start()
    out = speakers(player)
    player.close()
    assert out.closed
    assert player.status()["state"] == "stopped"
    assert player.status()["error"] is None


def test_a_missing_file_is_explained(player, store) -> None:
    store.take_path(SONG, 1).unlink()
    player.start()
    wait_until(lambda: player.status()["state"] == "stopped")
    assert "Could not play this recording" in player.status()["error"]


def test_wrong_choices_are_refused(player, store) -> None:
    with pytest.raises(ValueError, match="Choose one of"):
        player.do("listen_to", "drums")
    with pytest.raises(ValueError, match="action"):
        player.do("rewind")
    with pytest.raises(KeyError):
        TakePlayer(store, SONG, 9, "band")
