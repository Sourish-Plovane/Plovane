"""Soundtrack for film v5 (film5.py): the v4 music with whole bars repeated wherever the picture was slowed, five more
bars for the data center; every effect of the v3 design moved onto the new timeline (and back onto the beat); the
dark-room opener as in v4; new sounds for the data center and the wall of startups.
usage: MUSIC=music/launch_day.m4a python mix_v5.py     -> mix_v5.wav
"""
import os, runpy, subprocess, sys, wave
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import film5 as V
F = V.F; SR = 48000
N5 = int((V.DUR5 + 0.6) * SR)

def warp(at3):
    t4 = at3 + F.V4_SHIFT
    if t4 < ENTRY4 - 0.05: return None
    t5 = V.v4_to_v5(t4)
    if t5 is None: return None
    if t4 < 73.2:                                                   # back onto the music's sixteenths (bar phase is kept by whole-bar inserts)
        q = V.B / 16; t5 = V.G0 + round((t5 - V.G0) / q) * q if abs(t5 - (V.G0 + round((t5 - V.G0) / q) * q)) < 0.12 else t5
    return t5
ENTRY4 = 1e9                                                       # set after the first pass (needs mix_sd's ENTRY)
probe = runpy.run_path(os.path.join(HERE, 'mix_sd.py'), init_globals={'WARP_FN': None})   # v3 pass: gives ENTRY (writes mix_sd.wav)
ENTRY4 = probe['ENTRY'] + F.V4_SHIFT
os.environ['STEMS'] = '1'
g = runpy.run_path(os.path.join(HERE, 'mix_sd.py'), init_globals={'WARP_FN': warp, 'N_SECONDS': V.DUR5 + 1.0})
mus3 = np.load(os.path.join(HERE, '_stem_music_v3.npy')); fx5 = np.load(os.path.join(HERE, '_stem_fx.npy'))[:N5]
fx5 = np.pad(fx5, ((0, N5 - len(fx5)), (0, 0)))

# the music on the v4 timeline (enters one bar before the drop), then rebuilt on v5
E3 = probe['ENTRY'] - 0.05; N4 = int((F.DUR_V4 + 1) * SR)
mus4 = np.zeros((N4, 2), np.float32); s_ = mus3[int(E3 * SR):].copy(); s_[:int(0.08 * SR)] *= np.linspace(0, 1, int(0.08 * SR))[:, None]
j0 = int((E3 + F.V4_SHIFT) * SR); n_ = min(len(s_), N4 - j0); mus4[j0:j0 + n_] = s_[:n_]
mus5 = np.zeros((N5, 2), np.float32); XF = int(0.015 * SR)
def place(a4, b4, at5):
    seg_ = mus4[int(a4 * SR):int(b4 * SR)].copy()
    if len(seg_) > 2 * XF: seg_[:XF] *= np.linspace(0, 1, XF)[:, None]; seg_[-XF:] *= np.linspace(1, 0, XF)[:, None]
    i = int(at5 * SR); m = min(len(seg_), N5 - i)
    if m > 0: mus5[i:i + m] += seg_[:m]
    return at5 + (b4 - a4)
for kind, a, b, a5, L, p, k in V.TL:
    if kind in ('v4', 'brt') and k:
        x = place(a, p, a5); x = place(p - k * V.B, p, x); place(p, b, x)
    elif kind == 'dc':
        x = place(p - 4 * V.B, p, a5); place(p - V.B, p, x)                  # the breakdown again, four bars and one more
    elif kind == 'map': place(a - k * V.B2, a, a5)                    # the four bars before the share part, again
    elif kind == 'su':
        x = place(V.P_DC - 4 * V.B, V.P_DC, a5); x = place(V.P_DC - V.B, V.P_DC, x); place(a, b, x)
    else: place(a, b, a5)
# the first 0.05 s of the music entry fade is inside section 0: fine

if os.environ.get('NEWTRACK'):                                       # a finished track, placed whole (no edits): its last big hit on the logo
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', os.environ['NEWTRACK'], '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-'], capture_output=True, check=True).stdout
    tr = np.frombuffer(raw, np.float32).reshape(-1, 2)
    if os.environ.get('CUT'):                                         # take whole bars out of the track (equal-power crossfade)
        c0, c1 = (int(float(v) * SR) for v in os.environ['CUT'].split(',')); xf = int(0.25 * SR); u = np.linspace(0, 1, xf)[:, None]
        tr = np.concatenate([tr[:c0], tr[c0:c0 + xf] * np.cos(u * np.pi / 2) + tr[c1:c1 + xf] * np.sin(u * np.pi / 2), tr[c1 + xf:]])
    off = int(float(os.environ.get('OFFSET', '0')) * SR)
    if off < 0: tr = tr[-off:]; off = 0
    mus5 = np.zeros((N5, 2), np.float32); n_ = min(len(tr), N5 - off); mus5[off:off + n_] = tr[:n_]
    mus5[off:off + int(2 * SR)] *= np.linspace(0, 1, int(2 * SR))[:, None]
    mus5 *= 0.5 / max(1e-6, np.percentile(np.abs(mus5), 99.5))
    # dynamics: suck the music out just before each big hit, lift it after, sit lower under the calm parts
    tt_ = np.arange(N5) / SR; env = np.ones(N5, np.float32)
    def bump(a, b, g, ramp=0.3):
        k_ = np.clip(np.minimum((tt_ - a) / ramp, (b - tt_) / ramp), 0, 1); env[:] *= 1 + (g - 1) * k_
    for hit in (V.G0, 103.84 - V.DC_CUT, 123.64 - V.DC_CUT, 141.46 - V.DC_CUT):
        bump(hit - 0.7, hit, 0.35, 0.25); bump(hit, hit + 5.0, 1.25, 0.15)
    for r in V.TL:
        if r[0] in ('dc', 'map'): bump(r[3], r[3] + r[4], 0.75, 0.6)
    mus5 *= env[:, None]
    ga_ = np.clip((tt_ - (V.G0 - 1.6)) / 1.6, 0, 1) ** 2                 # the dark opener keeps its eerie bed: the track comes in on the Plovane hit
    mus5 *= ga_[:, None]
elif os.environ.get('NEWMUSIC'):                                       # the composed score (compose_v6.py) instead of the edited track
    nm = np.load(os.path.join(HERE, 'music_v6.npy'))[:N5]; mus5 = np.pad(nm, ((0, N5 - len(nm)), (0, 0))) * 0.8
# ---------------------------------------------------------------- new sounds
ex = np.zeros((N5, 2), np.float32)
def put(x, at, gain, pan=0.0):
    i = int(at * SR); a_, b_ = max(0, i), min(N5, i + len(x))
    if b_ <= a_: return
    gg = np.array([np.sqrt((1 - pan) / 2), np.sqrt((1 + pan) / 2)], np.float32) * 1.414 * gain
    ex[a_:b_] += (x[a_ - i:b_ - i, None] * gg) if x.ndim == 1 else x[a_ - i:b_ - i] * gg
rng = np.random.default_rng(3); note = g['note']; T_ = g['T_']
# the dark-room opener (as v4)
ent = probe['ENTRY'] + F.V4_SHIFT
bed = g['eerie'](ent + 0.6); kk = np.ones(len(bed), np.float32); f0, f1 = int((ent - 1.2) * SR), int((ent + 0.6) * SR)
kk[f0:f1] = np.linspace(1, 0, f1 - f0) ** 2; kk[f1:] = 0; kk[:int(1.5 * SR)] *= np.linspace(0, 1, int(1.5 * SR)); put(bed * kk[:, None], 0, 0.30)
beat = 2 * 1.95076 / 4 / probe['R1']
for hb in ent - beat * np.arange(1, 13)[::-1]:
    if hb > 0.6: put(g['heart'](), hb, 0.26 * min(1, hb / 2))
for t_me, me, t_ai, ai, t_err in F.LOOP:
    for j in range(len(me)): put(g['key'](), t_me + 0.45 * j / max(1, len(me)), rng.uniform(0.12, 0.2), 0.3)
    put(g['enter'](), t_me + 0.5, 0.22, 0.3); put(g['blip'](note(5, 1), 0.06), t_ai, 0.08, 0.35)
for j in range(12): put(g['key'](), 1.0 + 0.04 * j, 0.1, 0.3)
for i, (t0, ln, msg) in enumerate(F.ERRS): put(g['pulse'](note(0, -1) * (1 + 0.04 * i), 0.5), t0, 0.16 + 0.02 * i, -0.3 + 0.12 * i)
put(g['error2'](), 8.1, 0.14, 0.3)
ts = 9.0; dt = 0.16
while ts < 10.6: put(g['tick'](2400 + 900 * (ts - 9) / 1.6, 0.03), ts, 0.07, 0.4); ts += dt; dt = max(0.035, dt * 0.86)
put(g['softhit'](1.2), 10.5, 0.22); put(g['lowboom'](), 11.6, 0.34)
put(g['swell'](1.2), ent - 1.0, 0.16); put(g['chime'](note(0, 1), 2.0, 0.6), 12.85, 0.1)
# Plovane boots: a big warm hit
B0 = V.G0
put(g['swell'](1.6), B0 - 1.6, 0.15); put(g['lowboom'](), B0, 0.3); put(g['softhit'](1.4), B0, 0.18); put(g['bloom'](3.5), B0, 0.12)
put(g['chime'](note(0, 1), 3.0, 0.6), B0 + 0.03, 0.08)
# the data center: fans and hum, the failure, the cause, the fix
dc = next((r for r in V.TL if r[0] == 'dc'), None)
if dc:
  d0, dL = dc[3], dc[4]
  t_ = T_(dL); hum = (np.sin(2 * np.pi * 50 * t_) * 0.3 + np.sin(2 * np.pi * 100 * t_) * 0.15 + g['lpf'](g['noise'](dL), 900) * 0.8).astype(np.float32)
  env = np.minimum(1, np.minimum(t_ / 0.4, (dL - t_) / 0.6)); put(hum * env, d0, 0.12)
  put(g['sweep'](1200, 300, 0.6, 0.4), d0 - 0.25, 0.14)
  put(g['pulse'](note(0, -1), 0.6), d0 + 2.2, 0.22, 0.3); put(g['pulse'](note(0, -1) * 1.05, 0.6), d0 + 2.9, 0.2, 0.4)
  put(g['error2'](), d0 + 3.6, 0.13, 0.4)
  put(g['softhit'](1.0), d0 + 4.6, 0.2); put(g['hum'](note(2, 0), 1.4), d0 + 4.6, 0.12)
  put(g['ding'](note(4, 1), note(7, 1)), d0 + 7.2, 0.2); put(g['chime'](note(0, 2), 1.6), d0 + 7.25, 0.08)
# the startups: a swell into the drop, the hit, screens lighting up on the sixteenths
pj = next(r for r in V.TL if r[0] in ('pj', 'su')); p0 = pj[3]; drop5 = p0 + 14.9   # the music opens up in the third room
put(g['swell'](2.0), drop5 - 2.0, 0.2); put(g['softhit'](), drop5, 0.36); put(g['bloom'](3.0), drop5, 0.14)
bar2 = 1.95076 / 0.98523; q2 = bar2 / 4 / 2
tt = p0 + 1.2
while tt < drop5 + 6.0:
    if rng.random() < (0.35 if tt < drop5 else 0.75): put(g['tick'](rng.uniform(2600, 4200), 0.03), tt, rng.uniform(0.03, 0.07), rng.uniform(-0.7, 0.7))
    tt += q2 if tt >= drop5 else q2 * 2
put(g['ping'](note(7, 1)), drop5 + 5.0, 0.1)

base = mus5 + fx5; base /= max(1.0, np.abs(base).max()) / 0.9      # as loud as the v3 mix was before the opener went on
mix = base + ex
mix[-int(0.9 * SR):] *= np.linspace(1, 0, int(0.9 * SR))[:, None]
tmp = os.path.join(HERE, '_mix_v5_raw.wav')
with wave.open(tmp, 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(mix / max(1, np.abs(mix).max()), -1, 1) * 32767).astype('<i2').tobytes())
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', tmp, '-af', 'loudnorm=I=-14:TP=-1.0', '-ar', str(SR), os.path.join(HERE, 'mix_v5.wav')], check=True)
os.remove(tmp)
for f_ in ('_stem_music_v3.npy', '_stem_fx.npy'): os.remove(os.path.join(HERE, f_))
print('wrote mix_v5.wav', round(len(mix) / SR, 2), 's')
