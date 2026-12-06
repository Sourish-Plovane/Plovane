"""Post pass on the finished film: motion that follows the music. A small zoom punch on every strong beat, a short
decaying shake on the big hits, and a slow push-in through each section. Reads the film and its soundtrack.
usage: python post_motion.py in.mp4 music.wav out.mp4 OFFSET
"""
import subprocess, sys
import numpy as np, cv2
from scipy import signal
import film5 as V

src, mus, out = sys.argv[1:4]
SR = 22050; FPS = 30
raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', mus, '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'], capture_output=True, check=True).stdout
x = np.frombuffer(raw, np.float32)
# low-band onsets (kicks and hits)
lo = signal.sosfilt(signal.butter(4, 160, 'low', fs=SR, output='sos'), x)
h = SR // 100; e = np.sqrt(np.convolve(lo ** 2, np.ones(h) / h, 'same'))[::h]          # 100 Hz envelope
db = 20 * np.log10(e + 1e-5); flux = np.maximum(0, np.diff(db, prepend=db[0]))
flux = np.convolve(flux, np.ones(3), 'same'); thr = np.percentile(flux, 99.4)
beats = []
for i in signal.find_peaks(flux, height=thr, distance=180)[0]: beats.append((i / 100, min(1.0, flux[i] / (thr * 2.2))))
BIG = [V.G0, 33.09, 40.45, 66.0, 103.84, 107.55, 120.06, 123.64, 141.46]
starts = [r[3] for r in V.TL]
print(len(beats), 'beats')

def motion(t):
    z = 1.0; dx = dy = 0.0
    a5 = max(s for s in starts if s <= t + 1e-6); L = next(r[4] for r in V.TL if abs(r[3] - a5) < 1e-6)
    z += 0.025 * ((t - a5) / L)                                       # slow push-in through the section
    for bt, s in beats:
        pass                                                          # no beat pulses
    for bt in BIG:
        u = t - bt
        if 0 <= u < 0.6:
            k = 0.0                                                   # no hit punches
            pass                                                      # no shake
    if t < 13.6: z = 1.0 + 0.6 * (z - 1.0)                            # calmer in the dark opener
    return z, dx, dy

cap = cv2.VideoCapture(src); W, H = 1920, 1080
ff = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
                       '-i', mus, '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-crf', '21', '-preset', 'medium', '-pix_fmt', 'yuv420p',
                       '-c:a', 'aac', '-b:a', '256k', '-shortest', '-movflags', '+faststart', out], stdin=subprocess.PIPE)
i = 0
while True:
    ok, fr = cap.read()
    if not ok: break
    z, dx, dy = motion(i / FPS)
    M = np.float32([[z, 0, (1 - z) * W / 2 + dx], [0, z, (1 - z) * H / 2 + dy]])
    ff.stdin.write(cv2.warpAffine(fr, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT).tobytes()); i += 1
ff.stdin.close(); ff.wait(); print('wrote', out, i, 'frames')
