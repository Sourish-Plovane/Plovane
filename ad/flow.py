"""The Plovane Atlas ad, part 2: one place, one camera. Follows the opener ("Meet Plovane." on black).
The whiteboard rises out of the dark; the camera never cuts. It pushes into the real board, through a folder, a file
and a step (zoom-through between real app stills); real blocks lift off the board in 3D and pop out; it pulls back so
Atlas can draw the map; pulls further out until the board floats over the Earth and pieces of open-source code fly in;
the pieces snap together; the camera dives into config.py where a leaked key flashes; then it pulls all the way out
to the end card. Every screen is a still from the real app (ad/assets/dive), numbers are the app's own.
usage: python flow.py <out.mp4> [fps]     STILLS="1.0,9.5" renders only those times to render/flow_<t>.png
"""
import json, math, os, subprocess, sys
from multiprocessing import Pool
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from rim import add_rim, glow_of
from globe import render_globe, project

W, H, FPS = 1920, 1080, 30
BG = (9, 10, 15)
MONO = lambda s: ImageFont.truetype('/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Regular.ttf', s)
F = lambda s, w='Bold': ImageFont.truetype(f'/usr/share/fonts/opentype/inter/Inter-{w}.otf', s)
clamp = lambda x, a=0.0, b=1.0: max(a, min(b, x))
def seg(t, a, b): return clamp((t - a) / (b - a))
def out_cubic(x): return 1 - (1 - x) ** 3
def inout(x): return 4 * x ** 3 if x < .5 else 1 - (-2 * x + 2) ** 3 / 2
def out_back(x, s=1.7): x -= 1; return 1 + x * x * ((s + 1) * x + s)
def lerp(a, b, p): return a + (b - a) * p
def lz(a, b, p): return math.exp(lerp(math.log(a), math.log(b), p))

DIVE = os.path.join(HERE, 'assets', 'dive')
LV = {d['tag']: d for d in json.load(open(os.path.join(DIVE, 'levels.json')))}
_img = {}
def still(tag):
    if tag not in _img:
        a = np.asarray(Image.open(os.path.join(DIVE, f'still_{tag}.png')).convert('RGB'))
        _img[tag] = [a, cv2.resize(a, (a.shape[1] // 2, a.shape[0] // 2), interpolation=cv2.INTER_AREA),
                     cv2.resize(a, (a.shape[1] // 4, a.shape[0] // 4), interpolation=cv2.INTER_AREA)]
    return _img[tag]
def box(tag, name):
    for b in LV[tag]['boxes']:
        if (b.get('name') or '').replace('🗂️', '').strip().startswith(name): return (b['x'], b['y'], b['w'], b['h'])
    raise KeyError(name)


# ---------- camera ----------
class Cam:
    """Looks at css point (cx, cy) of a level with zoom z (z=1: the 1440-px-wide app fills the frame)."""
    def __init__(s, cx, cy, z, ox=W / 2, oy=H / 2): s.cx, s.cy, s.z, s.ox, s.oy = cx, cy, z, ox, oy
    @property
    def s(s): return W / 1440 * s.z
    def pt(s, x, y): return ((x - s.cx) * s.s + s.ox, (y - s.cy) * s.s + s.oy)
    def rect(s, b): x, y = s.pt(b[0], b[1]); return (x, y, b[2] * s.s, b[3] * s.s)


def render(tag, cam):
    """The level's still, as seen by the camera (float32 0-1, HxWx3)."""
    pyr = still(tag); k = cam.s / 2                     # screen px per still px
    lvl = 0
    while lvl < 2 and k * (2 ** (lvl + 1)) < 0.75: lvl += 1
    src = pyr[lvl]; kk = k * 2 ** lvl
    M = np.float32([[kk, 0, cam.ox - cam.cx * cam.s], [0, kk, cam.oy - cam.cy * cam.s]])
    out = cv2.warpAffine(src, M, (W, H), flags=cv2.INTER_CUBIC if kk > 1.05 else cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=BG)
    return out.astype(np.float32) / 255


def render_arr(a, cam):
    """Same as render() for a full-resolution image made on the fly."""
    k = cam.s / 2; lvl = 0
    while lvl < 2 and k * (2 ** (lvl + 1)) < 0.75: lvl += 1
    src = a if lvl == 0 else cv2.resize(a, (a.shape[1] >> lvl, a.shape[0] >> lvl), interpolation=cv2.INTER_AREA)
    kk = k * 2 ** lvl
    M = np.float32([[kk, 0, cam.ox - cam.cx * cam.s], [0, kk, cam.oy - cam.cy * cam.s]])
    return cv2.warpAffine(src, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=BG).astype(np.float32) / 255


# ---------- building the board: blocks pop in, arrows draw themselves along their real paths ----------
REG = (670, 475, 2215, 1015)                 # the system map inside the board (still px)
PANEL = (30, 34, 41)                         # the panel's flat colour
TILES = [(b['x'], b['y'], b['w'], b['h']) for b in LV['L0_system']['boxes'] if b['y'] >= 520]
_build = {}
def build_data():
    if _build: return _build
    from collections import deque
    a = still('L0_system')[0]; x0, y0, x1, y1 = REG
    sub = a[y0:y1, x0:x1].astype(np.int16)
    content = np.abs(sub - np.array(PANEL)).sum(-1) > 24
    blocks = sorted([b for b in SYSBOX if b['y'] < 520], key=lambda b: (b['x'], b['y']))
    inblock = np.zeros(content.shape, bool); rects = []
    for b in blocks:
        r = (int(b['x'] * 2 - x0 - 10), int(b['y'] * 2 - y0 - 10), int((b['x'] + b['w']) * 2 - x0 + 10), int((b['y'] + b['h']) * 2 - y0 + 10))
        rects.append(r); inblock[max(r[1], 0):r[3], max(r[0], 0):r[2]] = True
    line = content & ~inblock
    h, w = line.shape; dist = np.full((h, w), np.inf, np.float32); src = np.full((h, w), -1, np.int16); q = deque()
    for i, r in enumerate(rects):                       # arrows leave from a block's right side
        ys, xs = np.nonzero(line[max(r[1], 0):r[3], r[2]:r[2] + 5])
        for yy, xx in zip(ys + max(r[1], 0), xs + r[2]):
            if dist[yy, xx] == np.inf: dist[yy, xx] = 0; src[yy, xx] = i; q.append((yy, xx))
    while q:
        yy, xx = q.popleft(); dd = dist[yy, xx] + 1
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                ny, nx = yy + dy, xx + dx
                if 0 <= ny < h and 0 <= nx < w and line[ny, nx] and dist[ny, nx] > dd:
                    dist[ny, nx] = dd; src[ny, nx] = src[yy, xx]; q.append((ny, nx))
    tb = [0.9 + 0.2 * i for i in range(len(blocks))]
    rt = np.where(src >= 0, np.array(tb + [0])[np.clip(src, 0, None)] + 0.3 + dist / 900.0, np.inf).astype(np.float32)
    # labels and anything else not on an arrow: appear when the nearest arrow pixel arrives
    reach = np.isfinite(rt)
    if reach.any():
        _, lab = cv2.distanceTransformWithLabels((~reach).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        idx = np.zeros(lab.max() + 1, np.float32); ys, xs = np.nonzero(reach); idx[lab[ys, xs]] = rt[ys, xs]
        near = idx[lab]
    else: near = np.full(rt.shape, 3.5, np.float32)
    rt = np.where(line & ~reach, near + 0.1, rt)
    rt = np.where(line, rt, np.inf)
    base = a.copy(); base[y0:y1, x0:x1][content] = PANEL      # the empty panel
    for tb_ in TILES:                                          # the folder tiles start empty too
        bx, by, bw, bh = [int(v * 2) for v in tb_]; base[by - 4:by + bh + 4, bx - 4:bx + bw + 4] = a[by - 30, bx - 30]
    _build.update(base=base, rt=rt, rects=rects, blocks=blocks, tb=tb)
    return _build


def build_L0(t):
    """The main board at time t of its construction (full-resolution uint8)."""
    B = build_data(); a = still('L0_system')[0]
    if t >= 4.6: return a
    out = B['base'].copy(); x0, y0, x1, y1 = REG
    reg = out[y0:y1, x0:x1]; src = a[y0:y1, x0:x1]
    rt = B['rt']; shown = rt <= t
    reg[shown] = src[shown]
    tip = (rt <= t) & (rt > t - 0.10)                          # the growing tip of each arrow glows
    reg[tip] = np.clip(src[tip].astype(np.int16) * 0.3 + np.array([120, 200, 255]) * 0.9, 0, 255).astype(np.uint8)
    for (r, tb_) in zip(B['rects'], B['tb']):
        k = seg(t, tb_, tb_ + 0.35)
        if k <= 0: continue
        if k >= 1: reg[max(r[1], 0):r[3], max(r[0], 0):r[2]] = src[max(r[1], 0):r[3], max(r[0], 0):r[2]]; continue
        s = 0.7 + 0.3 * out_back(k); cr = src[max(r[1], 0):r[3], max(r[0], 0):r[2]]
        hh, ww = cr.shape[:2]; nw, nh = max(2, int(ww * s)), max(2, int(hh * s))
        sm = cv2.resize(cr, (nw, nh), interpolation=cv2.INTER_AREA); cx, cy = (r[0] + r[2]) // 2, (r[1] + r[3]) // 2
        px, py = cx - nw // 2, cy - nh // 2; al = out_cubic(k)
        ys0, xs0 = max(0, py), max(0, px); ys1, xs1 = min(reg.shape[0], py + nh), min(reg.shape[1], px + nw)
        patch = sm[ys0 - py:ys1 - py, xs0 - px:xs1 - px]
        reg[ys0:ys1, xs0:xs1] = (reg[ys0:ys1, xs0:xs1] * (1 - al) + patch * al).astype(np.uint8)
    for i, tb_ in enumerate(TILES):                            # folder tiles pop in last
        k = out_cubic(seg(t, 3.1 + 0.07 * i, 3.45 + 0.07 * i))
        if k <= 0: continue
        bx, by, bw, bh = [int(v * 2) for v in tb_]; sl = (slice(by - 4, by + bh + 4), slice(bx - 4, bx + bw + 4))
        out[sl] = (out[sl] * (1 - k) + a[sl] * k).astype(np.uint8)
    return out


def dive(parent, pcam, b, child, ccam, p):
    """Zoom-through: the camera flies into box b of the parent level; the child level grows out of that box and takes over.
    p: 0 = parent at pcam, 1 = child at ccam. Returns (frame, child_alpha)."""
    q = inout(p)
    zend = 1440 / b[2]                                       # parent zoom at which the box fills the frame width
    bx, by = b[0] + b[2] / 2, b[1] + b[3] / 2
    z = lz(pcam.z, zend, q); c = out_cubic(min(1, q * 1.15))
    cam = Cam(lerp(pcam.cx, bx, c), lerp(pcam.cy, by, c), z)
    r = cam.rect(b); wr = r[2]; rcx, rcy = r[0] + r[2] / 2, r[1] + r[3] / 2
    chil = Cam(ccam.cx, ccam.cy, ccam.z * wr / W, rcx, rcy)
    a = inout(seg(wr, 0.10 * W, 0.50 * W))
    img = render(parent, cam) if a < 1 else 0
    if a > 0: img = img * (1 - a) + render(child, chil) * a
    return img, a, cam


def persp(img, rx=0.0, ry=0.0, scale=1.0, f=2000.0, bg=BG, ty=0.0):
    """Turn the whole frame in 3D (degrees) and scale it, like a screen floating in space."""
    pts = []
    a, b = math.radians(rx), math.radians(ry)
    for x, y in [(-W / 2, -H / 2), (W / 2, -H / 2), (W / 2, H / 2), (-W / 2, H / 2)]:
        x, y = x * scale, y * scale
        y2 = y * math.cos(a); z = y * math.sin(a)
        x2 = x * math.cos(b) + z * math.sin(b); z2 = -x * math.sin(b) + z * math.cos(b)
        k = f / (f + z2); pts.append((W / 2 + x2 * k, H / 2 + y2 * k + ty))
    M = cv2.getPerspectiveTransform(np.float32([(0, 0), (W, 0), (W, H), (0, H)]), np.float32(pts))
    return cv2.warpPerspective(img, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                               borderValue=tuple(c / 255 for c in bg)), pts


def zoom_blur(img, amount, cx=W / 2, cy=H / 2, n=6):
    if amount <= 0.002: return img
    acc = img.copy()
    for i in range(1, n):
        s = 1 + amount * i / n
        M = np.float32([[s, 0, cx - cx * s], [0, s, cy - cy * s]])
        acc += cv2.warpAffine(img, M, (W, H), borderMode=cv2.BORDER_REPLICATE)
    return acc / n


# ---------- layers (PIL RGBA on a PIL canvas) ----------
def to_pil(img): return Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).convert('RGBA')
def to_np(im): return np.asarray(im.convert('RGB')).astype(np.float32) / 255


def rounded(im, r):
    m = Image.new('L', im.size, 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, im.width - 1, im.height - 1), r, fill=255)
    out = im.convert('RGBA'); out.putalpha(m); return out


def warp_tile(rgba, rx=0.0, ry=0.0, rz=0.0, f=1600.0):
    """Turn a flat tile in 3D; returns the warped tile and the offset of its centre."""
    w, h = rgba.size; a, b, c = map(math.radians, (rx, ry, rz)); pts = []
    for x, y in [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]:
        x, y = x * math.cos(c) - y * math.sin(c), x * math.sin(c) + y * math.cos(c)
        y2 = y * math.cos(a); z = y * math.sin(a)
        x2 = x * math.cos(b) + z * math.sin(b); z2 = -x * math.sin(b) + z * math.cos(b)
        k = f / (f + z2); pts.append((x2 * k, y2 * k))
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, y0 = math.floor(min(xs)) - 2, math.floor(min(ys)) - 2; ow, oh = math.ceil(max(xs)) - x0 + 2, math.ceil(max(ys)) - y0 + 2
    M = cv2.getPerspectiveTransform(np.float32([(0, 0), (w, 0), (w, h), (0, h)]), np.float32([(p[0] - x0, p[1] - y0) for p in pts]))
    arr = cv2.warpPerspective(np.asarray(rgba), M, (ow, oh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    return Image.fromarray(arr), (-x0, -y0)


def put(canvas, tile, cx, cy, shadow=0.0, glow=0.0, drop=0):
    """Composite a tile centred at (cx, cy) with an optional soft shadow below it and a blue glow around it."""
    x, y = int(cx - tile.width / 2), int(cy - tile.height / 2)
    if shadow > 0:
        blur = 26; a = tile.getchannel('A').point(lambda v: int(v * shadow))
        sh = Image.new('RGBA', (tile.width + blur * 4, tile.height + blur * 4), (0, 0, 0, 0))
        sh.paste(Image.new('RGBA', tile.size, (0, 0, 0, 255)), (blur * 2, blur * 2), a)
        canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)), (x - blur * 2, y - blur * 2 + drop))
    if glow > 0:
        g, pad = glow_of(tile.getchannel('A'), 22, glow)
        layer = Image.new('RGBA', g.size, (120, 150, 255, 255)); layer.putalpha(g); canvas.alpha_composite(layer, (x - pad, y - pad))
    canvas.alpha_composite(tile, (x, y))


def pop(canvas, tag, b, cam, k, rx=0.0, ry=0.0, rz=0.0, lift=46, grow=0.16, dx=0.0, dy=0.0, rim=True):
    """Lift a real block off the board: crop it from the still, raise it toward the camera with a 3D turn, rim, glow, shadow.
    k: 0 = flat on the board (nothing drawn), 1 = fully popped."""
    if k <= 0.001: return
    x, y, w, h = cam.rect(b)
    if w < 6 or x > W or y > H or x + w < 0 or y + h < 0: return
    src = still(tag)[0]; px = [int(v * 2) for v in b]
    crop = Image.fromarray(src[max(0, px[1]):px[1] + px[3], max(0, px[0]):px[0] + px[2]])
    s = 1 + grow * k; tw, th = max(4, int(w * s)), max(4, int(h * s))
    if tw > 2600 or th > 2600: return
    t = rounded(crop.resize((tw, th), Image.LANCZOS), max(4, int(min(tw, th) * 0.07)))
    if rim: t = add_rim(t, max(4, int(min(tw, th) * 0.07)), 3)
    t, _ = warp_tile(t, rx * k, ry * k, rz * k)
    # the hole it leaves on the board
    d = ImageDraw.Draw(canvas); d.rounded_rectangle((x, y, x + w, y + h), max(3, int(min(w, h) * 0.07)), fill=(14, 15, 22, int(200 * min(1, k * 2))))
    put(canvas, t, x + w / 2 + dx * k, y + h / 2 - lift * k + dy * k, shadow=0.55 * k, glow=0.75 * k, drop=int(10 + 30 * k))


def text_tile(s, size, col=(246, 247, 250), weight='Bold'):
    f = F(size, weight); d = ImageDraw.Draw(Image.new('L', (1, 1)))
    l, t_, r, b = d.textbbox((0, 0), s, font=f); im = Image.new('RGBA', (r - l + 40, b - t_ + 40), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((20 - l, 20 - t_), s, font=f, fill=col + (255,)); return im


def kinetic(canvas, s, t, t_in, t_out, y, size=96, x=None, col=(246, 247, 250), weight='Bold'):
    """A line of type that rises in out of a blur, holds, and drifts up and out."""
    a = out_cubic(seg(t, t_in, t_in + 0.45)) * (1 - seg(t, t_out - 0.3, t_out))
    if a <= 0: return
    im = text_tile(s, size, col, weight)
    blur = (1 - out_cubic(seg(t, t_in, t_in + 0.45))) * 12 + seg(t, t_out - 0.3, t_out) * 8
    if blur > 0.3: im = im.filter(ImageFilter.GaussianBlur(blur))
    im.putalpha(im.getchannel('A').point(lambda v: int(v * a)))
    dy = (1 - out_cubic(seg(t, t_in, t_in + 0.5))) * 40 - seg(t, t_out - 0.3, t_out) * 30
    xx = (W - im.width) / 2 if x is None else x - 20
    # soft dark scrim behind the words so they read over the board
    sc = Image.new('L', (im.width + 240, im.height + 160), 0)
    ImageDraw.Draw(sc).rounded_rectangle((90, 60, im.width + 150, im.height + 100), 40, fill=int(215 * a))
    sc = sc.filter(ImageFilter.GaussianBlur(60)); lay = Image.new('RGBA', sc.size, BG + (255,)); lay.putalpha(sc)
    canvas.alpha_composite(lay, (int(xx - 120), int(y + dy - 80)))
    canvas.alpha_composite(im, (int(xx), int(y + dy)))


def vignette(img, amt=0.55):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    v = 1 - amt * np.clip(((xx - W / 2) / (W * 0.62)) ** 2 + ((yy - H / 2) / (H * 0.68)) ** 2, 0, 1)
    return img * v[..., None]
VIG = None


LOGO = Image.open(os.path.join(HERE, 'assets', 'plovane_logo.png')).convert('RGBA')
BOT = Image.open(os.path.join(HERE, 'assets', 'atlas_bot', 'atlas_bot.png')).convert('RGBA')


def puzzle_piece(label, src, w=360, h=124):
    m = Image.new('L', (w + 60, h + 60), 0); dm = ImageDraw.Draw(m)
    dm.rounded_rectangle((10, 40, 10 + w, 40 + h), 20, fill=255)
    dm.ellipse((10 + w / 2 - 26, 40 - 34, 10 + w / 2 + 26, 40 + 18), fill=255)
    dm.ellipse((10 + w - 18, 40 + h / 2 - 26, 10 + w + 34, 40 + h / 2 + 26), fill=255)
    g = Image.linear_gradient('L').rotate(90).resize(m.size)
    col = Image.composite(Image.new('RGB', m.size, (150, 92, 245)), Image.new('RGB', m.size, (84, 118, 255)), g).convert('RGBA'); col.putalpha(m)
    d = ImageDraw.Draw(col); d.text((36, 60), label, font=F(34), fill=(255, 255, 255))
    d.text((36, 110), '✓ verified · ' + src, font=F(22, 'Medium'), fill=(225, 230, 255))
    return col


def small_piece(col, w=46, h=30):
    m = Image.new('L', (w + 24, h + 24), 0); dm = ImageDraw.Draw(m)
    dm.rounded_rectangle((4, 16, 4 + w, 16 + h), 7, fill=255); dm.ellipse((4 + w / 2 - 9, 3, 4 + w / 2 + 9, 21), fill=255)
    dm.ellipse((w - 5, 16 + h / 2 - 9, w + 13, 16 + h / 2 + 9), fill=255)
    p = Image.new('RGBA', m.size, col + (255,)); p.putalpha(m); return p


def stat_block(big, small, w=520, h=190):
    t = Image.new('RGB', (w, h), (20, 22, 32)); d = ImageDraw.Draw(t)
    d.text((36, 22), big, font=F(88), fill=(255, 255, 255)); d.text((40, 128), small, font=F(32, 'SemiBold'), fill=(150, 185, 255))
    return add_rim(rounded(t, 30), 30, 3)


# ---------- the film ----------
SYS = Cam(670, 300, 1.85)                         # the system map on the main board
L2C = Cam(720, 480, 1.38)                         # answer.py
L4C = Cam(974, 527, 2.2)                          # the steps of "Answer a question"
K2C = Cam(560, 440, 1.35)                         # config.py
OVR = Cam(720, 450, 1.0)                          # the whole board
INF = box('L0_system', 'Inference')
MAPI = box('L0_system', 'Model API')
ANS = box('L2_file', 'Answer a question')
SYSBOX = sorted(LV['L0_system']['boxes'], key=lambda b: (b['x'], b['y']))
L2STEPS = [box('L2_file', n) for n in ('Tidy', 'Find', 'Ask', 'Return')]
L4STEPS = [box('L4_step', n) for n in ('Tidy', 'Find', 'Ask', 'Return')]
TRAIN = (590, 653, 98, 49)                        # the training folder tile on the board
KEYLINE = (108, 546, 900, 44)                     # line 4 of config.py
RISK = (978, 412, 432, 70)                        # the "secret written into the code" warning in the side panel

T = dict(rise=0.0, pops=5.8, dive1=10.3, l2=11.9, dive2=15.4, l4=16.8, whip=20.0, atlas=21.0, out=26.4, globe=28.4,
         back=35.0, snap=35.8, ovl=41.6, sec=46.4, cfg=47.4, pull=52.4, end=56.6, fin=62.2)
DUR = T['fin']


def board_frame(t):
    """The board shot sequence (rise -> pops -> dive into inference -> answer.py -> dive -> steps). Returns (np img, pil overlays fn)."""
    over = []
    if t < T['dive1']:
        p = seg(t, 0.4, 3.2); q = inout(p)
        cam = Cam(lerp(720, SYS.cx, q), lerp(430, SYS.cy, q), lz(0.9, SYS.z, q) * (1 + 0.06 * seg(t, 3.2, T['dive1'])))
        img = render_arr(build_L0(t), cam) if t < 4.6 else render('L0_system', cam)
        ta = out_cubic(seg(t, 4.5, 5.1)) * (1 - seg(t, 8.4, 9.0)); img = img * (1 - 0.5 * ta)
        def ov(cv_, cam=cam):
            kinetic(cv_, 'Atlas drew it.', t, 2.0, 4.4, 860, 96)
            for i, b in enumerate(SYSBOX):
                st = T['pops'] + 0.16 * i
                k = out_back(seg(t, st, st + 0.5)) * (1 - inout(seg(t, 9.0 + 0.05 * i, 9.7 + 0.05 * i)))
                if b['name'].startswith('Inference'): k = max(k, out_back(seg(t, 9.4, 10.0)))
                pop(cv_, 'L0_system', (b['x'], b['y'], b['w'], b['h']), cam, k, rx=14, ry=-10 + 4 * (i % 5), lift=40)
            kinetic(cv_, 'For the first time,', t, 4.6, 8.8, 150, 84)
            kinetic(cv_, 'you can see what the AI built, with Atlas.', t, 5.1, 8.8, 255, 76)
        over.append(ov)
        rx = lerp(42, 0, out_cubic(p)); sc = lerp(0.35, 1, out_cubic(p))
        return img, over, dict(rx=rx, ry=lerp(-8, 3, seg(t, 0, T['dive1'])), scale=sc, fade=out_cubic(seg(t, 0.2, 1.4)))
    if t < T['l2']:
        p = seg(t, T['dive1'], T['l2'])
        img, a, cam = dive('L0_system', Cam(SYS.cx, SYS.cy, SYS.z * 1.06), INF, 'L2_file', L2C, p)
        if a < 0.5:
            over.append(lambda cv_: pop(cv_, 'L0_system', INF, cam, 1 - seg(p, 0.0, 0.5), rx=14, ry=-2, lift=40))
        return img, over, dict(ry=lerp(3, -4, p))
    if t < T['dive2']:
        u = t - T['l2']; cam = Cam(L2C.cx, L2C.cy, L2C.z * (1 + 0.04 * u / 3.5))
        img = render('L2_file', cam)
        def ov(cv_):
            for i, b in enumerate(L2STEPS):
                st = 0.9 + 0.14 * i
                k = out_back(seg(u, st, st + 0.5)) * (1 - inout(seg(u, 2.7, 3.2)))
                pop(cv_, 'L2_file', b, cam, k, rx=10, ry=(-16, 16, -16, 16)[i], lift=34, dx=(-30, 30, -30, 30)[i], dy=(-18, -18, 18, 18)[i])
            kinetic(cv_, 'Every file.', u, 0.25, 3.3, 110, 76, x=150)
            kinetic(cv_, 'Every step.', u, 0.85, 3.3, 205, 76, x=150)
        over.append(ov)
        return img, over, dict(ry=lerp(-4, 5, u / 3.5), rx=lerp(4, -2, u / 3.5))
    if t < T['l4']:
        p = seg(t, T['dive2'], T['l4'])
        img, a, cam = dive('L2_file', Cam(L2C.cx, L2C.cy, L2C.z * 1.04), ANS, 'L4_step', L4C, p)
        return img, over, dict(ry=lerp(5, 0, p))
    u = t - T['l4']; cam = Cam(L4C.cx, L4C.cy, L4C.z * (1 + 0.05 * u / 3.2))
    img = render('L4_step', cam)
    def ov(cv_):
        for i, b in enumerate(L4STEPS):
            st = 0.25 + 0.12 * i; k = out_back(seg(u, st, st + 0.55))
            pop(cv_, 'L4_step', b, cam, k, rx=(12, 12, -12, -12)[i], ry=(-20, 20, -20, 20)[i], lift=20,
                dx=(-70, 70, -70, 70)[i] * (1 + 0.3 * u / 3), dy=(-50, -50, 50, 50)[i] * (1 + 0.3 * u / 3), grow=0.12)
        kinetic(cv_, 'In words you can read.', u, 0.6, 3.2, 120, 76)
    over.append(ov)
    return img, over, dict(rx=lerp(0, 6, u / 3.2), ry=lerp(0, -6, u / 3.2))


PATH = [(1550, 820), (1250, 700), (1000, 760), (760, 610), (560, 690), (380, 520), (560, 360), (860, 300), (1150, 380), (1380, 260), (1560, 200)]
def path_at(p):
    """Smooth point along the Atlas path, p in 0..1 (Catmull-Rom)."""
    n = len(PATH) - 1; x = clamp(p) * n; i = min(int(x), n - 1); f = x - i
    p0, p1, p2, p3 = PATH[max(i - 1, 0)], PATH[i], PATH[i + 1], PATH[min(i + 2, n)]
    def cr(a, b, c, d): return 0.5 * (2 * b + (-a + c) * f + (2 * a - 5 * b + 4 * c - d) * f * f + (-a + 3 * b - 3 * c + d) * f ** 3)
    return (cr(p0[0], p1[0], p2[0], p3[0]), cr(p0[1], p1[1], p2[1], p3[1]))


def atlas_frame(t):
    """Whip out to the whole board; Atlas flies across and the map lights up behind it."""
    if t < T['atlas']:
        p = seg(t, T['whip'], T['atlas']); q = inout(p)
        L4end = Cam(L4C.cx, L4C.cy, L4C.z * 1.05)
        if q < 0.5:
            cam = Cam(lerp(L4end.cx, L4end.cx, q), L4end.cy, lz(L4end.z, 0.9, q)); img = render('L4_step', cam)
            img = img * (1 - seg(q, 0.3, 0.5)) + render('L0_system', Cam(lerp(980, 720, q), lerp(520, 450, q), lz(3.0, 1.0, q))) * seg(q, 0.3, 0.5)
        else:
            img = render('L0_system', Cam(lerp(850, OVR.cx, q), lerp(480, OVR.cy, q), lz(2.0, OVR.z, q)))
        return zoom_blur(img, 0.06 * math.sin(math.pi * p)), [], dict(ry=lerp(0, -5, q), rx=lerp(6, 8, q))
    u = t - T['atlas']; cam = Cam(OVR.cx, OVR.cy - 10 * u / 5.4, OVR.z * (1 + 0.03 * u / 5.4))
    img = render('L0_system', cam)
    def ov(cv_):
        x, y, w, h = cam.rect(MAPI)
        # reused template views: a soft blue check sweeps over blocks Atlas did not need to redraw
        d = ImageDraw.Draw(cv_)
        for i, b in enumerate(SYSBOX):
            if b['name'].startswith('Model API'): continue
            ka = math.sin(math.pi * seg(u, 3.0 + 0.08 * i, 3.9 + 0.08 * i))
            if ka > 0:
                bx_, by_, bw_, bh_ = cam.rect((b['x'], b['y'], b['w'], b['h']))
                d.rounded_rectangle((bx_ - 4, by_ - 4, bx_ + bw_ + 4, by_ + bh_ + 4), 10, outline=(120, 190, 255, int(230 * ka)), width=3)
        # the signal: Model API fails -> it turns red
        if u > 1.4:
            pulse = 0.6 + 0.4 * math.sin((u - 1.4) * 9) if u < 2.4 else 1.0
            lay = Image.new('RGBA', (W, H), (0, 0, 0, 0)); dl = ImageDraw.Draw(lay)
            dl.rounded_rectangle((x - 6, y - 6, x + w + 6, y + h + 6), 12, outline=(255, 70, 80, int(255 * pulse)), width=5, fill=(255, 50, 60, int(70 * pulse)))
            cv_.alpha_composite(lay.filter(ImageFilter.GaussianBlur(18))); cv_.alpha_composite(lay)
        # the rule, written like code, on a ready-made template card
        k = out_back(seg(u, 0.3, 0.8))
        if k > 0:
            cw, ch = 640, 236; card = Image.new('RGB', (cw, ch), (16, 18, 26)); dc = ImageDraw.Draw(card)
            dc.rounded_rectangle((28, 22, 330, 62), 20, fill=(34, 44, 76)); dc.text((46, 28), 'ready-made template ✓', font=F(24, 'SemiBold'), fill=(150, 195, 255))
            code = [[('if ', (198, 120, 221)), ('model_api', (230, 232, 240)), ('.', (230, 232, 240)), ('failed', (97, 175, 239)), (':', (230, 232, 240))],
                    [('    show(', (230, 232, 240)), ('RED', (255, 95, 100)), (')', (230, 232, 240))]]
            total = sum(len(t_) for line in code for t_, _ in line); n = int(total * seg(u, 0.6, 1.4)); yy = 92
            for line in code:
                xx = 32
                for t_, c in line:
                    part = t_[:max(0, n)]; n -= len(t_)
                    if part: dc.text((xx, yy), part, font=MONO(38), fill=c)
                    xx += dc.textlength(t_, font=MONO(38))
                yy += 60
            card = add_rim(rounded(card, 28), 28, 3); card, _ = warp_tile(card, 6, -14, 0)
            card = card.resize((max(4, int(card.width * (0.6 + 0.4 * k))), max(4, int(card.height * (0.6 + 0.4 * k)))), Image.LANCZOS)
            cx_, cy_ = min(x + w + 60 + card.width / 2, W - 80 - card.width / 2), y + h + 40 + card.height / 2
            put(cv_, card, cx_, cy_, shadow=0.5 * min(k, 1), glow=0.6 * min(k, 1), drop=22)
        kinetic(cv_, 'It writes the logic, too.', u, 0.6, 2.9, 880, 84)
        kinetic(cv_, 'Ready-made by default. New only when it’s needed.', u, 3.0, 5.3, 880, 60)
    return img, [ov], dict(rx=6 - 4 * seg(u, 0, 5.4), ry=-5 + 6 * seg(u, 0, 5.4))


def atlas_light(img, bp, full):
    """The board lights up along the path Atlas has flown (bp 0..1); `full` 0..1 brings the rest up."""
    pts = [path_at(i / 80 * bp) for i in range(81)]
    m = Image.new('L', (W // 4, H // 4), 0); dm = ImageDraw.Draw(m)
    if bp > 0.001:
        dm.line([(x / 4, y / 4) for x, y in pts], fill=255, width=95, joint='curve')
        for x, y in pts[::8] + pts[-1:]: dm.ellipse((x / 4 - 48, y / 4 - 48, x / 4 + 48, y / 4 + 48), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(14)).resize((W, H), Image.BILINEAR)
    lit = np.maximum(np.asarray(m).astype(np.float32)[..., None] / 255, full)
    return img * (0.16 + 0.84 * lit)


def atlas_bot(cv_, bp, a, u, size, at=None):
    """The Atlas bot with its light trail (when flying along the path) or parked at `at`."""
    if a <= 0: return
    if at is None:
        bx, by = path_at(bp)
        trail = Image.new('RGBA', (W, H), (0, 0, 0, 0)); dt = ImageDraw.Draw(trail)
        tail = [path_at(max(0, bp - 0.12 * (1 - i / 30))) for i in range(31)]
        for i in range(30): dt.line([tail[i], tail[i + 1]], fill=(110, 170, 255, int((10 + 200 * i / 30) * a)), width=int(4 + 14 * i / 30))
        cv_.alpha_composite(trail.filter(ImageFilter.GaussianBlur(10))); cv_.alpha_composite(trail.filter(ImageFilter.GaussianBlur(2)))
        by -= 60
    else:
        bx, by = at
    sz = int(size * (0.6 + 0.4 * out_back(min(1, a)))); bob = 8 * math.sin(u * 5)
    b = BOT.resize((sz, sz), Image.LANCZOS); b.putalpha(b.getchannel('A').point(lambda v: int(v * a)))
    put(cv_, b, bx, by + bob, glow=0.55 * a)


CITIES = [(37.8, -122.4), (40.7, -74.0), (51.5, -0.1), (48.9, 2.35), (52.5, 13.4), (-23.5, -46.6), (6.5, 3.4),
          (40.4, -3.7), (19.4, -99.1), (43.7, -79.4), (59.3, 18.1), (-34.6, -58.4), (30.0, 31.2), (55.8, 37.6), (28.6, 77.2), (35.7, 139.7)]


def globe_frame(t):
    """Pull further out: the board becomes a floating panel above the Earth; pieces of open-source code fly up into it."""
    # the board as a panel
    u = t - T['out']
    pz = 1 - inout(seg(t, T['out'], T['globe'] + 0.4))            # 1 = board fills frame, 0 = small panel
    pz = max(pz, inout(seg(t, T['back'] - 0.4, T['snap'])))       # comes back at the end
    board = render('L0_system', Cam(OVR.cx, OVR.cy - 10, OVR.z * 1.03))
    sc = lerp(0.42, 1.0, pz); ty = lerp(-300, 0, pz)
    panel, pts = persp(board, rx=lerp(24, 8, pz), ry=lerp(0, 1, pz), scale=sc, ty=ty)
    gy_in = out_cubic(seg(t, T['out'] + 0.5, T['globe'] + 1.0)) * (1 - inout(seg(t, T['back'] - 0.6, T['snap'])))
    R = 560; LON0 = -40 + 9 * u; LAT0 = 26
    cv_ = Image.new('RGBA', (W, H), BG + (255,))
    # faint stars
    rng = np.random.default_rng(3); d = ImageDraw.Draw(cv_)
    for x, y, b in zip(rng.integers(0, W, 160), rng.integers(0, H, 160), rng.random(160)):
        d.point((int(x), int(y)), fill=(200, 210, 255, int(40 + 120 * b * gy_in)))
    gx = W / 2; gyc = lerp(H + 700, H + 160, gy_in)
    if gy_in > 0.01:
        g = render_globe(R, LON0, LAT0, u); cv_.alpha_composite(g, (int(gx - g.width / 2), int(gyc - g.height / 2)))
    # panel mask from its corners
    mask = Image.new('L', (W, H), 0); ImageDraw.Draw(mask).polygon([tuple(p) for p in pts], fill=255)
    pim = to_pil(panel); cv_.paste(pim, (0, 0), mask)
    if pz < 0.98:   # luminous rim around the floating panel
        rl = Image.new('RGBA', (W, H), (0, 0, 0, 0)); ImageDraw.Draw(rl).line([tuple(p) for p in pts] + [tuple(pts[0])], fill=(120, 190, 255, int(255 * (1 - pz))), width=3)
        cv_.alpha_composite(rl.filter(ImageFilter.GaussianBlur(12))); cv_.alpha_composite(rl)
    hub = ((pts[2][0] + pts[3][0]) / 2, (pts[2][1] + pts[3][1]) / 2 - 20)
    fly = seg(t, T['globe'], T['back'] - 0.4)
    if gy_in > 0.3 and 0 < fly < 1:
        lines = Image.new('RGBA', (W, H), (0, 0, 0, 0)); dl = ImageDraw.Draw(lines); ends = []
        hlab = int(gy_in * 255)
        for i, (la, lo) in enumerate(CITIES):
            p = project(la, lo, R, LON0, LAT0)
            if not p: continue
            gw = 2 * (R + int(R * 0.22)); p = (p[0] + gx - gw / 2, p[1] + gyc - gw / 2)
            if p[1] > H + 40: continue
            mx, my = (p[0] + hub[0]) / 2, min(p[1], hub[1]) - 120 - 40 * (i % 3)
            arc = [((1 - s) ** 2 * p[0] + 2 * (1 - s) * s * mx + s * s * hub[0], (1 - s) ** 2 * p[1] + 2 * (1 - s) * s * my + s * s * hub[1]) for s in np.linspace(0, 1, 40)]
            dl.line(arc, fill=(120, 200, 255, int(120 * gy_in)), width=2)
            ends.append((p, arc, i))
        cv_.alpha_composite(lines.filter(ImageFilter.GaussianBlur(3))); cv_.alpha_composite(lines)
        d = ImageDraw.Draw(cv_)
        for p, arc, i in ends:
            d.ellipse((p[0] - 6, p[1] - 6, p[0] + 6, p[1] + 6), fill=(150, 225, 255, hlab))
            for j in range(2):
                ph = (fly * 2.2 + i * 0.137 + j * 0.5) % 1
                q = arc[int(ph * 39)]; sp = small_piece((110 + 40 * j, 160, 255))
                cv_.alpha_composite(sp, (int(q[0] - sp.width / 2), int(q[1] - sp.height / 2)))
        # source labels (text only), Hugging Face clearly in frame
        by_x = sorted(ends, key=lambda e: e[0][0])
        if by_x:
            for name, e, tt in [('Hugging Face', by_x[-1], 0.32), ('GitHub', by_x[0], 0.32), ('open-source libraries', by_x[len(by_x) // 2], 0.15)]:
                q = e[1][int(39 * tt)]; f = F(32); tw = d.textlength(name, font=f)
                x0 = q[0] + 26 if name != 'GitHub' else q[0] - 26 - tw - 40
                x0 = clamp(x0, 40, W - 80 - tw); la = int(255 * seg(fly, 0.05, 0.15) * gy_in)
                lab = rounded(Image.new('RGB', (int(tw + 40), 56), (255, 255, 255)), 28); ImageDraw.Draw(lab).text((20, 8), name, font=f, fill=(17, 17, 20))
                lab.putalpha(lab.getchannel('A').point(lambda v: int(v * la / 255))); cv_.alpha_composite(lab, (int(x0), int(q[1] - 28)))
        # the hub: Plovane library
        card = add_rim(rounded(Image.new('RGB', (420, 96), (18, 20, 30)), 24), 24, 3); dc = ImageDraw.Draw(card)
        lg = LOGO.resize((58, 60), Image.LANCZOS); card.alpha_composite(lg, (24, 18)); dc.text((100, 26), 'Plovane library', font=F(34), fill=(255, 255, 255))
        card.putalpha(card.getchannel('A').point(lambda v: int(v * gy_in)))
        put(cv_, card, hub[0], hub[1] + 10, glow=0.9 * gy_in)
    kinetic(cv_, 'It looks at what the world already built,', t, T['globe'] + 0.6, T['back'] - 0.3, 70, 64)
    kinetic(cv_, 'and borrows the best of it.', t, T['globe'] + 1.4, T['back'] - 0.3, 160, 64, col=(160, 200, 255))
    return to_np(cv_)


SNAPS = [('windowed', 'more-itertools'), ('chunked', 'more-itertools'), ('backoff', 'boltons')]
def snap_frame(t):
    """Back on the board (blurred, dark). The three real pieces fly in and lock into the code template; the app's numbers pop."""
    u = t - T['snap']
    base = render('L0_system', Cam(OVR.cx, OVR.cy - 10, OVR.z * (1.03 + 0.05 * u / 5.8)))
    dk = inout(seg(u, 0, 0.6)); bl = cv2.GaussianBlur(base, (0, 0), 1 + 14 * dk) * (1 - 0.55 * dk)
    cv_ = to_pil(bl)
    # template card centre-left, pieces dock into it
    tw_, th_ = 760, 560; tx, ty = 560, 560
    ca = out_cubic(seg(u, 0.1, 0.6))
    if ca > 0:
        card = Image.new('RGB', (tw_, th_), (16, 18, 26)); dc = ImageDraw.Draw(card)
        dc.text((40, 34), 'code template', font=F(30, 'SemiBold'), fill=(150, 160, 190))
        for j in range(3):
            y = 110 + j * 145; done = seg(u, 1.0 + 0.45 * j, 1.35 + 0.45 * j)
            dc.rounded_rectangle((40, y, tw_ - 40, y + 118), 20, outline=(70, 80, 120), width=2)
            if done < 1: dc.text((70, y + 40), 'slot ' + str(j + 1), font=F(28, 'Medium'), fill=(80, 90, 120))
        card = add_rim(rounded(card, 34), 34, 3); card, off = warp_tile(card, 8, 10 * (1 - ca) + 6, 0)
        card.putalpha(card.getchannel('A').point(lambda v: int(v * ca)))
        put(cv_, card, tx, ty + 60 * (1 - ca), shadow=0.6 * ca, glow=0.6 * ca, drop=30)
    for j, (lab, src) in enumerate(SNAPS):
        st = 0.5 + 0.45 * j; k = seg(u, st, st + 0.85)
        if k <= 0: continue
        q = out_cubic(k); sx, sy = W + 300, 200 + 250 * j
        ex, ey = tx + 10, ty - th_ / 2 + 110 + j * 145 + 59 + 60 * (1 - ca)
        px = lerp(sx, ex, q); py = lerp(sy, ey, q) - math.sin(math.pi * q) * 120
        pc = puzzle_piece(lab, src); pc, _ = warp_tile(pc, 0, 25 * (1 - q) + 6, -14 * (1 - q))
        sq = 1 + 0.25 * math.sin(math.pi * seg(k, 0.85, 1.0))           # tiny squash as it locks
        pc = pc.resize((int(pc.width * sq * 0.92), int(pc.height * 0.92 / sq)), Image.LANCZOS)
        put(cv_, pc, px, py, shadow=0.5, glow=0.4 + 0.6 * math.sin(math.pi * seg(k, 0.8, 1.0)), drop=24)
    # the numbers, popping out as blocks on the right
    for j, (big, small) in enumerate([('2,097', 'tokens saved'), ('244', 'lines not written'), ('3', 'verified pieces reused')]):
        st = 2.6 + 0.35 * j; k = out_back(seg(u, st, st + 0.5))
        if k <= 0: continue
        b = stat_block(big, small); b, _ = warp_tile(b, 10 * (1 - k) + 4, -18 + 6 * j, 0)
        s = 0.5 + 0.5 * k; b = b.resize((max(4, int(b.width * s)), max(4, int(b.height * s))), Image.LANCZOS)
        put(cv_, b, 1440, 300 + 230 * j, shadow=0.55 * k, glow=0.7 * k, drop=26)
    kinetic(cv_, 'Less to write. Less to worry about.', u, 3.9, 5.8, 940, 60)
    return to_np(cv_)


TCAM = Cam(720, 640, 2.05)                      # the folder tiles, where the overlays show
TCAM_END = Cam(TCAM.cx - 20, TCAM.cy, TCAM.z * 1.10)
VIEWS = [('O2_backend', 'Backend', ['gateway'], (110, 170, 255)),
         ('O3_tester', 'Testing', ['evals'], (255, 170, 70)),
         ('O4_developer', 'Developer', ['inference', 'ingestion'], (120, 220, 160)),
         ('O1_cyber', 'Security', ['gateway', 'training'], (255, 90, 100))]
VSTART = [0.9, 1.75, 2.6, 3.45]                  # when each view sweeps in (s into the montage)


def ovl_frame(t):
    """One place, many lenses: the same folder tiles flip through backend, testing, developer and security overlays."""
    u = t - T['ovl']
    q = inout(seg(u, 0.0, 0.9))
    cam = Cam(lerp(OVR.cx, TCAM.cx, q), lerp(OVR.cy - 10, TCAM.cy, q), lz(OVR.z * 1.08, TCAM.z, q))
    if u > 0.9: cam = Cam(lerp(TCAM.cx, TCAM_END.cx, seg(u, 0.9, 4.8)), TCAM.cy, lz(TCAM.z, TCAM_END.z, seg(u, 0.9, 4.8)))
    cur, prev = 'L0_system', None; wipe = 1.0; vi = -1
    for i, st in enumerate(VSTART):
        if u >= st: prev, cur, wipe, vi = cur, VIEWS[i][0], out_cubic(seg(u, st, st + 0.28)), i
    img = render(cur, cam)
    sx = -1
    if prev is not None and wipe < 1:                                    # a scan line sweeps the new lens across
        sx = int(lerp(-80, W + 80, wipe)); old = render(prev, cam); img[:, max(0, sx):] = old[:, max(0, sx):]
    over = []
    def ov(cv_):
        if 0 <= sx <= W:
            col = VIEWS[vi][3]; lay = Image.new('RGBA', (W, H), (0, 0, 0, 0)); dl = ImageDraw.Draw(lay)
            dl.rectangle((sx - 3, 0, sx + 3, H), fill=col + (255,)); cv_.alpha_composite(lay.filter(ImageFilter.GaussianBlur(22))); cv_.alpha_composite(lay)
        if vi >= 0:
            tag, name, tiles, col = VIEWS[vi]; st = VSTART[vi]
            end = VSTART[vi + 1] if vi + 1 < len(VSTART) else 99
            for j, nm in enumerate(tiles):                               # the tiles this lens has something to say about lift out
                k = out_back(seg(u, st + 0.2 + 0.06 * j, st + 0.5 + 0.06 * j)) * (1 - inout(seg(u, end - 0.15, end)))
                pop(cv_, tag, box(tag, nm), cam, k, rx=12, ry=(-12, 12)[j % 2], lift=36, grow=0.22)
            a = out_cubic(seg(u, st, st + 0.2)) * (1 - seg(u, end - 0.1, end))
            if a > 0:                                                     # the lens name, as a glowing chip
                f = F(54); d = ImageDraw.Draw(Image.new('L', (1, 1))); tw = d.textlength(name + ' view', font=f)
                chip = Image.new('RGB', (int(tw + 110), 96), (16, 18, 26)); dc = ImageDraw.Draw(chip)
                dc.ellipse((32, 36, 56, 60), fill=col); dc.text((76, 14), name + ' view', font=f, fill=(246, 247, 250))
                chip = add_rim(rounded(chip, 48), 48, 3); chip.putalpha(chip.getchannel('A').point(lambda v: int(v * a)))
                put(cv_, chip, W / 2, 150 - 20 * (1 - a), shadow=0.5 * a, glow=0.6 * a, drop=16)
        kinetic(cv_, 'One board. Every point of view.', u, 1.0, 4.75, 900, 64)
    over.append(ov)
    return img, over, dict(rx=lerp(6, 3, seg(u, 0, 4.8)), ry=lerp(1, -4, seg(u, 0, 4.8)))


def sec_frame(t):
    """Dive from the board into config.py: line 4 holds a live key. A red outline strobes like a switch, the warning pops."""
    if t < T['cfg']:
        p = seg(t, T['sec'], T['cfg'])
        img, a, cam = dive('O1_cyber', TCAM_END, TRAIN, 'K2_config', K2C, p)
        return img, None
    u = t - T['cfg']; cam = Cam(K2C.cx + 30 * u / 5, K2C.cy, K2C.z * (1 + 0.07 * u / 5))
    img = render('K2_config', cam)
    on = [(0.7, 0.8), (0.9, 1.0), (1.1, 1.35), (1.5, 9)]          # the switch: three quick flashes, then it stays on
    lit = any(a <= u < b for a, b in on); flash = u in () or (0.7 <= u < 1.5)
    if lit: img = img * np.array([1.0, 0.86, 0.86], np.float32) if 0.7 <= u < 1.5 else img
    cv_ = to_pil(img)
    if lit:
        x, y, w, h = cam.rect(KEYLINE)
        lay = Image.new('RGBA', (W, H), (0, 0, 0, 0)); dl = ImageDraw.Draw(lay)
        dl.rounded_rectangle((x - 14, y - 8, x + w + 14, y + h + 8), 14, outline=(255, 70, 80, 255), width=5)
        dl.rounded_rectangle((x - 14, y - 8, x + w + 14, y + h + 8), 14, fill=(255, 60, 70, 34))
        cv_.alpha_composite(lay.filter(ImageFilter.GaussianBlur(16))); cv_.alpha_composite(lay)
        d = ImageDraw.Draw(cv_)
        for yy in range(int(y - 8), int(y + h + 8), 6):                      # scanlines while it strobes
            if 0.7 <= u < 1.5: d.line((x - 14, yy, x + w + 14, yy), fill=(255, 80, 90, 40))
    k = out_back(seg(u, 1.6, 2.2)) * (1 - inout(seg(u, 4.4, 5.0)))
    pop(cv_, 'K2_config', RISK, cam, k, rx=8, ry=-16, lift=0, grow=0.45, dx=-640, dy=-250)
    kinetic(cv_, 'And it stops what you’d regret.', u, 2.0, 4.9, 900, 76)
    return to_np(cv_), dict(ry=lerp(4, -3, u / 5))


MORPH0, MORPH1 = T['end'] - 2.6, T['end']                 # the board flows into the Plovane logo
LOGO_W, LOGO_C = 250, (W / 2, 330)            # where the end card's logo sits


def pull_state(t):
    """All the way out: config.py falls back into the board, then the board backs away into a floating panel."""
    if t < T['pull'] + 1.0:
        r = inout(seg(t, T['pull'], T['pull'] + 1.0))
        img, a, cam = dive('L0_system', Cam(OVR.cx, OVR.cy - 10, OVR.z * 1.08), TRAIN, 'K2_config',
                           Cam(K2C.cx + 30, K2C.cy, K2C.z * 1.07), 1 - r)
        return img, dict()
    r = inout(seg(t, T['pull'] + 1.0, MORPH0 + 0.3))
    img = render('L0_system', Cam(OVR.cx, OVR.cy - 10, OVR.z * 1.08))
    return img, dict(scale=lerp(1, 0.62, r), rx=lerp(0, 14, r), ry=lerp(0, -8, r), rim=r)


_morph = {}
def morph_data():
    """Drops: bright pixels of the floating board (start) paired with points on the logo's strokes (end)."""
    if _morph: return _morph
    img, c = pull_state(MORPH0); start = finish(img, [], c)
    rng = np.random.default_rng(11); N = 7000
    lum = start.mean(-1); ys, xs = np.nonzero(lum > 0.22)
    pick = rng.choice(len(xs), N, replace=len(xs) < N)
    sx, sy = xs[pick].astype(np.float32), ys[pick].astype(np.float32)
    lh = int(LOGO_W * LOGO.height / LOGO.width); la = np.asarray(LOGO.resize((LOGO_W, lh), Image.LANCZOS))[..., 3]
    ty, tx = np.nonzero(la > 160); tp = rng.choice(len(tx), N, replace=True)
    ex = tx[tp] + LOGO_C[0] - LOGO_W / 2; ey = ty[tp] + LOGO_C[1] - lh / 2
    o1, o2 = np.argsort(sx + 0.3 * sy), np.argsort(ex + 0.3 * ey)          # left of the board pours into the left of the logo
    ex2, ey2 = np.empty(N), np.empty(N); ex2[o1] = ex[o2]; ey2[o1] = ey[o2]
    delay = (sx / W) * 0.32 + rng.random(N) * 0.06                         # a wave from left to right
    swirl = (60 + 50 * rng.random(N)) * np.where(sy < H / 2, 1, -1)
    _morph.update(start=start, sx=sx, sy=sy, ex=ex2.astype(np.float32), ey=ey2.astype(np.float32), delay=delay.astype(np.float32),
                  swirl=swirl.astype(np.float32), dens=N / max(1, (la > 160).sum() / 4))
    return _morph


def morph_frame(t):
    """The board melts into liquid light that flows together into the gold Plovane logo."""
    M = morph_data(); m = (t - MORPH0) / (MORPH1 - MORPH0)
    bg = np.array(BG, np.float32) / 255
    p = np.clip((m * 1.45 - M['delay']) / 0.9, 0, 1); q = p * p * p * (p * (6 * p - 15) + 10)   # smootherstep per drop
    x = M['sx'] + (M['ex'] - M['sx']) * q; y = M['sy'] + (M['ey'] - M['sy']) * q
    dx, dy = M['ex'] - M['sx'], M['ey'] - M['sy']; L = np.hypot(dx, dy) + 1e-3
    bend = np.sin(np.pi * q) * M['swirl']; x += -dy / L * bend; y += dx / L * bend
    # the board fades where its drops have left
    left = float(np.mean(q > 0.02)); out = M['start'] * (1 - out_cubic(clamp(left * 1.3))) + bg * out_cubic(clamp(left * 1.3))
    # splat drops into a density field at half resolution, blur, threshold -> a liquid surface
    hw, hh = W // 2, H // 2
    xi = np.clip((x / 2).astype(np.int32), 0, hw - 1); yi = np.clip((y / 2).astype(np.int32), 0, hh - 1)
    live = q > 0.02
    D = np.zeros((hh, hw), np.float32); Q = np.zeros((hh, hw), np.float32)
    np.add.at(D, (yi[live], xi[live]), 1.0); np.add.at(Q, (yi[live], xi[live]), q[live])
    sig = 3.0 + 6.0 * float(np.mean(np.sin(np.pi * q[live]))) if live.any() else 2.2
    Db = cv2.GaussianBlur(D, (0, 0), sig) * (sig / 3.0) ** 2; Qb = cv2.GaussianBlur(Q, (0, 0), sig) * (sig / 3.0) ** 2
    mix = np.clip(Qb / np.maximum(Db, 1e-4), 0, 1)
    th = M['dens'] * 0.16
    A = np.clip((Db - th * 0.6) / (th * 0.8), 0, 1); A = A * A * (3 - 2 * A)
    gx = cv2.Sobel(Db, cv2.CV_32F, 1, 0, ksize=3); gy = cv2.Sobel(Db, cv2.CV_32F, 0, 1, ksize=3)
    n = np.hypot(gx, gy) + th * 0.6
    light = np.clip((-gx * 0.6 - gy * 0.8) / n, 0, 1)                                 # light from top-left
    cool = np.array([110, 190, 255], np.float32) / 255; gold_lo = np.array([205, 150, 52], np.float32) / 255; gold_hi = np.array([255, 226, 150], np.float32) / 255
    base = cool * (1 - mix[..., None]) + gold_lo * mix[..., None]
    col = base * (0.75 + 0.25 * light[..., None]) + (gold_hi - base * 0.5) * (light ** 6)[..., None] * 0.9
    col = cv2.resize(col, (W, H), interpolation=cv2.INTER_LINEAR); Af = cv2.resize(A, (W, H), interpolation=cv2.INTER_LINEAR)[..., None]
    glow = cv2.GaussianBlur(Af * col, (0, 0), 14) * 0.7
    la = out_cubic(seg(m, 0.80, 0.99))                                     # the liquid settles into the real logo
    out = np.clip(out * (1 - Af) + col * Af + glow * (1 - la), 0, 1)
    if la > 0:
        out = out * (1 - Af * la) + bg * Af * la
        cv_ = to_pil(out); lh = int(LOGO_W * LOGO.height / LOGO.width); lg = LOGO.resize((LOGO_W, lh), Image.LANCZOS)
        lg.putalpha(lg.getchannel('A').point(lambda v: int(v * la))); put(cv_, lg, LOGO_C[0], LOGO_C[1])
        out = to_np(cv_)
    return out


def end_frame(t):
    u = t - T['end']; cv_ = Image.new('RGBA', (W, H), BG + (255,))
    a = 1.0; s = 1.0 + 0.04 * out_cubic(seg(u, 0, 5))     # the logo is already there: it formed out of the board
    lw = int(LOGO_W * s); lg = LOGO.resize((lw, int(lw * LOGO.height / LOGO.width)), Image.LANCZOS)
    lg.putalpha(lg.getchannel('A').point(lambda v: int(v * a))); put(cv_, lg, LOGO_C[0], LOGO_C[1])
    kinetic(cv_, 'Plovane', u, 0.5, 99, 470, 104)
    kinetic(cv_, 'Know what your AI built.', u, 0.9, 99, 610, 46, col=(160, 170, 195), weight='Medium')
    k = out_back(seg(u, 1.5, 2.1))
    if k > 0:
        bw, bh = 460, 100; g = Image.linear_gradient('L').rotate(90).resize((bw, bh))
        btn = rounded(Image.composite(Image.new('RGB', (bw, bh), (150, 92, 245)), Image.new('RGB', (bw, bh), (84, 118, 255)), g), 50)
        db = ImageDraw.Draw(btn); f = F(40); tw = db.textlength('Join the waitlist', font=f); db.text(((bw - tw) / 2, 23), 'Join the waitlist', font=f, fill=(255, 255, 255))
        btn = btn.resize((int(bw * (0.6 + 0.4 * k)), int(bh * (0.6 + 0.4 * k))), Image.LANCZOS)
        put(cv_, btn, W / 2, 790, glow=0.9 * min(1, k))
    kinetic(cv_, 'with Atlas', u, 2.4, 99, 900, 34, col=(150, 185, 255), weight='SemiBold')
    return to_np(cv_)


def finish(img, overs, cam3d):
    """Overlays, 3D turn of the whole frame, rim when it floats, vignette."""
    cv_ = to_pil(img)
    for fn in overs or []: fn(cv_)
    img = to_np(cv_)
    c = dict(rx=0, ry=0, scale=1, fade=1, rim=0); c.update(cam3d or {})
    sc = c['scale'] * (1 + 0.0) ; img2, pts = persp(img, c['rx'], c['ry'], sc)
    if c['rim'] > 0 or sc < 0.999:
        cv2_ = to_pil(img2); rl = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        ra = int(255 * max(c['rim'], (1 - sc) * 2.5) * c['fade'])
        ImageDraw.Draw(rl).line([tuple(p) for p in pts] + [tuple(pts[0])], fill=(120, 190, 255, min(255, ra)), width=3)
        cv2_.alpha_composite(rl.filter(ImageFilter.GaussianBlur(14))); cv2_.alpha_composite(rl); img2 = to_np(cv2_)
    img2 = img2 * c['fade'] + np.array(BG, np.float32) / 255 * (1 - c['fade'])
    return img2


def frame_at(t):
    global VIG
    if VIG is None:
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        VIG = (1 - 0.35 * np.clip(((xx - W / 2) / (W * 0.62)) ** 2 + ((yy - H / 2) / (H * 0.68)) ** 2, 0, 1))[..., None]
    if t < T['whip']:
        img, ov, c = board_frame(t); out = finish(img, ov, c)
    elif t < T['out']:
        img, ov, c = atlas_frame(t); out = finish(img, ov, c)
        if t > T['out'] - 0.01: pass
    elif t < T['snap']:
        out = globe_frame(t)
    elif t < T['ovl']:
        out = snap_frame(t)
    elif t < T['sec']:
        img, ov, c = ovl_frame(t); out = finish(img, ov, c)
    elif t < T['pull']:
        r = sec_frame(t)
        if isinstance(r, tuple) and r[1] is None: out = finish(r[0], [], dict(ry=4))
        else: out = finish(r[0], [], r[1])
    elif t < MORPH0:
        img, c = pull_state(t); out = finish(img, [], c)
    elif t < T['end']:
        out = morph_frame(t)
    else:
        out = end_frame(t)
    # soft cross-dissolve at the hand-offs that change renderer (each is matched by camera, this just hides the seam)
    out = out * VIG
    return (np.clip(out, 0, 1) * 255).astype(np.uint8)


def render_i(i): return frame_at(i / FPS).tobytes()


if __name__ == '__main__':
    if os.environ.get('STILLS'):
        for s in os.environ['STILLS'].split(','):
            Image.fromarray(frame_at(float(s))).save(os.path.join(HERE, 'render', f'flow_{float(s):05.2f}.png')); print('still', s)
        sys.exit()
    out = sys.argv[1]; FPS = int(sys.argv[2]) if len(sys.argv) > 2 else FPS
    n = int(DUR * FPS)
    ff = subprocess.Popen(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
                           '-c:v', 'libx264', '-crf', '16', '-preset', 'medium', '-pix_fmt', 'yuv420p', out], stdin=subprocess.PIPE)
    with Pool(int(os.environ.get('PROCS', '4'))) as pool:
        for i, b in enumerate(pool.imap(render_i, range(n), chunksize=4)):
            ff.stdin.write(b)
            if i % 150 == 0: print(f'{i}/{n}', flush=True)
    ff.stdin.close(); ff.wait(); print('wrote', out)
