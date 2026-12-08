"""Soundtrack for film v3 with full sound design: the music fitted to the film, the supplied whooshes and impacts,
and soft UI sounds (clicks, pops, typing, chimes, ticks, dings, glass sweeps) synthesized here and placed on the
film's own cues, so every block, arrow, signal and fix on screen has its own sound. Tonal sounds are tuned to KEY.
Writes audio/mix_sd.wav (48 kHz stereo, -14 LUFS).
  python mix_sd.py                        # Precision Drop
  MUSIC=path M_DROP=7.3 M_END=58.37 KEY=D python mix_sd.py   # another track: its drop and last hit, its key
  MUSIC=music/launch_day.m4a python mix_sd.py        # the current soundtrack
  MUSIC=music/d_minor_drop.m4a python mix_sd.py      # written to the film at 120 BPM; every effect snaps to its sixteenths
  MUSIC=music/final_dry_hit.m4a KEY=D# python mix_sd.py
  MUSIC=music/clean_impact_2.m4a KEY=D MODE=major python mix_sd.py   # tracks listed in EDITS are cut on their bars
"""
import os, subprocess, sys, wave
import numpy as np
from scipy import signal
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import film3 as F

SR = 48000; WARP = globals().get('WARP_FN'); N = int(globals().get('N_SECONDS', F.DUR) * SR); rng = np.random.default_rng(7)
MUSIC = os.environ.get("MUSIC", os.path.join(HERE, "music", "precision_drop.m4a"))
M_DROP, M_END = float(os.environ.get("M_DROP", 7.3)), float(os.environ.get("M_END", 58.37))
F_DROP, F_END = F.LOGO_HIT + F.OPEN, F.END_FILM
K = (F_END - F_DROP) / (M_END - M_DROP); M0 = M_DROP - F_DROP / K
NOTES = "C C# D D# E F F# G G# A A# B".split()
ROOT = 261.63 * 2 ** (NOTES.index(os.environ.get("KEY", "D")) / 12)          # tonic, octave 4
MINOR = os.environ.get("MODE", "minor") == "minor"
SCALE = [0, 3, 5, 7, 10] if MINOR else [0, 2, 4, 7, 9]                       # pentatonic: every chime sits in the music
def note(deg, octv=1):
    o, d = divmod(deg, 5); return ROOT * 2 ** (octv + o + SCALE[d] / 12)


def load(path, tempo=1.0, start=0.0):
    af = f"atrim=start={start},asetpts=PTS-STARTPTS,atempo={tempo}" if start or tempo != 1.0 else "anull"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-af", af, "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


# ---------------------------------------------------------------- synthesized UI sounds (mono, peak 1)
def T_(d): return np.arange(int(d * SR)) / SR
def bp(x, lo, hi, o=2): return signal.sosfilt(signal.butter(o, [lo, hi], "band", fs=SR, output="sos"), x)
def lpf(x, fc, o=2): return signal.sosfilt(signal.butter(o, fc, "low", fs=SR, output="sos"), x)
def hpf(x, fc, o=2): return signal.sosfilt(signal.butter(o, fc, "high", fs=SR, output="sos"), x)
def noise(d): return rng.normal(0, 1, int(d * SR))
def norm(x): return (x / max(1e-9, np.abs(x).max())).astype(np.float32)
def att(t, a=0.002): return np.minimum(1, t / a)

def tick(f=3200, d=0.04):                       # tiny glassy tick
    t = T_(d); return norm(np.sin(2 * np.pi * f * t) * np.exp(-t * 140) * att(t, 0.0008) + 0.3 * hpf(noise(d), 4000) * np.exp(-t * 400))
def pop(f=500, d=0.12):                         # soft bubble pop: a quick upward pitch flick
    t = T_(d); fr = f * (1 + 0.9 * np.exp(-t * 90)) ; ph = 2 * np.pi * np.cumsum(fr) / SR
    return norm(np.sin(ph) * np.exp(-t * 38) * att(t, 0.001))
def snap(d=0.12):                               # a block clicking into place: crisp transient and a small body
    t = T_(d); cl = bp(noise(d), 2500, 7000) * np.exp(-t * 500); body = np.sin(2 * np.pi * 180 * t) * np.exp(-t * 60)
    return norm(cl * 0.9 + body * 0.7)
def key(d=0.06):                                # one soft key of a quiet keyboard
    t = T_(d); f = rng.uniform(1600, 2600); cl = bp(noise(d), f, f * 1.8) * np.exp(-t * 320)
    return norm(cl + 0.4 * np.sin(2 * np.pi * rng.uniform(150, 220) * t) * np.exp(-t * 90))
def enter(d=0.25):                              # a deeper key with a soft thump under it
    t = T_(d); return norm(key(d) * 0.8 + np.sin(2 * np.pi * 85 * t) * np.exp(-t * 22) * att(t, 0.003))
def chime(f, d=1.8, bright=1.0):                # glass bell: slightly inharmonic partials, the highs fading first
    t = T_(d); s = np.zeros_like(t)
    for m, g, dec in ((1, 1, 2.2), (2.0, 0.35 * bright, 4), (3.01, 0.18 * bright, 6), (4.17, 0.08 * bright, 9), (1.003, 0.6, 2.4)):
        s += g * np.sin(2 * np.pi * f * m * t + rng.random() * 6) * np.exp(-t * dec)
    return norm(s * att(t, 0.003))
def ding(f1, f2, gap=0.09):                     # two notes, the second rings out
    a, b = chime(f1, 1.0), chime(f2, 1.8); o = np.zeros(len(b) + int(gap * SR)); o[:len(a)] += a * 0.7; o[int(gap * SR):] += b
    return norm(o)
def blip(f=1400, d=0.06):                       # a request dot: a soft rounded digital blip
    t = T_(d); return norm(lpf(np.sign(np.sin(2 * np.pi * f * t)) * 0.3 + np.sin(2 * np.pi * f * t), 3500) * np.sin(np.pi * t / d) ** 2)
def sweep(f0, f1, d, tone=0.6):                 # rising or falling tonal sweep with air
    t = T_(d); x = t / d; fr = f0 * (f1 / f0) ** x; ph = 2 * np.pi * np.cumsum(fr) / SR
    env = np.sin(np.pi * x) ** 1.5; air = bp(noise(d), 2000, 9000) * 0.25
    return norm((np.sin(ph) * tone + air) * env)
def pulse(f=196, d=0.9):                        # low muted warning: two soft pulses, no edge
    t = T_(d); am = np.clip(np.sin(2 * np.pi * 2.3 * t), 0, 1) ** 2 * np.exp(-t * 1.5)
    return norm(lpf(np.sin(2 * np.pi * f * t) + 0.4 * np.sin(2 * np.pi * f * 2 * t), 900) * am * att(t, 0.01))
def error2(f=None):                             # two notes falling: something broke
    f = f or note(2, 0); a, b = chime(f * 1.335, 0.5, 0.4), chime(f, 0.9, 0.4); o = np.zeros(len(b) + int(0.13 * SR))
    o[:len(a)] += a * 0.8; o[int(0.13 * SR):] += b; return norm(o)
def ping(f=1760, d=1.4):                        # radial ping with a faint echo
    t = T_(d); s = np.sin(2 * np.pi * f * t) * np.exp(-t * 5) * att(t, 0.002); e = np.zeros_like(s); k = int(0.16 * SR); e[k:] = s[:-k] * 0.35
    return norm(s + e)
def thunk(d=0.9):                               # muffled shield block, a shimmer behind it
    t = T_(d); body = lpf(noise(d), 300) * np.exp(-t * 25) * 3 + np.sin(2 * np.pi * 95 * t) * np.exp(-t * 18)
    sh = sum(np.sin(2 * np.pi * note(k, 2) * t) * np.exp(-t * 4) for k in (0, 2, 4)) * 0.12 * np.clip((t - 0.04) / 0.05, 0, 1)
    return norm(body + sh)
def glass(d=1.0, up=True):                      # frosted glass sweep: bright filtered air moving up or down
    x = np.linspace(0, 1, int(d * SR)); n = noise(d); out = np.zeros_like(n); seg_ = len(n) // 16
    for j in range(16):
        c = 2500 + 7000 * ((j / 15) if up else 1 - j / 15); a, b = j * seg_, (j + 1) * seg_ if j < 15 else len(n)
        out[a:b] = bp(n[max(0, a - 2000):b], c * 0.7, min(c * 1.4, 22000))[-(b - a):]
    return norm(out * np.sin(np.pi * x) ** 2)
def sparkle(d=1.2, n=16, deg0=5):               # many tiny chimes, rising
    o = np.zeros(int((d + 1.2) * SR))
    for j in range(n):
        at = int(d * SR * (j / n) ** 0.9); c = chime(note(deg0 + int(rng.integers(0, 6))) , 0.8, 0.3) * rng.uniform(0.3, 0.7)
        o[at:at + len(c)] += c
    return norm(o)
def hum(f=None, d=1.2):                         # warm glow under a highlighted line
    f = f or note(0, -1); t = T_(d); s = np.sin(2 * np.pi * f * t) + 0.5 * np.sin(2 * np.pi * f * 2.003 * t)
    return norm(s * (0.8 + 0.2 * np.sin(2 * np.pi * 5 * t)) * np.sin(np.pi * t / d) ** 1.2)
def bloom(d=4.0):                               # the logo: a chord that opens, sub underneath
    t = T_(d); s = sum(chime(note(k, 0 if k < 5 else 0), d, 0.6) * g for k, g in ((0, 1), (3, 0.6), (5, 0.7), (7, 0.4), (10, 0.25)))
    sub = np.sin(2 * np.pi * np.cumsum(ROOT / 4 * (1 + 0.5 * np.exp(-t * 6))) / SR) * np.exp(-t * 1.4) * att(t, 0.005)
    return norm(s * 0.6 + sub)
def swell(d=1.6):                               # air and a chord rising into a reveal
    t = T_(d); x = t / d; pad = sum(np.sin(2 * np.pi * note(k, 0) * t) for k in (0, 2, 4, 5)) * 0.25
    return norm((pad + bp(noise(d), 800, 8000) * 0.6 * x) * x ** 2.5 * (1 - np.clip((x - 0.97) / 0.03, 0, 1)))
def softhit(d=1.4):                             # a soft punchy hit: sub, a muted transient
    t = T_(d); sub = np.sin(2 * np.pi * np.cumsum(55 * (1 + 1.5 * np.exp(-t * 25))) / SR) * np.exp(-t * 4)
    return norm(sub + lpf(noise(d), 2500) * np.exp(-t * 60) * 0.8)

# ---- other timbres, so repeated events do not sound identical
def marimba(f, d=0.5):                          # wooden bar: fundamental and a 4x partial, fast decay
    t = T_(d); return norm((np.sin(2 * np.pi * f * t) + 0.35 * np.sin(2 * np.pi * f * 3.93 * t) * np.exp(-t * 30)) * np.exp(-t * 9) * att(t, 0.0015))
def kalimba(f, d=0.9):                          # a plucked tine: a bright click, then a pure tone
    t = T_(d); return norm((np.sin(2 * np.pi * f * t) + 0.25 * np.sin(2 * np.pi * f * 5.4 * t) * np.exp(-t * 40)) * np.exp(-t * 4.5) * att(t, 0.001) + 0.15 * hpf(noise(d), 5000) * np.exp(-t * 600))
def wood(f=900, d=0.08):                        # a small wood block
    t = T_(d); return norm(bp(noise(d), f * 0.8, f * 1.4) * np.exp(-t * 120) * 0.6 + np.sin(2 * np.pi * f * t) * np.exp(-t * 70))
def click(f=2200, d=0.03):                      # a dry plastic click
    t = T_(d); return norm(bp(noise(d), f, f * 2.2) * np.exp(-t * 700))
_pop0, _tick0, _ding0 = pop, tick, ding
def pop(f=500, d=0.12):                         # a pop in one of four timbres
    k = rng.integers(4); return [lambda: _pop0(f, d), lambda: marimba(f * 2, 0.4), lambda: wood(f * 1.6), lambda: kalimba(f * 2, 0.5)][k]()
def tick(f=3200, d=0.04):                       # a tick, a click or a tiny wood knock
    k = rng.integers(3); return [lambda: _tick0(f, d), lambda: click(f * 0.7), lambda: wood(f * 0.45, 0.05)][k]()
def ding(f1, f2, gap=0.09):                     # two notes: glass, marimba or kalimba
    k = rng.integers(3)
    if k == 0: return _ding0(f1, f2, gap)
    v = marimba if k == 1 else kalimba; a, b = v(f1), v(f2, 1.2); o = np.zeros(len(b) + int(gap * SR)); o[:len(a)] += a * 0.7; o[int(gap * SR):] += b
    return norm(o)

def reverb_ir(d=1.6):
    t = T_(d); ir = lpf(noise(d), 6000) * np.exp(-t * 4.2); ir[:int(0.012 * SR)] = 0; return (ir / np.abs(ir).sum() * 40).astype(np.float32)


# ---------------------------------------------------------------- placement
# a cut of the track: (track start, track end, track seconds per film second) played back to back from film 0
EDITS = {"clean_impact_2.m4a": lambda P=1.955, D1=47.18, D2=76.44, E=113.65: (lambda r1, r2: [
    (D1 - F_DROP * r1, D1 + 3 * P, r1), (D1 + 2 * P, D2, r1),                 # into the drop on the logo, one groove bar repeated
    (D2, D2 + 6 * P, r2), (D2 + 15 * P, E + 3.0, r2)])(                        # the second drop on ANYTHING, then the outro to the final hit
    (D2 - D1 + P) / (F.shL(F.T["wall"]) + F.OPEN - F_DROP), (E - D2 - 9 * P) / (F_END - F.shL(F.T["wall"]) - F.OPEN))}
def _fdh(P=2.22911, B0=0.195, D2=86.03, STOP=130.80):   # Final Dry Hit (107.7 BPM): bar j starts at B0 + j * P
    b = lambda j: B0 + j * P; FW = F.shL(F.T["wall"]) + F.OPEN   # its second drop lands on a beat 3, so later bars run from D2
    n = lambda j: D2 + j * P
    r1 = (b(12) - b(4) + D2 - b(32)) / (FW - F_DROP); r2 = (n(5) - D2 + STOP - n(16)) / (F_END - FW)
    return [(None, F_DROP - (b(4) - b(1)) / r1, r1),   # silence, so the music starts on a downbeat
            (b(1), b(12), r1),                       # three bars of intro, the drop on the logo, eight bars of groove up to the layers
            (b(32), D2, r1),                         # two groove bars, the stripped breakdown under the layers, the build under the scroll
            (D2, n(5), r2),                          # the drop on ANYTHING, five bars of chorus
            (n(16), STOP + 3.0, r2)]                 # the break and the last phrase from its first beat, the dead stop on the final logo
EDITS["final_dry_hit.m4a"] = _fdh
def _dmd(B0=0.116):                                 # D Minor Drop (120 BPM, written to the film): bar j starts at B0 + 2 j
    b = lambda j: B0 + 2.0 * j; FW = F.film_of(F.shL(F.T["wall"]) + F.OPEN)
    r1 = (b(17) - b(1) + 12.0) / (FW - F_DROP); r2 = (b(21) - b(17) + b(29) - b(23)) / (F_END - FW)
    return [(None, F_DROP - 3 * 2.0 / r1, r1)] + [(b(0), b(1), r1)] * 3 + [   # the ticking intro bar, three times under the opener
            (b(1), b(5), r1),                       # the kick on the logo, the MCP scene
            (b(3), b(9), r1),                       # two bars again (the MCP scene is 2 bars longer than the prompt it replaced)
            (b(5), b(17), r1),                      # four bars again for the reuse scene, then as written into the drop on ANYTHING
            (b(17), b(21), r2),                     # four bars of the drop
            (b(23), b(29) + 3.0, r2)]               # the breakdown under the split, the last groove, the final hit and its ring
EDITS["d_minor_drop.m4a"] = _dmd
def _lday(D0=19.73, BAR=1.95076):                   # Launch Day (123 BPM, D minor): bar j counted from its first big drop
    d = lambda j: D0 + BAR * j; FW = F.film_of(F.shL(F.T["wall"]) + F.OPEN)
    r1 = 31 * BAR / (FW - F_DROP); r2 = 10 * BAR / (F_END - FW)
    return [(None, F_DROP - BAR / r1, r1),
            (d(-1), d(16), r1),                     # a bar of intro under a filter, the drop on the logo, sixteen bars of groove
            (d(12), d(16), r1),                     # four bars of groove again under the garden
            (d(16), d(26), r1),                     # a bar of intro under a filter, the drop on the logo, twenty bars of groove (the last four under
                                                    # Atlas), the chord breakdown under the layers, the lift under the scroll
            (d(7), d(8), r1),                       # the one-bar break and riser
            (d(8), d(14), r2),                      # the big drop on ANYTHING, six bars
            (d(24), d(28) + 3.4, r2)]               # the hit on the share, the build, the final hit and its ring
EDITS["launch_day.m4a"] = _lday
GRIDP = {"d_minor_drop.m4a": (0.116, 0.5), "launch_day.m4a": (19.73, 1.95076 / 4)}   # first beat and beat length of each track
GRID = np.array([])                                  # film times of the music's sixteenth notes: every effect is snapped to one
if os.path.basename(MUSIC) in EDITS:
    music = np.zeros((N, 2), np.float32); at = 0; XF = int(0.012 * SR)
    for m0, m1, r in EDITS[os.path.basename(MUSIC)]():
        if m0 is None: at += int(m1 * SR); continue
        if os.path.basename(MUSIC) in GRIDP:                 # its sixteenth notes, as film times
            g0, bt = GRIDP[os.path.basename(MUSIC)]; q = bt / 4
            tb = np.arange(g0 + np.ceil((m0 - g0) / q) * q, m1 - 1e-6, q); GRID = np.concatenate([GRID, at / SR + (tb - m0) / r])
        seg_ = load(MUSIC, tempo=r, start=max(0.0, m0 - 0.012 * r))
        n_ = int((m1 - m0) / r * SR); seg_ = seg_[:n_ + 2 * XF]
        seg_[:XF] *= np.linspace(0, 1, XF)[:, None]; seg_[-XF:] *= np.linspace(1, 0, XF)[:, None]
        i = at - XF; a_, b_ = max(0, i), min(N, i + len(seg_))
        if b_ > a_: music[a_:b_] += seg_[a_ - i:b_ - i]
        at += n_
else:
    music = load(MUSIC, tempo=1 / K, start=M0)[:N]; music = np.pad(music, ((0, N - len(music)), (0, 0)))
music[:int(0.04 * SR)] *= np.linspace(0, 1, int(0.04 * SR))[:, None]
R1 = 31 * 1.95076 / (F.film_of(F.shL(F.T["wall"]) + F.OPEN) - F_DROP)                         # Launch Day's speed up to ANYTHING.
ENTRY = F_DROP - 1.95076 / R1                                                                    # where the music comes in
def sweep_open(x, t0, t1, f0=260, f1=16000, n=48):  # a low-pass that opens from f0 to f1 over t0 - t1, in short blocks
    i0, i1 = int(t0 * SR), int(t1 * SR); y = x.copy(); edges = np.linspace(i0, i1, n + 1).astype(int); zi = None
    for k in range(n):
        fc = f0 * (f1 / f0) ** (((k + 0.5) / n) ** 1.6); sos = signal.butter(2, min(fc, SR / 2.2), "low", fs=SR, output="sos")
        if zi is None: zi = np.zeros((sos.shape[0], 2, 2))
        blk = x[edges[k]:edges[k + 1]]; out_ = np.empty_like(blk)
        for c in (0, 1): out_[:, c], zi[:, :, c] = signal.sosfilt(sos, blk[:, c], zi=zi[:, :, c])
        y[edges[k]:edges[k + 1]] = out_
    return y
if os.path.basename(MUSIC) == "launch_day.m4a": music = sweep_open(music, ENTRY, F_DROP - 0.02)
else: ENTRY = F_DROP - 2.0

def eerie(d):                                       # the problem scene: a dark drone, a glassy cluster that rubs, air
    t = T_(d); D_ = ROOT / 4
    saw = sum(np.sin(2 * np.pi * D_ * k * t * (1 + 0.0015 * np.sin(2 * np.pi * 0.13 * t))) / k for k in range(1, 12))
    drone = lpf(saw, 220) * 0.5 + np.sin(2 * np.pi * D_ / 2 * t) * 0.4
    cl = sum(np.sin(2 * np.pi * f * t + 0.6 * np.sin(2 * np.pi * (0.21 + 0.07 * j) * t)) * (0.5 + 0.5 * np.sin(2 * np.pi * (0.17 + 0.05 * j) * t + j)) ** 2
             for j, f in enumerate([ROOT * 2, ROOT * 2 * 2 ** (1 / 12), ROOT * 3 * 2 ** (-1 / 12), ROOT * 4 * 2 ** (6 / 12)]))
    air = bp(noise(d), 2500, 7000) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.31 * t)) * 0.15
    env = np.minimum(1, t / 1.6)
    L_ = drone + 0.09 * cl + air; R_ = drone + 0.09 * np.roll(cl, int(0.013 * SR)) + np.roll(air, int(0.02 * SR))
    x = np.stack([L_, R_], 1) * env[:, None]; return (x / np.abs(x).max()).astype(np.float32)
def heart(d=0.5):                                   # a muffled heartbeat: two soft low thumps
    t = T_(d); th = lambda t0, a: a * np.sin(2 * np.pi * 52 * (t - t0)) * np.exp(-np.maximum(0, t - t0) / 0.06) * (t >= t0)
    return norm(lpf(th(0, 1.0) + th(0.17, 0.7), 300))
def lowboom(d=2.6):                                 # a deep soft boom with a long tail
    t = T_(d); f = 42 + 30 * np.exp(-t / 0.15)
    return norm(np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.7) + lpf(noise(d), 180) * np.exp(-t / 0.25) * 0.5)
fx = np.zeros((N, 2), np.float32)        # supplied whooshes and impacts (dry)
ui = np.zeros((N, 2), np.float32)        # synthesized UI sounds (sent to a soft room)
duck = np.ones(N, np.float32)            # the music dips a little under the key moments
CACHE = {}
PEAK = {"fast_swoosh": 0.42, "air_whoosh": 0.35, "slow_swoosh": 1.37, "reverse_whoosh": 1.53, "thin_swoosh": 0.62, "simple_whoosh": 0.51,
        "deep_reverse": 2.35, "backwards_whoosh": 0.52, "light_whoosh": 0.29, "impact_boom": 0.02, "trailer_impact": 0.02}

def mixin(bus, x, at, gain, pan):
    if WARP is not None:                              # v5: a v3 film time -> the new timeline (None: that moment was cut)
        at = WARP(at)
        if at is None: return
    i = int(at * SR); a, b = max(0, i), min(N, i + len(x))
    if b <= a: return
    g = np.array([np.sqrt((1 - pan) / 2), np.sqrt((1 + pan) / 2)], np.float32) * 1.414 * gain
    bus[a:b] += x[a - i:b - i, None] * g if x.ndim == 1 else x[a - i:b - i] * g

def qz(at):
    if not len(GRID): return at
    k = np.abs(GRID - at).argmin(); return GRID[k] if abs(GRID[k] - at) < 0.2 else at

def fm(at, raw):                                     # base film time -> film time (None: the removed prompt)
    return at if raw else F.film_of(at)

def put(name, at, gain=0.5, pan=0.0, raw=False):
    at = fm(at, raw)
    if at is None: return
    at = qz(at)
    if name not in CACHE:
        x = load(os.path.join(HERE, "sfx", name + ".mp3")); CACHE[name] = x / max(1e-6, np.abs(x).max())
    mixin(fx, CACHE[name], at - PEAK[name], gain, pan)

def u(x, at, gain=0.3, pan=0.0, raw=False):
    at = fm(at, raw)
    if at is not None: mixin(ui, x, qz(at), gain, float(np.clip(pan, -0.9, 0.9)))
def dip(at, depth=0.7, d=0.6, raw=False):
    at = fm(at, raw)
    if at is None: return
    i0, i1 = int((at - 0.05) * SR), int((at + d) * SR); k = np.linspace(0, 1, max(1, i1 - i0))
    env = 1 - (1 - depth) * np.minimum(1, np.minimum(k / 0.08, (1 - k) / 0.6)); duck[max(0, i0):i1] = np.minimum(duck[max(0, i0):i1], env[:len(duck[max(0, i0):i1])])
def px(x): return (x - 960) / 960 * 0.7           # pan from a screen x

O = F.OPEN; L = F.L0 + O
def LT(uu): return L + F.ur_of(uu)                 # film time of a layers-scene keyframe
def P(x): return F.shL(x) + O                      # film time of an old-timeline time

# 0. the problem scene: an eerie bed, a heartbeat on the beat, a low boom on 'Until it breaks.', the music creeps in filtered
EB = eerie(ENTRY + 1.2); EB[-int(1.4 * SR):] *= np.linspace(1, 0, int(1.4 * SR))[:, None] ** 2
EB[int((F.V1_HIT) * SR):] *= 0.6; mixin(ui, EB, 0.0, 0.34, 0.0)
BT = 2 * 1.95076 / 4 / R1                                            # two beats of the music, in film seconds
for hb in ENTRY - BT * np.arange(1, 6)[::-1]: u(heart(), hb, 0.3 * min(1, hb / 2.0), raw=True)   # on the beat the music will bring
u(lowboom(), F.V1_HIT, 0.5, raw=True); u(glass(1.2, False), F.V1_HIT, 0.1, raw=True)
u(sweep(note(0, -1), note(0, 1), F_DROP - ENTRY, 0.25), ENTRY, 0.08, raw=True)

# 0b. the dark room on screen: soft typing, the AI's replies, an error tone for each failure, the screen floods with light
for tk in np.arange(0.5, 2.3, 0.125): u(key(), tk, rng.uniform(0.05, 0.09), rng.uniform(-0.3, 0.3), raw=True)
for t0 in (1.1, 2.15): u(blip(note(5, 1), 0.06), t0, 0.06, 0.4, raw=True)
for i, t0 in enumerate((2.55, 2.95, 3.35, 3.75, 4.1)): u(pulse(note(0, -1) * (1 + 0.06 * i), 0.5), t0, 0.12 + 0.03 * i, (-0.4, 0.4)[i % 2], raw=True)
u(glass(0.7, True), 4.75, 0.14, raw=True); u(swell(0.8), 4.5, 0.16, raw=True)

# 1. the logo: particles gather with a rising sparkle, a deep reverse pulls in, the chord blooms on the drop
u(sparkle(1.0, 14, 3), F_DROP - 1.05, 0.16)
put("deep_reverse", F_DROP, 0.5); put("impact_boom", F_DROP, 0.3); u(bloom(), F_DROP, 0.42); dip(F_DROP, 0.75, 1.0)
u(tick(4200), F.LOGO_HIT + 0.15 + O, 0.12, -0.15); u(tick(4800), F.LOGO_HIT + 0.3 + O, 0.14, 0.15)       # "Meet" "Plovane."

# 2. Plovane MCP (film time): the command, connected, then what the agent may touch
M = F.MCP_AT
u(sweep(note(0), note(4), 0.35, 0.3), M + 0.05, 0.14, raw=True)
for tk in np.arange(M + 0.375, M + 1.0, 0.125): u(key(), tk, rng.uniform(0.2, 0.3), rng.uniform(-0.2, 0.2), raw=True)
u(enter(), M + 1.0, 0.28, -0.2, raw=True); u(ding(note(5, 1), note(7, 1)), M + 1.15, 0.2, -0.2, raw=True)
u(glass(0.7, True), M + 2.0, 0.12, raw=True); u(pop(note(4, 0)), M + 2.5, 0.2, 0.4, raw=True)
for i in range(4): u(snap(), M + 3.0 + 0.3 * i, 0.22, 0.4, raw=True); u(pop(note(5 + i, 0), 0.1), M + 3.0 + 0.3 * i, 0.08, 0.4, raw=True)
u(thunk(0.6), M + 3.6, 0.12, 0.4, raw=True)                                             # secrets: blocked
u(tick(3600), M + 4.4, 0.1, 0.4, raw=True)
u(tick(3600), F.T["build"] + 3.0 + O, 0.1); u(tick(4300), F.T["build"] + 3.15 + O, 0.12)                # "every piece."

# 3. agents: each one pops in, draws a line to its block, then data pulses run down the lines
TG = F.T["agents"] + O
for i in range(3):
    u(pop(note(2 + 2 * i, 0)), TG + 0.2 + 0.35 * i + 0.18, 0.3, 0.55)
    u(sweep(2400, 1200, 0.45, 0.15), TG + 0.7 + 0.35 * i, 0.08, 0.3)
    u(snap(), TG + 1.25 + 0.35 * i, 0.16, -0.05)
t_ = TG + 1.4
while t_ < 18.3:
    u(blip(rng.choice([note(5, 1), note(7, 1), note(9, 1)]), 0.05), t_, 0.07, rng.uniform(-0.3, 0.5)); t_ += rng.choice([0.25, 0.5, 0.5, 0.75])
for i in range(3):                                                  # each agent's file card: it opens, keys rattle, it finishes
    c0 = TG + 1.0 + 0.3 * i; u(wood(note(2 + i, 1)), c0, 0.14, 0.2 * i - 0.2)
    for kk in range(3): u(key(), c0 + 0.375 + 0.25 * kk, 0.1, 0.2 * i - 0.2)
    u(kalimba(note(5 + i, 1), 0.6), c0 + 1.25, 0.12, 0.2 * i - 0.2)
u(glass(0.8, True), 18.2 + O, 0.14); u(pop(note(7, 0)), 18.75 + O, 0.16); u(ding(note(5, 1), note(7, 1)), 18.85 + O, 0.2)   # test-writer card

# 4. safe: connections draw, a checkmark, a scan line finds the secret, the fix lands
TS = F.T["safe"] + O
u(sweep(1800, 3200, 0.8, 0.12), TS + 0.05, 0.07)
u(tick(3000), TS + 1.9, 0.18, 0.3); u(ding(note(5, 1), note(7, 1)), TS + 1.95, 0.16, 0.3)
u(glass(0.8, False), TS + 1.95, 0.16, 0.35); u(blip(note(0, 1), 0.08), TS + 2.55, 0.08, 0.35)
u(ding(note(7, 1), note(10, 1)), TS + 3.05, 0.22, 0.35); dip(TS + 3.05, 0.85, 0.4)

# 5. the layers: the map slides in, arrows draw with a pen, the stack explodes, each layer arrives
u(sweep(note(0, -1), note(4, -1), 0.6, 0.4), L - 0.05, 0.12)
for k, (a, b, lab, ok) in enumerate(F.LARROWS):
    (x0, y0), (x1, y1) = F._edge(a, b); pn = ((x0 + x1) / 2 - 850) / 850 * 0.5
    u(sweep(1600, 2600, 0.42, 0.06), L + 0.15 + 0.1 * k, 0.06, pn)
    u(tick(2600 + 180 * k), L + 0.15 + 0.1 * k + 0.33, 0.1, pn)
t_ = L + 0.9                                       # live requests: quiet blips while the map is up
while t_ < LT(4.3):
    u(blip(rng.choice([note(5, 1), note(7, 1), note(9, 1), note(10, 1)]), 0.045), t_, 0.045, rng.uniform(-0.5, 0.5)); t_ += rng.choice([0.5, 0.5, 0.75, 1.0])
u(glass(0.9, True), L + 0.6, 0.14); put("light_whoosh", L + 1.05, 0.2)
for i in range(2, 5): u(pop(note(i + 1, 0)), LT(0.75 + 0.18 * i) + 0.12, 0.12, 0.1)
# the refunds call fails: a muted pulse and two falling notes, then the alarm rings ping softly
FT = L + F.FAIL_UR
u(pulse(note(0, -1)), FT, 0.24, -0.3); u(error2(), FT + 0.02, 0.24, -0.3); dip(FT, 0.8, 0.5)
for r in range(3): u(ping(note(4, 1) if r == 0 else note(2, 1)), FT + 0.35 + r / 1.1, 0.07 * (0.75 ** r), -0.35)
# one layer at a time comes forward: a rising chime each, with what that layer shows
SP = [F.H0 + 0.02 + (F.H1 - F.H0) / 4 * (i - 1) for i in range(1, 5)]
for i, st in enumerate(SP):
    u(chime(note(5 + i if i < 3 else 10, 0), 2.2), LT(st) + 0.04, 0.24, (-0.25, 0.25, -0.15, 0.15)[i])
u(sweep(note(0, 0), note(5, 0), 1.6, 0.25), LT(SP[1]) + 0.3, 0.06)                                       # agent tasks: progress
for k in range(5): u(tick(3000 + 300 * k), LT(SP[2]) + 0.3 + 0.07 * k, 0.1, -0.6 + 0.3 * k)              # tests: badges tick in
u(error2(note(0, 0)), LT(SP[2]) + 0.75, 0.08, -0.5)
u(thunk(), LT(SP[3]) + 0.3, 0.22, 0.45)                                                                   # security: blocked
# the stack collapses and settles, the camera pushes into the red arrow, the file opens
u(softhit(0.8), LT(4.3) - 0.05, 0.14)
u(glass(0.9, True), LT(5.0), 0.16); u(sweep(note(0, -1), note(4, 0), 0.55, 0.3), LT(5.0) + 0.05, 0.1)
for j in range(4): u(tick(2400 + 250 * j, 0.05), LT(5.2 + 0.11 * j) + 0.12, 0.2, -0.2 + 0.13 * j)
u(error2(), LT(5.95), 0.16, 0.1)
u(hum(), LT(6.15), 0.12)
u(ding(note(7, 1), note(10, 1)), LT(6.4), 0.26, 0.1); dip(LT(6.4), 0.8, 0.5)

# 5b. the reuse scene (film time): /suggest, the model scans, library blocks snap in, the agent writes the rest, tokens fall
R = F.REUSE_AT
u(sweep(note(0, -1), note(4, -1), 0.5, 0.35), R + 0.05, 0.12, raw=True)
u(tick(3000), R + 0.45, 0.12, -0.4, raw=True); u(enter(), R + 0.95, 0.3, -0.4, raw=True); u(blip(note(5, 1), 0.08), R + 1.0, 0.1, -0.4, raw=True)
dip(R + 0.95, 0.85, 0.4, raw=True)
u(pop(note(2, 0)), R + 1.0, 0.16, 0.4, raw=True); u(glass(1.05, False), R + 1.6, 0.15, 0.4, raw=True)
for tk in np.arange(R + 1.625, R + 2.6, 0.125): u(blip(rng.choice([note(5, 1), note(7, 1), note(9, 1)]), 0.04), tk, 0.05, rng.uniform(0.2, 0.6), raw=True)
for k2, land in enumerate((R + 3.2, R + 3.65)):                                          # the two library blocks fly in and snap
    put("light_whoosh", land - 0.3, 0.22, 0.7, raw=True); u(snap(), land, 0.32, 0.3, raw=True); u(ding(note(5 + 2 * k2, 1), note(7 + 2 * k2, 1)), land + 0.05, 0.18, 0.3, raw=True)
u(ding(note(7, 1), note(10, 1)), R + 3.75, 0.16, -0.4, raw=True)                         # "2 verified blocks assembled"
u(pop(note(3, 0)), R + 4.25, 0.14, 0.4, raw=True); u(pop(note(4, 0)), R + 4.3, 0.14, 0.4, raw=True)
u(sweep(note(0, 0), note(4, 0), 0.5, 0.25), R + 4.25, 0.07, -0.4, raw=True)
u(glass(0.5, True), R + 4.75, 0.12, -0.4, raw=True)
for q, tk in enumerate(np.arange(R + 5.125, R + 5.85, 0.125)): u(tick(3400 - 160 * q, 0.03), tk, 0.12, -0.4, raw=True)   # the count falls
u(ding(note(5, 1), note(7, 1)), R + 5.85, 0.22, -0.4, raw=True); dip(R + 5.85, 0.85, 0.4, raw=True)
u(sweep(note(0, 0), note(7, 0), 1.2, 0.3), R + 5.9, 0.1, -0.4, raw=True); u(softhit(0.8), R + 5.9, 0.16, raw=True)   # "It compounds."
u(ding(note(7, 1), note(10, 1)), R + 7.0, 0.2, -0.4, raw=True)
for k3, (Bp, dr) in enumerate(F.PUSHES):                                                 # the slide transitions
    put(["fast_swoosh", "light_whoosh", "simple_whoosh", "air_whoosh", "fast_swoosh"][k3 % 5], Bp + 0.2, 0.32, 0.5 * dr, raw=True)
put("light_whoosh", R + 4.75, 0.26, -0.6, raw=True); put("light_whoosh", R + 4.8, 0.26, 0.6, raw=True)   # the cards slide away
u(swell(1.0), R + 4.0, 0.12, raw=True); u(chime(note(0, 1), 2.0, 0.5), R + 5.0, 0.12, raw=True)           # the app board fades in
for q, tk in enumerate(np.arange(R + 6.0, R + 7.2, 0.25)): u(marimba(note(q, 1), 0.35), tk, 0.11, -0.3 + 0.12 * q, raw=True)   # the curve draws

# 5b'. the library panel: Hugging Face and GitHub pop in
u(pop(note(4, 0)), R + 1.75, 0.14, -0.5, raw=True); u(pop(note(7, 0)), R + 1.9, 0.14, -0.4, raw=True)

# 5bb. the garden (film time): the Save click, the seed falls and lands, the tree grows, leaves open, the projects come in
G = F.GREEN_AT; gb = lambda n: G + 0.32 + F.ABT * n
u(sweep(note(0, 0), note(7, 0), 0.5, 0.2), G + 0.05, 0.1, raw=True)
air = bp(noise(F.GREEN_LEN + 0.6), 300, 2500) * 0.25; tt = T_(F.GREEN_LEN + 0.6); air *= np.minimum(1, tt / 0.8) * np.minimum(1, (tt[-1] - tt) / 0.8) * (0.7 + 0.3 * np.sin(tt * 0.9))
mixin(ui, norm(air), G, 0.05, 0.0)                                                                     # wind through the grass
def bird(f0=3200, d=0.5):                                                                              # a small bird: two quick chirps
    t = T_(d); o = np.zeros_like(t)
    for c0 in (0.0, 0.16):
        m = (t >= c0) & (t < c0 + 0.09); tc = t[m] - c0; o[m] = np.sin(2 * np.pi * (f0 + 2400 * tc / 0.09) * tc) * np.sin(np.pi * tc / 0.09) ** 2
    return norm(o)
for t0, f0, pn in ((gb(1), 3400, 0.7), (gb(6.5), 3000, -0.6), (gb(12), 3600, 0.5)): u(bird(f0), t0, 0.05, pn, raw=True)
u(click(1800), gb(3), 0.3, 0.3, raw=True); u(kalimba(note(5, 1)), gb(3), 0.14, 0.3, raw=True)
u(sweep(note(7, 1), note(0, 0), 0.9, 0.3), gb(3.2), 0.08, raw=True); u(wood(300, 0.12), gb(4.4), 0.3, raw=True); u(softhit(0.8), gb(4.4), 0.12, raw=True)
u(swell(1.6), gb(4.5), 0.12, raw=True)
for q in range(10): u(marimba(note([0, 2, 3, 4, 5, 7, 9, 10, 12, 14][q], 0), 0.35), gb(6.2) + 0.1 * q, 0.08, -0.5 + 0.1 * q, raw=True)   # leaves open
for i in range(9): u(kalimba(note(5 + (i % 5), 1), 0.5), gb(8) + 0.12 * i, 0.06, (-0.5, 0.5)[i % 2], raw=True)            # names appear
for i in range(3): u(pop(note(3 + 2 * i, 0)), gb(11 + 0.6 * i), 0.16, (-0.6, 0.6, 0.6)[i], raw=True); u(tick(3000), gb(11 + 0.6 * i) + 0.3, 0.08, (-0.6, 0.6, 0.6)[i], raw=True)

# 5c. Atlas builds the whiteboard (film time, on the beat): the command, the template drops in, edits, colors, widgets
AT = F.ATLAS_AT; ab = lambda n: AT + 0.32 + F.ABT * n
u(sweep(note(0, -1), note(7, -1), 0.4, 0.3), AT + 0.05, 0.12, raw=True)
for kk in range(4): u(tick(3000 + 200 * kk), ab(0.5 + 0.375 * kk), 0.08, -0.6, raw=True)                 # the highlight steps through the library
for tk in np.arange(ab(1), ab(2), F.ABT / 4): u(key(), tk, rng.uniform(0.14, 0.22), rng.uniform(-0.1, 0.2), raw=True)
u(enter(), ab(2), 0.28, raw=True); u(kalimba(note(5, 1)), ab(2), 0.14, -0.6, raw=True)
for i in range(5): u(marimba(note([0, 2, 3, 4, 5][i], 0), 0.4), ab(2.5 + 0.25 * i) + 0.1, 0.2, -0.4 + 0.2 * i, raw=True); u(wood(700 + 90 * i), ab(2.5 + 0.25 * i) + 0.12, 0.1, -0.4 + 0.2 * i, raw=True)
for k in range(4): u(sweep(1600, 2600, 0.35, 0.06), ab(3.5 + 0.25 * k), 0.05, 0.3, raw=True)
u(ding(note(7, 1), note(10, 1)), ab(4.5), 0.16, 0.6, raw=True)                                           # tokens chip
u(glass(0.5, True), ab(5.5), 0.14, -0.4, raw=True); u(pop(note(5, 0)), ab(5.5), 0.16, -0.4, raw=True)    # the rename
u(marimba(note(7, 0)), ab(6), 0.2, 0.5, raw=True); u(sweep(1600, 2600, 0.35, 0.06), ab(6.5), 0.06, 0.5, raw=True)
for tk in np.arange(ab(6.5), ab(7), F.ABT / 4): u(key(), tk, 0.14, 0.1, raw=True)
u(kalimba(note(9, 1), 0.6), ab(7.25), 0.13, 0.1, raw=True); u(kalimba(note(10, 1), 0.6), ab(7.5), 0.13, 0.1, raw=True)
u(swell(0.5), ab(8) - 0.5, 0.1, raw=True); put("light_whoosh", ab(8.5), 0.22, 0.7, raw=True)            # code changed
u(pulse(note(0, 0), 0.5), ab(8.5), 0.1, 0.2, raw=True)
for tk in np.arange(ab(9), ab(10), F.ABT / 2): u(blip(note(5, 1), 0.04), tk, 0.05, 0.2, raw=True)        # tests running
u(ding(note(5, 1), note(7, 1)), ab(10), 0.22, 0.2, raw=True); dip(ab(10), 0.85, 0.4, raw=True)          # passing
u(error2(note(0, 0)), ab(10.5), 0.1, -0.3, raw=True)
for k, t0 in enumerate((ab(11.5), ab(12.5))):                                                            # widgets fly in from the library
    put(["simple_whoosh", "thin_swoosh"][k], t0 + 0.3, 0.2, -0.3 + 0.4 * k, raw=True); u(snap(), t0 + 0.55, 0.3, 0.1 * k, raw=True)
    u(marimba(note(7 + 2 * k, 1), 0.5), t0 + 0.58, 0.15, 0.1 * k, raw=True)
for q, tk in enumerate(np.arange(ab(13.25), ab(15), F.ABT)): u(tick(2600 + 250 * q, 0.03), tk, 0.1, -0.2, raw=True)   # progress fills

# 6. the project scroll: a tick each time a row of tiles passes, speeding up into the wall
S0, S1 = F.S0 + O, F.S1 + O; D = S1 - S0; last = 0
for r, tk in enumerate(np.arange(S0, S1 - 0.05, 0.25)):   # eighths
    s = (tk - S0) / D; u(tick(2200 + 900 * s, 0.03), tk, 0.16 + 0.1 * s, 0.4 if r % 2 else -0.4)
put("fast_swoosh", S0, 0.5); u(glass(D, True), S0 + 0.1, 0.1)
for jj, x in enumerate(np.linspace(S0 + 0.9, S1 - 0.6, 4)): put("simple_whoosh", x, 0.2 + 0.04 * jj, pan=(-0.5 if jj % 2 else 0.5))
put("backwards_whoosh", S1, 0.5)

# 7. words and the big project
W = P(F.T["wall"]); u(softhit(), W, 0.38); u(snap(), W, 0.2); dip(W, 0.7, 0.6)                          # ANYTHING.
u(sparkle(1.0, 18, 5), W + 1.2, 0.14)                                                                     # letters fill
B = P(F.T["big"]); u(swell(1.5), B - 1.5, 0.22); u(softhit(), B, 0.3); u(bloom(2.5), B, 0.14)
SPL = P(F.T['split'] + 0.4); put("light_whoosh", SPL, 0.3, -0.7); put("light_whoosh", SPL + 0.05, 0.3, 0.7); u(softhit(0.8), SPL, 0.16)
SHR = P(F.T['share'] + 0.1); put("fast_swoosh", SHR, 0.3, 0.4); u(ping(note(7, 1)), SHR + 0.15, 0.12, 0.5)
JN = P(F.T['join'] + 0.2); u(snap(), JN - 0.06, 0.4, -0.3); u(snap(), JN, 0.45, 0.3); u(chime(note(5, 1), 1.4), JN, 0.22)

# 8. the pushes through the screen and the finale
ZK = 0
for c, dr, amt in F.ZOOMS:
    if abs(c - F_DROP) < 0.5 or abs(c - F.END_FILM_BASE) < 1.0 or abs(c - F.S0 - O) < 0.2: continue
    if dr > 0:
        nm = ["air_whoosh", "simple_whoosh", "thin_swoosh", "fast_swoosh"][ZK % 4]; ZK += 1
        put(nm, c, 0.42 * amt, pan=(-0.2 if ZK % 2 else 0.2))
    else: put("slow_swoosh", c, 0.36 * amt)
FEB = F.END_FILM_BASE; put("reverse_whoosh", FEB, 0.45); put("trailer_impact", FEB, 0.4); u(bloom(4.5), FEB, 0.4); dip(FEB, 0.7, 1.2)

# ---------------------------------------------------------------- mix
wet = np.stack([signal.fftconvolve(ui[:, c], reverb_ir(), mode="full")[:N] for c in (0, 1)], 1).astype(np.float32)
bus = ui * 0.85 + wet * 0.35
out = music * 0.82 * duck[:, None] + fx * 0.5 + bus * 0.9
if os.environ.get('STEMS'):                          # v5: keep the music (v3 time) and the effects (warped time) apart
    np.save(os.path.join(HERE, '_stem_music_v3.npy'), (music * 0.82 * duck[:, None]).astype(np.float32))
    np.save(os.path.join(HERE, '_stem_fx.npy'), (fx * 0.5 + bus * 0.9).astype(np.float32))
out[-int(0.9 * SR):] *= np.linspace(1, 0, int(0.9 * SR))[:, None]
tmp = os.path.join(HERE, "_mix_sd_raw.wav")
with wave.open(tmp, "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(out / max(1, np.abs(out).max()), -1, 1) * 32767).astype("<i2").tobytes())
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tmp, "-af", "loudnorm=I=-14:TP=-1.0", "-ar", str(SR), os.path.join(HERE, "mix_sd.wav")], check=True)
os.remove(tmp); print(f"wrote mix_sd.wav  (stretch {K:.4f}, key {os.environ.get('KEY', 'D')} {'minor' if MINOR else 'major'})")
