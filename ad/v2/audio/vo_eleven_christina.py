"""AI narrator (ElevenLabs read): cut each line out and place each on its scene; duck the music under them.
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
PLAN = [(2.0, [(1, 0, 3.1)]), (6.0, [(1, 3.5, 6.6)]), (9.0, [(1, 7.1, 10.9)]), (14.1, [(1, 11.8, 12.8)]), (16.2, [(1, 13.3, 16.6)]), (20.3, [(1, 17.2, 19.3)]), (25.6, [(1, 19.6, 23.3)]), (29.0, [(1, 23.8, 27.3)]), (32.0, [(1, 27.5, 30.0)]), (35.0, [(1, 30.5, 33.7)]), (39.71, [(1, 34.3, 36.2)]), (42.31, [(1, 36.6, 40.3)]), (46.11, [(1, 40.8, 47.6)]), (53.91, [(1, 48.1, 51.6)]), (58.21, [(1, 52.1, 56.6)]), (67.1, [(1, 57.2, 60.1)]), (70.65, [(1, 60.6, 64.5)]), (75.18, [(1, 65.0, 67.3)]), (77.95, [(1, 67.7, 70.0)]), (81.09, [(1, 70.4, 71.3)]), (82.48, [(1, 71.38, 72.4)]), (84.01, [(1, 72.52, 73.3)]), (85.45, [(1, 73.4, 73.9)]), (87.51, [(1, 74.4, 76.9)]), (92.81, [(1, 77.3, 78.7)]), (95.51, [(1, 79.3, 83.8)]), (99.91, [(1, 83.9, 86.7)]), (106.11, [(1, 87.1, 90.9)]), (108.0, [(1, 91.4, 93.9)]), (117.81, [(1, 94.4, 100.3)]), (123.71, [(1, 100.9, 101.6)]), (125.91, [(1, 102.2, 108.5)]), (135.91, [(1, 108.9, 112.8)]), (143.00, [(1, 112.9, 115.8)]), (93.0, [(2, 0.0, 4.6)]), (98.0, [(2, 5.28, 10.3)]), (103.6, [(2, 11.06, 15.4)]), (108.0, [(2, 16.04, 19.8)]), (113.3, [(2, 20.36, 23.1)]), (118.0, [(2, 23.45, 31.6)]), (127.0, [(2, 32.26, 38.7)]), (136.0, [(2, 39.26, 43.5)]),
        (31.6, [(3, 0.0, 5.3)]), (93.0, [(3, 5.6, 9.9)]), (98.0, [(3, 10.24, 15.7)]), (103.6, [(3, 16.12, 20.7)]), (143.0, [(3, 21.06, 21.7)]), (999.0, [(3, 21.88, 23.6)]),   # the new takes
        (143.97, [(4, 0.0, 2.27)])]   # the tagline: Code with AI, confidently.
PLAN.sort(key=lambda q: q[0])

with wave.open(os.path.join(HERE, 'mix_v5.wav')) as w:
    mix = np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(np.float32).reshape(-1, 2) / 32768
vo = np.zeros(len(mix), np.float32); end = 0.0; CUTS = []
SKIP = {23.8, 27.5, 30.5, 77.3, 79.3, 83.9, 87.1, 91.4, 94.4, 100.9, 102.2, 108.9}                                             # the agents lines: that part is cut
for t0, takes in PLAN:
    if takes[0][0] == 1 and takes[0][1] in SKIP: continue
    if (takes[0][0], takes[0][1]) in {(2, 0.0), (2, 5.28), (2, 11.06), (1, 112.9), (3, 21.88)}: continue   # replaced by the new takes (kept above for the cut points)
    parts = []
    for tk in takes:
        x = SRC[tk[0]][0]
        if True:                                                          # whole line as read, cut at the quietest point between lines
            x = SRC[tk[0]][0]; Wd = SRC[tk[0]][1]; starts = sorted(q[1][0][1] for q in PLAN if q[1][0][0] == tk[0])
            def cut(t_next):
                prev = [w for w in Wd if w[0] < t_next - 0.05]; lo = (prev[-1][1] if prev else 0.0) - 0.05; hi = t_next + 0.15
                if hi <= lo + 0.03: return t_next - 0.1
                a_, b_ = int(lo * SR), int(hi * SR); h_ = int(0.02 * SR)
                en = np.array([10 * np.log10(np.mean(x[i:i + h_] ** 2) + 1e-12) for i in range(a_, max(a_ + 1, b_ - h_), h_ // 2)])
                quiet = en < min(-50, en.min() + 6); best, run, bi = 0, 0, int(np.argmin(en))
                for j, qv in enumerate(quiet):                                 # middle of the longest silence
                    run = run + 1 if qv else 0
                    if run > best: best, bi = run, j - run // 2
                t_c = (a_ + bi * (h_ // 2) + h_ // 2) / SR; CUTS.append((t_c, float(en[bi]))); return t_c
            i0 = starts.index(tk[1]); a_t = 0.0 if i0 == 0 else cut(tk[1]); b_t = cut(starts[i0 + 1]) if i0 + 1 < len(starts) else len(x) / SR
            c = x[int(a_t * SR):int(b_t * SR)].copy(); f = int(0.015 * SR); c[:f] *= np.linspace(0, 1, f); c[-f:] *= np.linspace(1, 0, f)
            c /= max(1e-6, np.sqrt(np.mean(c ** 2))) / 0.08; parts += [c, np.zeros(int(0.1 * SR), np.float32)]; continue
        ws = span(*tk); runs = [[max(0.0, ws[0][0] - 0.1), ws[0][1]]]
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
    if False:                                                          # never speed the voice up: the picture makes room                                                      # running late: speak this one a touch faster (pitch kept)
        tempo = min(1.12, 1 + lag / (len(clip) / SR))
        clip = np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-f', 'f32le', '-ar', str(SR), '-ac', '1', '-i', '-', '-af', f'atempo={tempo:.3f}',
                                             '-f', 'f32le', '-'], input=clip.astype(np.float32).tobytes(), capture_output=True, check=True).stdout, np.float32).copy()
    t0 = max(t0, end + 0.15); i = int(t0 * SR); m = min(len(clip), len(vo) - i)
    vo[i:i + m] += clip[:m]; end = t0 + len(clip) / SR; print(f'{t0:6.2f}-{end:6.2f}')
vo = np.tanh(vo * 2.2) / 2.2
print('loudest cut point', round(max(c[1] for c in CUTS), 1), 'dB (silence is below -50)')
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
np.save(os.path.join(HERE, '_vo_stem.npy'), vo)
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', tmp, '-af', 'loudnorm=I=-14:TP=-1.0', '-ar', str(SR), os.path.join(HERE, 'mix_vo.wav')], check=True)
os.remove(tmp); print('wrote mix_vo.wav')
