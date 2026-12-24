"""Makes instrument sounds from scratch with numpy, for the benchmark clips.

Every function returns mono float audio at SAMPLE_RATE. Nothing here is a
recording, so the clips have no copyright and every note in them is known.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import butter, resample_poly, sosfilt

SAMPLE_RATE = 44100
_HIGHEST_OVERTONE_HZ = 9000
_OVERSAMPLE = 4  # distortion is run at 4x the sample rate so it doesn't alias


def midi_to_hz(midi: float) -> float:
    """The frequency of a MIDI note. 69 is A4, which is 440 Hz."""
    return 440.0 * 2 ** ((midi - 69) / 12)


# ── single notes ───────────────────────────────────────────────────────


def plucked_string(
    midi: float,
    length_s: float,
    rng: np.random.Generator,
    muted: bool = False,
) -> np.ndarray:
    """A plucked string: overtones that die away, the high ones fastest.

    muted=True is a palm mute, where everything dies away almost at once.
    """
    ring_out_s = 0.03
    t = _time_axis(length_s + ring_out_s)
    base_hz = midi_to_hz(midi)
    pick_position = 0.13 + 0.04 * rng.random()  # how far along the string it is picked
    decay = 14.0 if muted else 0.9
    decay_per_overtone = 1.6 if muted else 0.12

    audio = np.zeros_like(t)
    overtone = 1
    while overtone * base_hz < _HIGHEST_OVERTONE_HZ:
        # real strings are slightly sharp up high
        stretch = np.sqrt(1 + 0.00008 * overtone**2)
        strength = np.sin(np.pi * overtone * pick_position) / overtone
        fade = np.exp(-t * (decay + decay_per_overtone * overtone))
        phase = 2 * np.pi * rng.random()
        audio += (
            strength
            * fade
            * np.sin(2 * np.pi * overtone * base_hz * stretch * t + phase)
        )
        overtone += 1

    pick_noise = rng.standard_normal(len(t)) * np.exp(-t * 400) * 0.15
    return _fade_ends(audio + pick_noise, fade_out_s=ring_out_s)


def synth_tone(
    midi: float, length_s: float, rng: np.random.Generator, shape: str
) -> np.ndarray:
    """A synth note. shape is "saw_stack" (trance lead), "square", or "triangle"."""
    t = _time_axis(length_s)
    base_hz = midi_to_hz(midi)
    if shape == "saw_stack":
        audio = np.zeros_like(t)
        for detune_cents in (-14, -7, 0, 7, 14):
            audio += _overtone_wave(
                base_hz * 2 ** (detune_cents / 1200), t, rng, 1, 1.0
            )
        audio /= 3
    elif shape == "square":
        audio = _overtone_wave(base_hz, t, rng, 2, 1.0)
    else:
        audio = _overtone_wave(base_hz, t, rng, 2, 2.0)
    return _fade_ends(audio, fade_out_s=0.015)


def _overtone_wave(
    base_hz: float,
    t: np.ndarray,
    rng: np.random.Generator,
    step: int,
    falloff: float,
) -> np.ndarray:
    """Add up overtones 1, 1+step, 1+2*step... each weaker than the last."""
    audio = np.zeros_like(t)
    start = rng.random()
    overtone = 1
    while overtone * base_hz < _HIGHEST_OVERTONE_HZ:
        audio += (
            np.sin(2 * np.pi * overtone * (base_hz * t + start)) / overtone**falloff
        )
        overtone += step
    return audio


# ── drums ──────────────────────────────────────────────────────────────


def kick(rng: np.random.Generator) -> np.ndarray:
    """A bass drum: a low tone that drops in pitch, with a click at the start."""
    t = _time_axis(0.25)
    sweep_hz = 48 + 110 * np.exp(-t * 35)
    body = np.sin(2 * np.pi * np.cumsum(sweep_hz) / SAMPLE_RATE) * np.exp(-t * 14)
    click = rng.standard_normal(len(t)) * np.exp(-t * 500) * 0.3
    return body + click


def snare(rng: np.random.Generator) -> np.ndarray:
    """A snare drum: a burst of noise over a short tone."""
    t = _time_axis(0.2)
    rattle = band_pass(rng.standard_normal(len(t)), 900, 9000) * np.exp(-t * 22)
    body = np.sin(2 * np.pi * 190 * t) * np.exp(-t * 28) * 0.6
    return rattle + body


def hi_hat(rng: np.random.Generator) -> np.ndarray:
    """A closed hi-hat: a very short burst of high noise."""
    t = _time_axis(0.06)
    return band_pass(rng.standard_normal(len(t)), 7000, 16000) * np.exp(-t * 70)


# ── effects ────────────────────────────────────────────────────────────


def distort(audio: np.ndarray, gain: float) -> np.ndarray:
    """Overdriven guitar amp and speaker cabinet. Higher gain is heavier."""
    level = np.max(np.abs(audio)) or 1.0
    tightened = band_pass(audio / level, 70, 12000)
    high_rate = resample_poly(tightened, _OVERSAMPLE, 1)
    clipped = np.tanh(gain * high_rate + 0.15) - np.tanh(0.15)
    back_down = resample_poly(clipped, 1, _OVERSAMPLE)[: len(audio)]
    return band_pass(back_down, 75, 4800)


def add_room(
    audio: np.ndarray, rng: np.random.Generator, amount: float = 0.12
) -> np.ndarray:
    """Mix in a short, quiet room echo."""
    t = _time_axis(0.35)
    echo = rng.standard_normal(len(t)) * np.exp(-t * 14)
    echo /= np.sqrt(np.sum(echo**2))
    size = len(audio) + len(echo)
    wet = np.fft.irfft(np.fft.rfft(audio, size) * np.fft.rfft(echo, size), size)
    return audio + amount * wet[: len(audio)]


def band_pass(audio: np.ndarray, low_hz: float, high_hz: float) -> np.ndarray:
    """Keep only the sound between two frequencies."""
    sections = butter(
        2, [low_hz, high_hz], btype="bandpass", fs=SAMPLE_RATE, output="sos"
    )
    return sosfilt(sections, audio)


# ── helpers ────────────────────────────────────────────────────────────


def _time_axis(length_s: float) -> np.ndarray:
    """The time in seconds of every sample in a sound this long."""
    return np.arange(int(length_s * SAMPLE_RATE)) / SAMPLE_RATE


def _fade_ends(audio: np.ndarray, fade_out_s: float) -> np.ndarray:
    """Fade the first 2 ms and the last fade_out_s so notes don't click."""
    fade_in = min(int(0.002 * SAMPLE_RATE), len(audio))
    fade_out = min(int(fade_out_s * SAMPLE_RATE), len(audio))
    audio = audio.copy()
    audio[:fade_in] *= np.linspace(0, 1, fade_in)
    audio[len(audio) - fade_out :] *= np.linspace(1, 0, fade_out)
    return audio
