"""AI voiceover for the film (Piper neural TTS, offline), with modulation per line: speed, expressiveness, loudness and
pitch follow the script's delivery notes. Each line starts on its time; a line that would overlap the previous one
waits for it. Then the voice is laid over mix_v5.wav, with the music ducked under it.
usage: python voiceover.py <voice.onnx>    -> vo.wav, mix_vo.wav
"""
import os, subprocess, sys, tempfile, wave
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); SR = 48000
VOICE = sys.argv[1]
# (start s, text, speed: >1 slower, expressiveness, gain dB, pitch semitones)
SLOW, MID, QUICK = 1.22, 1.1, 1.0
LINES = [
    (2.0, "You ask your AI to build something. It says it's done.", SLOW, 0.55, -2, -0.3),
    (6.0, "It isn't. ... You ask again. And again.", SLOW, 0.55, -3, -0.5),
    (9.0, "A million tokens later, it's still broken, and you can't see why.", SLOW, 0.5, -5, -0.6),
    (14.1, "This is Plovane.", 1.28, 0.75, 0, 0.3),
    (16.2, "One command connects Plovane to the coding agent you already use.", MID, 0.67, 0, 0),
    (20.3, "You decide exactly what it can touch.", MID, 0.6, 0, -0.2),
    (24.3, "Then just describe what you want, and watch every piece come together.", MID, 0.75, 0, 0.2),
    (29.0, "Plovane splits the work across agents. One writes the code.", QUICK, 0.7, 0, 0.1),
    (32.0, "Another reviews it, and catches what the first one missed.", QUICK, 0.75, 0, 0.2),
    (35.0, "A third tests it. Nothing lands until it passes.", QUICK, 0.65, 0, -0.1),
    (37.8, "Every connection your app makes is mapped.", MID, 0.65, 0, 0),
    (40.4, "And if a secret slips into the code, Plovane catches it before it ships.", MID, 0.7, 0, 0),
    (44.2, "Before your agent writes a single line, it checks the Plovane library: open-source code that's already been tested, and works.", MID, 0.7, 0, 0),
    (52.0, "It writes less, guesses less, and you spend fewer tokens.", MID, 0.72, 0, 0.1),
    (56.3, "When something works, save it. Every project you build makes the next one faster.", MID, 0.75, 0, 0.2),
    (65.5, "Atlas draws your architecture first, from a proven template.", SLOW, 0.65, 0, 0),
    (70.0, "Then, as your agent builds, the drawing stays in step with the real code.", MID, 0.65, 0, 0),
    (74.0, "The plan and the product never drift apart.", SLOW, 0.6, 0, -0.2),
    (77.0, "Every layer of your system, on one map.", SLOW, 0.65, -1, 0),
    (80.0, "Endpoints. ... Agent access. ... Test health. ... Security.", SLOW, 0.6, 0, 0),
    (85.6, "Follow any of it, all the way down to the line.", SLOW, 0.6, -1, -0.3),
    (90.9, "Even at data-center scale.", 1.3, 0.5, -4, -0.6),
    (93.6, "When something breaks, Plovane traces it from the symptom to the exact line that caused it.", MID, 0.6, -1, -0.2),
    (98.0, "Your agent fixes it. And you can see it's fixed.", MID, 0.75, 0, 0.2),
    (104.2, "A satellite company. ... A robot fleet. ... A new kind of bank.", MID, 0.85, 1, 0.3),
    (109.6, "Whatever you imagine, you can build it now.", 1.15, 0.85, 2, 0.4),
    (115.9, "And as it grows to hundreds of services, you can still zoom from the whole company to one file, one test.", MID, 0.65, -1, 0),
    (121.8, "Nothing gets lost.", SLOW, 0.6, -1, -0.2),
    (124.0, "With dozens of agents working at once, hundreds of folders, thousands of files, it's still easy to find your way.", QUICK, 0.75, 0, 0.2),
    (134.0, "Share each part with the people who own it, so everyone understands what was built.", MID, 0.75, 0, 0.2),
    (141.6, "Plovane. ... Know what your AI built.", 1.35, 0.55, 0, -0.7),
]

def tts(text, speed, expr, gain, semi):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'a.wav'); q = os.path.join(d, 'b.wav')
        subprocess.run([sys.executable, '-m', 'piper', '-m', VOICE, '--length_scale', str(speed), '--noise_scale', str(expr),
                        '--noise_w', '0.85', '--sentence_silence', '0.35', '-f', p], input=text.encode(), check=True, capture_output=True)
        r = 2 ** (semi / 12)                                                  # pitch without changing speed
        af = f"asetrate=22050*{r:.5f},aresample=22050,atempo={1 / r:.5f},highpass=f=70,acompressor=threshold=-20dB:ratio=3:attack=5:release=80,volume={gain}dB"
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', p, '-af', af, '-ar', str(SR), '-ac', '1', q], check=True)
        with wave.open(q) as w: return np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(np.float32) / 32768

with wave.open(os.path.join(HERE, 'mix_v5.wav')) as w:
    n = w.getnframes(); mix = np.frombuffer(w.readframes(n), '<i2').astype(np.float32).reshape(-1, 2) / 32768
vo = np.zeros(len(mix), np.float32); end = 0.0
for t0, text, sp, ex, g, se in LINES:
    x = tts(text, sp, ex, g, se); t0 = max(t0, end + 0.25); i = int(t0 * SR); m = min(len(x), len(vo) - i)
    vo[i:i + m] += x[:m]; end = t0 + len(x) / SR
    print(f'{t0:6.2f}-{end:6.2f}  {text[:50]}')
vo *= 0.5 / max(1e-6, np.abs(vo).max())
# duck the music under the voice (smooth envelope)
env = np.abs(vo); k = int(0.25 * SR); env = np.convolve(env, np.ones(k) / k, 'same'); env = np.minimum(1, env / 0.02)
k2 = int(0.4 * SR); env = np.convolve(env, np.ones(k2) / k2, 'same')
duck = 1 - 0.55 * env
out = mix * duck[:, None] + vo[:, None] * 1.1
out /= max(1.0, np.abs(out).max() / 0.98)
for name, data in (('vo.wav', np.repeat(vo[:, None], 2, 1)), ('mix_vo_raw.wav', out)):
    with wave.open(os.path.join(HERE, name), 'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(data, -1, 1) * 32767).astype('<i2').tobytes())
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', os.path.join(HERE, 'mix_vo_raw.wav'), '-af', 'loudnorm=I=-14:TP=-1.0', '-ar', str(SR),
                os.path.join(HERE, 'mix_vo.wav')], check=True)
os.remove(os.path.join(HERE, 'mix_vo_raw.wav')); print('wrote mix_vo.wav')
