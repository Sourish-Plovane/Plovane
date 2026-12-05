"""AI voiceover for the teaser (Kokoro TTS, runs locally). Writes audio/vo.wav (48 kHz stereo), one line per moment.
python voice.py [voice]   (default af_heart). Model files: KOKORO_DIR (default /tmp/claude-0/tts), from
https://github.com/thewh1teagle/kokoro-onnx/releases (kokoro-v1.0.onnx, voices-v1.0.bin).
Each line starts at its time (seconds from the film's first frame); a line that would run into the next is sped up a little.
"""
import os, sys
import numpy as np
from kokoro_onnx import Kokoro

HERE = os.path.dirname(os.path.abspath(__file__)); SR = 48000; DUR = 83.0
D = os.environ.get('KOKORO_DIR', '/tmp/claude-0/tts')
VOICE = sys.argv[1] if len(sys.argv) > 1 else 'af_heart'

LINES = [  # (start, must end by, text)
    (0.5, 2.1, "AI writes code fast."),
    (2.3, 4.8, "Faster than anyone can read it."),
    (4.7, 6.4, "Nobody knows what it built."),
    (6.5, 7.6, "Until it breaks."),
    (8.45, 10.2, "Meet Plovane."),
    (11.0, 15.4, "Plovane Atlas maps everything your AI built."),
    (15.8, 22.6, "Every part, and how it all connects. Drawn for you, as the code is written."),
    (23.2, 25.4, "Pick any block,"),
    (25.6, 28.0, "and step inside."),
    (28.5, 32.1, "See the code it holds, and what it's for."),
    (32.4, 37.3, "Every step, explained in words you can actually read."),
    (39.5, 43.1, "It writes the logic too, starting from code that's already proven."),
    (43.3, 46.2, "Ready-made by default. New only when needed."),
    (46.5, 52.2, "It finds what already exists, in the open-source world,"),
    (52.5, 58.7, "snaps the pieces together, and leaves your agent only the gaps to fill."),
    (59.95, 61.0, "API."), (61.05, 62.1, "Testing."), (62.2, 63.25, "Developer."), (63.3, 64.0, "Security."),
    (64.1, 66.2, "One board. Every point of view."),
    (68.0, 72.6, "Left a secret in the code? Atlas stops it, before you'd regret it."),
    (78.5, 79.25, "Plovane."),
    (79.35, 81.5, "Know what your AI built."),
]

k = Kokoro(os.path.join(D, 'kokoro-v1.0.onnx'), os.path.join(D, 'voices-v1.0.bin'))


def say(text, speed):
    a, sr = k.create(text, voice=VOICE, speed=speed, lang='en-us')
    a = np.asarray(a, np.float32)
    nz = np.flatnonzero(np.abs(a) > 0.01)                                     # trim leading/trailing silence
    if len(nz): a = a[max(0, nz[0] - int(0.02 * sr)):nz[-1] + int(0.08 * sr)]
    n = int(len(a) * SR / sr)                                                # resample to 48 kHz
    return np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)


out = np.zeros(int(DUR * SR), np.float32)
for start, end, text in LINES:
    speed = 0.92                                                             # calm, unhurried
    for _ in range(6):
        a = say(text, speed)
        if len(a) / SR <= (end - start) or speed >= 1.25: break
        speed = min(1.25, speed * (len(a) / SR) / (end - start) * 1.02)
    print(f'{start:6.2f}  {len(a) / SR:4.2f}s / {end - start:4.2f}s  speed {speed:.2f}  {text}')
    s = int(start * SR); out[s:s + len(a)] += a[:len(out) - s]
rms = np.sqrt(np.mean(out[np.abs(out) > 0.01] ** 2)); out *= 0.12 / max(rms, 1e-6)  # a consistent speaking level
st = np.repeat(np.clip(out, -1, 1)[:, None], 2, 1)
import soundfile as sf
sf.write(os.path.join(HERE, 'vo.wav'), st, SR); print('wrote vo.wav', VOICE)
