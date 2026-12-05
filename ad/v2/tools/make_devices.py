"""Wraps the example-project captures in realistic frames: a browser window (outb_*.png), a laptop (lap_*.png, RGBA)
and a phone (dev_*.png, RGBA: rim, side buttons, camera pill, status bar, home bar, glass reflection)."""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
A = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets')
F = lambda s, w='SemiBold': ImageFont.truetype(f'/usr/share/fonts/opentype/inter/Inter-{w}.otf', s)
WEB = {'pay': 'nebula-pay.app/overview', 'support': 'help.northstar-demo.io', 'store': 'fernandco-plants.shop/calathea',
       'reviews': 'insights.example.app/reviews', 'trip': 'wander-trips.travel', 'music': 'echo-player.fm/playlist/neon-hours',
       'recipe': 'saffron-kitchen.co/recipes/pepper-bowl', 'analytics': 'pulse-metrics.dev/overview'}
DARK = {'music', 'analytics'}
PHONES = {'habit': False, 'fit': True, 'weather': True}          # name -> light status-bar text?


def browser(name):
    page = Image.open(os.path.join(A, f'out_{name}.png')).convert('RGB'); W = page.width; ch = 92
    dark = name in DARK; bg = (32, 33, 38) if dark else (238, 239, 243); pill = (48, 50, 57) if dark else (255, 255, 255)
    txt = (210, 212, 220) if dark else (70, 74, 86); sub = (120, 124, 136) if dark else (150, 154, 166)
    out = Image.new('RGB', (W, page.height + ch), bg); d = ImageDraw.Draw(out)
    for i, c in enumerate([(255, 95, 87), (254, 188, 46), (40, 200, 64)]):
        d.ellipse((36 + i * 40, ch / 2 - 12, 60 + i * 40, ch / 2 + 12), fill=c)
    for i, a in enumerate(['‹', '›']):
        d.text((190 + i * 44, ch / 2 - 2), a, font=F(52, 'Regular'), fill=sub, anchor='mm')
    x0, x1 = 300, W - 300; d.rounded_rectangle((x0, 18, x1, ch - 18), 28, fill=pill)
    d.rounded_rectangle((x0 + 30, ch / 2 - 4, x0 + 48, ch / 2 + 12), 3, fill=sub); d.arc((x0 + 32, ch / 2 - 18, x0 + 46, ch / 2 + 2), 180, 360, fill=sub, width=3)
    d.text((x0 + 66, ch / 2), WEB[name], font=F(28, 'Medium'), fill=txt, anchor='lm')
    d.line((0, ch - 1, W, ch - 1), fill=(20, 20, 24) if dark else (222, 224, 230), width=2)
    out.paste(page, (0, ch)); out.save(os.path.join(A, f'outb_{name}.png')); return out


def laptop(name, br):
    scr = br.crop((0, 0, br.width, int(br.width / 1.6))); sw, sh = scr.size; bz, bb = 56, 74; lw, lh = sw + 2 * bz, sh + bz + bb
    base_h = 64; ext = 120; W, H = lw + 2 * ext, lh + base_h
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((ext, 0, ext + lw, lh + 30), 52, fill=(22, 23, 27, 255))
    d.rounded_rectangle((ext + 3, 3, ext + lw - 3, lh + 27), 50, outline=(70, 72, 80, 255), width=3)
    d.ellipse((W / 2 - 7, bz / 2 - 7, W / 2 + 7, bz / 2 + 7), fill=(45, 47, 55, 255))
    m = Image.new('L', scr.size, 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, sw - 1, sh - 1), 14, fill=255)
    im.paste(scr, (ext + bz, bz), m)
    g = np.linspace(0, 1, base_h)[:, None]; col = (1 - g) * np.array([226, 228, 233]) + g * np.array([172, 175, 184])
    base = Image.fromarray(np.repeat(col[:, None, :], W, 1).astype(np.uint8).reshape(base_h, W, 3)).convert('RGBA')
    bm = Image.new('L', (W, base_h), 0); ImageDraw.Draw(bm).rounded_rectangle((0, -40, W - 1, base_h - 1), 40, fill=255)
    im.paste(base, (0, lh), bm); d = ImageDraw.Draw(im)
    d.rounded_rectangle((W / 2 - 230, lh, W / 2 + 230, lh + 18), 12, fill=(160, 163, 172, 255))
    d.line((0, lh + 1, W, lh + 1), fill=(245, 246, 248, 255), width=3)
    im.save(os.path.join(A, f'lap_{name}.png'))


def status_bar(d, x0, y0, sw, light):
    c = (255, 255, 255, 255) if light else (12, 12, 16, 255)
    d.text((x0 + 130, y0 + 66), '9:41', font=F(38, 'SemiBold'), fill=c, anchor='mm')
    bx = x0 + sw - 220
    for i in range(4):                                                # signal bars
        h = 10 + i * 6; d.rounded_rectangle((bx + i * 14, y0 + 78 - h, bx + i * 14 + 9, y0 + 78), 2, fill=c)
    wx, wy = bx + 86, y0 + 80                                         # wifi
    for r in (30, 20, 10):
        d.pieslice((wx - r, wy - r, wx + r, wy + r), 225, 315, fill=c); d.pieslice((wx - r + 6, wy - r + 6, wx + r - 6, wy + r - 6), 225, 315, fill=(0, 0, 0, 0))
    d.ellipse((wx - 4, wy - 8, wx + 4, wy), fill=c)
    tx = bx + 128; d.rounded_rectangle((tx, y0 + 52, tx + 54, y0 + 80), 8, outline=c, width=3)
    d.rounded_rectangle((tx + 5, y0 + 57, tx + 40, y0 + 75), 4, fill=c); d.rounded_rectangle((tx + 57, y0 + 61, tx + 61, y0 + 71), 2, fill=c)


def phone(name, light):
    scr = Image.open(os.path.join(A, f'out_{name}.png')).convert('RGBA'); sw, sh = scr.size
    rim, bez, side = 14, 26, 10; W, H = sw + 2 * (rim + bez) + 2 * side, sh + 2 * (rim + bez)
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im); R = 150
    for (x, y0, y1) in [(side - 8, 330, 400), (side - 8, 450, 590), (side - 8, 620, 760), (W - side - 2, 500, 700)]:   # buttons
        d.rounded_rectangle((x, y0, x + 10, y1), 5, fill=(120, 122, 130, 255))
    d.rounded_rectangle((side, 0, W - side - 1, H - 1), R, fill=(150, 152, 160, 255))            # metal rim
    d.rounded_rectangle((side + 4, 4, W - side - 5, H - 5), R - 4, fill=(60, 62, 68, 255))
    d.rounded_rectangle((side + rim - 4, rim - 4, W - side - rim + 3, H - rim + 3), R - 12, fill=(196, 198, 204, 255))
    d.rounded_rectangle((side + rim, rim, W - side - rim - 1, H - rim - 1), R - 14, fill=(8, 8, 10, 255))   # black glass bezel
    m = Image.new('L', scr.size, 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, sw - 1, sh - 1), R - 40, fill=255)
    sx, sy = side + rim + bez, rim + bez; im.paste(scr, (sx, sy), m); d = ImageDraw.Draw(im)
    d.rounded_rectangle((sx + sw / 2 - 125, sy + 30, sx + sw / 2 + 125, sy + 102), 36, fill=(0, 0, 0, 255))     # camera pill
    d.ellipse((sx + sw / 2 + 62, sy + 52, sx + sw / 2 + 90, sy + 80), fill=(20, 24, 38, 255))
    status_bar(d, sx, sy, sw, light)
    hc = (255, 255, 255, 230) if light else (12, 12, 16, 230); d.rounded_rectangle((sx + sw / 2 - 140, sy + sh - 34, sx + sw / 2 + 140, sy + sh - 24), 5, fill=hc)
    gl = Image.new('L', scr.size, 0); gd = ImageDraw.Draw(gl)                                     # a soft glass reflection
    gd.polygon([(0, 0), (sw * 0.62, 0), (0, sh * 0.5)], fill=20); gl = gl.filter(ImageFilter.GaussianBlur(40))
    gl = Image.fromarray((np.asarray(gl).astype(np.float32) * (np.asarray(m) / 255)).astype(np.uint8))
    im.paste(Image.new('RGBA', scr.size, (255, 255, 255, 255)), (sx, sy), gl)
    im.save(os.path.join(A, f'dev_{name}.png'))


for n in WEB:
    b = browser(n)
    if n in ('pay', 'store', 'trip', 'analytics'): laptop(n, b)
for n, l in PHONES.items(): phone(n, l)
print('ok')

# a laptop frame with a see-through screen, sized for a 2880x1800 app capture (the app is drawn into the hole)
_dummy = Image.new('RGB', (2880, 1800), (0, 0, 0))
_b = Image.new('RGB', (2880, 1800 + 92)); _b.paste(_dummy, (0, 0)); laptop('frame_tmp', _b) if False else None
def laptop_frame():
    scr = Image.new('RGB', (2880, 1800)); sw, sh = scr.size; bz, bb = 56, 74; lw, lh = sw + 2 * bz, sh + bz + bb; base_h = 64; ext = 120
    W, H = lw + 2 * ext, lh + base_h; im = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((ext, 0, ext + lw, lh + 30), 52, fill=(22, 23, 27, 255)); d.rounded_rectangle((ext + 3, 3, ext + lw - 3, lh + 27), 50, outline=(70, 72, 80, 255), width=3)
    d.ellipse((W / 2 - 7, bz / 2 - 7, W / 2 + 7, bz / 2 + 7), fill=(45, 47, 55, 255))
    g = np.linspace(0, 1, base_h)[:, None]; col = (1 - g) * np.array([226, 228, 233]) + g * np.array([172, 175, 184])
    base = Image.fromarray(np.repeat(col[:, None, :], W, 1).astype(np.uint8).reshape(base_h, W, 3)).convert('RGBA')
    bm = Image.new('L', (W, base_h), 0); ImageDraw.Draw(bm).rounded_rectangle((0, -40, W - 1, base_h - 1), 40, fill=255)
    im.paste(base, (0, lh), bm); d = ImageDraw.Draw(im)
    d.rounded_rectangle((W / 2 - 230, lh, W / 2 + 230, lh + 18), 12, fill=(160, 163, 172, 255)); d.line((0, lh + 1, W, lh + 1), fill=(245, 246, 248, 255), width=3)
    a = np.asarray(im).copy(); a[bz + 6:bz + sh - 6, ext + bz + 6:ext + bz + sw - 6, 3] = 0
    Image.fromarray(a).save(os.path.join(A, 'lap_frame.png')); print('frame', W, H, 'screen at', ext + bz, bz)
laptop_frame()
