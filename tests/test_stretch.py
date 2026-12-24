"""
test_stretch.py — slowing a track down and cutting practice clips from it.

The riff below is made of plucked-string sounds at known times, so the tests
can check that the slowed audio still has the right notes at the right moments.
"""

import numpy as np
import pytest
import soundfile

from apollo import playalong, practice, stretch
from apollo.practice import Section
from apollo.scoring import score_session
from apollo.store import SongStore

SAMPLE_RATE = 44100
SONG_ID = "stretchtest"
RIFF = [40, 45, 52, 57, 64, 60, 55, 50]  # low E up to high E and back
NOTE_GAP_S = 0.5
SONG_LENGTH_S = 5.0


def _pluck(midi, length_s=0.45):
    """A decaying string-like tone."""
    freq_hz = 440.0 * 2 ** ((midi - 69) / 12)
    t = np.arange(int(SAMPLE_RATE * length_s)) / SAMPLE_RATE
    tone = sum(np.sin(2 * np.pi * freq_hz * k * t) / k for k in range(1, 7))
    return 0.2 * tone * np.exp(-5.0 * t)


def _riff_audio():
    """The riff as stereo audio, one note every half second."""
    audio = np.zeros(int(SAMPLE_RATE * SONG_LENGTH_S))
    for i, midi in enumerate(RIFF):
        start = int((0.5 + i * NOTE_GAP_S) * SAMPLE_RATE)
        note = _pluck(midi)
        audio[start : start + len(note)] += note
    return np.stack([audio, audio], axis=1).astype(np.float32)


def _riff_chart():
    notes = []
    for i, midi in enumerate(RIFF):
        start_s = 0.5 + i * NOTE_GAP_S
        notes.append(
            {
                "id": i,
                "start_s": start_s,
                "end_s": start_s + 0.45,
                "midi": midi,
                "string": 0,
                "fret": midi - 40,
                "chord": None,
            }
        )
    return {
        "schema_version": 1,
        "instrument": "guitar",
        "tuning": [40, 45, 50, 55, 59, 64],
        "capo": 0,
        "notes": notes,
    }


@pytest.fixture
def store(tmp_path):
    """A song folder with the riff as its backing track, plus the chart."""
    song_store = SongStore(tmp_path)
    backing = song_store.backing_path(SONG_ID, "guitar")
    backing.parent.mkdir(parents=True)
    soundfile.write(str(backing), _riff_audio(), SAMPLE_RATE)
    song_store.write_chart(SONG_ID, "guitar", _riff_chart())
    return song_store


@pytest.mark.parametrize("speed_pct", [50, 75, 90])
def test_slowed_audio_has_the_right_length(speed_pct):
    audio = _riff_audio()
    slowed = stretch.slow_down(audio, SAMPLE_RATE, speed_pct)
    assert slowed.shape == (round(len(audio) * 100 / speed_pct), 2)


@pytest.mark.parametrize("speed_pct", [50, 75])
def test_pitch_stays_the_same(speed_pct):
    """A steady 196 Hz tone is still 196 Hz when slowed (within 2 cents)."""
    t = np.arange(SAMPLE_RATE * 4) / SAMPLE_RATE
    tone = (0.3 * np.sin(2 * np.pi * 196.0 * t)).astype(np.float32)[:, None]
    slowed = stretch.slow_down(tone, SAMPLE_RATE, speed_pct)[:, 0]

    middle = slowed[SAMPLE_RATE : SAMPLE_RATE * 3] * np.hanning(SAMPLE_RATE * 2)
    spectrum = np.abs(np.fft.rfft(middle, n=SAMPLE_RATE * 40))
    heard_hz = np.argmax(spectrum) / 40
    assert abs(1200 * np.log2(heard_hz / 196.0)) < 2.0


def test_loud_songs_do_not_distort():
    """Slowing can push peaks past full volume, so the result is turned down."""
    loud = _riff_audio()
    loud = loud / np.abs(loud).max()
    slowed = stretch.slow_down(loud, SAMPLE_RATE, 70)
    assert np.abs(slowed).max() <= 1.0


@pytest.mark.parametrize("speed_pct", practice.SPEEDS_PCT)
def test_clip_and_chart_line_up_at_every_speed(store, speed_pct):
    """Score the slowed riff against its own chart: every note should be perfect.

    This checks pitch, timing, and the chart math together.
    """
    clip = stretch.prepare_clip(store, SONG_ID, "guitar", Section(1.0, 3.45), speed_pct)
    played = playalong.played_notes_from_file(clip.audio_path)
    # The lead-in plays the note before the section. It isn't part of the chart.
    played = [p for p in played if p.song_time_s > practice.LEAD_IN_S - 0.1]
    score = score_session(clip.chart["notes"], played)

    assert [r.note_id for r in score.results] == [1, 2, 3, 4, 5]
    assert score.perfect_pct == 100.0


@pytest.mark.parametrize("chord_mode, midis", [("roots", [48]), ("power", [48, 55])])
def test_clip_chart_uses_the_chord_setting(store, chord_mode, midis):
    """A C chord in the song becomes C, or C and G, in the clip."""
    chart = _riff_chart()
    first = {**chart["notes"][0], "start_s": 1.0, "end_s": 1.9}
    chart["notes"] = [
        {**first, "id": i, "midi": midi, "string": i + 1, "fret": fret}
        for i, (midi, fret) in enumerate([(48, 3), (52, 2), (55, 0)])
    ]
    store.write_chart(SONG_ID, "guitar", chart)
    clip = stretch.prepare_clip(
        store, SONG_ID, "guitar", Section(1.0, 1.9), 50, chord_mode
    )
    assert [note["midi"] for note in clip.chart["notes"]] == midis
    assert clip.chart["chord_mode"] == chord_mode
    assert {note["start_s"] for note in clip.chart["notes"]} == {practice.LEAD_IN_S}


def test_clip_has_lead_in_section_and_tail(store):
    clip = stretch.prepare_clip(store, SONG_ID, "guitar", Section(1.0, 3.0), 50)
    expected_s = practice.LEAD_IN_S + 2.0 / 0.5 + practice.TAIL_S
    assert soundfile.info(str(clip.audio_path)).duration == pytest.approx(expected_s)


def test_lead_in_is_silent_before_the_song_starts(store):
    """At 100%, a section starting at 0.5 s has 1.5 s of nothing before it."""
    clip = stretch.prepare_clip(store, SONG_ID, "guitar", Section(0.5, 2.0), 100)
    audio, _ = soundfile.read(str(clip.audio_path))
    assert np.abs(audio[: int(1.5 * SAMPLE_RATE)]).max() == 0.0


def test_clip_edges_are_silent_so_loops_do_not_click(store):
    clip = stretch.prepare_clip(store, SONG_ID, "guitar", Section(2.0, 3.0), 75)
    audio, _ = soundfile.read(str(clip.audio_path))
    assert np.abs(audio[0]).max() < 0.001
    assert np.abs(audio[-1]).max() < 0.001


def test_clip_keeps_its_first_note_after_the_song_is_prepped_again(store):
    section = Section(1.0, 2.0)
    chart = store.read_chart(SONG_ID, "guitar")
    before = stretch.prepare_clip(store, SONG_ID, "guitar", section, 75).chart
    for note in chart["notes"]:
        note["start_s"] -= 0.012
        note["end_s"] -= 0.012
    store.write_chart(SONG_ID, "guitar", chart)
    after = stretch.prepare_clip(store, SONG_ID, "guitar", section, 75).chart
    assert [n["id"] for n in after["notes"]] == [n["id"] for n in before["notes"]]


def test_slowed_track_is_reused(store, monkeypatch):
    first = stretch.slowed_backing(store, SONG_ID, "guitar", 75)
    monkeypatch.setattr(stretch, "slow_down", _should_not_run)
    assert stretch.slowed_backing(store, SONG_ID, "guitar", 75) == first


def test_slowed_track_is_remade_after_the_song_is_prepped_again(store):
    slowed = stretch.slowed_backing(store, SONG_ID, "guitar", 75)
    silence = np.zeros((SAMPLE_RATE * 2, 2), dtype=np.float32)
    soundfile.write(str(store.backing_path(SONG_ID, "guitar")), silence, SAMPLE_RATE)
    assert stretch.slowed_backing(store, SONG_ID, "guitar", 75) == slowed
    assert soundfile.info(str(slowed)).duration == pytest.approx(2.0 / 0.75, abs=0.001)


def test_only_one_slowed_track_is_kept(store):
    old = stretch.slowed_backing(store, SONG_ID, "guitar", 50)
    new = stretch.slowed_backing(store, SONG_ID, "guitar", 80)
    assert new.exists()
    assert not old.exists()


def test_full_speed_uses_the_normal_backing_track(store):
    path = stretch.slowed_backing(store, SONG_ID, "guitar", 100)
    assert path == store.backing_path(SONG_ID, "guitar")


def _should_not_run(*args):
    raise AssertionError("the slowed track should have been reused")
