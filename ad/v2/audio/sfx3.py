"""Trailer sound design for v3, synthesized (no samples): booms on hits, braams on the logo and the end card, whooshes on
the zoom transitions, risers into the big moments, a tightening clock tick under the problem opener, a low drone.
Times are read from film3 (HITS, ZOOMS, CUTS) so they stay in sync. Writes audio/sfx3.wav (48 kHz stereo)."""
import os, sys
import numpy as np, soundfile as sf
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); os.environ.setdefault('SS', '1')
import film3 as F
SR = 48000; N = int(F.DUR * SR); rng = np.random.default_rng(1); out = np.zeros((N, 2), np.float32)

def lp(x, fc):                                                          # one-pole low-pass (fc may be an array)
    a = np.exp(-2 * np.pi * np.broadcast_to(fc, x.shape) / SR); y = np.empty_like(x); s = 0.0
    for i in range(len(x)): s = (1 - a[i]) * x[i] + a[i] * s; y[i] = s
    return y
def add(t0, sig, pan=0.0, g=1.0):
    i = int(t0 * SR)
    if i >= N or i + len(sig) <= 0: return
    j0 = max(0, -i); sig = sig[j0:]; i = max(0, i); n = min(len(sig), N - i)
    out[i:i + n, 0] += sig[:n] * g * (1 - pan) ** 0.5; out[i:i + n, 1] += sig[:n] * g * (1 + pan) ** 0.5
def boom(d=1.6):
    t = np.arange(int(d * SR)) / SR; f = 35 + 75 * np.exp(-t * 9); ph = 2 * np.pi * np.cumsum(f) / SR
    body = np.sin(ph) * np.exp(-t * 2.6); click = lp(rng.normal(0, 1, len(t)).astype(np.float32), 900) * np.exp(-t * 40) * 2
    return np.tanh((body + click) * 1.4).astype(np.float32)
def braam(d=3.2, root=55.0):
    t = np.arange(int(d * SR)) / SR; s = np.zeros_like(t)
    for f, gg in ((root, 1), (root * 1.005, .8), (root * 2, .6), (root * 1.5, .5), (root * 3, .25), (root * 0.5, .7)):
        s += gg * (2 * ((f * t + rng.random()) % 1) - 1)
    env = np.minimum(1, t / 0.04) * np.exp(-t * 0.9); s = lp((s * env).astype(np.float32), 400 + 1800 * np.exp(-t * 2.5))
    return np.tanh(s * 0.9).astype(np.float32)
def whoosh(d=0.9, up=True):
    t = np.arange(int(d * SR)) / SR; n = rng.normal(0, 1, len(t)).astype(np.float32); x = t / d
    fc = 300 + 5000 * (x if up else 1 - x) ** 2; env = np.sin(np.pi * x) ** 2
    return (lp(n, fc) - lp(n, fc * 0.25)) * env * 1.6
def riser(d=2.2):
    t = np.arange(int(d * SR)) / SR; x = t / d; n = rng.normal(0, 1, len(t)).astype(np.float32)
    tone = np.sin(2 * np.pi * np.cumsum(180 + 900 * x ** 2) / SR) * 0.25
    return ((lp(n, 400 + 7000 * x ** 2) * 0.8 + tone) * x ** 2.2).astype(np.float32)
def tick():
    t = np.arange(int(0.05 * SR)) / SR; return (np.sin(2 * np.pi * 2400 * t) * np.exp(-t * 160)).astype(np.float32)

# problem opener: a clock that tightens towards "Until it breaks", then a low hit and silence
MUSIC = bool(os.environ.get('MUSIC'))          # under a music track: only whooshes and soft hits
tt = 0.3
while not MUSIC and tt < F.V1_HIT - 0.05: add(tt, tick(), pan=0.3 if int(tt * 10) % 2 else -0.3, g=0.25); tt += max(0.12, 0.5 - tt * 0.06)
if not MUSIC: add(F.V1_HIT, boom(2.2), g=0.9); add(F.V1_HIT, braam(2.0, 41.2), g=0.35)
add(F.ZOOMS[0][0] - 0.6, whoosh(1.0), g=0.55)
if not MUSIC: add(F.LOGO_HIT + F.OPEN - 2.2, riser(2.2), g=0.45); add(F.LOGO_HIT + F.OPEN, braam(3.6), g=0.6); add(F.LOGO_HIT + F.OPEN, boom(2.0), g=0.9)
for c, dr, amt in F.ZOOMS[1:]: add(c - 0.45, whoosh(0.9, dr > 0), pan=0.2 * dr, g=0.5 * amt)
for h in F.HITS:
    if abs(h - (F.LOGO_HIT + F.OPEN)) > 0.1 and abs(h - F.V1_HIT) > 0.1: add(h, boom(1.2), g=0.55)
if not MUSIC: add(F.T['flash'] + F.OPEN - 2.0, riser(2.0), g=0.4); add(F.L0 + F.LD + F.OPEN - 1.6, riser(1.6), g=0.4); add(F.END_FILM - 2.4, riser(2.4), g=0.45)
if not MUSIC: add(F.END_FILM, braam(4.5, 41.2), g=0.7); add(F.END_FILM, boom(2.4), g=1.0)
# a low drone from the logo to the end card, breathing with the act changes
t = np.arange(N) / SR; dr = (np.sin(2 * np.pi * 55 * t) + 0.5 * np.sin(2 * np.pi * 82.4 * t) + 0.3 * np.sin(2 * np.pi * 110.3 * t)) * 0.06
dr *= (0 if MUSIC else 1) * np.clip((t - (F.LOGO_HIT + F.OPEN)) / 1.5, 0, 1) * np.clip((F.END_FILM - t) / 0.4, 0, 1); out += dr[:, None].astype(np.float32)
out /= max(1e-6, np.abs(out).max() / 0.89); sf.write(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sfx3_music.wav' if MUSIC else 'sfx3.wav'), out, SR); print('wrote sfx3')
