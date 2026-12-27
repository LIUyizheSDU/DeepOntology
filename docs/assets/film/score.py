"""Synthesise the soundtrack of the film: uv run --with numpy --with scipy score.py score.wav

120 beats a minute, one bar = 2 seconds, D minor. The music is computed here. Keys, paper, marker,
stamp and the weight under the big hits are recordings in sfx/, all CC0 (see THIRD_PARTY.md).
Times are film times, see film.js.
"""

import sys
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, sosfilt

RATE, LENGTH = 48000, 28.0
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


def into(at, seconds, gain):  # a reversed crash that ends on the hit
    crash = clip("crash", 300)[-int(seconds * RATE) :]
    crash *= np.linspace(0, 1, len(crash)) ** 0.7
    put(dry, at - seconds, crash, gain)
    put(wet, at - seconds, crash, gain * 0.5)


def note(semitones):  # 0 = D3
    return 146.83 * 2 ** (semitones / 12)


def sweep(f):  # phase of a changing frequency
    return 2 * np.pi * np.cumsum(f) / RATE


def saw(f, t, phase=0.0):  # band-limited enough after the filters below
    return 2 * ((f * t + phase) % 1) - 1


def kick():
    t = clock(0.4)
    return (
        np.sin(sweep(46 + 130 * np.exp(-t * 38))) * np.exp(-t * 9)
        + 0.12 * np.sin(2 * np.pi * 180 * t) * np.exp(-t * 30)
        + 0.30 * random.normal(size=len(t)) * np.exp(-t * 400)
    )


def boom(size=1.0):
    t = clock(2.4)
    low = np.sin(sweep(38 + 70 * np.exp(-t * 9))) * np.exp(-t * 3.4)
    crack = band(random.normal(size=len(t)), 0, 2600) * np.exp(-t * 11)
    return np.tanh((low * 1.3 + crack * 1.1) * 1.4) * 0.8 * size


def clap():
    t = clock(0.28)
    shape = sum(np.exp(-np.maximum(t - d, 0) * 38) * (t >= d) for d in (0, 0.011, 0.023))
    return band(random.normal(size=len(t)), 900, 6500) * shape * 0.5


def hat(long=0.045):
    t = clock(0.16)
    return band(random.normal(size=len(t)), 7500, 0) * np.exp(-t / long)


def whoosh(seconds, up=True, top=5200):
    t = clock(seconds)
    u = t / seconds if up else 1 - t / seconds
    noise, out = random.normal(size=len(t)), np.zeros(len(t))
    for k in range(8):  # crossfade a row of band filters
        centre = 180 * (top / 180) ** (k / 7)
        out += band(noise, centre * 0.7, centre * 1.4) * np.exp(-((u * 7 - k) ** 2) / 0.9)
    return out * u**2.2


def pluck(f, bright=2600):
    t = clock(0.5)
    tone = saw(f, t) + saw(f * 1.006, t, 0.3) + 0.6 * np.sign(np.sin(2 * np.pi * f / 2 * t))
    return band(tone, 0, bright) * np.exp(-t * 11) * 0.3


def bell(f):
    t = clock(2.0)
    return (
        sum(
            a * np.sin(2 * np.pi * f * m * t) * np.exp(-t * d)
            for m, a, d in ((1, 1, 2.2), (2.76, 0.5, 4), (5.4, 0.25, 7))
        )
        * 0.4
    )


# --- 0-2: the question is typed; a held low note waits below it
t = clock(2.0)
put(wet, 0, band(saw(note(-24), t) + saw(note(-23.9), t), 0, 260) * np.minimum(t / 0.6, 1), 0.16)
put(dry, 0.12, clip("keys", 180, seconds=1.36), 0.62, -0.1)
put(wet, 0.12, clip("keys", 400, seconds=1.36), 0.10, 0.2)
put(wet, 1.2, whoosh(0.8), 0.4)
into(2, 0.6, 0.22)

# --- 2-8: poster hits on the beat, then the storm
for at, size in ((2, 1.0), (4, 1.15), (6, 0.8)):
    put(dry, at, boom(size), 0.75)
    put(wet, at, boom(size), 0.25)
    put(dry, at, clip("impact"), 0.50 * size)
put(dry, 2.25, kick(), 0.7)
put(dry, 2.44, clip("whoosh"), 0.30, 0.5)  # the page flies in
put(dry, 2.44, clip("page"), 0.60, 0.4)
put(dry, 2.95, clip("marker", 250), 0.42, 0.4)
for at in (2, 2.5, 3, 3.5, 3.75, 4.5, 5, 5.25, 5.5, 5.75):
    put(dry, at, kick(), 0.62)
for at in (3, 5, 5.25, 5.5):
    put(dry, at, clap(), 0.5)
    put(wet, at, clap(), 0.25)
put(dry, 4.05, clip("stamp"), 0.75)  # "wrong" comes down like a stamp
t = clock(1.0)  # and a sour buzz
put(wet, 4.0, band(saw(note(-12), t) + saw(note(-11), t), 0, 1500) * np.exp(-t * 3.5), 0.24)
for at in np.arange(6, 7.6, 0.25):
    put(dry, at, kick(), 0.5)
for at in np.concatenate([np.arange(6, 7, 0.125), np.arange(7, 7.9, 0.0625)]):  # roll
    put(dry, at, clap(), 0.10 + 0.22 * (at - 6) / 2)
t = clock(1.92)
u = t / 1.92
flutter = band(random.normal(size=len(t)), 700, 5000) * (0.5 + 0.5 * np.sin(sweep(9 + 26 * u)))
put(dry, 6, flutter, 0.05)
paper = clip("paper", 350) * np.linspace(0.45, 1, len(clip("paper"))) ** 1.2
put(dry, 6, paper, 0.75, -0.7)
put(dry, 6.07, clip("paper", 350, speed=1.18) * 0.9, 0.55, 0.7)
into(7.93, 1.7, 0.40)
rise = sweep(note(-12) * 2 ** (u * 2))
put(wet, 6, band(np.sign(np.sin(rise)) + np.sign(np.sin(rise * 1.007)), 200, 4200) * u**1.8, 0.13)
put(dry, 6, whoosh(1.92, top=8000), 0.42)

# --- 8-10: the drop, the name
put(dry, 8, boom(1.3), 0.95)
put(wet, 8, boom(1.0), 0.5)
put(dry, 8, clip("boom"), 0.75)
for k, n in enumerate((0, 7, 12, 15, 19)):
    put(wet, 8 + 0.004 * k, bell(note(n)), 0.16, (k - 2) * 0.3)
for k, n in enumerate((12, 15, 19, 24, 27, 31)):
    put(wet, 8.45 + k * 0.045, pluck(note(n), 5000), 0.30, (k - 2.5) * 0.25)
put(dry, 9.3, whoosh(0.7), 0.40)
put(dry, 9.05, clip("pass", 300), 1.10)

# --- 10-24: the groove. One chord a bar: Dm, B flat, F, C
CHORDS = [(0, 3, 7), (-4, 0, 3), (3, 7, 10), (-2, 2, 5)]
for bar in range(5, 14):
    start, chord = bar * 2.0, CHORDS[(bar - 5) % 4]
    if bar >= 12:
        chord = [CHORDS[1], CHORDS[0]][bar - 12]
    t = clock(2.05)
    swell = np.minimum(t / 0.05, 1) * np.minimum((2.05 - t) / 0.08, 1)
    for k, n in enumerate((*chord, chord[0] + 12)):
        pad = band(
            saw(note(n), t, 0.1 * k) + saw(note(n + 0.09), t) + saw(note(n - 0.08), t, 0.5),
            160,
            1500 + 160 * (bar - 5),
        )
        put(music, start, pad * swell, 0.052, (k - 1.5) * 0.5)
    if bar >= 12:
        continue
    root = chord[0] - 24 + (12 if chord[0] < 0 else 0)
    for step in range(16):
        at = start + step * 0.125
        if 16.75 <= at < 17:  # a breath before the answer
            continue
        s = clock(0.13)
        if step % 4:
            tone = np.tanh(
                2 * band(saw(note(root), s) + saw(note(root + 0.07), s), 0, 480 + 90 * (step % 3))
            )
            put(music, at, tone * np.minimum((0.13 - s) / 0.02, 1), 0.26)
        top = [*chord, chord[1] + 12, chord[2], chord[0] + 12][(step * 5 + bar) % 6] + 12
        put(music, at, pluck(note(top), 1800 + 260 * (bar - 5)), 0.17, 0.6 * (-1) ** step)
        put(wet, at + 0.1875, pluck(note(top), 1500), 0.06, -0.6 * (-1) ** step)
        put(dry, at, hat(0.09 if step % 4 == 2 else 0.03), 0.20 if step % 4 == 2 else 0.10, 0.25)
    for beat in range(4):
        at = start + beat * 0.5
        if at == 16.5:
            continue
        put(dry, at, kick(), 0.8)
        if beat % 2:
            put(dry, at, clap(), 0.75)
            put(wet, at, clap(), 0.35)

# --- what the picture does
for i in range(4):  # counters
    put(wet, 10.5 + i * 0.75, bell(note(24 + (0, 3, 7, 12)[i])), 0.10)
put(dry, 14.15, clip("keys", 250, start=0.35, seconds=0.38), 0.90, 0.1)
put(dry, 14.6, whoosh(0.6), 0.35)
t = clock(0.65)  # the beams run down to the files
put(wet, 15.3, np.sin(sweep(note(36) * 2 ** (-2.2 * t / 0.65))) * (1 - t / 0.65), 0.12)
for at, pan in ((15.95, -0.6), (16.2, 0.6)):
    put(dry, at - 0.06, clip("whoosh"), 0.28, pan)
    put(dry, at - 0.06, clip("page", speed=1.0 + 0.1 * pan), 0.62, pan)
    put(dry, at + 0.25, clip("marker", 250), 0.38, pan * 0.6)
put(dry, 16.55, whoosh(0.45), 0.40)
into(17, 1.0, 0.34)
put(dry, 17, boom(1.3), 0.9)
put(wet, 17, boom(0.9), 0.4)
put(dry, 17, clip("boom"), 0.65)
for k, n in enumerate((0, 7, 12, 16, 19)):
    put(wet, 17, bell(note(n + 12)), 0.13, (k - 2) * 0.3)
for at in (18, 18.5, 19, 19.5):
    put(dry, at - 0.05, clip("whoosh", speed=1 + 0.2 * (at % 1)), 0.55, 0.5 if at % 1 else -0.5)
    put(dry, at, boom(0.5), 0.35)
    put(dry, at, clip("stamp"), 0.30)
t = clock(1.25)  # the race
put(
    dry,
    20.6,
    band(np.sign(np.sin(sweep(90 * 2 ** (2.4 * t / 1.25)))), 0, 1800) * np.minimum(t / 0.1, 1),
    0.06,
)
put(wet, 21.62, bell(note(31)), 0.35, 0.3)
put(dry, 21.75, whoosh(0.28), 0.30)
into(22, 0.9, 0.30)
put(dry, 22, boom(1.2), 0.85)
put(wet, 22, boom(0.9), 0.35)
put(dry, 22, clip("impact"), 0.60)

# --- 24-28: back to the mark
put(dry, 24, kick(), 0.8)
put(dry, 24.2, whoosh(1.0), 0.32)
into(25.2, 1.2, 0.30)
put(dry, 25.2, boom(1.0), 0.8)
put(wet, 25.2, boom(0.9), 0.5)
put(dry, 25.2, clip("boom"), 0.60)
for k, n in enumerate((12, 15, 19, 24, 27, 31, 36)):
    put(wet, 25.3 + k * 0.045, pluck(note(n), 5000), 0.30, (k - 3) * 0.2)
for k, n in enumerate((0, 7, 12, 15)):
    put(wet, 25.75, bell(note(n + 12)), 0.13, (k - 1.5) * 0.4)

# --- mix
if len(sys.argv) > 2:  # the parts, for measuring
    np.savez(sys.argv[2], dry=dry, wet=wet, music=music)
duck = np.ones(len(dry))
t = clock(0.3)
for beat in np.arange(10, 24, 0.5):
    i = int(beat * RATE)
    duck[i : i + len(t)] = np.minimum(duck[i : i + len(t)], 0.25 + 0.75 * (t / 0.3) ** 0.8)
music *= duck[:, None] * 2.1
t = clock(2.2)
room = np.stack(
    [band(random.normal(size=len(t)), 250, 6500) * np.exp(-t * 2.9) for _ in range(2)], 1
)
room /= np.sqrt((room**2).sum(0))
tail = np.stack(
    [fftconvolve(wet[:, k] + 0.25 * music[:, k], room[:, k])[: len(dry)] for k in range(2)], 1
)
mix = dry + music + 0.55 * wet + 0.6 * tail
quiet = int(7.93 * RATE), int(8.0 * RATE)  # one breath before the drop
mix[slice(*quiet)] *= np.linspace(1, 0, quiet[1] - quiet[0])[:, None] ** 2
mix = np.stack([band(mix[:, k], 32, 0) for k in range(2)], 1)
# Laptops and phones play little below 100 Hz: less weight there, more voice above, one centre for the bass.
mix -= 0.45 * shelf(mix, 90, "low")
mix += 0.75 * shelf(mix, 1800, "high")
deep = shelf(mix, 110, "low")
mix += deep.mean(1, keepdims=True) - deep
mix = np.tanh(mix / np.percentile(np.abs(mix), 99.7) * 1.1)
fade = np.clip((LENGTH - np.arange(len(mix)) / RATE) / 1.0, 0, 1)[:, None]
mix = mix * fade / np.abs(mix).max() * 0.63
wavfile.write(sys.argv[1], RATE, (mix * 32767).astype(np.int16))
