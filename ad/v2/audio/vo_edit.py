"""Cut the best takes out of the founder's voice recording and place each on its scene; duck the music under them.
Takes are chosen by hand from a word-timestamped transcript (rec.json, faster-whisper).
usage: python vo_edit.py <recording> <rec.json>   -> mix_vo.wav
"""
import json, os, subprocess, sys, wave
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); SR = 48000
rec, tj = sys.argv[1], sys.argv[2]
raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', rec, '-af', 'highpass=f=80,afftdn=nf=-25,acompressor=threshold=-22dB:ratio=3:attack=5:release=90',
                      '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'], capture_output=True, check=True).stdout
x = np.frombuffer(raw, np.float32)
W = [w for s in json.load(open(tj)) for w in s['w']]                  # (start, end, word)
def words(a, b): return [w for w in W if w[0] >= a - 0.05 and w[1] <= b + 0.05]
def span(a, b, first=None, last=None, nth=0):
    """the take inside [a, b]; optionally from the nth occurrence of word `first` to word `last` after it"""
    ws = words(a, b)
    if first:
        idx = [i for i, w in enumerate(ws) if w[2].strip(' ,.').lower() == first][nth]; ws = ws[idx:]
    if last:
        j = next(i for i, w in enumerate(ws) if w[2].strip(' ,.').lower() == last); ws = ws[:j + 1]
    return ws
# (film time, [takes as (a, b, first, last, nth)])
PLAN = [(2.0, [(10.8, 14.28)]), (6.0, [(15.56, 21.38, None, 'again', 0)]), (9.0, [(15.56, 21.38, 'a', None, 0), (22.14, 23.06)]),
        (14.1, [(24.42, 25.38)]), (16.2, [(27.02, 30.96)]), (20.3, [(32.34, 34.6)]), (24.3, [(43.28, 47.06)]),
        (29.0, [(48.36, 55.88, None, 'code', 0)]), (32.0, [(56.92, 59.70)]), (35.0, [(60.68, 64.10, 'a', None, 1), (64.86, 66.88)]),
        (37.8, [(68.32, 72.84)]), (40.4, [(74.12, 81.76, 'and', None, 1)]), (44.2, [(83.26, 90.56)]), (52.0, [(91.52, 97.44)]),
        (56.3, [(99.02, 101.16), (102.66, 105.78)]), (65.5, [(112.73, 116.71)]), (70.0, [(126.52, 131.20)]), (74.5, [(133.28, 136.10)]),
        (77.0, [(142.34, 145.14)]), (80.0, [(155.25, 159.47)]), (85.6, [(164.95, 166.95)]), (90.9, [(167.73, 169.17)]),
        (93.6, [(186.55, 190.27), (190.79, 192.87)]), (98.0, [(194.25, 197.25, 'your', None, 1), (197.89, 199.53)]),
        (104.2, [(210.50, 214.24)]), (109.6, [(215.52, 217.36)]), (115.9, [(226.46, 228.72), (229.06, 233.06)]),
        (121.8, [(234.26, 237.40, None, 'lost', 0)]), (124.0, [(238.30, 245.08)]), (134.0, [(250.76, 256.82)]), (141.6, [(258.34, 260.10)])]

with wave.open(os.path.join(HERE, 'mix_v5.wav')) as w:
    mix = np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(np.float32).reshape(-1, 2) / 32768
vo = np.zeros(len(mix), np.float32); end = 0.0
for t0, takes in PLAN:
    parts = []
    for tk in takes:
        ws = span(*tk); runs = [[ws[0][0] - 0.1, ws[0][1]]]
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
vo = np.tanh(vo * 2.2) / 2.2 * 1.6
env = np.convolve(np.abs(vo), np.ones(int(0.25 * SR)) / int(0.25 * SR), 'same'); env = np.minimum(1, env / 0.02)
env = np.convolve(env, np.ones(int(0.4 * SR)) / int(0.4 * SR), 'same')
out = mix * (1 - 0.6 * env)[:, None] + vo[:, None] * 0.9
out /= max(1.0, np.abs(out).max() / 0.98)
tmp = os.path.join(HERE, '_vo_raw.wav')
with wave.open(tmp, 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(out, -1, 1) * 32767).astype('<i2').tobytes())
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', tmp, '-af', 'loudnorm=I=-14:TP=-1.0', '-ar', str(SR), os.path.join(HERE, 'mix_vo.wav')], check=True)
os.remove(tmp); print('wrote mix_vo.wav')
