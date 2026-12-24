"""The benchmark clips: short original pieces in different styles, with known notes.

Each clip copies the style of a kind of song (tuning, speed, sounds, layering)
but not its melody, so nothing here is copyrighted. A clip has a lead, which is
the part a player would want to learn, and a band behind it.

Music is written on a grid of sixteenth notes. A lead note is
(step, length in steps, pitches), where pitches holds one MIDI number or a chord.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from apollo.benchmark import instruments
from apollo.benchmark.instruments import SAMPLE_RATE

LeadNote = tuple[int, float, tuple[int, ...]]

_STEPS_PER_BAR = 16
_TAIL_S = 0.6  # silence left after the last bar for notes to ring out


@dataclass
class Clip:
    """One finished clip. Audio is stereo, shape (samples, 2)."""

    mix: np.ndarray
    lead: np.ndarray
    real_notes: list[dict]


@dataclass
class ClipRecipe:
    """Everything needed to make one clip."""

    name: str
    style: str
    like: str
    bpm: float
    bars: int
    lead_notes: list[LeadNote]
    lead_sound: str  # see _lead_note_audio
    bass_roots: list[int]  # one per bar
    bass_sound: str = "string"
    drums: str = "rock"
    pad_chords: list[tuple[int, ...]] | None = None  # one per bar
    sounding_shift: int = 0  # -12 when a pedal makes the guitar sound an octave lower


# ── the clips ──────────────────────────────────────────────────────────


def _repeat(
    pattern: list[LeadNote], bars: list[int], pattern_bars: int = 1
) -> list[LeadNote]:
    """Repeat a pattern, moved up or down by the number of semitones given for each time."""
    notes = []
    for index, move in enumerate(bars):
        first_step = index * pattern_bars * _STEPS_PER_BAR
        for step, length, pitches in pattern:
            notes.append((first_step + step, length, tuple(p + move for p in pitches)))
    return notes


def _power_chord(root: int) -> tuple[int, ...]:
    """The root, the fifth above it, and the octave."""
    return (root, root + 7, root + 12)


def _tremolo(tune: list[int], picks_per_note: int) -> list[LeadNote]:
    """Pick every note of the tune several times in a row, one pick per step."""
    return [
        (index * picks_per_note + pick, 1, (midi,))
        for index, midi in enumerate(tune)
        for pick in range(picks_per_note)
    ]


_CLASSIC_ROCK_RIFF = [
    (0, 2, (45,)),
    (2, 2, (48,)),
    (4, 4, _power_chord(50)),
    (8, 2, (52,)),
    (10, 2, (50,)),
    (12, 2, (48,)),
    (14, 2, (45,)),
]
_OCTAVE_RIFF = [
    (0, 6, (45,)),
    (6, 2, (45,)),
    (8, 3, (50,)),
    (11, 3, (48,)),
    (14, 2, (45,)),
    (16, 8, (43,)),
    (24, 8, (41,)),
]
_DOOM_RIFF = [
    (0, 6, _power_chord(37)),
    (6, 2, (40,)),
    (8, 4, (42,)),
    (12, 2, (40,)),
    (14, 2, (37,)),
    (16, 8, _power_chord(40)),
    (24, 4, (39,)),
    (28, 4, (38,)),
]
_CHUG_RIFF = [
    (0, 1, (38,)),
    (1, 1, (38,)),
    (2, 1, (38,)),
    (3, 2, _power_chord(41)),
    (6, 1, (38,)),
    (7, 1, (38,)),
    (8, 1, (38,)),
    (9, 1, (38,)),
    (10, 2, _power_chord(43)),
    (12, 1, (38,)),
    (13, 1, (38,)),
    (14, 2, _power_chord(39)),
]
_ELECTRONIC_METAL_RIFF = [
    (0, 1, (36,)),
    (2, 1, (36,)),
    (3, 1, (36,)),
    (4, 2, _power_chord(39)),
    (8, 1, (36,)),
    (10, 1, (36,)),
    (11, 1, (36,)),
    (12, 4, _power_chord(41)),
]
_TRANCE_LEAD = (
    [(step, 1, (71,)) for step in range(5)]
    + [(step, 1, (71,)) for step in range(6, 11)]
    + [(12, 1, (76,)), (13, 1, (76,)), (14, 1, (74,)), (15, 1, (74,))]
)
_JPOP_LEAD = [
    (0, 2, (64,)),
    (2, 2, (67,)),
    (4, 2, (69,)),
    (6, 2, (71,)),
    (8, 3, (74,)),
    (11, 1, (71,)),
    (12, 2, (69,)),
    (14, 2, (67,)),
]
_CHIPTUNE_LEAD = [
    (0, 1, (72,)),
    (1, 1, (76,)),
    (2, 2, (79,)),
    (4, 1, (77,)),
    (5, 1, (76,)),
    (6, 2, (74,)),
    (8, 1, (76,)),
    (9, 1, (77,)),
    (10, 2, (81,)),
    (12, 2, (79,)),
    (14, 2, (76,)),
]
_FINGERPICKED = [
    (0, 4, (45,)),
    (2, 4, (57,)),
    (4, 4, (60,)),
    (6, 4, (64,)),
    (8, 4, (52,)),
    (10, 4, (60,)),
    (12, 4, (57,)),
    (14, 2, (64,)),
]
_OPEN_CHORDS = {
    "G": (43, 47, 50, 55, 59, 67),
    "Em": (40, 47, 52, 55, 59, 64),
    "C": (48, 52, 55, 60, 64),
    "D": (50, 57, 62, 66),
}


def _strummed(chord_names: list[str]) -> list[LeadNote]:
    """Strum one open chord per bar, five times in the same rhythm."""
    notes = []
    for bar, name in enumerate(chord_names):
        for step, length in ((0, 4), (4, 4), (8, 2), (10, 2), (12, 4)):
            notes.append((bar * _STEPS_PER_BAR + step, length, _OPEN_CHORDS[name]))
    return notes


RECIPES = [
    ClipRecipe(
        "classic_rock",
        "Classic rock",
        "School of Rock style songs",
        112,
        6,
        _repeat(_CLASSIC_ROCK_RIFF, [0, 0, 5, 0, 7, 0]),
        "drive",
        [33, 33, 38, 33, 40, 33],
    ),
    ClipRecipe(
        "octave_riff",
        "Octave-down pedal riff",
        "Seven Nation Army",
        122,
        6,
        _repeat(_OCTAVE_RIFF, [0, 0, 2], pattern_bars=2),
        "drive",
        [33, 31, 33, 31, 35, 33],
        sounding_shift=-12,
    ),
    ClipRecipe(
        "doom_downtuned",
        "Slow downtuned metal",
        "Into the Void",
        76,
        4,
        _repeat(_DOOM_RIFF, [0, 0], pattern_bars=2),
        "heavy",
        [25, 28, 25, 28],
    ),
    ClipRecipe(
        "metal_chugs",
        "Fast palm-muted metal",
        "Devil Trigger",
        160,
        8,
        _repeat(_CHUG_RIFF, [0, 0, 2, 0, 0, 0, 3, 0]),
        "chug",
        [26, 26, 28, 26, 26, 26, 29, 26],
        pad_chords=[(62, 65, 69), (62, 65, 69), (64, 67, 71), (62, 65, 69)] * 2,
    ),
    ClipRecipe(
        "tremolo_lead",
        "Fast tremolo-picked lead",
        "metal and surf leads",
        165,
        6,
        _tremolo(
            [
                69,
                72,
                71,
                67,
                69,
                64,
                65,
                67,
                69,
                72,
                74,
                76,
                74,
                72,
                71,
                69,
                67,
                69,
                71,
                72,
                71,
                67,
                64,
                69,
            ],
            4,
        ),
        "heavy",
        [33, 29, 31, 28, 33, 33],
    ),
    ClipRecipe(
        "electronic_metal",
        "Electronic metal",
        "Steel",
        140,
        6,
        _repeat(_ELECTRONIC_METAL_RIFF, [0, 0, 3, 0, 0, -1]),
        "chug",
        [24, 24, 27, 24, 24, 23],
        bass_sound="saw_stack",
        drums="dance",
        pad_chords=[
            (60, 63, 67),
            (60, 63, 67),
            (63, 67, 70),
            (60, 63, 67),
            (60, 63, 67),
            (59, 62, 66),
        ],
    ),
    ClipRecipe(
        "trance_synth",
        "Trance, synth lead, no guitar",
        "Sandstorm",
        136,
        6,
        _repeat(_TRANCE_LEAD, [0, 0, 5, 0, -2, 0]),
        "saw_stack",
        [28, 28, 33, 28, 26, 28],
        bass_sound="saw_stack",
        drums="dance",
    ),
    ClipRecipe(
        "jpop_electronic",
        "J-pop electronic, synth lead",
        "Bad Apple",
        138,
        6,
        _repeat(_JPOP_LEAD, [0, 0, -2, 0, 3, 0]),
        "square",
        [28, 28, 26, 28, 31, 28],
        bass_sound="square",
        drums="dance",
        pad_chords=[
            (52, 55, 59),
            (52, 55, 59),
            (50, 53, 57),
            (52, 55, 59),
            (55, 58, 62),
            (52, 55, 59),
        ],
    ),
    ClipRecipe(
        "chiptune",
        "Video game chiptune",
        "8-bit game music",
        150,
        6,
        _repeat(_CHIPTUNE_LEAD, [0, 0, -3, 0, 2, 0]),
        "square",
        [36, 36, 33, 36, 38, 36],
        bass_sound="triangle",
        drums="rock",
    ),
    ClipRecipe(
        "fingerpicked",
        "Clean fingerpicked guitar",
        "acoustic ballads",
        92,
        4,
        _repeat(_FINGERPICKED, [0, 0, 3, 0]),
        "clean",
        [33, 33, 36, 33],
        drums="none",
        pad_chords=[(69, 72, 76), (69, 72, 76), (72, 75, 79), (69, 72, 76)],
    ),
    ClipRecipe(
        "strummed_pop",
        "Strummed open chords",
        "campfire pop",
        104,
        4,
        _strummed(["G", "Em", "C", "D"]),
        "clean",
        [31, 28, 36, 38],
    ),
]


# ── turning a recipe into audio ────────────────────────────────────────


def make_clip(recipe: ClipRecipe) -> Clip:
    """Build the clip's audio and its list of real notes. Same result every time."""
    rng = np.random.default_rng(seed=sum(recipe.name.encode()))
    lead = _lead_track(recipe, rng)
    band = _bass_track(recipe, rng) + _pad_track(recipe, rng) + _drum_track(recipe, rng)
    mix = lead + band
    loudest = np.max(np.abs(mix))
    return Clip(
        mix=0.9 * mix / loudest,
        lead=0.9 * lead / np.max(np.abs(lead)),
        real_notes=_real_notes(recipe),
    )


def _step_s(recipe: ClipRecipe) -> float:
    """How long one step (a sixteenth note) lasts."""
    return 60 / recipe.bpm / 4


def _real_notes(recipe: ClipRecipe) -> list[dict]:
    """The notes a player should be told to play, in time order."""
    step_s = _step_s(recipe)
    return [
        {"start_s": step * step_s, "end_s": (step + length) * step_s, "midi": midi}
        for step, length, pitches in sorted(recipe.lead_notes)
        for midi in pitches
    ]


def _silence(recipe: ClipRecipe) -> np.ndarray:
    """An empty track as long as the clip, for sounds to be added to."""
    length_s = recipe.bars * _STEPS_PER_BAR * _step_s(recipe) + _TAIL_S
    return np.zeros(int(length_s * SAMPLE_RATE))


def _add_at(track: np.ndarray, sound: np.ndarray, start_s: float) -> None:
    """Add a sound into the track, cutting off anything past the end."""
    start = int(start_s * SAMPLE_RATE)
    end = min(start + len(sound), len(track))
    track[start:end] += sound[: end - start]


def _lead_track(recipe: ClipRecipe, rng: np.random.Generator) -> np.ndarray:
    """The lead in stereo. Heavy guitars are played twice, one take on each side."""
    is_double_tracked = recipe.lead_sound in ("heavy", "chug")
    takes = [_lead_take(recipe, rng) for _ in range(2 if is_double_tracked else 1)]
    left, right = takes[0], takes[-1]
    return _set_level(np.stack([left, right], axis=1), 0.16)


def _lead_take(recipe: ClipRecipe, rng: np.random.Generator) -> np.ndarray:
    """Play the lead once from start to end, in mono."""
    track = _silence(recipe)
    step_s = _step_s(recipe)
    for step, length, pitches in recipe.lead_notes:
        for midi in pitches:
            sound = _lead_note_audio(
                recipe.lead_sound,
                midi + recipe.sounding_shift,
                length * step_s,
                is_chord=len(pitches) > 1,
                rng=rng,
            )
            _add_at(track, sound, step * step_s)

    # The amp comes after all strings are added, so chord notes distort together.
    amp_gain = {"drive": 5, "heavy": 18, "chug": 18}.get(recipe.lead_sound)
    if amp_gain:
        track = instruments.distort(track, amp_gain)
    return instruments.add_room(track, rng)


def _lead_note_audio(
    sound: str,
    midi: int,
    length_s: float,
    is_chord: bool,
    rng: np.random.Generator,
) -> np.ndarray:
    """One lead note. "chug" palm-mutes single notes and lets chords ring."""
    if sound in ("saw_stack", "square"):
        return instruments.synth_tone(midi, length_s * 0.9, rng, sound)
    muted = sound == "chug" and not is_chord
    return instruments.plucked_string(midi, length_s, rng, muted=muted)


def _bass_track(recipe: ClipRecipe, rng: np.random.Generator) -> np.ndarray:
    """Eighth notes on the root of each bar."""
    track = _silence(recipe)
    step_s = _step_s(recipe)
    for bar, root in enumerate(recipe.bass_roots):
        for step in range(0, _STEPS_PER_BAR, 2):
            if recipe.bass_sound == "string":
                sound = instruments.plucked_string(root, 1.8 * step_s, rng)
            else:
                sound = instruments.synth_tone(
                    root, 1.8 * step_s, rng, recipe.bass_sound
                )
            _add_at(track, sound, (bar * _STEPS_PER_BAR + step) * step_s)
    track = instruments.band_pass(track, 30, 1200)
    return _set_level(np.stack([track, track], axis=1), 0.12)


def _pad_track(recipe: ClipRecipe, rng: np.random.Generator) -> np.ndarray:
    """Long, quiet synth chords, one per bar."""
    track = _silence(recipe)
    if recipe.pad_chords is None:
        return np.stack([track, track], axis=1)
    bar_s = _STEPS_PER_BAR * _step_s(recipe)
    for bar, chord in enumerate(recipe.pad_chords):
        for midi in chord:
            _add_at(
                track,
                instruments.synth_tone(midi, bar_s, rng, "saw_stack"),
                bar * bar_s,
            )
    track = instruments.add_room(
        instruments.band_pass(track, 200, 3000), rng, amount=0.3
    )
    return _set_level(np.stack([track, track], axis=1), 0.05)


def _drum_track(recipe: ClipRecipe, rng: np.random.Generator) -> np.ndarray:
    """Kick, snare, and hi-hat in stereo, or silence for a clip without drums."""
    track = _silence(recipe)
    if recipe.drums == "none":
        return np.stack([track, track], axis=1)
    kick_steps = (0, 4, 8, 12) if recipe.drums == "dance" else (0, 6, 8)
    step_s = _step_s(recipe)
    for bar in range(recipe.bars):
        bar_start_s = bar * _STEPS_PER_BAR * step_s
        for step in kick_steps:
            _add_at(track, 1.0 * instruments.kick(rng), bar_start_s + step * step_s)
        for step in (4, 12):
            _add_at(track, 0.8 * instruments.snare(rng), bar_start_s + step * step_s)
        for step in range(0, _STEPS_PER_BAR, 2):
            _add_at(track, 0.35 * instruments.hi_hat(rng), bar_start_s + step * step_s)
    track = instruments.add_room(track, rng, amount=0.08)
    return _set_level(np.stack([track, track], axis=1), 0.11)


def _set_level(audio: np.ndarray, loudness: float) -> np.ndarray:
    """Scale audio to an average loudness (RMS), leaving silence alone."""
    current = np.sqrt(np.mean(audio**2))
    if current == 0:
        return audio
    return audio * (loudness / current)
