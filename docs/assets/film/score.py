"""Synthesise the soundtrack of the film: uv run --with numpy --with scipy score.py score.wav

A light accompaniment: 120 beats a minute, one bar = 2 seconds, D major. The music is computed
here. Keys, paper, marker and whoosh are recordings in sfx/, all CC0 (see THIRD_PARTY.md).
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


def clap():
    t = clock(0.18)
    x = band(random.normal(size=len(t)), 1100, 4200)
    return x * (np.exp(-t * 28) + 0.6 * np.exp(-((t - 0.018) ** 2) / 2e-5))


def hop(n, seconds=0.16):  # the agent jumps: a short round note that slides up
    t = clock(seconds)
    f = note(n) * (1 + 0.5 * t / seconds)
    return np.sin(sweep(f)) * np.sin(np.pi * np.minimum(t / seconds, 1)) ** 0.7


def thud(f=62, seconds=0.35):  # and lands
    t = clock(seconds)
    return np.sin(sweep(f + 60 * np.exp(-t * 45))) * np.exp(-t * 11)


def air(seconds, low, high):  # something large moves past
    t = clock(seconds)
    x = band(random.normal(size=len(t)), low, high)
    return x * np.sin(np.pi * t / seconds) ** 2


# --- the accompaniment: one chord a bar, D, B minor, G, A. It opens up when the agent lands on the map
CHORDS = [(0, 4, 7, 14), (-3, 0, 4, 11), (-7, 0, 4, 9), (-5, 2, 7, 11)]
LANDS, FOLDS = 7, 18  # bars
for bar in range(20):
    start, wrong = bar * 2.0, bar == 3
    chord = (-3, 0, 3, 6) if wrong else CHORDS[0] if bar >= FOLDS else CHORDS[(bar - LANDS) % 4]
    full = LANDS <= bar < FOLDS
    level = 0.5 if bar < 3 or wrong else 0.75 if bar < LANDS else 1.0
    t = clock(2.1)
    pad = sum(np.sin(2 * np.pi * note(n + d) * t + n) for n in chord for d in (0, 0.06, 12.04))
    put(wet, start, pad * np.minimum(t / 0.3, 1) * np.minimum((2.1 - t) / 0.3, 1), 0.014)
    if bar >= FOLDS:
        continue
    for step, pick in enumerate((0, 2, 1, 3, 2, 1, 3, 2)):
        if (bar < 3 and step % 2) or (wrong and step):
            continue
        tone, at = key(note(chord[pick] + 12)), start + step * 0.25
        put(music, at, tone, (0.34 if step % 4 == 0 else 0.24) * level, 0.35 * (-1) ** step)
        put(wet, at, tone, 0.09 * level, -0.35 * (-1) ** step)
    if bar >= 1 and not wrong:
        t = clock(0.42)
        for beat in (0, 1.5, 2, 3.5) if full else (0, 2):
            low = np.sin(2 * np.pi * note(chord[0] - 12) * t)
            low = low + 0.35 * np.sin(2 * np.pi * note(chord[0]) * t)
            shape = np.exp(-t * 5) * np.minimum(t / 0.01, 1)
            put(music, start + beat * 0.5, low * shape, 0.21 * level)
    for beat in range(4):
        at = start + beat * 0.5
        if full or (bar >= 4 and beat % 2 == 0):
            put(dry, at, kick(), 0.32 if full else 0.2)
        if full and beat % 2:
            put(dry, at, clap(), 0.09, 0.1)
        if bar >= 4:
            put(dry, at + 0.25, hat(0.03), 0.10, 0.25)
        if 15 <= bar < FOLDS:  # the race
            put(dry, at + 0.125, hat(0.02), 0.05, -0.25)
            put(dry, at + 0.375, hat(0.02), 0.05, -0.25)

# --- what the picture does
SCALE = (0, 2, 4, 7, 9, 12, 14, 16, 19, 21, 24, 26)
for at in (0.5, 2.58, 3.0, 3.42, 3.88, 4.42):  # from file to file
    put(dry, at, thud(), 0.34)
    put(dry, at - 0.03, clip("page"), 0.26, 0.2)
for i, at in enumerate((2.2, 2.62, 3.04, 3.46, 3.96, 6.95, 16.7, 26.0)):
    put(dry, at, hop((0, 2, 0, 2, 4, 7, 7, 4)[i]), 0.2)
put(dry, 0.6, clip("keys", 180, seconds=0.9), 0.34, 0.25)  # the question
for at in (14.55, 21.35):
    put(dry, at, clip("keys", 180, seconds=0.6), 0.30, -0.2)
for at in (4.55, 18.95, 23.75):  # an answer opens
    put(dry, at, hop(12, 0.1), 0.18)
put(dry, 5.5, clip("marker", 250), 0.32, 0.3)  # the date in the other file
for n, at in ((-5, 5.95), (-6, 6.13)):  # outdated
    put(wet, at, key(note(n), 0.9), 0.95)
put(dry, 7.5, air(2.7, 500, 5000), 0.10)  # the reading light, column by column
for i in range(7):
    at = 7.88 + i * 0.327
    put(dry, at, clip("marker", 250, 1.0 + 0.05 * i), 0.15, -0.6 + 0.2 * i)
    put(dry, at, key(note(SCALE[i] + 12), 0.3), 0.2, -0.6 + 0.2 * i)
for i in range(20):  # sentences arrive on the map
    put(
        wet,
        10.5 + i * 0.12,
        bell(note(SCALE[(i * 5) % 12] + 12)),
        0.045 + 0.002 * i,
        (-0.5, 0.5)[i % 2],
    )
put(dry, 9.3, air(1.8, 200, 1800), 0.12)  # the desk tilts, the map unfolds
put(wet, 11.5, bell(note(12)), 0.2)
put(dry, 14.42, thud(48, 0.7), 0.75)  # the agent lands on the map
put(dry, 13.75, air(0.75, 300, 2500), 0.12)
for i, n in enumerate((12, 16, 19, 24)):  # the question runs through the map
    put(wet, 15.5 + i * 0.09, bell(note(n)), 0.16, (-0.5, 0.5, -0.3, 0.3)[i])
for at in (16.8, 16.95, 22.35, 22.5):  # pages come up
    put(dry, at, clip("page"), 0.36, 0.2)
for at in (16.7, 20.75, 22.3, 25.75, 27.8, 28.7):
    put(dry, at - 0.03, clip("whoosh"), 0.12)
put(dry, 18.25, clip("marker", 250), 0.34, 0.1)  # the old rule is struck out
for n, at in ((12, 18.95), (16, 19.03), (19, 19.11), (24, 19.19)):  # correct
    put(wet, at, bell(note(n)), 0.24)
for i in range(6):  # rows match, then their amounts add up
    put(dry, 23.2 + i * 0.05, key(note(SCALE[i] + 12), 0.2), 0.12, 0.4)
    put(wet, 23.95 + i * 0.14, bell(note(SCALE[i + 2] + 12)), 0.15, -0.3)
for n, at in ((19, 24.8), (24, 24.9)):
    put(wet, at, bell(note(n)), 0.22)
put(dry, 26.75, thud(), 0.3)
put(dry, 27.05, clip("page"), 0.45, -0.3)  # a new file, one thread, one note
put(dry, 27.25, thud(70), 0.45, -0.3)
for i in range(4):
    put(dry, 27.9 + i * 0.16, key(note((0, 4, 7, 12)[i] + 12), 0.25), 0.2, -0.3)
put(wet, 28.6, bell(note(24)), 0.26)
put(dry, 29.78, air(0.6, 300, 3500), 0.2)  # two halves
SPAN, RATIO = 2.6, 865 / 1053  # the race, in the measured proportion
for lane, (long, n, pan) in enumerate(((SPAN, 0, -0.4), (SPAN * RATIO, 12, 0.4))):
    for i in range(1, 9):
        put(dry, 30.45 + long * i / 8, key(note(n + SCALE[i % 5]), 0.18), 0.2 + 0.06 * lane, pan)
for n in (12, 16, 19):
    put(wet, 30.45 + SPAN * RATIO, bell(note(n)), 0.2, 0.3)
put(dry, 30.45 + SPAN, thud(), 0.3, -0.3)
for i in range(3):  # the results
    put(dry, 33.32 + i * 0.14, thud(80), 0.3, (i - 1) * 0.4)
    put(wet, 33.62 + i * 0.14, bell(note((12, 16, 19)[i])), 0.18, (i - 1) * 0.4)
put(dry, 36.15, air(0.9, 250, 3000), 0.2)  # everything folds into the logo
for i, n in enumerate((12, 16, 19, 24)):
    put(wet, 36.9 + i * 0.07, bell(note(n)), 0.2, (-0.4, 0.4)[i % 2])
for k, n in enumerate((0, 7, 12, 16, 19)):
    put(wet, 37.55 + k * 0.04, key(note(n), 2.2), 0.42, (k - 2) * 0.2)
t = clock(2.2)
put(music, 37.55, np.sin(2 * np.pi * note(-12) * t) * np.exp(-t * 1.4), 0.32)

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
