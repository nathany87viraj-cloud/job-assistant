"""Original background track for the demo (composed in code — no licensing issues).
Upbeat, soft lo-fi/corporate: F – C – Dm – Bb at 96 BPM, built to follow the video's scenes.
Usage: python3 music.py out.wav seconds
"""
import sys, wave
import numpy as np

SR = 44100
OUT = sys.argv[1]
DUR = float(sys.argv[2]) if len(sys.argv) > 2 else 69.0
BPM = float(__import__("os").environ.get("BPM", 96))   # tempo; e.g. BPM=84 for a slower feel
BEAT = 60 / BPM
BAR = 4 * BEAT
N = int(DUR * SR)
t_all = np.arange(N) / SR
L = np.zeros(N); R = np.zeros(N)

def hz(midi): return 440.0 * 2 ** ((midi - 69) / 12)
# chords as MIDI notes (F, C, Dm, Bb) — warm, hopeful
CHORDS = [[53, 57, 60, 64], [48, 55, 60, 64], [50, 57, 60, 65], [46, 53, 58, 62]]
ROOTS = [41, 36, 38, 34]

def add(sig, start, pan=0.0, gain=1.0):
    i = int(start * SR)
    if i >= N: return
    sig = sig[: N - i] * gain
    L[i:i + len(sig)] += sig * (1 - max(0, pan))
    R[i:i + len(sig)] += sig * (1 + min(0, pan))

def env(n, a, d, s, r, length):
    """ADSR envelope in seconds."""
    t = np.arange(n) / SR
    e = np.where(t < a, t / max(a, 1e-4), np.where(t < a + d, 1 - (1 - s) * (t - a) / max(d, 1e-4), s))
    rel = np.clip((t - length) / max(r, 1e-4), 0, 1)
    return e * (1 - rel)

# where the intro / build / full / outro sections start (seconds) — pass 4 numbers to fit a different cut
MARKS = [float(x) for x in sys.argv[3:6]] if len(sys.argv) > 5 else [4.5, 12.5, 64.0]


def section(t):
    """0 = intro, 1 = build, 2 = full, 3 = outro — matches the video's scenes."""
    return 0 if t < MARKS[0] else 1 if t < MARKS[1] else 2 if t < MARKS[2] else 3

bar_i = 0
t = 0.0
while t < DUR:
    ch, root = CHORDS[bar_i % 4], ROOTS[bar_i % 4]
    sec = section(t)
    # --- pad: soft detuned sines with gentle harmonics, whole bar
    n = int((BAR + 1.2) * SR); tt = np.arange(n) / SR
    pad = np.zeros(n)
    for m in ch:
        f = hz(m)
        for det in (-0.12, 0.12):
            pad += np.sin(2 * np.pi * (f + det) * tt) + 0.18 * np.sin(2 * np.pi * 2 * (f + det) * tt)
    pad *= env(n, 0.6, 0.4, 0.8, 1.0, BAR)
    add(pad / 10, t, pan=0.0, gain=0.55 if sec != 3 else 0.6)
    # --- bass on beats 1 and 3
    if sec >= 1:
        for b in (0, 2):
            n = int(BEAT * 1.6 * SR); tt = np.arange(n) / SR
            f = hz(root)
            bass = (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(2 * np.pi * 2 * f * tt)) * env(n, 0.01, 0.25, 0.5, 0.3, BEAT * 1.2)
            add(bass, t + b * BEAT, gain=0.32 if sec == 1 else 0.42)
    # --- pluck arpeggio in 8th notes
    if sec >= 1:
        pattern = [0, 2, 1, 3, 2, 1, 3, 2]
        for k in range(8):
            m = ch[pattern[k]] + 12
            n = int(0.5 * SR); tt = np.arange(n) / SR
            f = hz(m)
            pl = (np.sin(2 * np.pi * f * tt) + 0.35 * np.sin(2 * np.pi * 2 * f * tt) + 0.1 * np.sin(2 * np.pi * 3 * f * tt)) * np.exp(-tt * 7)
            pl *= np.minimum(1, tt / 0.004)
            add(pl, t + k * BEAT / 2, pan=0.35 if k % 2 else -0.35, gain=0.13 if sec != 2 else 0.17)
    # --- drums: soft kick on 1 & 3, hats on off-beats, light snare on 2 & 4 (full section)
    if sec == 2:
        for b in range(4):
            if b in (0, 2):
                n = int(0.35 * SR); tt = np.arange(n) / SR
                f = 110 * np.exp(-tt * 18) + 45
                kick = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 9)
                add(kick, t + b * BEAT, gain=0.55)
            else:
                n = int(0.18 * SR); tt = np.arange(n) / SR
                noise = np.random.default_rng(bar_i * 10 + b).standard_normal(n)
                snare = (noise * 0.6 + np.sin(2 * np.pi * 190 * tt)) * np.exp(-tt * 22)
                add(snare, t + b * BEAT, gain=0.07)
    if sec >= 1 and sec != 3:
        for b in range(4):
            n = int(0.06 * SR); tt = np.arange(n) / SR
            noise = np.random.default_rng(1000 + bar_i * 10 + b).standard_normal(n)
            hat = np.diff(noise, prepend=0) * np.exp(-tt * 60)       # crude high-pass = crisp hat
            add(hat, t + b * BEAT + BEAT / 2, pan=0.2, gain=0.045)
    t += BAR
    bar_i += 1

mix = np.stack([L, R], axis=1)
# fade in/out, gentle limiting, background level
fade_in = np.clip(t_all / 1.2, 0, 1); fade_out = np.clip((DUR - t_all) / 3.0, 0, 1)
mix *= (fade_in * fade_out)[:, None]
mix = np.tanh(mix * 1.3) / np.tanh(1.3)
mix *= 0.5 / max(1e-6, np.max(np.abs(mix)))                 # peak at -6 dB: sits under the visuals
with wave.open(OUT, "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((mix * 32767).astype(np.int16).tobytes())
print("✓ wrote", OUT, f"{DUR:.0f}s")
