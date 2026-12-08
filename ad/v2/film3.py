"""Plovane teaser v3: bolder motion graphics, light theme (about 58 s, 1920x1080, 30 fps).
python film3.py out.mp4        env: SS=2, PROCS=3, PREVIEW=1 (no motion blur), STILLS="3,12.5" -> render/v3_<t>.png
Builds on film2.py (helpers and some scenes). New: a fly-through of app cards, blocks assembling into the logo with a
shockwave, the prompt shattering into the board's blocks, light pulses on the agents' lines, a beat-cut montage of eleven
example projects with split-screen grids, and a finale: a large project (hundreds of blocks, dozens of agents, hundreds
of folders) that splits into parts, each shared with a different person in a different city.
App screens are real captures (demo kit). The eleven projects and the large board in the finale are illustrative.
"""
import math, os, subprocess, sys
from functools import lru_cache
from multiprocessing import Pool
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import blenddraw  # see-through shapes blend instead of punching grey holes (must come before drawing)
import film2 as F2
from film2 import (U, RW, RH, SS, FPS, INK, GREY, PURPLE, LAV, RED, GREEN, FD, FT, MONO, LOGO, APP_W, APP_H, clamp, seg, lerp,
                   smooth, out_cubic, out_quint, out_expo, inout_cubic, inout_quint, out_back, img, rects, rounded_mask, background,
                   shift_down, quad, put_screen, word_img, blit, words, layer, comp, cursor, glass_box, soft_shadow, phone)

HERE = os.path.dirname(os.path.abspath(__file__))
OPEN = 0.2; V1_CUT = 5.3; DUR0 = 62.4                     # the film opens with the first film's problem scene; every scene below runs OPEN s later
V1_S0, V1_S1 = 0.6, 7.4                                   # the part of the first film shown (source seconds), played over 0 - V1_CUT
def v1_src(t): return V1_S0 + t * (V1_S1 - V1_S0) / V1_CUT
MB = 0.417321; MPH = 6.9437                                # music (Final Braam): beat period and the phase of its beat grid
def msnap(x, div=2): return MPH + round((x - MPH) / (MB / div)) * (MB / div)
V1_HIT = (6.5 - V1_S0) * V1_CUT / (V1_S1 - V1_S0)          # 'Until it breaks.' in the opener
BEAT = 60 / 107.666; LOGO_HIT = 6.7; END_HIT = 51.0
def beat(k): return LOGO_HIT + k * BEAT
T = dict(ask=8.8, build=11.2, agents=16.0, safe=20.6, flash=25.0, wall=31.2, big=33.6, tree=36.8, split=41.0, share=43.0, join=47.4, end=END_HIT)


@lru_cache(None)
def ft(size, w='Medium'): return FT(max(1, int(size)), w)
@lru_cache(None)
def fd(size, w='SemiBold'): return FD(max(1, int(size)), w)


# ---------------------------------------------------------------- sources at a few sizes (fast resizing)
PHONES = {'habit', 'fit', 'weather'}
@lru_cache(None)
def rgba(fn): return np.asarray(Image.open(os.path.join(F2.A, fn)).convert('RGBA')).astype(np.float32) / 255

@lru_cache(None)
def full_src(name):
    if name in PHONES: return rgba(f'dev_{name}.png')                       # realistic phone (rim, island, status bar)
    if name.startswith('lap_'): return rgba(f'{name}.png')                   # laptop
    if name.startswith('app_'): return img(f'{name}.png')
    return img(f'outb_{name}.png')                                          # web app inside a browser window

@lru_cache(None)
def lvl(name, L):
    s = full_src(name)
    if s.shape[1] <= L: return s
    return cv2.resize(s, (L, int(L * s.shape[0] / s.shape[1])), interpolation=cv2.INTER_AREA)

def S(name, w):
    need = U(w) * 1.1
    for L in (360, 720, 1440, 2200):
        if L >= need: return lvl(name, L)
    return full_src(name)


def put_tile(cv, name, x0, y0, x1, y1, alpha=1.0, radius=18, shadow=0.8):
    """An axis-aligned card filled (cover-cropped from the top) with a screen."""
    if alpha <= 0.003: return
    X0, Y0, X1, Y1 = int(U(x0)), int(U(y0)), int(U(x1)), int(U(y1)); w, h = X1 - X0, Y1 - Y0
    if w < 4 or h < 4: return
    src = S(name, (x1 - x0) * 1.3); sh, sw = src.shape[:2]; asp = w / h
    if sw / sh > asp: cw = int(sh * asp); crop = src[:, (sw - cw) // 2:(sw - cw) // 2 + cw]
    else: ch = int(sw / asp); crop = src[:ch]
    c = cv2.resize(crop, (w, h), interpolation=cv2.INTER_AREA); m = rounded_mask(w, h, max(2, int(U(radius))))[..., None]
    if shadow > 0: soft_shadow(cv, (X0, Y0, X1, Y1), U(radius), 0.12 * shadow * alpha, blur=26, dy=16)
    xa, ya, xb, yb = max(0, X0), max(0, Y0), min(RW, X1), min(RH, Y1)
    if xb <= xa or yb <= ya: return
    cc = c[ya - Y0:yb - Y0, xa - X0:xb - X0]; mm = m[ya - Y0:yb - Y0, xa - X0:xb - X0] * alpha
    cv[ya:yb, xa:xb] = cv[ya:yb, xa:xb] * (1 - mm) + cc * mm


def slam(cv, t, items, cy, size=120, t_out=None, gap=0.26, frm=1.6):
    """Words that punch in: each starts large and blurred and lands sharp (out-expo)."""
    imgs = [word_img(w[0], size, 'SemiBold', INK, w[1]) for w in items]
    sp = U(size) * gap; total = sum(i[4] for i in imgs) + sp * (len(imgs) - 1); xx = (RW - total) / 2
    for w, (c, a, ox, oy, tw, th) in zip(items, imgs):
        ti = w[2]; k = out_expo(seg(t, ti, ti + 0.45)); o = 1 - smooth(seg(t, t_out - 0.3, t_out)) if t_out else 1.0
        al = smooth(seg(t, ti, ti + 0.12)) * o
        if al > 0.003:
            s = lerp(frm, 1.0, k) * (1 + 0.04 * (1 - o)); bl = (1 - k) * U(16) + (1 - o) * U(10)
            h, ww = a.shape; nw, nh = max(2, int(ww * s)), max(2, int(h * s))
            cc = cv2.resize(c, (nw, nh)); aa = cv2.resize(a, (nw, nh))
            if bl > 0.6: aa = cv2.GaussianBlur(aa, (0, 0), bl)
            cx = xx - ox + ww / 2; cyy = U(cy) - th / 2 - oy + h / 2
            blit(cv, cc, aa, cx - nw / 2, cyy - nh / 2, al)
        xx += tw + sp


def glow_plate(cv, cx, cy, w, h, a):
    """A soft white glow behind words."""
    if a <= 0: return
    m = np.zeros((RH // 8, RW // 8), np.float32)
    cv2.ellipse(m, (int(U(cx) / 8), int(U(cy) / 8)), (int(U(w) / 16), int(U(h) / 16)), 0, 0, 360, 1.0, -1)
    m = cv2.resize(cv2.GaussianBlur(m, (0, 0), U(40) / 8), (RW, RH))[..., None] * a
    cv[:] = cv * (1 - m) + m


def rings(d, cx, cy, t0, t, n=2, rmax=900, col=PURPLE, width=3.0):
    for j in range(n):
        p = seg(t, t0 + 0.12 * j, t0 + 1.0 + 0.12 * j)
        if 0 < p < 1:
            r = U(rmax) * out_cubic(p); a = int(200 * (1 - p) ** 1.5)
            d.ellipse((U(cx) - r, U(cy) - r, U(cx) + r, U(cy) + r), outline=col + (a,), width=max(1, int(U(width * (1 - p) + 0.6))))


# ================================================================ 1. fly-through, blocks assemble into the logo (0 - 8.8)
FLY = ['app_full', 'out_pay', 'out_trip', 'app_api', 'out_music', 'out_store', 'app_library', 'out_analytics', 'habit', 'out_support',
       'out_recipe', 'app_details', 'fit', 'out_reviews', 'app_cli', 'weather', 'app_agents', 'out_pay', 'out_music', 'out_trip',
       'out_analytics', 'out_store', 'habit', 'app_api', 'out_recipe', 'out_support', 'app_full', 'fit', 'out_reviews', 'weather']
FLY = [n[4:] if n.startswith('out_') else n for n in FLY]
_rng = np.random.default_rng(3)
FLY_POS = [(math.cos(i * 2.39996) * r, math.sin(i * 2.39996) * r * 0.62, 0.9 + i * 0.5)
           for i, r in enumerate(_rng.uniform(640, 1000, len(FLY)))]

def cam_z(t): return 1.15 * t + 0.22 * t * t

def sc_fly(cv, t):
    zc = cam_z(min(t, 6.6)); fade = 1 - smooth(seg(t, 5.3, 6.0))
    vis = []
    for (x, y, z), n in zip(FLY_POS, FLY):
        dz = z - zc
        if 0.3 < dz < 9.5: vis.append((dz, x, y, n))
    for dz, x, y, n in sorted(vis, reverse=True):
        sx, sy = x / dz, y / dz; w = (230 if n in PHONES else 620) / dz
        if abs(sx) - w > 1300 or abs(sy) - w > 900: continue
        a = smooth(seg(dz, 9.5, 6.5)) * smooth(seg(dz, 0.3, 0.7)) * fade
        put_screen(cv, S(n, w), 960 + sx, 540 + sy, w, alpha=a, ry=clamp(-sx * 0.025, -28, 28), rx=clamp(sy * 0.025, -22, 22),
                   radius=(40 if n in PHONES else 16) / max(dz, 0.5), shadow=0.6)
    glow_plate(cv, 960, 520, 1500, 420, 0.75 * smooth(seg(t, 0.4, 1.0)) * (1 - smooth(seg(t, 5.6, 6.2))))
    slam(cv, t, [('Ship', False, 0.7), ('with', False, 0.85), ('AI.', True, 1.0)], 520, size=160, t_out=2.9)
    slam(cv, t, [('Trust', False, 3.0), ('what', False, 3.15), ('it', False, 3.25), ('built.', True, 3.35)], 520, size=150, t_out=4.4, frm=1.4)
    words(cv, t, [('Every', False, 4.5), ('line.', False, 4.65), ('Every', False, 4.85), ('piece.', True, 5.0)], 520, size=110, t_out=5.75)


# particles: small squares sampled from the logo, spiralling in from the edges
_LW = 170; _LH = int(_LW * LOGO.height / LOGO.width)
def _logo_points(n=650):
    lg = np.asarray(LOGO.resize((_LW, _LH), Image.LANCZOS)).astype(np.float32) / 255
    ys, xs = np.nonzero(lg[..., 3] > 0.5); r = np.random.default_rng(5); idx = r.choice(len(xs), min(n, len(xs)), replace=False)
    pts = [(960 - _LW / 2 + xs[i], 430 - _LH / 2 + ys[i], tuple(int(v * 255) for v in lg[ys[i], xs[i], :3])) for i in idx]
    starts = [(r.uniform(0, 6.283), r.uniform(250, 650), r.uniform(5.72, 5.95), r.uniform(-1, 1)) for _ in pts]
    return pts, starts
PTS, PSTART = _logo_points()

def sc_logo(cv, t):
    lay = layer(); d = ImageDraw.Draw(lay); arrive = LOGO_HIT - 0.06
    if t < LOGO_HIT + 0.35:
        for (tx, ty, col), (ang, R, st, sw) in zip(PTS, PSTART):
            p = seg(t, st, arrive)
            if p <= 0: continue
            e = inout_cubic(p); a = ang + e * 1.6 * (1 if sw > 0 else -1); burst = R * math.sin(math.pi * e) * (1 - 0.3 * e)
            x = lerp(960, tx, e) + burst * math.cos(a); y = lerp(430, ty, e) + burst * math.sin(a); s = U(lerp(5, 2.2, e))
            al = int(255 * smooth(p * 8) * (1 - smooth(seg(t, LOGO_HIT, LOGO_HIT + 0.3))))
            c = tuple(int(lerp(l, cc, e)) for l, cc in zip(LAV, col))
            d.rectangle((U(x) - s / 2, U(y) - s / 2, U(x) + s / 2, U(y) + s / 2), fill=c + (al,))
    rings(d, 960, 430, LOGO_HIT, t, n=3, rmax=1000)
    out = smooth(seg(t, T['ask'] - 0.4, T['ask']))
    comp(cv, lay.filter(ImageFilter.GaussianBlur(U(6))), 0.6 * (1 - out)); comp(cv, lay, 1 - out)
    k = out_back(seg(t, LOGO_HIT - 0.05, LOGO_HIT + 0.5), 1.4); a = smooth(seg(t, LOGO_HIT - 0.05, LOGO_HIT + 0.15)) * (1 - out)
    if a > 0:
        lw = int(U(_LW) * max(0.05, lerp(1.0, 1.0, k)) * (1 + 0.06 * math.sin(math.pi * seg(t, LOGO_HIT, LOGO_HIT + 0.4))) * (1 + 0.3 * out))
        lg = LOGO.resize((lw, int(lw * LOGO.height / LOGO.width)), Image.LANCZOS); arr = np.asarray(lg).astype(np.float32) / 255
        blit(cv, arr[..., :3], arr[..., 3], U(960) - lw / 2, U(430) - arr.shape[0] / 2, a)
    slam(cv, t, [('Meet', False, LOGO_HIT + 0.15), ('Plovane.', True, LOGO_HIT + 0.3)], 650, size=100, t_out=T['ask'], frm=1.3)


# ================================================================ 2. prompt shatters into the board's blocks (8.8 - 12.5)
F2.AGENT_WORDS = [('Built.', False, 0.4), ('Reviewed.', False, 0.9), ('Tested.', True, 1.4)]
PROMPT = F2.PROMPT; SHATTER = 10.95

def ask_words(cv, t):
    words(cv, t, [('Just', False, T['ask'] + 0.2), ('describe', False, T['ask'] + 0.35), ('it.', True, T['ask'] + 0.5)], 360, size=84, t_out=SHATTER)


def build_quad(t):
    enter = out_quint(seg(t, T['build'] - 0.2, T['build'] + 0.9))
    w = lerp(1220, 1320, inout_cubic(seg(t, T['build'], T['agents'] + 4))) * lerp(0.9, 1, enter); h = w * APP_H / APP_W
    return quad(U(960), U(lerp(680, 620, enter)), U(w), U(h), lerp(14, 2, enter))

def block_screen(t, r):
    M = cv2.getPerspectiveTransform(np.float32([(0, 0), (1, 0), (1, 1), (0, 1)]), build_quad(t))
    p = cv2.perspectiveTransform(np.float32([[[(r['x'] + r['w'] / 2) / APP_W, (r['y'] + r['h'] / 2) / APP_H]]]), M)[0, 0]
    sc = np.linalg.norm(build_quad(t)[1] - build_quad(t)[0]) / APP_W
    return p, sc

_tr = np.random.default_rng(9)
TILES = [(i, _tr.uniform(-560, 560), _tr.uniform(-40, 40), _tr.uniform(0, 0.12)) for i in range(7) for _ in range(5)]

def sc_ask(cv, t):
    u = t - T['ask']; k = out_quint(seg(u, 0, 0.6)); gone = smooth(seg(t, SHATTER, SHATTER + 0.12))
    if k > 0 and gone < 1:
        w, h, cy = 1180, 112, 560 + 40 * (1 - k); a = k * (1 - gone)
        x0, y0, x1, y1 = U(960 - w / 2), U(cy - h / 2), U(960 + w / 2), U(cy + h / 2)
        soft_shadow(cv, (x0, y0, x1, y1), U(56), 0.12 * a)
        lay = layer(); d = ImageDraw.Draw(lay); glass_box(d, x0, y0, x1, y1, U(56))
        n = int(len(PROMPT) * seg(u, 0.45, 1.75)); f = ft(U(34), 'Regular'); txt = PROMPT[:n] if n else 'Describe what you want to build…'
        d.text((x0 + U(44), (y0 + y1) / 2), txt, font=f, fill=(INK if n else (160, 164, 178)) + (255,), anchor='lm')
        if 0 < n < len(PROMPT) or (n == len(PROMPT) and int(u * 2.5) % 2 == 0):
            tw = d.textlength(PROMPT[:n], font=f); d.rectangle((x0 + U(46) + tw, (y0 + y1) / 2 - U(20), x0 + U(49) + tw, (y0 + y1) / 2 + U(20)), fill=PURPLE + (255,))
        press = math.sin(math.pi * seg(u, 1.95, 2.15)); bx, by, br = x1 - U(56), (y0 + y1) / 2, U(32 - 3 * press)
        d.ellipse((bx - br, by - br, bx + br, by + br), fill=PURPLE + (255,))
        d.line((bx, by + U(12), bx, by - U(12)), fill=(255, 255, 255, 255), width=max(1, int(U(3.5))))
        d.line((bx - U(10), by - U(2), bx, by - U(12), bx + U(10), by - U(2)), fill=(255, 255, 255, 255), width=max(1, int(U(3.5))), joint='curve')
        cm = inout_cubic(seg(u, 1.1, 1.9))
        if u > 1.1: cursor(d, lerp(U(1500), bx - U(4), cm), lerp(U(900), by + U(4), cm), 1 - 0.1 * press)
        comp(cv, lay, a)
    # the bar breaks into small tiles that fly to where each block will appear
    if SHATTER <= t < T['build'] + 0.25 + 0.32 * 6 + 0.5:
        lay = layer(); d = ImageDraw.Draw(lay); R = rects('app_full.json')
        for i, dx, dy, dl in TILES:
            st = SHATTER + dl + 0.03 * i; ar = (ROOM0 + 0.35 + 0.05 * i) if HAVE_ROOM else T['build'] + 0.3 + 0.32 * i; p = seg(t, st, ar)
            if p <= 0 or p >= 1: continue
            e = inout_cubic(p)
            if HAVE_ROOM: (bx, by), sc = (U(1075 + (i - 3) * 34), U(637 + (i % 2 - 0.5) * 50)), 0.06 * SS
            else: (bx, by), sc = block_screen(t, R[i])
            sx, sy = U(960 + dx), U(560 + dy); cxp, cyp = (sx + bx) / 2, min(sy, by) - U(260)
            x = (1 - e) ** 2 * sx + 2 * (1 - e) * e * cxp + e * e * bx; y = (1 - e) ** 2 * sy + 2 * (1 - e) * e * cyp + e * e * by
            tw, th = lerp(U(70), R[i]['w'] * sc * 0.55, e), lerp(U(44), R[i]['h'] * sc * 0.55, e)
            al = int(255 * (1 - smooth(seg(p, 0.75, 1.0))))
            d.rounded_rectangle((x - tw / 2, y - th / 2, x + tw / 2, y + th / 2), int(U(8)), fill=(236, 232, 255, al), outline=PURPLE + (al,), width=max(1, int(U(3))))
        comp(cv, lay.filter(ImageFilter.GaussianBlur(U(8))), 0.5); comp(cv, lay)


ROOM_DIR = os.path.join(os.path.dirname(HERE), '..', 'shots', os.environ.get('ROOM', 'room_day')); ROOM0, ROOM1 = 11.0, 15.6
HAVE_ROOM = os.path.exists(os.path.join(ROOM_DIR, 'f_0150.png'))
ROOM_SCR = (960, 581, 1324)                                             # the laptop screen in the room's last frame: centre x, y, width (1080p)
ROOM_BAND = np.clip(1 - np.linspace(0, 1, RH, dtype=np.float32) / 0.2, 0, 1)[:, None].repeat(RW, 1) ** 1.6 * 0.82

@lru_cache(4)
def room_frame(k):
    im = cv2.cvtColor(cv2.imread(os.path.join(ROOM_DIR, f'f_{k:04d}.png')), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    return cv2.resize(im, (RW, RH), interpolation=cv2.INTER_CUBIC) if (im.shape[1], im.shape[0]) != (RW, RH) else im


_DIS = None
def room_frame_f(kf):
    """the room shot at a fractional frame: both neighbours warped halfway along the optical flow and blended (no judder when slowed)"""
    global _DIS
    k0 = int(math.floor(kf)); f = kf - k0; k0 = max(1, min(150, k0)); k1 = min(150, k0 + 1)
    if f < 0.02 or k1 == k0: return room_frame(k0)
    if f > 0.98: return room_frame(k1)
    a, b = room_frame(k0), room_frame(k1)
    if _DIS is None: _DIS = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    sw, sh = 960, 540; g = lambda im: cv2.cvtColor((cv2.resize(im, (sw, sh), interpolation=cv2.INTER_AREA) * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY)
    ga, gb = g(a), g(b)
    def hflow(p, q):                                                        # camera move p -> q as a homography (ORB + RANSAC), plus the
        o = cv2.ORB_create(4000); k1, d1 = o.detectAndCompute(p, None); k2, d2 = o.detectAndCompute(q, None)   # small leftover flow
        H = np.eye(3)
        if d1 is not None and d2 is not None:
            m = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(d1, d2)
            if len(m) > 30:
                H_, _ = cv2.findHomography(np.float32([k1[x.queryIdx].pt for x in m]), np.float32([k2[x.trainIdx].pt for x in m]), cv2.RANSAC, 2.0)
                if H_ is not None: H = H_
        yy_, xx_ = np.mgrid[0:sh, 0:sw].astype(np.float32); P = np.stack([xx_, yy_, np.ones_like(xx_)], -1) @ H.T
        fh = np.stack([P[..., 0] / P[..., 2] - xx_, P[..., 1] / P[..., 2] - yy_], -1).astype(np.float32)
        qw = cv2.remap(q, xx_ + fh[..., 0], yy_ + fh[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        r = cv2.GaussianBlur(_DIS.calc(p, qw, None), (0, 0), 14)            # smoothed: the repeating keys can't be matched to neighbours
        return fh + r
    fab, fba = hflow(ga, gb), hflow(gb, ga)
    sx = RW / sw; up = lambda fl: cv2.resize(fl, (RW, RH), interpolation=cv2.INTER_LINEAR) * sx
    fab, fba = up(fab), up(fba); yy, xx = np.mgrid[0:RH, 0:RW].astype(np.float32)
    wa = cv2.remap(a, xx - fab[..., 0] * f, yy - fab[..., 1] * f, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    wb = cv2.remap(b, xx - fba[..., 0] * (1 - f), yy - fba[..., 1] * (1 - f), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return wa * (1 - f) + wb * f


def sc_build(cv, t):
    if HAVE_ROOM and ROOM0 - 0.1 <= t < ROOM1:                         # the photoreal room (GPU): wide, then pushing into the screen
        a = smooth(seg(t, ROOM0 - 0.1, ROOM0 + 0.25)) * (1 - smooth(seg(t, ROOM1 - 0.6, ROOM1)))
        if t >= ROOM1 - 0.6:                                            # the flat app is already underneath where the screen lands
            w0 = F2.words; F2.words = lambda *a, **k: None
            try: F2.sc_build(cv, t)
            finally: F2.words = w0
        kf = 1 + clamp((t - ROOM0) / (ROOM1 - 0.6 - ROOM0)) * 149        # the push ends as the dissolve starts, then holds
        rf = room_frame_f(kf)                                           # in between the rendered frames: optical-flow interpolation
        q = smooth(seg(t, ROOM1 - 1.8, ROOM1 - 0.6))                    # glide the laptop's screen onto where the flat app sits
        if q > 0:
            Wt = lerp(1220, 1320, inout_cubic(seg(min(t, ROOM1 - 0.6), T['build'], T['agents'] + 4)))
            sc_ = lerp(1.0, Wt / ROOM_SCR[2], q); cy0, cy1 = ROOM_SCR[1], 620
            M = np.float32([[sc_, 0, U(960) * (1 - sc_)], [0, sc_, U(lerp(cy0, cy1, q)) - U(cy0) * sc_]])
            rf = cv2.warpAffine(rf, M, (RW, RH), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        cv[:] = cv * (1 - a) + rf * a
        band = ROOM_BAND[..., None] * a * (1 - smooth(seg(t, ROOM1 - 0.6, ROOM1)))    # a soft white band so the words read over the window
        cv[:] = cv * (1 - band) + band
        words(cv, t, [('Watch', False, T['build'] + 0.5), ('every', True, T['build'] + 0.62), ('piece', True, T['build'] + 0.74), ('come', False, T['build'] + 0.86), ('together.', False, T['build'] + 0.98)], 105, size=76, t_out=T['agents'] - 0.1, line=True)
        return
    if HAVE_ROOM:                                                       # keep the room's one line of words; drop film2's own
        w0 = F2.words; F2.words = lambda *a, **k: None
        try: F2.sc_build(cv, t)
        finally: F2.words = w0
        words(cv, t, [('Watch', False, T['build'] + 0.5), ('every', True, T['build'] + 0.62), ('piece', True, T['build'] + 0.74), ('come', False, T['build'] + 0.86), ('together.', False, T['build'] + 0.98)], 105, size=76, t_out=T['agents'] - 0.1, line=True)
    else: F2.sc_build(cv, t)
    lay = layer(); d = ImageDraw.Draw(lay); R = rects('app_full.json')
    for i in range(7):                                                  # a ring of light as each block lands
        t0 = T['build'] + 0.3 + 0.32 * i
        if t0 <= t < t0 + 0.9:
            (bx, by), sc = block_screen(t, R[i]); p = out_cubic(seg(t, t0, t0 + 0.9))
            w, h = R[i]['w'] * sc * (1 + 0.35 * p), R[i]['h'] * sc * (1 + 0.35 * p)
            d.rounded_rectangle((bx - w / 2, by - h / 2, bx + w / 2, by + h / 2), int(U(16)), outline=PURPLE + (int(220 * (1 - p)),), width=max(1, int(U(3))))
    comp(cv, lay)


BUILD_FILES = [('refunds/api.py', 'writing', 84), ('payments/charge.py', 'reviewing', 120), ('test_billing.py', 'testing', 46)]


def sc_agents(cv, t):
    F2.sc_agents(cv, t)
    u = t - T['agents']; leave = smooth(seg(t, T['safe'] - 0.5, T['safe']))
    W = lerp(1220, 1320, inout_cubic(seg(t, T['build'], T['agents'] + 4))); scl = U(W) / APP_W
    ox, oy = U(960) - U(W) / 2, U(620) - U(W) * APP_H / APP_W / 2; R = {r['name']: r for r in rects('app_full.json')}
    lay = layer(); d = ImageDraw.Draw(lay)
    for i, (name, role, col, block) in enumerate(F2.AGENTS):
        if u < 1.3 + 0.35 * i: continue
        px, py = U(1560), U(400 + 150 * i); r = R[block]; bx, by = ox + (r['x'] + r['w'] / 2) * scl, oy + (r['y'] + r['h'] / 2) * scl
        for j in range(3):                                              # pulses of light running down each line
            p = ((u - 1.3 - 0.35 * i) * 0.8 + j / 3) % 1.0; x, y = lerp(px, bx, p), lerp(py, by, p); rr = U(9)
            a = int(255 * math.sin(math.pi * p) * (1 - leave))
            d.ellipse((x - rr * 2.2, y - rr * 2.2, x + rr * 2.2, y + rr * 2.2), fill=col + (a // 4,)); d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=(255, 255, 255, a))
    comp(cv, lay)
    lay = layer(); d = ImageDraw.Draw(lay)                               # the software at work: each agent's file being written
    for i, (name, role, col, block) in enumerate(F2.AGENTS):
        t0 = T['agents'] + 1.0 + 0.3 * i; a = smooth(seg(t, t0, t0 + 0.25)) * (1 - smooth(seg(t, 18.0, 18.25)))
        if a <= 0.01: continue
        fn, act, n = BUILD_FILES[i]; p = clamp((t - t0 - 0.15) / 1.1); r_ = R[block]
        bx, by = (ox + (r_['x'] + r_['w'] / 2) * scl) / SS, (oy + (r_['y'] + r_['h'] / 2) * scl) / SS
        x0, y0 = bx - 190, by - 130 + (1 - a) * 30; x1, y1 = x0 + 380, y0 + 120
        A = lambda v: int(255 * a * v)
        d.rounded_rectangle((U(x0 + 3), U(y0 + 6), U(x1 + 3), U(y1 + 6)), int(U(16)), fill=(0, 0, 0, A(0.06)))
        d.rounded_rectangle((U(x0), U(y0), U(x1), U(y1)), int(U(16)), fill=(255, 255, 255, A(1)), outline=mixw(col, 0.5) + (A(1),), width=int(U(2)))
        d.ellipse((U(x0 + 16), U(y0 + 17), U(x0 + 26), U(y0 + 27)), fill=col + (A(1),))
        d.text((U(x0 + 34), U(y0 + 22)), fn, font=MONO(U(17)), fill=INK + (A(1),), anchor='lm')
        for k in range(3):                                              # code lines streaming in
            w_ = clamp(p * 3.2 - k) * (210, 280, 160)[k]
            if w_ > 0: d.rounded_rectangle((U(x0 + 16 + 14 * (k == 1)), U(y0 + 44 + 14 * k), U(x0 + 16 + 14 * (k == 1) + w_), U(y0 + 51 + 14 * k)), int(U(3)), fill=mixw(col, 0.35) + (A(1),))
        d.rounded_rectangle((U(x0 + 16), U(y1 - 22), U(x1 - 16), U(y1 - 16)), int(U(3)), fill=mixw(GREY, 0.15) + (A(1),))
        d.rounded_rectangle((U(x0 + 16), U(y1 - 22), U(x0 + 16 + (348 * p)), U(y1 - 16)), int(U(3)), fill=col + (A(1),))
        txt = f'✓ {act} · {n} lines' if p >= 1 else f'{act}… {int(n * p)} lines'
        d.text((U(x1 - 16), U(y0 + 22)), txt, font=ft(U(15), 'SemiBold'), fill=(GREEN if p >= 1 else GREY) + (A(1),), anchor='rm')
    comp(cv, lay)
    W2 = lerp(1220, 1320, inout_cubic(seg(t, T['build'], T['agents'] + 4))); r = R['tests']
    feature_zoom(cv, t, 18.2, 20.4, tests_crop(), (ox / SS + (r['x'] + r['w'] / 2) * scl / SS, oy / SS + (r['y'] + r['h'] / 2) * scl / SS),
                 (r['w'] + 20) * scl / SS, 'test-writer wrote test_billing.py', 'Every change is tested before it lands')
    if 18.2 < t < 20.4:
        words(cv, t, [(w, acc, T['agents'] + d) for w, acc, d in F2.AGENT_WORDS], 105, size=80, t_out=T['safe'] - 0.1)


def frost(cv, k):
    """Frosted glass: the frame behind goes soft and bright."""
    if k <= 0: return
    sm = cv2.resize(cv, (RW // 8, RH // 8), interpolation=cv2.INTER_AREA); sm = cv2.GaussianBlur(sm, (0, 0), 3.0)
    up = cv2.resize(sm, (RW, RH), interpolation=cv2.INTER_CUBIC); cv[:] = cv * (1 - k) + (up * 0.8 + 0.2) * k


def feature_zoom(cv, t, t0, t1, crop, src_c, src_w, label, sub, col=GREEN):
    """The camera pushes in: the frame frosts, one feature lifts out large and sharp, with a label; then it settles back."""
    e = inout_cubic(seg(t, t0, t0 + 0.7)) * (1 - inout_cubic(seg(t, t1 - 0.45, t1)))
    if e <= 0: return
    frost(cv, e)
    cx, cy = lerp(src_c[0], 960, e), lerp(src_c[1], 520, e); w = lerp(src_w, 820, e)
    put_screen(cv, crop, cx, cy, w, alpha=1.0, ry=-7 * e * (1 - seg(t, t0 + 0.7, t1)), rx=3 * e, radius=lerp(8, 22, e), shadow=1.4 * e)
    k = out_back(seg(t, t0 + 0.55, t0 + 1.0), 1.4) * (1 - smooth(seg(t, t1 - 0.5, t1 - 0.2)))
    if k > 0:
        lay = layer(); d = ImageDraw.Draw(lay); f1, f2 = fd(U(26)), ft(U(20)); h = crop.shape[0] / crop.shape[1] * 820
        y = cy + h / 2 + 60; tw = max(d.textlength(label, font=f1), d.textlength(sub, font=f2)) + U(90); x0 = U(960) - tw / 2
        glass_box(d, x0, U(y - 38), x0 + tw, U(y + 38), U(38), fill=(255, 255, 255, int(250 * clamp(k))), outline=col + (int(255 * clamp(k)),))
        d.ellipse((x0 + U(22), U(y - 9), x0 + U(40), U(y + 9)), fill=col + (int(255 * clamp(k)),))
        d.text((x0 + U(56), U(y - 11)), label, font=f1, fill=INK + (int(255 * clamp(k)),), anchor='lm')
        d.text((x0 + U(56), U(y + 15)), sub, font=f2, fill=GREY + (int(255 * clamp(k)),), anchor='lm')
        comp(cv, lay)


@lru_cache(None)
def tests_crop():
    r = {q['name']: q for q in rects('app_full.json')}['tests']; p = 10
    return img('app_agents.png')[int((r['y'] - p) * 2):int((r['y'] + r['h'] + p) * 2), int((r['x'] - p) * 2):int((r['x'] + r['w'] + p) * 2)]


def sc_safe(cv, t):
    F2.sc_safe(cv, t)
    u = t - T['safe']; p = seg(u, 1.95, 2.75)
    if 0 < p < 1:                                                       # a scan line sweeps the code and finds the secret
        out = 1 - smooth(seg(t, T['flash'] - 0.5, T['flash'])); x0, x1, y0, y1 = U(990), U(1810), U(535), U(865)
        y = lerp(y0, y1, inout_cubic(p)); lay = layer(); d = ImageDraw.Draw(lay); a = math.sin(math.pi * p) * out
        for k in range(14):
            d.rectangle((x0, y - U(k * 3), x1, y - U(k * 3) + U(3)), fill=PURPLE + (int(90 * a * (1 - k / 14)),))
        d.rectangle((x0, y - U(1.5), x1, y + U(1.5)), fill=PURPLE + (int(255 * a),))
        comp(cv, lay)


# ================================================================ 3. beat-cut montage of projects (25.0 - 33.6)
def shot_single(cv, t, t0, name, w, cx=960, cy=545, ry0=0, rx0=0, push=0):
    k = out_expo(seg(t, t0, t0 + 0.35)); s = lerp(1.08, 1.0, k) * (1 + 0.025 * seg(t, t0, t0 + 1.2))
    pts = put_screen(cv, S(name, w * s), cx + push * (1 - k), cy, w * s, alpha=1.0, ry=lerp(ry0, ry0 * 0.3, k), rx=lerp(rx0, rx0 * 0.4, k),
                     radius=50 if name in PHONES else 24)
    sweep(cv, pts, seg(t, t0 + 0.12, t0 + 0.75))


def sweep(cv, pts, p, strength=0.38):
    """A diagonal band of light glides across a screen (clipped to its outline)."""
    if pts is None or not 0 < p < 1: return
    x0, y0 = pts.min(0); x1, y1 = pts.max(0); w = x1 - x0; bx = lerp(x0 - w * 0.4, x1 + w * 0.2, inout_cubic(p))
    X0, Y0, X1, Y1 = int(max(0, x0)), int(max(0, y0)), int(min(RW, x1)), int(min(RH, y1))
    if X1 <= X0 or Y1 <= Y0: return
    m = Image.new('L', (X1 - X0, Y1 - Y0), 0); d = ImageDraw.Draw(m); h = Y1 - Y0; bw = w * 0.16
    d.polygon([(bx - X0, 0), (bx + bw - X0, 0), (bx + bw - h * 0.35 - X0, h), (bx - h * 0.35 - X0, h)], fill=255)
    q = Image.new('L', m.size, 0); ImageDraw.Draw(q).polygon([(a - X0, b - Y0) for a, b in pts], fill=255)
    a = (np.asarray(m.filter(ImageFilter.GaussianBlur(float(bw) * 0.25))).astype(np.float32) / 255) * (np.asarray(q).astype(np.float32) / 255)
    a = a[..., None] * strength * math.sin(math.pi * p); cv[Y0:Y1, X0:X1] = cv[Y0:Y1, X0:X1] * (1 - a) + a

def shot_phones(cv, t, t0):
    for j, (n, x, ry) in enumerate([('fit', 560, 18), ('weather', 1360, -18), ('habit', 960, 0)]):
        k = out_expo(seg(t, t0 + 0.06 * j, t0 + 0.45 + 0.06 * j)); s = 1.0 if n == 'habit' else 0.86
        put_screen(cv, S(n, 400), lerp(960, x, k) if n != 'habit' else 960, lerp(620, 560, k), 400 * s * lerp(0.9, 1, k),
                   alpha=smooth(k * 3), ry=ry * k, radius=56)

def shot_grid(cv, t, t0, names, cols, rows, gap=18, margin=60, stagger=0.03, zoom=1.0, size_k=1.0, alpha=1.0):
    W = (1920 - 2 * margin - gap * (cols - 1)) / cols; H = (1080 - 2 * margin - gap * (rows - 1)) / rows
    for j, n in enumerate(names[:cols * rows]):
        c, r = j % cols, j // cols; k = out_expo(seg(t, t0 + stagger * j, t0 + 0.35 + stagger * j))
        x0 = margin + c * (W + gap); y0 = margin + r * (H + gap); cx, cy = x0 + W / 2, y0 + H / 2
        s = lerp(0.6, 1.0, k) * zoom * size_k; cx = 960 + (cx - 960) * zoom; cy = 540 + (cy - 540) * zoom
        put_tile(cv, n, cx - W * s / 2, cy - H * s / 2, cx + W * s / 2, cy + H * s / 2, alpha=smooth(k * 2) * alpha, radius=16, shadow=0.6)

def type_fill(cv, t, text, t0, t1):
    """Huge letters with the projects showing through them; then the camera dives through the letters into the wall."""
    if not (t0 <= t < t1): return
    c, a, ox, oy, tw, th = word_img(text, 300, 'Black', INK, False)
    k = out_expo(seg(t, t0, t0 + 0.4)); dive = inout_quint(seg(t, t1 - 0.6, t1)); s = lerp(1.25, 1.0, k) * (1 + 18 * dive ** 2)
    fit = min(1.0, U(1800) / tw); s *= fit
    cxw, cyw = ox + tw * lerp(0.5, 0.555, dive), oy + th * 0.5              # dive towards the gap in the middle of the word
    M = np.float32([[s, 0, U(960) - cxw * s], [0, s, U(540) - cyw * s]])
    m = cv2.warpAffine(a, M, (RW, RH), flags=cv2.INTER_LINEAR)
    full = smooth(seg(t, t1 - 0.6, t1 - 0.3)); m0 = m                          # the letters show the wall itself before they grow huge
    sh = cv2.GaussianBlur(shift_down(m0, int(U(14))), (0, 0), U(14))[..., None] * 0.22 * (1 - full)
    edge = np.clip(cv2.dilate(m0, np.ones((max(3, int(U(5))), max(3, int(U(5)))), np.uint8)) - m0, 0, 1)[..., None] * (1 - full)
    m = np.maximum(m0, smooth(seg(t, t1 - 0.25, t1)))[..., None]
    bg = (background(t) * 0.97 + 0.03) * (1 - sh)
    strip = background(t).copy(); x = 960 - 1500 - 260 * (t - t0)              # a colourful strip of projects scrolls inside the letters
    for n in ['trip', 'music', 'pay', 'analytics', 'recipe', 'store', 'trip', 'music']:
        put_tile(strip, n, x, 300, x + 600, 780, radius=4, shadow=0); x += 610
    inner = strip * (1 - full) + cv * full
    cv[:] = bg * (1 - m) + inner * m
    cv[:] = cv * (1 - edge * 0.9) + np.array(INK, np.float32) / 255 * edge * 0.9


ALL9 = ['pay', 'trip', 'music', 'support', 'app_full', 'store', 'recipe', 'reviews', 'analytics']
CUTS = [(beat(33), 'pay'), (beat(35), 'support'), (beat(37), 'store'), (beat(39), 'phones'),
        (beat(41), 'trip'), (beat(41.5), 'music'), (beat(42), 'grid4'), (beat(42.5), 'analytics'), (beat(43), 'recipe'), (beat(43.5), 'grid9')]
CUTS = [(msnap(c + OPEN + 18 * 0.417321) - OPEN - 18 * 0.417321, w) for c, w in CUTS]   # every cut on the music's half-beat grid

def sc_flash(cv, t):
    cur = None
    for i, (t0, what) in enumerate(CUTS):
        if t >= t0: cur = (i, t0, what)
    if cur is None: return
    i, t0, what = cur
    if what == 'pay': shot_single(cv, t, t0, 'lap_pay', 1560, cy=560, ry0=-14, push=260)
    elif what == 'support': shot_single(cv, t, t0, 'support', 1400, rx0=22)
    elif what == 'store': shot_single(cv, t, t0, 'lap_store', 1560, cy=560, ry0=16, push=-300)
    elif what == 'phones': shot_phones(cv, t, t0)
    elif what in ('trip', 'analytics'): shot_single(cv, t, t0, 'lap_' + what, 1700, cy=560, push=(140 if i % 2 else -140))
    elif what in ('music', 'recipe'): shot_single(cv, t, t0, what, 1640, push=(140 if i % 2 else -140))
    elif what == 'grid4': shot_grid(cv, t, t0, ['recipe', 'analytics', 'reviews', 'trip'], 2, 2, stagger=0.02)
    elif what == 'grid9':                                               # the wall: nine projects, slowly backing away
        z = lerp(1.0, 0.8, inout_cubic(seg(t, t0 + 0.4, T['wall'] + 1.0))) * lerp(1.45, 1.0, inout_cubic(seg(t, T['wall'] + 0.55, T['wall'] + 1.15))); out = inout_cubic(seg(t, T['big'] - 0.35, T['big'] + 0.25))
        if out < 1:
            sk = 1 - 0.45 * out; z = z * (1 + 1.3 * out) / sk          # cards fly outwards, shrinking, to make room
            shot_grid(cv, t, t0, ALL9, 3, 3, stagger=0.025, zoom=z, size_k=sk, alpha=1 - smooth(out))
        type_fill(cv, t, 'ANYTHING.', T['wall'] - 0.05, T['wall'] + 1.25)
        a = smooth(seg(t, T['wall'] + 1.15, T['wall'] + 1.45)) * (1 - smooth(seg(t, T['big'] - 0.45, T['big'] - 0.1)))
        if a > 0:                                                       # the grid frosts over: the words sit on calm glass
            frost(cv, 0.92 * a); glow_plate(cv, 960, 540, 1500, 420, 0.55 * a)
        if t >= T['wall'] + 1.2:
            slam(cv, t, [('Whatever', False, T['wall'] + 1.25), ('you', False, T['wall'] + 1.37), ('build.', True, T['wall'] + 1.49)], 540, size=112, t_out=T['big'] - 0.1, frm=1.25)
    if what != 'grid9' or t < t0 + 0.05:                                # a quick white flash on every cut
        f = 1 - smooth(seg(t, t0, t0 + 0.12))
        if f > 0: cv[:] = cv * (1 - 0.35 * f) + 0.35 * f


# ================================================================ 4. the large project (33.6 - 50.6)
GN = ['web', 'payments', 'mobile', 'auth', 'data', 'ml', 'search', 'platform']
GCOL = [(64, 140, 230), (109, 93, 252), (52, 180, 190), (230, 120, 70), (40, 160, 106), (200, 90, 170), (220, 170, 40), (110, 120, 140)]
VOC = {'web': 'Landing Checkout Dashboard Settings Profile Router Theme Forms Cart Search-UI Onboarding Pricing Docs Blog Emails Analytics-UI Navbar Modals Tables Charts SEO Sitemap i18n Toasts',
       'payments': 'Auth Payments-API Web-app Ledger-DB Stripe src tests Refunds Cards Webhooks Invoices Fraud Payouts Currency Receipts Disputes Tax Subscriptions Coupons Wallet Reports Audit Retry Ledger-sync',
       'mobile': 'iOS-app Android-app Push Offline-sync Camera Deep-links Biometrics Widgets Onboarding Settings Feed Chat Maps Uploads Cache Crash-reports Themes Payments-SDK Haptics Store-kit Share Contacts Calendar Wallet',
       'auth': 'Login Signup OAuth SSO MFA Sessions Tokens Roles Permissions Audit-log Password-reset Invites Teams Orgs API-keys Rate-limiter Captcha Devices Consent Webhooks SCIM Directory Policies Secrets',
       'data': 'Ingest Events Warehouse ETL Schemas Pipelines Backfill Quality CDC Streams Lake Catalog Lineage Exports Dashboards Metrics Cohorts Funnels Retention Alerts Jobs Scheduler Snapshots Archive',
       'ml': 'Embeddings Ranker Recommender Features Training Eval Inference Vector-DB Prompts Guardrails Classifier Forecast Anomaly Labels Datasets Registry Serving A-B-tests Monitoring Drift Tokenizer Fine-tune Agents Cache',
       'search': 'Indexer Query Autocomplete Facets Synonyms Ranking Spellcheck Crawler Shards Replicas Highlight Filters Geo Suggest Logs Relevance Boosts Snippets Analyzer Cache Reindex Stopwords Stemmer Vectors',
       'platform': 'Gateway Config Secrets Queue Cron Storage CDN Logging Tracing Metrics Alerts Deploy CI Containers Cluster DNS TLS Backups Billing-infra Feature-flags Service-mesh Load-balancer Health Cost'}
BW, BH, GX, GY = 190, 110, 224, 140                                    # block size and pitch (world units)
GW, GH = 6 * GX, 6 * GY + 80                                           # a group: 6 x 6 grid plus a header
PITCH_X, PITCH_Y = GW + 160, GH + 160
WORLD_W, WORLD_H = 4 * GW + 3 * 160, 2 * GH + 160

def group_origin(g): return (g % 4) * PITCH_X - WORLD_W / 2, (g // 4) * PITCH_Y - WORLD_H / 2

def _make_board():
    r = np.random.default_rng(21); blocks = []; edges = []
    for g, n in enumerate(GN):
        gx, gy = group_origin(g); names = VOC[n].split(); cells = [(c, rr) for rr in range(6) for c in range(6)]
        keep = [cl for cl in cells if r.random() < 0.86 or n == 'payments']
        base = len(blocks)
        for j, (c, rr) in enumerate(keep):
            nm = names[j % len(names)].replace('-', ' ') if j < len(names) else names[j % len(names)].replace('-', ' ') + ' ' + str(j // len(names) + 1)
            blocks.append(dict(g=g, x=gx + c * GX + (GX - BW) / 2, y=gy + 80 + rr * GY + (GY - BH) / 2, name=nm, c=c, r=rr))
        idx = {(blocks[k]['c'], blocks[k]['r']): k for k in range(base, len(blocks))}
        for (c, rr), k in idx.items():
            for dc, dr in ((1, 0), (0, 1)):
                if (c + dc, rr + dr) in idx and r.random() < 0.42: edges.append((k, idx[(c + dc, rr + dr)]))
    order = r.permutation(len(blocks)); ap = np.empty(len(blocks))
    for rank, k in enumerate(order): ap[k] = 34.2 + 4.2 * rank / len(blocks)
    for k, b in enumerate(blocks):
        b['ap'] = 33.0 if b['g'] == 1 else ap[k]
    cross = []
    for _ in range(14):
        a, b2 = r.integers(0, len(blocks), 2)
        if blocks[a]['g'] != blocks[b2]['g']: cross.append((int(a), int(b2)))
    return blocks, edges, cross
BLOCKS, EDGES, CROSS = _make_board()
REGION = [0, 0, 1, 1, 2, 2, 3, 3]                                      # groups -> regions (pairs side by side)
RCOL = [(109, 93, 252), (52, 150, 220), (40, 160, 106), (230, 120, 70)]
RNAME = ['Product', 'Mobile & identity', 'Data & ML', 'Platform']
PEOPLE = [('Maya', 'London', 'Can edit', (51.5, -0.1), (470, 300)), ('Kenji', 'Tokyo', 'Can edit', (35.7, 139.7), (1530, 290)),
          ('Lucía', 'São Paulo', 'Can review', (-23.5, -46.6), (420, 790)), ('Arjun', 'Bengaluru', 'View only', (12.97, 77.6), (1520, 800))]
ACCESS_COL = {'Can edit': GREEN, 'Can review': (52, 150, 220), 'View only': GREY}

def region_bounds(r):
    g0, g1 = [g for g in range(8) if REGION[g] == r]; x0, y0 = group_origin(g0); x1, y1 = group_origin(g1)
    return x0 - 60, y0 - 60, x1 + GW + 60, y1 + GH + 40

# agents: three per group, wandering from block to block
_ar = np.random.default_rng(33)
AGENT_LIST = []
for g in range(8):
    gb = [k for k, b in enumerate(BLOCKS) if b['g'] == g]
    for j in range(3):
        path = list(_ar.choice(gb, 40)); legs = list(_ar.uniform(0.55, 1.0, 40)); AGENT_LIST.append((g, path, legs, f'agent-{g * 3 + j + 1:02d}'))

def agent_state(a, t):
    g, path, legs, name = a; u = max(0.0, t - 34.0); acc = 0.0
    for i in range(len(path) - 1):
        if u < acc + legs[i]:
            p = (u - acc) / legs[i]; return path[i], path[i + 1], inout_cubic(clamp(p * 1.3)), p
        acc += legs[i]
    return path[-1], path[-1], 1.0, 1.0


def camera(t):
    """World -> screen (1080p units): (cx, cy) world point at the centre, s screen units per world unit, screen centre."""
    gx, gy = group_origin(1); slot = (gx + GW / 2, gy + GH / 2 + 30); s0 = 1240 / GW; s1 = 1700 / WORLD_W
    z = inout_cubic(seg(t, 34.0, 37.0)); s = math.exp(lerp(math.log(s0), math.log(s1), z))
    cx, cy = lerp(slot[0], 0, z), lerp(slot[1], 0, z); scx = 960
    tr = inout_cubic(seg(t, T['tree'] - 0.2, T['tree'] + 0.8)) * (1 - inout_cubic(seg(t, T['split'] - 0.4, T['split'] + 0.4)))
    s *= lerp(1, 0.8, tr); scx = lerp(960, 640, tr)
    return cx, cy, s, scx


def region_tf(t, r, cam):
    """How region r is moved: (offset_x, offset_y, scale about its own centre) in screen units."""
    cx, cy, s, scx = cam; x0, y0, x1, y1 = region_bounds(r); rcx, rcy = (x0 + x1) / 2, (y0 + y1) / 2
    bx, by = scx + (rcx - cx) * s, 540 + (rcy - cy) * s
    sp = out_back(seg(t, T['split'] + 0.2, T['split'] + 1.0), 1.3) * (1 - inout_cubic(seg(t, T['join'] + 1.1, T['join'] + 1.9)))
    sh = inout_cubic(seg(t, T['share'], T['share'] + 1.1)) * (1 - inout_cubic(seg(t, T['join'], T['join'] + 1.1)))
    sx, sy = [(-1, -1), (1, -1), (-1, 1), (1, 1)][r]; ox, oy, sc = sx * 70 * sp, sy * 60 * sp, 1 - 0.06 * sp
    card_w = 430; ts = card_w / ((x1 - x0) * s); tx, ty = PEOPLE[r][4]
    ox, oy, sc = lerp(ox, tx - bx, sh), lerp(oy, ty - by, sh), lerp(sc, ts, sh)
    return bx, by, ox, oy, sc, sp, sh


def to_screen(t, wx, wy, r, cam, tfs):
    cx, cy, s, scx = cam; bx, by, ox, oy, sc, sp, sh = tfs[r]
    X, Y = scx + (wx - cx) * s, 540 + (wy - cy) * s
    return bx + (X - bx) * sc + ox, by + (Y - by) * sc + oy, s * sc


@lru_cache(None)
def map_dots():
    from global_land_mask import globe
    pts = []
    for lat in np.arange(-54, 76, 2.3):
        for lon in np.arange(-168, 190, 2.3):
            if globe.is_land(lat, lon if lon <= 180 else lon - 360): pts.append((960 + lon / 180 * 700, 900 - (lat + 56) / 134 * 670))
    return pts

def geo(lat, lon): return 960 + lon / 180 * 700, 900 - (lat + 56) / 134 * 670


TREE_WORDS = 'apps services packages libs api handlers models routes jobs workers adapters clients utils schemas migrations fixtures config scripts components hooks views stores tests e2e mocks infra charts terraform docs'.split()
FILE_EXT = ['.py', '.ts', '.tsx', '.sql', '.yaml', '.md', '.go', '.json']
def _make_tree(n=560):
    r = np.random.default_rng(41); rows = [(0, 'nebula-platform/', True)]; depth = 1
    while len(rows) < n:
        if r.random() < 0.38:
            rows.append((depth, f"{r.choice(TREE_WORDS)}/", True)); depth = min(depth + 1, 6)
        else:
            rows.append((depth, f"{r.choice(VOC[GN[r.integers(0, 8)]].split()).lower()}{r.choice(FILE_EXT)}", False))
            if r.random() < 0.25: depth = max(1, depth - int(r.integers(1, 3)))
    return rows
TREE = _make_tree()


def draw_block(d, X, Y, s, b, a, hl=None):
    w, h = BW * s, BH * s; x0, y0 = U(X), U(Y); x1, y1 = U(X + w), U(Y + h); col = GCOL[b['g']]
    if w < 7:
        d.rectangle((x0, y0, x1, y1), fill=tuple(int(lerp(255, c, 0.25)) for c in col) + (int(255 * a),)); return
    d.rounded_rectangle((x0, y0, x1, y1), max(1, int(U(10 * s))), fill=(255, 255, 255, int(255 * a)),
                        outline=(hl if hl else (222, 224, 234)) + (int(255 * a),), width=max(1, int(U((5 if hl else 1.5) * max(s, 0.35)))))
    d.rounded_rectangle((x0, y0, x1, y0 + U(8 * s)), max(1, int(U(4 * s))), fill=col + (int(220 * a),))
    if s > 0.42:
        d.text((x0 + U(14 * s), y0 + U(34 * s)), b['name'], font=fd(U(22 * s)), fill=INK + (int(255 * a),), anchor='lm')
    for j, ww in enumerate((0.7, 0.5)):
        d.rounded_rectangle((x0 + U(14 * s), y0 + U((60 + 18 * j) * s), x0 + U(14 * s) + (w - 28 * s) * ww * SS, y0 + U((68 + 18 * j) * s)), max(1, int(U(3 * s))), fill=(232, 234, 241, int(255 * a)))


def sc_big(cv, t):
    if t < T['big'] - 0.3 or t > END_HIT + 0.2: return
    cam = camera(t); cx, cy, s, scx = cam; tfs = [region_tf(t, r, cam) for r in range(4)]
    fin = 1 - inout_cubic(seg(t, END_HIT - 1.0, END_HIT - 0.2))       # the board gathers into the logo at the end
    shrink = lerp(0.2, 1, fin)
    def SCR(wx, wy, r):
        X, Y, ss = to_screen(t, wx, wy, r, cam, tfs); return 960 + (X - 960) * shrink, 540 + (Y - 540) * shrink, ss * shrink
    vec_pay = smooth(seg(t, 38.0, 39.0)); sp = tfs[0][5]; sh = tfs[0][6]
    # the map, behind everything, while the parts are shared
    mk = smooth(seg(t, T['share'] + 0.2, T['share'] + 1.2)) * (1 - smooth(seg(t, T['join'], T['join'] + 0.8)))
    if mk > 0:
        lay = layer(); d = ImageDraw.Draw(lay); rr = U(3.3)
        for (x, y) in map_dots():
            a = mk * smooth(seg(t, T['share'] + 0.2 + (x / 1920) * 0.6, T['share'] + 0.6 + (x / 1920) * 0.6))
            if a > 0: d.ellipse((U(x) - rr, U(y) - rr, U(x) + rr, U(y) + rr), fill=(196, 190, 238, int(255 * a)))
        comp(cv, lay)
    lay = layer(); d = ImageDraw.Draw(lay)
    # region plates (when split / shared)
    for r in range(4):
        pk = max(tfs[r][5], tfs[r][6]) * fin
        if pk <= 0.01: continue
        x0, y0, x1, y1 = region_bounds(r); X0, Y0, _ = SCR(x0, y0, r); X1, Y1, _ = SCR(x1, y1, r)
        soft_shadow(cv, (U(X0), U(Y0), U(X1), U(Y1)), U(24), 0.13 * clamp(pk))
        d.rounded_rectangle((U(X0), U(Y0), U(X1), U(Y1)), int(U(lerp(30, 16, tfs[r][6]))), fill=tuple(int(lerp(255, c, 0.05)) for c in RCOL[r]) + (int(250 * clamp(pk)),),
                            outline=RCOL[r] + (int(255 * clamp(pk)),), width=max(1, int(U(3))))
        lab = RNAME[r]; f = fd(U(lerp(26, 20, tfs[r][6]))); tw = d.textlength(lab, font=f) + U(36)
        d.rounded_rectangle((U(X0) + U(16), U(Y0) - U(20), U(X0) + U(16) + tw, U(Y0) + U(22)), int(U(21)), fill=RCOL[r] + (int(255 * clamp(pk)),))
        d.text((U(X0) + U(34), U(Y0) + U(1)), lab, font=f, fill=(255, 255, 255, int(255 * clamp(pk))), anchor='lm')
    # connections
    for a_, b_ in EDGES:
        A, B = BLOCKS[a_], BLOCKS[b_]; ta = min(1, smooth(seg(t, max(A['ap'], B['ap']) + 0.2, max(A['ap'], B['ap']) + 0.6)))
        if A['g'] == 1: ta = vec_pay
        if ta <= 0: continue
        r = REGION[A['g']]; X0, Y0, ss = SCR(A['x'] + BW / 2, A['y'] + BH / 2, r); X1, Y1, _ = SCR(B['x'] + BW / 2, B['y'] + BH / 2, r)
        d.line((U(X0), U(Y0), U(X1), U(Y1)), fill=(200, 196, 232, int(255 * ta * fin)), width=max(1, int(U(2.5 * max(ss, 0.3)))))
    ck = (1 - max(sp, sh)) * smooth(seg(t, 38.6, 39.6)) * fin
    if ck > 0:
        for a_, b_ in CROSS:
            A, B = BLOCKS[a_], BLOCKS[b_]; X0, Y0, ss = SCR(A['x'] + BW / 2, A['y'] + BH / 2, REGION[A['g']]); X1, Y1, _ = SCR(B['x'] + BW / 2, B['y'] + BH / 2, REGION[B['g']])
            pts = [(U(lerp(X0, X1, q)), U(lerp(Y0, Y1, q) - math.sin(math.pi * q) * 60)) for q in np.linspace(0, 1, 24)]
            d.line(pts, fill=PURPLE + (int(120 * ck),), width=max(1, int(U(2))), joint='curve')
    # group headers
    for g in range(8):
        gx, gy = group_origin(g); X, Y, ss = SCR(gx, gy, REGION[g]); a = smooth(seg(t, 33.9 + 0.1 * g, 34.4 + 0.1 * g)) * fin * (1 - tfs[REGION[g]][6])
        if g == 1: a *= vec_pay
        if a > 0 and ss > 0.12: d.text((U(X), U(Y + 30 * ss)), GN[g] + '/', font=fd(U(max(10, 40 * ss))), fill=GCOL[g] + (int(255 * a),), anchor='lm')
    # highlights from agents at work
    hl = {}
    if t < T['split']:
        for a in AGENT_LIST:
            fr, to, e, p = agent_state(a, t)
            if p > 0.75: hl[to] = GCOL[a[0]]
    for k, b in enumerate(BLOCKS):
        if b['g'] == 1: a = vec_pay
        else: a = smooth(seg(t, b['ap'], b['ap'] + 0.3))
        if a <= 0: continue
        pop = out_back(seg(t, b['ap'], b['ap'] + 0.35), 1.8) if b['g'] != 1 else 1.0
        X, Y, ss = SCR(b['x'] + BW / 2 * (1 - pop), b['y'] + BH / 2 * (1 - pop), REGION[b['g']])
        draw_block(d, X, Y, ss * pop, b, a * fin, hl.get(k))
    comp(cv, lay)
    # the real app, in its place, until it hands over to the drawn board
    ra = smooth(seg(t, T['big'] - 0.05, T['big'] + 0.5)) * (1 - vec_pay)
    if ra > 0:
        gx, gy = group_origin(1); X, Y, ss = SCR(gx + GW / 2, gy + GH / 2 + 30, 0); w = GW * ss * lerp(0.9, 1, smooth(seg(t, T['big'] - 0.2, T['big'] + 0.5)))
        put_screen(cv, S('app_full', w), X, Y, w, alpha=ra, radius=max(4, 20 * ss / (1240 / GW)), shadow=0.8)
    # overlays: agents' cursors, counters, folder tree, people
    lay = layer(); d = ImageDraw.Draw(lay)
    ag = smooth(seg(t, 34.0, 34.6)) * (1 - smooth(seg(t, T['split'] - 0.4, T['split'])))
    if ag > 0:
        for a in AGENT_LIST:
            fr, to, e, p = agent_state(a, t); A, B = BLOCKS[fr], BLOCKS[to]; r = REGION[a[0]]
            wx, wy = lerp(A['x'], B['x'], e) + BW * 0.7, lerp(A['y'], B['y'], e) + BH * 0.7
            X, Y, ss = SCR(wx, wy, r); col = GCOL[a[0]]; x, y = U(X), U(Y); k = U(1.15)
            poly = [(x, y), (x, y + 22 * k), (x + 6 * k, y + 16 * k), (x + 15 * k, y + 16 * k)]
            d.polygon(poly, fill=col + (int(255 * ag),), outline=(255, 255, 255, int(255 * ag)), width=max(1, int(U(1.5))))
            if ss > 0.22:
                f = ft(U(13), 'SemiBold'); tw = d.textlength(a[3], font=f) + U(14)
                d.rounded_rectangle((x + 12 * k, y + 18 * k, x + 12 * k + tw, y + 18 * k + U(20)), int(U(10)), fill=col + (int(235 * ag),))
                d.text((x + 12 * k + U(7), y + 18 * k + U(10)), a[3], font=f, fill=(255, 255, 255, int(255 * ag)), anchor='lm')
    cka = smooth(seg(t, 34.2, 34.8)) * (1 - smooth(seg(t, T['split'] - 0.5, T['split'])))
    if cka > 0:
        vals = [('agents', int(24 * smooth(seg(t, 34.2, 35.8)))), ('folders', int(418 * smooth(seg(t, 36.6, 39.2)))), ('files', int(3912 * smooth(seg(t, 36.6, 39.6))))]
        x = U(60)
        for lab, v in vals:
            txt = f'{v:,} {lab}'; f = fd(U(26)); tw = d.textlength(txt, font=f) + U(44)
            glass_box(d, x, U(980), x + tw, U(1036), U(28), fill=(255, 255, 255, int(240 * cka)), outline=(226, 222, 255, int(255 * cka)))
            d.text((x + U(22), U(1008)), txt, font=f, fill=INK + (int(255 * cka),), anchor='lm'); x += tw + U(14)
    comp(cv, lay)
    tk = out_quint(seg(t, T['tree'], T['tree'] + 0.7)) * (1 - inout_cubic(seg(t, T['split'] - 0.5, T['split'] + 0.1)))
    if tk > 0: tree_panel(cv, t, tk)
    if tfs[0][6] > 0.02: people(cv, t, tfs)
    ck = out_cubic(seg(t, T['split'] - 0.1, T['split'] + 0.3)) * (1 - smooth(seg(t, T['split'] + 0.35, T['split'] + 0.8)))
    if ck > 0:                                                          # cracks of light along the seams
        lay = layer(); d = ImageDraw.Draw(lay); hx, hy = WORLD_W / 2 * s * ck, WORLD_H / 2 * s * ck; X, Y = scx, 540 + (0 - cy) * s
        for wdt, al in ((14, 70), (5, 160), (2, 255)):
            d.line((U(X - hx), U(Y), U(X + hx), U(Y)), fill=PURPLE + (al,), width=max(1, int(U(wdt))))
            d.line((U(X), U(Y - hy), U(X), U(Y + hy)), fill=PURPLE + (al,), width=max(1, int(U(wdt))))
        comp(cv, lay.filter(ImageFilter.GaussianBlur(U(6)))); comp(cv, lay)


def tree_panel(cv, t, k):
    x0, y0, x1, y1 = 1300 + 600 * (1 - k), 120, 1870 + 600 * (1 - k), 950
    soft_shadow(cv, (U(x0), U(y0), U(x1), U(y1)), U(24), 0.14 * k)
    lay = layer(); d = ImageDraw.Draw(lay); glass_box(d, U(x0), U(y0), U(x1), U(y1), U(24), fill=(255, 255, 255, 248), outline=(226, 228, 238, 255))
    d.text((U(x0 + 28), U(y0 + 40)), 'Files', font=fd(U(26)), fill=INK + (255,), anchor='lm')
    d.text((U(x1 - 28), U(y0 + 40)), f'{int(418 * smooth(seg(t, 36.6, 39.2)))} folders', font=ft(U(18)), fill=GREY + (255,), anchor='rm')
    off = 40 * inout_cubic(seg(t, T['tree'] + 0.3, T['split'] - 0.6)); rh = 30; top = y0 + 80   # a calm, readable scroll
    i0 = int(off); f = ft(U(18), 'Regular'); fb = ft(U(18), 'Medium')
    for i in range(i0, min(len(TREE), i0 + 30)):
        y = top + (i - off) * rh
        if y < top - 4 or y > y1 - 30: continue
        dep, nm, isdir = TREE[i]; x = x0 + 28 + dep * 20
        if isdir: d.rounded_rectangle((U(x), U(y + 6), U(x + 18), U(y + 20)), int(U(3)), fill=(167, 139, 250, 255))
        else: d.rounded_rectangle((U(x + 3), U(y + 4), U(x + 15), U(y + 22)), int(U(2)), outline=(170, 175, 190, 255), width=max(1, int(U(1.5))))
        d.text((U(x + 28), U(y + 13)), nm, font=fb if isdir else f, fill=(INK if isdir else (90, 96, 112)) + (255,), anchor='lm')
    a = np.asarray(lay).astype(np.float32) / 255
    spd = 40 * 1.5 / (T['split'] - 0.9 - T['tree']) * math.sin(math.pi * seg(t, T['tree'] + 0.3, T['split'] - 0.6)) ** 2
    bl = int(U(rh) * spd / FPS * 0.3)
    if bl > 2:                                                          # blur the rows only (keep the panel edge crisp)
        Y0, Y1, X0, X1 = int(U(top)), int(U(y1 - 30)), max(0, int(U(x0))), min(RW, int(U(x1)))
        a[Y0:Y1, X0:X1] = cv2.blur(a[Y0:Y1, X0:X1], (1, bl))
    al = a[..., 3:] * k; cv[:] = cv * (1 - al) + a[..., :3] * al


def people(cv, t, tfs):
    lay = layer(); d = ImageDraw.Draw(lay)
    for r, (nm, city, acc, (lat, lon), (cx, cy)) in enumerate(PEOPLE):
        sh = tfs[r][6]; k = smooth(seg(t, T['share'] + 0.8 + 0.25 * r, T['share'] + 1.4 + 0.25 * r)) * (1 - smooth(seg(t, T['join'] - 0.3, T['join'] + 0.2)))
        if k <= 0: continue
        px, py = geo(lat, lon); x0, y0, x1, y1 = region_bounds(r)
        ch = (y1 - y0) / (x1 - x0) * 430; ey = cy + (ch / 2 + (46 if cy < 540 else 70)) * (1 if cy < 540 else -1)
        lk = out_cubic(seg(t, T['share'] + 1.2 + 0.25 * r, T['share'] + 2.0 + 0.25 * r)) * k
        if lk > 0:                                                      # a dotted arc from the person to their city
            for q in np.linspace(0, lk, int(30 * lk) + 1):
                x = lerp(cx, px, q); y = lerp(ey, py, q) - math.sin(math.pi * q) * 60; rr = U(3)
                d.ellipse((U(x) - rr, U(y) - rr, U(x) + rr, U(y) + rr), fill=RCOL[r] + (int(230 * k),))
            if lk > 0.95:
                pr = U(9); d.ellipse((U(px) - pr, U(py) - pr, U(px) + pr, U(py) + pr), fill=RCOL[r] + (255,), outline=(255, 255, 255, 255), width=max(1, int(U(3))))
                rings(d, px, py, T['share'] + 2.0 + 0.25 * r, t, n=1, rmax=46, col=RCOL[r], width=2.5)
                rings(d, px, py, T['share'] + 3.4 + 0.25 * r, t, n=1, rmax=46, col=RCOL[r], width=2.5)
        # the person chip
        s = 0.8 + 0.2 * out_back(k, 1.6); f1, f2 = fd(U(24 * s)), ft(U(17 * s)); fa = ft(U(16 * s), 'SemiBold')
        label = f'{nm} · {city}'; w = max(d.textlength(label, font=f1), d.textlength(acc, font=fa) + U(30)) + U(100 * s); h = U(70 * s)
        X0, Y0 = U(cx) - w / 2, U(ey) - h / 2
        glass_box(d, X0, Y0, X0 + w, Y0 + h, h / 2, fill=(255, 255, 255, int(250 * k)), outline=RCOL[r] + (int(255 * k),))
        ar = h * 0.36; ax = X0 + h / 2; d.ellipse((ax - ar, U(ey) - ar, ax + ar, U(ey) + ar), fill=RCOL[r] + (int(255 * k),))
        d.text((ax, U(ey)), nm[0], font=fd(ar * 1.1), fill=(255, 255, 255, int(255 * k)), anchor='mm')
        d.text((ax + ar + U(14 * s), U(ey) - U(13 * s)), label, font=f1, fill=INK + (int(255 * k),), anchor='lm')
        ac = ACCESS_COL[acc]; tw = d.textlength(acc, font=fa) + U(22 * s); bx = ax + ar + U(14 * s); by = U(ey) + U(15 * s)
        d.rounded_rectangle((bx, by - U(12 * s), bx + tw, by + U(12 * s)), int(U(12 * s)), fill=tuple(int(lerp(255, c, 0.14)) for c in ac) + (int(255 * k),))
        d.text((bx + U(11 * s), by), acc, font=fa, fill=ac + (int(255 * k),), anchor='lm')
    comp(cv, lay)


def sc_big_words(cv, t):
    words(cv, t, [('And', False, 33.8), ('when', False, 33.95), ('it', False, 34.1), ('grows…', True, 34.25)], 95, size=72, t_out=35.5)
    words(cv, t, [('dozens', False, 35.6), ('of', False, 35.75), ('agents,', True, 35.9)], 95, size=72, t_out=37.0)
    words(cv, t, [('hundreds', False, 37.05), ('of', False, 37.2), ('folders,', True, 37.35)], 70, size=64, t_out=38.4, align='left', x=110)
    words(cv, t, [('still', False, 38.5), ('reliable.', True, 38.7)], 70, size=64, t_out=39.7, align='left', x=110)
    words(cv, t, [('easy', False, 39.75), ('to', False, 39.9), ('maintain.', True, 40.05)], 70, size=64, t_out=40.8, align='left', x=110)
    slam(cv, t, [('Split', False, T['split'] + 0.1), ('it', False, T['split'] + 0.25), ('up.', True, T['split'] + 0.4)], 92, size=84, t_out=T['share'] - 0.1, frm=1.5)
    words(cv, t, [('Share', False, T['share'] + 0.1), ('each', False, T['share'] + 0.25), ('part,', False, T['share'] + 0.4), ('anywhere.', True, T['share'] + 1.9)], 92, size=72, t_out=T['join'] - 0.1)
    slam(cv, t, [('Built', False, T['join'] + 0.2), ('together.', True, T['join'] + 0.4)], 92, size=84, t_out=T['join'] + 1.5, frm=1.3)
    words(cv, t, [('Understood', True, T['join'] + 1.6), ('by', False, T['join'] + 1.8), ('everyone.', False, T['join'] + 1.95)], 92, size=76, t_out=END_HIT - 0.9)


# ================================================================ 5. end card
def sc_end(cv, t):
    lay = layer(); d = ImageDraw.Draw(lay); rings(d, 960, 400, END_HIT, t, n=3, rmax=1100); comp(cv, lay)
    k = out_back(seg(t, END_HIT - 0.2, END_HIT + 0.45), 1.4); a = smooth(seg(t, END_HIT - 0.2, END_HIT + 0.05))
    if a <= 0: return
    lw = int(U(190) * max(0.05, k)); lg = LOGO.resize((lw, int(lw * LOGO.height / LOGO.width)), Image.LANCZOS)
    arr = np.asarray(lg).astype(np.float32) / 255
    blit(cv, arr[..., :3], arr[..., 3], U(960) - lw / 2, U(400) - arr.shape[0] / 2, a)
    slam(cv, t, [('Plovane', False, END_HIT + 0.1)], 600, size=120, frm=1.3)
    words(cv, t, [('Code', False, END_HIT + 0.55), ('with', False, END_HIT + 0.85), ('AI,', True, END_HIT + 1.05), ('confidently.', True, END_HIT + 1.55)], 730, size=54, weight='Medium')


# ================================================================ 2b. the diagram Atlas builds, in layers, with live signals (inserted at 25.0, LD long)
L0 = 25.0; LD0 = 10 * BEAT; LDS = 18 * MB; LD = 24 * MB; LDO = LDS   # LD: the layers scene; LDO: how much later the old timeline runs
#                                              # everything after L0 runs LD later
BW_, BH_ = 1700, 1000                                                   # board space
LBLK = {'web': ('Web app', 'web/ · 42 files', 100, 170), 'pay': ('Payments API', 'payments/ · 61 files', 700, 170),
        'auth': ('Auth', 'auth/ · 23 files', 1300, 170), 'ref': ('Refunds worker', 'refunds/ · 18 files', 100, 640),
        'ledger': ('Ledger DB', 'ledger/ · 15 files', 1300, 640), 'stripe': ('Stripe', 'external service', 700, 640)}
LW, LH = 300, 190
LARROWS = [('web', 'pay', 'POST /charge', True), ('pay', 'auth', 'GET /session', True), ('pay', 'ledger', 'INSERT entry', True),
           ('pay', 'stripe', 'charge card', True), ('web', 'ref', 'POST /refunds', True), ('ref', 'stripe', 'POST /refunds', False)]
LAYERS = [('Whiteboard', INK), ('API endpoints', (40, 140, 230)), ('Agent access', PURPLE), ('Test health', GREEN), ('Cyber security', (227, 116, 0))]   # the app's own overlay names
FAIL_AT = 1.9                                                           # scene time (u) the refunds call turns red
H0, H1 = 1.6, 3.4                                                       # the exploded hold, in scene time; real time stretches it to fill LD
def u_of(ur):
    E = LD - LDS                                                        # the extra time goes to the exploded hold
    if ur < H0: return ur
    if ur < H1 + E: return H0 + (ur - H0) * (H1 - H0) / (H1 - H0 + E)
    return ur - E
def ur_of(u):
    E = LD - LDS
    if u < H0: return u
    if u < H1: return H0 + (u - H0) * (H1 - H0 + E) / (H1 - H0)
    return u + E
FAIL_UR = ur_of(FAIL_AT)

def _edge(a, b):
    ax, ay = LBLK[a][2] + LW / 2, LBLK[a][3] + LH / 2; bx, by = LBLK[b][2] + LW / 2, LBLK[b][3] + LH / 2
    if abs(ax - bx) > abs(ay - by): s = 1 if bx > ax else -1; return (ax + s * LW / 2, ay), (bx - s * LW / 2, by)
    s = 1 if by > ay else -1; return (ax, ay + s * LH / 2), (bx, by - s * LH / 2)

def _plate(d, q, i, a, hi=0.0):
    name, col = LAYERS[i]
    if i == 0: d.rounded_rectangle((0, 0, BW_ * q, BH_ * q), int(40 * q), fill=(255, 255, 255, int(250 * a)), outline=(222, 224, 236, int(255 * a)), width=int(3 * q))
    else: d.rounded_rectangle((0, 0, BW_ * q, BH_ * q), int(40 * q), fill=col + (int((16 + 34 * hi) * a),), outline=col + (int((150 + 105 * hi) * a),), width=int((4 + 4 * hi) * q))
    f = fd(30 * q, 'SemiBold'); tw = d.textlength(name, font=f)
    d.rounded_rectangle((40 * q, 30 * q, 40 * q + tw + 70 * q, 92 * q), int(31 * q), fill=col + (int(235 * a),))
    d.text((75 * q, 61 * q), name, font=f, fill=(255, 255, 255, int(255 * a)), anchor='lm')

def _layer_img(i, u, a=1.0, plate=True, ua=None, hi=0.0):
    """One layer of the board as an RGBA image (board space times q)."""
    q = SS * 0.75; im = Image.new('RGBA', (int(BW_ * q), int(BH_ * q)), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    if plate: _plate(d, q, i, a, hi)
    ua = u if ua is None else ua
    fail = smooth(seg(u, FAIL_AT, FAIL_AT + 0.2)); blink = 0.8 + 0.2 * math.cos((ua - FAIL_UR) * 14) if u > FAIL_AT else 1
    if i == 0:                                                          # cards and folders
        for k, (name, sub, x, y) in LBLK.items():
            d.rounded_rectangle((x * q, y * q, (x + LW) * q, (y + LH) * q), int(24 * q), fill=(255, 255, 255, int(255 * a)), outline=(214, 216, 230, int(255 * a)), width=int(3 * q))
            d.text(((x + 28) * q, (y + 62) * q), name, font=fd(34 * q, 'SemiBold'), fill=INK + (int(255 * a),), anchor='lm')
            d.text(((x + 28) * q, (y + 108) * q), sub, font=ft(22 * q), fill=GREY + (int(255 * a),), anchor='lm')
            for j in range(4): d.rounded_rectangle(((x + 28 + j * 62) * q, (y + 140) * q, (x + 80 + j * 62) * q, (y + 156) * q), int(8 * q), fill=(232, 233, 242, int(255 * a)))
    elif i == 1:                                                        # API arrows with traffic, one fails
        for k_, (s_, e_, lab, ok) in enumerate(LARROWS):
            (x0, y0), (x1, y1) = _edge(s_, e_); col = (40, 160, 106) if ok else tuple(int(lerp(c0, c1, fail)) for c0, c1 in zip((40, 160, 106), (217, 48, 37)))
            aa = a * (blink if not ok else 1)
            dp = out_cubic(clamp((ua - 0.15 - 0.1 * k_) / 0.4))            # Atlas draws each arrow, block to block
            if dp <= 0: continue
            hx, hy = lerp(x0, x1, dp), lerp(y0, y1, dp)
            d.line((x0 * q, y0 * q, hx * q, hy * q), fill=col + (int(255 * aa),), width=int(7 * q))
            if dp < 1:                                                  # the pen: a bright head while it draws
                for rr, al in ((26, 50), (15, 110), (8, 255)):
                    d.ellipse(((hx - rr) * q, (hy - rr) * q, (hx + rr) * q, (hy + rr) * q), fill=((255, 255, 255) if rr == 8 else col) + (int(al * a),))
                continue
            ang = math.atan2(y1 - y0, x1 - x0); h = 26 * q
            d.polygon([(x1 * q, y1 * q), (x1 * q - h * math.cos(ang - 0.45), y1 * q - h * math.sin(ang - 0.45)), (x1 * q - h * math.cos(ang + 0.45), y1 * q - h * math.sin(ang + 0.45))], fill=col + (int(255 * aa),))
            for j in range(3):                                          # request dots
                p = (ua * 0.9 + j / 3) % 1
                if not ok and fail > 0.5 and p > 0.55: continue         # failing requests stop half way
                px, py = lerp(x0, x1, p) * q, lerp(y0, y1, p) * q; r = 9 * q
                d.ellipse((px - r, py - r, px + r, py + r), fill=(255, 255, 255, int(255 * a)), outline=col + (int(255 * a),), width=int(4 * q))
            if not ok and fail > 0:                                     # an alarm ring where the request stopped
                for j in range(2):
                    pp = ((ua - FAIL_UR) * 1.1 + j / 2) % 1; rr = (14 + 70 * pp) * q; px, py = lerp(x0, x1, 0.55) * q, lerp(y0, y1, 0.55) * q
                    d.ellipse((px - rr, py - rr, px + rr, py + rr), outline=RED + (int(230 * (1 - pp) * a * fail),), width=int(5 * q))
            mx, my = (x0 + x1) / 2, (y0 + y1) / 2; tag = (f'✓ 200 · {lab}' if ok or fail < 0.5 else f'✗ 500 · {lab}')
            f = ft(21 * q, 'SemiBold'); tw = d.textlength(tag, font=f); oy = (-34 if ok else 40) if abs(y1 - y0) < 5 else 0; ox = 0 if abs(y1 - y0) < 5 else tw / q / 2 + 20
            d.rounded_rectangle(((mx + ox) * q - tw / 2 - 16 * q, (my + oy - 20) * q, (mx + ox) * q + tw / 2 + 16 * q, (my + oy + 20) * q), int(20 * q), fill=col + (int(240 * aa),))
            d.text(((mx + ox) * q, (my + oy) * q), tag, font=f, fill=(255, 255, 255, int(255 * aa)), anchor='mm')
    elif i == 2:                                                        # agents working: progress bars
        for k, agent, n, col, t0 in [('ref', 'refund-agent', 18, (62, 200, 210), 0.3), ('pay', 'reviewer', 61, (64, 140, 230), 0.6), ('ledger', 'test-writer', 15, (60, 190, 120), 0.9)]:
            x, y = LBLK[k][2], LBLK[k][3]; p = clamp((ua - t0) / 4.6) ** 0.8; done = int(round(p * n))
            d.rounded_rectangle(((x - 6) * q, (y - 58) * q, (x + LW + 6) * q, (y - 8) * q), int(25 * q), fill=(255, 255, 255, int(245 * a)), outline=col + (int(255 * a),), width=int(3 * q))
            d.ellipse(((x + 14) * q, (y - 42) * q, (x + 32) * q, (y - 24) * q), fill=col + (int(255 * a * (0.6 + 0.4 * math.sin(ua * 9))),))
            d.text(((x + 44) * q, (y - 33) * q), f'{agent} · {done}/{n} files', font=ft(20 * q, 'SemiBold'), fill=INK + (int(255 * a),), anchor='lm')
            d.rounded_rectangle(((x + 28) * q, (y + 172) * q, (x + LW - 28) * q, (y + 180) * q), int(4 * q), fill=(230, 230, 240, int(255 * a)))
            d.rounded_rectangle(((x + 28) * q, (y + 172) * q, (x + 28 + (LW - 56) * max(0.03, p)) * q, (y + 180) * q), int(4 * q), fill=col + (int(255 * a),))
    elif i == 3:                                                        # tests: fill and counts
        for k, txt, ok in [('web', '38 passing', True), ('pay', '52 passing', True), ('auth', '19 passing', True), ('ledger', '12 passing', True), ('ref', '2 failing', False)]:
            x, y = LBLK[k][2], LBLK[k][3]; col = GREEN if ok else RED
            d.rounded_rectangle((x * q, y * q, (x + LW) * q, (y + LH) * q), int(24 * q), fill=col + (int(30 * a),), outline=col + (int(200 * a),), width=int(4 * q))
            f = ft(20 * q, 'SemiBold'); tw = d.textlength(('✓ ' if ok else '✗ ') + txt, font=f)
            d.rounded_rectangle(((x + LW) * q - tw - 44 * q, (y + 16) * q, (x + LW - 14) * q, (y + 50) * q), int(17 * q), fill=col + (int(255 * a),))
            d.text(((x + LW) * q - tw / 2 - 29 * q, (y + 33) * q), ('✓ ' if ok else '✗ ') + txt, font=f, fill=(255, 255, 255, int(255 * a)), anchor='mm')
    elif i == 4:                                                        # security: a border and a badge
        x, y = LBLK['auth'][2], LBLK['auth'][3]; col = LAYERS[4][1]
        d.rounded_rectangle(((x - 10) * q, (y - 10) * q, (x + LW + 10) * q, (y + LH + 10) * q), int(30 * q), outline=col + (int(255 * a),), width=int(6 * q))
        f = ft(20 * q, 'SemiBold'); tag = '⚠ 3 failed logins · blocked'; tw = d.textlength(tag, font=f)
        d.rounded_rectangle(((x + LW / 2) * q - tw / 2 - 18 * q, (y + LH + 18) * q, (x + LW / 2) * q + tw / 2 + 18 * q, (y + LH + 58) * q), int(20 * q), fill=col + (int(250 * a),))
        d.text(((x + LW / 2) * q, (y + LH + 38) * q), tag, font=f, fill=(255, 255, 255, int(255 * a)), anchor='mm')
    return np.asarray(im).astype(np.float32) / 255


SPOT = [None, ('Endpoints', 'Every call, live: green when it works, red when it fails'),
        ('Agent access', 'What each agent can touch, and what it is doing'),
        ('Test health', 'What is tested, what passes, what fails'),
        ('Security', 'Attacks and weak spots, flagged as they happen')]
def spot(u, i):
    st = H0 + 0.02 + (H1 - H0) / 4 * (i - 1); ln = (H1 - H0) / 4
    return smooth(seg(u, st, st + 0.07)) * (1 - smooth(seg(u, st + ln - 0.02, st + ln + 0.05)))

def spot_caption(cv, u):
    for i in range(1, 5):
        k = spot(u, i)
        if k <= 0.01: continue
        name, sub = SPOT[i]; col = LAYERS[i][1]; lay = layer(); d = ImageDraw.Draw(lay)
        f1, f2 = fd(U(28), 'SemiBold'), ft(U(24)); w1 = d.textlength(name, font=f1); w2 = d.textlength(sub, font=f2)
        tw = w1 + w2 + U(100); x0 = U(960) - tw / 2; y = U(178) + U(12) * (1 - k); A = int(255 * k)
        d.rounded_rectangle((x0, y - U(30), x0 + tw, y + U(30)), int(U(30)), fill=(255, 255, 255, int(245 * k)), outline=col + (A,), width=int(U(2)))
        d.ellipse((x0 + U(22), y - U(8), x0 + U(38), y + U(8)), fill=col + (A,))
        d.text((x0 + U(52), y), name, font=f1, fill=col + (A,), anchor='lm')
        d.text((x0 + U(72) + w1, y), sub, font=f2, fill=INK + (A,), anchor='lm')
        comp(cv, lay)


def sc_layers(cv, t):
    ur = t - L0
    if ur < 0 or ur > LD: return
    u = u_of(ur); tl = L0 + u                                           # scene time (keyframes, words) and real time (motion)
    enter = out_expo(seg(u, 0.0, 0.6)); ex = inout_cubic(seg(u, 0.6, 1.5)) * (1 - inout_cubic(seg(u, 3.5, 4.3)))   # explode, then collapse
    push = inout_cubic(seg(u, 4.3, 5.0)); leave = inout_cubic(seg(u, LDS - 0.35, LDS))
    rx = 56 * ex; rz = -24 * ex + 8 * ex * math.sin(ur * 0.4); sep = 105 * ex
    w = lerp(1250, lerp(1060, 1160, smooth(seg(u, H0, H0 + 0.3)) * (1 - smooth(seg(u, H1 - 0.2, H1)))), ex) * lerp(1.0, 2.1, push) * lerp(1, 1.6, leave)
    cx = lerp(1500, 960, enter) + push * (300 * w / BW_); cy0 = lerp(590, 800, ex) + push * (470 - 590 - 235 * w / BW_)
    n_on = [smooth(seg(u, 0.75 + 0.18 * i, 1.05 + 0.18 * i)) if i > 1 else 1 for i in range(5)]
    sp = [0] + [spot(u, i) for i in range(1, 5)]; anys = max(sp)        # one layer at a time comes forward
    for i in range(5):
        if i and n_on[i] <= 0 and ex > 0.5: continue
        a = (n_on[i] if ex > 0.02 else 1.0) * (1 - leave)
        if i > 1 and u < 0.75: continue
        src = _layer_img(i, u, 1.0, plate=(i == 0 or ex > 0.05), ua=ur, hi=sp[i])
        a *= (1 - 0.25 * anys) if i == 0 else lerp(1, 0.25 + 0.75 * sp[i], anys)
        put_screen(cv, src, cx, cy0 - sep * i - 40 * sp[i], w, alpha=a * (1 if i == 0 else lerp(1, 0.97, ex)), rx=rx, rz=rz, radius=30 * w / 1250,
                   shadow=(1.0 if i == 0 else 0.6 * ex), border=False)
    # zoom into the failing block: the file opens as plain-English pieces, each with a summary
    dk = inout_cubic(seg(u, 5.0, 5.6))
    if dk > 0:
        frost(cv, 0.85 * dk * (1 - leave))
        sx = lambda bx: cx + (bx - BW_ / 2) * w / BW_; sy = lambda by: cy0 + (by - BH_ / 2) * w / BW_
        rx0, ry0, rx1, ry1 = sx(100), sy(640), sx(400), sy(830)
        gk = 1 + 0.25 * leave
        X0, Y0, X1, Y1 = [lerp(a_, b_, dk) for a_, b_ in zip((rx0, ry0, rx1, ry1), (330, 150, 1590, 1015))]
        X0, X1 = 960 + (X0 - 960) * gk, 960 + (X1 - 960) * gk; Y0, Y1 = 580 + (Y0 - 580) * gk, 580 + (Y1 - 580) * gk
        pa = 1 - leave; lay = layer(); d = ImageDraw.Draw(lay)
        soft_shadow(cv, (U(X0), U(Y0), U(X1), U(Y1)), U(30), 0.2 * pa)
        d.rounded_rectangle((U(X0), U(Y0), U(X1), U(Y1)), int(U(lerp(24, 32, dk))), fill=(255, 255, 255, int(252 * pa * smooth(dk / 0.35))),
                            outline=tuple(int(lerp(c0, c1, dk)) for c0, c1 in zip(RED, (226, 222, 255))) + (int(255 * pa),), width=int(U(3)))
        ca = smooth(seg(u, 5.12, 5.4)) * pa
        if ca > 0:
            A = lambda v=1.0: int(255 * ca * v)
            d.text((U(X0 + 44), U(Y0 + 56)), 'Refunds worker', font=fd(U(26), 'Medium'), fill=GREY + (A(),), anchor='lm')
            tw = d.textlength('Refunds worker', font=fd(U(26), 'Medium'))
            d.text((U(X0 + 44) + tw + U(14), U(Y0 + 56)), '›  client.py', font=fd(U(30), 'SemiBold'), fill=INK + (A(),), anchor='lm')
            chip = 'Plain English · 4 parts'; f = ft(U(20), 'SemiBold'); cw = d.textlength(chip, font=f)
            d.rounded_rectangle((U(X1 - 44) - cw - U(36), U(Y0 + 36), U(X1 - 44), U(Y0 + 76)), int(U(20)), fill=mixw(PURPLE, 0.12) + (A(),), outline=PURPLE + (A(),), width=int(U(2)))
            d.text((U(X1 - 44) - cw / 2 - U(18), U(Y0 + 56)), chip, font=f, fill=PURPLE + (A(),), anchor='mm')
            PIECES = [('Set up the Stripe client', 'Reads the key from the environment and opens a session.', 'lines 1-18', (62, 200, 210)),
                      ('Build the refund request', 'Takes an order and works out how much to give back.', 'lines 19-36', (64, 140, 230)),
                      ('Send it to Stripe', 'Posts the refund. Sends dollars, but Stripe expects cents.', 'lines 37-52', RED),
                      ('Retry and record', 'Retries twice on a timeout, then writes the result to the ledger.', 'lines 53-80', (60, 190, 120))]
            grow = out_cubic(seg(u, 6.15, 6.55)); H, G = 140, 14; py = Y0 + 104
            for j, (title, summ, lines, col) in enumerate(PIECES):
                k2 = out_quint(seg(u, 5.2 + 0.11 * j, 5.65 + 0.11 * j)); bad = j == 2
                if k2 <= 0: py += H + G; continue
                h = H + (100 * grow if bad else 0); oy = 30 * (1 - k2); a2 = k2
                badk = smooth(seg(u, 5.95, 6.2)) if bad else 0
                d.rounded_rectangle((U(X0 + 40), U(py + oy), U(X1 - 40), U(py + oy + h)), int(U(18)),
                                    fill=(mixw(RED, 0.07 * badk) + (A(a2),)) if bad and badk > 0 else (248, 248, 252, A(a2)),
                                    outline=(RED + (A(a2),)) if bad and badk > 0.3 else (228, 230, 240, A(a2)), width=int(U(2)))
                d.rounded_rectangle((U(X0 + 40), U(py + oy), U(X0 + 50), U(py + oy + h)), int(U(5)), fill=col + (A(a2),))
                d.text((U(X0 + 76), U(py + oy + 46)), title, font=fd(U(28), 'SemiBold'), fill=INK + (A(a2),), anchor='lm')
                d.text((U(X0 + 76), U(py + oy + 92)), summ, font=ft(U(22)), fill=GREY + (A(a2),), anchor='lm')
                d.text((U(X1 - 70), U(py + oy + 46)), lines, font=MONO(U(19)), fill=GREY + (A(a2),), anchor='rm')
                if j in REUSED:                                         # the parts Plovane assembled from the library
                    tw = d.textlength(title, font=fd(U(28), 'SemiBold')); f = ft(U(19), 'SemiBold'); tag = 'Reused · verified'; gw = d.textlength(tag, font=f)
                    bx = U(X0 + 92) + tw
                    d.rounded_rectangle((bx, U(py + oy + 28), bx + gw + U(30), U(py + oy + 64)), int(U(18)), fill=mixw(GREEN, 0.12) + (A(a2),), outline=GREEN + (A(a2),), width=int(U(2)))
                    d.text((bx + U(15) + gw / 2, U(py + oy + 46)), tag, font=f, fill=GREEN + (A(a2),), anchor='mm')
                if bad and badk > 0:
                    tw = d.textlength(title, font=fd(U(28), 'SemiBold')); f = ft(U(19), 'SemiBold'); tag = '✗ failing · 500 from Stripe'; gw = d.textlength(tag, font=f)
                    bx = U(X0 + 92) + tw
                    d.rounded_rectangle((bx, U(py + oy + 28), bx + gw + U(30), U(py + oy + 64)), int(U(18)), fill=RED + (A(badk * a2),))
                    d.text((bx + U(15) + gw / 2, U(py + oy + 46)), tag, font=f, fill=(255, 255, 255, A(badk * a2)), anchor='mm')
                if bad and grow > 0:                                    # zoom further: the real line, and the fix
                    g = A(grow * a2); fm = MONO(U(22)); yy = py + oy + 128
                    d.rounded_rectangle((U(X0 + 76), U(yy), U(X1 - 70), U(yy + 40)), int(U(10)), fill=RED + (int(g * 0.12),))
                    d.text((U(X0 + 92), U(yy + 20)), '41  amount = order.total          # 12.50, Stripe wants 1250', font=fm, fill=(170, 30, 36, g), anchor='lm')
                    d.rounded_rectangle((U(X0 + 76), U(yy + 48), U(X1 - 70), U(yy + 88)), int(U(10)), fill=GREEN + (int(g * 0.12),))
                    d.text((U(X0 + 92), U(yy + 68)), 'fix amount = round(order.total * 100)', font=fm, fill=(14, 120, 80, g), anchor='lm')
                py += h + G
        comp(cv, lay)
    gp = smooth(seg(u, 0.6, 1.0)) * (1 - smooth(seg(u, 3.8, 4.2))); glow_plate(cv, 960, 96, 1200, 170, 0.85 * gp)
    words(cv, tl, [('It', False, L0 + 0.2), ('maps', False, L0 + 0.32), ('everything.', True, L0 + 0.44)], 96, size=74, t_out=L0 + 1.55)
    words(cv, tl, [('Every', False, L0 + 1.6), ('overlay.', False, L0 + 1.75), ('Every', False, L0 + 2.2), ('signal.', True, L0 + 2.35)], 96, size=74, t_out=L0 + 4.2)
    glow_plate(cv, 960, 80, 1300, 200, 1.0 * smooth(seg(u, 4.3, 4.6)) * (1 - leave))
    words(cv, tl, [('See', False, L0 + 4.4), ('what', False, L0 + 4.52), ('it', False, L0 + 4.64), ('does.', True, L0 + 4.76)], 80, size=70, t_out=L0 + 5.75)
    words(cv, tl, [('Down', False, L0 + 5.8), ('to', False, L0 + 5.92), ('every', False, L0 + 6.04), ('line.', True, L0 + 6.16)], 80, size=70, t_out=L0 + LDS - 0.1)
    spot_caption(cv, u)



# ================================================================ 3. the projects, as a fast scrolling wall (replaces the one-by-one cuts)
G9 = [c for c, w_ in CUTS if w_ == 'grid9'][0]                          # old-timeline time of the nine-project wall
S0, S1 = L0 + LD, G9 + LDO                                              # the scroll, in tt
SCROLL = ['pay', 'trip', 'music', 'support', 'store', 'recipe', 'reviews', 'analytics', 'app_full']

def sc_scroll(cv, t):
    v = t - S0; D = S1 - S0; p = clamp(v / D)
    c2 = background(t).copy(); off = 5200 * (0.5 * p + 0.5 * p * p)    # speeding up all the way into the wall
    CW, CH, GP = 440, 275, 26
    for c in range(-2, 7):
        x = 960 + (c - 2) * (CW + GP); dirn = 1 if c % 2 else -1; base = (c * 137) % (CH + GP)
        shift = (off * (1.0 if c % 2 else 0.8)) * dirn
        k0 = int(math.floor((-600 - base - shift) / (CH + GP))) ; k1 = int(math.ceil((1700 - base - shift) / (CH + GP)))
        for k in range(k0, k1):
            y = base + shift + k * (CH + GP)
            put_tile(c2, SCROLL[(k * 3 + c * 5) % len(SCROLL)], x - CW / 2, y, x + CW / 2, y + CH, radius=14, shadow=0.5)
    pts = quad(U(960), U(540), RW * 1.42, RH * 1.42, 14, 0, -8)
    M = cv2.getPerspectiveTransform(np.float32([(0, 0), (RW, 0), (RW, RH), (0, RH)]), pts)
    cv[:] = cv2.warpPerspective(c2, M, (RW, RH), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    f = 1 - smooth(seg(v, 0, 0.12))
    if f > 0: cv[:] = cv * (1 - 0.35 * f) + 0.35 * f


SCENES = [(5.3, 9.0, sc_logo), (11.0, 20.6, sc_build), (16.0, 20.6, sc_agents), (20.4, 25.2, sc_safe),
          (24.9, 34.0, sc_flash), (33.2, END_HIT + 0.3, sc_big), (33.6, END_HIT, sc_big_words), (END_HIT - 0.3, DUR0, sc_end)]
def shL(x): return x + LDO if x > L0 + 0.01 else x                     # tt time of the old timeline -> new
FAST = [(a + OPEN, b + OPEN, m) for a, b, m in [(20.5, 21.4, 5), (24.7, 25.7, 5), (L0 + ur_of(3.4), L0 + ur_of(4.4), 3), (L0 + LD - 0.4, L0 + LD, 5), (S0, S1 + 0.3, 5), (33.0 + LDO, 34.2 + LDO, 5)]] + [(V1_CUT - 0.1, V1_CUT + 1.1, 5)]


@lru_cache(4)
def v1_frame(k):
    im = cv2.cvtColor(cv2.imread(os.path.join(HERE, 'render', 'v1open', f'f_{k:04d}.png')), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    return cv2.resize(im, (RW, RH), interpolation=cv2.INTER_CUBIC) if SS != 1 else im


def collapse(cv, t):
    """The whole pile of code and errors is pulled, spinning, into a point; the blocks of the logo come out of it."""
    e = inout_cubic(seg(t, V1_CUT, V1_CUT + 0.95))
    if e >= 1: return
    k = 1 - smooth(seg(t, V1_CUT, V1_CUT + 0.6))                       # the screen's light fades and leaves the bright page; the logo forms in it
    if k > 0: cv[:] = cv * (1 - k) + k


HITS = sorted([V1_HIT, LOGO_HIT + OPEN, 17.59, 20.6] + [S0 + OPEN, G9 + LDO + OPEN] + [shL(x) + OPEN for x in (T['wall'], T['big'], T['split'] + 0.4, T['share'] + 0.1, T['join'] + 0.2, END_HIT)]
              + [x + OPEN for x in (L0 + FAIL_UR, L0 + ur_of(4.4))])
ZOOMS = [(V1_CUT + 0.15, 1, 1.0), (T['ask'] + OPEN - 0.1, 1, 1.0), (SHATTER + OPEN + 0.15, 1, 1.0), (T['flash'] + OPEN, 1, 1.0), (20.6, 1, 0.8), (T['big'] + OPEN, -1, 0.5), (END_HIT + OPEN - 0.35, 1, 1.0)]
ZOOMS = [(c if c - OPEN <= L0 + 0.01 else c + LDO, dr, a) for c, dr, a in ZOOMS] + [(L0 + ur_of(3.9) + OPEN, -1, 0.6), (S0 + OPEN, 1, 1.0)]
END_FILM_BASE = END_HIT + OPEN + LDO

# ================================================================ two scenes inserted into the base film (whole bars of the music, 2 s each)
MCP_AT, MCP_LEN, REUSE_AT, REUSE_LEN = 9.0, 6.0, 29.2, 8.0                # film seconds; the MCP scene replaces the prompt (base 9 - 11)
GREEN_AT = REUSE_AT + REUSE_LEN                                         # the garden: save what works (four bars), then Atlas (four bars)
_BW = shL(T['wall']) + OPEN                                             # base time of ANYTHING.
ATLAS_LEN = 4 * (_BW + 12.0 - (LOGO_HIT + OPEN)) / 23                   # 4 of the 23 bars that ran from the logo drop to ANYTHING before the insert
GREEN_LEN = ATLAS_LEN; ATLAS_AT = GREEN_AT + GREEN_LEN
SH1, SH2 = 4.0, 12.0 + GREEN_LEN + ATLAS_LEN                            # film = base + SH1 between the inserts, + SH2 after them
DUR = DUR0 + SH2
def base_of(f):
    if f < MCP_AT: return f
    if f < REUSE_AT: return f - SH1
    return f - SH2
def film_of(b):
    """Base time -> film time; None for the removed prompt (base 9 - 11)."""
    if b < MCP_AT: return b
    if b < MCP_AT + MCP_LEN - SH1: return None
    if b < REUSE_AT - SH1: return b + SH1
    return b + SH2
END_FILM = film_of(END_FILM_BASE)
FAST_FILM = [(film_of(a), film_of(a) + b - a, m) for a, b, m in FAST if film_of(a) is not None]
ABT = ATLAS_LEN / 16                                                     # one beat of the music
PUSHES = [(MCP_AT, 1), (MCP_AT + MCP_LEN, -1), (REUSE_AT, 1), (GREEN_AT, 1), (ATLAS_AT, -1), (ATLAS_AT + ATLAS_LEN, 1)]   # film time, direction; content moves left for 1
PUSH_D = 0.45
A_ = ATLAS_AT
CAM = [[(6.3, 1.0, 960, 540), (9.0, 1.05, 960, 540)],                    # shots: keyframes (film time, zoom, toward x, toward y), eased between
       [(MCP_AT, 1.0, 760, 330), (MCP_AT + 2.2, 1.10, 760, 330), (MCP_AT + 3.4, 1.10, 1300, 560), (MCP_AT + MCP_LEN, 1.13, 1300, 560)],   # a side move onto the permissions
       [(film_of(15.6 + OPEN), 1.0, 960, 560), (film_of(17.5 + OPEN), 1.06, 960, 560), (film_of(18.2 + OPEN), 1.15, 1250, 520), (film_of(19.3 + OPEN), 1.15, 1250, 520), (film_of(20.55 + OPEN), 1.0, 960, 540)],      # onto the agents at work, then ease back out
       [(film_of(20.6 + OPEN), 1.0, 700, 500), (film_of(24.7 + OPEN), 1.06, 700, 500)],
       [(REUSE_AT, 1.0, 1150, 560), (REUSE_AT + 4.5, 1.08, 1150, 560), (REUSE_AT + 5.2, 1.02, 960, 600), (REUSE_AT + REUSE_LEN, 1.07, 960, 600)],
       [(GREEN_AT, 1.04, 960, 500), (GREEN_AT + 0.32 + ABT * 3, 1.08, 980, 520), (GREEN_AT + 0.32 + ABT * 4.5, 1.08, 960, 700),   # the seed falls
        (GREEN_AT + 0.32 + ABT * 9, 1.0, 960, 560), (GREEN_AT + GREEN_LEN, 1.03, 960, 540)],                                       # pull back as it grows
       [(A_, 1.0, 1200, 560), (A_ + 0.32 + ABT * 4.5, 1.05, 1200, 560), (A_ + 0.32 + ABT * 6, 1.09, 760, 760),    # onto the rename
        (A_ + 0.32 + ABT * 8, 1.06, 1150, 520), (A_ + 0.32 + ABT * 10, 1.17, 1175, 420),                            # into Payments as its color changes
        (A_ + 0.32 + ABT * 11.3, 1.04, 800, 560), (A_ + ATLAS_LEN, 1.10, 1000, 640)]]                              # back out for the widgets
FAST_FILM += [(B, B + PUSH_D, 5) for B, _ in PUSHES]
REUSED = (0, 3)                                                         # parts of refunds/client.py that come from the library


def card(cv, d, x0, y0, x1, y1, a, r=28):
    soft_shadow(cv, (U(x0), U(y0), U(x1), U(y1)), U(r), 0.13 * a)
    d.rounded_rectangle((U(x0), U(y0), U(x1), U(y1)), int(U(r)), fill=(255, 255, 255, int(250 * a)), outline=(226, 224, 240, int(255 * a)), width=int(U(2)))

def mixw(col, k): return tuple(int(255 + (c - 255) * k) for c in col)   # a tint of col on white, opaque (PIL replaces pixels in a layer)

def chip(d, x, y, text, col, a, f=None, solid=False, anchor='l'):
    f = f or ft(U(20), 'SemiBold'); tw = d.textlength(text, font=f); w = tw + U(32); x0 = U(x) - (w if anchor == 'r' else 0)
    d.rounded_rectangle((x0, U(y - 18), x0 + w, U(y + 18)), int(U(18)), fill=(col if solid else mixw(col, 0.12)) + (int(255 * a),), outline=col + (int(255 * a),), width=int(U(2)))
    d.text((x0 + w / 2, U(y)), text, font=f, fill=((255, 255, 255) if solid else col) + (int(255 * a),), anchor='mm')
    return w / SS


MCP_CMD = 'claude mcp add plovane -- plovane mcp --dir .'
MCP_RULES = [('refunds/', 'read and write', GREEN), ('payments/', 'read only', (64, 140, 230)), ('secrets', 'blocked', RED), ('merge to main', 'needs your approval', PURPLE)]

def sc_mcp(cv, u):
    """Plovane plugs into the agent you already use, over MCP, and you decide what it may touch."""
    out = 1.0
    words(cv, u, [('One', False, 0.1), ('command.', False, 0.22), ('Plovane', True, 0.5), ('is', False, 0.62), ('in', False, 0.74), ('your', False, 0.86), ('agent.', False, 0.98)], 175, size=72, t_out=2.9)
    words(cv, u, [('You', False, 3.0), ('decide', False, 3.12), ('what', False, 3.24), ('it', False, 3.36), ('can', False, 3.48), ('touch.', True, 3.6)], 175, size=72, t_out=MCP_LEN - 0.1)
    lay = layer(); d = ImageDraw.Draw(lay)
    k = out_quint(seg(u, 0.05, 0.6)) * out; mv = inout_cubic(seg(u, 2.0, 2.7))
    w, h = lerp(1120, 760, mv), 230; cx, cy = lerp(960, 560, mv), lerp(560, 610, mv) + 40 * (1 - k)
    x0, y0, x1, y1 = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
    card(cv, d, x0, y0, x1, y1, k)
    for j, c in enumerate([(255, 95, 87), (254, 188, 46), (40, 200, 64)]):
        d.ellipse((U(x0 + 28 + 22 * j), U(y0 + 24), U(x0 + 40 + 22 * j), U(y0 + 36)), fill=c + (int(200 * k),))
    d.text((U(x1 - 28), U(y0 + 30)), 'Terminal', font=ft(U(18)), fill=GREY + (int(255 * k),), anchor='rm')
    fs = lerp(28, 21, mv); fm = MONO(U(fs)); n = int(len(MCP_CMD) * seg(u, 0.35, 1.0))
    d.text((U(x0 + 32), U(y0 + 92)), '$', font=fm, fill=GREY + (int(255 * k),), anchor='lm')
    d.text((U(x0 + 32 + fs * 1.1), U(y0 + 92)), MCP_CMD[:n], font=fm, fill=INK + (int(255 * k),), anchor='lm')
    ok = smooth(seg(u, 1.15, 1.4)) * k
    if ok > 0:
        d.text((U(x0 + 32), U(y0 + 150)), '✓ Plovane MCP connected', font=ft(U(lerp(28, 22, mv)), 'SemiBold'), fill=GREEN + (int(255 * ok),), anchor='lm')
        d.text((U(x0 + 32), U(y0 + 190)), 'Works with Claude Code, Cursor or any MCP app', font=ft(U(lerp(22, 18, mv))), fill=GREY + (int(255 * ok),), anchor='lm')
    pk = out_quint(seg(u, 2.35, 2.95)) * out
    if pk > 0:
        X0, Y0, X1, Y1 = 1040 + 60 * (1 - pk), 330, 1760 + 60 * (1 - pk), 890
        card(cv, d, X0, Y0, X1, Y1, pk)
        d.text((U(X0 + 40), U(Y0 + 56)), 'refund-agent', font=fd(U(30), 'SemiBold'), fill=INK + (int(255 * pk),), anchor='lm')
        d.text((U(X0 + 40) + d.textlength('refund-agent', font=fd(U(30), 'SemiBold')) + U(14), U(Y0 + 58)), 'what it may touch', font=ft(U(22)), fill=GREY + (int(255 * pk),), anchor='lm')
        for i, (what, rule, col) in enumerate(MCP_RULES):
            rk = out_back(seg(u, 2.9 + 0.3 * i, 3.3 + 0.3 * i), 1.3) * out
            if rk <= 0: continue
            yy = Y0 + 140 + 88 * i + 14 * (1 - min(1, rk)); a2 = clamp(rk)
            sub = Image.new('RGBA', lay.size, (0, 0, 0, 0)); ds = ImageDraw.Draw(sub)      # its own layer, blended over the card while it fades in
            ds.rounded_rectangle((U(X0 + 32), U(yy - 34), U(X1 - 32), U(yy + 34)), int(U(16)), fill=(248, 248, 252, int(255 * a2)), outline=(232, 232, 242, int(255 * a2)), width=int(U(2)))
            ds.text((U(X0 + 56), U(yy)), what, font=MONO(U(24)), fill=INK + (int(255 * a2),), anchor='lm')
            chip(ds, X1 - 52, yy, rule, col, a2, anchor='r', solid=(col == RED)); lay.alpha_composite(sub)
        fk = smooth(seg(u, 4.3, 4.7)) * out
        d.text((U((X0 + X1) / 2), U(Y1 - 46)), 'Every action logged  ·  undo anytime', font=ft(U(21)), fill=GREY + (int(255 * fk),), anchor='mm')
    comp(cv, lay)


REUSE_LOG = [(0.45, '●  Writing refunds/client.py', GREY), (0.95, '>  /suggest refunds', PURPLE), (1.45, '   Running the reusability model…', GREY),
             (3.75, '✓  2 verified blocks assembled', GREEN), (4.2, '●  Writing the rest', INK)]
REUSE_PARTS = [('Set up the Stripe client', 'stripe_client', '0.93'), ('Build the refund request', None, None), ('Send it to Stripe', None, None),
               ('Retry and record', 'retry_with_backoff', '0.95')]

def sc_reuse(cv, u):
    """The agent runs /suggest; the reusability model checks the file against the verified library; Plovane assembles what it finds,
    the agent writes the rest, and the tokens saved add up as the project grows."""
    out = 1.0                                                           # the push into the layers carries it out
    gone = inout_cubic(seg(u, 4.55, 5.15))                              # the two cards slide away; the website and the graph take over
    wa = smooth(seg(u, 4.6, 5.2))
    if wa > 0:                                                          # the Plovane app, translucent, drifting in behind the graph
        put_screen(cv, img('app_full.png'), 960 + 120 * (1 - wa), 600, lerp(1500, 1620, seg(u, 4.6, 8.0)), alpha=0.4 * wa, rx=10,
                   ry=lerp(-14, -6, seg(u, 4.6, 8.0)), radius=26, shadow=0.6 * wa)
        glow_plate(cv, 960, 150, 1500, 190, 0.9 * wa)
    words(cv, u, [('Before', False, 0.1), ('it', False, 0.22), ('writes,', False, 0.34), ('your', False, 0.46), ('agent', False, 0.58), ('asks', False, 0.7), ('Plovane.', True, 0.82)], 150, size=66, t_out=2.55)
    words(cv, u, [('Open-source', False, 2.65), ('code', False, 2.77), ('that', False, 2.89), ('already', True, 3.01), ('works.', True, 3.13)], 150, size=66, t_out=4.85)
    words(cv, u, [('Every', False, 4.95), ('reuse', False, 5.07), ('saves', False, 5.19), ('tokens.', False, 5.31), ('And', False, 5.9), ('it', False, 6.0), ('compounds.', True, 6.1)], 150, size=66, t_out=REUSE_LEN - 0.1)
    lay = layer(); d = ImageDraw.Draw(lay); A = lambda v: int(255 * clamp(v))
    # left: the agent
    k = out_quint(seg(u, 0.1, 0.6)) * (1 - smooth(seg(u, 4.9, 5.15))); dxl = -1150 * gone
    L0_, T0_, R0_, B0_ = 110 + dxl, 270 + 30 * (1 - k), 820 + dxl, 900
    a1 = k
    if a1 > 0:
        card(cv, d, L0_, T0_, R0_, B0_, k)
        d.ellipse((U(L0_ + 36), U(T0_ + 46), U(L0_ + 54), U(T0_ + 64)), fill=(62, 200, 210, A(a1 * (0.6 + 0.4 * math.sin(u * 9)))))
        d.text((U(L0_ + 68), U(T0_ + 55)), 'refund-agent', font=fd(U(28), 'SemiBold'), fill=INK + (A(a1),), anchor='lm')
        d.text((U(L0_ + 68) + d.textlength('refund-agent', font=fd(U(28), 'SemiBold')) + U(12), U(T0_ + 57)), 'Claude Code', font=ft(U(21)), fill=GREY + (A(a1),), anchor='lm')
        for i, (t0, txt, col) in enumerate(REUSE_LOG):
            lk = smooth(seg(u, t0, t0 + 0.2)) * a1
            if lk <= 0: continue
            yy = T0_ + 140 + 78 * i
            if col == PURPLE:
                pulse = math.exp(-max(0, u - t0 - 0.1) * 4) * lk
                sub = Image.new('RGBA', lay.size, (0, 0, 0, 0)); ImageDraw.Draw(sub).rounded_rectangle((U(L0_ + 26), U(yy - 30), U(R0_ - 26), U(yy + 30)), int(U(14)), fill=mixw(PURPLE, 0.1 + 0.12 * pulse / max(lk, 1e-3)) + (A(lk),), outline=PURPLE + (A(lk),), width=int(U(2))); lay.alpha_composite(sub)
            d.text((U(L0_ + 44), U(yy)), txt, font=MONO(U(24)), fill=col + (A(lk),), anchor='lm')
        library_panel(cv, d, L0_ + 26, T0_ + 330, R0_ - 26, smooth(seg(u, 1.6, 1.9)) * (1 - smooth(seg(u, 3.45, 3.7))) * a1, 1.6, u)
        bk = seg(u, 4.2, 4.6) * a1                                      # writing the rest
        if bk > 0:
            yy = T0_ + 140 + 78 * 4 + 44
            d.rounded_rectangle((U(L0_ + 44), U(yy), U(R0_ - 44), U(yy + 8)), int(U(4)), fill=(230, 230, 240, A(a1)))
            d.rounded_rectangle((U(L0_ + 44), U(yy), U(L0_ + 44 + (R0_ - L0_ - 88) * max(0.03, bk)), U(yy + 8)), int(U(4)), fill=PURPLE + (A(a1),))
    # centre: the tokens this feature took, and how the saving compounds as the project grows
    gc = out_quint(seg(u, 5.0, 5.55)); a2 = gc
    if a2 > 0:
        CX0, CY0, CX1, CY1 = 500, 300 + 50 * (1 - gc), 1420, 900
        card(cv, d, CX0, CY0, CX1, CY1, a2)
        d.text((U(CX0 + 50), U(CY0 + 60)), 'Tokens for this feature', font=ft(U(24)), fill=GREY + (A(a2),), anchor='lm')
        cnt = int(round(lerp(18400, 9600, inout_cubic(seg(u, 5.3, 6.0))) / 100) * 100)
        d.text((U(CX0 + 50), U(CY0 + 135)), f'{cnt:,}', font=fd(U(80), 'SemiBold'), fill=INK + (A(a2),), anchor='lm')
        ck = smooth(seg(u, 5.95, 6.15))
        if ck > 0: chip(d, CX0 + 50 + d.textlength('18,400', font=fd(U(80), 'SemiBold')) / SS + 28, CY0 + 140, '−48%', GREEN, a2 * ck, f=fd(U(26), 'SemiBold'), solid=True)
        d.text((U(CX1 - 50), U(CY0 + 60)), '2 of 4 parts reused', font=ft(U(22), 'SemiBold'), fill=(14, 120, 80, A(a2)), anchor='rm')
        gx0, gy0, gx1, gy1 = CX0 + 60, CY0 + 280, CX1 - 60, CY1 - 80
        for q in range(1, 4): d.line((U(gx0), U(lerp(gy1, gy0, q / 3)), U(gx1), U(lerp(gy1, gy0, q / 3))), fill=(236, 237, 244, A(a2)), width=int(U(1.5)))
        d.line((U(gx0), U(gy1), U(gx1), U(gy1)), fill=(214, 216, 228, A(a2)), width=int(U(2)))
        d.text((U(gx0), U(gy0 - 34)), 'Tokens saved as the project grows', font=ft(U(23), 'SemiBold'), fill=INK + (A(a2),), anchor='lm')
        d.text((U(gx0), U(gy1 + 30)), 'feature 1', font=ft(U(19)), fill=GREY + (A(a2),), anchor='lm')
        d.text((U(gx1), U(gy1 + 30)), 'feature 50', font=ft(U(19)), fill=GREY + (A(a2),), anchor='rm')
        gk = inout_cubic(seg(u, 6.0, 7.2)); nP = 80; pts = []
        for q in range(int(nP * gk) + 1):
            x = q / nP; pts.append((U(lerp(gx0, gx1, x)), U(lerp(gy1, gy0 + 10, x ** 1.8))))
        if len(pts) > 1:
            d.polygon(pts + [(pts[-1][0], U(gy1)), (pts[0][0], U(gy1))], fill=mixw(PURPLE, 0.14) + (A(a2),))
            d.line(pts, fill=PURPLE + (A(a2),), width=int(U(5)), joint='curve')
            ex, ey = pts[-1]; d.ellipse((ex - U(10), ey - U(10), ex + U(10), ey + U(10)), fill=PURPLE + (A(a2),))
            for fx in (0.2, 0.5, 0.8):                                  # milestones the curve passes
                if gk > fx:
                    mx, my = U(lerp(gx0, gx1, fx)), U(lerp(gy1, gy0 + 10, fx ** 1.8)); d.ellipse((mx - U(6), my - U(6), mx + U(6), my + U(6)), fill=(255, 255, 255, A(a2)), outline=PURPLE + (A(a2),), width=int(U(3)))
        if gk > 0.98: chip(d, gx1 - 6, gy0 + 40, '≈ 380k tokens saved', PURPLE, a2 * smooth(seg(u, 7.2, 7.45)), anchor='r', solid=True)
        d.text((U(CX1 - 30), U(CY1 - 24)), 'illustrative numbers', font=ft(U(15)), fill=GREY + (A(0.7 * a2),), anchor='rm')
    # right: the file, checked against the library
    fk = out_quint(seg(u, 0.85, 1.35)) * (1 - smooth(seg(u, 4.9, 5.15))); dxr = 1250 * gone; X0, Y0, X1, Y1 = 880 + dxr, 270 + 30 * (1 - fk), 1810 + dxr, 900
    if fk > 0:
        card(cv, d, X0, Y0, X1, Y1, fk)
        d.text((U(X0 + 40), U(Y0 + 55)), 'refunds/', font=fd(U(26), 'Medium'), fill=GREY + (A(fk),), anchor='lm')
        d.text((U(X0 + 40) + d.textlength('refunds/', font=fd(U(26), 'Medium')), U(Y0 + 55)), 'client.py', font=fd(U(28), 'SemiBold'), fill=INK + (A(fk),), anchor='lm')
        chip(d, X1 - 40, Y0 + 55, 'Reusability model', PURPLE, fk * smooth(seg(u, 1.4, 1.7)), anchor='r')
        H, G, py = 104, 12, Y0 + 100
        d_card, rows = d, Image.new('RGBA', lay.size, (0, 0, 0, 0)); d = ImageDraw.Draw(rows)   # rows on their own layer: fading in never greys the card
        for j, (title, lib, score) in enumerate(REUSE_PARTS):
            rk = out_quint(seg(u, 1.1 + 0.08 * j, 1.5 + 0.08 * j)) * fk
            hit = lib is not None; land = out_cubic(seg(u, 2.75 + 0.45 * (j > 0), 3.3 + 0.45 * (j > 0))) if hit else 0
            wr = smooth(seg(u, 4.25, 4.5)) if not hit else 0
            fill = (mixw(GREEN, 0.08) + (A(rk),)) if land > 0.5 else (int(lerp(248, 250, wr)), int(lerp(248, 248, wr)), int(lerp(252, 255, wr)), A(rk))
            d.rounded_rectangle((U(X0 + 36), U(py), U(X1 - 36), U(py + H)), int(U(18)), fill=fill,
                                outline=(GREEN if land > 0.5 else tuple(int(lerp(c0, c1, wr)) for c0, c1 in zip((226, 228, 240), (196, 186, 255)))) + (A(rk),), width=int(U(2)))
            d.text((U(X0 + 66), U(py + 36)), title, font=fd(U(27), 'SemiBold'), fill=INK + (A(rk),), anchor='lm')
            if hit and land > 0:                                        # the library block flies in and snaps onto the part
                fx = lerp(2050, X0 + 66, out_cubic(land)); fy = py + 74
                d.rounded_rectangle((U(fx - 10), U(fy - 20), U(fx + 370), U(fy + 20)), int(U(12)), fill=(255, 255, 255, A(rk)), outline=GREEN + (A(rk),), width=int(U(2)))
                d.text((U(fx + 6), U(fy)), f'library · {lib}', font=MONO(U(19)), fill=(14, 120, 80, A(rk)), anchor='lm')
                if land > 0.9: chip(d, X1 - 60, py + 36, f'Reused · verified · {score}', GREEN, rk * smooth(seg(land, 0.9, 1.0)), anchor='r', solid=True)
            elif not hit:
                d.text((U(X0 + 66), U(py + 74)), 'no match in the library', font=ft(U(20)), fill=GREY + (A(rk * (1 - wr)),), anchor='lm')
                if wr > 0: chip(d, X1 - 60, py + 36, 'Your agent writes it', PURPLE, rk * wr, anchor='r')
            py += H + G
        lay.alpha_composite(rows); d = d_card
        sp = seg(u, 1.6, 2.65)                                          # the model scans the file
        if 0 < sp < 1:
            yy = lerp(Y0 + 100, Y1 - 30, inout_cubic(sp)); sa = math.sin(math.pi * sp) * fk
            sub = Image.new('RGBA', lay.size, (0, 0, 0, 0)); ds = ImageDraw.Draw(sub)    # its own layer, blended over the rows (never replacing them)
            for q in range(36): ds.rectangle((U(X0 + 30), U(yy - q - 1), U(X1 - 30), U(yy - q)), fill=PURPLE + (int(46 * sa * (1 - q / 36) ** 2),))
            ds.rectangle((U(X0 + 30), U(yy - 1), U(X1 - 30), U(yy + 1)), fill=PURPLE + (int(170 * sa),))
            lay.alpha_composite(sub)
        sk = 0
        if sk > 0: d.text((U((X0 + X1) / 2), U(Y1 - 30)), '2 of 4 parts reused  ·  8,800 tokens saved', font=ft(U(23), 'SemiBold'), fill=(14, 120, 80, A(sk)), anchor='mm')
    comp(cv, lay)

# ================================================================ Atlas builds the whiteboard (dark set, inserted after the reuse scene)
NAVY, BOARD, BLK, EDGE, WHT, DIM = (13, 15, 28), (21, 24, 42), (31, 35, 60), (64, 70, 108), (238, 240, 252), (146, 151, 184)
AMBER = (240, 168, 40)
def mx(c, base, k): return tuple(int(b + (x - b) * clamp(k)) for x, b in zip(c, base))   # c over base at strength k, opaque
AB0 = 0.32                                                              # the first bar line of the music in the scene
def ab(n): return AB0 + ABT * n                                         # scene time of beat n

def dark_bg(u):
    w, h = 192, 108; yy, xx = np.mgrid[0:h, 0:w].astype(np.float32); out = np.ones((h, w, 3), np.float32) * np.array(NAVY, np.float32) / 255
    for cx, cy, r, col in [(0.25 + 0.03 * math.sin(u * 0.7), 0.2, 0.45, (0.20, 0.14, 0.42)), (0.85, 0.85 - 0.03 * math.cos(u * 0.6), 0.5, (0.07, 0.16, 0.30))]:
        g = np.exp(-(((xx - cx * w) / (r * w)) ** 2 + ((yy - cy * h) / (r * w)) ** 2))[..., None] * 0.6
        out = out * (1 - g) + np.array(col, np.float32) * g
    cv = cv2.resize(out, (RW, RH), interpolation=cv2.INTER_CUBIC)
    lay = layer(); d = ImageDraw.Draw(lay)                              # a faint dot grid, drifting
    off = (u * 6) % 40
    for gx in range(0, 1960, 40):
        for gy in range(0, 1100, 40): d.ellipse((U(gx - off) - 2, U(gy) - 2, U(gx - off) + 2, U(gy) + 2), fill=(90, 96, 140, 70))
    comp(cv, lay); return cv

def words_on_dark(cv, t, items, cy, size, t_out):
    old = F2.INK; F2.INK = WHT
    try: words(cv, t, items, cy, size=size, t_out=t_out)
    finally: F2.INK = old

ABLK = [('Web app', 'web/', 610, 300), ('Payments API', 'payments/', 1010, 300), ('Auth', 'auth/', 1410, 300),
        ('Orders', 'orders/', 610, 620), ('Stripe', 'external', 1010, 620), ('Ledger DB', 'ledger/', 1410, 620)]
ABW, ABH = 330, 170
AARR = [(0, 1, 'POST /charge'), (1, 2, 'GET /session'), (1, 4, 'charge card'), (0, 3, 'POST /refunds'), (1, 5, 'INSERT entry')]
TEMPLATES = [('REST API service', '4 blocks'), ('Payments platform', '5 blocks · 4 arrows'), ('Queue worker', '3 blocks'), ('Auth service', '3 blocks')]
RULES = [('code changed', AMBER), ('tests running', (90, 150, 240)), ('tests passing', GREEN), ('tests failing', RED)]
WIDGETS = [('p95 latency', 'metric'), ('Task progress', 'progress bar'), ('Error rate', 'metric')]

def _aedge(a, b):
    _, _, ax, ay = ABLK[a]; _, _, bx, by = ABLK[b]; ax += ABW / 2; ay += ABH / 2; bx += ABW / 2; by += ABH / 2
    if abs(ax - bx) > abs(ay - by): s = 1 if bx > ax else -1; return (ax + s * ABW / 2, ay), (bx - s * ABW / 2, by)
    s = 1 if by > ay else -1; return (ax, ay + s * ABH / 2), (bx, by - s * ABH / 2)

def sc_atlas(cv, u):
    """Atlas lays the whiteboard out from a library template, makes it yours, colors it from your code, and brings in widgets."""
    cv[:] = dark_bg(u)
    lay = layer(); d = ImageDraw.Draw(lay); A = lambda v: int(255 * clamp(v))
    # the board
    bk = out_quint(seg(u, 0.0, 0.5)); BX0, BY0, BX1, BY1 = 560, 215 + 40 * (1 - bk), 1830, 905
    soft_shadow(cv, (U(BX0), U(BY0), U(BX1), U(BY1)), U(30), 0.5 * bk)
    d.rounded_rectangle((U(BX0), U(BY0), U(BX1), U(BY1)), int(U(30)), fill=BOARD + (A(bk),), outline=EDGE + (A(bk),), width=int(U(2)))
    d.text((U(BX0 + 34), U(BY0 + 38)), 'Main whiteboard', font=ft(U(20), 'SemiBold'), fill=DIM + (A(bk),), anchor='lm')
    d.ellipse((U(BX0 + 230), U(BY0 + 32), U(BX0 + 242), U(BY0 + 44)), fill=PURPLE + (A(bk * (0.6 + 0.4 * math.sin(u * 8))),))
    d.text((U(BX0 + 252), U(BY0 + 38)), 'Atlas', font=ft(U(20), 'SemiBold'), fill=LAV + (A(bk),), anchor='lm')
    # the side panel: template library, then style rules, then widgets
    pk = out_quint(seg(u, 0.05, 0.5)); PX0, PY0, PX1, PY1 = 90 - 60 * (1 - pk), 215, 500 - 60 * (1 - pk), 905
    d.rounded_rectangle((U(PX0), U(PY0), U(PX1), U(PY1)), int(U(26)), fill=BOARD + (A(pk),), outline=EDGE + (A(pk),), width=int(U(2)))
    mode = 0 if u < ab(8) else (1 if u < ab(11) else 2); mk = smooth(seg(u, ab(8), ab(8) + 0.3)) if mode == 1 else (smooth(seg(u, ab(11), ab(11) + 0.3)) if mode == 2 else 1)
    title = ['Template library', 'Style rules', 'Widget library'][mode]
    d.text((U(PX0 + 30), U(PY0 + 46)), title, font=fd(U(26), 'SemiBold'), fill=WHT + (A(pk * mk),), anchor='lm')
    rows = [TEMPLATES, RULES, WIDGETS][mode]
    sel = 1 if u >= ab(2) else int(clamp((u - ab(0.5)) / (ab(2) - ab(0.5))) * 3.99) % 4
    for i, row in enumerate(rows):
        rk = smooth(seg(u, (0.2 if mode == 0 else [0, ab(8), ab(11)][mode]) + 0.06 * i, (0.45 if mode == 0 else [0, ab(8), ab(11)][mode] + 0.3) + 0.06 * i)) * pk
        y0 = PY0 + 100 + 118 * i + 16 * (1 - rk); hi = (mode == 0 and i == sel and u > ab(0.5))
        picked = mode == 0 and i == 1 and u >= ab(2); flown = mode == 2 and ((i == 0 and u > ab(11.5)) or (i == 1 and u > ab(12.5)))
        oc = PURPLE if (hi or picked) else EDGE
        d.rounded_rectangle((U(PX0 + 22), U(y0), U(PX1 - 22), U(y0 + 96)), int(U(16)), fill=(mx(PURPLE, BLK, 0.25) if picked else BLK) + (A(rk),), outline=oc + (A(rk),), width=int(U(2 if hi or picked else 1.5)))
        if mode == 1:
            name, col = row; d.ellipse((U(PX0 + 46), U(y0 + 36), U(PX0 + 70), U(y0 + 60)), fill=col + (A(rk),))
            d.text((U(PX0 + 88), U(y0 + 48)), name, font=ft(U(22), 'SemiBold'), fill=WHT + (A(rk),), anchor='lm')
        else:
            name, sub = row
            d.text((U(PX0 + 46), U(y0 + 36)), name, font=ft(U(22), 'SemiBold'), fill=(DIM if flown else WHT) + (A(rk),), anchor='lm')
            d.text((U(PX0 + 46), U(y0 + 66)), sub, font=ft(U(17)), fill=DIM + (A(rk),), anchor='lm')
            if mode == 2: d.text((U(PX1 - 44), U(y0 + 48)), '✓ imported' if flown else 'library', font=ft(U(16), 'SemiBold'), fill=(GREEN if flown else DIM) + (A(rk),), anchor='rm')
    if mode == 1:
        d.text((U(PX0 + 30), U(PY0 + 100 + 118 * 4 + 40)), 'Applied when your code changes', font=ft(U(17)), fill=DIM + (A(pk * mk),), anchor='lm')
    # the command bar
    ck = out_quint(seg(u, 0.25, 0.65)); CY = 965 + 30 * (1 - ck)
    d.rounded_rectangle((U(560), U(CY - 36), U(1830), U(CY + 36)), int(U(36)), fill=BLK + (A(ck),), outline=EDGE + (A(ck),), width=int(U(2)))
    cmds = [(ab(1), ab(2), '/template apply payments-platform --layer 1'), (ab(6.5), ab(7), '/template fill payments-platform --from-library')]
    shown = ''
    for t0, t1, c in cmds:
        if u >= t0: shown = c[:int(len(c) * clamp((u - t0) / max(0.01, t1 - t0)))]
    d.text((U(600), U(CY)), '› ' + shown + ('▏' if (u * 2.5) % 1 < 0.6 else ''), font=MONO(U(24)), fill=(WHT if shown else DIM) + (A(ck),), anchor='lm')
    # tokens: laying out from a template is cheap
    tk = smooth(seg(u, ab(4.5), ab(4.5) + 0.3)) * (1 - smooth(seg(u, ab(8) - 0.2, ab(8))))
    if tk > 0:
        d.rounded_rectangle((U(1430), U(BY0 + 20), U(1806), U(BY0 + 58)), int(U(19)), fill=mx(GREEN, BOARD, 0.2) + (A(tk),), outline=GREEN + (A(tk),), width=int(U(2)))
        d.text((U(1618), U(BY0 + 39)), 'layout from template · ~300 tokens', font=ft(U(17), 'SemiBold'), fill=GREEN + (A(tk),), anchor='mm')
        d.text((U(1806), U(BY0 + 78)), 'vs ~6,000 drawn from scratch · illustrative', font=ft(U(15)), fill=DIM + (A(tk),), anchor='rm')
    # arrows (drawn under the blocks; their labels go on top)
    labels = []
    for k, (a, b, lab) in enumerate(AARR):
        t0 = ab(3.5 + 0.25 * k) if k < 4 else ab(6.5)
        p = out_cubic(seg(u, t0, t0 + 0.4))
        if p <= 0: continue
        (x0, y0), (x1, y1) = _aedge(a, b); xe, ye = lerp(x0, x1, p), lerp(y0, y1, p)
        d.line((U(x0), U(y0), U(xe), U(ye)), fill=mx(LAV, BOARD, 0.75) + (255,), width=int(U(3)))
        if p >= 1:
            ang = math.atan2(y1 - y0, x1 - x0); hs = 14
            d.polygon([(U(x1), U(y1)), (U(x1 - hs * math.cos(ang - 0.45)), U(y1 - hs * math.sin(ang - 0.45))), (U(x1 - hs * math.cos(ang + 0.45)), U(y1 - hs * math.sin(ang + 0.45)))], fill=mx(LAV, BOARD, 0.75) + (255,))
            labels.append((lab, (x0 + x1) / 2, (y0 + y1) / 2 - (34 if abs(y1 - y0) < 1 else 0), smooth(seg(u, t0 + 0.4, t0 + 0.6))))
        q = ((u - t0) * 0.7) % 1.0                                      # a request moving along
        if p >= 1: px_, py_ = lerp(x0, x1, q), lerp(y0, y1, q); d.ellipse((U(px_ - 5), U(py_ - 5), U(px_ + 5), U(py_ + 5)), fill=LAV + (A(math.sin(math.pi * q)),))
    comp(cv, lay)
    # blocks: they drop in from the template, Orders becomes Refunds, the ledger is added, colors follow the code
    lay = layer(); d = ImageDraw.Draw(lay)
    for i, (name, sub, x, y) in enumerate(ABLK):
        t0 = ab(2.5 + 0.25 * i) if i < 5 else ab(6)
        p = out_back(seg(u, t0, t0 + 0.45)) if u < t0 + 0.45 else 1.0; a = smooth(seg(u, t0, t0 + 0.2))
        if a <= 0: continue
        sc = lerp(0.6, 1.0, p); w, h = ABW * sc, ABH * sc; cx, cy = x + ABW / 2, y + ABH / 2 - 40 * (1 - a)
        x0, y0, x1, y1 = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
        state, oc = None, EDGE
        if i == 1:
            if u >= ab(10): state, oc = '✓ 52 passing', GREEN
            elif u >= ab(9): state, oc = 'tests running', (90, 150, 240)
            elif u >= ab(8.5): state, oc = 'code changed', AMBER
        if i == 3 and u >= ab(10.5): state, oc = '✗ 1 failing', RED
        fill = mx(oc, BLK, 0.14) if state else BLK
        d.rounded_rectangle((U(x0), U(y0), U(x1), U(y1)), int(U(20 * sc)), fill=mx(fill, BOARD, a) + (255,), outline=mx(oc, BOARD, a) + (255,), width=int(U(3 if state else 2)))
        nm = name
        if i == 3:                                                      # the rename: Orders becomes Refunds
            rk = smooth(seg(u, ab(5.5), ab(5.5) + 0.25)); nm = 'Refunds' if rk > 0.5 else 'Orders'; sub = 'refunds/' if rk > 0.5 else sub
            if 0 < rk < 1 or (ab(5.5) < u < ab(6.5)):
                g = math.exp(-max(0, u - ab(5.5)) * 3)
                d.rounded_rectangle((U(x0 - 6), U(y0 - 6), U(x1 + 6), U(y1 + 6)), int(U(24)), outline=PURPLE + (A(g),), width=int(U(3)))
        d.text((U(x0 + 24 * sc), U(y0 + 44 * sc)), nm, font=fd(U(28 * sc), 'SemiBold'), fill=mx(WHT, BOARD, a) + (255,), anchor='lm')
        d.text((U(x0 + 24 * sc), U(y0 + 80 * sc)), sub, font=ft(U(18 * sc)), fill=mx(DIM, BOARD, a) + (255,), anchor='lm')
        if state:
            f = ft(U(16), 'SemiBold'); tw = d.textlength(state, font=f)
            d.rounded_rectangle((U(x1 - 16) - tw - U(26), U(y1 - 48), U(x1 - 16), U(y1 - 16)), int(U(16)), fill=oc + (255,))
            d.text((U(x1 - 16) - tw / 2 - U(13), U(y1 - 32)), state, font=f, fill=(255, 255, 255, 255) if oc != AMBER else (40, 28, 0, 255), anchor='mm')
        if i in (1, 4) and u >= ab(7.25 + 0.25 * (i == 4)):              # template fill: verified library code in two slots
            vk = smooth(seg(u, ab(7.25 + 0.25 * (i == 4)), ab(7.25 + 0.25 * (i == 4)) + 0.2)); lab = '✓ verified'
            d.text((U(x0 + 24), U(y1 - 32)), lab, font=ft(U(15), 'SemiBold'), fill=mx(GREEN, BLK, vk) + (255,), anchor='lm')
        if i == 0:
            for j in range(4): d.rounded_rectangle((U(x0 + 24 + j * 66 * sc), U(y1 - 40 * sc), U(x0 + 76 * sc + j * 66 * sc), U(y1 - 28 * sc)), int(U(6)), fill=mx((52, 57, 92), BOARD, a) + (255,))
    for lab, mxp, myp, lk in labels:
        f = ft(U(15), 'SemiBold'); tw = d.textlength(lab, font=f)
        d.rounded_rectangle((U(mxp) - tw / 2 - U(10), U(myp - 14), U(mxp) + tw / 2 + U(10), U(myp + 14)), int(U(14)), fill=BOARD + (A(lk),), outline=EDGE + (A(lk),), width=1)
        d.text((U(mxp), U(myp)), lab, font=f, fill=mx(WHT, BOARD, lk) + (255,), anchor='mm')
    # widgets brought in from the library: a latency metric onto Payments, a progress bar onto Refunds
    for k, (bi, t0) in enumerate([(1, ab(11.5)), (3, ab(12.5))]):
        p = inout_cubic(seg(u, t0, t0 + 0.55))
        if p <= 0: continue
        _, _, bx, by = ABLK[bi]; sx, sy = 300, 215 + 100 + 118 * k + 48; tx, ty = bx + ABW / 2, by + ABH + 40
        cx_, cy_ = lerp(sx, tx, p), lerp(sy, ty, p) - 90 * math.sin(math.pi * p)
        W_, H_ = 300, 60
        d.rounded_rectangle((U(cx_ - W_ / 2), U(cy_ - H_ / 2), U(cx_ + W_ / 2), U(cy_ + H_ / 2)), int(U(14)), fill=(255, 255, 255, 255) if p < 1 else mx(PURPLE, BLK, 0.18) + (255,), outline=PURPLE + (255,), width=int(U(2)))
        ink = INK if p < 1 else WHT
        if k == 0:
            d.text((U(cx_ - W_ / 2 + 16), U(cy_)), 'p95', font=ft(U(16), 'SemiBold'), fill=(GREY if p < 1 else DIM) + (255,), anchor='lm')
            val = int(lerp(240, 212, smooth(seg(u, t0 + 0.6, t0 + 1.6)))); d.text((U(cx_ - W_ / 2 + 56), U(cy_)), f'{val} ms', font=fd(U(24), 'SemiBold'), fill=ink + (255,), anchor='lm')
            pts = [(cx_ + 10 + 12 * j, cy_ + 12 - 18 * (0.5 + 0.5 * math.sin(j * 1.3 + u * 3)) * (0.4 + 0.6 * (j % 3 == 0))) for j in range(11)]
            d.line([(U(a_), U(b_)) for a_, b_ in pts], fill=(GREEN if p >= 1 else PURPLE) + (255,), width=int(U(2.5)))
        else:
            fk = smooth(seg(u, t0 + 0.6, t0 + 2.2)); n = int(round(lerp(1, 4, fk)))
            d.text((U(cx_ - W_ / 2 + 16), U(cy_ - 10)), f'refund flow · {n}/5 tasks', font=ft(U(16), 'SemiBold'), fill=ink + (255,), anchor='lm')
            d.rounded_rectangle((U(cx_ - W_ / 2 + 16), U(cy_ + 10), U(cx_ + W_ / 2 - 16), U(cy_ + 18)), int(U(4)), fill=(mx(DIM, BLK, 0.4) if p >= 1 else (230, 230, 240)) + (255,))
            d.rounded_rectangle((U(cx_ - W_ / 2 + 16), U(cy_ + 10), U(cx_ - W_ / 2 + 16 + (W_ - 32) * n / 5), U(cy_ + 18)), int(U(4)), fill=PURPLE + (255,))
    comp(cv, lay)
    # code-change toast from the right
    tk = smooth(seg(u, ab(8.5), ab(8.5) + 0.25)) * (1 - smooth(seg(u, ab(10.6), ab(10.9))))
    if tk > 0:
        lay = layer(); d = ImageDraw.Draw(lay); x0 = 1500 + 360 * (1 - out_cubic(tk)); y0 = 520
        d.rounded_rectangle((U(x0), U(y0), U(x0 + 330), U(y0 + 74)), int(U(16)), fill=(255, 255, 255, 255), outline=AMBER + (255,), width=int(U(2)))
        d.text((U(x0 + 20), U(y0 + 26)), 'payments/charge.py', font=MONO(U(18)), fill=INK + (255,), anchor='lm')
        d.text((U(x0 + 20), U(y0 + 52)), '+12 −3 · just now', font=ft(U(16), 'SemiBold'), fill=(190, 120, 0, 255), anchor='lm')
        comp(cv, lay, tk)
    # words
    words_on_dark(cv, u, [('Atlas', True, ab(0)), ('draws', False, ab(0.25)), ('the', False, ab(0.4)), ('whiteboard', False, ab(0.55)), ('for', False, ab(0.8)), ('you.', False, ab(0.95))], 120, 62, ab(4.8))
    words_on_dark(cv, u, [('Then', False, ab(5)), ('makes', False, ab(5.25)), ('it', False, ab(5.4)), ('yours.', True, ab(5.5))], 120, 62, ab(7.9))
    words_on_dark(cv, u, [('Colors', False, ab(8)), ('follow', False, ab(8.25)), ('your', False, ab(8.4)), ('code.', True, ab(8.5))], 120, 62, ab(10.9))
    words_on_dark(cv, u, [('Needs', False, ab(11)), ('a', False, ab(11.15)), ('metric?', False, ab(11.3)), ('Atlas', False, ab(11.8)), ('pulls', False, ab(11.95)), ('one', False, ab(12.1)), ('in.', True, ab(12.25))], 120, 62, ATLAS_LEN + 1)


# ================================================================ the dark room: people shipping code with AI, then it breaks (replaces the first film's opener)
DROOM_ERR = [(2.55, 'Build failed', '3 tests failing in refunds/'), (2.95, '500 on POST /refunds', 'payments/charge.py:88'),
             (3.35, 'API key exposed', 'committed in config.py'), (3.75, 'Who changed charge.py?', '14 files, no one reviewed'),
             (4.1, 'Deploy rolled back', 'production is down')]
DCODE = [(4, 18, 'k'), (8, 26, 'f'), (8, 14, 's'), (12, 30, 'c'), (12, 22, 's'), (8, 10, 'k'), (4, 20, 'f'), (8, 24, 'c'), (12, 16, 's'), (12, 28, 'c'),
         (8, 12, 'k'), (4, 22, 'f'), (8, 18, 's'), (12, 26, 'c'), (8, 20, 'c'), (4, 16, 'k')]
DCOL = {'k': (198, 120, 221), 'f': (97, 175, 239), 's': (152, 195, 121), 'c': (171, 178, 191)}

def _silhouette(d, cx, top, s, rim_side):
    """Back of a person at a desk: head and shoulders, black, a thin rim of screen light on one side."""
    hw, hh = 95 * s, 115 * s; sw = 330 * s
    d.ellipse((U(cx - hw), U(top), U(cx + hw), U(top + 2 * hh)), fill=(4, 5, 9, 255))
    d.rounded_rectangle((U(cx - 40 * s), U(top + 1.7 * hh), U(cx + 40 * s), U(top + 2.3 * hh)), int(U(10)), fill=(4, 5, 9, 255))
    d.rounded_rectangle((U(cx - sw), U(top + 2.15 * hh), U(cx + sw), U(top + 6 * hh)), int(U(150 * s)), fill=(4, 5, 9, 255))

def dark_open(t):
    """0 - V1_CUT: a dark room; two people ship code with an AI on one big screen; the errors pile up; the screen floods with light."""
    red = smooth(seg(t, 2.6, 4.6)); glow = lerp(np.array([0.16, 0.26, 0.55]), np.array([0.62, 0.10, 0.12]), red)
    w, h = 192, 108; yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    g = np.exp(-(((xx - 96) / 70) ** 2 + ((yy - 45) / 42) ** 2))[..., None]
    base = np.array([0.018, 0.022, 0.04], np.float32)
    cv = cv2.resize((base * (1 - g) + (base + glow * 0.32) * g).astype(np.float32), (RW, RH), interpolation=cv2.INTER_CUBIC)
    lay = layer(); d = ImageDraw.Draw(lay)
    # desk and the screen's light on it
    d.rectangle((0, U(800), RW, RH), fill=(12, 13, 20, 255))
    SX0, SY0, SX1, SY1 = 450, 150, 1470, 740
    d.rounded_rectangle((U(SX0 - 18), U(SY0 - 18), U(SX1 + 18), U(SY1 + 18)), int(U(22)), fill=(20, 21, 28, 255))
    d.rectangle((U(935), U(SY1 + 18), U(985), U(800)), fill=(18, 19, 26, 255)); d.rounded_rectangle((U(820), U(790), U(1100), U(808)), int(U(8)), fill=(22, 23, 30, 255))
    # side laptops, dim
    for lx, fl in ((90, 1), (1560, -1)):
        d.polygon([(U(lx), U(700)), (U(lx + 270), U(700)), (U(lx + 250), U(560)), (U(lx + 20), U(560))], fill=(16, 18, 30, 255))
        d.rectangle((U(lx + 30), U(570), U(lx + 240), U(690)), fill=tuple(int(18 + 40 * c) for c in glow) + (255,))
    # the screen: editor on the left, the AI chat on the right
    d.rectangle((U(SX0), U(SY0), U(SX1), U(SY1)), fill=(16, 18, 28, 255))
    d.rectangle((U(SX0), U(SY0), U(SX0 + 160), U(SY1)), fill=(20, 22, 34, 255))
    for i in range(12): d.rounded_rectangle((U(SX0 + 20), U(SY0 + 30 + 34 * i), U(SX0 + 20 + (70 + 37 * i % 60)), U(SY0 + 40 + 34 * i)), int(U(4)), fill=(60, 64, 86, 255))
    scroll = max(0.0, t - 0.4) * 9.0
    for i in range(22):
        k = int(scroll) + i; ind, ln, cl = DCODE[k % len(DCODE)]; y = SY0 + 24 + 25 * i - (scroll % 1) * 25
        if y > SY1 - 30 or y < SY0 + 10: continue
        d.text((U(SX0 + 176), U(y + 5)), str(k + 1), font=MONO(U(13)), fill=(80, 84, 104, 255), anchor='lm')
        d.rounded_rectangle((U(SX0 + 214 + 8 * ind), U(y), U(SX0 + 214 + 8 * ind + 12 * ln), U(y + 10)), int(U(4)), fill=DCOL[cl] + (255,))
    CX0 = SX1 - 330
    d.rectangle((U(CX0), U(SY0), U(SX1), U(SY1)), fill=(24, 26, 40, 255))
    d.text((U(CX0 + 20), U(SY0 + 28)), 'AI assistant', font=ft(U(17), 'SemiBold'), fill=(200, 204, 225, 255), anchor='lm')
    msgs = [(0.5, 'Add refunds to the payments API', True), (1.1, 'Done! I updated 14 files.', False), (1.7, 'Ship it.', True), (2.15, 'Deployed to production.', False)]
    yy_ = SY0 + 70
    for t0, m, me in msgs:
        if t < t0: break
        n = len(m) if me else int(len(m) * clamp((t - t0) / 0.45)); txt = m[:n]
        f = ft(U(16), 'Medium'); tw = d.textlength(m, font=f) / SS
        x0 = SX1 - 22 - tw - 28 if me else CX0 + 18
        d.rounded_rectangle((U(x0), U(yy_), U(x0 + tw + 28), U(yy_ + 40)), int(U(14)), fill=((98, 76, 230) if me else (44, 47, 70)) + (255,))
        d.text((U(x0 + 14), U(yy_ + 20)), txt, font=f, fill=(240, 240, 250, 255), anchor='lm'); yy_ += 54
    # errors pile up on the screen
    for i, (t0, a_, b_) in enumerate(DROOM_ERR):
        k = out_back(seg(t, t0, t0 + 0.3)) if t < t0 + 0.3 else 1.0
        if t < t0: continue
        x0 = SX0 + 200 + 40 * i; y0 = SY0 + 120 + 92 * i; sc = lerp(0.85, 1, k)
        d.rounded_rectangle((U(x0), U(y0), U(x0 + 470 * sc), U(y0 + 74 * sc)), int(U(14)), fill=(46, 16, 22, 255), outline=(235, 72, 72, 255), width=int(U(2)))
        d.ellipse((U(x0 + 18), U(y0 + 24), U(x0 + 44), U(y0 + 50)), fill=(235, 72, 72, 255)); d.text((U(x0 + 31), U(y0 + 37)), '!', font=fd(U(18), 'Bold'), fill=(255, 255, 255, 255), anchor='mm')
        d.text((U(x0 + 60), U(y0 + 26)), a_, font=ft(U(19), 'SemiBold'), fill=(255, 225, 225, 255), anchor='lm')
        d.text((U(x0 + 60), U(y0 + 52)), b_, font=ft(U(15)), fill=(230, 160, 160, 255), anchor='lm')
    comp(cv, lay)
    # the screen floods with light, the way out
    wf = smooth(seg(t, 4.75, V1_CUT))
    if wf > 0:
        m = np.zeros((RH, RW), np.float32); m[int(U(SY0)):int(U(SY1)), int(U(SX0)):int(U(SX1))] = 1; m = cv2.GaussianBlur(m, (0, 0), U(40) * (0.3 + wf))[..., None]
        cv[:] = cv * (1 - m * wf) + m * wf
    # the people, in front, soft (out of focus), a rim of the screen's light
    lay = layer(); d = ImageDraw.Draw(lay); _silhouette(d, 300, 610, 1.15, 1); _silhouette(d, 1640, 640, 1.05, -1)
    a = np.asarray(lay).astype(np.float32) / 255; al = cv2.GaussianBlur(a[..., 3], (0, 0), U(6))[..., None]
    rim = np.clip(cv2.GaussianBlur(a[..., 3], (0, 0), U(14)) - cv2.GaussianBlur(a[..., 3], (0, 0), U(4)), 0, 1)[..., None]
    cv[:] = cv * (1 - al) + np.array([0.015, 0.017, 0.03], np.float32) * al
    cv[:] = np.clip(cv + rim * np.array(glow, np.float32) * 1.4, 0, 1)
    # the camera: a slow push toward the screen, then into it as it turns to light
    z = lerp(1.0, 1.08, smooth(seg(t, 0, 4.6))) * lerp(1.0, 2.1, inout_cubic(seg(t, 4.6, V1_CUT)) ** 1.5)
    M = np.float32([[z, 0, (1 - z) * U(960)], [0, z, (1 - z) * U(445)]])
    cv = cv2.warpAffine(cv, M, (RW, RH), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    # the words, white then red
    old = F2.INK; F2.INK = WHT
    try:
        words(cv, t, [('Your', False, 0.3), ('AI', False, 0.42), ('writes', False, 0.54), ('code', False, 0.66), ('fast.', True, 0.78)], 940, size=66, t_out=2.0)
        words(cv, t, [('But', False, 2.1), ('nobody', False, 2.22), ('knows', False, 2.34), ('what', False, 2.46), ('it', False, 2.58), ('built.', False, 2.7)], 940, size=66, t_out=4.4)
        F2.INK = (255, 96, 96)
        words(cv, t, [('Until', False, V1_HIT), ('it', False, V1_HIT + 0.08), ('breaks.', False, V1_HIT + 0.16)], 940, size=74, t_out=V1_CUT - 0.05)
    finally: F2.INK = old
    return cv


# ================================================================ the Plovane library (in the reuse scene): open source from Hugging Face and GitHub
LOGOS = {n: Image.open(os.path.join(HERE, 'assets', n)).convert('RGBA') for n in ('logo_hf.png', 'logo_github.png')}

def library_panel(cv, d0, x0, y0, x1, a, u0, u):
    if a <= 0: return
    base = d0._image; sub = Image.new('RGBA', base.size, (0, 0, 0, 0)); d = ImageDraw.Draw(sub)   # its own layer, blended over the card
    _library_panel(d, x0, y0, x1, a, u0, u); base.alpha_composite(sub)

def _library_panel(d, x0, y0, x1, a, u0, u):
    A = lambda v: int(255 * clamp(v))
    d.rounded_rectangle((U(x0), U(y0), U(x1), U(y0 + 230)), int(U(18)), fill=mixw(PURPLE, 0.05) + (A(a),), outline=mixw(PURPLE, 0.35) + (A(a),), width=int(U(2)))
    d.text((U(x0 + 24), U(y0 + 34)), 'Searching the Plovane library', font=ft(U(21), 'SemiBold'), fill=INK + (A(a),), anchor='lm')
    for i, (logo, name) in enumerate((('logo_hf.png', 'Hugging Face'), ('logo_github.png', 'GitHub'))):
        k = smooth(seg(u, u0 + 0.15 + 0.15 * i, u0 + 0.4 + 0.15 * i)) * a
        lx = x0 + 24 + 250 * i; ly = y0 + 70
        d.rounded_rectangle((U(lx), U(ly), U(lx + 232), U(ly + 64)), int(U(14)), fill=(255, 255, 255, A(k)), outline=(226, 224, 240, A(k)), width=int(U(2)))
        li = LOGOS[logo]; sz = int(U(40)); li = li.resize((int(sz * li.width / li.height), sz), Image.LANCZOS)
        li.putalpha(li.split()[3].point(lambda v: int(v * k))); d._image.alpha_composite(li, (int(U(lx + 14)), int(U(ly + 12))))
        d.text((U(lx + 68), U(ly + 32)), name, font=ft(U(20), 'SemiBold'), fill=INK + (A(k),), anchor='lm')
    d.text((U(x0 + 24), U(y0 + 168)), 'Open-source code, matched to your file', font=ft(U(18)), fill=GREY + (A(a),), anchor='lm')
    d.text((U(x0 + 24), U(y0 + 196)), 'and verified before your agent uses it', font=ft(U(18)), fill=GREY + (A(a),), anchor='lm')


# ================================================================ the garden: Plovane asks to save what worked; the library grows like a tree, project after project
LEAVES = ['retry_with_backoff', 'refund_flow', 'stripe_client', 'auth_session', 'rate_limit', 'ledger_entry', 'webhooks', 'test_billing',
          'idempotency', 'audit_log', 'pagination', 'feature_flags']
def gb(n): return 0.32 + ABT * n

def garden_bg(u):
    w, h = 384, 216
    yy = np.mgrid[0:h, 0:w][0].astype(np.float32) / h; xx = np.mgrid[0:h, 0:w][1].astype(np.float32) / w
    sky = (1 - yy[..., None]) * np.array([0.86, 0.94, 0.90], np.float32) + yy[..., None] * np.array([0.98, 0.97, 0.90], np.float32)
    sun = np.exp(-(((xx - 0.8) / 0.25) ** 2 + ((yy - 0.12) / 0.25) ** 2))[..., None] * np.array([1.0, 0.97, 0.85], np.float32)
    out = sky * (1 - 0.6 * sun[..., :1]) + sun * 0.6
    for k, (base_, amp, fr, ph, col) in enumerate([(0.62, 0.05, 2.1, 0.3, (0.70, 0.83, 0.66)), (0.70, 0.06, 1.4, 1.9, (0.50, 0.72, 0.48)), (0.80, 0.05, 1.1, 3.1, (0.33, 0.58, 0.36))]):
        drift = u * 0.006 * (k + 1)
        ridge = base_ + amp * np.sin((xx + drift) * fr * 6.28 + ph) + amp * 0.4 * np.sin((xx + drift) * fr * 15 + ph * 2)
        m = np.clip((yy - ridge) * 300, 0, 1)[..., None]; out = out * (1 - m) + np.array(col, np.float32) * m
    cv = cv2.resize(out.astype(np.float32), (RW, RH), interpolation=cv2.INTER_CUBIC)
    return cv

def _branches(x, y, ang, ln, depth, g, out, seed=1):
    """Grow a tree: each branch appears once its parent has grown; returns line segments and leaf points."""
    if depth == 0 or g <= 0: return
    p = clamp(g); ex, ey = x + math.cos(ang) * ln * p, y - math.sin(ang) * ln * p
    out['seg'].append((x, y, ex, ey, depth))
    if p < 1: return
    if depth <= 3: out['leaf'].append((ex, ey, seed, clamp((g - 1) * 2.5)))   # a leaf grows in once its branch is done
    rs = (seed * 9301 + 49297) % 233280
    for j, da in enumerate((0.42 + 0.1 * (rs % 3), -0.38 - 0.1 * (rs % 2))):
        _branches(ex, ey, ang + da, ln * 0.74, depth - 1, (g - 1) * 1.6, out, seed * 2 + j)

def sc_garden(cv, u):
    cv[:] = garden_bg(u)
    lay = layer(); d = ImageDraw.Draw(lay); A = lambda v: int(255 * clamp(v))
    GX, GY = 960, 900                                                   # where the seed lands
    # soil
    d.ellipse((U(GX - 260), U(GY - 30), U(GX + 260), U(GY + 50)), fill=(120, 92, 64, 255))
    d.ellipse((U(GX - 230), U(GY - 40), U(GX + 230), U(GY + 20)), fill=(140, 108, 76, 255))
    # the tree grows from the seed
    g = seg(u, gb(4.5), gb(13)) * 6.2; tree = {'seg': [], 'leaf': []}
    sway = 0.03 * math.sin(u * 1.3)
    _branches(GX, GY - 20, math.pi / 2 + sway, 210, 6, g, tree)
    for x0, y0, x1, y1, dep in tree['seg']:
        d.line((U(x0), U(y0), U(x1), U(y1)), fill=(96, 70, 48, 255), width=max(1, int(U(4 + 3.2 * dep))))
    for i, (lx, ly, sd, gm) in enumerate(tree['leaf']):
        h_ = (sd * 7919) % 97 / 97; k = smooth(seg(u, gb(6.2) + 0.9 * h_, gb(6.2) + 0.9 * h_ + 0.35)) * smooth(gm)
        if k <= 0: continue
        for j in range(3):
            col = [(118, 196, 120), (96, 178, 110), (146, 208, 128), (84, 160, 98)][(sd + j) % 4]
            ox, oy = 22 * math.cos(sd + j * 2.1), 16 * math.sin(sd * 1.7 + j * 2.1); r = (30 - 5 * j) * k
            d.ellipse((U(lx + ox - r), U(ly + oy - r * 0.85), U(lx + ox + r), U(ly + oy + r * 0.85)), fill=col + (255,))
    # some leaves are named: the code saved to the library (spread out so the labels never touch)
    full = {'seg': [], 'leaf': []}; _branches(GX, GY - 20, math.pi / 2 + sway, 210, 6, 99, full)   # pick the named leaves on the grown tree,
    named = []                                                          # so the labels never jump from leaf to leaf as it grows
    for lf in sorted(full['leaf'], key=lambda q: (q[2] * 7919) % 97):
        if all(abs(lf[0] - n[0]) > 190 or abs(lf[1] - n[1]) > 44 for n in named): named.append(lf)
    named = named[:9]; now = {q[2]: q for q in tree['leaf']}
    for i, (lx, ly, sd, _) in enumerate(named):
        if sd not in now: continue
        lx, ly = now[sd][0], now[sd][1]
        k = smooth(seg(u, gb(8) + 0.12 * i, gb(8) + 0.12 * i + 0.3)) * smooth(now[sd][3])
        if k <= 0: continue
        name = LEAVES[i % len(LEAVES)]; f = MONO(U(16)); tw = d.textlength(name, font=f) / SS
        d.rounded_rectangle((U(lx - tw / 2 - 12), U(ly - 16), U(lx + tw / 2 + 12), U(ly + 16)), int(U(16)), fill=(255, 255, 255, A(k)), outline=(80, 160, 100, A(k)), width=int(U(2)))
        d.text((U(lx), U(ly)), name, font=f, fill=(30, 100, 60, A(k)), anchor='mm')
    comp(cv, lay)
    lay = layer(); d = ImageDraw.Draw(lay)                              # grass along the bottom, swaying
    for i in range(140):
        x = (i * 137.5) % 1960 - 20; hh = 40 + (i * 53) % 70; lean = 10 * math.sin(u * 1.6 + i * 0.7) + ((i * 31) % 21 - 10)
        col = [(70, 140, 80), (92, 160, 92), (60, 122, 70)][i % 3]
        d.polygon([(U(x - 6), U(1085)), (U(x + 6), U(1085)), (U(x + lean), U(1085 - hh))], fill=col + (255,))
    comp(cv, lay)
    lay = layer(); d = ImageDraw.Draw(lay)                              # out-of-focus leaves in the near corners
    for i, (x, y, r) in enumerate([(-40, 60, 170), (120, -40, 130), (60, 220, 110), (1980, 80, 180), (1820, -50, 140), (1900, 260, 120)]):
        sw = 8 * math.sin(u * 1.1 + i)
        d.ellipse((U(x - r + sw), U(y - r * 0.6), U(x + r + sw), U(y + r * 0.6)), fill=[(52, 110, 62), (70, 132, 76)][i % 2] + (235,))
    a_ = np.asarray(lay).astype(np.float32) / 255; a_ = cv2.GaussianBlur(a_, (0, 0), U(18))
    cv[:] = cv * (1 - a_[..., 3:]) + a_[..., :3] / np.maximum(a_[..., 3:], 1e-3) * a_[..., 3:]
    # the save prompt: Plovane offers to keep what worked
    pk = out_quint(seg(u, 0.1, 0.55)); gone = inout_cubic(seg(u, gb(3.2), gb(4.4)))
    if gone < 1:
        lay = layer(); d = ImageDraw.Draw(lay)
        sc = lerp(1, 0.04, gone); cx, cy = lerp(960, GX, gone), lerp(470, GY - 30, gone ** 2)
        W_, H_ = 780 * sc, 350 * sc; x0, y0 = cx - W_ / 2, cy - H_ / 2 + 30 * (1 - pk)
        if gone < 0.85:
            soft_shadow(cv, (U(x0), U(y0), U(x0 + W_), U(y0 + H_)), U(28 * sc), 0.16 * pk)
            d.rounded_rectangle((U(x0), U(y0), U(x0 + W_), U(y0 + H_)), int(U(28 * sc)), fill=(255, 255, 255, A(pk)), outline=(226, 224, 240, A(pk)), width=int(U(2)))
            if sc > 0.6:
                q = lambda v: v * sc
                lg = LOGO.resize((int(U(q(34))), int(U(q(34)) * LOGO.height / LOGO.width)), Image.LANCZOS); lg.putalpha(lg.split()[3].point(lambda v: int(v * pk)))
                d._image.alpha_composite(lg, (int(U(x0 + q(36))), int(U(y0 + q(30)))))
                d.text((U(x0 + q(84)), U(y0 + q(48))), 'Plovane', font=fd(U(q(24)), 'SemiBold'), fill=INK + (A(pk),), anchor='lm')
                d.text((U(x0 + q(36)), U(y0 + q(104))), 'Save these to your library?', font=fd(U(q(34)), 'SemiBold'), fill=INK + (A(pk),), anchor='lm')
                for i, (nm, why) in enumerate((('retry_with_backoff', 'reused 3 times'), ('refund_flow', 'tests passing'))):
                    yy = y0 + q(196 + 44 * i)
                    d.text((U(x0 + q(36)), U(yy)), '✓', font=ft(U(q(22)), 'SemiBold'), fill=GREEN + (A(pk),), anchor='lm')
                    d.text((U(x0 + q(66)), U(yy)), nm, font=MONO(U(q(22))), fill=INK + (A(pk),), anchor='lm')
                    d.text((U(x0 + W_ - q(36)), U(yy)), why, font=ft(U(q(19))), fill=GREY + (A(pk),), anchor='rm')
                d.text((U(x0 + q(36)), U(y0 + q(142))), 'Your next project can reuse them and spend fewer tokens.', font=ft(U(q(19))), fill=GREY + (A(pk),), anchor='lm')
                press = math.exp(-max(0, u - gb(3)) * 8) if u > gb(3) else 0
                bx1 = x0 + W_ - q(36); bx0 = bx1 - q(210); by0 = y0 + q(272)
                d.rounded_rectangle((U(bx0), U(by0), U(bx1), U(by0 + q(52))), int(U(q(26))), fill=mx((140, 120, 255), PURPLE, 1 - press) + (A(pk),))
                d.text((U((bx0 + bx1) / 2), U(by0 + q(26))), 'Save to library', font=ft(U(q(20)), 'SemiBold'), fill=(255, 255, 255, A(pk)), anchor='mm')
        else:
            r = 12; d.ellipse((U(cx - r), U(cy - r), U(cx + r), U(cy + r)), fill=(120, 90, 230, 255))
        comp(cv, lay)
        if pk > 0 and u < gb(3.2):                                      # the cursor goes to Save and clicks
            cl = layer(); dc = ImageDraw.Draw(cl); p = inout_cubic(seg(u, gb(1.2), gb(2.8)))
            F2.cursor(dc, U(lerp(1300, 1240, p)), U(lerp(840, 612, p)), 1.0 - 0.1 * (u > gb(3))); comp(cv, cl, pk)
    # projects along the bottom: each one starts with more of the library and spends fewer tokens
    lay = layer(); d = ImageDraw.Draw(lay)
    for i, (nm, pct) in enumerate((('Project 1', 1.0), ('Project 2', 0.62), ('Project 3', 0.41))):
        k = out_quint(seg(u, gb(11 + 0.6 * i), gb(11 + 0.6 * i) + 0.35))
        if k <= 0: continue
        x0, y0 = [(110, 330), (1480, 330), (1480, 520)][i]; y0 += 20 * (1 - k)
        d.rounded_rectangle((U(x0), U(y0), U(x0 + 330), U(y0 + 130)), int(U(20)), fill=(255, 255, 255, A(k * 0.96)), outline=(200, 226, 204, A(k)), width=int(U(2)))
        d.text((U(x0 + 24), U(y0 + 34)), nm, font=fd(U(24), 'SemiBold'), fill=INK + (A(k),), anchor='lm')
        d.text((U(x0 + 306), U(y0 + 34)), f'{int(pct * 100)}% tokens', font=ft(U(18), 'SemiBold'), fill=((30, 130, 80) if i else GREY) + (A(k),), anchor='rm')
        fk = smooth(seg(u, gb(11 + 0.6 * i) + 0.2, gb(11 + 0.6 * i) + 0.9))
        d.rounded_rectangle((U(x0 + 24), U(y0 + 74), U(x0 + 306), U(y0 + 86)), int(U(6)), fill=(232, 238, 232, A(k)))
        d.rounded_rectangle((U(x0 + 24), U(y0 + 74), U(x0 + 24 + 282 * pct * fk + 1), U(y0 + 86)), int(U(6)), fill=(GREEN if i else GREY) + (A(k),))
        d.text((U(x0 + 24), U(y0 + 108)), ['starts from scratch', 'starts with 9 saved blocks', 'starts with 21 saved blocks'][i], font=ft(U(16)), fill=GREY + (A(k),), anchor='lm')
    ik = smooth(seg(u, gb(12.5), gb(12.5) + 0.3))
    if ik > 0: d.text((U(1810), U(680)), 'illustrative numbers', font=ft(U(15)), fill=GREY + (A(ik),), anchor='rm')
    comp(cv, lay)
    glow_plate(cv, 960, 130, 1300, 170, 0.6)
    words(cv, u, [('Save', False, gb(3.5)), ('what', False, gb(3.75)), ('works.', True, gb(4.0))], 130, size=72, t_out=gb(7.8))
    words(cv, u, [('Your', False, gb(8)), ('library', True, gb(8.25)), ('grows', False, gb(8.5)), ('with', False, gb(8.65)), ('every', False, gb(8.8)), ('build.', False, gb(9.0))], 130, size=66, t_out=gb(10.9))
    words(cv, u, [('Each', False, gb(11)), ('project', False, gb(11.2)), ('starts', False, gb(11.4)), ('further', True, gb(11.6)), ('ahead.', True, gb(11.8))], 130, size=66, t_out=GREEN_LEN + 1)


def camera_fx(cv, t):
    for c, dr, amt in ZOOMS:                                                 # zoom-blur on the big transitions
        z = amt * math.exp(-((t - c) / 0.17) ** 2)
        if z > 0.04:
            acc = cv.copy(); n = 6
            for j in range(1, n + 1):
                M = cv2.getRotationMatrix2D((RW / 2, RH / 2), 0, 1 + dr * 0.11 * z * j / n)
                acc += cv2.warpAffine(cv, M, (RW, RH), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            cv = acc / (n + 1)
    return cv


def core_base(t):
    if t < V1_CUT: return dark_open(t)
    tt = t - OPEN; cv = background(tt)
    collapse(cv, t)
    if L0 <= tt < L0 + LD: sc_layers(cv, tt)
    elif S0 <= tt < S1: sc_scroll(cv, tt)
    else:
        t2 = tt if tt < L0 else tt - LDO
        for a, b, fn in SCENES:
            if a <= t2 < b: fn(cv, t2)
    cv = camera_fx(cv, t)
    fade = smooth(seg(t, DUR0 - 1.2, DUR0))
    return cv * (1 - fade) + fade


def core_one(f):
    """Film time -> frame: the two inserted scenes, otherwise the base film at its own time; a slow camera drift on some shots."""
    if MCP_AT <= f < MCP_AT + MCP_LEN: cv = background(f - OPEN); sc_mcp(cv, f - MCP_AT)
    elif REUSE_AT <= f < REUSE_AT + REUSE_LEN: cv = background(f - OPEN); sc_reuse(cv, f - REUSE_AT)
    elif GREEN_AT <= f < GREEN_AT + GREEN_LEN: cv = background(f - OPEN); sc_garden(cv, f - GREEN_AT)
    elif ATLAS_AT <= f < ATLAS_AT + ATLAS_LEN: cv = background(f - OPEN); sc_atlas(cv, f - ATLAS_AT)
    else: cv = core_base(base_of(f))
    for keys in CAM:                                                    # the camera: eased moves between keyframes
        if keys[0][0] <= f < keys[-1][0]:
            k = max(i for i in range(len(keys) - 1) if keys[i][0] <= f); (f0, z0, x0, y0), (f1, z1, x1, y1) = keys[k], keys[k + 1]
            p = inout_cubic(seg(f, f0, f1)); sc, cx, cy = lerp(z0, z1, p), lerp(x0, x1, p), lerp(y0, y1, p)
            M = np.float32([[sc, 0, (1 - sc) * U(cx)], [0, sc, (1 - sc) * U(cy)]])
            cv = cv2.warpAffine(cv, M, (RW, RH), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return cv


def core(f):
    """Push transitions: the last frame of a shot slides out while the next shot slides in, already playing."""
    for B, dr in PUSHES:
        if B <= f < B + PUSH_D:
            p = inout_cubic((f - B) / PUSH_D); a = core_one(B - 1e-3); b = core_one(f); sh = int(RW * p)
            if sh <= 0: return a
            out = np.empty_like(a)
            if dr > 0: out[:, :RW - sh] = a[:, sh:]; out[:, RW - sh:] = b[:, :sh]
            else: out[:, sh:] = a[:, :RW - sh]; out[:, :sh] = b[:, RW - sh:]
            return out
    return core_one(f)


# ================================================================ v4 Acts 1-2: the fix-it loop in a gloomy room; Plovane boots on the same monitor
V4_N = 16.0                                          # length of the new opening; the old film continues from its own 9.0
V4_SHIFT = V4_N - 9.0
QUAD = np.float32([[292, 156 - 8], [1146, 234 - 8], [1152, 666 - 8], [298, 700 - 8]])   # the monitor's screen in the plate (1920 wide)
SCW, SCH = 1600, 900                                 # the screen's own pixels

@lru_cache(1)
def desk_plate():
    im = cv2.cvtColor(cv2.imread(os.path.join(HERE, 'assets', 'plates', 'desk_dark_12.png')), cv2.COLOR_BGR2RGB)
    im = cv2.resize(im, (1920, 1097), interpolation=cv2.INTER_LANCZOS4)[8:1088]
    m = np.zeros(im.shape[:2], np.uint8); cv2.circle(m, (786, 716 - 8), 22, 255, -1)       # paint out the maker's logo on the chin
    im = cv2.inpaint(im, m, 9, cv2.INPAINT_TELEA)
    im = cv2.resize(im, (RW, RH), interpolation=cv2.INTER_CUBIC) if SS != 1 else im
    return im.astype(np.float32) / 255

CODE_V4 = [('def ', 'k'), ('refund', 'f'), ('(payment_id, amount):', 'c')], [('    charge = ', 'c'), ('stripe', 'f'), ('.Charge.retrieve(payment_id)', 'c')], \
    [('    if ', 'k'), ('amount > charge.amount:', 'c')], [('        raise ', 'k'), ('ValueError', 'f'), ('("too much")', 's')], \
    [('    r = ', 'c'), ('stripe', 'f'), ('.Refund.create(charge=charge.id,', 'c')], [('                            amount=amount)', 'c')], \
    [('    ledger', 'f'), ('.record(r.id, -amount)', 'c')], [('    return ', 'k'), ('r', 'c')], [('', 'c')], \
    [('def ', 'k'), ('retry', 'f'), ('(fn, tries=3):', 'c')], [('    for ', 'k'), ('i ', 'c'), ('in ', 'k'), ('range(tries):', 'c')], \
    [('        try: return ', 'k'), ('fn()', 'c')], [('        except ', 'k'), ('Exception:', 'f'), (' sleep(2 ** i)', 'c')], [('', 'c')], \
    [('@app.post', 'f'), ('("/refunds")', 's')], [('def ', 'k'), ('create_refund', 'f'), ('(req):', 'c')], \
    [('    return ', 'k'), ('retry(', 'c'), ('lambda', 'k'), (': refund(req.id, req.amt))', 'c')]
CCOL = {'k': (198, 120, 221), 'f': (97, 175, 239), 's': (152, 195, 121), 'c': (200, 204, 214)}
LOOP = [(2.4, 'fix this', 3.1, 'Fixed it! I updated 6 files.', 3.7), (4.9, 'fix it', 5.6, 'Done. It should work now.', 6.2),
        (7.4, 'fix that', 8.1, "Sorry, I couldn't fix this. The tests still fail.", None)]
ERRS = [(0.6, 3, "TypeError: 'NoneType' has no attribute 'amount'"), (3.7, 6, '500 on POST /refunds'), (3.9, 12, 'test_refund_partial failed'),
        (6.2, 4, 'KeyError: payment_id'), (6.4, 16, 'test_retry failed: timeout'), (8.6, 7, 'ImportError: ledger')]
def tokens_at(t):
    keys = [(0, 212480), (2.4, 236000), (3.4, 418000), (4.9, 452000), (5.9, 690000), (7.4, 731000), (8.4, 905000), (10.6, 1042880)]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t < t1: return int(v0 + (v1 - v0) * smooth(seg(t, t0, t1)))
    return keys[-1][1]

def screen_v4(t):
    """The monitor's picture: an editor with errors piling up, the AI chat going round in circles, the token count."""
    im = Image.new('RGB', (SCW, SCH), (22, 23, 28)); d = ImageDraw.Draw(im); fm = MONO(21); fu = FT(19, 'Medium'); fb = FT(19, 'SemiBold')
    d.rectangle((0, 0, SCW, 44), fill=(30, 31, 38)); d.text((24, 22), 'refunds/client.py', font=fb, fill=(220, 222, 232), anchor='lm')
    d.rectangle((0, 44, 1040, SCH), fill=(22, 23, 28))
    nerr = sum(1 for t0, _, _ in ERRS if t >= t0)
    for i, line in enumerate(CODE_V4):
        y = 70 + 36 * i; d.text((50, y), str(i + 1), font=fm, fill=(86, 90, 106), anchor='rm'); x = 70
        for txt, k in line: d.text((x, y), txt, font=fm, fill=CCOL[k], anchor='lm'); x += d.textlength(txt, font=fm)
    for t0, ln, msg in ERRS:                                            # red squiggles and gutter dots on the failing lines
        if t < t0: continue
        y = 70 + 36 * (ln - 1) + 15
        for x in range(74, 74 + 520, 12): d.line((x, y, x + 6, y + 4), fill=(240, 80, 80), width=2); d.line((x + 6, y + 4, x + 12, y), fill=(240, 80, 80), width=2)
        d.ellipse((56, y - 22, 66, y - 12), fill=(240, 80, 80))
    d.rectangle((0, SCH - 170, 1040, SCH), fill=(26, 27, 33)); d.text((24, SCH - 146), f'PROBLEMS  {nerr}', font=fb, fill=(240, 110, 110) if nerr else (150, 150, 160), anchor='lm')
    for j, (t0, ln, msg) in enumerate([e for e in ERRS if t >= e[0]][-4:]):
        d.text((24, SCH - 110 + 30 * j), f'●  {msg}', font=FT(17, 'Medium'), fill=(236, 120, 120), anchor='lm')
    # the chat
    CX = 1040; d.rectangle((CX, 0, SCW, SCH), fill=(30, 31, 40)); d.line((CX, 0, CX, SCH), fill=(48, 50, 62), width=2)
    d.text((CX + 24, 22), 'AI assistant', font=fb, fill=(220, 222, 232), anchor='lm')
    tk = tokens_at(t); col = (240, 96, 96) if tk >= 1_000_000 else (200, 204, 220)
    d.text((SCW - 22, 22), f'{tk:,} tokens', font=FT(19, 'SemiBold'), fill=col, anchor='rm')
    msgs = [(1.0, 'add refunds to the payments API', True), (1.6, 'Done! Refunds are in. 14 files changed.', False)]
    typing = None
    for t_me, me, t_ai, ai, _ in LOOP:
        if t >= t_me + 0.5: msgs.append((t_me + 0.5, me, True))
        elif t >= t_me: typing = me[:int(len(me) * clamp((t - t_me) / 0.45))]
        if t >= t_ai: msgs.append((t_ai, ai, False))
    yy = 70; shown = [m for m in msgs if t >= m[0]][-7:]
    for t0, m, me in shown:
        n = len(m) if me else int(len(m) * clamp((t - t0) / 0.5)); txt = m[:n]; w = min(470, d.textlength(m, font=fu) + 32)
        x0 = SCW - 20 - w if me else CX + 20
        d.rounded_rectangle((x0, yy, x0 + w, yy + 44), 14, fill=(84, 70, 200) if me else (46, 48, 64)); d.text((x0 + 16, yy + 22), txt, font=fu, fill=(240, 240, 248), anchor='lm'); yy += 58
    d.rounded_rectangle((CX + 20, SCH - 74, SCW - 20, SCH - 22), 14, fill=(40, 42, 54), outline=(70, 72, 92), width=2)
    d.text((CX + 40, SCH - 48), (typing if typing is not None else '') + ('▏' if (t * 2.2) % 1 < 0.6 else ''), font=fu, fill=(236, 236, 246), anchor='lm')
    return np.asarray(im).astype(np.float32) / 255

def screen_tex(t):
    """The monitor's picture at opener time t, 16:9 (for the Blender monitor): the AI loop, black, then Plovane boots."""
    if t < 12.0: sc = screen_v4(t) * (1 - smooth(seg(t, 11.6, 12.0)))
    elif t < 12.8: return np.zeros((RH, RW, 3), np.float32)
    else: return core(t - V4_SHIFT) * smooth(seg(t, 12.8, 13.2))
    return cv2.resize(sc, (RW, RH), interpolation=cv2.INTER_CUBIC)

BL_DIR = os.path.join(os.path.dirname(HERE), '..', 'shots', 'desk_open')     # the Blender opener (GPU), one PNG per frame
HAVE_BL = os.path.exists(os.path.join(BL_DIR, f'f_{int(V4_N * FPS):04d}.png'))

SCR_K0, SCR_K1, SCR_SRC = 392, 482, 461                                # the dolly into the monitor: frames whose screen gets the clean card
@lru_cache(1)
def _screen_track():
    """the lit screen's rectangle in every frame of the dolly (smoothed, so it can't jitter), and the clean card from a settled frame"""
    ks = np.arange(SCR_K0 + 1, SCR_SRC + 1); R = []
    for k in ks:
        g = cv2.cvtColor(cv2.imread(os.path.join(BL_DIR, f'f_{k:04d}.png')), cv2.COLOR_BGR2GRAY)
        n, _, st, _ = cv2.connectedComponentsWithStats((g > 150).astype(np.uint8)); i = 1 + np.argmax(st[1:, 4])
        x, y, w, h = st[i][:4]; R.append([x, y, x + w, y + h])
    R = np.float64(R); fit = {}
    for j in range(4): fit[j] = np.polyfit(ks, R[:, j], 5)
    ks2 = np.arange(450, 473); R2 = []                                    # the last frames, where the screen outgrows the frame: extrapolate
    for k in ks2:
        g = cv2.cvtColor(cv2.imread(os.path.join(BL_DIR, f'f_{k:04d}.png')), cv2.COLOR_BGR2GRAY)
        n, _, st, _ = cv2.connectedComponentsWithStats((g > 150).astype(np.uint8)); i = 1 + np.argmax(st[1:, 4])
        x, y, w, h = st[i][:4]; R2.append([x, y, x + w, y + h])
    R2 = np.float64(R2); fit2 = {j: np.polyfit(ks2, R2[:, j], 2) for j in range(4)}
    src = cv2.cvtColor(cv2.imread(os.path.join(BL_DIR, f'f_{SCR_SRC:04d}.png')), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    x0, y0, x1, y1 = [int(round(np.polyval(fit[j], SCR_SRC))) for j in range(4)]; card = src[y0:y1, x0:x1].copy()
    u8 = (card * 255).astype(np.uint8); base = cv2.medianBlur(cv2.medianBlur(u8, 31), 31).astype(np.float32) / 255   # the card without its marks
    card, base = _retitle(card, base)
    return (fit, fit2), card, base

def _retitle(card, base):
    """the card says what the voice says: Introducing Plovane. (same type, colours and place as the rendered Meet Plovane.)"""
    from PIL import Image, ImageDraw
    d = np.abs(card - base).sum(2) > 0.25; band = d[560:740]; ys, xs = np.where(band); y0, y1 = 560 + ys.min(), 560 + ys.max()
    ink = np.median(card[y0:y1 + 1, xs.min():xs.min() + 200][d[y0:y1 + 1, xs.min():xs.min() + 200]], 0)
    pr = card[y0:y1 + 1, xs.max() - 360:xs.max()]; pm = d[y0:y1 + 1, xs.max() - 360:xs.max()]
    pur0, pur1 = np.median(pr[:, :120][pm[:, :120]], 0), np.median(pr[:, -120:][pm[:, -120:]], 0)
    out = card.copy(); ya, yb = y0 - 16, y1 + 18                          # clear the old title: the smooth screen above and below, blended
    top_, bot_ = cv2.GaussianBlur(card[ya - 6:ya], (0, 0), 3).mean(0), cv2.GaussianBlur(card[yb:yb + 6], (0, 0), 3).mean(0)
    w_ = np.linspace(0, 1, yb - ya)[:, None, None]; fill = top_[None] * (1 - w_) + bot_[None] * w_
    e_ = np.minimum(np.arange(yb - ya), np.arange(yb - ya)[::-1])[:, None, None]; e_ = np.clip(e_ / 7.0, 0, 1)
    out[ya:yb] = card[ya:yb] * (1 - e_) + fill * e_
    def clear(img, a0, b0):
        t_, b_ = cv2.GaussianBlur(img[a0 - 6:a0], (0, 0), 3).mean(0), cv2.GaussianBlur(img[b0:b0 + 6], (0, 0), 3).mean(0)
        w2 = np.linspace(0, 1, b0 - a0)[:, None, None]; e2 = np.clip(np.minimum(np.arange(b0 - a0), np.arange(b0 - a0)[::-1])[:, None, None] / 7.0, 0, 1)
        img = img.copy(); img[a0:b0] = img[a0:b0] * (1 - e2) + (t_[None] * (1 - w2) + b_[None] * w2) * e2; return img
    ly = 250 + np.where(d[250:560, 600:1250].any(1))[0]; plain = clear(out, ly.min() - 16, ly.max() + 18)    # the screen with nothing on it
    capH = y1 - y0 + 1; f = F2.FD(capH / 0.727 * 0.98); a, b = 'Introducing ', 'Plovane.'
    wa, wb = f.getlength(a), f.getlength(b); W = card.shape[1]; x0 = (W - wa - wb) / 2
    asc = f.getbbox('M')[1]; top = y0 - asc
    def mask(txt):
        im = Image.new('L', (W, card.shape[0]), 0); ImageDraw.Draw(im).text((0, top), txt, font=f, fill=255); return np.float32(im) / 255
    ma, mb = mask(a), mask(b)
    ma = np.roll(ma, int(round(x0)), 1); mb = np.roll(mb, int(round(x0 + wa)), 1)
    gx = np.clip((np.arange(W) - (x0 + wa)) / max(1, wb), 0, 1)[None, :, None]
    pur = pur0[None, None] * (1 - gx) + pur1[None, None] * gx
    out = out * (1 - ma[..., None]) + ink * ma[..., None]
    out = out * (1 - mb[..., None]) + pur * mb[..., None]
    return out, plain

def clean_screen(im, k, t):
    """the monitor powers on to a plain screen and Meet Plovane. fades up on it: no particles, no rings, nothing flashy"""
    (fit, fit2), card, base = _screen_track()
    x0, y0, x1, y1 = [float(np.polyval(fit2[j] if k > 456 else fit[j], k)) for j in range(4)]
    H, W = im.shape[:2]; X0, Y0, X1, Y1 = max(0, int(x0) - 2), max(0, int(y0) - 2), min(W, int(np.ceil(x1)) + 2), min(H, int(np.ceil(y1)) + 2)
    sx, sy = (x1 - x0) / card.shape[1], (y1 - y0) / card.shape[0]
    M = np.float32([[sx, 0, x0 - X0], [0, sy, y0 - Y0]]); sz = (X1 - X0, Y1 - Y0)
    a_ = smooth(seg(t, 13.35, 14.05)) * (1 - smooth(seg(t, 15.55, 15.9)))   # the marks fade up once the screen is on, and clear for the app
    c = base + (card - base) * a_
    wc = cv2.warpAffine(c, M, sz, flags=cv2.INTER_AREA if sx < 1 else cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    m = cv2.warpAffine(np.ones(card.shape[:2], np.float32), M, sz, flags=cv2.INTER_LINEAR); m = cv2.GaussianBlur(m, (0, 0), 0.8)[..., None]
    reg = im[Y0:Y1, X0:X1]; inside = m[..., 0] > 0.9
    gain = np.median(reg[inside], 0) / np.maximum(np.median(wc[inside], 0), 1e-3) if inside.any() else 1.0   # the screen's own brightness as it powers on
    gain = np.clip(gain, 0, 1.2) if a_ < 1 else gain * 0 + 1.0 * np.clip(gain, 0, 1.2)
    out = im.copy(); out[Y0:Y1, X0:X1] = reg * (1 - m) + np.clip(wc * gain, 0, 1) * m
    return out

def opener_bl(t):
    k = min(int(V4_N * FPS), 1 + int(round(t * FPS)))
    im = cv2.cvtColor(cv2.imread(os.path.join(BL_DIR, f'f_{k:04d}.png')), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    if SCR_K0 <= k < SCR_K1: im = clean_screen(im, k, t)
    cv = cv2.resize(im, (RW, RH), interpolation=cv2.INTER_CUBIC) if (im.shape[1], im.shape[0]) != (RW, RH) else im
    old = F2.INK; F2.INK = (245, 245, 250)
    try: words(cv, t, [('1,042,880', False, 11.95), ('tokens.', False, 12.05), ('Still', False, 12.2), ('broken.', False, 12.3)], 950, size=64, t_out=13.1)
    finally: F2.INK = old
    hb = smooth(seg(t, V4_N - 0.3, V4_N))
    if hb > 0: cv = cv * (1 - hb) + frame_at_v3(t - V4_SHIFT) * hb
    return cv

def _cam(z, cx, cy): return np.float32([[z, 0, (1 - z) * U(cx)], [0, z, (1 - z) * U(cy)], [0, 0, 1]])

def opener_v4(f):
    t = f
    # the camera: dolly in; push into the token count; ease back; hold while it boots; fly into the screen
    qc = QUAD.mean(0); counter = (1110, 205)
    keys = [(0, 1.0, *qc), (9.0, 1.16, *qc), (10.4, 2.3, *counter), (11.9, 2.3, *counter), (12.7, 1.18, *qc), (13.9, 1.22, *qc), (V4_N, 1.9, *qc)]
    for (t0, z0, x0, y0), (t1, z1, x1, y1) in zip(keys, keys[1:]):
        if t < t1: p = inout_cubic(seg(t, t0, t1)); z, cx, cy = lerp(z0, z1, p), lerp(x0, x1, p), lerp(y0, y1, p); break
    else: z, cx, cy = keys[-1][1:]
    A = _cam(z, cx, cy)
    # the room: yellow gloom, then warmer, brighter daylight once Plovane is on
    on = smooth(seg(t, 13.0, 14.6)); pl = desk_plate()
    gloom = pl * np.float32([1.04, 0.86, 0.58]) * 0.82
    lit = np.clip(np.power(pl, 0.62) * np.float32([1.02, 1.0, 0.97]) * 1.18, 0, 1)
    room = gloom * (1 - on) + lit * on
    cv = cv2.warpAffine(room, A[:2], (RW, RH), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    # the screen
    if t < 12.0: sc = screen_v4(t); dark = smooth(seg(t, 11.6, 12.0)); sc = sc * (1 - dark)
    elif t < 12.8: sc = np.zeros((SCH, SCW, 3), np.float32)
    else: sc = cv2.resize(core(t - V4_SHIFT), (SCW, SCH), interpolation=cv2.INTER_AREA) * smooth(seg(t, 12.8, 13.2))
    Hq = cv2.getPerspectiveTransform(np.float32([[0, 0], [SCW, 0], [SCW, SCH], [0, SCH]]), QUAD * SS)
    H = A @ Hq
    pf = inout_cubic(seg(t, 13.9, V4_N))                               # fly in: the screen's corners glide out to the frame's corners
    if pf > 0:
        src = np.float32([[0, 0], [SCW, 0], [SCW, SCH], [0, SCH]])
        cur = cv2.perspectiveTransform(src[None], H)[0]; full = np.float32([[0, 0], [RW, 0], [RW, RH], [0, RH]])
        H = cv2.getPerspectiveTransform(src, cur * (1 - pf) + full * pf)
    w = cv2.warpPerspective(sc, H, (RW, RH), flags=cv2.INTER_LINEAR); m = cv2.warpPerspective(np.ones((SCH, SCW), np.float32), H, (RW, RH), flags=cv2.INTER_LINEAR)[..., None]
    lum = float(sc.mean())                                              # the screen lights the room
    glow = cv2.GaussianBlur(m[..., 0], (0, 0), U(120) * z)[..., None] * (0.12 + 0.9 * lum)
    cv = np.clip(cv + glow * np.float32([0.75, 0.8, 0.95]) * 0.5, 0, 1)
    cv = cv * (1 - m) + w * m
    vig = desk_vignette() ** (1 - 0.7 * on); cv = cv * vig[..., None]
    # the words
    old = F2.INK; F2.INK = (245, 245, 250)
    try: words(cv, t, [('1,042,880', False, 11.95), ('tokens.', False, 12.05), ('Still', False, 12.2), ('broken.', False, 12.3)], 950, size=64, t_out=13.1)
    finally: F2.INK = old
    # hand over to the film as the screen fills the frame
    hb = smooth(seg(t, V4_N - 0.25, V4_N))
    if hb > 0: cv = cv * (1 - hb) + frame_at_v3(t - V4_SHIFT) * hb
    return cv

@lru_cache(1)
def desk_vignette():
    yy, xx = np.mgrid[0:RH, 0:RW].astype(np.float32); r = np.sqrt(((xx - RW * 0.42) / (RW * 0.75)) ** 2 + ((yy - RH * 0.45) / (RH * 0.8)) ** 2)
    return np.clip(1.15 - r * 0.75, 0.25, 1).astype(np.float32)


def frame_at_v3(t):
    """The v3 film at its own time, as a float frame (motion blur on the fast moves)."""
    n = 1
    if not os.environ.get('PREVIEW'):
        for a, b, m in FAST_FILM:
            if a <= t < b: n = m; break
    return core(t) if n == 1 else sum(core(t + (i / (n - 1) - 0.5) * 0.45 / FPS) for i in range(n)) / n


DUR_V4 = DUR + V4_SHIFT
def frame_at(t, idx=0):
    img_ = (opener_bl(t) if HAVE_BL else opener_v4(t)) if t < V4_N else frame_at_v3(t - V4_SHIFT)
    out = cv2.resize(img_, (1920, 1080), interpolation=cv2.INTER_AREA) if SS != 1 else img_
    g = np.random.default_rng(idx + 1).normal(0, 0.006, (1080, 1920, 1)).astype(np.float32)
    return (np.clip(out + g, 0, 1) * 255 + 0.5).astype(np.uint8)


def render_i(i): return frame_at(i / FPS, i).tobytes()
def lambda_tex(i): return (np.clip(screen_tex(i / FPS), 0, 1) * 255 + 0.5).astype(np.uint8).tobytes()


if __name__ == '__main__':
    os.makedirs(os.path.join(HERE, 'render'), exist_ok=True)
    if os.environ.get('STILLS'):
        for s in os.environ['STILLS'].split(','):
            Image.fromarray(frame_at(float(s), int(float(s) * FPS))).save(os.path.join(HERE, 'render', f'v3_{float(s):05.2f}.png')); print('still', s, flush=True)
        sys.exit()
    if os.environ.get('SCREENTEX'):                                     # the monitor's video for the Blender opener
        out = sys.argv[1]; n = int(round(V4_N * FPS)) + 1
        ff = subprocess.Popen(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{RW}x{RH}', '-r', str(FPS), '-i', '-',
                               '-c:v', 'libx264', '-crf', '12', '-preset', 'medium', '-pix_fmt', 'yuv420p', out], stdin=subprocess.PIPE)
        with Pool(int(os.environ.get('PROCS', '3'))) as pool:
            for i, b in enumerate(pool.imap(lambda_tex, range(n), chunksize=4)):
                ff.stdin.write(b)
                if i % 60 == 0: print(f'{i}/{n}', flush=True)
        ff.stdin.close(); ff.wait(); print('wrote', out); sys.exit()
    out = sys.argv[1]; n = int(round(DUR_V4 * FPS)); a0 = int(os.environ.get('FROM', '0')); a1 = int(os.environ.get('TO', str(n)))
    ff = subprocess.Popen(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '1920x1080', '-r', str(FPS), '-i', '-',
                           '-c:v', 'libx264', '-crf', '20' if os.environ.get('PREVIEW') else '14', '-preset', 'veryfast' if os.environ.get('PREVIEW') else 'slow',
                           '-pix_fmt', 'yuv420p', '-movflags', '+faststart', out], stdin=subprocess.PIPE)
    with Pool(int(os.environ.get('PROCS', '3')), maxtasksperchild=40) as pool:
        for i, b in enumerate(pool.imap(render_i, range(a0, a1), chunksize=4)):
            ff.stdin.write(b)
            if i % 150 == 0: print(f'{i}/{a1 - a0}', flush=True)
    ff.stdin.close(); ff.wait(); print('wrote', out)
