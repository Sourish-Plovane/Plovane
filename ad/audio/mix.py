"""Sound mix for the Plovane Atlas ad: one music track (the edit is cut to it) + sound effects on the picture's events.
python mix.py [vo.wav]  ->  audio/mix.wav (48 kHz stereo, -14 LUFS). Uses audio/vo.wav (from voice.py) if present; the music ducks under it.
Every time is seconds from the film's first frame, read from ../timeline.py (shared with film.py).
"""
import os, subprocess, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); SRC = os.path.join(HERE, 'src')
sys.path.insert(0, os.path.dirname(HERE))
from timeline import B, BEAT, VIEW_STEP, MUSIC_FILE, MUSIC_IN, OUTRO_HIT, O_LOGO  # the same timeline as the picture
SR = 48000; DUR = B['fin']; N = int(DUR * SR)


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
    place('tick.mp3', t, -22 - i % 2, cut=(1.40, 0.25), pan=(0.3, -0.3)[i % 2])
place('boom_05.mp3', 6.50, -16)                                             # "Until it breaks." (a low thud, no glitch)
# (no alarm before the logo: the music simply drops on it)
place('whoosh_reverse_cine.mp3', 8.25, -6, peak=True, fade=0.1)             # everything is sucked into a point
place('whoosh_reverse_low.mp3', 8.25, -12, peak=True, fade=0.1)
place('boom_03.mp3', 8.33, -4)                                              # gold flare: "Meet Plovane."
place('shimmer_coin.mp3', 8.30, -8)
place('shimmer_synth.mp3', 8.35, -14, fade=0.3)

# ---------------------------------------------------------------- the board draws itself
place('whoosh_luxury_air.mp3', B['recede'] + 0.1, -14)
for i in range(9):                                                          # arrows growing
    place('tick.mp3', B['build'] + 0.4 + i * 0.42, -24 + (i % 3), cut=(1.40, 0.25), pan=((i % 5) - 2) * 0.15)
place('swoosh_thin.mp3', B['hold'] - 0.3, -15, peak=True)                   # the diagram pops off the board
for i in range(6): place('tick.mp3', B['hold'] + 0.2 + i * BEAT, -27, cut=(1.40, 0.25), pan=((i % 3) - 1) * 0.3)   # current runs
place('ding_long.mp3', B['drew'] + 0.35, -18, fade=0.3)                       # "Atlas drew it."

# ---------------------------------------------------------------- lift, dive, file, steps
for i in range(5): place('pop_clean.mp3', B['lift'] + 0.15 + 0.16 * i, -22, pan=((i % 5) - 2) * 0.2)   # blocks lift
place('swoosh_thin.mp3', B['lift'] + 1.75, -20, peak=True)                   # ...and settle back, together
place('whoosh_luxury_air.mp3', B['dive1'] + 0.1, -9)                         # dive into Inference
place('swoosh_slow.mp3', B['dive1'] + 0.9, -18, peak=True)
place('swoosh_thin.mp3', B['push'] + 0.4, -15, peak=True)                    # push into the steps
for i in range(4): place('pop_clean.mp3', B['steps'] + 0.05 + BEAT * i, -19, pan=(-0.3, 0.3)[i % 2])  # each step card lights up
place('whoosh_backwards.mp3', B['out'] + 0.4, -9, peak=True)                 # back out to the board, into the music's stop
place('swoosh_slow.mp3', B['out'] + 0.9, -19, peak=True)

# ---------------------------------------------------------------- logic, ready-made, the Earth
for i in range(4): place('tick.mp3', B['logic'] + 0.75 + i * 0.22, -22, cut=(1.40, 0.25))   # the rule being typed
place('tick.mp3', B['logic'] + 1.5, -22, cut=(1.40, 0.25))                   # Model API turns red
place('pop_clean.mp3', B['ready'] + 0.2, -18)                                # "Ready-made by default."
place('swoosh_slow.mp3', B['globe'] - 1.4, -11, peak=True)                   # the board backs away over the Earth
for i in range(7): place('tick.mp3', B['globe'] + 0.4 + i * 0.5, -31, cut=(1.40, 0.25), pan=((i % 5) - 2) * 0.2)
place('swoosh_fast.mp3', B['back'] + 0.9, -12, peak=True)                    # back to the board, into the drop

# ---------------------------------------------------------------- the pieces snap in, the numbers
for j, tl in enumerate([53.66, 54.06, 54.45]):                               # blocks fly in and click together
    place('swoosh_thin.mp3', tl - 0.1, -19, peak=True, pan=(-0.4, 0.4, -0.2)[j])
    place('click.mp3', tl, -10); place('pop_clean.mp3', tl, -18)
place('shimmer_synth.mp3', B['snap'] + 2.4, -17, fade=0.2)                     # Claude passes over the template
for j in range(4): place('tick.mp3', B['snap'] + 2.7 + 0.28 * j, -22, cut=(1.40, 0.25))
place('boom_05.mp3', B['snap'] + 4.35, -14)                                    # "Only 200 tokens."

# ---------------------------------------------------------------- montage: one board, every point of view
place('swoosh_fast.mp3', B['ovl'] + 0.5, -11, peak=True)
for i in range(4):
    t = B['views'] + VIEW_STEP * i
    place('swoosh_thin.mp3', t, -12, peak=True, pan=(-0.25, 0.25)[i % 2])
place('whoosh_luxury_air.mp3', B['dive2'] + 0.1, -9)                         # dive into config.py
place('alarm_clock_ring.mp3', B['flash'], -21, cut=(0.012, 0.30), fade=0.03)  # the key lights red: one discreet blip
place('boom_05.mp3', B['regret'] + 0.3, -10)                                 # "It stops what you'd regret."
place('whoosh_backwards.mp3', B['pull'] + 0.4, -9, peak=True)

# ---------------------------------------------------------------- swirl into light -> gold logo -> end card
m = lambda f: B['morph'] + f * (B['logo'] + 0.4 - B['morph'])                # morph_frame's own clock
place('whoosh_reverse_low.mp3', m(0.38), -12, peak=True, fade=0.2)           # the board swirls away
place('boom_03.mp3', m(0.40), -10)                                           # the logo appears, crisp
place('bass_swell.mp3', B['end'], -18, cut=(9.0, 4.0), fade=1.0)             # a low bed under the end card

# ---------------------------------------------------------------- music bed: soft piano, starting on the opening logo
src = load(MUSIC_FILE); tt = np.arange(N) / SR
def take(offset):                                                         # the file, placed so that film t = file t + offset
    idx = (tt - offset) * SR; i = np.clip(idx.astype(np.int64), 0, len(src) - 1)
    return src[i] * ((idx >= 0) & (idx < len(src)))[:, None]
body = take(O_LOGO - MUSIC_IN)                                            # the accent at MUSIC_IN lands on the logo flare
outro = take(B['logo'] - OUTRO_HIT)                                       # the track's own ending: its accent on the gold logo
x = np.clip((tt - 75.4) / 1.6, 0, 1)                                      # equal-power crossfade during the swirl
mus = body * np.cos(x * np.pi / 2)[:, None] + outro * np.sin(x * np.pi / 2)[:, None]
env = np.interp(tt, [0, O_LOGO - 0.02, O_LOGO + 0.01, 81.3, DUR], [0.0, 0.0, 1.0, 1.0, 0.0])   # in with the logo, out with the card
vo = None
VO = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'vo.wav')    # the AI voiceover (voice.py), if made
if os.path.exists(VO):                                                      # duck the music under the voice
    vo = load(VO)[:N]; vo = np.pad(vo, ((0, N - len(vo)), (0, 0)))
    def avg(x, w):                                                          # fast moving average (cumulative sum)
        c = np.cumsum(np.pad(x, (w // 2 + 1, w - w // 2)), dtype=np.float64); return ((c[w:] - c[:-w]) / w)[:len(x)].astype(np.float32)
    act = (avg(np.abs(vo).mean(1), int(0.25 * SR)) > 0.004).astype(np.float32)
    act = avg(act, int(0.35 * SR))                                          # ease the music down and back up
    env = env * (1 - 0.6 * np.clip(act, 0, 1))
music = mus * (env[:, None] * 0.45)
# no drone under the opener: nothing musical before the logo

mix = music + bus + (vo if vo is not None else 0)
tmp = os.path.join(HERE, 'mix_raw.wav'); out = os.path.join(HERE, 'mix.wav')
mix = np.clip(mix, -1, 1).astype(np.float32)
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-i', '-', tmp], input=mix.tobytes(), check=True)
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', tmp, '-af', 'loudnorm=I=-14:TP=-1.0:LRA=11', '-ar', str(SR), out], check=True)
os.remove(tmp); print('wrote', out)
