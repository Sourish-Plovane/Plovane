"""Sound mix for the Plovane Atlas ad (86.5 s): cinematic music bed (beat-matched to the cuts) + sound effects, placed on the picture's events.
python mix.py [vo.wav]  ->  audio/mix.wav (48 kHz stereo, -14 LUFS). With a voiceover file, the music ducks under it.
Every time below is seconds from the film's first frame (see ad/film.py: the opener, then B = story beats from T0 = 9.5).
"""
import os, subprocess, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); SRC = os.path.join(HERE, 'src')
SR = 48000; DUR = 86.5; N = int(DUR * SR)


def load(name):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', os.path.join(SRC, name), '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-'],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def norm(x):
    """Peak-RMS normalise a one-shot so every gain below means the same thing (0 dB = a firm, clear hit)."""
    w = int(0.05 * SR); e = np.sqrt(np.convolve((x ** 2).mean(1), np.ones(w) / w, 'same'))
    return x / max(e.max(), 1e-6) * 0.25


def peak_time(x):
    w = int(0.03 * SR); e = np.convolve((x ** 2).mean(1), np.ones(w) / w, 'same'); return int(np.argmax(e))


_cache = {}
def sfx(name):
    if name not in _cache: _cache[name] = norm(load(name))
    return _cache[name]


bus = np.zeros((N, 2), np.float32)


def place(name, t, db=0.0, cut=None, peak=False, fade=0.02, pan=0.0):
    """Put a sound at time t (its start, or with peak=True its loudest moment). cut=(start, length) in the file."""
    x = sfx(name)
    if cut: x = x[int(cut[0] * SR):int((cut[0] + cut[1]) * SR)].copy()
    f = min(int(fade * SR), len(x) // 2)
    if f > 0: x[:f] *= np.linspace(0, 1, f)[:, None]; x[-f:] *= np.linspace(1, 0, f)[:, None]
    if pan: x = x * np.array([1 - max(0, pan), 1 + min(0, pan)], np.float32)
    s = int(t * SR) - (peak_time(x) if peak else 0)
    a, b = max(0, s), min(N, s + len(x))
    if b > a: bus[a:b] += x[a - s:b - s] * 10 ** (db / 20)


# ---------------------------------------------------------------- opener: chaos on white (0 - 8.3)
place('typing.mp3', 0.30, -14, fade=0.4)
for i, t in enumerate([0.5, 0.9, 1.3, 1.7, 2.0, 2.3, 2.6, 2.9]):            # code windows pile up
    place(('pop_bubble.mp3', 'pop_bubble4.mp3', 'pop_clean.mp3')[i % 3], t, -15 - (i % 2) * 2, pan=(-0.4, 0.4)[i % 2])
for i, t in enumerate([3.6, 3.85, 4.1, 4.3, 4.5, 4.7]):                    # error toasts
    place('glitch_short.mp3', t, -20 - i % 2, cut=(0.30, 0.22), pan=(0.3, -0.3)[i % 2])
place('glitch_hd.mp3', 6.48, -9, cut=(0.15, 1.0), fade=0.05)                # "Until it breaks."
place('whoosh_reverse_cine.mp3', 8.25, -6, peak=True, fade=0.1)             # everything is sucked into a point
place('whoosh_reverse_low.mp3', 8.25, -12, peak=True, fade=0.1)
place('boom_03.mp3', 8.33, -4)                                              # gold flare: "Meet Plovane."
place('shimmer_coin.mp3', 8.30, -8)
place('shimmer_synth.mp3', 8.35, -14, fade=0.3)

# ---------------------------------------------------------------- the board draws itself
place('whoosh_luxury_air.mp3', 9.6, -12)
for i in range(9):                                                          # arrows growing
    place('tick.mp3', 10.9 + i * 0.42, -24 + (i % 3), cut=(1.40, 0.25), pan=((i % 5) - 2) * 0.15)
place('ding_long.mp3', 16.6, -15, fade=0.3)                                  # "Atlas drew it."
place('guitar_swell.mp3', 18.7, -16, peak=True, fade=0.4)                    # into "For the first time…"

# ---------------------------------------------------------------- lift, dive, file, steps
for i in range(5): place('pop_clean.mp3', 23.1 + 0.12 * i, -22, pan=((i % 5) - 2) * 0.2)   # blocks lift
place('whoosh_luxury_air.mp3', 25.6, -7)                                    # dive into Inference
place('swoosh_slow.mp3', 26.4, -16, peak=True)
place('swoosh_thin.mp3', 31.3, -14, peak=True)                              # push into the steps
for i in range(4): place('pop_bubble4.mp3', 32.75 + 0.12 * i, -17, pan=(-0.3, 0.3)[i % 2])  # step cards lift out
place('whoosh_backwards.mp3', 36.9, -8, peak=True)                          # back out to the board
place('swoosh_slow.mp3', 37.4, -18, peak=True)

# ---------------------------------------------------------------- logic, globe
for i in range(4): place('tick.mp3', 38.6 + i * 0.25, -22, cut=(1.40, 0.25))   # logic being written
place('pop_clean.mp3', 43.2, -16)                                           # "Ready-made by default."
place('swoosh_slow.mp3', 44.6, -10, peak=True)                              # the board backs away over the Earth
for i in range(10): place('tick.mp3', 46.4 + i * 0.55, -30, cut=(1.40, 0.25), pan=((i % 5) - 2) * 0.2)  # data along arcs
place('swoosh_fast.mp3', 54.4, -12, peak=True)                              # back to the board

# ---------------------------------------------------------------- the pieces snap in, the numbers
place('pop_bubble.mp3', 57.1, -9); place('pop_clean.mp3', 57.1, -16)         # windowed / chunked
place('pop_bubble.mp3', 57.6, -9); place('pop_clean.mp3', 57.6, -16)         # backoff
for j in range(3): place('pop_bubble4.mp3', 58.45 + 0.35 * j, -14)           # 2,097 / 244 / 3
place('ding_short.mp3', 59.25, -10)

# ---------------------------------------------------------------- montage: one board, every point of view
place('swoosh_fast.mp3', 62.0, -10, peak=True)
for i, t in enumerate([62.5, 63.5, 64.5, 65.5]):
    place('swoosh_thin.mp3', t, -11, peak=True, pan=(-0.25, 0.25)[i % 2])
    place('glitch_long.mp3', t, -18, cut=(1.00 + 0.6 * i, 0.30))
place('whoosh_luxury_air.mp3', 69.1, -7)                                     # dive into config.py
for t, l in [(71.0, 0.10), (71.2, 0.10), (71.4, 0.12), (71.8, 0.55)]:        # the red key flash
    place('alarm_buzzer.mp3', t, -12, cut=(0.38, l), fade=0.008)
place('boom_05.mp3', 73.1, -9)                                               # "It stops what you'd regret."
place('whoosh_backwards.mp3', 75.9, -8, peak=True)

# ---------------------------------------------------------------- swirl into light -> gold logo -> end card
place('whoosh_reverse_low.mp3', 79.1, -9, peak=True, fade=0.2)               # swirl down into a point of light
place('bass_swell.mp3', 82.0, -16, cut=(9.0, 5.0), fade=1.2)                   # a low bed under the end card
place('shimmer_synth.mp3', 79.3, -10, fade=0.2)                              # light warms to gold
place('shimmer_coin.mp3', 80.2, -8)
place('boom_03.mp3', 80.45, -8)                                              # the logo sets
place('pop_clean.mp3', 82.6, -18)                                            # "Join the waitlist" appears
place('click.mp3', 83.3, -12)

# ---------------------------------------------------------------- music bed
# "Hybrid Cinematic" (Alex Productions), 117.45 BPM, sped up 2.2 % to exactly 120 BPM so its beats sit on the cut grid.
# Three beat-aligned pieces of the track:  intro -> build -> climax   |   the second drop on the montage   |   the final
# hit on the gold logo, ringing out under the end card.
TEMPO = 120 / 117.4538
raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', os.path.join(SRC, 'music_hybrid_cinematic.mp3'), '-af', f'atempo={TEMPO:.6f}',
                      '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-'], capture_output=True, check=True).stdout
trk = np.frombuffer(raw, np.float32).reshape(-1, 2)
def src(orig): return orig / TEMPO                                          # original track seconds -> sped-up seconds
PIECES = [  # (film start, film end, track second (original) that plays at `anchor`, anchor film time, crossfade in)
    (8.30, 62.50, 0.604, 8.50, 0.03),       # first beat of the track on 8.5 (just after the gold flare)
    (62.50, 76.50, 121.20, 62.50, 0.06),    # the peak section hits on the first montage wipe
    (76.50, DUR, 167.30, 80.50, 0.50),      # the track's final hit lands as the logo sets, then rings out
]
mus = np.zeros((N, 2), np.float32)
for k, (f0, f1, orig, anc, xf) in enumerate(PIECES):
    s0 = src(orig) - (anc - f0)                                             # track (sped-up) second at film f0
    a, b = int((f0 - xf / 2) * SR), int((f1 + (PIECES[k + 1][4] / 2 if k + 1 < len(PIECES) else 0)) * SR)
    b = min(b, N); seg_ = trk[int((s0 - xf / 2) * SR):][:b - a].copy()
    if len(seg_) < b - a: seg_ = np.pad(seg_, ((0, b - a - len(seg_)), (0, 0)))
    w = np.ones(b - a, np.float32); fi = int(xf * SR)
    if fi: w[:fi] = np.sin(np.linspace(0, np.pi / 2, fi)) ** 2
    if k + 1 < len(PIECES):
        fo = int(PIECES[k + 1][4] * SR); w[-fo:] *= np.cos(np.linspace(0, np.pi / 2, fo)) ** 2
    mus[a:b] += seg_ * w[:, None]
env = np.interp(np.arange(N) / SR, [0, 8.30, 8.40, 86.5], [0.0, 0.0, 1.0, 1.0])
dr = load('tension_drones.mp3')[:int(8.4 * SR)]
dr = dr * np.interp(np.arange(len(dr)) / SR, [0, 1.0, 5.0, 7.5, 7.7], [0, 0.6, 1.0, 1.0, 0])[:, None]
vo = None
if len(sys.argv) > 1:                                                       # duck the music under the voice
    vo = load(sys.argv[1])[:N]; vo = np.pad(vo, ((0, N - len(vo)), (0, 0)))
    w = int(0.25 * SR); act = np.convolve(np.abs(vo).mean(1), np.ones(w) / w, 'same') > 0.01
    act = np.convolve(act.astype(np.float32), np.ones(int(0.3 * SR)) / int(0.3 * SR), 'same')
    env = env * (1 - 0.6 * np.clip(act, 0, 1))
music = mus * (env[:, None] * 0.50)
music[:len(dr)] += dr * 0.9

mix = music + bus + (vo if vo is not None else 0)
tmp = os.path.join(HERE, 'mix_raw.wav'); out = os.path.join(HERE, 'mix.wav')
mix = np.clip(mix, -1, 1).astype(np.float32)
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-i', '-', tmp], input=mix.tobytes(), check=True)
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', tmp, '-af', 'loudnorm=I=-14:TP=-1.0:LRA=11', '-ar', str(SR), out], check=True)
os.remove(tmp); print('wrote', out)
