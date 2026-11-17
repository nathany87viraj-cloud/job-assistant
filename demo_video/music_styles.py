"""More original background tracks for the demo (composed in code — no licensing issues).
Usage: python3 music_styles.py <style> <out.wav> <seconds>
Styles: house (upbeat electronic), cinematic (quiet build to a big finish), piano (soft piano + strings)"""
import sys, wave
import numpy as np

SR = 44100
style, OUT, DUR = sys.argv[1], sys.argv[2], float(sys.argv[3])
N = int(DUR * SR)
L = np.zeros(N); R = np.zeros(N)
rng = np.random.default_rng(7)

def hz(m): return 440.0 * 2 ** ((m - 69) / 12)
def add(sig, start, pan=0.0, gain=1.0):
    i = int(start * SR)
    if i >= N or i < 0: return
    sig = sig[: N - i] * gain
    L[i:i + len(sig)] += sig * (1 - max(0, pan)); R[i:i + len(sig)] += sig * (1 + min(0, pan))
def tone(f, dur, harm=(1, .3, .1), decay=0.0, attack=0.005, release=0.05):
    n = int(dur * SR); t = np.arange(n) / SR
    s = sum(a * np.sin(2 * np.pi * f * (k + 1) * t) for k, a in enumerate(harm))
    env = np.minimum(1, t / attack) * (np.exp(-t * decay) if decay else 1)
    env *= np.clip((dur - t) / release, 0, 1)
    return s * env
def saw(f, dur, detune=0.15, voices=3):
    n = int(dur * SR); t = np.arange(n) / SR; s = np.zeros(n)
    for v in range(voices):
        ff = f * (1 + detune / 100 * (v - (voices - 1) / 2))
        for k in range(1, 9): s += np.sin(2 * np.pi * ff * k * t) / k     # band-limited saw
    return s / voices
def kick(dur=0.4):
    n = int(dur * SR); t = np.arange(n) / SR
    f = 120 * np.exp(-t * 22) + 48
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7)
def hat(dur=0.05, bright=1.0):
    n = int(dur * SR); t = np.arange(n) / SR
    x = np.diff(rng.standard_normal(n), prepend=0); return x * np.exp(-t * 70) * bright
def clap(dur=0.25):
    n = int(dur * SR); t = np.arange(n) / SR
    return rng.standard_normal(n) * (np.exp(-t * 18) + 0.6 * np.exp(-np.maximum(t - .012, 0) * 30) * (t > .012))

if style == "house":
    BPM = 122; B = 60 / BPM; BAR = 4 * B
    prog = [[57, 60, 64, 67], [53, 57, 60, 64], [48, 52, 55, 60], [55, 59, 62, 67]]   # Am7 - Fmaj7 - C - G
    roots = [45, 41, 36, 43]
    t = 0.0; bar = 0
    while t < DUR:
        ch, rt = prog[bar % 4], roots[bar % 4]
        intro = t < 2 * BAR
        for b in range(4):
            if not intro or b in (0,):
                add(kick(), t + b * B, gain=0.65)
            add(hat(bright=1.2), t + b * B + B / 2, pan=0.25, gain=0.09)
            if not intro and b in (1, 3): add(clap(), t + b * B, gain=0.10)
            add(hat(0.03), t + b * B + B / 4 * 3, pan=-0.25, gain=0.04)
        # offbeat stab chords (classic house)
        for b in range(4):
            for m in ch:
                add(tone(hz(m), B * 0.45, harm=(1, .5, .25, .12), decay=6), t + b * B + B / 2, gain=0.045)
        # bass on 8ths
        if not intro:
            for k in range(8):
                add(tone(hz(rt), B * 0.45, harm=(1, .5, .2), decay=5), t + k * B / 2, gain=0.22)
        # sidechain-ish pad
        pad = sum(saw(hz(m), BAR) for m in ch) * 0.02
        tt = np.arange(len(pad)) / SR; pump = 0.35 + 0.65 * np.minimum(1, ((tt % B) / B) * 3)
        add(pad * pump, t, gain=0.9)
        t += BAR; bar += 1

elif style == "cinematic":
    BPM = 90; B = 60 / BPM; BAR = 4 * B
    prog = [[50, 57, 62, 65], [46, 53, 58, 62], [43, 50, 55, 58], [48, 55, 60, 64]]     # Dm - Bb - Gm - C
    t = 0.0; bar = 0
    while t < DUR:
        ch = prog[bar % 4]; p = t / DUR                          # p: how far through the track (0..1)
        strings = sum(saw(hz(m), BAR + 0.6, detune=0.25, voices=4) for m in ch)
        n = len(strings); tt = np.arange(n) / SR
        strings *= np.minimum(1, tt / 0.8) * np.clip((BAR + 0.6 - tt) / 0.6, 0, 1)
        add(strings, t, gain=0.016 + 0.03 * p)
        # pulsing low ostinato that gets busier
        steps = 4 if p < .3 else 8 if p < .65 else 16
        for k in range(steps):
            add(tone(hz(ch[0] - 12), BAR / steps * .8, harm=(1, .6, .3), decay=4), t + k * BAR / steps, gain=0.10 + 0.12 * p)
        # timpani-like hits from the middle on; big hit on the last bar
        if p > .35:
            for b in (0, 2): add(kick(0.7) * 1.2, t + b * B, gain=0.35 + 0.3 * p)
        if p > .6:
            for b in range(4): add(hat(0.08, 0.8), t + b * B + B / 2, gain=0.05)
        # rising piano melody in the second half
        if p > .45:
            for k, m in enumerate(ch[1:] + [ch[1] + 12]):
                add(tone(hz(m + 12), B * 1.5, harm=(1, .25, .08), decay=2.5), t + k * B, pan=.2, gain=0.09)
        t += BAR; bar += 1
    add(kick(1.5) * 1.5, DUR - 3.2, gain=0.8)                     # final impact before the fade

elif style == "piano":
    BPM = 84; B = 60 / BPM; BAR = 4 * B
    prog = [[48, 55, 64, 67], [45, 52, 60, 64], [41, 53, 57, 64], [43, 55, 59, 62]]     # C - Am - F - G
    t = 0.0; bar = 0
    while t < DUR:
        ch = prog[bar % 4]
        # warm string pad
        pad = sum(saw(hz(m), BAR + 1.0, detune=0.2, voices=3) for m in ch[1:])
        n = len(pad); tt = np.arange(n) / SR
        pad *= np.minimum(1, tt / 1.2) * np.clip((BAR + 1.0 - tt) / 1.0, 0, 1)
        add(pad, t, gain=0.012)
        # piano: bass note + broken chord in 8ths
        add(tone(hz(ch[0]), BAR, harm=(1, .45, .2, .08), decay=1.2), t, gain=0.20)
        pattern = [1, 2, 3, 2, 1, 2, 3, 2]
        for k, idx in enumerate(pattern):
            add(tone(hz(ch[idx] + 12), B, harm=(1, .3, .1, .04), decay=3.2), t + k * B / 2, pan=(-.2 if k % 2 else .2), gain=0.085)
        t += BAR; bar += 1
elif style == "ambient":
    # slow, warm, no drums: felt piano + soft pad + sub bass, lots of room reverb (added below)
    BPM = 68; B = 60 / BPM; BAR = 4 * B
    prog = [[48, 55, 59, 64, 67], [45, 52, 55, 60, 64], [41, 48, 55, 57, 64], [43, 50, 55, 59, 62]]   # Cmaj7 - Am7 - Fmaj9 - G6
    def soft(f, dur, bright=0.18, attack=0.02, decay=1.6):
        n = int(dur * SR); t = np.arange(n) / SR
        s = np.sin(2 * np.pi * f * t) + bright * np.sin(2 * np.pi * 2 * f * t) + bright * .3 * np.sin(2 * np.pi * 3 * f * t)
        return s * np.minimum(1, t / attack) * np.exp(-t * decay) * np.clip((dur - t) / 0.3, 0, 1)
    t = 0.0; bar = 0
    while t < DUR:
        ch = prog[bar % 4]
        # pad: pure detuned sines (no buzzy saws), very slow swell
        n = int((BAR + 2.0) * SR); tt = np.arange(n) / SR
        pad = sum(np.sin(2 * np.pi * hz(m) * (1 + d) * tt) for m in ch[1:] for d in (-0.0015, 0.0015))
        pad *= np.minimum(1, tt / 2.0) * np.clip((BAR + 2.0 - tt) / 2.0, 0, 1)
        add(pad, t, gain=0.020)
        # sub bass, held
        add(soft(hz(ch[0] - 12), BAR, bright=0.05, attack=0.4, decay=0.3), t, gain=0.20)
        # felt piano: a few unhurried notes per bar, slightly off the grid like a human
        notes = [(0.0, ch[2] + 12), (1.0, ch[3] + 12), (2.0, ch[4] + 12), (2.75, ch[3] + 12)] if bar % 2 == 0 else \
                [(0.0, ch[4] + 12), (1.5, ch[2] + 12), (3.0, ch[3] + 12)]
        for beat, m in notes:
            jitter = rng.uniform(-0.02, 0.02)
            add(soft(hz(m), 3.0, bright=0.22, attack=0.012, decay=1.1), t + beat * B + jitter, pan=rng.uniform(-.3, .3), gain=0.10 * rng.uniform(.8, 1.0))
        t += BAR; bar += 1
else:
    sys.exit("style must be house, cinematic, piano or ambient")

if style == "ambient":                 # room reverb: decaying noise impulse, mixed in wet
    ir_n = int(2.8 * SR); ti = np.arange(ir_n) / SR
    for ch_arr, seed in ((L, 1), (R, 2)):
        ir = np.random.default_rng(seed).standard_normal(ir_n) * np.exp(-ti * 2.2)
        ir[: int(.02 * SR)] *= np.linspace(0, 1, int(.02 * SR))
        ir /= np.sqrt((ir ** 2).sum())
        size = 1 << int(np.ceil(np.log2(N + ir_n)))
        wet = np.fft.irfft(np.fft.rfft(ch_arr, size) * np.fft.rfft(ir, size), size)[:N]
        ch_arr[:] = ch_arr * 0.75 + wet * 0.9

mix = np.stack([L, R], axis=1)
ta = np.arange(N) / SR
mix *= (np.clip(ta / 1.0, 0, 1) * np.clip((DUR - ta) / 2.5, 0, 1))[:, None]
mix = np.tanh(mix * 1.4) / np.tanh(1.4)
mix *= 0.5 / max(1e-6, np.abs(mix).max())
with wave.open(OUT, "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((mix * 32767).astype(np.int16).tobytes())
print("✓", style, OUT)
