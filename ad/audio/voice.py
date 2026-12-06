"""AI voiceover for the teaser: Chatterbox TTS (open source, expressive), run locally on the CPU. Writes audio/vo.wav.
Needs its own env (Python 3.11):  uv venv -p python3.11 ttsenv && uv pip install chatterbox-tts soundfile
python voice.py   ->  audio/vo.wav (48 kHz stereo). Each line starts at its moment (seconds from the film's first frame);
a line that would run into the next is gently time-stretched (never more than 12% faster).

The script has an arc: the unease (AI ships code nobody understands) -> the reveal (Plovane) -> understanding
(the map, the code, the steps) -> confidence (ready-made, reused, every point of view) -> protection -> the promise.
"""
import os, subprocess, sys
import numpy as np
import torch
import soundfile as sf
from chatterbox.tts import ChatterboxTTS

HERE = os.path.dirname(os.path.abspath(__file__)); SR = 48000; DUR = 83.0

LINES = [  # (start, must end by, text, exaggeration: how much feeling)
    (0.4, 2.3, "Your AI writes code all day.", 0.5),
    (2.4, 4.6, "You ship it. You trust it.", 0.55),
    (4.7, 6.4, "But do you really know what's inside?", 0.65),
    (6.5, 7.8, "Until it breaks.", 0.75),
    (8.45, 10.4, "Meet Plovane.", 0.6),
    (11.0, 15.5, "Plovane Atlas reads everything your AI built,", 0.5),
    (15.8, 22.7, "and draws it as one living map. Every part. Every connection. Nothing hidden.", 0.55),
    (23.2, 25.4, "Every block has a story.", 0.55),
    (25.6, 28.1, "Step inside one.", 0.5),
    (28.5, 32.2, "Here's the code. And here's what it actually does.", 0.5),
    (32.4, 37.4, "One step at a time, in plain words. No more guessing.", 0.55),
    (39.4, 43.1, "When something fails, Atlas already knows how to respond.", 0.5),
    (43.3, 46.3, "Ready-made by default. New, only when it has to be.", 0.5),
    (46.5, 52.3, "It starts from code the world has already tested, and trusted,", 0.55),
    (52.5, 58.8, "fits the pieces together, and leaves your agent only what's truly new.", 0.55),
    (59.95, 61.0, "The API.", 0.5), (61.05, 62.15, "Testing.", 0.5), (62.2, 63.25, "Developers.", 0.5), (63.3, 64.05, "Security.", 0.6),
    (64.15, 66.3, "One map. Every point of view.", 0.55),
    (67.9, 72.7, "A secret left in the code? Atlas catches it, before it becomes a headline.", 0.65),
    (78.45, 79.3, "Plovane.", 0.6),
    (79.35, 81.8, "Know what your AI built.", 0.6),
]

torch.manual_seed(7)
model = ChatterboxTTS.from_pretrained(device='cpu')


def say(text, ex):
    torch.manual_seed(abs(hash(text)) % 10000)
    w = model.generate(text, exaggeration=ex, cfg_weight=0.45, temperature=0.75).squeeze(0).numpy().astype(np.float32)
    nz = np.flatnonzero(np.abs(w) > 0.012)                                    # trim silence at both ends
    if len(nz): w = w[max(0, nz[0] - int(0.02 * model.sr)):nz[-1] + int(0.10 * model.sr)]
    return w


def to48(w, sr, tempo=1.0):
    """Resample to 48 kHz, time-stretching (pitch kept) by tempo with ffmpeg."""
    p = subprocess.run(['ffmpeg', '-v', 'error', '-f', 'f32le', '-ar', str(sr), '-ac', '1', '-i', '-', '-af', f'atempo={tempo:.4f}',
                        '-ar', str(SR), '-f', 'f32le', '-'], input=w.tobytes(), capture_output=True, check=True)
    return np.frombuffer(p.stdout, np.float32).copy()


out = np.zeros(int(DUR * SR), np.float32)
for start, end, text, ex in LINES:
    best = None
    for attempt in range(3):                                                 # take the best fitting of up to 3 reads
        w = say(text if attempt == 0 else text + ' ', ex); d = len(w) / model.sr
        if best is None or d < best[1]: best = (w, d)
        if d <= (end - start): break
    w, d = best; tempo = min(1.12, max(1.0, d / (end - start)))
    a = to48(w, model.sr, tempo)
    print(f'{start:6.2f}  {d:4.2f}s -> {len(a) / SR:4.2f}s / {end - start:4.2f}s  {text}', flush=True)
    s = int(start * SR); out[s:s + len(a)] += a[:len(out) - s]
rms = np.sqrt(np.mean(out[np.abs(out) > 0.01] ** 2)); out *= 0.12 / max(rms, 1e-6)
sf.write(os.path.join(HERE, 'vo.wav'), np.repeat(np.clip(out, -1, 1)[:, None], 2, 1), SR); print('wrote vo.wav')
