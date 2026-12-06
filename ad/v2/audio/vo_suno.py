"""AI narrator (one generated read): cut each line out and place each on its scene; duck the music under them.
Takes are chosen by hand from a word-timestamped transcript (rec.json, faster-whisper).
usage: python vo_edit.py <recording> <rec.json>   -> mix_vo.wav
"""
import json, os, subprocess, sys, wave
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); SR = 48000
SRC = {}
for k, (rec, tj) in enumerate(zip(sys.argv[1::2], sys.argv[2::2]), 1):            # recording 1, recording 2 ...
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', rec, '-af', 'highpass=f=80,acompressor=threshold=-22dB:ratio=3:attack=5:release=90',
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
PLAN = [(2.0, [(1, 0, 3.1)]), (6.0, [(1, 4.3, 6.7)]), (9.0, [(1, 8.4, 12.4)]), (14.1, [(1, 14.4, 15.4)]), (16.2, [(1, 17.2, 20.3)]), (20.3, [(1, 21.7, 23.8)]), (24.3, [(1, 25.4, 29.4)]), (29.0, [(1, 31.8, 34.9)]), (32.0, [(1, 36.5, 39.3)]), (35.0, [(1, 39.9, 43.2)]), (37.8, [(1, 44.9, 46.8)]), (40.4, [(1, 48.7, 52.8)]), (44.2, [(1, 53.8, 63.4)]), (52.0, [(1, 64.8, 69.9)]), (56.3, [(1, 71.9, 77.8)]), (65.5, [(1, 80.7, 84.2)]), (70.0, [(1, 88.1, 91.4)]), (74.5, [(1, 93.1, 95.5)]), (77.0, [(1, 98.5, 99.5)]), (80.0, [(1, 103.4, 107.8)]), (85.6, [(1, 109.7, 113.1)]), (90.9, [(1, 115.6, 116.7)]), (93.6, [(1, 118.8, 125.0)]), (98.0, [(1, 127.8, 130.5)]), (104.2, [(1, 131.6, 137.1)]), (109.6, [(1, 139.3, 141.9)]), (115.9, [(1, 144.0, 149.4)]), (121.8, [(1, 153.2, 153.9)]), (124.0, [(1, 156.8, 165.7)]), (134.0, [(1, 169.0, 170.4)]), (141.6, [(1, 186.7, 187.5)])]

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
