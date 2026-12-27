"""Synthesise the soundtrack of the film: uv run --with numpy --with scipy score.py score.wav

A light, even accompaniment: 120 beats a minute, one bar = 2 seconds, D major. The music is computed
here. Keys, paper and marker are recordings in sfx/, all CC0 (see THIRD_PARTY.md).
Times are film times, see film.js.
"""

import sys
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, sosfilt

RATE, LENGTH = 48000, 40.0
random = np.random.default_rng(7)
dry = np.zeros((int(RATE * LENGTH), 2))
wet = np.zeros_like(dry)  # goes through the reverb
music = np.zeros_like(dry)  # ducks under the kick


def clock(seconds):
    return np.arange(int(RATE * seconds)) / RATE


def band(x, low, high):
    if low and high:
        return sosfilt(butter(2, [low, high], "band", fs=RATE, output="sos"), x)
    kind, edge = ("low", high) if high else ("high", low)
    return sosfilt(butter(2, edge, kind, fs=RATE, output="sos"), x)


def shelf(x, edge, kind):  # what a gentle filter passes; add or take away a share of it
    return sosfilt(butter(1, edge, kind, fs=RATE, output="sos"), x, axis=0)


def put(bus, at, sound, gain=1.0, pan=0.0):
    start = int(at * RATE)
    sound = sound[: max(0, len(bus) - start)]
    left, right = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
    bus[start : start + len(sound)] += np.stack([sound * left, sound * right], 1) * gain * 1.2


def clip(name, low=0, speed=1.0, start=0.0, seconds=None):
    """A recording from sfx/, at peak 1, without the rumble below `low`, with soft edges."""
    rate, x = wavfile.read(Path(__file__).parent / "sfx" / f"{name}.wav")
    assert rate == RATE and x.ndim == 1
    x = x[int(start * RATE) :][: int(seconds * RATE) if seconds else None] / 32768
    x = np.interp(np.arange(0, len(x) - 1, speed), np.arange(len(x)), x)
    if low:
        x = band(x, low, 0)
    edge = min(len(x) // 4, int(0.004 * RATE)), min(len(x) // 3, int(0.03 * RATE))
    x[: edge[0]] *= np.linspace(0, 1, edge[0])
    x[-edge[1] :] *= np.linspace(1, 0, edge[1])
    return x / np.abs(x).max()


def note(semitones):  # 0 = D3
    return 146.83 * 2 ** (semitones / 12)


def sweep(f):  # phase of a changing frequency
    return 2 * np.pi * np.cumsum(f) / RATE


def kick():
    t = clock(0.3)
    return np.sin(sweep(52 + 70 * np.exp(-t * 40))) * np.exp(-t * 13)


def hat(long=0.045):
    t = clock(0.16)
    return band(random.normal(size=len(t)), 7500, 0) * np.exp(-t / long)


def key(f, seconds=1.4):  # soft electric piano
    t = clock(seconds)
    bark = np.sin(2 * np.pi * 2 * f * t) * np.exp(-t * 6) * 1.5
    return (
        (np.sin(2 * np.pi * f * t + bark) + 0.12 * np.sin(2 * np.pi * 4 * f * t) * np.exp(-t * 9))
        * np.exp(-t * 3.2)
        * np.minimum(t / 0.004, 1)
        * 0.4
    )


def bell(f):
    t = clock(2.0)
    return (
        sum(
            a * np.sin(2 * np.pi * f * m * t) * np.exp(-t * d)
            for m, a, d in ((1, 1, 2.2), (2.76, 0.5, 4), (5.4, 0.25, 7))
        )
        * 0.4
    )


# --- the accompaniment: one chord a bar, D, B minor, G, A
CHORDS = [(0, 4, 7, 14), (-3, 0, 4, 11), (-7, 0, 4, 9), (-5, 2, 7, 11)]
MOOD = [(-3, 0, 4, 7), (-7, -3, 0, 4)]  # while the answer is wrong
for bar in range(20):
    start, wrong = bar * 2.0, 4 <= bar < 6
    chord = MOOD[bar - 4] if wrong else CHORDS[bar % 4]
    if bar == 19:
        chord = CHORDS[0]
    level = 0.55 if bar < 2 or wrong else 0.8 if bar < 10 else 1.0
    t = clock(2.1)
    pad = sum(np.sin(2 * np.pi * note(n + d) * t + n) for n in chord for d in (0, 0.06, 12.04))
    put(wet, start, pad * np.minimum(t / 0.3, 1) * np.minimum((2.1 - t) / 0.3, 1), 0.012)
    if bar == 19:
        for k, n in enumerate((0, 7, 12, 16, 19)):
            put(wet, start + k * 0.05, key(note(n), 2.0), 0.35, (k - 2) * 0.2)
        put(
            music,
            start,
            np.sin(2 * np.pi * note(-12) * clock(1.8)) * np.exp(-clock(1.8) * 1.6),
            0.25,
        )
        continue
    for step, pick in enumerate((0, 2, 1, 3, 2, 1, 3, 2)):
        if bar < 2 and step % 2:
            continue
        tone, at = key(note(chord[pick] + 12)), start + step * 0.25
        put(music, at, tone, (0.34 if step % 4 == 0 else 0.24) * level, 0.35 * (-1) ** step)
        put(wet, at, tone, 0.09 * level, -0.35 * (-1) ** step)
    if bar >= 2:
        t = clock(0.42)
        for beat in (0, 1.5, 2) if not wrong else (0,):
            low = np.sin(2 * np.pi * note(chord[0] - 12) * t) + 0.35 * np.sin(
                2 * np.pi * note(chord[0]) * t
            )
            put(
                music,
                start + beat * 0.5,
                low * np.exp(-t * 5) * np.minimum(t / 0.01, 1),
                0.19 * level,
            )
    if bar >= 6:
        for beat in range(4):
            if beat % 2 == 0:
                put(dry, start + beat * 0.5, kick(), 0.30)
            put(dry, start + beat * 0.5 + 0.25, hat(0.03), 0.10, 0.25)

# --- what the picture does
put(dry, 0.4, clip("keys", 180, seconds=1.0), 0.42, 0.25)  # the question
for at in (4.2, 7.8, 20.8, 21.1):  # a page opens, a marker runs over it
    put(dry, at - 0.05, clip("page"), 0.34, 0.2)
    put(dry, at + 0.45, clip("marker", 250), 0.22, 0.2)
for n, at in ((-5, 9.6), (-6, 9.78)):  # outdated
    put(wet, at, key(note(n), 0.9), 0.85)
for i in range(9):  # the folder is read, file by file
    put(dry, 12.5 + i * 0.16, key(note((0, 2, 4, 7, 9, 12, 14, 16, 19)[i] + 12), 0.3), 0.22, -0.5)
for i, at in enumerate((14.2, 14.9, 16.4, 16.7, 17.0)):  # cards of the map
    put(wet, at, bell(note((12, 14, 16, 19, 24)[i])), 0.13, 0.3)
for n, at in ((12, 22.7), (16, 22.8), (19, 22.9), (24, 23.0)):  # correct
    put(wet, at, bell(note(n)), 0.24)
for i in range(4):
    put(wet, 27.3 + i * 0.6, bell(note((12, 16, 19, 24)[i])), 0.12, (-0.4, 0.4)[i % 2])
for at in (3.4, 7.4, 12, 20, 27, 33, 37):  # a new sentence at the top
    put(dry, at - 0.05, clip("whoosh"), 0.10)

# --- mix
if len(sys.argv) > 2:  # the parts, for measuring
    np.savez(sys.argv[2], dry=dry, wet=wet, music=music)
t = clock(1.4)
room = np.stack(
    [band(random.normal(size=len(t)), 300, 6000) * np.exp(-t * 4.5) for _ in range(2)], 1
)
room /= np.sqrt((room**2).sum(0))
tail = np.stack(
    [fftconvolve(wet[:, k] + 0.2 * music[:, k], room[:, k])[: len(dry)] for k in range(2)], 1
)
mix = dry + 1.5 * music + 0.7 * wet + 0.5 * tail
mix = np.stack([band(mix[:, k], 40, 0) for k in range(2)], 1)
mix += 1.3 * shelf(mix, 1500, "high")  # laptops and phones: a little more voice above
mix = np.tanh(mix / np.percentile(np.abs(mix), 99.8) * 0.9)
fade = np.clip((LENGTH - np.arange(len(mix)) / RATE) / 0.8, 0, 1)[:, None]
mix = mix * fade / np.abs(mix).max() * 0.7
wavfile.write(sys.argv[1], RATE, (mix * 32767).astype(np.int16))
