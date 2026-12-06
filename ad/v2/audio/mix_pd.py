"""Soundtrack for film v3: the Precision Drop track, fitted to the film, plus a sound design built from whooshes and impacts.
The track is trimmed and stretched by 1.4% (pitch kept) so its drop lands on the logo (6.9 s) and its last hit on the final logo.
Effects are placed from film3's own times, so they follow any retiming. Writes audio/mix_pd.wav (48 kHz stereo, -14 LUFS).
python mix_pd.py
"""
import os, subprocess, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import film3 as F

SR = 48000; N = int(F.DUR * SR)
M_DROP, M_END = 7.3, 58.37                       # the track's drop and last hit (its own seconds)
F_DROP, F_END = F.LOGO_HIT + F.OPEN, F.END_FILM    # where they land in the film
K = (F_END - F_DROP) / (M_END - M_DROP)            # film seconds per track second
M0 = M_DROP - F_DROP / K                           # track second at film 0


def load(path, tempo=1.0, start=0.0):
    af = f"atrim=start={start},asetpts=PTS-STARTPTS,atempo={tempo}" if start or tempo != 1.0 else "anull"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-af", af, "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


music = load(os.path.join(HERE, "music", "precision_drop.m4a"), tempo=1 / K, start=M0)[:N]
music = np.pad(music, ((0, N - len(music)), (0, 0)))
music[:int(0.04 * SR)] *= np.linspace(0, 1, int(0.04 * SR))[:, None]
sfx = np.zeros((N, 2), np.float32)
CACHE = {}
PEAK = {"fast_swoosh": 0.42, "air_whoosh": 0.35, "slow_swoosh": 1.37, "reverse_whoosh": 1.53, "thin_swoosh": 0.62, "simple_whoosh": 0.51,
        "deep_reverse": 2.35, "backwards_whoosh": 0.52, "light_whoosh": 0.29, "impact_boom": 0.02, "trailer_impact": 0.02}


def put(name, at, gain=0.5, pan=0.0, peak=True):
    """Place an effect so its loudest moment (or its start) lands at film time `at`."""
    if name not in CACHE:
        x = load(os.path.join(HERE, "sfx", name + ".mp3")); CACHE[name] = x / max(1e-6, np.abs(x).max())
    x = CACHE[name]; i = int((at - (PEAK[name] if peak else 0)) * SR)
    a, b = max(0, i), min(N, i + len(x))
    if b <= a: return
    g = np.array([min(1, 1 - pan), min(1, 1 + pan)], np.float32) * gain
    sfx[a:b] += x[a - i:b - i] * g


O = F.OPEN; L = F.L0 + O
# the logo: a deep reverse whoosh pulls into the drop, a low impact under it
put("deep_reverse", F_DROP, 0.55); put("impact_boom", F_DROP, 0.35)
# pushes through the screen: an air whoosh, with a thin swoosh on top for the big ones
for c, dr, amt in F.ZOOMS:
    if abs(c - F_DROP) < 0.5 or abs(c - F_END) < 1.0: continue
    if dr > 0:
        put("air_whoosh", c, 0.45 * amt, pan=-0.15)
        if amt >= 1.0 and c > 9: put("thin_swoosh", c, 0.25, pan=0.25)
    else:
        put("slow_swoosh", c, 0.4 * amt)
# the layers come forward one at a time: a light whoosh each, left and right
for i in range(1, 5):
    st = F.H0 + 0.02 + (F.H1 - F.H0) / 4 * (i - 1)
    put("light_whoosh", L + F.ur_of(st) + 0.05, 0.32, pan=(-0.35 if i % 2 else 0.35))
put("simple_whoosh", L + F.ur_of(5.0) + 0.25, 0.35)                     # the file opens
# the project scroll: a fast swoosh in, quick passes as it speeds up, a backwards whoosh into the wall
S0, S1 = F.S0 + O, F.S1 + O
put("fast_swoosh", S0, 0.5)
for j, x in enumerate(np.linspace(S0 + 0.9, S1 - 0.6, 4)): put("simple_whoosh", x, 0.22 + 0.04 * j, pan=(-0.5 if j % 2 else 0.5))
put("backwards_whoosh", S1, 0.5)
# the finale: a long reverse whoosh into the last hit, a trailer impact on the logo
put("reverse_whoosh", F_END, 0.5); put("trailer_impact", F_END, 0.45)

out = music * 0.9 + sfx * 0.55
out[-int(0.9 * SR):] *= np.linspace(1, 0, int(0.9 * SR))[:, None]
tmp = os.path.join(HERE, "_mix_pd_raw.wav")
import wave
with wave.open(tmp, "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((np.clip(out, -1, 1) * 32767).astype("<i2").tobytes())
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tmp, "-af", "loudnorm=I=-14:TP=-1.0", "-ar", str(SR), os.path.join(HERE, "mix_pd.wav")], check=True)
os.remove(tmp); print(f"wrote mix_pd.wav  (track stretch {K:.4f}, starts at {M0:.2f} s)")
