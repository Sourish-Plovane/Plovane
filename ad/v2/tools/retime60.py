"""Faster pace + 60 fps from the finished 30 fps film.
Picture: plays faster through the gaps between voice lines (a smooth speed bump; whole beats removed so the music stays on
the grid), then everything runs SPEED x. In-between frames come from optical flow (tools/interp.py).
usage: python retime60.py audio|video <src30.mp4> <mix_vo.wav> <out>   (video: env FROM/TO = output frame range)
"""
import os, sys, subprocess, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import interp as I
BEAT = 60 / 107.666; SPEED = 1.07; FPS_IN, FPS_OUT = 30, 60
# (old start, old end, beats removed): spans with no voice
SPANS = [(22.95, 25.45, 2), (37.2, 39.55, 2), (63.4, 66.95, 3), (90.85, 92.85, 1), (134.25, 135.85, 1)]
SP = [(a, b, n * BEAT) for a, b, n in SPANS]

def old_from_new(tn):
    """time in the cut film (before SPEED) -> time in the 30 fps film"""
    off = 0.0
    for a, b, d in SP:
        a_n = a - off; ln = (b - a) - d
        if tn < a_n: return tn + off
        if tn < a_n + ln:
            tau = tn - a_n; return a + tau + d * (tau / ln - np.sin(2 * np.pi * tau / ln) / (2 * np.pi))
        off += d
    return tn + off

def dur_new(d_old): return (d_old - sum(d for _, _, d in SP)) / SPEED

if __name__ == '__main__':
    mode, src, wav, out = sys.argv[1:5]
    if mode == 'audio':
        SR = 48000
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', wav, '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-'], capture_output=True, check=True).stdout
        x = np.frombuffer(raw, np.float32).reshape(-1, 2); parts = []; pos = 0; xf = int(0.08 * SR)
        for a, b, d in SP:
            c = (a + b) / 2 - d / 2; i0 = int(c * SR); i1 = int((c + d) * SR)       # jump d seconds ahead, mid-gap
            parts.append(x[pos:i0 + xf].copy()); pos = i1
        parts.append(x[pos:].copy())
        y = parts[0]; ramp = np.sin(np.linspace(0, np.pi / 2, xf))[:, None]
        for p in parts[1:]:                                                    # equal-power crossfades at the jumps
            y = np.concatenate([y[:-xf], y[-xf:] * ramp[::-1] + p[:xf] * ramp, p[xf:]])
        tmp = out + '.raw.f32'; y.astype(np.float32).tofile(tmp)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ar', str(SR), '-ac', '2', '-i', tmp, '-af', f'atempo={SPEED}', '-ar', str(SR), out], check=True)
        os.remove(tmp); print('audio', round(len(y) / SR / SPEED, 2), 's')
        sys.exit()
    cap = cv2.VideoCapture(src); n_in = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    n_out = int(dur_new(n_in / FPS_IN) * FPS_OUT); a0 = int(os.environ.get('FROM', 0)); a1 = min(n_out, int(os.environ.get('TO', n_out)))
    ff = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', '1920x1080', '-r', str(FPS_OUT), '-i', '-',
                           '-c:v', 'libx264', '-crf', '14', '-preset', 'slow', '-pix_fmt', 'yuv420p', out], stdin=subprocess.PIPE)
    cache = {}; cur = -1; fr = None
    def frame(k):
        global cur, fr
        k = max(0, min(n_in - 1, k))
        if k in cache: return cache[k]
        if k != cur + 1: cap.set(cv2.CAP_PROP_POS_FRAMES, k)
        ok, f = cap.read(); cur = k; cache[k] = f
        for q in [q for q in cache if q < k - 2]: del cache[q]
        return f
    flows = {}
    for j in range(a0, a1):
        p = old_from_new(j / FPS_OUT * SPEED) * FPS_IN; k = int(np.floor(p)); al = p - k
        a = frame(k)
        if al < 0.03 or k + 1 >= n_in: ff.stdin.write(a.tobytes()); continue
        b = frame(k + 1)
        if al > 0.97: ff.stdin.write(b.tobytes()); continue
        if np.abs(cv2.resize(a, (160, 90)).astype(int) - cv2.resize(b, (160, 90))).mean() > 25:   # a hard cut: no in-between
            ff.stdin.write((a if al < 0.5 else b).tobytes()); continue
        if k not in flows: flows.clear(); flows[k] = (I.flow(a, b), I.flow(b, a))
        ff.stdin.write(I.mid(a, b, al, *flows[k]).tobytes())
        if j % 300 == 0: print(j, '/', a1, flush=True)
    ff.stdin.close(); ff.wait(); print('wrote', out)
