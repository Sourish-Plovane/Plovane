"""Cut the best takes out of the founder's voice recording and place each on its scene; duck the music under them.
Takes are chosen by hand from a word-timestamped transcript (rec.json, faster-whisper).
usage: python vo_edit.py <recording> <rec.json>   -> mix_vo.wav
"""
import json, os, subprocess, sys, wave
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); SR = 48000
SRC = {}
for k, (rec, tj) in enumerate(zip(sys.argv[1::2], sys.argv[2::2]), 1):            # recording 1, recording 2 ...
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', rec, '-af', 'highpass=f=80,afftdn=nf=-25,acompressor=threshold=-22dB:ratio=3:attack=5:release=90',
                          '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'], capture_output=True, check=True).stdout
    SRC[k] = (np.frombuffer(raw, np.float32), [w for s_ in json.load(open(tj)) for w in s_['w']])
def span(src, a, b, first=None, last=None, nth=0):
    """the take inside [a, b] of a recording; optionally from the nth word `first` to the word `last` after it"""
    ws = [w for w in SRC[src][1] if w[0] >= a - 0.05 and w[1] <= b + 0.05]
    if first:
        idx = [i for i, w in enumerate(ws) if w[2].strip(' ,.').lower() == first][nth]; ws = ws[idx:]
    if last:
        j = next(i for i, w in enumerate(ws) if w[2].strip(' ,.').lower() == last); ws = ws[:j + 1]
    return ws
# (film time, [takes as (a, b, first, last, nth)])
PLAN = [(2.0, [(1, 10.8, 14.28)]), (6.0, [(2, 11.6, 14.9)]), (9.0, [(1, 15.56, 21.38, 'a', None, 0), (1, 22.14, 23.06)]),
        (14.1, [(1, 24.42, 25.38)]), (16.2, [(2, 29.42, 33.16)]), (20.3, [(2, 33.84, 35.94)]), (24.3, [(2, 42.54, 46.70)]),
        (29.0, [(2, 55.06, 58.74)]), (32.0, [(1, 56.92, 59.70)]), (35.0, [(2, 75.89, 79.15)]), (37.8, [(2, 83.35, 85.93)]),
        (40.4, [(2, 87.33, 94.21)]), (44.2, [(2, 95.53, 103.65)]), (52.0, [(2, 125.96, 131.88)]), (56.3, [(2, 133.40, 135.30), (2, 136.66, 139.68)]),
        (65.5, [(1, 112.73, 116.71)]), (70.0, [(2, 171.42, 177.3)]), (74.5, [(1, 133.28, 136.10)]), (77.0, [(2, 190.5, 192.8)]),
        (80.0, [(2, 194.0, 198.7)]), (85.6, [(1, 164.95, 166.95)]), (90.9, [(1, 167.73, 169.17)]), (93.6, [(1, 186.55, 190.27), (1, 190.79, 192.87)]),
        (98.0, [(1, 194.25, 197.25, 'your', None, 1), (1, 197.89, 199.53)]), (104.2, [(2, 237.1, 241.4)]), (109.6, [(1, 215.52, 217.36)]),
        (115.9, [(1, 226.46, 228.72), (1, 229.06, 233.06)]), (121.8, [(2, 262.0, 262.95)]), (124.0, [(1, 238.30, 245.08)]),
        (134.0, [(2, 282.2, 285.3), (2, 287.3, 289.2)]), (141.6, [(2, 290.3, 292.5)])]

with wave.open(os.path.join(HERE, 'mix_v5.wav')) as w:
    mix = np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(np.float32).reshape(-1, 2) / 32768
vo = np.zeros(len(mix), np.float32); end = 0.0
for t0, takes in PLAN:
    parts = []
    for tk in takes:
        x = SRC[tk[0]][0]; ws = span(*tk); runs = [[max(0.0, ws[0][0] - 0.1), ws[0][1]]]
        for w0, w1, _ in ws[1:]:                                          # long pauses inside a take shrink to 0.22 s
            if w0 - runs[-1][1] > 0.32: runs.append([w0 - 0.08, w1])
            else: runs[-1][1] = w1
        runs[-1][1] += 0.15; f = int(0.025 * SR); seg_ = []
        for a, b in runs:
            c_ = x[int(a * SR):int(b * SR)].copy(); c_[:f] *= np.linspace(0, 1, f); c_[-f:] *= np.linspace(1, 0, f)
            seg_ += [c_, np.zeros(int(0.22 * SR), np.float32)]
        c = np.concatenate(seg_[:-1])
        c /= max(1e-6, np.sqrt(np.mean(c ** 2))) / 0.08                 # each take to the same loudness
        parts += [c, np.zeros(int(0.15 * SR), np.float32)]
    clip = np.concatenate(parts[:-1]); lag = end + 0.15 - t0
    if lag > 0.5:                                                      # running late: speak this one a touch faster (pitch kept)
        tempo = min(1.12, 1 + lag / (len(clip) / SR))
        clip = np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-f', 'f32le', '-ar', str(SR), '-ac', '1', '-i', '-', '-af', f'atempo={tempo:.3f}',
                                             '-f', 'f32le', '-'], input=clip.astype(np.float32).tobytes(), capture_output=True, check=True).stdout, np.float32).copy()
    t0 = max(t0, end + 0.15); i = int(t0 * SR); m = min(len(clip), len(vo) - i)
    vo[i:i + m] += clip[:m]; end = t0 + len(clip) / SR; print(f'{t0:6.2f}-{end:6.2f}')
vo = np.tanh(vo * 2.2) / 2.2
env = np.convolve(np.abs(vo), np.ones(int(0.25 * SR)) / int(0.25 * SR), 'same'); env = np.minimum(1, env / 0.01)
env = np.convolve(env, np.ones(int(0.5 * SR)) / int(0.5 * SR), 'same')
bed = mix * (1 - 0.68 * env)[:, None]                                 # about -10 dB under speech, back up in the gaps
on = env > 0.8
r_v = np.sqrt(np.mean(vo[on] ** 2)); r_m = np.sqrt(np.mean(bed[on] ** 2))
vo *= (r_m * 10 ** (9 / 20)) / max(1e-6, r_v)                         # voice 9 dB above the music
print('voice/music under speech', round(20 * np.log10(np.sqrt(np.mean(vo[on] ** 2)) / r_m), 1), 'dB')
out = bed + vo[:, None]
out /= max(1.0, np.abs(out).max() / 0.98)
tmp = os.path.join(HERE, '_vo_raw.wav')
with wave.open(tmp, 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(out, -1, 1) * 32767).astype('<i2').tobytes())
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', tmp, '-af', 'loudnorm=I=-14:TP=-1.0', '-ar', str(SR), os.path.join(HERE, 'mix_vo.wav')], check=True)
os.remove(tmp); print('wrote mix_vo.wav')
