"""Recording practice runs, keeping the right ones, and listening back."""

import json

import numpy as np
import pytest
import soundfile
from test_live_hands_free import (
    SECTION,
    riff_from,
    track,  # noqa: F401
)
from test_live_hands_free import run as run_hands_free
from test_live_hands_free import sound_card as patient_sound_card  # noqa: F401
from test_live_practice import (  # noqa: F401
    backing,
    play,
    run_to_end,
    sound_card,
)
from test_playalong import FIRST_NOTE_S, NOTE_GAP_S, RIFF, SAMPLE_RATE, make_chart

from apollo import listen_back
from apollo.__main__ import main as cli_main
from apollo.audio_io import HOP_SIZE
from apollo.listen_back import BAND, FULL_SONG, JUST_ME, WAYS_TO_LISTEN, mix_take
from apollo.live_hands_free import LiveHandsFree
from apollo.live_practice import LivePractice
from apollo.practice import PracticeClock
from apollo.settings import Settings, load_settings, save_settings
from apollo.store import SongStore
from apollo.stretch import slow_down
from apollo.take_recorder import TakeRecorder
from apollo.takes import make_take

SONG = "riff"
RUN = {
    "target": "guitar",
    "start_s": 0.0,
    "end_s": 4.0,
    "speed_pct": 100,
    "chord_mode": "as_played",
    "played_at": "2026-12-24T10:00:00-07:00",
    "finished": True,
    "waited": False,
    "hit_pct": 80.0,
}


@pytest.fixture
def store(tmp_path) -> SongStore:
    return SongStore(tmp_path / "songs")


def noise(seconds: float, seed: int, channels: int = 2) -> np.ndarray:
    samples = np.random.default_rng(seed).uniform(
        -0.2, 0.2, (round(seconds * SAMPLE_RATE), channels)
    )
    return samples.astype(np.float32)


def write_song(store: SongStore, seconds: float) -> tuple[np.ndarray, np.ndarray]:
    """A song whose full version and backing track can be told apart."""
    song, band = noise(seconds, 1), noise(seconds, 2)
    for path, audio in (
        (store.mix_path(SONG), song),
        (store.backing_path(SONG, "guitar"), band),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        soundfile.write(str(path), audio, SAMPLE_RATE, subtype="FLOAT")
    return song, band


def add_take(store: SongStore, guitar=None, pieces=(), **changes) -> int:
    path = store.new_take_path(SONG)
    path.parent.mkdir(parents=True, exist_ok=True)
    guitar = np.zeros(100) if guitar is None else guitar
    soundfile.write(str(path), guitar, SAMPLE_RATE)
    take = make_take({**RUN, **changes}, list(pieces), len(guitar) / SAMPLE_RATE)
    return store.save_take(SONG, take)


def saved_ids(store: SongStore) -> list[int]:
    ids = [take["take_id"] for take in store.read_takes(SONG)["takes"]]
    files = sorted(int(p.stem) for p in (store.song_dir(SONG) / "takes").glob("*.wav"))
    assert files == ids  # the list and the folder always agree
    return ids


def loudest_match(audio: np.ndarray, part: np.ndarray) -> int:
    """Where this part sits inside the audio."""
    size = len(audio) + len(part)
    spectrum = np.fft.rfft(audio, size) * np.conj(np.fft.rfft(part, size))
    matches = np.fft.irfft(spectrum, size)
    return int(matches[: len(audio) - len(part) + 1].argmax())


# ── which takes are kept ─────────────────────────────────────────────────


def test_the_newest_five_are_kept(store) -> None:
    for _ in range(8):
        add_take(store)
    assert saved_ids(store) == [4, 5, 6, 7, 8]


def test_starred_takes_stay_and_do_not_use_up_a_place(store) -> None:
    add_take(store)
    store.star_take(SONG, 1)
    for _ in range(7):
        add_take(store)
    assert saved_ids(store) == [1, 4, 5, 6, 7, 8]


def test_taking_a_star_off_deletes_nothing_until_the_next_run(store) -> None:
    add_take(store)
    store.star_take(SONG, 1)
    for _ in range(5):
        add_take(store)
    store.star_take(SONG, 1, starred=False)
    assert saved_ids(store) == [1, 2, 3, 4, 5, 6]
    add_take(store)
    assert saved_ids(store) == [3, 4, 5, 6, 7]


def test_deleting_a_take_removes_its_sound(store) -> None:
    add_take(store)
    add_take(store)
    store.delete_take(SONG, 1)
    assert saved_ids(store) == [2]
    with pytest.raises(KeyError):
        store.star_take(SONG, 1)


# ── recording ────────────────────────────────────────────────────────────


def hear(recorder: TakeRecorder, mic: np.ndarray, before_hop=None) -> None:
    """Feed the mic's sound in. before_hop is called with each hop's mic time."""

    def frames():
        for first in range(0, len(mic) - 2048, HOP_SIZE):
            if before_hop:
                before_hop(first / SAMPLE_RATE)
            yield first / SAMPLE_RATE, mic[first : first + 2048]

    for _ in recorder.listen_in(frames()):
        pass


def test_waiting_is_left_out_but_the_first_note_is_not(tmp_path) -> None:
    mic = noise(20, 5, channels=1)[:, 0]
    recorder = TakeRecorder(tmp_path / "new.wav", SAMPLE_RATE)
    # The first note is at 6 s, and the song comes in 0.25 s after it.
    todo = [
        (6.25, lambda: recorder.song_starts(6.0, 30.0, 100)),
        (8.0, recorder.song_stops),
        (15.25, lambda: recorder.song_starts(15.0, 28.0, 50)),
        (17.0, recorder.song_stops),
    ]

    def act(time_s: float) -> None:
        while todo and time_s >= todo[0][0]:
            todo.pop(0)[1]()

    hear(recorder, mic, act)
    recorder.close()

    assert recorder.duration_s == pytest.approx(2 * 2.5, abs=0.1)
    saved, _ = soundfile.read(str(recorder.path), dtype="float32")
    assert len(saved) == round(recorder.duration_s * SAMPLE_RATE)
    for piece, mic_time_s, song_s in zip(
        recorder.pieces, (6.0, 15.0), (30.0, 28.0), strict=True
    ):
        # The sound at the piece's place is what the mic heard at that moment.
        first = round(piece["at_s"] * SAMPLE_RATE)
        heard = mic[round(mic_time_s * SAMPLE_RATE) :][:1000]
        np.testing.assert_allclose(saved[first : first + 1000], heard, atol=1e-4)
        assert piece["song_s"] == pytest.approx(song_s)
        assert piece["at_s"] >= 0.45


def test_a_lead_in_is_part_of_the_piece(tmp_path) -> None:
    recorder = TakeRecorder(tmp_path / "new.wav", SAMPLE_RATE)
    # The first note is due 2 s from now, at half speed, so 1 s of song comes first.
    recorder.song_starts(2.0, 30.0, 50)
    hear(recorder, noise(4, 5, channels=1)[:, 0])
    recorder.close()
    [piece] = recorder.pieces
    assert piece["at_s"] == pytest.approx(0, abs=0.02)
    assert piece["song_s"] == pytest.approx(29.0, abs=0.02)
    assert piece["length_s"] == pytest.approx(recorder.duration_s, abs=0.02)


def test_a_full_disk_does_not_stop_practice(
    sound_card, backing, tmp_path, monkeypatch
) -> None:
    def full(self, _samples) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(soundfile.SoundFile, "write", full)
    practice = LivePractice(
        make_chart(RIFF), backing, record_to=tmp_path / "takes" / "new.wav"
    )
    status = run_to_end(practice)
    assert status["error"] is None
    assert status["score"]["perfect_pct"] == 100
    assert "disk full" in practice.recorder.error
    practice.recorder.discard()
    assert not practice.recorder.path.exists()


@pytest.mark.parametrize("hidden_delay_ms", [0, 90])
def test_a_live_run_lines_up_with_the_song(
    sound_card, backing, store, monkeypatch, hidden_delay_ms
) -> None:
    monkeypatch.setattr(sound_card, "hidden_delay_s", hidden_delay_ms / 1000)
    # A stretch of noise stands in for the guitar, so its place can be measured.
    player = np.zeros(SAMPLE_RATE * 3, dtype=np.float32)
    player[SAMPLE_RATE : SAMPLE_RATE + 9000] = noise(1, 7, 1)[:9000, 0]
    monkeypatch.setattr(sound_card, "player", player)

    practice = LivePractice(
        make_chart(RIFF),
        backing,
        latency_ms=hidden_delay_ms,
        record_to=store.new_take_path(SONG),
        clock=PracticeClock(section_start_s=10.0, speed_pct=80),
    )
    run_to_end(practice)
    [piece] = practice.recorder.pieces
    saved, _ = soundfile.read(str(practice.recorder.path), dtype="float32")
    at_s = loudest_match(saved, player[SAMPLE_RATE:][:9000]) / SAMPLE_RATE
    # The player heard the clip's first second go by, then played.
    song_s = piece["song_s"] + (at_s - piece["at_s"]) * 0.8
    expected = PracticeClock(10.0, 80).to_song_time(1.0)
    assert song_s == pytest.approx(expected, abs=0.001)


def test_a_hands_free_run_lines_up_and_leaves_the_wait_out(
    patient_sound_card, track, store, tmp_path, monkeypatch
) -> None:
    chart = make_chart(RIFF)

    def practice(**options) -> LiveHandsFree:
        return LiveHandsFree(
            chart, SECTION, lambda _speed: (track, SAMPLE_RATE), **options
        )

    # Play 9 notes, stop for 6 seconds, and play again from where it went back to.
    first_missed_s = FIRST_NOTE_S + 9 * NOTE_GAP_S
    pieces = practice().status()["pieces"]
    back_to_s = next(p["start_s"] for p in pieces if p["end_s"] > first_missed_s)
    back_to = round((back_to_s - FIRST_NOTE_S) / NOTE_GAP_S)
    again_at_s = 1.0 + 9 * NOTE_GAP_S + 6
    notes = riff_from(1.0, 0, 9) + riff_from(again_at_s, back_to)
    monkeypatch.setattr(
        patient_sound_card, "player", play(tmp_path, notes), raising=False
    )

    live = practice(record_to=store.new_take_path(SONG))
    status = run_hands_free(live)
    assert status["stops"] == 1
    first, second = live.recorder.pieces
    assert first["song_s"] == pytest.approx(FIRST_NOTE_S, abs=0.02)
    assert second["song_s"] == pytest.approx(back_to_s, abs=0.02)
    # About 6 s of waiting is gone, less what goes by before it notices the stop.
    session_s = again_at_s + (len(RIFF) - back_to) * NOTE_GAP_S
    assert live.recorder.duration_s < session_s - 3


# ── listening back ───────────────────────────────────────────────────────


def test_each_way_to_listen_has_the_right_sounds_in_step(store) -> None:
    song, band = write_song(store, 10)
    guitar = noise(6, 9, channels=1)
    piece = {"at_s": 0.5, "length_s": 5.0, "song_s": 3.0, "speed_pct": 100}
    take_id = add_take(store, guitar, [piece])

    heard = {way: mix_take(store, SONG, take_id, way)[0] for way in WAYS_TO_LISTEN}
    assert {len(audio) for audio in heard.values()} == {len(guitar)}
    middle = slice(SAMPLE_RATE, 5 * SAMPLE_RATE)
    from_song = slice(round(3.5 * SAMPLE_RATE), round(7.5 * SAMPLE_RATE))
    for way, expected in ((FULL_SONG, song), (BAND, band)):
        only_song = heard[way] - heard[JUST_ME]
        np.testing.assert_allclose(
            only_song[middle], expected[from_song], atol=1e-3, err_msg=way
        )
        assert not only_song[: SAMPLE_RATE // 2].any()  # quiet before the piece


def test_a_slowed_take_gets_the_song_at_the_same_speed(store) -> None:
    """The part slowed for listening back matches the whole track slowed for practice."""
    song, band = write_song(store, 20)
    length = 4 * SAMPLE_RATE
    piece = {"at_s": 0.0, "length_s": 4.0, "song_s": 6.0, "speed_pct": 75}
    take_id = add_take(store, np.zeros((length, 1)), [piece])
    for way, whole in ((FULL_SONG, song), (BAND, band)):
        heard, _ = mix_take(store, SONG, take_id, way)
        practiced = slow_down(whole, SAMPLE_RATE, 75)[8 * SAMPLE_RATE :][:length]
        part = practiced[SAMPLE_RATE : 2 * SAMPLE_RATE, 0]
        found_at = loudest_match(heard[:, 0], part)
        assert found_at / SAMPLE_RATE == pytest.approx(1.0, abs=0.01), way


def test_a_take_that_runs_past_the_song_is_padded_with_silence(store) -> None:
    write_song(store, 3)
    piece = {"at_s": 0.0, "length_s": 6.0, "song_s": -1.0, "speed_pct": 100}
    take_id = add_take(store, np.zeros((6 * SAMPLE_RATE, 1)), [piece])
    heard, _ = mix_take(store, SONG, take_id, BAND)
    assert not heard[:SAMPLE_RATE].any()
    assert heard[SAMPLE_RATE : 4 * SAMPLE_RATE].any()
    assert not heard[4 * SAMPLE_RATE :].any()


def test_a_song_saved_at_another_sample_rate_still_fits(store) -> None:
    write_song(store, 5)
    song_path = store.mix_path(SONG)
    seconds = np.arange(5 * 48000) / 48000
    soundfile.write(str(song_path), 0.2 * np.sin(2 * np.pi * 440 * seconds), 48000)
    piece = {"at_s": 0.0, "length_s": 4.0, "song_s": 0.0, "speed_pct": 100}
    take_id = add_take(store, np.zeros((4 * SAMPLE_RATE, 1)), [piece])
    heard, _ = mix_take(store, SONG, take_id, FULL_SONG)
    loudest_hz = np.abs(np.fft.rfft(heard[:, 0])).argmax() / 4
    assert loudest_hz == pytest.approx(440, abs=1)


def test_a_quiet_guitar_is_raised_and_nothing_goes_past_full_volume(store) -> None:
    write_song(store, 5)
    piece = {"at_s": 0.0, "length_s": 4.0, "song_s": 0.0, "speed_pct": 100}
    levels = []
    for loudness in (0.05, 1.0):
        guitar = noise(4, 9, channels=1) / 0.2 * loudness
        take_id = add_take(store, guitar, [piece])
        audio, _ = mix_take(store, SONG, take_id, JUST_ME)
        levels.append(float(np.abs(audio).max()))
        loud_mix, _ = mix_take(store, SONG, take_id, BAND, player_volume=5)
        assert np.abs(loud_mix).max() <= 1.0
    assert levels[0] == pytest.approx(levels[1], rel=0.05)


def test_a_silent_recording_does_not_crash(store) -> None:
    write_song(store, 2)
    take_id = add_take(store, np.zeros((SAMPLE_RATE, 1)))
    assert not mix_take(store, SONG, take_id, JUST_ME)[0].any()
    with pytest.raises(ValueError, match="Choose one of"):
        mix_take(store, SONG, take_id, "karaoke")


# ── the switch and the commands ──────────────────────────────────────────


def test_recording_is_off_until_the_player_says_yes(tmp_path) -> None:
    path = tmp_path / "settings.json"
    assert not load_settings(path).record_practice
    save_settings(Settings(record_practice=True, recording_asked=True), path)
    assert load_settings(path).record_practice


def test_an_older_settings_file_keeps_its_latency_and_asks_again(tmp_path) -> None:
    """Recording used to be on without asking, so a yes from then doesn't count."""
    path = tmp_path / "settings.json"
    path.write_text('{"schema_version": 1, "latency_ms": 40, "record_practice": true}')
    assert load_settings(path) == Settings(latency_ms=40)


@pytest.mark.parametrize(
    "text",
    ["{half a fi", '{"schema_version": 1, "latency_ms": 0, "record_practice": "no"}'],
)
def test_damaged_settings_never_turn_recording_on(tmp_path, text: str) -> None:
    path = tmp_path / "settings.json"
    path.write_text(text)
    assert not load_settings(path).record_practice


@pytest.mark.parametrize("extra", [[], ["--hands-free"]])
def test_practice_is_recorded_once_turned_on(
    sound_card, patient_sound_card, backing, store, tmp_path, monkeypatch, capsys, extra
) -> None:
    monkeypatch.chdir(tmp_path)
    notes = riff_from(FIRST_NOTE_S)
    monkeypatch.setattr(patient_sound_card, "player", play(tmp_path, notes))
    store.write_chart(SONG, "guitar", make_chart(RIFF))
    band = store.backing_path(SONG, "guitar")
    band.parent.mkdir(parents=True)
    backing.rename(band)

    assert cli_main(["record", "on"]) == 0
    assert cli_main(["practice", SONG, *extra]) == 0
    assert "Recorded as number 1" in capsys.readouterr().out
    assert saved_ids(store) == [1]
    [take] = store.read_takes(SONG)["takes"]
    [run] = store.read_history(SONG)["runs"]
    assert (take["played_at"], take["hit_pct"]) == (run["played_at"], run["hit_pct"])

    assert cli_main(["record", "off"]) == 0
    assert cli_main(["practice", SONG, *extra]) == 0
    assert "Recorded" not in capsys.readouterr().out
    assert saved_ids(store) == [1]
    assert not store.new_take_path(SONG).exists()


def test_a_run_with_nothing_played_is_not_kept(
    sound_card, backing, store, tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert cli_main(["record", "on"]) == 0
    monkeypatch.setattr(sound_card, "player", np.zeros(1000, dtype=np.float32))
    store.write_chart(SONG, "guitar", make_chart(RIFF))
    band = store.backing_path(SONG, "guitar")
    band.parent.mkdir(parents=True)
    backing.rename(band)
    assert cli_main(["practice", SONG]) == 0
    assert saved_ids(store) == []
    assert not store.new_take_path(SONG).exists()


def test_every_recording_can_be_deleted_at_once(store) -> None:
    write_song(store, 3)
    add_take(store, noise(1, 9, 1))
    add_take(store, noise(1, 9, 1))
    store.new_take_path(SONG).write_bytes(b"half a recording, after a crash")
    assert store.delete_every_take() == 2
    assert saved_ids(store) == []
    assert not list(store.root.glob("*/takes/*.wav"))
    assert store.delete_every_take() == 0


def test_listen_back_command(store, tmp_path, capsys) -> None:
    write_song(store, 3)
    songs = ["--songs", str(store.root)]
    piece = {"at_s": 0.0, "length_s": 1.0, "song_s": 0.0, "speed_pct": 100}
    add_take(store, noise(1, 9, 1), [piece])

    out = tmp_path / "out.wav"
    assert listen_back.main([SONG, *songs, "--take", "1", "--save", str(out)]) == 0
    assert soundfile.info(str(out)).duration == pytest.approx(1.0)
    assert listen_back.main([SONG, *songs, "--take", "1", "--star"]) == 0
    capsys.readouterr()
    assert listen_back.main([SONG, *songs]) == 0
    assert "*   1  2026-12-24 10:00" in capsys.readouterr().out
    assert listen_back.main([SONG, *songs, "--take", "9", "--star"]) == 1
    json.dumps(store.read_takes(SONG))  # plain data, ready for any screen
