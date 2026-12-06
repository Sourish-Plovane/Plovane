"""High-end edge treatment for dark screens on white: a thin blue -> cyan -> violet border, a faint white top bevel,
and a soft coloured glow outside the edge."""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

STOPS = [(0.0, (88, 132, 255)), (0.5, (110, 214, 255)), (1.0, (172, 118, 255))]   # blue, cyan, violet
GLOW = (120, 150, 255)


def gradient(w, h):
    """Diagonal 3-stop gradient (top-left blue, middle cyan, bottom-right violet)."""
    x = np.linspace(0, 1, w)[None, :]; y = np.linspace(0, 1, h)[:, None]; t = np.clip(0.65 * x + 0.35 * y, 0, 1)
    out = np.zeros((h, w, 3), np.float32)
    for (t0, c0), (t1, c1) in zip(STOPS, STOPS[1:]):
        m = (t >= t0) & (t <= t1); k = ((t - t0) / (t1 - t0))[..., None]
        out = np.where(m[..., None], np.array(c0) * (1 - k) + np.array(c1) * k, out)
    return Image.fromarray(out.astype(np.uint8))


def add_rim(im, radius, width=3):
    """Paint the gradient border and a top bevel onto a rounded RGBA layer (in place-safe copy)."""
    im = im.copy(); w, h = im.size
    ring = Image.new('L', (w, h), 0); ImageDraw.Draw(ring).rounded_rectangle((0, 0, w - 1, h - 1), radius, outline=255, width=width)
    g = gradient(w, h).convert('RGBA'); g.putalpha(ring); im.alpha_composite(g)
    bevel = Image.new('L', (w, h), 0); ImageDraw.Draw(bevel).rounded_rectangle((width, width, w - 1 - width, h - 1 - width), max(radius - width, 1), outline=110, width=1)
    top = Image.new('L', (w, h), 0); ImageDraw.Draw(top).rectangle((0, 0, w, int(h * 0.35)), fill=255)
    top = top.filter(ImageFilter.GaussianBlur(h * 0.08))
    from PIL import ImageChops
    wl = Image.new('RGBA', (w, h), (255, 255, 255, 255)); wl.putalpha(ImageChops.multiply(bevel, top)); im.alpha_composite(wl)
    return im


def glow_of(alpha, blur=22, strength=0.55):
    """Soft glow mask (L) from a layer's alpha, padded by 2*blur on every side."""
    pad = blur * 2; g = Image.new('L', (alpha.width + pad * 2, alpha.height + pad * 2), 0); g.paste(alpha, (pad, pad))
    return g.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * strength)), pad
