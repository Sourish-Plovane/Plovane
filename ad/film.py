"""Plovane Atlas ad: the whole film in one renderer (opener + story), resolution-independent, beat-locked at 120 BPM.

Story: chaos on white -> "Meet Plovane." on black -> the board builds itself ("Atlas drew it.") -> headline -> dive
system -> folder -> file -> steps -> "It writes the logic, too." -> globe / Plovane library -> the real pieces snap in
with the app's numbers -> overlay montage (Backend / Testing / Developer / Security) -> dive into config.py, key flash
-> the board flows into the gold Plovane logo -> "Join the waitlist".

Every screen is a still of the real app (ad/assets/film, app chrome hidden, DPR 3, extra close-ups at each dive
level so nothing is enlarged more than ~1.5x). Rendered at 2x (3840x2160) and downscaled; sub-frame motion blur on
fast moves, depth of field behind lifted blocks, film grain. Silent.

usage: python film.py <out.mp4>                 env: SS=2 (supersampling), PROCS=3, STILLS="12.5,30" -> render/film_<t>.png
"""
import functools, json, math, os, subprocess, sys
from multiprocessing import Pool
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from globe import render_globe, project

SS = float(os.environ.get('SS', '2'))
RW, RH = int(1920 * SS), int(1080 * SS)
FPS = 30
def U(v): return v * SS                                   # 1080p units -> render pixels

BLACK = (0, 0, 0)
BLUE, LIGHT, DEEP = (70, 145, 255), (160, 205, 255), (36, 86, 220)
GOLD = (233, 180, 76)
RED = (255, 72, 84)
INK = (16, 16, 20)
WHITE = (246, 247, 250)
GREEN = (64, 214, 140)
AMBER = (255, 184, 72)

FD = lambda s, w='SemiBold': ImageFont.truetype(f'/usr/share/fonts/opentype/inter/InterDisplay-{w}.otf', max(1, int(s)))
FT = lambda s, w='Medium': ImageFont.truetype(f'/usr/share/fonts/opentype/inter/Inter-{w}.otf', max(1, int(s)))
MONO = lambda s: ImageFont.truetype('/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Regular.ttf', max(1, int(s)))

clamp = lambda x, a=0.0, b=1.0: max(a, min(b, x))
def seg(t, a, b): return clamp((t - a) / (b - a)) if b != a else float(t >= a)
def lerp(a, b, p): return a + (b - a) * p
def lz(a, b, p): return math.exp(lerp(math.log(a), math.log(b), p))
def out_quint(x): return 1 - (1 - x) ** 5
def out_expo(x): return 1.0 if x >= 1 else 1 - 2 ** (-10 * x)
def out_cubic(x): return 1 - (1 - x) ** 3
def inout_cubic(x): x = clamp(x); return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2
def in_cubic(x): return x ** 3
def inout_sine(x): return -(math.cos(math.pi * x) - 1) / 2
def inout(x): return 4 * x ** 3 if x < .5 else 1 - (-2 * x + 2) ** 3 / 2
def inout_quint(x): return 16 * x ** 5 if x < .5 else 1 - (-2 * x + 2) ** 5 / 2
def out_back(x, s=1.4): x -= 1; return 1 + x * x * ((s + 1) * x + s)
def smooth(x): x = clamp(x); return x * x * (3 - 2 * x)


# ====================================================================================================
# footage: real app stills, grouped in families of ever-closer close-ups that share one world coordinate system
# ====================================================================================================
ASSETS = os.path.join(HERE, 'assets', 'film')
LV = {d['tag']: d for d in json.load(open(os.path.join(ASSETS, 'levels.json')))}
DPR = 3
def boxes(tag): return LV[tag]['boxes']
def find(tag, name):
    for b in LV[tag]['boxes']:
        if (b.get('name') or '').replace('🗂️', '').strip().startswith(name): return (b['x'], b['y'], b['w'], b['h'])
    raise KeyError(f'{tag}:{name}')

FAMILIES = {   # family -> (base still, [stills], reference) ; reference aligns every still to the base's coordinates
    'board': ('B0', ['B0', 'BI1', 'BI2', 'BI3', 'BI4', 'BI5'], 'Inference'),
    'fine': ('B0', ['B0', 'BF1', 'BF2', 'BF3'], 'Fine-tune'),
    'file': ('F0', ['F0', 'FA1', 'FA2'], 'Answer a question'),
    'config': ('C0', ['C0', 'CK1'], '@key'),
}
def _ref(tag, ref):
    if ref == '@key': return LV[tag]['extra']['key']
    return find(tag, ref)
XF = {}   # tag -> (k, ox, oy): still css = world * k + o
for fam, (base, tags, ref) in FAMILIES.items():
    b0 = _ref(base, ref)
    for tg in tags:
        b = _ref(tg, ref); k = b[2] / b0[2]; XF[(fam, tg)] = (k, b[0] - b0[0] * k, b[1] - b0[1] * k)

@functools.lru_cache(maxsize=6)
def still(tag):
    cl = os.path.join(ASSETS, f'clean_{tag}.png')                        # the diagram redrawn cleanly (clean_board.py)
    return np.asarray(Image.open(cl if os.path.exists(cl) else os.path.join(ASSETS, f'still_{tag}.png')).convert('RGB'))
@functools.lru_cache(maxsize=None)
def still_bg(tag):
    """The app's background colour in a still (median of a strip just inside the edge)."""
    a = still(tag); h, w = a.shape[:2]; m = int(12 * DPR)
    strip = np.concatenate([a[h // 4:3 * h // 4, m:m + 4].reshape(-1, 3), a[h // 4:3 * h // 4, w - m - 4:w - m].reshape(-1, 3)])
    return tuple(int(v) for v in np.median(strip, 0))
@functools.lru_cache(maxsize=8)
def still_lv(tag, lvl):
    a = still(tag)
    return a if lvl == 0 else cv2.resize(a, (a.shape[1] >> lvl, a.shape[0] >> lvl), interpolation=cv2.INTER_AREA)


class Cam:
    """Looks at world point (cx, cy) with zoom z (z=1: the 1440-css-wide app fills the frame width)."""
    def __init__(s, cx, cy, z, ox=None, oy=None): s.cx, s.cy, s.z = cx, cy, z; s.ox = RW / 2 if ox is None else ox; s.oy = RH / 2 if oy is None else oy
    @property
    def s(s): return RW / 1440 * s.z
    def pt(s, x, y): return ((x - s.cx) * s.s + s.ox, (y - s.cy) * s.s + s.oy)
    def rect(s, b): x, y = s.pt(b[0], b[1]); return (x, y, b[2] * s.s, b[3] * s.s)
    def view(s): return ((0 - s.ox) / s.s + s.cx, (0 - s.oy) / s.s + s.cy, RW / s.s, RH / s.s)
def mix_cam(a, b, p): return Cam(lerp(a.cx, b.cx, p), lerp(a.cy, b.cy, p), lz(a.z, b.z, p))


def _warp(arr, a, tx, ty, lvl=0, bg=None):
    k = a * (2 ** lvl)                                                    # src is downsampled by 2**lvl
    M = np.float32([[k, 0, tx], [0, k, ty]])
    return cv2.warpAffine(arr, M, (RW, RH), flags=cv2.INTER_CUBIC if k > 1.02 else cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=BLACK if bg is None else bg)


def _place(fam, tag, cam):
    k, ox, oy = XF[(fam, tag)]; a = cam.s / (DPR * k)                      # screen px per still px
    tx = cam.ox - (ox / k + cam.cx) * cam.s; ty = cam.oy - (oy / k + cam.cy) * cam.s
    return a, tx, ty


def covers(fam, tag, rect, tol=0.01):
    k, ox, oy = XF[(fam, tag)]
    x0, y0 = (0 - ox) / k, (0 - oy) / k; x1, y1 = (1440 - ox) / k, (900 - oy) / k; mw, mh = rect[2] * tol, rect[3] * tol
    return rect[0] >= x0 - mw and rect[1] >= y0 - mh and rect[0] + rect[2] <= x1 + mw and rect[1] + rect[3] <= y1 + mh


def render(fam, cam, override=None, rep=False):
    """The family's footage seen by the camera (float32 0-1). Uses the closest still that covers the view and
    crossfades to an even closer one before the coarser one would be enlarged more than ~1.4x."""
    tags = FAMILIES[fam][1]; v = cam.view()
    cov = [t for t in tags if covers(fam, t, v)] or [tags[0]]
    cov.sort(key=lambda t: XF[(fam, t)][0])                               # coarse -> fine
    # the coarsest still that is still sharp enough, and the next finer one to blend toward
    pick = cov[0]
    for t in cov:
        if _place(fam, t, cam)[0] <= 1.5: pick = t; break
        pick = t
    i = cov.index(pick); pair = [(pick, 1.0)]
    if i + 1 < len(cov):
        up = _place(fam, pick, cam)[0]; w = smooth((up - 1.0) / 0.4)
        if w > 0: pair = [(pick, 1 - w), (cov[i + 1], w)]
    if i > 0 and _place(fam, pick, cam)[0] < 1.0 and len(pair) == 1:
        pass
    out = None
    for tag, w in pair:
        if w <= 0.001: continue
        a, tx, ty = _place(fam, tag, cam); lvl = 0
        while lvl < 3 and a * (2 ** (lvl + 1)) < 0.75: lvl += 1
        src = override if (override is not None and tag == FAMILIES[fam][0] and lvl == 0) else still_lv(tag, lvl)
        if override is not None and tag == FAMILIES[fam][0] and lvl > 0:
            src = cv2.resize(override, (override.shape[1] >> lvl, override.shape[0] >> lvl), interpolation=cv2.INTER_AREA)
        img = _warp(src, a, tx, ty, lvl, still_bg(FAMILIES[fam][0]) if rep else None).astype(np.float32) / 255
        out = img * w if out is None else out + img * w
    return out


def crop_world(fam, rect, screen_w):
    """A sharp crop of a world rectangle, from the closest still that holds it, sized for screen_w px."""
    tags = sorted(FAMILIES[fam][1], key=lambda t: -XF[(fam, t)][0])
    for tg in tags:
        if covers(fam, tg, rect, 0.0):
            k, ox, oy = XF[(fam, tg)]
            x0, y0 = int((rect[0] * k + ox) * DPR), int((rect[1] * k + oy) * DPR)
            x1, y1 = int(((rect[0] + rect[2]) * k + ox) * DPR), int(((rect[1] + rect[3]) * k + oy) * DPR)
            if (x1 - x0) >= screen_w / 1.5 or tg == tags[-1]:
                return still(tg)[max(0, y0):y1, max(0, x0):x1]
    k, ox, oy = XF[(fam, FAMILIES[fam][0])]; a = still(FAMILIES[fam][0])
    return a[max(0, int((rect[1] * k + oy) * DPR)):int(((rect[1] + rect[3]) * k + oy) * DPR), max(0, int((rect[0] * k + ox) * DPR)):int(((rect[0] + rect[2]) * k + ox) * DPR)]


def dive(pfam, pcam, box, cfam, ccam, p, track=False):
    """Zoom-through, matched on a block: the camera flies into a block of the parent level; the block opens into the
    child level (child drawn inside the block's rounded outline, which grows past the frame). p: 0 parent .. 1 child."""
    q = (inout_cubic if track else inout_quint)(clamp(p))
    zw = 1440 / box[2]; zh = (RH / (RW / 1440)) / box[3]; zend = max(zw, zh) * 1.04
    bx, by = box[0] + box[2] / 2, box[1] + box[3] / 2
    z = lz(pcam.z, zend, q); c = out_cubic(min(1, q * 1.2))
    cam = Cam(lerp(pcam.cx, bx, c), lerp(pcam.cy, by, c), z)
    if track:                                                       # the block glides steadily across the screen (no swing)
        cam = Cam(bx - (1 - q) * (bx - pcam.cx) * pcam.z / z, by - (1 - q) * (by - pcam.cy) * pcam.z / z, z)
    r = cam.rect(box); endw = box[2] * RW / 1440 * zend
    ch = Cam(ccam.cx, ccam.cy, ccam.z * r[2] / endw, r[0] + r[2] / 2, r[1] + r[3] / 2)
    a = smooth(seg(r[2], 0.06 * RW, 0.22 * RW))
    img = render(pfam, cam) if (r[0] > 0 or r[1] > 0 or r[0] + r[2] < RW or r[1] + r[3] < RH or a < 1) else None
    if a > 0:
        child = render(cfam, ch, rep=True)                          # pad past the still's edge with its own background
        m = np.zeros((RH, RW), np.uint8)
        rad = int(min(r[2], r[3]) * 0.06)
        f = r[2] / endw; ccx, ccy = r[0] + r[2] / 2, r[1] + r[3] / 2           # the child's real extent (16:9) inside the block
        cw, chh = min(r[2], RW * f), min(r[3], RH * f)
        x0, y0, x1, y1 = int(ccx - cw / 2), int(ccy - chh / 2), int(ccx + cw / 2), int(ccy + chh / 2)
        if x0 < -RW * 4 or y0 < -RH * 4: m[:] = 255
        else:
            Image.fromarray(m)
            pm = Image.new('L', (RW, RH), 0); ImageDraw.Draw(pm).rounded_rectangle((max(x0, -10), max(y0, -10), min(x1, RW + 10), min(y1, RH + 10)), max(2, min(rad, 400)), fill=255)
            m = np.asarray(pm)
        mm = (m.astype(np.float32) / 255 * a)[..., None]
        img = child if img is None else img * (1 - mm) + child * mm
    return img, cam, a


# ====================================================================================================
# drawing helpers (PIL RGBA on PIL canvas at render resolution)
# ====================================================================================================
def to_pil(img): return Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).convert('RGBA')
def to_np(im): return np.asarray(im.convert('RGB')).astype(np.float32) / 255


def rounded(im, r):
    m = Image.new('L', im.size, 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, im.width - 1, im.height - 1), int(r), fill=255)
    out = im.convert('RGBA'); a = out.getchannel('A') if im.mode == 'RGBA' else Image.new('L', im.size, 255)
    from PIL import ImageChops
    out.putalpha(ImageChops.multiply(a, m)); return out


def grad_img(w, h, c0, c1, angle=0.65):
    x = np.linspace(0, 1, w)[None, :]; y = np.linspace(0, 1, h)[:, None]; t = np.clip(angle * x + (1 - angle) * y, 0, 1)[..., None]
    return Image.fromarray((np.array(c0) * (1 - t) + np.array(c1) * t).astype(np.uint8))


def rim(im, r, width=None, alpha=235):
    """Thin light-to-deep blue gradient rim + a faint top highlight on a rounded RGBA layer."""
    w, h = im.size; width = width or max(1, int(U(1.5)))
    ring = Image.new('L', (w, h), 0); ImageDraw.Draw(ring).rounded_rectangle((0, 0, w - 1, h - 1), int(r), outline=alpha, width=width)
    g = grad_img(w, h, LIGHT, DEEP).convert('RGBA'); g.putalpha(ring); out = im.copy(); out.alpha_composite(g)
    hl = Image.new('L', (w, h), 0); ImageDraw.Draw(hl).rounded_rectangle((width, width, w - 1 - width, h - 1 - width), int(max(1, r - width)), outline=70, width=max(1, width // 2))
    top = Image.linear_gradient('L').resize((w, h)).point(lambda v: max(0, 255 - v * 3))
    from PIL import ImageChops
    wl = Image.new('RGBA', (w, h), (255, 255, 255, 255)); wl.putalpha(ImageChops.multiply(hl, top)); out.alpha_composite(wl)
    return out


def glow_layer(alpha, blur, strength, col=BLUE):
    pad = int(blur * 2); g = Image.new('L', (alpha.width + pad * 2, alpha.height + pad * 2), 0); g.paste(alpha, (pad, pad))
    g = g.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(min(255, v * strength)))
    lay = Image.new('RGBA', g.size, col + (255,)); lay.putalpha(g); return lay, pad


def put(canvas, tile, cx, cy, shadow=0.0, glow=0.0, drop=0, reflect=0.0):
    x, y = int(cx - tile.width / 2), int(cy - tile.height / 2)
    if shadow > 0:
        blur = int(U(22)); a = tile.getchannel('A').point(lambda v: int(v * shadow))
        sh = Image.new('RGBA', (tile.width + blur * 4, tile.height + blur * 4), (0, 0, 0, 0))
        sh.paste(Image.new('RGBA', tile.size, (0, 0, 0, 255)), (blur * 2, blur * 2), a)
        canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)), (x - blur * 2, y - blur * 2 + int(drop)))
    if glow > 0:
        lay, pad = glow_layer(tile.getchannel('A'), U(20), glow)
        canvas.alpha_composite(lay, (x - pad, y - pad))
    canvas.alpha_composite(tile, (x, y))
    if reflect > 0:
        rf = tile.transpose(Image.FLIP_TOP_BOTTOM); fade = Image.linear_gradient('L').resize(rf.size).point(lambda v: int(max(0, 255 - v * 2.6) * reflect))
        from PIL import ImageChops
        rf.putalpha(ImageChops.multiply(rf.getchannel('A'), fade)); canvas.alpha_composite(rf, (x, y + tile.height + int(U(6))))


def glass(canvas, w, h, r, draw=None, cx=0, cy=0, alpha=1.0, reflect=0.0, glow=0.35, frost=True, fill=(12, 18, 32)):
    """A glassy rounded block: frosted (blurred, darkened) backdrop, deep translucent fill, inner light from the top,
    thin gradient rim, soft blue glow and an optional reflection. draw(d, im) paints its content."""
    w, h = int(w), int(h); x, y = int(cx - w / 2), int(cy - h / 2)
    if alpha <= 0.002: return
    if frost:
        x0, y0, x1, y1 = max(0, x), max(0, y), min(canvas.width, x + w), min(canvas.height, y + h)
        if x1 > x0 and y1 > y0:
            reg = canvas.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(U(16)))
            dk = Image.new('RGBA', reg.size, (0, 0, 0, int(120 * alpha))); reg.alpha_composite(dk)
            m = Image.new('L', (w, h), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), int(r), fill=int(255 * alpha))
            canvas.paste(reg, (x0, y0), m.crop((x0 - x, y0 - y, x1 - x, y1 - y)))
    tile = Image.new('RGBA', (w, h), fill + (int(200 * alpha),))
    inner = Image.linear_gradient('L').resize((w, h)).point(lambda v: int(max(0, 60 - v * 0.55) * alpha))
    lit = Image.new('RGBA', (w, h), (190, 215, 255, 255)); lit.putalpha(inner); tile.alpha_composite(lit)
    tile = rounded(tile, r)
    if draw: draw(ImageDraw.Draw(tile), tile)
    tile = rim(tile, r, alpha=int(235 * alpha))
    if alpha < 1: tile.putalpha(tile.getchannel('A').point(lambda v: int(v * alpha)))
    put(canvas, tile, cx, cy, shadow=0.45 * alpha, glow=glow * alpha, drop=U(14), reflect=reflect * alpha)


def tracked(d, xy, s, font, fill, track=-0.02, anchor_center=False):
    """Text with tracking (em fraction), kerning kept."""
    size = font.size; adv = [d.textlength(s[:i], font=font) + track * size * i for i in range(len(s) + 1)]
    x, y = xy
    if anchor_center: x -= adv[-1] / 2
    for i, ch in enumerate(s):
        if ch != ' ': d.text((x + adv[i], y), ch, font=font, fill=fill)
    return adv[-1]


def text_width(s, font, track=-0.02):
    d = ImageDraw.Draw(Image.new('L', (1, 1))); return d.textlength(s, font=font) + track * font.size * (len(s) - 1)


def headline(canvas, lines, t, t_in, t_out, cy=None, size=120, col=WHITE, gap=1.12, weight='SemiBold', stagger=0.18, x=None):
    """Large tightly tracked type: each line rises in from a slight blur with a long ease-out, then fades."""
    if t < t_in or t > t_out: return
    n = len(lines); f = FD(U(size), weight); lh = U(size) * gap
    cy = RH / 2 if cy is None else U(cy); y0 = cy - lh * n / 2
    for i, item in enumerate(lines):
        s, c = (item, col) if isinstance(item, str) else item
        k = out_quint(seg(t, t_in + i * stagger, t_in + i * stagger + 0.65)); o = 1 - smooth(seg(t, t_out - 0.45, t_out))
        a = k * o
        if a <= 0.003: continue
        tw = text_width(s, f); pad = int(U(40))
        im = Image.new('RGBA', (int(tw + pad * 2), int(lh + pad * 2)), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        tracked(d, (pad, pad), s, f, c + (255,))
        bl = (1 - k) * U(10)
        if bl > 0.5: im = im.filter(ImageFilter.GaussianBlur(bl))
        im.putalpha(im.getchannel('A').point(lambda v: int(v * a)))
        xx = (RW - im.width) / 2 if x is None else U(x) - pad
        canvas.alpha_composite(im, (int(xx), int(y0 + i * lh - pad + (1 - k) * U(26))))


_capg = {}
def caption(canvas, lines, t, t_in, t_out, size=50):
    """A small lower-left caption over the live footage, on a soft dark gradient (the demo stays visible)."""
    if t < t_in - 0.3 or t > t_out: return
    a = smooth(seg(t, t_in - 0.3, t_in + 0.4)) * (1 - smooth(seg(t, t_out - 0.45, t_out)))
    if 'g' not in _capg:
        h = int(U(420)); g = (np.linspace(0, 1, h) ** 1.6 * 200).astype(np.uint8)
        al = Image.fromarray(np.repeat(g[:, None], RW, 1), 'L'); w = Image.new('RGBA', (RW, h), (0, 0, 0, 255)); w.putalpha(al)
        _capg['g'] = w
    if a > 0.003:
        gg = _capg['g'].copy(); gg.putalpha(gg.getchannel('A').point(lambda v: int(v * a))); canvas.alpha_composite(gg, (0, RH - gg.height))
    n = len(lines); lh = size * 1.14
    headline(canvas, lines, t, t_in, t_out, cy=1080 - 92 - lh * n / 2, size=size, x=110, stagger=0.14, gap=1.14)


def caps(d, xy, s, size, fill, track=0.14, center=False):
    f = FT(U(size), 'SemiBold'); return tracked(d, xy, s.upper(), f, fill, track, center)


# ====================================================================================================
# camera finishing: 3D turn, depth of field, light falloff
# ====================================================================================================
def persp(img, rx=0.0, ry=0.0, scale=1.0, ty=0.0, f=None, tx=0.0):
    f = f or RW * 1.05; pts = []; a, b = math.radians(rx), math.radians(ry)
    for x, y in [(-RW / 2, -RH / 2), (RW / 2, -RH / 2), (RW / 2, RH / 2), (-RW / 2, RH / 2)]:
        x, y = x * scale, y * scale; y2 = y * math.cos(a); z = y * math.sin(a)
        x2 = x * math.cos(b) + z * math.sin(b); z2 = -x * math.sin(b) + z * math.cos(b); k = f / (f + z2)
        pts.append((RW / 2 + x2 * k + U(tx), RH / 2 + y2 * k + U(ty)))
    src = img; sw, sh_ = RW, RH
    if scale < 0.9:                                                 # shrink with area averaging first: no shimmer
        sw, sh_ = max(8, int(RW * scale * 1.15)), max(8, int(RH * scale * 1.15)); src = cv2.resize(img, (sw, sh_), interpolation=cv2.INTER_AREA)
    M = cv2.getPerspectiveTransform(np.float32([(0, 0), (sw, 0), (sw, sh_), (0, sh_)]), np.float32(pts))
    return cv2.warpPerspective(src, M, (RW, RH), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=BLACK), pts


_vig = {}
def vignette():
    if 'v' not in _vig:
        yy, xx = np.mgrid[0:RH, 0:RW].astype(np.float32)
        r = ((xx - RW / 2) / (RW * 0.6)) ** 2 + ((yy - RH / 2) / (RH * 0.62)) ** 2
        _vig['v'] = (1 - 0.42 * np.clip(r, 0, 1.4) ** 1.3)[..., None].astype(np.float32)
    return _vig['v']


_rimc = {}
def cool_rim(img, pts, a):
    """A cool blue light around the app's screen: a thin bright edge with a soft bloom, blue on the left to cyan on the right."""
    if a <= 0.01: return img
    m = Image.new('L', (RW, RH), 0); ImageDraw.Draw(m).line([tuple(p) for p in pts] + [tuple(pts[0])], fill=255, width=max(2, int(U(2))))
    m = np.asarray(m).astype(np.float32) / 255
    g = cv2.GaussianBlur(m, (0, 0), U(42)) * 4.0 + cv2.GaussianBlur(m, (0, 0), U(10)) * 1.8 + m * 1.0
    ph = (_NOW[0] * 0.33) % 1.0 * 1.6 - 0.3                            # a highlight sweeping along the edge, left to right
    xs = np.linspace(0, 1, RW, dtype=np.float32)[None, :]
    g = g * (0.75 + 1.1 * np.exp(-((xs - ph) / 0.16) ** 2))
    if 'c' not in _rimc:
        xs = np.linspace(0, 1, RW, dtype=np.float32)[None, :, None]
        _rimc['c'] = (1 - xs) * np.array([0.30, 0.52, 1.0], np.float32) + xs * np.array([0.40, 0.86, 1.0], np.float32)
    return np.clip(img + g[..., None] * _rimc['c'] * (0.85 * a), 0, 1)


def finish(img, rx=0.0, ry=0.0, scale=1.0, ty=0.0, rim_a=0.0):
    """Turn the frame in 3D with depth of field (the receding side goes soft) and a light rim when it floats."""
    if abs(rx) < 0.05 and abs(ry) < 0.05 and abs(scale - 1) < 0.001 and ty == 0 and rim_a <= 0.01: return img
    out, pts = persp(img, rx, ry, scale, ty)
    tilt = max(abs(rx), abs(ry))
    if tilt > 1.0:
        soft = cv2.GaussianBlur(out, (0, 0), U(1.2) + U(0.16) * tilt)
        yy, xx = np.mgrid[0:RH:8, 0:RW:8].astype(np.float32)
        d = np.abs((yy - RH / 2) / (RH / 2)) * min(1, abs(rx) / 20) + np.abs((xx - RW / 2) / (RW / 2)) * min(1, abs(ry) / 20)
        m = cv2.resize(np.clip((d - 0.25) / 0.75, 0, 1).astype(np.float32), (RW, RH))[..., None]
        out = out * (1 - m) + soft * m
    return cool_rim(out, pts, rim_a)


def dof_blur(img, k):
    """Shallow depth of field behind lifted blocks."""
    if k <= 0.01: return img
    return cv2.GaussianBlur(img, (0, 0), U(0.5) + U(5.5) * k)


def lift(canvas, fam, box, cam, k, rx=0.0, ry=0.0, lift_px=40, grow=0.16, dx=0.0, dy=0.0):
    """A real block lifts off the board toward the camera: sharp crop, blue rim, glow, soft shadow on the board."""
    if k <= 0.002: return
    x, y, w, h = cam.rect(box)
    if w < 8 or x > RW or y > RH or x + w < 0 or y + h < 0: return
    s = 1 + grow * k; tw, th = max(4, int(w * s)), max(4, int(h * s))
    if tw > RW * 1.6: return
    crop = crop_world(fam, box, tw)
    if crop.size == 0: return
    r = max(4, int(min(tw, th) * 0.07))
    t = rounded(Image.fromarray(crop).resize((tw, th), Image.LANCZOS), r); t = rim(t, r)
    t = warp_tile(t, rx * k, ry * k)
    put(canvas, t, x + w / 2 + U(dx) * k, y + h / 2 - U(lift_px) * k + U(dy) * k, shadow=0.6 * min(1, k), glow=0.55 * min(1, k), drop=U(10 + 26 * k))


def warp_tile(rgba, rx=0.0, ry=0.0, rz=0.0, f=None):
    w, h = rgba.size; f = f or U(1700); a, b, c = map(math.radians, (rx, ry, rz)); pts = []
    for x, y in [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]:
        x, y = x * math.cos(c) - y * math.sin(c), x * math.sin(c) + y * math.cos(c)
        y2 = y * math.cos(a); z = y * math.sin(a); x2 = x * math.cos(b) + z * math.sin(b); z2 = -x * math.sin(b) + z * math.cos(b)
        k = f / (f + z2); pts.append((x2 * k, y2 * k))
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]; x0, y0 = math.floor(min(xs)) - 2, math.floor(min(ys)) - 2
    ow, oh = math.ceil(max(xs)) - x0 + 2, math.ceil(max(ys)) - y0 + 2
    M = cv2.getPerspectiveTransform(np.float32([(0, 0), (w, 0), (w, h), (0, h)]), np.float32([(p[0] - x0, p[1] - y0) for p in pts]))
    return Image.fromarray(cv2.warpPerspective(np.asarray(rgba), M, (ow, oh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0)))


# ====================================================================================================
# the board builds itself (blocks pop in, arrows draw themselves along their real paths)
# ====================================================================================================
SYS = [b for b in boxes('B0') if 'nest-card' in (b.get('cls') or '') or b['y'] < find('B0', 'training')[1] - 40]
SYS = [b for b in SYS if b['y'] < find('B0', 'datasets')[1] - 20]
TILES = [b for b in boxes('B0') if b['y'] >= find('B0', 'datasets')[1] - 20]
_CLEAN = json.load(open(os.path.join(ASSETS, 'clean_paths.json')))
MAIN_PATHS = _CLEAN['paths']                                          # the diagram's arrows: the app's connections, routed cleanly
LABELS = _CLEAN['labels']
def sysbox(name):
    for b in SYS:
        if b['name'].strip().startswith(name): return (b['x'], b['y'], b['w'], b['h'])
    raise KeyError(name)
_build = {}
def build_data():
    if _build: return _build
    a = still('B0'); P = DPR
    xs0 = min(b['x'] for b in SYS) - 30; ys0 = min(b['y'] for b in SYS) - 30
    xs1 = max(b['x'] + b['w'] for b in SYS) + 30; ys1 = max(b['y'] + b['h'] for b in SYS) + 60
    x0, y0, x1, y1 = int(xs0 * P), int(ys0 * P), int(xs1 * P), int(ys1 * P)
    sub = a[y0:y1, x0:x1].astype(np.int16)
    panel = np.median(sub.reshape(-1, 3), axis=0)
    content = np.abs(sub - panel).sum(-1) > 26
    blocks = sorted(SYS, key=lambda b: (b['x'], b['y']))
    rects = []
    inblock = np.zeros(content.shape, bool)
    for b in blocks:
        r = (int(b['x'] * P - x0 - 4 * P), int(b['y'] * P - y0 - 4 * P), int((b['x'] + b['w']) * P - x0 + 4 * P), int((b['y'] + b['h']) * P - y0 + 4 * P))
        rects.append(r); inblock[max(r[1], 0):r[3], max(r[0], 0):r[2]] = True
    line = content & ~inblock
    tb = [0.0 + 0.22 * i for i in range(len(blocks))]
    start = {}                                                    # an arrow starts growing once its source block is in
    for b, t0 in zip(blocks, tb): start[b['name'].strip().lower()] = t0
    speed = 560.0                                                 # css px per second along an arrow
    h, w = line.shape
    # every line pixel takes the time of the nearest point on a path: arrows, heads and labels appear as the arrow reaches them
    tim = np.full((h, w), np.inf, np.float32)
    for p in MAIN_PATHS:
        nm = p['src'].replace('-', ' '); t0 = next((v for k, v in start.items() if k.replace('-', ' ') == nm), 0.6) + 0.35
        pts = np.array(p['pts']); seglen = np.r_[0, np.cumsum(np.hypot(*np.diff(pts, axis=0).T))]
        for (x, y), sl in zip(pts, seglen):
            xi, yi = int(x * P - x0), int(y * P - y0)
            if 0 <= xi < w and 0 <= yi < h: tim[yi, xi] = min(tim[yi, xi], t0 + sl / speed)
    src_ok = np.isfinite(tim)
    _, lab = cv2.distanceTransformWithLabels((~src_ok).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    idx = np.full(lab.max() + 1, np.inf, np.float32); yy, xx = np.nonzero(src_ok); idx[lab[yy, xx]] = tim[yy, xx]
    rt = np.where(line, idx[lab], np.inf).astype(np.float32)
    base = a.copy(); base[y0:y1, x0:x1][content] = panel.astype(np.uint8)
    tile_bg = []
    for b in TILES:
        bx, by, bw, bh = [int(v * P) for v in (b['x'], b['y'], b['w'], b['h'])]
        bgc = a[by - 12 * P, bx - 12 * P].copy(); base[by - 3 * P:by + bh + 3 * P, bx - 3 * P:bx + bw + 3 * P] = bgc
    _build.update(base=base, rt=rt, rects=rects, tb=tb, reg=(x0, y0, x1, y1), dur=float(np.nanmax(np.where(np.isfinite(rt), rt, 0))))
    return _build


def build_board(t):
    """The main board at time t (seconds) of its construction, full-resolution uint8."""
    B = build_data(); a = still('B0')
    if t >= B['dur'] + 1.4: return a
    out = B['base'].copy(); x0, y0, x1, y1 = B['reg']; reg = out[y0:y1, x0:x1]; src = a[y0:y1, x0:x1]
    rt = B['rt']; shown = rt <= t; reg[shown] = src[shown]
    tip = (rt <= t) & (rt > t - 0.12)
    reg[tip] = np.clip(src[tip].astype(np.float32) * 0.35 + np.array(LIGHT) * 0.85, 0, 255).astype(np.uint8)
    for r, tb in zip(B['rects'], B['tb']):
        k = seg(t, tb, tb + 0.45)
        if k <= 0: continue
        sl = (slice(max(r[1], 0), r[3]), slice(max(r[0], 0), r[2]))
        if k >= 1: reg[sl] = src[sl]; continue
        s = 0.82 + 0.18 * out_back(k); cr = src[sl]; hh, ww = cr.shape[:2]; nw, nh = max(2, int(ww * s)), max(2, int(hh * s))
        sm = cv2.resize(cr, (nw, nh), interpolation=cv2.INTER_AREA); cx, cy = (r[0] + r[2]) // 2, (r[1] + r[3]) // 2
        px, py = cx - nw // 2, cy - nh // 2; al = out_cubic(k)
        ys0, xs0 = max(0, py), max(0, px); ys1, xs1 = min(reg.shape[0], py + nh), min(reg.shape[1], px + nw)
        patch = sm[ys0 - py:ys1 - py, xs0 - px:xs1 - px]
        reg[ys0:ys1, xs0:xs1] = (reg[ys0:ys1, xs0:xs1] * (1 - al) + patch * al).astype(np.uint8)
    for i, b in enumerate(TILES):
        k = out_cubic(seg(t, B['dur'] - 0.2 + 0.07 * i, B['dur'] + 0.25 + 0.07 * i))
        if k <= 0: continue
        P = DPR; bx, by, bw, bh = [int(v * P) for v in (b['x'], b['y'], b['w'], b['h'])]
        sl = (slice(by - 3 * P, by + bh + 3 * P), slice(bx - 3 * P, bx + bw + 3 * P))
        out[sl] = (out[sl] * (1 - k) + a[sl] * k).astype(np.uint8)
    return out


# ====================================================================================================
# OPENER (0 - 9.5 s): AI-written code piles up on white, errors stack, the lines land, everything is pulled into a
# point, the Plovane logo unfolds on black: "Meet Plovane."
# ====================================================================================================
CONTENT = os.environ.get('CONTENT', '/tmp/claude-0/film3/content.json')
_op = {}
KEYWORDS = {'def', 'return', 'import', 'from', 'if', 'not', 'for', 'in', 'class', 'async', 'await', 'const', 'function', 'with', 'as', 'raise', 'try', 'except'}
WINDOWS = [('src/inference/answer.py', 520, 330, 0.5, -8, 'You'), ('src/gateway/routes.py', 1400, 300, 0.9, 7, 'AI'),
           ('src/training/config.py', 980, 640, 1.3, -4, 'AI agent'), ('src/ingestion/ingest.py', 360, 760, 1.7, 6, 'Dev 2'),
           ('src/evals/harness.py', 1560, 770, 2.0, -7, 'AI'), ('src/vectordb/store.py', 1000, 190, 2.3, 3, 'Dev 3'),
           ('src/web/ask.ts', 200, 230, 2.6, -3, 'AI'), ('src/retriever/search.py', 1720, 470, 2.9, 5, 'AI agent')]
TOASTS = [('Key exposed', 'MODEL_API_KEY written into src/training/config.py', 760, 470, 3.6),
          ('500 on POST /ask', 'gateway/routes.py · no login check', 1180, 900, 3.85),
          ('0 tests', 'src/evals/harness.py has no tests', 300, 520, 4.1),
          ('Build failed', 'tests/test_northstar.py · 1 failing', 1420, 120, 4.3),
          ('TypeError', "'NoneType' object is not subscriptable", 620, 960, 4.5),
          ('Who wrote this?', '531 lines · no one has read them all', 1000, 380, 4.7)]
from timeline import O_SUCK, O_POINT, O_LOGO, O_END


def opener_assets():
    if _op: return _op
    files = json.load(open(CONTENT))['files']
    def code_window(path, w=620, h=400):
        w, h = int(U(w)), int(U(h)); im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), int(U(16)), fill=(24, 25, 30, 255), outline=(52, 54, 62, 255), width=int(U(2)))
        d.rounded_rectangle((0, 0, w - 1, int(U(44))), int(U(16)), fill=(33, 34, 41, 255)); d.rectangle((0, int(U(28)), w - 1, int(U(44))), fill=(33, 34, 41, 255))
        for i in range(3): d.ellipse((U(18 + i * 22), U(16), U(30 + i * 22), U(28)), fill=(90, 92, 102, 255))
        f = MONO(U(17)); d.text((U(100), U(13)), path, font=f, fill=(170, 172, 182, 255)); ys = []; y = U(62)
        for n, line in enumerate(files[path].splitlines()[:16]):
            d.text((U(18), y), f'{n + 1:>2}', font=f, fill=(90, 92, 102, 255)); x = U(58)
            for tok in line.replace('\t', '    ').split(' '):
                col = (198, 160, 255) if tok.strip('():,') in KEYWORDS else (240, 200, 120) if tok[:1] in '"\'' else (228, 230, 236)
                if 'sk-live' in tok: col = (255, 120, 110); tok = tok[:10] + '••••••"'
                d.text((x, y), tok, font=f, fill=col + (255,)); x += d.textlength(tok + ' ', font=f)
                if x > w - U(20): break
            ys.append(y); y += U(25)
            if y > h - U(24): break
        return im, ys
    def toast(text, sub):
        f1, f2 = FT(U(22), 'Bold'), FT(U(18), 'Medium'); d0 = ImageDraw.Draw(Image.new('L', (1, 1)))
        w = int(max(d0.textlength(text, font=f1), d0.textlength(sub, font=f2)) + U(92)); h = int(U(84))
        im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), int(U(18)), fill=(255, 255, 255, 255), outline=(228, 228, 234, 255), width=int(U(2)))
        d.ellipse((U(20), U(24), U(56), U(60)), fill=RED + (255,)); d.text((U(32), U(22)), '!', font=FT(U(28), 'Bold'), fill=(255, 255, 255, 255))
        d.text((U(72), U(14)), text, font=f1, fill=INK + (255,)); d.text((U(72), U(46)), sub, font=f2, fill=(110, 112, 120, 255))
        return im
    def cursor(label):
        f = FT(U(18), 'Bold'); tw = int(ImageDraw.Draw(Image.new('L', (1, 1))).textlength(label, font=f))
        im = Image.new('RGBA', (int(tw + U(60)), int(U(64))), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        d.polygon([(U(4), U(2)), (U(4), U(26)), (U(10), U(20)), (U(14), U(29)), (U(18), U(27)), (U(14), U(19)), (U(22), U(19))], fill=(30, 30, 36, 255), outline=(255, 255, 255, 255))
        d.rounded_rectangle((U(20), U(28), U(20) + tw + U(24), U(58)), int(U(15)), fill=(30, 30, 36, 255)); d.text((U(32), U(31)), label, font=f, fill=(255, 255, 255, 255))
        return im
    _op['win'] = [dict(zip(('path', 'cx', 'cy', 't0', 'tilt', 'label'), w), im=code_window(w[0]), cur=cursor(w[5])) for w in WINDOWS]
    _op['toast'] = [dict(zip(('text', 'sub', 'cx', 'cy', 't0'), t), im=toast(t[0], t[1])) for t in TOASTS]
    return _op


def opener_frame(t):
    A = opener_assets()
    cv_ = Image.new('RGBA', (RW, RH), (255, 255, 255, 255))
    suck = in_cubic(seg(t, O_SUCK, O_POINT)); push = 1 + 0.05 * seg(t, 0.4, O_SUCK)
    cx0, cy0 = RW / 2, RH / 2
    def cam(x, y):
        px, py = (U(x) - cx0) * push + cx0, (U(y) - cy0) * push + cy0
        return px + (cx0 - px) * suck, py + (cy0 - py) * suck
    if t < O_POINT:
        layer = Image.new('RGBA', (RW, RH), (0, 0, 0, 0))
        for w in A['win']:
            if t < w['t0']: continue
            k = out_back(seg(t, w['t0'], w['t0'] + 0.5)); im, ys = w['im']
            x, y = cam(w['cx'], w['cy']); sc = (0.55 + 0.45 * k) * (1 - 0.97 * suck) * 0.82 * push
            shown = int(len(ys) * seg(t, w['t0'] + 0.2, w['t0'] + 2.2)); win = im.copy()
            if shown < len(ys):
                cut = int(ys[shown] - U(4)); ImageDraw.Draw(win).rectangle((U(50), cut, win.width - U(6), win.height - U(6)), fill=(24, 25, 30, 255))
            ww, hh = max(2, int(win.width * sc)), max(2, int(win.height * sc))
            if ww < 4: continue
            tile = warp_tile(win.resize((ww, hh), Image.LANCZOS), 0, w['tilt'] * (1 - suck), w['tilt'] * 0.3 + suck * 40 * (1 if w['tilt'] > 0 else -1))
            tile.putalpha(tile.getchannel('A').point(lambda v: int(v * clamp(k))))
            put(layer, tile, x, y, shadow=0.22 * clamp(k) * (1 - suck), drop=U(12))
            if 0 < shown < len(ys) and suck == 0:
                cu = w['cur']; cy_ = y - hh / 2 + ys[shown - 1] * sc + U(10)
                cx_ = x - ww / 2 + (U(180) + U(140) * math.sin(t * 3 + w['cx'])) * sc
                layer.alpha_composite(cu, (int(cx_), int(cy_)))
        for o in A['toast']:
            if t < o['t0']: continue
            k = out_back(seg(t, o['t0'], o['t0'] + 0.4), 2.0); im = o['im']
            x, y = cam(o['cx'], o['cy'] + (1 - clamp(k)) * 30); sc = (0.7 + 0.3 * k) * (1 - 0.97 * suck) * push
            ww, hh = max(2, int(im.width * sc)), max(2, int(im.height * sc))
            if ww < 4: continue
            tile = im.resize((ww, hh), Image.LANCZOS).rotate(-suck * 60, expand=True, resample=Image.BICUBIC)
            tile.putalpha(tile.getchannel('A').point(lambda v: int(v * clamp(k))))
            put(layer, tile, x, y, shadow=0.16 * clamp(k) * (1 - suck), drop=U(8))
        # each headline lands on clean white: the chaos fades back while it reads
        fade = max(op_dim(t, 0.4, 1.9), op_dim(t, 4.9, 6.2), op_dim(t, 6.4, 7.5))
        if fade > 0: layer.putalpha(layer.getchannel('A').point(lambda v: int(v * (1 - 0.86 * fade))))
        cv_.alpha_composite(layer)
        headline(cv_, ['AI writes code fast.'], t, 0.5, 1.95, size=124, col=INK)
        headline(cv_, ['Nobody knows', 'what it built.'], t, 5.0, 6.25, size=124, col=INK)
        headline(cv_, [('Until it breaks.', RED)], t, 6.5, 7.55, size=124)
    img = to_np(cv_)
    b = smooth(seg(t, O_POINT - 0.12, O_POINT + 0.04))
    if b > 0: img = img * (1 - b)
    if O_SUCK + 0.45 <= t < O_LOGO + 0.5:                                  # the point flares gold, then gives way to the logo
        r = U(6) + U(700) * out_cubic(seg(t, O_POINT - 0.05, O_LOGO + 0.45)); a = 1 - seg(t, O_POINT, O_LOGO + 0.45)
        fl = np.zeros((RH, RW), np.float32); cv2.circle(fl, (RW // 2, RH // 2), int(r), 1.0, -1, cv2.LINE_AA)
        fl = cv2.GaussianBlur(fl, (0, 0), U(30))[..., None] * a * 0.4
        img = img * (1 - fl) + np.array(GOLD, np.float32) / 255 * fl
    if t >= O_LOGO: img = logo_title(img, t)
    return img


def op_dim(t, a, b): return smooth(seg(t, a, a + 0.35)) * (1 - smooth(seg(t, b - 0.3, b)))


LOGO = Image.open(os.path.join(HERE, 'assets', 'plovane_logo.png')).convert('RGBA')
LOGO_C, LOGO_W = (960, 470), 300                       # "Meet Plovane." logo (1080p units)
END_LOGO_C, END_LOGO_W = (960, 360), 230               # end-card logo


def logo_img(w):
    lw = max(2, int(U(w))); return LOGO.resize((lw, int(lw * LOGO.height / LOGO.width)), Image.LANCZOS)


def logo_title(img, t, recede=0.0):
    """'Meet Plovane.' on black. recede 0..1 pushes it away into the dark as the story begins."""
    cv_ = to_pil(img)
    k = out_back(seg(t, O_LOGO, O_LOGO + 0.8), 1.3); a = clamp(seg(t, O_LOGO, O_LOGO + 0.3)) * (1 - smooth(recede))
    if a > 0:
        lg = logo_img(LOGO_W * max(0.02, k) * (1 - 0.35 * out_cubic(recede)))
        lg = lg.rotate((1 - clamp(k)) * 22, expand=True, resample=Image.BICUBIC)
        lg.putalpha(lg.getchannel('A').point(lambda v: int(v * a)))
        put(cv_, lg, U(LOGO_C[0]), U(LOGO_C[1] - 20 * out_cubic(recede)))
    headline(cv_, ['Meet Plovane.'], t, O_LOGO - 0.1, 99, cy=700 - 20 * out_cubic(recede), size=96,
             col=tuple(int(c * (1 - smooth(recede))) for c in WHITE))
    return to_np(cv_)


# ====================================================================================================
# STORY timeline (seconds, global; every beat on a 0.5 s grid = 120 BPM)
# ====================================================================================================
from timeline import B, BEAT, VIEW_STEP, STROBE                        # the edit is cut to the music (see timeline.py)
DUR = B['fin']
FAST = [(B['recede'], B['build']), (B['build'], B['hold']), (B['dive1'], B['file']), (B['out'], B['logic']), (B['ovl'], B['views']),
        (B['dive2'], B['cfg']), (B['pull'], B['morph']), (B['back'], B['snap']), (B['globe'] - 2.5, B['globe']), (B['morph'], B['morph'] + 2.2)]

OVR = Cam(720, 440, 1.0)                                   # whole board (world = B0 css)
_inf = find('B0', 'Inference'); _mapi = find('B0', 'Model API'); _ft = sysbox('Fine-tune')
SYSC = Cam(_inf[0] + _inf[2] / 2 - 30, _inf[1] + 20, 1.45)  # the system map
FILEC = Cam(720, 470, 1.0)                                 # answer.py
_ans = find('F0', 'Answer a question')
STEPC = Cam(_ans[0] + _ans[2] / 2, _ans[1] + _ans[3] / 2 + 6, 1440 / (_ans[2] * 1.32))
STEPS = [b for b in boxes('F0') if b['x'] > _ans[0] and b['y'] > _ans[1] + 20 and b['w'] < _ans[2] * 0.6]
PANEL = (182, 200, 1076, 420)                               # the diagram's panel on the board (world css)
DIAG = Cam(720, 420, 1.26)                                 # the diagram, filling the frame: where the overlays show
_key = LV['C0']['extra']['key']; _kl = LV['C0']['extra']['keyline']; _risk = LV['C0']['extra']['risk']
CFGC = Cam(720, 440, 1.0)
KEYLINE = (_kl[0] - 10, _kl[1] - 6, _kl[2] + 20, _kl[3] + 12)
RISK = (_risk[0] - 14, _risk[1] - 16, _risk[2] + 28, _risk[3] + 50)


def sink(base, lay, dk):
    """Composite an overlay layer that fades into the dark with the footage (never transparent: it would ghost)."""
    if dk < 0.999:
        a_ = lay.getchannel('A'); lay = Image.eval(lay.convert('RGB'), lambda v: int(v * dk)).convert('RGBA'); lay.putalpha(a_)
        lay = lay.filter(ImageFilter.GaussianBlur(U(8) * (1 - dk)))
    base.alpha_composite(lay)


def glow_comp(base, lay, blur=14, n=1):
    g = lay.filter(ImageFilter.GaussianBlur(U(blur)))
    for _ in range(n): base.alpha_composite(g)
    base.alpha_composite(lay)


def path_px(cam, p, tf=None):
    pts = [cam.pt(x, y) for x, y in p['pts']]
    return [tf(x, y) for x, y in pts] if tf else pts


def chip(d, x, y, text, col, size=17, anchor='l'):
    """A small pill with a coloured dot: a status read straight off the board."""
    f = FT(U(size), 'SemiBold'); tw = d.textlength(text, font=f); h = U(size * 1.75); w = tw + U(size * 2.1)
    if anchor == 'c': x -= w / 2
    elif anchor == 'r': x -= w
    y -= h / 2
    d.rounded_rectangle((x, y, x + w, y + h), int(h / 2), fill=(14, 18, 28, 238), outline=col + (255,), width=max(1, int(U(1.6))))
    r = U(size * 0.28); cx = x + U(size * 0.85); d.ellipse((cx - r, y + h / 2 - r, cx + r, y + h / 2 + r), fill=col + (255,))
    d.text((x + U(size * 1.45), y + h / 2), text, font=f, fill=WHITE + (255,), anchor='lm')


PATH_STATUS = {('inference', 'model-api'): False}   # the one request that failed (the logic card's red signal)
TESTED = {'Eval harness': False, 'Fine-tune': True, 'Ingestion': True, 'Web app': True, 'Model registry': True, 'API gateway': True,
          'Inference': True, 'Retriever': True, 'Vector DB': True}
def label_for(p):
    for l in LABELS:
        if l['src'] == p['src'] and l['dst'] == p['dst']: return l
    return None


def view_layer(view, cam, k=1.0):
    """One overlay, drawn on the diagram itself from the project's real overlay data."""
    lay = Image.new('RGBA', (RW, RH), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    a = int(255 * k); W = max(2, int(U(3.2)))
    def outline(name, col, fill=0):
        x, y, w, h = cam.rect(sysbox(name)); pad = U(5)
        d.rounded_rectangle((x - pad, y - pad, x + w + pad, y + h + pad), int(U(12)), outline=col + (a,), width=W, fill=col + (int(fill * k),))
        return x, y, w, h
    if view == 'API':
        for p in MAIN_PATHS:
            ok = PATH_STATUS.get((p['src'], p['dst']), True); col = GREEN if ok else RED
            d.line(path_px(cam, p), fill=col + (a,), width=W, joint='curve')
        glow = lay.copy()
        for p in MAIN_PATHS:
            ok = PATH_STATUS.get((p['src'], p['dst']), True); l = label_for(p)
            if l is None: continue
            bx, by, bw, bh = cam.rect(l['box'])
        mx, my, mw, mh = outline('Model API', RED, 40)
        chip(d, mx + mw / 2, my + mh + U(22), '503 · request failed', RED, 15, 'c')
        out = Image.new('RGBA', (RW, RH), (0, 0, 0, 0)); out.alpha_composite(glow.filter(ImageFilter.GaussianBlur(U(10)))); out.alpha_composite(lay); return out
    if view == 'Testing':
        for nm, ok in TESTED.items():
            x, y, w, h = outline(nm, GREEN if ok else AMBER, 0 if ok else 40)
            chip(d, x + w - U(4), y + h + U(2), 'tested' if ok else 'no tests', GREEN if ok else AMBER, 14, 'r')
    if view == 'Developer':
        for nm, txt, up in [('Ingestion', 'reuses windowed · chunked', False), ('Inference', 'reuses backoff', True)]:
            x, y, w, h = outline(nm, LIGHT, 34)
            if up: chip(d, x + w + U(4), y - U(2), txt, LIGHT, 14, 'r')          # a badge on the corner, clear of the arrows
            else: chip(d, x + w / 2, y + h + U(20), txt, LIGHT, 14, 'c')
    if view == 'Security':
        for nm, txt, up in [('API gateway', 'POST /ask: no login check', True), ('Fine-tune', 'secret in the code', False)]:
            x, y, w, h = outline(nm, RED, 46)
            chip(d, x + w / 2, (y - U(20)) if up else (y + h + U(20)), txt, RED, 14, 'c')
    out = Image.new('RGBA', (RW, RH), (0, 0, 0, 0)); glow_comp(out, lay, 10); return out


def circuit_layer(cam, t, k, tf):
    """Current runs through the diagram: the traces light up and pulses travel from each part to the next."""
    lay = Image.new('RGBA', (RW, RH), (0, 0, 0, 0)); d = ImageDraw.Draw(lay); W = max(2, int(U(2.4)))
    for i, p in enumerate(MAIN_PATHS):
        px = path_px(cam, p, tf); d.line(px, fill=LIGHT + (int(110 * k),), width=W, joint='curve')
        pts = np.array(px, np.float32); sl = np.r_[0, np.cumsum(np.hypot(*np.diff(pts, axis=0).T))]; L = sl[-1]
        if L < 4: continue
        period = L + U(260); spd = U(560)
        for rep_ in range(2):
            pos = ((t - 0.13 * i) * spd + rep_ * period / 2) % period
            for j in range(14):                                       # a bright head with a fading tail
                q = pos - j * U(7)
                if q < 0 or q > L: continue
                x = np.interp(q, sl, pts[:, 0]); y = np.interp(q, sl, pts[:, 1]); r = U(5.5) * (1 - j / 16)
                col = (225, 240, 255) if j < 2 else LIGHT
                d.ellipse((x - r, y - r, x + r, y + r), fill=col + (int(255 * k * (1 - j / 14)),))
    out = Image.new('RGBA', (RW, RH), (0, 0, 0, 0)); glow_comp(out, lay, 9, 2); return out


def pop_panel(img, cam, k):
    """The diagram's panel lifts off the board toward the camera; the board behind sinks into shadow."""
    if k <= 0.002: return img, None
    x, y, w, h = cam.rect(PANEL); x0, y0, x1, y1 = int(max(0, x)), int(max(0, y)), int(min(RW, x + w)), int(min(RH, y + h))
    if x1 - x0 < 8 or y1 - y0 < 8: return img, None
    s = 1 + 0.07 * k; cx, cy = (x0 + x1) / 2, (y0 + y1) / 2 - U(16) * k
    crop = img[y0:y1, x0:x1]
    out = img * (1 - 0.6 * min(1, k))
    sh = np.zeros((RH, RW), np.float32)
    nw, nh = int((x1 - x0) * s), int((y1 - y0) * s); px, py = int(cx - nw / 2), int(cy - nh / 2)
    cv2.rectangle(sh, (px + int(U(10)), py + int(U(40) * k)), (px + nw, py + nh + int(U(40) * k)), 1.0, -1)
    sh = cv2.GaussianBlur(sh, (0, 0), U(40)); out = out * (1 - 0.7 * min(1, k) * sh[..., None])
    big = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_CUBIC)
    m = np.zeros((nh, nw), np.uint8); cv2.rectangle(m, (0, 0), (nw - 1, nh - 1), 255, -1)
    m = cv2.GaussianBlur(m.astype(np.float32) / 255, (0, 0), 1.2)[..., None]
    ax0, ay0 = max(0, px), max(0, py); ax1, ay1 = min(RW, px + nw), min(RH, py + nh)
    sub = big[ay0 - py:ay1 - py, ax0 - px:ax1 - px]; mm = m[ay0 - py:ay1 - py, ax0 - px:ax1 - px]
    out[ay0:ay1, ax0:ax1] = out[ay0:ay1, ax0:ax1] * (1 - mm) + sub * mm
    tf = lambda X, Y: (cx + (X - (x0 + x1) / 2) * s, cy + (Y - (y0 + y1) / 2) * s)
    return out, (tf, (px, py, px + nw, py + nh))


_LOGO = {}
def app_chrome(img, cam, k):
    """The whole app as a window: a frosted, translucent title bar with the Plovane logo, drawn in world space."""
    if k <= 0.003: return img
    S_ = RW / 1440; x0, y0, x1, y1 = 0, 0, RW, S_ * 46                 # pinned to the window's top edge
    X0, Y0, X1, Y1 = int(max(0, x0)), int(max(0, y0)), int(min(RW, x1)), int(min(RH, y1))
    if X1 - X0 < 8 or Y1 - Y0 < 4: return img
    out = img.copy(); reg = out[Y0:Y1, X0:X1]
    fro = cv2.GaussianBlur(reg, (0, 0), U(18)) * 0.55 + np.array([0.10, 0.11, 0.14], np.float32) * 0.45   # frosted glass
    out[Y0:Y1, X0:X1] = reg * (1 - k) + fro * k
    cv_ = to_pil(out); d = ImageDraw.Draw(cv_); s = S_; a = int(255 * k)
    d.line((X0, Y1 - 1, X1, Y1 - 1), fill=(255, 255, 255, int(40 * k)), width=max(1, int(s * 0.8)))
    d.line((X0, Y0, X1, Y0), fill=(255, 255, 255, int(28 * k)), width=max(1, int(s * 0.6)))
    cy = (y0 + y1) / 2
    for i, col in enumerate([(255, 95, 87), (254, 188, 46), (40, 200, 64)]):              # window buttons
        cx = x0 + s * (24 + 20 * i); r = s * 6
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col + (int(220 * k),))
    if 'img' not in _LOGO: _LOGO['img'] = Image.open(os.path.join(HERE, 'assets', 'plovane_logo.png')).convert('RGBA')
    lh = int(s * 26); lg = _LOGO['img'].resize((max(1, int(lh * 765 / 792)), lh), Image.LANCZOS)
    f = FT(s * 17, 'SemiBold'); tw = d.textlength('Plovane', font=f); gw = lg.width + s * 9 + tw
    lx = (x0 + x1) / 2 - gw / 2
    if k < 1: lg.putalpha(lg.getchannel('A').point(lambda v: int(v * k)))
    cv_.alpha_composite(lg, (int(lx), int(cy - lh / 2)))
    d.text((lx + lg.width + s * 9, cy), 'Plovane', font=f, fill=WHITE + (a,), anchor='lm')
    fr = FT(s * 12, 'Medium')
    d.text((x1 - s * 22, cy), 'northstar  ·  Main whiteboard', font=fr, fill=(170, 178, 192, int(220 * k)), anchor='rm')
    return to_np(cv_)


def dim_amount(t):
    """No more dimming: the footage stays on screen under the captions (kept so the callers stay simple)."""
    return 0.0
    d = 0.0
    for a, b in [(B['drew'], B['first_end']), (B['every'], B['push']), (B['words'], B['out']), (B['logic_h'], B['globe'] - 0.3),
                 (B['ovl_h'], B['dive2']), (B['regret'] - 0.3, B['pull'])]:
        d = max(d, smooth(seg(t, a, a + 0.6)) * (1 - smooth(seg(t, b - 0.5, b))))
    return d


def story_frame(t):
    """Footage layer (np) + overlay painters, for story time t."""
    ov = []; c3 = {}
    if t < B['build']:                                               # "Meet Plovane." recedes; darkness
        img = np.zeros((RH, RW, 3), np.float32); img = logo_title(img, O_END + 0.2, recede=seg(t, B['recede'], B['build']))
        return img, ov, c3
    if t < B['lift']:                                                # the board builds itself, holds, headlines
        bt = t - B['build'] - 0.4; p = inout_cubic(seg(t, B['build'] - 0.2, B['hold']))     # one even glide in (eased both ends)
        cam = mix_cam(Cam(720, 432, 1.02), Cam(SYSC.cx, SYSC.cy + 40, 1.12), inout_sine(seg(t, B['build'], B['dive1'])))
        img = render('board', cam, override=build_board(bt) if bt < 6 else None)
        fin = smooth(seg(t, B['build'], B['build'] + 0.8))
        c3 = dict(rx=lerp(34, 0, p), ry=lerp(-6, 2, smooth(seg(t, B['build'], B['lift']))), scale=lerp(0.62, 1, p),
                  rim_a=fin * (1 - smooth(seg(t, B['hold'] - 0.9, B['hold'] - 0.3))))   # the blue light stays on while it's the app window
        img = app_chrome(img, cam, 1 - smooth(seg(t, B['hold'] - 0.9, B['hold'] - 0.3)))   # the whole app, as a window
        img = img * fin
        kp = out_back(seg(t, B['hold'] - 0.6, B['hold'] + 0.2), 1.2) * (1 - inout_cubic(seg(t, B['first_end'] - 1.0, B['first_end'] - 0.15)))
        img, popd = pop_panel(img, cam, kp)
        if popd:
            dkp = 1 - 0.95 * dim_amount(t); tf, rr = popd
            def paint_c(cv_, tf=tf, rr=rr, kp=kp, dkp=dkp):
                lay = circuit_layer(cam, t, min(1, kp) * smooth(seg(t, B['hold'] - 0.3, B['hold'] + 0.3)), tf)
                dl = ImageDraw.Draw(lay)
                dl.rounded_rectangle(rr, int(U(20)), outline=LIGHT + (int(150 * min(1, kp)),), width=max(1, int(U(1.5))))
                sink(cv_, lay, dkp)
            ov.append(paint_c)
            c3['rx'] = c3['rx'] + 7 * min(1, kp); c3['ry'] = c3['ry'] - 5 * min(1, kp)
        ov.append(lambda cv_: caption(cv_, ['Atlas maps what your AI built.', ('Every part, and how it connects.', LIGHT)], t, B['drew'] + 0.3, B['first_end'] - 0.6))
        return img, ov, c3
    if t < B['dive1']:                                               # real blocks lift off the board
        u = t - B['lift']; cam0 = mix_cam(Cam(720, 432, 1.02), Cam(SYSC.cx, SYSC.cy + 40, 1.12), inout_sine(seg(t, B['build'], B['dive1'])))
        cam = cam0
        ks = []
        order = sorted(SYS, key=lambda b: (b['x'], b['y']))
        for i, b in enumerate(order):
            k = out_back(seg(u, 0.1 + 0.08 * i, 0.65 + 0.08 * i)) * (1 - inout_cubic(seg(u, 1.45 + 0.02 * i, 1.9 + 0.02 * i)))
            if b['name'].startswith('Inference'): k = max(k, out_quint(seg(u, 1.4, 1.9)))   # Inference stays up: it becomes the dive
            ks.append(k)
        others = [k for k, b in zip(ks, order) if not b['name'].startswith('Inference')]
        img = dof_blur(render('board', cam), max(others) if others else 0)   # the board is sharp again before the dive starts
        def paint(cv_):
            for i, b in enumerate(order):
                lift(cv_, 'board', (b['x'], b['y'], b['w'], b['h']), cam, ks[i], rx=12, ry=-8 + 4 * (i % 5), lift_px=34)
        ov.append(paint)
        return img, ov, dict(ry=lerp(2, 0, smooth(seg(t, B['lift'], B['dive1']))))
    if t < B['file']:                                                # dive: Inference opens into answer.py
        p = seg(t, B['dive1'], B['file'])
        cam0 = Cam(SYSC.cx, SYSC.cy + 40, 1.12)
        img, cam, a = dive('board', cam0, _inf, 'file', FILEC, p, track=True)
        if p < 0.25: ov.append(lambda cv_: lift(cv_, 'board', _inf, cam, 1 - smooth(p / 0.25), rx=12, ry=INF_RY, lift_px=34))
        return img, ov, c3
    if t < B['steps']:                                               # answer.py: hold, headline, push into the steps
        u = t - B['file']; pz = inout_quint(seg(t, B['push'], B['steps']))
        cam = mix_cam(Cam(FILEC.cx, FILEC.cy, FILEC.z * (1 + 0.03 * seg(t, B['file'], B['push']))), STEPC, pz)
        img = render('file', cam, rep=True)
        ov.append(lambda cv_: caption(cv_, ['Open any block.', ('Understand the code.', LIGHT)], t, B['every'] + 0.3, B['push'] + 0.4))
        return img, ov, c3
    if t < B['out']:                                                 # the step cards, flat and sharp: each lights up on the beat
        cam = Cam(STEPC.cx, STEPC.cy, STEPC.z * (1 + 0.03 * seg(t, B['steps'], B['out'])))
        img = render('file', cam, rep=True); dk = 1 - 0.95 * dim_amount(t)
        def paint(cv_):
            lay = Image.new('RGBA', cv_.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
            for i, b in enumerate(STEPS):
                st = B['steps'] + 0.05 + BEAT * i; ka = smooth(seg(t, st, st + 0.18))
                if ka <= 0: continue
                hot = 1 - 0.6 * smooth(seg(t, st + 0.3, st + 0.7))            # bright as it lights, then stays softly lit
                x, y, w, h = cam.rect((b['x'], b['y'], b['w'], b['h'])); pad = U(4)
                d.rounded_rectangle((x - pad, y - pad, x + w + pad, y + h + pad), int(U(20)), outline=LIGHT + (int(255 * ka * (0.55 + 0.45 * hot)),), width=max(2, int(U(3))))
                ImageDraw.Draw(lay).text((x + w - U(26), y + U(16)), str(i + 1), font=FD(U(26)), fill=LIGHT + (int(230 * ka),), anchor='ra')
            out = Image.new('RGBA', cv_.size, (0, 0, 0, 0)); glow_comp(out, lay, 12)
            fo = 1 - smooth(seg(t, B['out'] - 0.4, B['out']))
            if fo < 1: out.putalpha(out.getchannel('A').point(lambda v: int(v * fo)))
            sink(cv_, out, dk)
        ov.append(paint)
        ov.append(lambda cv_: caption(cv_, ['Every step,', ('in words you can read.', LIGHT)], t, B['words'] + 0.3, B['out'] - 0.1))
        return img, ov, c3
    if t < B['logic']:                                               # back out through the levels to the whole board
        p = seg(t, B['out'], B['logic'])                           # one continuous pull, steps -> whole board
        img, cam, a = dive('board', OVR, _inf, 'file', Cam(STEPC.cx, STEPC.cy, STEPC.z * 1.03), 1 - p, track=True)
        k = smooth(seg(p, 0.55, 1.0))                                # ease into the next shot's gentle tilt
        return img, ov, dict(rx=4 * k, ry=-3 * k)
    if t < B['globe']:                                               # Atlas writes the logic: a signal, from a ready-made template
        u = t - B['logic']; sl = seg(t, B['logic'], B['globe'] - 2.5); bl = math.sin(math.pi * sl) ** 2   # drifts in, then settles back
        cam = Cam(OVR.cx + 10 * bl, OVR.cy, OVR.z * (1 + 0.03 * bl))                    # exactly where the Earth shot starts
        img = render('board', cam); dk = 1 - 0.95 * dim_amount(t)
        def paint(base):
            cv_ = Image.new('RGBA', base.size, (0, 0, 0, 0)) if dk < 0.999 else base
            x, y, w, h = cam.rect(_mapi)
            d = ImageDraw.Draw(cv_)
            for i, b in enumerate(SYS):                              # reused views: a soft blue outline passes over them
                if b['name'].startswith('Model API'): continue
                ka = math.sin(math.pi * seg(t, B['ready'] + 0.2 + 0.08 * i, B['ready'] + 1.1 + 0.08 * i))
                if ka > 0:
                    bx, by, bw, bh = cam.rect((b['x'], b['y'], b['w'], b['h']))
                    d.rounded_rectangle((bx - U(4), by - U(4), bx + bw + U(4), by + bh + U(4)), int(U(10)), outline=LIGHT + (int(220 * ka),), width=int(U(2)))
            if u > 1.5:                                              # the signal: Model API fails -> it turns red
                pulse = 0.65 + 0.35 * math.sin((u - 1.5) * 8) if u < 2.5 else 1.0
                lay = Image.new('RGBA', (RW, RH), (0, 0, 0, 0)); dl = ImageDraw.Draw(lay)
                dl.rounded_rectangle((x - U(5), y - U(5), x + w + U(5), y + h + U(5)), int(U(12)), outline=RED + (int(255 * pulse),), width=int(U(3)), fill=RED + (int(60 * pulse),))
                cv_.alpha_composite(lay.filter(ImageFilter.GaussianBlur(U(16)))); cv_.alpha_composite(lay)
            k = out_quint(seg(u, 0.3, 1.1))
            if k > 0:
                cw, chh = U(560), U(210)
                def draw(dd, im):
                    caps(dd, (U(34), U(26)), 'ready-made template', 15, LIGHT + (255,))
                    code = [[('if ', (150, 190, 255)), ('model_api', WHITE), ('.', WHITE), ('failed', (120, 200, 255)), (':', WHITE)],
                            [('    show(', WHITE), ('RED', RED), (')', WHITE)]]
                    total = sum(len(tk) for line in code for tk, _ in line); n = int(total * seg(u, 0.7, 1.6)); yy = U(74)
                    for line in code:
                        xx = U(34)
                        for tk, cc in line:
                            part = tk[:max(0, n)]; n -= len(tk)
                            if part: dd.text((xx, yy), part, font=MONO(U(34)), fill=cc + (255,))
                            xx += dd.textlength(tk, font=MONO(U(34)))
                        yy += U(56)
                cxx = min(x + w + U(40) + cw / 2, RW - U(70) - cw / 2); cyy = y + h + U(30) + chh / 2 - U(30) * (1 - k)
                glass(cv_, cw, chh, U(26), draw, cxx, cyy, alpha=k, reflect=0.0, glow=0.4)
            if cv_ is not base:                                      # the card and the red signal sink with the footage
                a_ = cv_.getchannel('A'); lay = Image.eval(cv_.convert('RGB'), lambda v: int(v * dk)).convert('RGBA'); lay.putalpha(a_)
                base.alpha_composite(lay.filter(ImageFilter.GaussianBlur(U(10) * (1 - dk))))
        ov.append(paint)
        ov.append(lambda cv_: caption(cv_, ['It writes the logic, too.'], t, B['logic'] + 1.0, B['ready'] - 0.05))
        ov.append(lambda cv_: caption(cv_, ['Ready-made by default.', ('New only when needed.', LIGHT)], t, B['ready'] + 0.2, B['globe'] - 2.6))
        st = 1 - inout_sine(sl)                                      # the tilt eases out to flat: no jump into the Earth shot
        return img, ov, dict(rx=4 * st, ry=-3 * st)
    return None


_ord = sorted(SYS, key=lambda b: (b['x'], b['y']))
INF_RY = next(-8 + 4 * (i % 5) for i, b in enumerate(_ord) if b['name'].startswith('Inference'))


# ---- globe / Plovane library ----
CITIES = [(37.8, -122.4), (40.7, -74.0), (51.5, -0.1), (48.9, 2.35), (52.5, 13.4), (-23.5, -46.6), (6.5, 3.4),
          (40.4, -3.7), (19.4, -99.1), (43.7, -79.4), (59.3, 18.1), (-34.6, -58.4), (30.0, 31.2), (55.8, 37.6), (28.6, 77.2), (35.7, 139.7)]


def globe_frame(t):
    """The board backs away into a floating panel over the Earth; pieces of open-source code stream up into it."""
    u = t - B['globe'] + 2.5
    pz = 1 - inout_cubic(seg(t, B['globe'] - 2.5, B['globe']))         # 1 board fills the frame, 0 small panel
    pz = max(pz, inout_cubic(seg(t, B['back'], B['snap'])))
    board = render('board', OVR)
    sc = lerp(0.34, 1.0, pz); ty = lerp(-300, 0, pz); rx = lerp(22, 0, pz)
    GX = lerp(250, 0, pz); panel, pts = persp(board, rx=rx, ry=lerp(-8, 0, pz), scale=sc, ty=ty, tx=GX)
    gin = out_quint(seg(t, B['globe'] - 2.0, B['globe'] + 0.5)) * (1 - inout_quint(seg(t, B['back'] - 0.3, B['snap'] - 0.3)))
    R = int(U(560)); LON0 = -40 + 6 * u; LAT0 = 26
    cv_ = Image.new('RGBA', (RW, RH), (0, 0, 0, 255))
    gx = RW / 2 + U(GX); gyc = lerp(RH + U(720), RH + U(170), gin)
    if gin > 0.01:
        S2 = 2 * (R + int(R * 0.22)); ix, iy = math.floor(gx - S2 / 2), math.floor(gyc - S2 / 2)
        g = render_globe(R, LON0, LAT0, u, fx=(gx - S2 / 2) - ix, fy=(gyc - S2 / 2) - iy)   # sub-pixel placement: no stepping
        cv_.alpha_composite(g, (ix, iy))
    mask = Image.new('L', (RW, RH), 0); ImageDraw.Draw(mask).polygon([tuple(p) for p in pts], fill=255)
    cv_.paste(to_pil(panel), (0, 0), mask)
    if pz < 0.99: cv_ = to_pil(cool_rim(to_np(cv_), pts, 1 - pz))
    hub = ((pts[2][0] + pts[3][0]) / 2, (pts[2][1] + pts[3][1]) / 2 + U(60))
    fly = seg(t, B['globe'], B['back'] - 0.3)
    if gin > 0.3 and 0 < fly < 1:
        SH = 16; ends = []
        ln = np.zeros((RH, RW, 4), np.uint8); ln[..., :3] = LIGHT            # colour pre-filled so AA edges do not darken
        def P(q): return (int(round(q[0] * SH)), int(round(q[1] * SH)))
        for i, (la, lo) in enumerate(CITIES):
            p = project(la, lo, R, LON0, LAT0)
            if not p: continue
            gw = 2 * (R + int(R * 0.22)); p = (p[0] + gx - gw / 2, p[1] + gyc - gw / 2)
            if p[1] > RH + U(40): continue
            mx, my = (p[0] + hub[0]) / 2, min(p[1], hub[1]) - U(110) - U(40) * (i % 3)
            arc = np.array([((1 - s) ** 2 * p[0] + 2 * (1 - s) * s * mx + s * s * hub[0], (1 - s) ** 2 * p[1] + 2 * (1 - s) * s * my + s * s * hub[1]) for s in np.linspace(0, 1, 160)])
            cv2.polylines(ln, [np.round(arc * SH).astype(np.int32)], False, LIGHT + (int(110 * gin),), max(1, int(U(1.6))), cv2.LINE_AA, 4)
            ends.append((p, arc, i))
        lines = Image.fromarray(ln, 'RGBA'); cv_.alpha_composite(lines.filter(ImageFilter.GaussianBlur(U(3)))); cv_.alpha_composite(lines)
        pn = np.zeros((RH, RW, 4), np.uint8); pn[..., :3] = (210, 230, 255)
        for p, arc, i in ends:
            cv2.circle(pn, P(p), int(U(5) * SH), LIGHT + (int(255 * gin),), -1, cv2.LINE_AA, 4)
            for j in range(2):                                       # light riding the arcs, moving continuously
                ph = (fly * 1.6 + i * 0.137 + j * 0.5) % 1; fi = ph * (len(arc) - 1); k0 = int(fi); k1 = min(k0 + 1, len(arc) - 1)
                q = arc[k0] * (1 - (fi - k0)) + arc[k1] * (fi - k0)
                sz = U(4.5) * (0.5 + 0.5 * math.sin(math.pi * ph))
                cv2.circle(pn, P(q), max(1, int(sz * SH)), (225, 238, 255, int(255 * gin)), -1, cv2.LINE_AA, 4)
        pl = Image.fromarray(pn, 'RGBA')
        cv_.alpha_composite(pl.filter(ImageFilter.GaussianBlur(U(5)))); cv_.alpha_composite(pl.filter(ImageFilter.GaussianBlur(U(5)))); cv_.alpha_composite(pl)
        by_x = sorted(ends, key=lambda e: e[0][0]); d = ImageDraw.Draw(cv_)
        if by_x:
            la = int(255 * seg(fly, 0.08, 0.22) * gin)
            for name, e, tt in [('Hugging Face', by_x[-1], 0.30), ('GitHub', by_x[0], 0.30), ('Open-source libraries', by_x[len(by_x) // 2], 0.14)]:
                q = e[1][int((len(e[1]) - 1) * tt)]; f = FT(U(20), 'SemiBold'); tw = text_width(name.upper(), f, 0.16)
                x0 = q[0] + U(22) if name != 'GitHub' else q[0] - U(22) - tw
                x0 = clamp(x0, U(60), RW - U(60) - tw)
                d.ellipse((q[0] - U(3), q[1] - U(3), q[0] + U(3), q[1] + U(3)), fill=WHITE + (la,))
                caps(d, (x0, q[1] - U(12)), name, 20, (215, 228, 255, la), 0.16)
        def draw(dd, im): caps(dd, (0, 0), '', 1, (0, 0, 0, 0)); tw = text_width('PLOVANE LIBRARY', FT(U(22), 'SemiBold'), 0.18); caps(dd, ((im.width - tw) / 2, U(28)), 'Plovane library', 22, WHITE + (255,), 0.18)
        glass(cv_, U(330), U(84), U(24), draw, hub[0], hub[1] + U(30), alpha=gin, glow=0.6, frost=False)
    img = to_np(cv_)
    ovs = [lambda c: headline(c, ['It finds what', ('already exists.', LIGHT)], t, B['globe_h'] + 0.2, B['back'] - 0.3, cy=400, size=64, stagger=0.2, x=110)]
    return img, ovs, {}


# Reuse, minimal: verified blocks of code from around the world meet at the Plovane server and click together into a
# template; your agent passes over it and fills in the gaps. Code is drawn as plain lines, not text.
AGENT = (232, 190, 104)                                                  # your agent: warm gold
PIECES = [('Bengaluru, India', (300, 250), [0, 1, 1, 2, 1], [3]),     # (origin, start (1080p), indents per line, gap lines)
          ('São Paulo, Brazil', (1640, 300), [0, 1, 1], [1]),
          ('Berlin, Germany', (420, 860), [0, 1, 2, 1], [2, 3])]
_prng = np.random.default_rng(7)
PIECE_W = [[0.35 + 0.5 * _prng.random() for _ in p[2]] for p in PIECES]
LINE_H, PAD, BW = 30, 26, 420
def piece_h(j): return PAD * 2 + LINE_H * len(PIECES[j][2]) - (LINE_H - 12)


def draw_piece(d, x, y, j, a, s=1.0, done=None, flash=0.0):
    """One block of code as lines. done(line_y) -> 0..1: how far the agent has customised the line."""
    w, h = U(BW) * s, U(piece_h(j)) * s
    d.rounded_rectangle((x, y, x + w, y + h), int(U(16) * s), fill=(16, 22, 38, int(235 * a)),
                        outline=tuple(int(lerp(c, 255, flash)) for c in (96, 128, 190)) + (int(255 * a),), width=max(1, int(U(1.6))))
    for li, ind in enumerate(PIECES[j][2]):
        ly = y + U(PAD) * s + li * U(LINE_H) * s; lx = x + U(PAD + 26 * ind) * s; lw = (U(BW - 2 * PAD) * s - (lx - x - U(PAD) * s)) * PIECE_W[j][li]
        k = done(ly) if done else 0.0
        if li in PIECES[j][3]:                                           # a gap the agent fills for this project
            if k <= 0:
                for xx in np.arange(lx, lx + lw, U(14) * s):              # dashed outline
                    d.rounded_rectangle((xx, ly, min(xx + U(8) * s, lx + lw), ly + U(12) * s), int(U(3)), fill=(110, 150, 230, int(200 * a)))
            else:
                d.rounded_rectangle((lx, ly, lx + lw * min(1, k * 1.3), ly + U(12) * s), int(U(6) * s), fill=AGENT + (int(255 * a),))
        else:
            col = tuple(int(lerp(c0, c1, k)) for c0, c1 in zip((92, 102, 124), (210, 218, 236)))
            d.rounded_rectangle((lx, ly, lx + lw, ly + U(12) * s), int(U(6) * s), fill=col + (int(255 * a),))
    return h


def draw_spark(d, cx, cy, r, a):
    """Your agent: a small gold spark."""
    for i in range(8):
        ang = i * math.pi / 4 + 0.2; rr = r * (1.0 if i % 2 == 0 else 0.72)
        d.line((cx + math.cos(ang) * r * 0.18, cy + math.sin(ang) * r * 0.18, cx + math.cos(ang) * rr, cy + math.sin(ang) * rr),
               fill=AGENT + (int(255 * a),), width=max(2, int(r * 0.22)))
    d.ellipse((cx - r * 0.2, cy - r * 0.2, cx + r * 0.2, cy + r * 0.2), fill=AGENT + (int(255 * a),))


LANDS = [53.66, 54.06, 54.45]          # each block clicks in on a hit (film time)


def snap_frame(t):
    u = t - B['snap']
    base = render('board', Cam(OVR.cx, OVR.cy, OVR.z * (1 + 0.04 * seg(t, B['snap'], B['ovl']))))
    dk0 = smooth(seg(u, 0, 0.6)) * (1 - smooth(seg(t, B['ovl'] - 0.8, B['ovl'] - 0.05)))
    img = cv2.GaussianBlur(base, (0, 0), U(1) + U(16) * dk0) * (1 - 0.85 * dk0) if dk0 > 0.01 else base
    out_k = 1 - smooth(seg(t, B['ovl'] - 0.7, B['ovl'] - 0.15))
    tok = B['snap'] + 4.35                                             # "Only 200 tokens." (on the hit at 56.86)
    def paint(cv_):
        if out_k <= 0: return
        lay = Image.new('RGBA', (RW, RH), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        sx, sy = U(960), U(470)                                        # the Plovane server
        tot = sum(U(piece_h(j)) for j in range(3)); top = U(560) - tot / 2      # where the template stacks
        ys = [top + sum(U(piece_h(i)) for i in range(j)) for j in range(3)]
        sa = smooth(seg(u, 0.1, 0.5)) * (1 - smooth(seg(t, LANDS[-1] + 0.1, LANDS[-1] + 0.5)))
        if sa > 0:                                                      # the server: a quiet node with a pulse
            f = FT(U(17), 'SemiBold'); lbl = 'PLOVANE SERVER'; tw = text_width(lbl, f, 0.18)
            for k in range(2):
                ph = ((u * 0.9 + k * 0.5) % 1.0); r = U(30) + U(90) * ph
                d.ellipse((sx - r, sy - r, sx + r, sy + r), outline=LIGHT + (int(120 * sa * (1 - ph)),), width=max(1, int(U(1.5))))
            d.ellipse((sx - U(9), sy - U(9), sx + U(9), sy + U(9)), fill=LIGHT + (int(255 * sa),))
            tracked(d, (sx - tw / 2, sy + U(40)), lbl, f, (200, 215, 240, int(255 * sa)), 0.18)
        cl = 1.0                                                        # the agent's pass, top to bottom
        cy0 = top - U(60); cy1 = top + tot + U(30); cp = inout_cubic(seg(u, 2.45, 3.75))
        clx = lerp(U(1500), sx + U(BW / 2) + U(70), out_cubic(seg(u, 2.0, 2.6))); cly = lerp(cy0, cy1, cp)
        done = (lambda ly: smooth((cly - ly) / U(40))) if u > 2.45 else None
        for j, (orig, (px, py), _, _) in enumerate(PIECES):
            ul = LANDS[j] - B['snap']; fa = smooth(seg(u, 0.15 + 0.12 * j, 0.6 + 0.12 * j))
            q = inout_cubic(seg(u, ul - 0.6, ul))
            x = lerp(U(px) - U(BW) / 2, sx - U(BW) / 2, q); y = lerp(U(py) - U(piece_h(j)) / 2, ys[j], q)
            y += U(10) * math.sin(u * 1.6 + j * 2) * (1 - q)                  # drifting in thin air
            if q < 1:                                                   # a faint trail to the server
                d.line((x + U(BW) / 2, y + U(piece_h(j)) / 2, sx, sy), fill=LIGHT + (int(60 * fa * (1 - q)),), width=max(1, int(U(1.2))))
            flash = math.exp(-max(0, u - ul) * 9) if u >= ul else 0.0
            draw_piece(d, x, y, j, fa, done=done, flash=flash)
            ta = fa * (1 - smooth(seg(u, ul - 0.5, ul - 0.2)))
            if ta > 0:                                                  # where it came from
                d.ellipse((x + U(4), y - U(30), x + U(14), y - U(20)), fill=LIGHT + (int(255 * ta),))
                caps(d, (x + U(22), y - U(36)), orig, 15, (190, 205, 235, int(255 * ta)), 0.14)
        la = smooth(seg(u, 0.3, 0.8)) * (1 - smooth(seg(t, LANDS[-1] + 0.2, LANDS[-1] + 0.7)))
        if la > 0:                                                      # where the blocks come from
            f = FT(U(24), 'SemiBold'); lbl = 'FROM THE PLOVANE LIBRARY'; tw = text_width(lbl, f, 0.2)
            tracked(d, (U(960) - tw / 2, U(150)), lbl, f, (200, 215, 240, int(255 * la)), 0.2)
            d.line((U(960) - U(40), U(190), U(960) + U(40), U(190)), fill=LIGHT + (int(200 * la),), width=max(1, int(U(2))))
        for j in (1, 2):                                                # the seams, once clicked together
            if u >= LANDS[j] - B['snap']:
                yy = ys[j]; d.line((sx - U(BW) / 2 + U(14), yy, sx + U(BW) / 2 - U(14), yy), fill=(70, 96, 150, 255), width=max(1, int(U(1))))
        ca = smooth(seg(u, 2.0, 2.4)) * (1 - smooth(seg(u, 3.9, 4.3)))
        if ca > 0:                                                      # the agent hovers over the template
            gl = Image.new('RGBA', (RW, RH), (0, 0, 0, 0)); dg = ImageDraw.Draw(gl)
            if u > 2.45: dg.rectangle((sx - U(BW) / 2 - U(20), cly - U(2), sx + U(BW) / 2 + U(20), cly + U(2)), fill=AGENT + (int(170 * ca * (1 - cp ** 4)),))
            dg.ellipse((clx - U(46), cly - U(46), clx + U(46), cly + U(46)), fill=(20, 16, 14, int(230 * ca)), outline=AGENT + (int(200 * ca),), width=max(1, int(U(1.5))))
            draw_spark(dg, clx, cly, U(26), ca)
            ft = FT(U(20), 'SemiBold'); dg.text((clx + U(62), cly), 'Your agent', font=ft, fill=WHITE + (int(255 * ca),), anchor='lm')
            lay.alpha_composite(gl.filter(ImageFilter.GaussianBlur(U(12)))); lay.alpha_composite(gl)
        dk = 1.0                                                        # the template stays in view under the caption
        out = Image.new('RGBA', (RW, RH), (0, 0, 0, 0)); glow_comp(out, lay, 10)
        if out_k < 1: out.putalpha(out.getchannel('A').point(lambda v: int(v * out_k)))
        sink(cv_, out, dk)
        caption(cv_, ['Only 200 tokens.', ('Your agent only fills the gaps.', LIGHT)], t, tok - 0.3, B['ovl'] - 0.3)
    return img, [paint], {}


VIEWS = [('API', 'API view', GREEN), ('Testing', 'Testing view', GREEN), ('Developer', 'Developer view', LIGHT), ('Security', 'Security view', RED)]
VSTART = [B['views'] + VIEW_STEP * i for i in range(4)]              # a view every half bar, on the music


def diag_cam(t):
    q = inout_quint(seg(t, B['ovl'], B['views']))
    if t < B['views']: return mix_cam(Cam(OVR.cx, OVR.cy, OVR.z * 1.04), DIAG, q)
    return Cam(DIAG.cx, DIAG.cy, DIAG.z * (1 + 0.04 * seg(t, B['views'], B['dive2'])))


def ovl_frame(t):
    """One board, every point of view: the same diagram, each overlay painted on it in turn (scan-line wipes)."""
    cam = diag_cam(t); img = render('board', cam)
    cur, prev, wipe, vi = None, None, 1.0, -1
    for i, st in enumerate(VSTART):
        if t >= st: prev, cur, wipe, vi = cur, VIEWS[i][0], out_quint(seg(t, st, st + 0.35)), i
    sx = int(lerp(-U(80), RW + U(80), wipe)) if wipe < 1 else RW + 1
    if vi >= 0:
        sh = 0.32 * min(1, seg(t, VSTART[0], VSTART[0] + 0.3)) * (1 - smooth(seg(t, B['dive2'] - 0.6, B['dive2'])))   # steps back so the marks read
        img = img * (1 - sh)
    dk = 1 - 0.95 * dim_amount(t)
    def paint(cv_):
        lay = Image.new('RGBA', (RW, RH), (0, 0, 0, 0))
        if cur:
            L = view_layer(cur, cam)
            if sx <= RW: L = L.crop((0, 0, max(0, sx), RH)); tmp = Image.new('RGBA', (RW, RH), (0, 0, 0, 0)); tmp.paste(L, (0, 0)); L = tmp
            lay.alpha_composite(L)
        if prev and sx <= RW:
            P = view_layer(prev, cam).crop((max(0, sx), 0, RW, RH)); lay.alpha_composite(P, (max(0, sx), 0))
        if 0 <= sx <= RW:
            ln = Image.new('RGBA', (RW, RH), (0, 0, 0, 0)); ImageDraw.Draw(ln).rectangle((sx - U(2), 0, sx + U(2), RH), fill=LIGHT + (255,))
            lay.alpha_composite(ln.filter(ImageFilter.GaussianBlur(U(24)))); lay.alpha_composite(ln.filter(ImageFilter.GaussianBlur(U(6)))); lay.alpha_composite(ln)
        if vi >= 0:
            st = VSTART[vi]; end = VSTART[vi + 1] if vi + 1 < 4 else B['dive2']
            a = out_quint(seg(t, st, st + 0.25)) * (1 - seg(t, end - 0.15, end))
            if a > 0:
                name, col = VIEWS[vi][1], VIEWS[vi][2]; f = FD(U(46)); tw = text_width(name, f)
                def draw_c(dd, im): dd.ellipse((U(30), U(34), U(50), U(54)), fill=col + (255,)); tracked(dd, (U(68), U(14)), name, f, WHITE + (255,))
                yc = U(110) - U(16) * (1 - a); ImageDraw.Draw(lay).rounded_rectangle((RW / 2 - (tw + U(100)) / 2, yc - U(44), RW / 2 + (tw + U(100)) / 2, yc + U(44)), int(U(44)), fill=(10, 13, 22, int(235 * a)))
                glass(lay, tw + U(100), U(88), U(44), draw_c, RW / 2, yc, alpha=a, glow=0.5, frost=False)
        sink(cv_, lay, dk)
        caption(cv_, ['One board.', ('Every point of view.', LIGHT)], t, B['ovl_h'] + 0.3, B['dive2'] - 0.05)
    so = math.sin(math.pi * seg(t, B['ovl'], B['dive2']))           # a gentle turn that starts and ends flat (no step at the cuts)
    return img, [paint], dict(rx=3 * so, ry=-3 * so)


def sec_frame(t):
    """Dive into Fine-tune, flagged in the security view, and on into config.py: line 4 holds a live key; it strobes red."""
    if t < B['cfg']:
        p = seg(t, B['dive2'], B['cfg'])
        img, cam, a = dive('fine', diag_cam(B['dive2']), _ft, 'config', CFGC, p)
        k = 1 - smooth(seg(p, 0.0, 0.3))
        if k <= 0: return img, [], {}
        def paint(cv_): sink(cv_, view_layer('Security', cam).crop((0, 0, RW, RH)), k)
        return img, [paint], {}
    u = t - B['cfg']; cam = Cam(CFGC.cx + 20 * seg(t, B['cfg'], B['pull']), CFGC.cy, CFGC.z * (1 + 0.06 * seg(t, B['cfg'], B['pull'])))
    img = render('config', cam)
    fl = t - B['flash']
    strobe = STROBE                                                       # three flashes on the beat, then on
    lit = fl >= 0; ka = smooth(seg(fl, 0.0, 0.45)) * (1 - smooth(seg(t, B['pull'] - 0.4, B['pull'])))                     # the key line lights red, once, smoothly
    k = out_back(seg(fl, 0.9, 1.5)) * (1 - inout(seg(t, B['pull'] - 0.4, B['pull'])))
    img = dof_blur(img, k * 0.7 * (1 - dim_amount(t)))
    dk = 1 - 0.95 * dim_amount(t)
    def paint(cv_):
        if dk < 0.999:                                               # the headline gets a clean dark stage: draw the
            base = cv_; cv_ = Image.new('RGBA', base.size, (0, 0, 0, 0))   # red line and the lifted card dimmed with the footage
        if lit:
            x, y, w, h = cam.rect(KEYLINE)
            lay = Image.new('RGBA', (RW, RH), (0, 0, 0, 0)); dl = ImageDraw.Draw(lay)
            dl.rounded_rectangle((x, y, x + w, y + h), int(U(12)), outline=RED + (int(255 * ka),), width=int(U(3)), fill=RED + (int(30 * ka),))
            cv_.alpha_composite(lay.filter(ImageFilter.GaussianBlur(U(18)))); cv_.alpha_composite(lay)
        lift(cv_, 'config', RISK, cam, k, rx=8, ry=-14, lift_px=0, grow=0.5, dx=-560, dy=-60)
        if dk < 0.999:
            a_ = cv_.getchannel('A'); lay = Image.eval(cv_.convert('RGB'), lambda v: int(v * dk)).convert('RGBA'); lay.putalpha(a_)
            base.alpha_composite(lay.filter(ImageFilter.GaussianBlur(U(10) * (1 - dk)))); cv_ = base
        caption(cv_, ['It stops what', ('you’d regret.', (255, 96, 104))], t, B['regret'] + 0.2, B['pull'] - 0.05)
    return img, [paint], dict(ry=-2.5 * math.sin(math.pi * seg(t, B['cfg'], B['pull'])))


def pull_frame(t):
    """All the way out: config.py closes back into Fine-tune, the board backs away into a floating panel."""
    p = seg(t, B['pull'], B['morph'])
    if p < 0.5:
        img, cam, a = dive('fine', Cam(OVR.cx, OVR.cy, OVR.z * 1.04), _ft, 'config', Cam(CFGC.cx + 20, CFGC.cy, CFGC.z * 1.06), 1 - p / 0.5)
        return img, [], {}
    r = inout_quint((p - 0.5) / 0.5)
    return render('board', Cam(OVR.cx, OVR.cy, OVR.z * 1.04)), [], dict(scale=lerp(1, 0.6, r), rx=lerp(0, 12, r), ry=lerp(0, -8, r), rim_a=r)


# ---- the board flows into the gold Plovane logo ----
_morph = {}
def morph_data():
    if _morph: return _morph
    img, ov, c = pull_frame(B['morph']); start = finish(img, **c)
    rng = np.random.default_rng(11); N = 9000
    lum = start.mean(-1); ys, xs = np.nonzero(lum > 0.20)
    pick = rng.choice(len(xs), N, replace=len(xs) < N); sx, sy = xs[pick].astype(np.float32), ys[pick].astype(np.float32)
    lg = logo_img(END_LOGO_W); la = np.asarray(lg)[..., 3]
    ty, tx = np.nonzero(la > 160); tp = rng.choice(len(tx), N, replace=True)
    ex = tx[tp] + U(END_LOGO_C[0]) - lg.width / 2; ey = ty[tp] + U(END_LOGO_C[1]) - lg.height / 2
    o1, o2 = np.argsort(sx + 0.3 * sy), np.argsort(ex + 0.3 * ey); ex2, ey2 = np.empty(N), np.empty(N); ex2[o1] = ex[o2]; ey2[o1] = ey[o2]
    delay = (sx / RW) * 0.32 + rng.random(N) * 0.06
    swirl = U(60 + 50 * rng.random(N)) * np.where(sy < RH / 2, 1, -1)
    _morph.update(start=start, sx=sx, sy=sy, ex=ex2.astype(np.float32), ey=ey2.astype(np.float32), delay=delay.astype(np.float32),
                  swirl=swirl.astype(np.float32), dens=N / max(1, (la > 160).sum() / 4), lg=lg)
    return _morph


def morph_frame(t):
    """The floating board swirls down like liquid into a point of light; the light warms to gold and the logo
    resolves out of it, from soft focus to sharp."""
    M = morph_data(); m = seg(t, B['morph'], B['logo'] + 0.4)
    start = M['start']; hw, hh = RW // 2, RH // 2
    if 'small' not in M:
        lum = start.mean(-1); ys, xs = np.nonzero(lum > 0.05)
        M['pc'] = (float(xs.mean()), float(ys.mean())) if len(xs) else (RW / 2, RH / 2)
        M['small'] = cv2.resize(start, (hw, hh), interpolation=cv2.INTER_AREA)
    lc = (U(END_LOGO_C[0]), U(END_LOGO_C[1])); pc = M['pc']
    e = inout_cubic(seg(m, 0.0, 0.42))                                   # the swirl-down: quicker, and no sparkle
    out = np.zeros((RH, RW, 3), np.float32)
    if e < 0.999:
        s_ = lerp(1.0, 0.015, e ** 0.8); cx, cy = lerp(pc[0], lc[0], e), lerp(pc[1], lc[1], e)
        yy, xx = np.mgrid[0:hh, 0:hw].astype(np.float32); X = xx * 2 - cx; Y = yy * 2 - cy
        r = np.hypot(X, Y); th = np.arctan2(Y, X)
        tw = 2.2 * e * np.exp(-r / (U(420) * max(s_, 0.05)))
        rs = r / s_; ts = th - tw
        mx = ((pc[0] + rs * np.cos(ts)) / 2).astype(np.float32); my = ((pc[1] + rs * np.sin(ts)) / 2).astype(np.float32)
        src = M['small'] if e < 0.05 else cv2.GaussianBlur(M['small'], (0, 0), 0.5 + 6 * e)
        w = cv2.remap(src, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        out = cv2.resize(w, (RW, RH)) * (1 - smooth(seg(m, 0.30, 0.42)))   # it simply fades as it shrinks away
    la = out_cubic(seg(m, 0.38, 0.50))                                   # the logo: crisp, quick, a small settle
    if la > 0:
        sc = lerp(1.06, 1.0, out_cubic(seg(m, 0.38, 0.55))); lg = logo_img(END_LOGO_W * sc).copy()
        lg.putalpha(lg.getchannel('A').point(lambda v: int(v * la)))
        cv_ = to_pil(np.clip(out, 0, 1))
        cv_.alpha_composite(lg, (int(lc[0] - lg.width / 2), int(lc[1] - lg.height / 2)))
        out = to_np(cv_)
    return np.clip(out, 0, 1)


CLICK_AT = 2.75                     # seconds after B['end']: the cursor clicks "Join the waitlist"
CUR_END = (1080, 818)               # where it clicks (1080p units), just right of the button's centre
_CUR = [(0, 0), (0, 17.5), (4.2, 13.6), (7.0, 20.2), (9.6, 19.1), (6.9, 12.7), (12.6, 12.7)]
def draw_cursor(cv_, x, y, sc=1.0):
    """A plain arrow pointer: white, thin dark outline, soft shadow."""
    k = U(2.3) * sc; pts = [(x + px * k, y + py * k) for px, py in _CUR]
    sh = Image.new('RGBA', (RW, RH), (0, 0, 0, 0)); ImageDraw.Draw(sh).polygon([(px + U(3), py + U(6)) for px, py in pts], fill=(0, 0, 0, 150))
    cv_.alpha_composite(sh.filter(ImageFilter.GaussianBlur(U(5))))
    d = ImageDraw.Draw(cv_); d.polygon(pts, fill=(250, 250, 252, 255)); d.line(pts + [pts[0]], fill=(20, 20, 24, 255), width=max(1, int(U(1.6))), joint='curve')


def end_frame(t):
    u = t - B['logo']; cv_ = Image.new('RGBA', (RW, RH), (0, 0, 0, 255))
    lg = logo_img(END_LOGO_W * (1 + 0.03 * out_cubic(seg(u, 0, 6)))); put(cv_, lg, U(END_LOGO_C[0]), U(END_LOGO_C[1]))
    headline(cv_, ['Plovane'], t, B['logo'] + BEAT - 0.12, 999, cy=545, size=132)   # on the next beat after the logo hit
    headline(cv_, [('Know what your AI built.', (150, 156, 172))], t, B['end'] + 0.2, 999, cy=650, size=46, weight='Medium')
    k = out_quint(seg(t, B['end'] + 1.0, B['end'] + 1.8))
    tc = B['end'] + CLICK_AT                                             # the cursor clicks the button
    press = math.sin(math.pi * seg(t, tc - 0.04, tc + 0.16)); done = smooth(seg(t, tc, tc + 0.3))
    if k > 0:
        bs = 1 - 0.05 * press
        def draw_b(dd, im):
            f = FD(U(40 * bs)); tw = text_width('Join the waitlist', f); tracked(dd, ((im.width - tw) / 2, U(22 * bs)), 'Join the waitlist', f, WHITE + (255,))
        fill = tuple(int(lerp(c0, c1, done)) for c0, c1 in zip((36, 92, 230), (64, 126, 255)))
        glass(cv_, U(440) * bs, U(96) * bs, U(48) * bs, draw_b, RW / 2, U(800) + U(20) * (1 - k), alpha=k, glow=0.7 + 0.6 * press + 0.2 * done, frost=False, fill=fill)
        rp = seg(t, tc, tc + 0.55)                                       # a ripple from the click point
        if 0 < rp < 1:
            lay = Image.new('RGBA', (RW, RH), (0, 0, 0, 0)); r = U(30) + U(260) * out_cubic(rp)
            ImageDraw.Draw(lay).ellipse((U(CUR_END[0]) - r, U(CUR_END[1]) - r, U(CUR_END[0]) + r, U(CUR_END[1]) + r), outline=(200, 220, 255, int(200 * (1 - rp))), width=max(1, int(U(3))))
            mk = Image.new('L', (RW, RH), 0); bw, bh = U(440) * bs, U(96) * bs; by = U(800) + U(20) * (1 - k)
            ImageDraw.Draw(mk).rounded_rectangle((RW / 2 - bw / 2, by - bh / 2, RW / 2 + bw / 2, by + bh / 2), int(bh / 2), fill=255)
            ImageDraw.Draw(lay).ellipse((U(CUR_END[0]) - r, U(CUR_END[1]) - r, U(CUR_END[0]) + r, U(CUR_END[1]) + r), fill=(255, 255, 255, int(60 * (1 - rp))))
            lay.putalpha(Image.fromarray(np.minimum(np.asarray(lay.getchannel('A')), np.asarray(mk))))
            cv_.alpha_composite(lay.filter(ImageFilter.GaussianBlur(U(2))))
    cm = inout_cubic(seg(t, tc - 0.95, tc - 0.12))                       # the cursor glides in from the lower right
    if t > tc - 0.95:
        x = lerp(U(1500), U(CUR_END[0]), cm); y = lerp(U(1060), U(CUR_END[1]), cm) + U(4) * math.sin(math.pi * cm)
        draw_cursor(cv_, x, y, 1 - 0.12 * press)
    a = out_quint(seg(t, B['end'] + 1.8, B['end'] + 2.6))
    if a > 0:
        d = ImageDraw.Draw(cv_); tw = text_width('WITH ATLAS', FT(U(18), 'SemiBold'), 0.22)
        caps(d, ((RW - tw) / 2, U(890)), 'with Atlas', 18, (150, 185, 255, int(255 * a)), 0.22)
    return to_np(cv_)


# ====================================================================================================
_NOW = [0.0]
def core(t):
    _NOW[0] = t
    if t < O_END: return opener_frame(t)
    r = story_frame(t) if t < B['globe'] - 2.5 else None
    if r is None:
        if t < B['snap']: r = globe_frame(t)
        elif t < B['ovl']: r = snap_frame(t)
        elif t < B['dive2']: r = ovl_frame(t)
        elif t < B['pull']: r = sec_frame(t)
        elif t < B['morph']: r = pull_frame(t)
        elif t < B['logo'] + 0.4: return morph_frame(t)
        else: return end_frame(t)
    img, ov, c3 = r
    d = dim_amount(t)
    if d > 0: img = img * (1 - 0.88 * d)
    if ov:
        cv_ = to_pil(img)
        for fn in ov: fn(cv_)
        img = to_np(cv_)
    return finish(img, **c3) if c3 else img


def frame_at(t, idx=0):
    n = 1
    for a, b in FAST:
        if a - 0.05 <= t < b + 0.05 and not os.environ.get('PREVIEW'): n = 9; break
    if n == 1: img = core(t)
    else:
        img = None
        for i in range(n):                                           # 180-degree shutter
            s = core(t + (i / (n - 1) - 0.5) * 0.36 / FPS)              # a 130-degree shutter: smooth, never smeared
            img = s if img is None else img + s
        img = img / n
    if t >= O_POINT: img = img * vignette()
    out = cv2.resize(img, (1920, 1080), interpolation=cv2.INTER_AREA) if SS != 1 else img
    rng = np.random.default_rng(idx + 1)
    grain = rng.normal(0, 0.010, (1080, 1920, 1)).astype(np.float32)
    out = out + grain * (0.6 + 0.4 * (1 - out.mean(-1, keepdims=True)))
    return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)


def render_i(i): return frame_at(i / FPS, i).tobytes()


if __name__ == '__main__':
    os.makedirs(os.path.join(HERE, 'render'), exist_ok=True)
    if os.environ.get('STILLS'):
        for s in os.environ['STILLS'].split(','):
            Image.fromarray(frame_at(float(s), int(float(s) * FPS))).save(os.path.join(HERE, 'render', f'film_{float(s):05.2f}.png')); print('still', s, flush=True)
        sys.exit()
    out = sys.argv[1]; n = int(round(DUR * FPS)); i0 = int(os.environ.get('START', '0'))
    ff = subprocess.Popen(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '1920x1080', '-r', str(FPS), '-i', '-',
                           '-c:v', 'libx264', '-crf', '20' if os.environ.get('PREVIEW') else '14', '-preset', 'veryfast' if os.environ.get('PREVIEW') else 'slow', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', out], stdin=subprocess.PIPE)
    with Pool(int(os.environ.get('PROCS', '3'))) as pool:
        for i, b in enumerate(pool.imap(render_i, range(i0, n), chunksize=6)):
            ff.stdin.write(b)
            if i % 150 == 0: print(f'{i}/{n}', flush=True)
    ff.stdin.close(); ff.wait(); print('wrote', out)
