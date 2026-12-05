"""AI voiceover for teaser v2: Chatterbox TTS (open source, expressive), run locally on the CPU. Writes audio/vo.wav.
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

HERE = os.path.dirname(os.path.abspath(__file__)); SR = 48000; DUR = 8.0

LINES = [  # the problem opener (matches the first film's headlines); the rest comes from vo3.wav, shifted 2.3 s later
    (0.5, 2.2, "AI writes code fast.", 0.55),
    (2.4, 4.6, "You ship it. You trust it.", 0.55),
    (4.9, 6.35, "But nobody really knows what it built.", 0.65),
    (6.5, 7.7, "Until it breaks.", 0.75),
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
sf.write(os.path.join(HERE, 'vo_open.wav'), np.repeat(np.clip(out, -1, 1)[:, None], 2, 1), SR); print('wrote vo.wav')
