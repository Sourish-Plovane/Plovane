"""Film v5: the v4 film slowed down (each part gets whole extra music bars, its picture eased to fill them), two new
Blender scenes: an HPC data center where the Plovane map walks a failure back to its cause, and a wall of startups
that keeps growing in place of the old project scroll. Same engine (film3.py); this file is only the new timeline.
usage: SS=2 PROCS=8 FROM=a TO=b python film5.py out.mp4      STILLS=12.0,40.5 python film5.py
"""
import os, subprocess, sys
from functools import lru_cache
from multiprocessing import Pool
import numpy as np, cv2
import film3 as F
NOWORDS = bool(os.environ.get('NOWORDS'))                            # the voice says it: no headline words on screen
_ORIG = {(_m, _n): getattr(_m, _n) for _m in (F, F.F2) for _n in ('words', 'slam', 'type_fill', 'words_on_dark') if hasattr(_m, _n)}
def set_words(on):
    for (_m, _n), fn in _ORIG.items(): setattr(_m, _n, fn if on else (lambda *a, **k: None))
if NOWORDS:
    set_words(False)
    F.ROOM_BAND = F.ROOM_BAND * 0                                     # and no white band behind them
from mapscene import map_frame
from brtscene import brt_frame
from suscene import su_frame
from film3 import smooth, seg, FPS, RW, RH, SS

R1 = 31 * 1.95076 / (F.film_of(F.shL(F.T['wall']) + F.OPEN) - (F.LOGO_HIT + F.OPEN))
B = 1.95076 / R1                                                    # one bar of the music, in film seconds (r1 part)
G0 = F.LOGO_HIT + F.OPEN + F.V4_SHIFT                               # v4 time of the drop: bar 0
def bar(j): return G0 + j * B
SHOTS = os.path.join(os.path.dirname(F.HERE), '..', 'shots')
DC_DIR, DC_N = os.path.join(SHOTS, 'dc'), 289
PJ_DIR, PJ_N = os.path.join(SHOTS, 'projects'), 345
P_DC = bar(29)                                                       # end of Understand: the data center goes in here
AG4 = 73.22 + 1.95076 / 0.98523                                     # v4: the large project grows (agents, folders), one r2 bar after the drop
SHARE = 85.10                                                        # v4: the share scene starts (bar line of the r2 part)

# (kind, v4 start, v4 end, extra bars)   kind v4: the v4 film, eased; dc: inserted; pj: replaces v4 [a, b)
SECTIONS = [('v4', 0.0, 16.0, 0), ('v4', 16.0, 22.0, 1), ('v4', 22.0, 26.8, 0), ('brt', 26.8, 31.8, 2), ('v4', 31.8, 36.2, 2),
            ('v4', 36.2, 44.2, 2), ('v4', 44.2, 51.9, 1), ('v4', 51.9, 59.5, 2), ('v4', 59.5, P_DC, 2),
            ('su', P_DC, SHARE, 5), ('map', SHARE, SHARE, 4), ('v4', AG4, SHARE, 0), ('v4', SHARE, F.DUR_V4, 0)]
B2 = 1.95076 / 0.98523                                               # one bar of the r2 part (the map sits there)
TL = []; at = 0.0                                                    # (kind, a, b, v5 start, v5 length, music insert point, bars)
for kind, a, b, k in SECTIONS:
    L = (b - a) + k * (B2 if kind == 'map' else B)
    p = bar(round(((a + b) / 2 - G0) / B)) if kind in ('v4', 'brt') and k else (P_DC if kind == 'dc' else None)
    TL.append((kind, a, b, at, L, p, k)); at += L
DUR5 = at
DC_CUT = 0.0                                                        # the startup scene took the data center's time: nothing moved

def v4_to_v5(t4):
    """A v4 time inside a kept section -> v5 time (None if that part was replaced)."""
    for kind, a, b, a5, L, p, k in TL:
        if kind == 'v4' and a <= t4 < b: return a5 + (t4 - a) / (b - a) * L
    return None

GAP = (31.8, 31.95)                                                  # v4: agents fade out before the API scene fades in; dissolve across
XF = [(35.85, 36.45), (51.9, 52.36), (59.57, 60.14)]                                 # v4: an empty fade and a blurred whip pan -> plain crossfades
def v4_frame(t4):
    for a_, b_ in XF:
        if a_ <= t4 < b_:
            k = smooth(seg(t4, a_, b_)); return v4_frame_raw(a_ - 1e-3) * (1 - k) + v4_frame_raw(b_) * k
    if GAP[0] <= t4 < GAP[1]:
        k = smooth(seg(t4, *GAP)); return (1 - k) + v4_frame_raw(GAP[1]) * k              # in from the white the build scene ends on
    return v4_frame_raw(t4)
CUT_IN, SETTLED, SHARP = 13.0, 14.75, 15.05                          # Plovane just shows up: skip the logo build and rings
PUSH, OUT0 = 0.6, 15.5                                               # a push-in toward the monitor; then a clean fade to white
def _zoom(img, z, cx=0.505, cy=0.5):
    h, w = img.shape[:2]; M = np.float32([[z, 0, (1 - z) * cx * w], [0, z, (1 - z) * cy * h]])
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
def v4_frame_raw(t4):
    # the opener plays as rendered: one continuous dolly into the monitor (its screen cleaned up in film3.clean_screen)
    return (F.opener_bl(t4) if F.HAVE_BL else F.opener_v4(t4)) if t4 < F.V4_N else F.frame_at_v3(t4 - F.V4_SHIFT)

@lru_cache(4)
def shot(d, k):
    im = cv2.cvtColor(cv2.imread(os.path.join(d, f'f_{k:04d}.png')), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    return cv2.resize(im, (RW, RH), interpolation=cv2.INTER_CUBIC) if (im.shape[1], im.shape[0]) != (RW, RH) else im

def white_words(cv, t, items, cy, size, t_out):
    old = F.F2.INK; F.F2.INK = (245, 246, 250)
    try: F.words(cv, t, items, cy, size=size, t_out=t_out)
    finally: F.F2.INK = old

DCNW = os.path.join(F.HERE, 'render', 'dcnw')
def dc_frame(u, L):
    if NOWORDS and os.path.isdir(DCNW):                               # the finished shot from v5, framed above its old words
        k = 1 + min(287, int(round(u / L * 287)))
        im = cv2.cvtColor(cv2.imread(os.path.join(DCNW, f'd_{k:04d}.png')), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
        return cv2.resize(im, (RW, RH), interpolation=cv2.INTER_CUBIC) if (im.shape[1], im.shape[0]) != (RW, RH) else im
    k = 1 + min(DC_N - 1, int(round(u / L * (DC_N - 1)))); cv = shot(DC_DIR, k).copy()
    cv = cv * smooth(seg(u, 0, 0.35)) + 0 * (1 - smooth(seg(u, 0, 0.35)))           # in from black (Understand ends on white: a dip)
    white_words(cv, u, [('Even', False, 0.9), ('at', False, 1.02), ('scale.', True, 1.14)], 965, 72, 3.9)
    white_words(cv, u, [('It', False, 4.8), ('finds', False, 4.92), ('what', False, 5.04), ('broke.', True, 5.16)], 965, 72, L - 0.4)
    return cv

def pj_frame(u, L):
    k = 1 + min(PJ_N - 1, int(round(u / L * (PJ_N - 1)))); cv = shot(PJ_DIR, k).copy()
    drop = 73.22 - P_DC                                              # the big drop, in section time
    a_ = smooth(seg(u, drop - 0.1, drop + 0.25)) * (1 - smooth(seg(u, L - 0.3, L)))
    if a_ > 0 and not NOWORDS:                                       # a frosted band so the words read over the busy wall
        y0, y1 = int(40 * SS), int(250 * SS); band = cv[y0:y1]
        fr = cv2.GaussianBlur(band, (0, 0), 18 * SS) * 0.18 + 0.82 * np.array([0.98, 0.98, 0.99], np.float32)
        ramp = np.minimum(1, np.minimum(np.arange(y1 - y0), np.arange(y1 - y0)[::-1]) / (30 * SS))[:, None, None]
        cv[y0:y1] = band * (1 - a_ * ramp) + fr * a_ * ramp
    F.words(cv, u, [('Whatever', False, drop + 0.15), ('you', False, drop + 0.3), ('imagine.', True, drop + 0.45)], 140, size=84, t_out=drop + 4.4)
    F.words(cv, u, [('Build', False, drop + 5.0), ('it.', True, drop + 5.2)], 140, size=110, t_out=L - 0.3)
    return cv

LAP_R, LAP_XF, API_XF = 22.62, 0.8, 0.7
MAP_XF, AG4_IN = 0.6, 76.0                                          # the app is fully in at v4 76.0
@lru_cache(4)
def _lap_table(L2):
    """the laptop scene's clock: brisk through the first second (the hand-off from the permissions card), then an even, slow
    push; the speed changes smoothly (no kink), and the whole v4 span 22.0 .. 26.8 fills L2 seconds"""
    v = np.linspace(0, L2, 4001); rate = 1.0 / (1 + np.exp(-(v - 0.35) / 0.12))   # an even push: eases in, then steady
    ve = L2 - 6.6; rate = rate / (1 + np.exp((v - ve) / 0.4))                   # the push lands, then eases into a hold on the app
    x = np.concatenate([[0], np.cumsum((rate[1:] + rate[:-1]) / 2 * np.diff(v))])
    return v, LAP_R + x / x[-1] * (26.8 - 1e-3 - LAP_R)
LAP_Z, LAP_C = 0.09, (0.52, 0.60)                                    # during the hold: a slow push towards the blocks
@lru_cache(4)
def _push_table(L2):
    v = np.linspace(0, L2 + 1.0, 4001); ve = L2 - 6.6; r = 1.0 / (1 + np.exp(-(v - ve) / 0.4))   # picks up as the camera move lands
    x = np.concatenate([[0], np.cumsum((r[1:] + r[:-1]) / 2 * np.diff(v))]); return v, x / np.interp(L2, v, x)
def lap_push(im, v, L2):
    vv, xx = _push_table(round(L2, 6)); z = 1 + LAP_Z * float(np.interp(v, vv, xx))
    if z <= 1.0005: return im
    h, w = im.shape[:2]; cx, cy = LAP_C[0] * w, LAP_C[1] * h
    M = np.float32([[z, 0, cx * (1 - z)], [0, z, cy * (1 - z)]])
    return cv2.warpAffine(im, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
def lap_map(v, L2):
    vv, xx = _lap_table(round(L2, 6)); return float(np.interp(v, vv, xx))

def frame5(T):
    if NOWORDS: set_words(T < V_OPEN_END or T >= DUR5 - 4.0)          # words only where needed: the opening problem and the closing line
    return frame5_(T)
V_OPEN_END = 13.6
def frame5_(T):
    for kind, a, b, a5, L, p, k in TL:
        if a5 <= T < a5 + L:
            u = T - a5
            if kind == 'v4' and a == 22.0 or kind == 'brt':            # the laptop scene runs on over the old agents part, slower
                l0 = next(r for r in TL if r[0] == 'v4' and r[1] == 22.0); L2 = l0[4] + next(r[4] for r in TL if r[0] == 'brt')
                v = T - l0[3]; room = lap_push(v4_frame(lap_map(v, L2)), v, L2)
                if v < LAP_XF:                                           # a plain dissolve from the permissions card into the room
                    k = smooth(v / LAP_XF); return v4_frame(22.0) * (1 - k) + room * k
                return room
            if kind == 'v4' and a == 31.8 and u < API_XF:                # straight from the laptop's app into the API map, no white frame
                l0 = next(r for r in TL if r[0] == 'v4' and r[1] == 22.0); L2 = l0[4] + next(r[4] for r in TL if r[0] == 'brt')
                k = smooth(u / API_XF); return lap_push(v4_frame(lap_map(L2, L2)), L2 + u, L2) * (1 - k) + v4_frame_raw(max(GAP[1], a + u / L * (b - a))) * k
            if kind == 'v4' and abs(a - AG4) < 1e-6:                     # from the map straight into the growing app (skip the old whip)
                v = AG4_IN + u / L * (b - AG4_IN)
                if u < MAP_XF:
                    m0 = next(r for r in TL if r[0] == 'map'); k = smooth(u / MAP_XF)
                    return map_frame(m0[4] - 1e-3, m0[4]) * (1 - k) + v4_frame(v) * k
                return v4_frame(v)
            if kind == 'v4': return v4_frame(a + u / L * (b - a))
            if kind == 'dc': return dc_frame(u, L)
            if kind == 'map':
                if u < MAP_XF:                                           # straight from the plain-English line into the map, no white frame
                    s0 = next(r for r in TL if r[0] == 'su'); k = smooth(u / MAP_XF)
                    return su_frame(s0[4] - 1e-3, s0[4]) * (1 - k) + map_frame(u, L, white=False) * k
                return map_frame(u, L)
            if kind == 'brt': return brt_frame(u, L)
            if kind == 'su':
                if u < 0.45:                                             # dissolve straight into the startup rooms
                    k = smooth(u / 0.45); return v4_frame(P_DC - 1e-3) * (1 - k) + su_frame(u, L) * k
                return su_frame(u, L)
            return pj_frame(u, L)
    return v4_frame(F.DUR_V4 - 1e-3)

def glory(cv, T):
    """Plovane boots (13.9 s): a warm burst of light from the screen that settles into a soft bloom over the room."""
    k = smooth(seg(T, 13.75, 13.95)) * (1 - smooth(seg(T, 14.0, 15.6))) ** 1.5; b = smooth(seg(T, 13.8, 14.2)) * (1 - smooth(seg(T, 15.4, 16.6)))
    if k <= 0 and b <= 0: return cv
    h, w = cv.shape[:2]; cy = h * (0.32 + 0.13 * smooth(seg(T, 13.9, 15.0)))
    yy, xx = np.ogrid[:h, :w]; r = np.sqrt(((xx - w / 2) / w) ** 2 + ((yy - cy) / w) ** 2)
    glow = np.exp(-r ** 2 / (2 * (0.10 + 0.25 * smooth(seg(T, 13.85, 14.8))) ** 2))[..., None] * np.array([1.0, 0.93, 0.80], np.float32)
    hi = np.maximum(cv - 0.62, 0); sm = cv2.resize(hi, (w // 8, h // 8), interpolation=cv2.INTER_AREA)
    bloom = cv2.resize(cv2.GaussianBlur(sm, (0, 0), 12), (w, h), interpolation=cv2.INTER_LINEAR)
    lum = cv2.resize(cv2.GaussianBlur(cv2.resize(cv.mean(2), (w // 8, h // 8)), (0, 0), 6), (w, h))[..., None]
    dark = np.clip((0.75 - lum) / 0.5, 0, 1) ** 1.5                     # light spills into the room, the screen stays readable
    out = cv + (glow * (2.4 * k) + bloom * (1.6 * b) + cv * 0.9 * b) * dark
    return 1 - (1 - np.clip(out, 0, 4)) / (1 + 0 * out) if False else np.clip(out / (1 + 0.25 * k * out), 0, 1)

def frame_at(T, idx=0):
    img_ = frame5(T)
    out = cv2.resize(img_, (1920, 1080), interpolation=cv2.INTER_AREA) if SS != 1 else img_
    g = np.random.default_rng(idx + 1).normal(0, 0.006, (1080, 1920, 1)).astype(np.float32)
    return (np.clip(out + g, 0, 1) * 255 + 0.5).astype(np.uint8)

def render_i(i): return frame_at(i / FPS, i).tobytes()

if __name__ == '__main__':
    if os.environ.get('INFO'):
        for r in TL: print(r[0], round(r[1], 2), round(r[2], 2), 'v5', round(r[3], 2), '+', round(r[4], 2), 'insert', r[5] and round(r[5], 2), r[6])
        print('DUR5', round(DUR5, 2), 'frames', int(round(DUR5 * FPS))); sys.exit()
    if os.environ.get('STILLS'):
        from PIL import Image
        for s_ in os.environ['STILLS'].split(','):
            Image.fromarray(frame_at(float(s_), int(float(s_) * FPS))).save(os.path.join(F.HERE, 'render', f'v5_{float(s_):06.2f}.png')); print('still', s_, flush=True)
        sys.exit()
    out = sys.argv[1]; n = int(round(DUR5 * FPS)); a0 = int(os.environ.get('FROM', '0')); a1 = min(n, int(os.environ.get('TO', str(n))))
    ff = subprocess.Popen(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '1920x1080', '-r', str(FPS), '-i', '-',
                           '-c:v', 'libx264', '-crf', '20' if os.environ.get('PREVIEW') else '14', '-preset', 'veryfast' if os.environ.get('PREVIEW') else 'slow',
                           '-pix_fmt', 'yuv420p', '-movflags', '+faststart', out], stdin=subprocess.PIPE)
    with Pool(int(os.environ.get('PROCS', '3')), maxtasksperchild=40) as pool:
        for i, b_ in enumerate(pool.imap(render_i, range(a0, a1), chunksize=4)):
            ff.stdin.write(b_)
            if i % 150 == 0: print(f'{i}/{a1 - a0}', flush=True)
    ff.stdin.close(); ff.wait(); print('wrote', out)
