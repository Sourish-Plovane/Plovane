"""v3 soundtrack: the piano (quiet under the problem opener, full from the logo), the voice (opener lines + the v3 lines
2.3 s later), ducking under the voice, the music's final hit on the end card, loudness -14 LUFS. Writes audio/mix3.wav."""
import os, subprocess
import numpy as np, soundfile as sf
HERE = os.path.dirname(os.path.abspath(__file__)); SR = 48000; OPEN = 2.3; DUR = 58.0 + OPEN
MUSIC = os.path.join(HERE, '..', '..', 'audio', 'src', 'music_ambient_piano_rockot.mp3')
LOGO, END = 6.7 + OPEN, 51.0 + OPEN; ACCENT, OUTRO_HIT = 11.03, 185.98

def dec(path, ss, t):
    p = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(ss), '-t', str(t), '-i', path, '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-'], capture_output=True, check=True)
    return np.frombuffer(p.stdout, np.float32).reshape(-1, 2).copy()

N = int(DUR * SR); tt = np.arange(N) / SR
body = dec(MUSIC, ACCENT - LOGO, DUR); body = np.pad(body, ((0, max(0, N - len(body))), (0, 0)))[:N]
XF = END - 1.5; outro = dec(MUSIC, OUTRO_HIT - END + XF, DUR - XF); o = np.zeros((N, 2), np.float32); o[int(XF * SR):int(XF * SR) + len(outro)] = outro[:N - int(XF * SR)]
x = np.clip((tt - XF) / 0.6, 0, 1); g1, g2 = np.cos(x * np.pi / 2), np.sin(x * np.pi / 2)
music = body * g1[:, None] + o * g2[:, None]
env = np.interp(tt, [0, 0.8, LOGO - 0.6, LOGO, DUR - 4.0, DUR - 0.3], [0.0, 0.32, 0.36, 1.0, 1.0, 0.0])   # quiet under the problem, swell at the logo
music *= env[:, None]

vo = np.zeros((N, 2), np.float32)
a, _ = sf.read(os.path.join(HERE, 'vo_open.wav'), dtype='float32'); vo[:len(a)] += a[:N]
b, _ = sf.read(os.path.join(HERE, 'vo3.wav'), dtype='float32'); s0 = int(6.4 * SR); b = b[s0:]; d0 = int((6.4 + OPEN) * SR)
vo[d0:d0 + len(b)] += b[:N - d0]
lvl = np.abs(vo).mean(1); c = np.cumsum(np.concatenate([[0], lvl])); w = int(0.25 * SR)
avg = (c[np.minimum(np.arange(N) + w, N)] - c[np.maximum(np.arange(N) - w, 0)]) / (2 * w)
duck = 1 - 0.45 * np.clip(avg / 0.02, 0, 1)
mix = music * 0.55 * duck[:, None] + vo * 1.6
raw = os.path.join(HERE, 'mix3_raw.wav'); sf.write(raw, mix, SR)
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', raw, '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11', '-ar', str(SR), os.path.join(HERE, 'mix3.wav')], check=True)
os.remove(raw); print('wrote mix3.wav', DUR)
