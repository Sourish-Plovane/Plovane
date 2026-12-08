"""Pillow's ImageDraw on an RGBA layer *replaces* pixels: a half-transparent row drawn over a card punches a grey hole in
it while it fades in. This makes every see-through shape blend over what is already there. Opaque shapes are drawn as
before. Import once, before anything draws (film3 does)."""
from PIL import Image, ImageDraw
_Draw = ImageDraw.Draw

def _alpha_ok(c):
    return c is None or isinstance(c, (int, str)) or len(c) < 4 or c[3] >= 255

def _nums(xy):
    out = []
    def walk(v):
        if isinstance(v, (int, float)): out.append(float(v))
        else:
            for q in v: walk(q)
    walk(xy); return out[0::2], out[1::2]

class BlendDraw:
    def __init__(s, im):
        s.im = im; s.d = _Draw(im); s.sc = None
    def __getattr__(s, n): return getattr(s.d, n)
    def _go(s, name, box, args, kw):
        if _alpha_ok(kw.get('fill')) and _alpha_ok(kw.get('outline')):
            return getattr(s.d, name)(*args, **kw)
        if s.sc is None: s.sc = Image.new('RGBA', s.im.size, (0, 0, 0, 0)); s.sd = _Draw(s.sc)
        getattr(s.sd, name)(*args, **kw)
        W, H = s.im.size; x0, y0, x1, y1 = [int(v) for v in (max(0, box[0]), max(0, box[1]), min(W, box[2] + 1), min(H, box[3] + 1))]
        if x1 > x0 and y1 > y0:
            s.im.alpha_composite(s.sc, dest=(x0, y0), source=(x0, y0, x1, y1)); s.sc.paste((0, 0, 0, 0), (x0, y0, x1, y1))
    def _shape(s, name, xy, *args, **kw):
        xs, ys = _nums(xy); p = (kw.get('width') or 1) + 3
        return s._go(name, (min(xs) - p, min(ys) - p, max(xs) + p, max(ys) + p), (xy,) + args, kw)
    def rectangle(s, xy, *a, **k): return s._shape('rectangle', xy, *a, **k)
    def rounded_rectangle(s, xy, *a, **k): return s._shape('rounded_rectangle', xy, *a, **k)
    def ellipse(s, xy, *a, **k): return s._shape('ellipse', xy, *a, **k)
    def polygon(s, xy, *a, **k): return s._shape('polygon', xy, *a, **k)
    def line(s, xy, *a, **k): return s._shape('line', xy, *a, **k)
    def arc(s, xy, *a, **k): return s._shape('arc', xy, *a, **k)
    def pieslice(s, xy, *a, **k): return s._shape('pieslice', xy, *a, **k)
    def chord(s, xy, *a, **k): return s._shape('chord', xy, *a, **k)
    def text(s, xy, text, fill=None, font=None, anchor=None, *a, **k):
        kw = dict(k, fill=fill, font=font, anchor=anchor)
        if _alpha_ok(fill): return s.d.text(xy, text, *a, **kw)
        bb = s.d.textbbox(xy, text, font=font, anchor=anchor, **{q: v for q, v in k.items() if q in ('spacing', 'align', 'direction', 'features', 'language', 'stroke_width', 'embedded_color', 'font_size')})
        sw = k.get('stroke_width', 0) + 3
        return s._go('text', (bb[0] - sw, bb[1] - sw, bb[2] + sw, bb[3] + sw), (xy, text) + a, kw)

def Draw(im, mode=None):
    return BlendDraw(im) if im.mode == 'RGBA' and mode is None else _Draw(im, mode)
ImageDraw.Draw = Draw
