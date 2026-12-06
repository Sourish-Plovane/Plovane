"""An original score for film v6, written to its bar grid (no edits): F minor, warm pads, sub bass, plucked arpeggio,
soft drums, felt-piano motif. Bars: 1.9135 s from the drop at 13.9 s to the startup wall (103.84), 1.98 s after.
usage: python compose_v6.py   -> music_v6.npy (48 kHz stereo float32), music_v6.wav (to listen alone)
"""
import os, sys, wave
import numpy as np
from scipy import signal
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import film5 as V
SR = 48000; DUR = V.DUR5 + 0.6; N = int(DUR * SR)
G0 = 13.9; B1 = V.B; DROP = 103.84; B2 = V.B2
bars = list(G0 + B1 * np.arange(47)) + list(DROP + B2 * np.arange(int((DUR - DROP) / B2) + 1))
def blen(i): return (bars[i + 1] - bars[i]) if i + 1 < len(bars) else B2
rng = np.random.default_rng(7)
L = np.zeros(N, np.float32); R = np.zeros(N, np.float32)
bus = {k: np.zeros((N, 2), np.float32) for k in ('pad', 'bass', 'arp', 'drum', 'keys', 'fx')}
def add(bus_, x, t, g=1.0, pan=0.0):
    i = int(t * SR); a, b = max(0, i), min(N, i + len(x))
    if b <= a: return
    x = x[a - i:b - i] * g
    bus[bus_][a:b, 0] += x * np.sqrt((1 - pan) / 2) * 1.414; bus[bus_][a:b, 1] += x * np.sqrt((1 + pan) / 2) * 1.414
def hz(m): return 440 * 2 ** ((m - 69) / 12)
def tt(d): return np.arange(int(d * SR)) / SR
def lp(x, f, o=2): return signal.sosfilt(signal.butter(o, min(f, SR / 2.2), 'low', fs=SR, output='sos'), x)
def hp(x, f, o=2): return signal.sosfilt(signal.butter(o, f, 'high', fs=SR, output='sos'), x)
def adsr(n, a, d, s, r):
    e = np.full(n, s, np.float32); A, D, Rr = int(a * SR), int(d * SR), int(r * SR)
    e[:A] = np.linspace(0, 1, max(1, A)); e[A:A + D] = np.linspace(1, s, len(e[A:A + D])); e[-Rr:] *= np.linspace(1, 0, Rr) if Rr < n else 1
    return e
def saw(f, t, ph=0.0): return 2 * ((f * t + ph) % 1) - 1

# chords (MIDI, root F minor): i  VI  III  VII   and the anthem: VI VII i III
PROG_A = [[53, 56, 60, 65], [49, 53, 56, 61], [56, 60, 63, 68], [51, 55, 58, 63]]
PROG_B = [[49, 53, 56, 61], [51, 55, 58, 63], [53, 56, 60, 65], [56, 60, 63, 68]]
ROOT_A = [41, 37, 44, 39]; ROOT_B = [37, 39, 41, 44]

def pad(chord, d, bright=1800.0):
    t = tt(d + 0.8); x = np.zeros(len(t))
    for m in chord:
        for det in (-0.08, 0.0, 0.07): x += saw(hz(m) * 2 ** (det / 12), t, rng.random())
    x = lp(x, bright, 2) * adsr(len(t), 0.35, 0.3, 0.8, 0.8) / (len(chord) * 3)
    return x.astype(np.float32)
def bass(m, d):
    t = tt(d); x = np.sin(2 * np.pi * hz(m) * t) + 0.25 * np.sin(4 * np.pi * hz(m) * t) + 0.15 * lp(saw(hz(m), t), 400)
    return (x * adsr(len(t), 0.005, 0.1, 0.85, 0.05)).astype(np.float32)
def pluck(m, d=0.28, br=3200):
    t = tt(d); x = saw(hz(m), t) + 0.5 * saw(hz(m) * 1.003, t)
    env = np.exp(-t * 14); x = lp(x * env, br, 2)
    return x.astype(np.float32) * 0.5
def piano(m, d=1.6):
    t = tt(d); f = hz(m); x = sum(np.sin(2 * np.pi * f * k * t) * a * np.exp(-t * (1.5 + k)) for k, a in ((1, 1), (2, 0.45), (3, 0.2), (4, 0.1)))
    x *= np.minimum(1, t / 0.004)
    return lp(x, 3000).astype(np.float32) * 0.6
def kick(soft=1.0):
    t = tt(0.45); f = 48 + 90 * np.exp(-t * 30); x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7.5)
    x += 0.15 * lp(rng.standard_normal(len(t)), 3000) * np.exp(-t * 80) * soft
    return x.astype(np.float32)
def snare():
    t = tt(0.3); x = hp(lp(rng.standard_normal(len(t)), 6000), 900) * np.exp(-t * 16) * 0.6 + np.sin(2 * np.pi * 190 * t) * np.exp(-t * 25) * 0.4
    return x.astype(np.float32)
def hat(open_=False):
    t = tt(0.25 if open_ else 0.06); x = hp(rng.standard_normal(len(t)), 7000, 4) * np.exp(-t * (14 if open_ else 70))
    return x.astype(np.float32)
def shaker():
    t = tt(0.09); x = hp(lp(rng.standard_normal(len(t)), 9000), 4000) * np.sin(np.pi * np.minimum(1, t / 0.09))
    return x.astype(np.float32)

MOTIF = [(0, 72), (0.75, 75), (1.5, 77), (2.5, 75), (3.0, 72), (3.5, 70)]       # in beats, one bar... spread over two bars below

def section(i):
    t = bars[i]
    if t < 28.6: return 'A'          # drop: groove without hats
    if t < 76.6: return 'B'          # full groove
    if t < 90.3: return 'B-'         # thinner (the layers)
    if t < 99.9: return 'DC'         # breakdown
    if t < 103.8: return 'BUILD'
    if t < 115.6: return 'ANTHEM'
    if t < 123.5: return 'B-'        # the big map: held back, tense
    if t < 133.4: return 'ANTHEM'    # the agents part: biggest
    if t < 141.3: return 'OUT'
    return 'END'

# ------------------------------------------------------------------ intro (0 to 13.9): drone and sparse piano
t = tt(12.4); dr_ = sum(np.sin(2 * np.pi * hz(m) * t + rng.random() * 6) for m in (29, 41, 48)) / 3
dr_ = lp(dr_ + 0.3 * lp(rng.standard_normal(len(t)), 300), 600) * np.minimum(1, t / 3) * np.minimum(1, (12.4 - t) / 0.6)
add('pad', dr_.astype(np.float32), 0, 0.22)
for at, m in ((2.0, 68), (4.1, 67), (6.2, 65), (8.3, 63), (10.0, 60), (10.9, 61)): add('keys', piano(m, 2.2), at, 0.16, -0.2)
sw = tt(1.7); add('fx', (lp(rng.standard_normal(len(sw)), 1) * 0 + hp(rng.standard_normal(len(sw)), 2000) * (sw / 1.7) ** 3).astype(np.float32), G0 - 1.7, 0.05)

# ------------------------------------------------------------------ the body, bar by bar
for i in range(len(bars)):
    s_, t0, bl = section(i), bars[i], blen(i); q = bl / 4
    anth = s_ in ('ANTHEM',); prog, roots = (PROG_B, ROOT_B) if anth else (PROG_A, ROOT_A)
    ch, rt = prog[i % 4], roots[i % 4]
    if s_ == 'END':
        if t0 < 141.6:
            add('pad', pad([44, 56, 60, 63, 68], DUR - t0, 2400), t0, 0.5); add('bass', bass(32, DUR - t0 - 0.2) * adsr(int((DUR - t0 - 0.2) * SR), 0.005, 0.5, 0.6, 2.0), t0, 0.55)
            add('drum', kick(), t0, 0.8); add('keys', piano(68, 3.5), t0, 0.3); add('keys', piano(72, 3.5), t0, 0.22); add('keys', piano(75, 3.5), t0 + 0.02, 0.18)
        continue
    # pads
    br = {'A': 1500, 'B': 1900, 'B-': 1300, 'DC': 700, 'BUILD': 900 + 0, 'ANTHEM': 3200, 'OUT': 1400}[s_]
    add('pad', pad(ch, bl, br), t0, {'DC': 0.32, 'OUT': 0.38, 'ANTHEM': 0.55}.get(s_, 0.42))
    if anth: add('pad', pad([m + 12 for m in ch[1:]], bl, 4000), t0, 0.18)
    # bass
    if s_ in ('A', 'B', 'B-', 'ANTHEM'):
        for k in range(8):                                             # off-beat eighths with root on the one
            if k % 2 == 0 and k != 0: continue
            add('bass', bass(rt, q / 2 * (1.8 if k == 0 else 0.9)), t0 + k * q / 2, 0.62)
        for k in (3, 5, 7): add('bass', bass(rt, q / 2 * 0.9), t0 + k * q / 2, 0.45)
    elif s_ == 'DC':
        for k in range(8): add('bass', bass(rt - 12 + 12, q / 2 * 0.7) * 0.8, t0 + k * q / 2, 0.38)
    elif s_ == 'OUT':
        add('bass', bass(rt, bl * 0.95), t0, 0.4)
    # arpeggio (16ths)
    if s_ in ('A', 'B', 'B-', 'ANTHEM', 'DC', 'BUILD'):
        notes = [ch[0] + 12, ch[1] + 12, ch[2] + 12, ch[3] + 12, ch[2] + 12, ch[1] + 12, ch[3] + 12, ch[2] + 24]
        brt = {'DC': 1400, 'BUILD': 1200 + 2600 * ((t0 - 100.0) / 3.8)}.get(s_, 3600 if anth else 2800)
        for k in range(16):
            if s_ == 'A' and k % 2: continue
            add('arp', pluck(notes[k % 8], 0.3, brt), t0 + k * q / 4, 0.16 if s_ != 'DC' else 0.12, 0.35 if k % 2 else -0.35)
    # drums
    if s_ in ('A', 'B', 'B-', 'ANTHEM'):
        for b in range(4): add('drum', kick(), t0 + b * q, 0.9)
        for b in (1, 3): add('drum', snare(), t0 + b * q, 0.4 if s_ != 'A' else 0.3)
        for k in (3, 7, 11, 14): add('drum', kick(0.5), t0 + k * q / 4, 0.45)                         # fast, driving kick pattern
        if i % 4 == 3: [add('drum', snare(), t0 + 3 * q + k * q / 4, 0.12 + 0.05 * k) for k in range(4)]   # fill into every 4th bar
        if s_ != 'A':
            for k in range(16): add('drum', hat(k % 4 == 2 and s_ == 'ANTHEM'), t0 + k * q / 4, 0.09 if k % 2 == 0 else 0.05, 0.25)
            for k in range(16): add('drum', shaker(), t0 + k * q / 4, 0.04 + 0.03 * (k % 4 == 2), -0.3)
    elif s_ == 'DC':
        for k in range(16): add('drum', hat(), t0 + k * q / 4, 0.05 if k % 4 else 0.08, 0.3)
        add('drum', kick(0.3) * 0.7, t0, 0.5)
    elif s_ == 'BUILD':
        n_ = 8 if t0 < 101.8 else 16
        for k in range(n_): add('drum', snare(), t0 + k * bl / n_, 0.08 + 0.22 * ((t0 - 100.0 + k * bl / n_) / 3.8))
    elif s_ == 'OUT':
        for b in (0, 2): add('drum', kick(0.4), t0 + b * q, 0.55)
    # felt-piano motif, over two bars
    if (s_ == 'B' and t0 >= 43.8) or anth or s_ == 'OUT':
        if i % 2 == 0:
            base = 0 if not anth else 5
            for bt, m in MOTIF: add('keys', piano(m + base - (12 if s_ == 'OUT' else 0), 1.8), t0 + bt * q * 2 / 4 * 2 / 2 * 2, 0.22 if anth else 0.17, 0.15)
    # counter-melody in the Atlas part
    if s_ == 'B' and 65.2 <= t0 < 76.6:
        add('keys', piano(ch[3] + 12, 1.4), t0 + 2.5 * q, 0.1, -0.3)

# ------------------------------------------------------------------ drama: string ostinato, brass swells, taiko
def ost(m, d):
    t = tt(d); x = saw(hz(m), t) + saw(hz(m) * 1.004, t, 0.3); return (lp(x, 1500) * np.exp(-t * 9) * np.minimum(1, t / 0.006)).astype(np.float32) * 0.5
def brass(chord, d):
    t = tt(d + 0.5); x = sum(saw(hz(m), t, rng.random()) + saw(hz(m) * 1.006, t, rng.random()) for m in chord)
    cut = 400 + 2600 * np.minimum(1, t / (d * 0.6)); y = np.zeros(len(t)); blk = 2048
    for a in range(0, len(t), blk): y[a:a + blk] = lp(x[a:a + blk], float(cut[a]), 1)
    return (y * adsr(len(t), 0.4, 0.2, 0.9, 0.5) / (len(chord) * 2)).astype(np.float32)
def taiko(f=62):
    t = tt(0.9); x = np.sin(2 * np.pi * np.cumsum(f + 40 * np.exp(-t * 20)) / SR) * np.exp(-t * 4.5) + 0.3 * lp(rng.standard_normal(len(t)), 900) * np.exp(-t * 18)
    return x.astype(np.float32)
for i in range(len(bars)):
    s_, t0, bl = section(i), bars[i], blen(i); q = bl / 4
    anth = s_ == 'ANTHEM'; prog, roots = (PROG_B, ROOT_B) if anth else (PROG_A, ROOT_A); ch, rt = prog[i % 4], roots[i % 4]
    if s_ in ('B', 'B-', 'ANTHEM', 'BUILD') or (s_ == 'DC' and t0 > 95):
        for k in range(16): add('arp', ost(rt + 12 + (7 if k % 8 in (3, 6) else 0) + (12 if k % 4 == 2 else 0), q / 4 * 0.9), t0 + k * q / 4, 0.24 if anth else 0.18, -0.5 if k % 2 else 0.5)
    if (anth or s_ == 'B') and i % 2 == 0: add('pad', brass([m - 12 for m in ch[:3]] + [ch[0]], bl * 2), t0, 0.5)
    if anth or s_ in ('B', 'B-'):
        for bt in ((0, 0.5, 1.5, 2, 2.5, 3, 3.5) if anth else (0, 1.5, 2, 3)): add('drum', taiko(58 if bt == 0 else 70), t0 + bt * q, 0.7 if anth else 0.45)
    if s_ == 'DC':
        for bt in (0, 0.6): add('drum', taiko(48), t0 + bt * q, 0.5)                # a heartbeat under the breakdown
def boom():
    t = tt(3.0); return (np.sin(2 * np.pi * np.cumsum(30 + 60 * np.exp(-t * 6)) / SR) * np.exp(-t * 1.6) + 0.2 * lp(rng.standard_normal(len(t)), 500) * np.exp(-t * 3)).astype(np.float32)
for at in (G0, 103.84, 123.64, 141.46): add('drum', boom(), at, 0.9)
# a crash and a downlifter at the big moments
def crash(d=2.5):
    t = tt(d); return (hp(rng.standard_normal(len(t)), 5000, 2) * np.exp(-t * 1.8)).astype(np.float32)
for at in (G0, 103.84, 123.64, 141.46): add('fx', crash(), at, 0.12)
rs = tt(3.8); add('fx', (hp(rng.standard_normal(len(rs)), 1500) * (rs / 3.8) ** 2.5).astype(np.float32), 100.04, 0.08)

# ------------------------------------------------------------------ mix: sidechain, reverb, glue
kick_env = np.ones(N, np.float32)
for i in range(len(bars)):
    s_ = section(i)
    if s_ in ('A', 'B', 'B-', 'ANTHEM'):
        q = blen(i) / 4
        for b in range(4):
            a = int((bars[i] + b * q) * SR); n_ = int(0.28 * SR); e = 1 - 0.55 * np.exp(-np.arange(n_) / SR * 12)
            kick_env[a:a + n_] = np.minimum(kick_env[a:a + n_], e[:len(kick_env[a:a + n_])])
def verb(x, d=2.4, wet=0.25):
    t = tt(d); ir = rng.standard_normal((len(t), 2)) * np.exp(-t * 3.2)[:, None]; ir = lp(ir.T, 6000).T; ir /= np.abs(ir).sum(0) ** 0.5 * 30
    y = np.stack([signal.fftconvolve(x[:, c], ir[:, c])[:N] for c in range(2)], 1)
    return x + wet * y.astype(np.float32)
mix = (verb(bus['pad'], 3.0, 0.35) * kick_env[:, None] * 0.9 + bus['bass'] * kick_env[:, None] * 0.85 + verb(bus['arp'], 2.0, 0.4) * kick_env[:, None]
       + verb(bus['drum'], 0.9, 0.1) * 0.8 + verb(bus['keys'], 2.8, 0.45) + verb(bus['fx'], 2.5, 0.4))
mix = np.tanh(mix / max(1e-6, np.percentile(np.abs(mix), 99.9)) * 0.9).astype(np.float32) * 0.9
mix[-int(0.5 * SR):] *= np.linspace(1, 0, int(0.5 * SR))[:, None]
np.save(os.path.join(HERE, 'music_v6.npy'), mix)
with wave.open(os.path.join(HERE, 'music_v6.wav'), 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(mix, -1, 1) * 32767).astype('<i2').tobytes())
print('wrote music_v6', round(N / SR, 2), 's')
