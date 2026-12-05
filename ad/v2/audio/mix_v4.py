"""Soundtrack for film v4: the v3 mix (mix_sd.py) moved V4_SHIFT later, under a new opening:
the fix-it loop in a dark room (drone, heartbeat on the music's beat, keys, replies, error tones, the token count racing), the screen going
dark, and Plovane booting on the monitor as the music comes in.
usage: MUSIC=music/launch_day.m4a python mix_v4.py     -> mix_v4.wav
"""
import os, runpy, subprocess, sys, wave
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
g = runpy.run_path(os.path.join(HERE, 'mix_sd.py'))                 # also writes mix_sd.wav (the v3 timeline)
F = g['F']; SR = g['SR']; u_ = g
import soundfile as sf
old, _ = sf.read(os.path.join(HERE, 'mix_sd.wav'), dtype='float32')
N = int((F.DUR_V4 + 0.5) * SR); out = np.zeros((N, 2), np.float32)
SHIFT = F.V4_SHIFT; E = g['ENTRY']                                    # the music comes in one bar before the drop
i0 = int((E - 0.05) * SR); seg = old[i0:].copy(); seg[:int(0.08 * SR)] *= np.linspace(0, 1, int(0.08 * SR))[:, None]
j0 = int((E - 0.05 + SHIFT) * SR); n = min(len(seg), N - j0); out[j0:j0 + n] += seg[:n]

fx = np.zeros((N, 2), np.float32)
def put(x, at, gain, pan=0.0):
    i = int(at * SR); a, b = max(0, i), min(N, i + len(x))
    if b <= a: return
    gg = np.array([np.sqrt((1 - pan) / 2), np.sqrt((1 + pan) / 2)], np.float32) * 1.414 * gain
    fx[a:b] += (x[a - i:b - i, None] * gg) if x.ndim == 1 else x[a - i:b - i] * gg
rng = np.random.default_rng(3); T_ = g['T_']; note = g['note']
ent = E + SHIFT                                                     # film time the music enters
bed = g['eerie'](ent + 0.6); k = np.ones(len(bed), np.float32); f0, f1 = int((ent - 1.2) * SR), int((ent + 0.6) * SR)
k[f0:f1] = np.linspace(1, 0, f1 - f0) ** 2; k[f1:] = 0; k[:int(1.5 * SR)] *= np.linspace(0, 1, int(1.5 * SR)); put(bed * k[:, None], 0, 0.30)
beat = 2 * 1.95076 / 4 / g['R1']
for hb in ent - beat * np.arange(1, 13)[::-1]:
    if hb > 0.6: put(g['heart'](), hb, 0.26 * min(1, hb / 2))
for t_me, me, t_ai, ai, t_err in F.LOOP:                            # each prompt: keys, enter; the reply; errors again
    for kk in range(len(me)): put(g['key'](), t_me + 0.45 * kk / max(1, len(me)), rng.uniform(0.12, 0.2), 0.3)
    put(g['enter'](), t_me + 0.5, 0.22, 0.3); put(g['blip'](note(5, 1), 0.06), t_ai, 0.08, 0.35)
for kk in range(12): put(g['key'](), 1.0 + 0.04 * kk, 0.1, 0.3)
for i, (t0, ln, msg) in enumerate(F.ERRS): put(g['pulse'](note(0, -1) * (1 + 0.04 * i), 0.5), t0, 0.16 + 0.02 * i, -0.3 + 0.12 * i)
put(g['error2'](), 8.1, 0.14, 0.3)                                  # "Sorry, I couldn't fix this."
ts = 9.0; dt = 0.16                                                 # the token count races
while ts < 10.6: put(g['tick'](2400 + 900 * (ts - 9) / 1.6, 0.03), ts, 0.07, 0.4); ts += dt; dt = max(0.035, dt * 0.86)
put(g['softhit'](1.2), 10.5, 0.22); put(g['lowboom'](), 11.6, 0.34)
put(g['swell'](1.2), ent - 1.0, 0.16); put(g['chime'](note(0, 1), 2.0, 0.6), 12.85, 0.1)
mix = out + fx
mix[-int(0.9 * SR):] *= np.linspace(1, 0, int(0.9 * SR))[:, None]
tmp = os.path.join(HERE, '_mix_v4_raw.wav')
with wave.open(tmp, 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(mix / max(1, np.abs(mix).max()), -1, 1) * 32767).astype('<i2').tobytes())
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', tmp, '-af', 'loudnorm=I=-14:TP=-1.0', '-ar', str(SR), os.path.join(HERE, 'mix_v4.wav')], check=True)
os.remove(tmp); print('wrote mix_v4.wav', round(len(mix) / SR, 2), 's; music enters at', round(ent, 2))
