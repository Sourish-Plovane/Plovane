"""Sound mix for the Plovane Atlas ad: one music track (the edit is cut to it) + sound effects on the picture's events.
python mix.py [vo.wav]  ->  audio/mix.wav (48 kHz stereo, -14 LUFS). With a voiceover file, the music ducks under it.
Every time is seconds from the film's first frame, read from ../timeline.py (shared with film.py).
"""
import os, subprocess, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); SRC = os.path.join(HERE, 'src')
sys.path.insert(0, os.path.dirname(HERE))
from timeline import B, BEAT, VIEW_STEP, STROBE, MUSIC_FILE, MUSIC_AT, O_LOGO  # the same timeline as the picture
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
    place('glitch_short.mp3', t, -20 - i % 2, cut=(0.30, 0.22), pan=(0.3, -0.3)[i % 2])
place('glitch_hd.mp3', 6.48, -14, cut=(0.15, 1.0), fade=0.05)                # "Until it breaks."
# the siren before the logo: "da da da da, da - da da da da da, da da da da da da da da da" -> go: the music drops on the logo (8.35)
E8, S16 = BEAT / 2, BEAT / 4
_g3 = 8.35 - 9 * S16                                                        # nine fast beeps run straight into the logo
_g2 = _g3 - 8 * E8                                                          # da - da da da da da (a rest after the first)
_g1 = _g2 - 5 * E8                                                          # da da da da
_beeps = [(_g1 + k * E8, 0) for k in range(4)] + [(_g2, 1)] + [(_g2 + (2 + k) * E8, 1) for k in range(5)] + [(_g3 + k * S16, 2) for k in range(9)]
for tb, gi in _beeps:
    place('alarm_clock_ring.mp3', tb, -4 + 0.5 * gi, cut=(0.012, 0.085), fade=0.004)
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
place('glitch_short.mp3', B['logic'] + 1.5, -22, cut=(0.30, 0.25))           # Model API turns red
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
    place('glitch_long.mp3', t, -19, cut=(1.00 + 0.6 * i, 0.25))
place('whoosh_luxury_air.mp3', B['dive2'] + 0.1, -9)                         # dive into config.py
for k, (a, b) in enumerate(STROBE):                                          # the red key flash
    place('alarm_clock_beep.mp3', B['flash'] + a, -5, cut=(0.0, 0.26 if k < 3 else 1.36), fade=0.008)   # digital alarm clock
place('boom_05.mp3', B['regret'] + 0.3, -10)                                 # "It stops what you'd regret."
place('whoosh_backwards.mp3', B['pull'] + 0.4, -9, peak=True)

# ---------------------------------------------------------------- swirl into light -> gold logo -> end card
m = lambda f: B['morph'] + f * (B['logo'] + 0.4 - B['morph'])                # morph_frame's own clock
place('whoosh_reverse_low.mp3', m(0.62), -10, peak=True, fade=0.2)           # swirls down into a point of light
place('shimmer_synth.mp3', m(0.45), -12, fade=0.2)                           # the light warms to gold
place('shimmer_coin.mp3', B['logo'] - 0.25, -9)
place('boom_03.mp3', B['logo'], -9)                                          # the logo sets, on the music's final hit
place('bass_swell.mp3', B['end'], -18, cut=(9.0, 4.0), fade=1.0)             # a low bed under the end card
place('pop_clean.mp3', B['end'] + 1.05, -19)                                 # "Join the waitlist" appears
place('click.mp3', B['end'] + 2.75, -11)                                      # the cursor clicks "Join the waitlist"

# ---------------------------------------------------------------- music bed: one track, whole, the edit is cut to it
mus = load(MUSIC_FILE); a = int(MUSIC_AT * SR)
mus = np.pad(mus, ((a, 0), (0, 0)))[:N]; mus = np.pad(mus, ((0, N - len(mus)), (0, 0)))
env = np.interp(np.arange(N) / SR, [0, O_LOGO - 0.02, O_LOGO + 0.01, DUR], [0.0, 0.0, 1.0, 1.0])   # the music starts with the logo
dr = load('tension_drones.mp3')[:int(8.4 * SR)]
dr = dr * np.interp(np.arange(len(dr)) / SR, [0, 1.0, 5.0, 7.5, 7.7], [0, 0.6, 1.0, 1.0, 0])[:, None]
vo = None
if len(sys.argv) > 1:                                                       # duck the music under the voice
    vo = load(sys.argv[1])[:N]; vo = np.pad(vo, ((0, N - len(vo)), (0, 0)))
    w = int(0.25 * SR); act = np.convolve(np.abs(vo).mean(1), np.ones(w) / w, 'same') > 0.01
    act = np.convolve(act.astype(np.float32), np.ones(int(0.3 * SR)) / int(0.3 * SR), 'same')
    env = env * (1 - 0.6 * np.clip(act, 0, 1))
music = mus * (env[:, None] * 0.50)
# no drone under the opener: nothing musical before the logo

mix = music + bus + (vo if vo is not None else 0)
tmp = os.path.join(HERE, 'mix_raw.wav'); out = os.path.join(HERE, 'mix.wav')
mix = np.clip(mix, -1, 1).astype(np.float32)
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-i', '-', tmp], input=mix.tobytes(), check=True)
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', tmp, '-af', 'loudnorm=I=-14:TP=-1.0:LRA=11', '-ar', str(SR), out], check=True)
os.remove(tmp); print('wrote', out)
