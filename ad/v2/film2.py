"""Plovane teaser v2: light, feeling-first motion graphics (about 52 s, 1920x1080, 30 fps).
python film2.py out.mp4          env: SS=2 (supersampling), PROCS=3, PREVIEW=1 (no motion blur), STILLS="3,12.5" -> render/v2_<t>.png
The story (see PLAN.md): see everything -> Meet Plovane -> just say it -> it builds, you see every piece -> agents side by side
-> clear and safe -> a flash of things people build -> understood from day one -> back to building -> Know what your AI built.
Every app screen is a real capture of the Plovane app (demo kit, light theme); the five finished projects are example apps.
"""
import json, math, os, subprocess, sys
from functools import lru_cache
from multiprocessing import Pool
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__)); A = os.path.join(HERE, 'assets')
SS = float(os.environ.get('SS', '2')); RW, RH = int(1920 * SS), int(1080 * SS); FPS = 30; DUR = 52.0
def U(v): return v * SS
FD = lambda s, w='SemiBold': ImageFont.truetype(f'/usr/share/fonts/opentype/inter/InterDisplay-{w}.otf', max(1, int(s)))
FT = lambda s, w='Medium': ImageFont.truetype(f'/usr/share/fonts/opentype/inter/Inter-{w}.otf', max(1, int(s)))
MONO = lambda s: ImageFont.truetype('/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Regular.ttf', max(1, int(s)))
INK = (17, 19, 26); GREY = (112, 118, 134); PURPLE = (109, 93, 252); LAV = (167, 139, 250); RED = (224, 70, 75); GREEN = (20, 160, 106)

# ---------------------------------------------------------------- timeline (seconds)
T = dict(see=0.0, logo=6.4, ask=8.8, build=11.2, agents=16.0, safe=20.6, flash=25.0, wall=31.0, day=33.6, back=38.4, end=44.0)
LOGO_HIT, END_HIT = 6.7, 44.3
FLASH = [('pay', 'A payments app.', 25.0), ('support', 'A support assistant.', 26.6), ('store', 'A store.', 28.2),
         ('habit', 'A habit tracker.', 29.6), ('reviews', 'Review insights.', 30.3)]


# ---------------------------------------------------------------- easing
def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def seg(t, a, b): return clamp((t - a) / (b - a)) if b != a else float(t >= a)
def lerp(a, b, p): return a + (b - a) * p
def smooth(x): x = clamp(x); return x * x * (3 - 2 * x)
def out_cubic(x): return 1 - (1 - clamp(x)) ** 3
def out_quint(x): return 1 - (1 - clamp(x)) ** 5
def out_expo(x): x = clamp(x); return 1.0 if x >= 1 else 1 - 2 ** (-10 * x)
def inout_cubic(x): x = clamp(x); return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2
def inout_quint(x): x = clamp(x); return 16 * x ** 5 if x < .5 else 1 - (-2 * x + 2) ** 5 / 2
def out_back(x, s=1.5): x = clamp(x) - 1; return 1 + x * x * ((s + 1) * x + s)
def window(t, a, b, fi=0.4, fo=0.4): return smooth(seg(t, a, a + fi)) * (1 - smooth(seg(t, b - fo, b)))


# ---------------------------------------------------------------- assets
@lru_cache(None)
def img(name):
    return np.asarray(Image.open(os.path.join(A, name)).convert('RGB')).astype(np.float32) / 255

@lru_cache(None)
def rects(name): return json.load(open(os.path.join(A, name)))

LOGO = Image.open(os.path.join(os.path.dirname(HERE), 'assets', 'plovane_logo.png')).convert('RGBA')
APP_W, APP_H = 1440, 900          # css size of the app captures (stored at 2x)


@lru_cache(None)
def rounded_mask(w, h, r):
    m = Image.new('L', (w * 2, h * 2), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), r * 2, fill=255)
    return np.asarray(m.resize((w, h), Image.LANCZOS)).astype(np.float32) / 255


# ---------------------------------------------------------------- background: white with soft drifting colour
def background(t):
    w, h = 192, 108; yy, xx = np.mgrid[0:h, 0:w].astype(np.float32); out = np.ones((h, w, 3), np.float32)
    for (cx, cy, r, col, sp, ph) in [(0.18, 0.25, 0.42, (0.93, 0.91, 1.0), 0.05, 0.0), (0.85, 0.75, 0.48, (0.90, 0.95, 1.0), 0.04, 2.0),
                                     (0.70, 0.12, 0.30, (1.0, 0.95, 0.92), 0.06, 4.0), (0.30, 0.90, 0.35, (0.94, 0.97, 1.0), 0.05, 1.0)]:
        x0 = (cx + 0.06 * math.sin(t * sp * 6.28 + ph)) * w; y0 = (cy + 0.05 * math.cos(t * sp * 5 + ph)) * h
        g = np.exp(-(((xx - x0) / (r * w)) ** 2 + ((yy - y0) / (r * w)) ** 2))[..., None]
        out = out * (1 - g) + np.array(col, np.float32) * g
    return cv2.resize(out, (RW, RH), interpolation=cv2.INTER_CUBIC)


# ---------------------------------------------------------------- drawing a screen as a floating window
def shift_down(a, n):
    """Move an image down by n pixels, filling with zeros (no wrap-around)."""
    if n <= 0: return a
    out = np.zeros_like(a); out[n:] = a[:-n]; return out


def quad(cx, cy, w, h, rx=0.0, ry=0.0, rz=0.0):
    """Corners of a w x h card centred at (cx, cy), turned rx (tilt back) / ry (turn) / rz (roll) degrees, with perspective."""
    f = RW * 1.2; a, b, c = math.radians(rx), math.radians(ry), math.radians(rz); pts = []
    for x, y in [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]:
        x, y = x * math.cos(c) - y * math.sin(c), x * math.sin(c) + y * math.cos(c)
        y2 = y * math.cos(a); z = y * math.sin(a); x2 = x * math.cos(b) + z * math.sin(b); z2 = -x * math.sin(b) + z * math.cos(b)
        k = f / (f + z2); pts.append((cx + x2 * k, cy + y2 * k))
    return np.float32(pts)


def put_screen(cv, src, cx, cy, w, alpha=1.0, rx=0.0, ry=0.0, rz=0.0, radius=22, shadow=1.0, border=True):
    """Draw src (H x W x 3 float, any size) as a rounded window of on-screen width w (1080p units)."""
    if alpha <= 0.003: return
    W = U(w); H = W * src.shape[0] / src.shape[1]
    sw, sh = max(4, int(W * 1.1)), max(4, int(H * 1.1))
    s = cv2.resize(src, (sw, sh), interpolation=cv2.INTER_AREA if sw < src.shape[1] else cv2.INTER_CUBIC)
    m = rounded_mask(sw, sh, max(2, int(U(radius) * 1.1)))
    if s.shape[2] == 4: m = m * s[..., 3]; s = np.ascontiguousarray(s[..., :3])          # RGBA sources (devices): use their alpha
    pts = quad(U(cx), U(cy), W, H, rx, ry, rz)
    x0, y0 = np.floor(pts.min(0) - U(90)).astype(int); x1, y1 = np.ceil(pts.max(0) + U(110)).astype(int)
    x0, y0 = max(0, x0), max(0, y0); x1, y1 = min(RW, x1), min(RH, y1)
    if x1 <= x0 or y1 <= y0: return
    M = cv2.getPerspectiveTransform(np.float32([(0, 0), (sw, 0), (sw, sh), (0, sh)]), pts - np.float32([x0, y0]))
    bw, bh = x1 - x0, y1 - y0
    col = cv2.warpPerspective(s, M, (bw, bh), flags=cv2.INTER_LINEAR)
    ma = cv2.warpPerspective(m, M, (bw, bh), flags=cv2.INTER_LINEAR)[..., None]
    region = cv[y0:y1, x0:x1]
    if shadow > 0:                                                      # two soft shadows: a wide ambient one and a closer one
        sh1 = cv2.GaussianBlur(ma[..., 0], (0, 0), U(40)); sh2 = cv2.GaussianBlur(ma[..., 0], (0, 0), U(10))
        sh1 = shift_down(sh1, int(U(30))); sh2 = shift_down(sh2, int(U(8)))
        d = (sh1 * 0.16 + sh2 * 0.10)[..., None] * shadow * alpha
        region *= (1 - d * np.array([0.92, 0.92, 0.85], np.float32))
    region[:] = region * (1 - ma * alpha) + col * ma * alpha
    if border:                                                          # a hairline edge
        e = cv2.morphologyEx((ma[..., 0] > 0.5).astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((2, 2), np.uint8)).astype(np.float32)[..., None]
        region[:] = region * (1 - e * 0.18 * alpha) + np.array([0.80, 0.81, 0.86], np.float32) * e * 0.18 * alpha
    return pts


# ---------------------------------------------------------------- type
@lru_cache(512)
def word_img(text, size, weight, col, grad):
    f = FD(U(size), weight); d = ImageDraw.Draw(Image.new('L', (1, 1))); bb = d.textbbox((0, 0), text, font=f)
    pad = int(U(size) * 0.35); w, h = bb[2] - bb[0] + pad * 2, bb[3] - bb[1] + pad * 2
    m = Image.new('L', (w, h), 0); ImageDraw.Draw(m).text((pad - bb[0], pad - bb[1]), text, font=f, fill=255)
    a = np.asarray(m).astype(np.float32) / 255
    if grad:                                                            # Plovane purple gradient, left to right
        xs = np.linspace(0, 1, w, dtype=np.float32)[None, :, None]
        c = (1 - xs) * np.array(PURPLE, np.float32) / 255 + xs * np.array(LAV, np.float32) / 255
        c = np.broadcast_to(c, (h, w, 3))
    else: c = np.broadcast_to(np.array(col, np.float32) / 255, (h, w, 3))
    return np.ascontiguousarray(c), a, pad - bb[0], pad - bb[1], bb[2] - bb[0], bb[3] - bb[1]


def blit(cv, c, a, x, y, alpha=1.0):
    x, y = int(round(x)), int(round(y)); h, w = a.shape
    xa, ya, xb, yb = max(0, x), max(0, y), min(RW, x + w), min(RH, y + h)
    if xb <= xa or yb <= ya: return
    aa = a[ya - y:yb - y, xa - x:xb - x, None] * alpha
    cv[ya:yb, xa:xb] = cv[ya:yb, xa:xb] * (1 - aa) + c[ya - y:yb - y, xa - x:xb - x] * aa


def words(cv, t, items, cy, size=110, t_out=None, weight='SemiBold', stagger=0.12, align='center', x=None, gap=0.26, line=False):
    """A line of words, each rising in from a soft blur. items: [(text, accent?), ...] or str."""
    if isinstance(items, str): items = [(w, False) for w in items.split(' ')]
    t_in = items[0][2] if len(items[0]) > 2 else None
    imgs = [word_img(w[0], size, weight, INK, w[1]) for w in items]
    sp = U(size) * gap; total = sum(i[4] for i in imgs) + sp * (len(imgs) - 1)
    xx = (RW - total) / 2 if align == 'center' else U(x)
    Y = U(cy) - U(size) * 0.36                                          # line=True: one shared text origin (baseline), no rise
    for i, (w, (c, a, ox, oy, tw, th)) in enumerate(zip(items, imgs)):
        ti = w[2] if len(w) > 2 else 0
        k = out_quint(seg(t, ti, ti + 0.7)); o = 1 - smooth(seg(t, t_out - 0.35, t_out)) if t_out else 1.0
        al = k * o
        if al > 0.003:
            bl = (1 - k) * U(14) + (1 - o) * U(10)
            aa = cv2.GaussianBlur(a, (0, 0), bl) if bl > 0.6 else a
            blit(cv, c, aa, xx - ox, (Y - oy if line else U(cy) - th / 2 - oy + (1 - k) * U(30)), al)
        xx += tw + sp


# ---------------------------------------------------------------- small vector pieces (PIL, then composited)
def layer(): return Image.new('RGBA', (RW, RH), (0, 0, 0, 0))
def comp(cv, lay, alpha=1.0):
    a = np.asarray(lay).astype(np.float32) / 255; al = a[..., 3:] * alpha
    cv[:] = cv * (1 - al) + a[..., :3] * al


def cursor(d, x, y, s=1.0):
    p = [(0, 0), (0, 22), (6, 17), (10, 26), (14, 24), (10, 15), (18, 15)]
    pts = [(x + U(px * 1.5 * s), y + U(py * 1.5 * s)) for px, py in p]
    d.polygon([(a + U(2), b + U(3)) for a, b in pts], fill=(0, 0, 0, 50)); d.polygon(pts, fill=(20, 20, 24, 255), outline=(255, 255, 255, 255), width=max(1, int(U(2))))


def glass_box(d, x0, y0, x1, y1, r, fill=(255, 255, 255, 235), outline=(226, 222, 255, 255)):
    d.rounded_rectangle((x0, y0, x1, y1), int(r), fill=fill, outline=outline, width=max(1, int(U(1.5))))


def soft_shadow(cv, box, r, strength=0.14, blur=34, dy=22):
    m = Image.new('L', (RW // 4, RH // 4), 0); b = [v / 4 for v in box]
    ImageDraw.Draw(m).rounded_rectangle(b, int(r / 4), fill=255)
    s = cv2.GaussianBlur(np.asarray(m).astype(np.float32) / 255, (0, 0), U(blur) / 4)
    s = cv2.resize(shift_down(s, int(U(dy) / 4)), (RW, RH))[..., None]
    cv *= (1 - s * strength)


# ================================================================ scenes
def sc_see(cv, t):
    """White, soft light. A few nodes draw a tiny map; 'See everything your AI builds.'"""
    nodes = [(-260, -40), (-90, -150), (90, -60), (250, -170), (-170, 120), (60, 140), (240, 90)]
    edges = [(0, 1), (1, 2), (2, 3), (0, 4), (4, 5), (5, 2), (5, 6), (3, 6)]
    k_all = 1 - inout_cubic(seg(t, 5.6, 6.6))                          # the map gathers into the logo
    lay = layer(); d = ImageDraw.Draw(lay); c = (960, 560)
    for i, (a, b) in enumerate(edges):
        p = out_cubic(seg(t, 0.5 + 0.18 * i, 1.4 + 0.18 * i))
        if p <= 0: continue
        (ax, ay), (bx, by) = nodes[a], nodes[b]
        ax, ay, bx, by = [v * k_all for v in (ax, ay, bx, by)]
        d.line((U(c[0] + ax), U(c[1] + ay), U(c[0] + lerp(ax, bx, p)), U(c[1] + lerp(ay, by, p))), fill=PURPLE + (int(150 * k_all + 60),), width=max(1, int(U(2.2))))
    for i, (x, y) in enumerate(nodes):
        p = out_back(seg(t, 0.3 + 0.15 * i, 0.9 + 0.15 * i))
        if p <= 0: continue
        r = U(9) * p; x, y = x * k_all, y * k_all
        d.ellipse((U(c[0] + x) - r * 2.2, U(c[1] + y) - r * 2.2, U(c[0] + x) + r * 2.2, U(c[1] + y) + r * 2.2), fill=LAV + (40,))
        d.ellipse((U(c[0] + x) - r, U(c[1] + y) - r, U(c[0] + x) + r, U(c[1] + y) + r), fill=PURPLE + (255,))
    al = 0.55 * (1 - smooth(seg(t, 2.0, 2.6))) + 0.18 * smooth(seg(t, 2.0, 2.6))   # the map steps back behind the words
    comp(cv, lay, al * (1 - smooth(seg(t, 6.2, 6.6))))
    words(cv, t, [('See', False, 1.0), ('everything', True, 1.35)], 470, size=150, t_out=4.0)
    words(cv, t, [('your', False, 4.1), ('AI', False, 4.25), ('builds.', False, 4.4)], 470, size=150, t_out=6.15)


def sc_logo(cv, t):
    k = out_back(seg(t, LOGO_HIT - 0.25, LOGO_HIT + 0.45), 1.2); a = smooth(seg(t, LOGO_HIT - 0.25, LOGO_HIT + 0.05))
    out = smooth(seg(t, T['ask'] - 0.4, T['ask']))
    if a * (1 - out) <= 0: return
    lw = int(U(170) * max(0.05, k) * (1 + 0.2 * out)); lg = LOGO.resize((lw, int(lw * LOGO.height / LOGO.width)), Image.LANCZOS)
    arr = np.asarray(lg).astype(np.float32) / 255
    blit(cv, arr[..., :3], arr[..., 3], U(960) - lw / 2, U(430) - arr.shape[0] / 2, a * (1 - out))
    words(cv, t, [('Meet', False, LOGO_HIT + 0.1), ('Plovane.', True, LOGO_HIT + 0.25)], 640, size=96, t_out=T['ask'])


PROMPT = 'Build a payments app with cards, refunds and a ledger'
def sc_ask(cv, t):
    """A glass prompt bar types the request; the cursor sends it; the bar flies into the app."""
    u = t - T['ask']; k = out_quint(seg(u, 0, 0.6)); fly = inout_cubic(seg(t, T['build'] - 0.35, T['build'] + 0.5))
    if k <= 0 or fly >= 1: return
    w, h = lerp(1180, 1180, fly), 112; cy = lerp(560 + 40 * (1 - k), 980, fly); sc = lerp(1, 0.55, fly); a = k * (1 - smooth(seg(fly, 0.6, 1)))
    x0, y0, x1, y1 = U(960 - w * sc / 2), U(cy - h * sc / 2), U(960 + w * sc / 2), U(cy + h * sc / 2)
    soft_shadow(cv, (x0, y0, x1, y1), U(56 * sc), 0.12 * a)
    lay = layer(); d = ImageDraw.Draw(lay)
    glass_box(d, x0, y0, x1, y1, U(56 * sc))
    n = int(len(PROMPT) * seg(u, 0.45, 1.75)); f = FT(U(34 * sc), 'Regular')
    txt = PROMPT[:n] if n else 'Describe what you want to build…'
    d.text((x0 + U(44 * sc), (y0 + y1) / 2), txt, font=f, fill=(INK if n else (160, 164, 178)) + (255,), anchor='lm')
    if 0 < n < len(PROMPT) or (n == len(PROMPT) and int(u * 2.5) % 2 == 0 and u < 2.0):
        tw = d.textlength(PROMPT[:n], font=f); d.rectangle((x0 + U(46 * sc) + tw, (y0 + y1) / 2 - U(20 * sc), x0 + U(49 * sc) + tw, (y0 + y1) / 2 + U(20 * sc)), fill=PURPLE + (255,))
    press = math.sin(math.pi * seg(u, 1.95, 2.15)); bx, by, br = x1 - U(56 * sc), (y0 + y1) / 2, U((32 - 3 * press) * sc)
    d.ellipse((bx - br, by - br, bx + br, by + br), fill=PURPLE + (255,))
    d.line((bx, by + U(12 * sc), bx, by - U(12 * sc)), fill=(255, 255, 255, 255), width=max(1, int(U(3.5 * sc))))
    d.line((bx - U(10 * sc), by - U(2 * sc), bx, by - U(12 * sc), bx + U(10 * sc), by - U(2 * sc)), fill=(255, 255, 255, 255), width=max(1, int(U(3.5 * sc))), joint='curve')
    cm = inout_cubic(seg(u, 1.1, 1.9))                                  # the cursor glides to the send button
    if u > 1.1 and fly < 0.3:
        cursor(d, lerp(U(1500), bx - U(4), cm), lerp(U(900), by + U(4), cm), 1 - 0.1 * press)
    comp(cv, lay, a)


def compose_build(u):
    """The real board, with each block popping into place (empty board + the blocks cropped from the full capture)."""
    base = img('app_empty.png').copy(); full = img('app_full.png')
    for i, r in enumerate(rects('app_full.json')):
        k = seg(u, 0.25 + 0.32 * i, 0.85 + 0.32 * i)
        if k <= 0: continue
        p = 10; x0, y0 = int((r['x'] - p) * 2), int((r['y'] - p) * 2); x1, y1 = int((r['x'] + r['w'] + p) * 2), int((r['y'] + r['h'] + p) * 2)
        crop = full[y0:y1, x0:x1]; s = 0.86 + 0.14 * out_back(k, 1.6); a = smooth(k * 1.6)
        h, w = crop.shape[:2]; nw, nh = max(2, int(w * s)), max(2, int(h * s)); cr = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA)
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2; xa, ya = cx - nw // 2, cy - nh // 2
        reg = base[ya:ya + nh, xa:xa + nw]; bg = cv2.resize(img('app_empty.png')[y0:y1, x0:x1], (nw, nh))
        reg[:] = bg * (1 - a) + cr * a
    return base


def sc_build(cv, t):
    """The app window: blocks appear one by one; the camera drifts in; 'every piece'."""
    u = t - T['build']; enter = out_quint(seg(t, T['build'] - 0.2, T['build'] + 0.9)); leave = inout_cubic(seg(t, T['agents'] + 3.6, T['agents'] + 4.6))
    if leave >= 1: return
    scr = compose_build(u) if u < 3.2 else (img('app_full.png') if t < T['agents'] + 0.5 else img('app_full.png'))
    w = lerp(1220, 1320, inout_cubic(seg(t, T['build'], T['agents'] + 4))) * lerp(0.9, 1, enter)
    put_screen(cv, scr, 960 - 300 * leave, lerp(680, 620, enter), w * (1 - 0.35 * leave), alpha=enter * (1 - leave), rx=lerp(14, 2, enter) + 4 * leave, ry=-14 * leave)
    words(cv, t, [('every', True, T['build'] + 3.0), ('piece.', True, T['build'] + 3.15)], 105, size=80, t_out=T['agents'] - 0.1)


AGENT_WORDS = [('side', True, 0.4), ('by', True, 0.55), ('side.', True, 0.7)]
AGENTS = [('claude', 'builds', (62, 200, 210), 'src'), ('reviewer', 'reviews', (64, 140, 230), 'Payments API'), ('test-writer', 'tests', (60, 190, 120), 'tests')]
def sc_agents(cv, t):
    u = t - T['agents']; lay = layer(); d = ImageDraw.Draw(lay); leave = smooth(seg(t, T['safe'] - 0.5, T['safe']))
    W = lerp(1220, 1320, inout_cubic(seg(t, T['build'], T['agents'] + 4))); scl = U(W) / APP_W
    ox, oy = U(960) - U(W) / 2, U(620) - U(W) * APP_H / APP_W / 2
    R = {r['name']: r for r in rects('app_full.json')}
    for i, (name, role, col, block) in enumerate(AGENTS):
        k = out_back(seg(u, 0.2 + 0.35 * i, 0.8 + 0.35 * i), 1.3) * (1 - leave)
        if k <= 0: continue
        px, py = U(1560), U(400 + 150 * i)
        r = R[block]; bx, by = ox + (r['x'] + r['w'] / 2) * scl, oy + (r['y'] + r['h'] / 2) * scl
        lk = out_cubic(seg(u, 0.7 + 0.35 * i, 1.3 + 0.35 * i)) * (1 - leave)
        if lk > 0:                                                     # a line from the agent to the block it works on
            ex, ey = lerp(px, bx, lk), lerp(py, by, lk); d.line((px, py, ex, ey), fill=col + (200,), width=max(1, int(U(3))))
            rr = U(6); d.ellipse((ex - rr, ey - rr, ex + rr, ey + rr), fill=col + (255,))
            bb = (ox + r['x'] * scl, oy + r['y'] * scl, ox + (r['x'] + r['w']) * scl, oy + (r['y'] + r['h']) * scl)
            d.rounded_rectangle(bb, int(U(14)), outline=col + (int(230 * lk),), width=max(1, int(U(4))))
        s = 0.7 + 0.3 * k; w, h = U(300) * s, U(96) * s
        glass_box(d, px - w * 0.15, py - h / 2, px + w * 0.85, py + h / 2, h / 2, fill=(255, 255, 255, int(245 * clamp(k))), outline=col + (int(255 * clamp(k)),))
        cr = h * 0.34; cx = px - w * 0.15 + h / 2; d.ellipse((cx - cr, py - cr, cx + cr, py + cr), fill=col + (int(255 * clamp(k)),))
        d.text((cx, py), name[0].upper() if name != 'test-writer' else 'TW', font=FD(cr * 0.9), fill=(255, 255, 255, int(255 * clamp(k))), anchor='mm')
        d.text((cx + cr + U(16) * s, py - U(12) * s), name, font=FD(U(26) * s), fill=INK + (int(255 * clamp(k)),), anchor='lm')
        d.text((cx + cr + U(16) * s, py + U(18) * s), role, font=FT(U(20) * s), fill=GREY + (int(255 * clamp(k)),), anchor='lm')
    comp(cv, lay)
    words(cv, t, [(w, acc, T['agents'] + d) for w, acc, d in AGENT_WORDS], 105, size=80, t_out=T['safe'] - 0.1)


def sc_safe(cv, t):
    """The API diagram slides in ('clear.'), then a secret in the code is flagged and moved to a safe place ('safe.')."""
    u = t - T['safe']; k = out_quint(seg(u, 0.0, 0.9)); out = inout_cubic(seg(t, T['flash'] - 0.5, T['flash']))
    a = k * (1 - out)
    if a <= 0: return
    put_screen(cv, img('app_api.png')[100:1560], lerp(1150, 720, k) - 400 * out, 640, 1080, alpha=a, ry=lerp(-16, -6, k), rx=3)
    words(cv, t, [('Every', False, T['safe'] + 0.5), ('connection,', False, T['safe'] + 0.65), ('clear.', True, T['safe'] + 0.85)], 110, size=80, t_out=T['safe'] + 2.9)
    ck = out_back(seg(u, 1.7, 2.4), 1.2) * (1 - out); fix = smooth(seg(u, 2.9, 3.4))
    if ck > 0:                                                          # the code card
        lay = layer(); d = ImageDraw.Draw(lay); s = 0.85 + 0.15 * ck
        cx, cy, w, h = U(1400), U(700), U(820) * s, U(330) * s; x0, y0 = cx - w / 2, cy - h / 2
        soft_shadow(cv, (x0, y0, x0 + w, y0 + h), U(26), 0.16 * clamp(ck))
        glass_box(d, x0, y0, x0 + w, y0 + h, U(26), fill=(255, 255, 255, int(250 * clamp(ck))), outline=(232, 234, 242, int(255 * clamp(ck))))
        d.text((x0 + U(36) * s, y0 + U(44) * s), 'payments/config.py', font=FT(U(22) * s, 'SemiBold'), fill=GREY + (int(255 * clamp(ck)),), anchor='lm')
        fm = MONO(U(30) * s); ly = y0 + U(130) * s; lx = x0 + U(36) * s
        d.text((lx, ly - U(48) * s), 'CURRENCY = "usd"', font=fm, fill=(120, 126, 140, int(255 * clamp(ck))), anchor='lm')
        bad, good = 'STRIPE_KEY = "sk_live_••••••••"', 'STRIPE_KEY = os.environ["STRIPE_KEY"]'
        col = tuple(int(lerp(c0, c1, fix)) for c0, c1 in zip(RED, GREEN))
        hl = (x0 + U(20) * s, ly - U(26) * s, x0 + w - U(20) * s, ly + U(26) * s)
        d.rounded_rectangle(hl, int(U(10)), fill=col + (int(28 * clamp(ck)),), outline=col + (int(200 * clamp(ck)),), width=max(1, int(U(2))))
        d.text((lx, ly), bad if fix < 0.5 else good, font=fm, fill=INK + (int(255 * clamp(ck) * abs(1 - 2 * fix) ** 0.5),), anchor='lm')
        label = 'A secret is written into the code' if fix < 0.5 else 'Kept safe: read from the environment'
        bw = d.textlength(label, font=FT(U(22) * s, 'SemiBold')) + U(56) * s
        d.rounded_rectangle((lx, ly + U(56) * s, lx + bw, ly + U(104) * s), int(U(24) * s), fill=col + (int(255 * clamp(ck)),))
        d.text((lx + U(28) * s, ly + U(80) * s), label, font=FT(U(22) * s, 'SemiBold'), fill=(255, 255, 255, int(255 * clamp(ck))), anchor='lm')
        comp(cv, lay)
    words(cv, t, [('Every', False, T['safe'] + 3.0), ('secret,', False, T['safe'] + 3.15), ('safe.', True, T['safe'] + 3.35)], 110, size=80, t_out=T['flash'] - 0.1)


def phone(src):
    """The habit app inside a simple phone frame."""
    h, w = src.shape[:2]; pad = int(w * 0.045); out = np.ones((h + pad * 2, w + pad * 2, 3), np.float32) * np.array([0.08, 0.08, 0.1], np.float32)
    m = rounded_mask(w, h, int(w * 0.11))[..., None]; out[pad:pad + h, pad:pad + w] = out[pad:pad + h, pad:pad + w] * (1 - m) + src * m
    return out


def sc_flash(cv, t):
    """A flash of things people build: each finished app sweeps in, holds, and sweeps on."""
    for i, (name, label, st) in enumerate(FLASH):
        en = FLASH[i + 1][2] if i + 1 < len(FLASH) else T['wall']
        if not (st - 0.3 <= t <= en + 0.3): continue
        kin = out_expo(seg(t, st - 0.25, st + 0.35)); kout = inout_cubic(seg(t, en - 0.2, en + 0.25))
        src = phone(img('out_habit.png')) if name == 'habit' else img(f'out_{name}.png')
        w = 560 if name == 'habit' else 1360; drift = 0.04 * seg(t, st, en)
        dx = lerp(700, 0, kin) - 900 * kout
        put_screen(cv, src, 960 + dx, 545, w * (1 + drift), alpha=min(1, kin * 1.4) * (1 - kout), ry=lerp(-12, 0, kin) + 10 * kout, radius=26 if name != 'habit' else 50)


def sc_wall(cv, t):
    """'Whatever you imagine': all the projects together, a gently turning wall of cards."""
    k = out_quint(seg(t, T['wall'] - 0.1, T['wall'] + 0.9)); out = inout_cubic(seg(t, T['day'] - 0.4, T['day'] + 0.2))
    if k <= 0 or out >= 1: return
    cards = [('pay', -620, -250), ('support', 40, -270), ('store', 660, -230), ('reviews', -560, 250), ('habit', 60, 280), ('pay', 650, 270)]
    rot = lerp(-6, 6, seg(t, T['wall'], T['day']))
    for j, (n, x, y) in enumerate(cards):
        kj = out_quint(seg(t, T['wall'] - 0.1 + 0.06 * j, T['wall'] + 0.8 + 0.06 * j))
        src = phone(img('out_habit.png')) if n == 'habit' else img(f'out_{n}.png'); w = 220 if n == 'habit' else 560
        put_screen(cv, src, 960 + x * lerp(1.4, 1, kj), 540 + y * lerp(1.4, 1, kj), w, alpha=kj * (1 - out), ry=rot, rx=6, radius=16 if n != 'habit' else 26)
    lay = layer(); d = ImageDraw.Draw(lay)                              # a soft white plate behind the words
    d.rounded_rectangle((U(520), U(470), U(1400), U(610)), int(U(70)), fill=(255, 255, 255, int(235 * k * (1 - out))))
    comp(cv, cv2_blur_layer(lay, U(18)))
    words(cv, t, [('Whatever', False, T['wall'] + 0.15), ('you', False, T['wall'] + 0.3), ('imagine.', True, T['wall'] + 0.45)], 540, size=96, t_out=T['day'])


def cv2_blur_layer(lay, r):
    return lay.filter(ImageFilter.GaussianBlur(r))


def sc_day(cv, t):
    """Built with you, understood from day one: the board and the finished app, side by side, joined by a line of light."""
    k = out_quint(seg(t, T['day'] - 0.2, T['day'] + 0.9)); out = inout_cubic(seg(t, T['back'] - 0.4, T['back'] + 0.3))
    if k <= 0 or out >= 1: return
    a = k * (1 - out)
    p1 = put_screen(cv, img('app_approved.png'), lerp(300, 520, k), 610, 800, alpha=a, ry=8, rx=2)
    p2 = put_screen(cv, img('out_pay.png'), lerp(1620, 1420, k), 610, 800, alpha=a, ry=-8, rx=2)
    ln = out_cubic(seg(t, T['day'] + 0.9, T['day'] + 1.8)) * (1 - out)
    if ln > 0 and p1 is not None and p2 is not None:
        lay = layer(); d = ImageDraw.Draw(lay); x0, y0 = (p1[1] + p1[2]) / 2; x1, y1 = (p2[0] + p2[3]) / 2
        xm = lerp(x0, x1, ln); d.line((x0, y0, xm, y0 + (y1 - y0) * ln), fill=PURPLE + (220,), width=max(1, int(U(4))))
        r = U(9); d.ellipse((xm - r, y0 + (y1 - y0) * ln - r, xm + r, y0 + (y1 - y0) * ln + r), fill=PURPLE + (255,))
        comp(cv, cv2_blur_layer(lay, U(10))); comp(cv, lay)
    words(cv, t, [('understood', True, T['day'] + 1.4), ('from', False, T['day'] + 1.6), ('day', False, T['day'] + 1.75), ('one.', False, T['day'] + 1.9)], 175, size=84, t_out=T['back'])


def sc_back(cv, t):
    """Back to building: the app floats in the middle, the projects orbit slowly around it."""
    k = out_quint(seg(t, T['back'] - 0.2, T['back'] + 1.0)); out = inout_cubic(seg(t, T['end'] - 0.5, T['end'] + 0.1))
    if k <= 0 or out >= 1: return
    a = k * (1 - out); ph = (t - T['back']) * 0.18
    items = ['pay', 'support', 'store', 'reviews', 'habit']; orbit = []
    for j, n in enumerate(items):
        ang = ph + j * 2 * math.pi / len(items); z = math.sin(ang); orbit.append((z, j, n, ang))
    def draw(z, j, n, ang):
        x = 960 + math.cos(ang) * 800; y = 470 + z * 250; s = 0.7 + 0.3 * (z + 1) / 2
        src = phone(img('out_habit.png')) if n == 'habit' else img(f'out_{n}.png'); w = (170 if n == 'habit' else 430) * s
        put_screen(cv, src, x, y, w, alpha=a * (0.55 + 0.45 * (z + 1) / 2), ry=-math.cos(ang) * 18, radius=14)
    for o in sorted(orbit):
        if o[0] < 0: draw(*o)
    put_screen(cv, img('app_approved.png'), 960, 450, lerp(780, 840, seg(t, T['back'], T['end'])), alpha=a, rx=lerp(10, 4, k))
    for o in sorted(orbit):
        if o[0] >= 0: draw(*o)
    words(cv, t, [('Get', False, T['back'] + 2.4), ('back', False, T['back'] + 2.55), ('to', False, T['back'] + 2.7), ('building.', True, T['back'] + 2.85)], 950, size=80, t_out=T['end'])


def sc_end(cv, t):
    k = out_back(seg(t, END_HIT - 0.25, END_HIT + 0.4), 1.2); a = smooth(seg(t, END_HIT - 0.25, END_HIT + 0.05))
    if a <= 0: return
    lw = int(U(190) * max(0.05, k)); lg = LOGO.resize((lw, int(lw * LOGO.height / LOGO.width)), Image.LANCZOS)
    arr = np.asarray(lg).astype(np.float32) / 255
    blit(cv, arr[..., :3], arr[..., 3], U(960) - lw / 2, U(400) - arr.shape[0] / 2, a)
    words(cv, t, [('Plovane', False, END_HIT + 0.1)], 600, size=120)
    words(cv, t, [('Know', False, END_HIT + 1.3), ('what', False, END_HIT + 1.42), ('your', False, END_HIT + 1.54), ('AI', False, END_HIT + 1.66), ('built.', True, END_HIT + 1.78)], 730, size=54, weight='Medium')


SCENES = [(0, 6.7, sc_see), (6.2, 9.0, sc_logo), (8.8, 11.8, sc_ask), (11.0, 20.6, sc_build), (16.0, 20.6, sc_agents), (20.4, 25.2, sc_safe),
          (24.6, 31.4, sc_flash), (30.8, 33.9, sc_wall), (33.3, 38.8, sc_day), (38.1, 44.2, sc_back), (43.9, 52.1, sc_end)]
FAST = [(24.7, 31.3), (10.9, 12.2), (20.5, 21.4)]                       # motion blur where things sweep


def core(t):
    cv = background(t)
    for a, b, fn in SCENES:
        if a <= t < b: fn(cv, t)
    fade = smooth(seg(t, DUR - 1.2, DUR))                               # end on white
    return cv * (1 - fade) + fade


def frame_at(t, idx=0):
    n = 1
    if not os.environ.get('PREVIEW'):
        for a, b in FAST:
            if a <= t < b: n = 7; break
    img_ = core(t) if n == 1 else sum(core(t + (i / (n - 1) - 0.5) * 0.4 / FPS) for i in range(n)) / n
    out = cv2.resize(img_, (1920, 1080), interpolation=cv2.INTER_AREA) if SS != 1 else img_
    g = np.random.default_rng(idx + 1).normal(0, 0.006, (1080, 1920, 1)).astype(np.float32)   # a whisper of grain
    return (np.clip(out + g, 0, 1) * 255 + 0.5).astype(np.uint8)


def render_i(i): return frame_at(i / FPS, i).tobytes()


if __name__ == '__main__':
    os.makedirs(os.path.join(HERE, 'render'), exist_ok=True)
    if os.environ.get('STILLS'):
        for s in os.environ['STILLS'].split(','):
            Image.fromarray(frame_at(float(s), int(float(s) * FPS))).save(os.path.join(HERE, 'render', f'v2_{float(s):05.2f}.png')); print('still', s, flush=True)
        sys.exit()
    out = sys.argv[1]; n = int(round(DUR * FPS))
    ff = subprocess.Popen(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '1920x1080', '-r', str(FPS), '-i', '-',
                           '-c:v', 'libx264', '-crf', '20' if os.environ.get('PREVIEW') else '14', '-preset', 'veryfast' if os.environ.get('PREVIEW') else 'slow',
                           '-pix_fmt', 'yuv420p', '-movflags', '+faststart', out], stdin=subprocess.PIPE)
    with Pool(int(os.environ.get('PROCS', '3'))) as pool:
        for i, b in enumerate(pool.imap(render_i, range(n), chunksize=4)):
            ff.stdin.write(b)
            if i % 150 == 0: print(f'{i}/{n}', flush=True)
    ff.stdin.close(); ff.wait(); print('wrote', out)
