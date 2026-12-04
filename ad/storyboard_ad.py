"""Storyboard for the Plovane Atlas ad. Opener panels are stills rendered by opener.py; demo panels are real frames
from the Atlas recording (take 1) laid out the way the scene will look: floating screen + the part that pops out.
usage: python storyboard_ad.py <opener_stills_dir> <take_dir> <logo.png> <mascot.png> <out_dir>
"""
import glob, math, os, sys
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
if __name__ == '__main__':
    OPS, TAKE, LOGO, MASCOT, OUT = sys.argv[1:6]; os.makedirs(OUT, exist_ok=True)
else:   # imported by render_demo.py: same assets, defaults
    OPS = os.environ.get('OPS', '/tmp/claude-0/-home-user-Plovane/ac62ef69-d19a-5965-abb4-f3ef96998170/scratchpad/sb')
    TAKE = os.environ.get('TAKE', '/tmp/claude-0/atlas/take1')
    LOGO = os.path.join(HERE, 'assets/plovane_logo.png'); MASCOT = os.path.join(HERE, 'assets/atlas_bot/atlas_bot.png')
W, H = 1920, 1080
INK, GREY, BLUE = (17, 17, 20), (110, 112, 120), (70, 130, 245)
F = lambda s, w='SemiBold': ImageFont.truetype(f'/usr/share/fonts/opentype/inter/Inter-{w}.otf', s)


def rounded(im, r):
    m = Image.new('L', im.size, 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, im.width - 1, im.height - 1), r, fill=255)
    out = im.convert('RGBA'); out.putalpha(m); return out


def shadow(canvas, rgba, xy, blur=30, alpha=0.28, off=18):
    a = rgba.getchannel('A').point(lambda v: int(v * alpha))
    sh = Image.new('RGBA', (rgba.width + blur * 4, rgba.height + blur * 4), (0, 0, 0, 0))
    sh.paste(Image.new('RGBA', rgba.size, (0, 0, 0, 255)), (blur * 2, blur * 2), a)
    sh = sh.filter(ImageFilter.GaussianBlur(blur)); canvas.alpha_composite(sh, (xy[0] - blur * 2, xy[1] - blur * 2 + off))


def glow(canvas, rgba, xy, blur=24, strength=0.55):
    """Soft blue glow just outside a dark layer's edge."""
    g, pad = glow_of(rgba.getchannel('A'), blur, strength)
    layer = Image.new('RGBA', g.size, GLOW + (255,)); layer.putalpha(g); canvas.alpha_composite(layer, (xy[0] - pad, xy[1] - pad))


def tilt(rgba, deg):
    """Turn a flat layer slightly around its vertical axis (the floating-screen look)."""
    w, h = rgba.size; t = math.radians(deg); f = 2200.0; pts = []
    for x, y in [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]:
        z = x * math.sin(t); xx = x * math.cos(t); k = f / (f + z); pts.append((w / 2 + xx * k, h / 2 + y * k))
    M = cv2.getPerspectiveTransform(np.float32([(0, 0), (w, 0), (w, h), (0, h)]), np.float32(pts))
    arr = cv2.warpPerspective(np.asarray(rgba), M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    return Image.fromarray(arr), M


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stage import stage_bg
from rim import add_rim, glow_of, GLOW
from globe import render_globe, project


def stage(t=0.0):
    """Dark premium stage for the Plovane part: near-black, a faint deep-blue light from above, violet low right."""
    x = np.linspace(-1, 1, W)[None, :]; y = np.linspace(-1, 1, H)[:, None]
    base = np.array([9, 10, 15], np.float32)
    a1 = np.exp(-((x * 0.9) ** 2 + ((y + 0.9) * 1.3) ** 2) / 0.5)[..., None] * 0.55
    a2 = np.exp(-(((x - 0.85) * 1.2) ** 2 + ((y - 0.8) * 1.4) ** 2) / 0.35)[..., None] * 0.35
    img = base + a1 * np.array([30, 52, 120]) + a2 * np.array([70, 40, 120])
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert('RGBA')


def sparkle(d, x, y, r, col=(255, 255, 255, 255)):
    k = r * 0.22
    d.polygon([(x, y - r), (x + k, y - k), (x + r, y), (x + k, y + k), (x, y + r), (x - k, y + k), (x - r, y), (x - k, y - k)], fill=col)


def magic(cv_, q):
    """Atlas's magic: a light sweep across the screen and sparkles drifting off it."""
    sweep = Image.new('L', (W, H), 0); ds = ImageDraw.Draw(sweep)
    ds.polygon([(700, 250), (860, 250), (560, 1000), (400, 1000)], fill=150); sweep = sweep.filter(ImageFilter.GaussianBlur(40))
    cv_.alpha_composite(Image.composite(Image.new('RGBA', (W, H), (190, 215, 255, 255)), Image.new('RGBA', (W, H), (0, 0, 0, 0)), sweep))
    glow = Image.new('RGBA', (W, H), (0, 0, 0, 0)); dg = ImageDraw.Draw(glow)
    for x, y, r in [(1380, 230, 34), (1300, 330, 18), (1560, 300, 24), (1450, 820, 28), (1620, 700, 16), (300, 230, 20), (1180, 200, 14)]:
        sparkle(dg, x, y, r * 1.8, (150, 170, 255, 160))
    cv_.alpha_composite(glow.filter(ImageFilter.GaussianBlur(10)))
    d = ImageDraw.Draw(cv_)
    for x, y, r in [(1380, 230, 34), (1300, 330, 18), (1560, 300, 24), (1450, 820, 28), (1620, 700, 16), (300, 230, 20), (1180, 200, 14)]:
        sparkle(d, x, y, r)


def puzzle_piece(label, src='', w=330, h=120):
    """A jigsaw piece (knob on top and right) in Atlas blue-violet with a white label."""
    m = Image.new('L', (w + 60, h + 60), 0); dm = ImageDraw.Draw(m)
    dm.rounded_rectangle((10, 40, 10 + w, 40 + h), 18, fill=255)
    dm.ellipse((10 + w / 2 - 26, 40 - 34, 10 + w / 2 + 26, 40 + 18), fill=255)          # top knob
    dm.ellipse((10 + w - 18, 40 + h / 2 - 26, 10 + w + 34, 40 + h / 2 + 26), fill=255)  # right knob
    g = Image.linear_gradient('L').rotate(90).resize(m.size)
    col = Image.composite(Image.new('RGB', m.size, (150, 92, 245)), Image.new('RGB', m.size, (84, 118, 255)), g).convert('RGBA'); col.putalpha(m)
    d = ImageDraw.Draw(col); d.text((34, 40 + 22), label, font=F(30, 'Bold'), fill=(255, 255, 255))
    d.text((34, 40 + 66), ('✓ verified · ' + src) if src else '✓ verified library code', font=F(21, 'Medium'), fill=(225, 230, 255))
    return col


def recommend(cv_, q):
    """Three recommended pieces fly in and snap into the code; a counter shows the tokens the app reports saved."""
    for (lab, x, y, rot) in [('windowed', 1290, 260, -8), ('chunked', 1450, 470, 6), ('backoff', 1260, 690, -4)]:
        p = puzzle_piece(lab).rotate(rot, expand=True, resample=Image.BICUBIC)
        shadow(cv_, p, (x, y), 24, 0.25, 16); cv_.alpha_composite(p, (x, y))
    d = ImageDraw.Draw(cv_)
    for (x0, y0, x1, y1) in [(1290, 330, 1000, 470), (1450, 540, 1100, 600), (1260, 760, 1000, 720)]:
        for i in range(0, 100, 14):   # motion trail toward the code
            t = i / 100; d.ellipse((x0 + (x1 - x0) * t - 4, y0 + (y1 - y0) * t - 4, x0 + (x1 - x0) * t + 4, y0 + (y1 - y0) * t + 4), fill=(110, 120, 250, 170))
    card = rounded(Image.new('RGB', (470, 170), (255, 255, 255)), 28); dc = ImageDraw.Draw(card)
    dc.text((34, 22), '2,097', font=F(76, 'Bold'), fill=INK); dc.text((268, 52), 'tokens saved', font=F(28, 'SemiBold'), fill=GREY)
    dc.text((36, 118), '3 verified pieces reused · 244 lines not written', font=F(20, 'Medium'), fill=BLUE)
    shadow(cv_, card, (1360, 880), 30, 0.3, 20); cv_.alpha_composite(card, (1360, 880))


def frame_at(shot, frac):
    fs = sorted(glob.glob(os.path.join(TAKE, shot, 'f*.jpg'))); return Image.open(fs[int((len(fs) - 1) * frac)]).convert('RGB')


def demo_look(shot, frac, crop, caption, pop_at=(1450, 520), pop_w=720, tilt_deg=12, extra=None):
    """White stage, the real recording on a tilted floating screen, the cropped part lifted out toward the camera."""
    src = frame_at(shot, frac) if isinstance(shot, str) else shot; cv_ = stage()
    SW = 1240; s = SW / src.width; scr = src.resize((SW, int(src.height * s)), Image.LANCZOS)
    scr_r, M = tilt(add_rim(rounded(scr, 22), 22, 5), tilt_deg); sx, sy = 120, 250
    shadow(cv_, scr_r, (sx, sy)); glow(cv_, scr_r, (sx, sy), 30, 0.85); cv_.alpha_composite(scr_r, (sx, sy))
    # where the crop sits on the screen (through the tilt) -> outline + connector to the pop-out
    x0, y0, x1, y1 = [v * s for v in crop]
    q = cv2.perspectiveTransform(np.float32([[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]), M)[0] + (sx, sy)
    d = ImageDraw.Draw(cv_)
    if pop_w:
        d.line([tuple(p) for p in q] + [tuple(q[0])], fill=(110, 214, 255, 255), width=5)
        part = src.crop(crop); pw = pop_w; ph = int(part.height * pw / part.width)
        if ph > 520: ph = 520; pw = int(part.width * ph / part.height)
        pop = add_rim(rounded(part.resize((pw, ph), Image.LANCZOS), 18), 18, 3)
        px, py = int(pop_at[0] - pw / 2), int(pop_at[1] - ph / 2)
        d.line([tuple(q[1]), (px, py + ph / 2)], fill=(110, 214, 255, 200), width=4)
        shadow(cv_, pop, (px, py), 36, 0.35, 26); glow(cv_, pop, (px, py), 24, 0.9); cv_.alpha_composite(pop, (px, py))
    if extra: extra(cv_, q)
    f = F(64, 'Bold'); tw = d.textlength(caption, font=f); d.text(((W - tw) / 2, 70), caption, font=f, fill=(245, 246, 250))
    return cv_.convert('RGB')


PICKS = [('windowed', 'more-itertools'), ('chunked', 'more-itertools'), ('backoff', 'boltons')]   # the real reused pieces


def small_piece(col, w=70, h=44, alpha=255):
    m = Image.new('L', (w + 24, h + 24), 0); dm = ImageDraw.Draw(m)
    dm.rounded_rectangle((4, 16, 4 + w, 16 + h), 8, fill=alpha); dm.ellipse((4 + w / 2 - 10, 2, 4 + w / 2 + 10, 22), fill=alpha)
    dm.ellipse((w - 6, 16 + h / 2 - 10, w + 14, 16 + h / 2 + 10), fill=alpha)
    p = Image.new('RGBA', m.size, col + (255,)); p.putalpha(m); return p


CITIES = [(37.8, -122.4), (40.7, -74.0), (51.5, -0.1), (48.9, 2.35), (52.5, 13.4), (-23.5, -46.6), (6.5, 3.4),
          (40.4, -3.7), (19.4, -99.1), (43.7, -79.4), (59.3, 18.1), (-34.6, -58.4), (30.0, 31.2), (55.8, 37.6)]


def arc_pts(p0, p1, lift):
    """Quadratic arc from p0 up to p1, bowed outward by `lift`."""
    mx, my = (p0[0] + p1[0]) / 2, min(p0[1], p1[1]) - lift
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * mx + t * t * p1[0], (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * my + t * t * p1[1]) for t in np.linspace(0, 1, 40)]


def globe_scene():
    """The Plovane library gathers code from open-source libraries all over the world (Hugging Face, GitHub, ...)."""
    cv_ = stage(); R, LON0, LAT0 = 560, -25, 28
    g = render_globe(R, LON0, LAT0); gx, gy = 1380 - g.width // 2, 880 - g.height // 2
    cv_.alpha_composite(g, (gx, gy))
    hub = (1380, 175)
    lines = Image.new('RGBA', (W, H), (0, 0, 0, 0)); dl = ImageDraw.Draw(lines); dots = []
    for i, (la, lo) in enumerate(CITIES):
        p = project(la, lo, R, LON0, LAT0)
        if not p: continue
        p = (p[0] + gx, p[1] + gy); pts = arc_pts(p, hub, 120 + 40 * (i % 3))
        dl.line(pts, fill=(120, 200, 255, 170), width=3); dots.append((p, pts[int(len(pts) * (0.18 + 0.12 * (i % 4)))], pts))
    cv_.alpha_composite(lines.filter(ImageFilter.GaussianBlur(4))); cv_.alpha_composite(lines)
    d = ImageDraw.Draw(cv_)
    for p, m, _ in dots:
        d.ellipse((p[0] - 7, p[1] - 7, p[0] + 7, p[1] + 7), fill=(140, 220, 255, 255))           # source on the map
        cv_.alpha_composite(small_piece((110, 160, 255), 40, 26), (int(m[0] - 26), int(m[1] - 20)))  # a piece in flight
    card = add_rim(rounded(Image.new('RGB', (380, 96), (18, 20, 30)), 22), 22, 3); dc = ImageDraw.Draw(card)
    lg = Image.open(LOGO).convert('RGBA').resize((60, 62), Image.LANCZOS); card.alpha_composite(lg, (24, 17))
    dc.text((100, 28), 'Plovane library', font=F(32, 'Bold'), fill=(255, 255, 255))
    glow(cv_, card, (hub[0] - 190, hub[1] - 60), 26, 1.0); cv_.alpha_composite(card, (hub[0] - 190, hub[1] - 60))
    # source labels, drawn last so nothing covers them: Hugging Face on the outermost right arc, GitHub on the left
    by_x = sorted(dots, key=lambda e: e[0][0])
    for name, entry, tt, big in [('Hugging Face', by_x[-1], 0.38, True), ('GitHub', by_x[0], 0.40, False), ('open-source libraries', by_x[len(by_x) // 2], 0.12, False)]:
        pts = entry[2]; m = pts[int(len(pts) * tt)]; f = F(32 if big else 26, 'Bold'); tw = d.textlength(name, font=f); hh = 54 if big else 44
        x0 = m[0] + 30 if name != 'GitHub' else m[0] - 30 - tw - 36
        x0 = min(x0, W - 60 - tw - 36)                                   # keep the whole label in frame
        lab = rounded(Image.new('RGB', (int(tw + 36), hh), (255, 255, 255)), hh // 2); dl2 = ImageDraw.Draw(lab)
        dl2.text((18, (hh - (38 if big else 31)) / 2), name, font=f, fill=INK)
        cv_.alpha_composite(small_piece((150, 200, 255), 40, 26), (int(m[0] - 26), int(m[1] - 20)))
        glow(cv_, lab, (int(x0), int(m[1] - hh / 2)), 18, 0.9 if big else 0.6); cv_.alpha_composite(lab, (int(x0), int(m[1] - hh / 2)))
    d.text((110, 400), 'The Plovane library', font=F(62, 'Bold'), fill=(245, 246, 250))
    d.text((110, 478), 'gathers code from', font=F(62, 'Bold'), fill=(245, 246, 250))
    d.text((110, 556), 'across the globe.', font=F(62, 'Bold'), fill=(245, 246, 250))
    d.text((112, 660), 'From libraries like Hugging Face and GitHub.', font=F(30, 'Medium'), fill=(150, 175, 230))
    return cv_.convert('RGB')


def assemble(cv_, q):
    """Plovane's recommendation engine assembles the picked pieces into the code template; the app's own numbers."""
    g = render_globe(430, 10, 25); cv_.alpha_composite(g, (2010 - g.width // 2, 600 - g.height // 2))          # the globe, peeking in
    d = ImageDraw.Draw(cv_)
    chip = add_rim(rounded(Image.new('RGB', (380, 64), (18, 20, 30)), 32), 32, 3); dc = ImageDraw.Draw(chip)
    dc.text((30, 14), 'Recommendation engine', font=F(28, 'Bold'), fill=(110, 214, 255))
    glow(cv_, chip, (1300, 160), 20, 0.9); cv_.alpha_composite(chip, (1300, 160))
    for (lab, src), (x, y), (tx, ty) in zip(PICKS, [(1330, 260), (1480, 470), (1320, 690)], [(980, 430), (1080, 560), (980, 700)]):
        for i in range(0, 100, 10):   # light trail into the code
            t = i / 100; cx_, cy_ = x + 10 + (tx - x) * t, y + 70 + (ty - y - 70) * t
            d.ellipse((cx_ - 4, cy_ - 4, cx_ + 4, cy_ + 4), fill=(130, 200, 255, 120 + i))
        p = puzzle_piece(lab, src); glow(cv_, p, (x, y), 20, 0.9); cv_.alpha_composite(p, (x, y))
    card = add_rim(rounded(Image.new('RGB', (520, 180), (18, 20, 30)), 28), 28, 3); dc = ImageDraw.Draw(card)
    dc.text((34, 22), '2,097', font=F(80, 'Bold'), fill=(255, 255, 255)); dc.text((282, 56), 'tokens saved', font=F(30, 'SemiBold'), fill=(170, 180, 205))
    dc.text((36, 126), '3 verified pieces reused · 244 lines not written', font=F(21, 'Medium'), fill=(110, 214, 255))
    glow(cv_, card, (1330, 870), 22, 0.8); cv_.alpha_composite(card, (1330, 870))


MENU = (862, 55, 1181, 439)                      # the overlay menu in the A3 frame (1440x900)
ROWS = [('Vulnerabilities in code', 169), ('Leaked secrets', 198), ('Endpoints with no login check', 227)]   # row centre y inside the crop


def security_flash(cv_, q):
    """Quick flashing switch through the three cyber-security overlays: one card per flash, its row outlined."""
    rows = frame_at('A3_security', 0.45).crop(MENU).crop((0, 150, 319, 245)); s = 1.75
    d = ImageDraw.Draw(cv_)
    for i, (name, ry) in enumerate(ROWS):
        card = rows.resize((int(rows.width * s), int(rows.height * s)), Image.LANCZOS)
        card = add_rim(rounded(card, 14), 14, 3); dc = ImageDraw.Draw(card); y = (ry - 150) * s
        dc.rounded_rectangle((22, y - 22, card.width - 12, y + 22), 10, outline=(110, 214, 255, 255), width=4)
        x, yy = 1300, 300 + i * 220
        glow(cv_, card, (x, yy), 20, 0.35 + 0.3 * i); cv_.alpha_composite(card, (x, yy))
        d.text((x - 56, yy + 52), f'{i + 1}', font=F(44, 'Bold'), fill=(110, 214, 255))
    for i in range(2):
        d.line((x + card.width / 2, 300 + i * 220 + card.height + 8, x + card.width / 2, 300 + (i + 1) * 220 - 8), fill=(110, 214, 255, 160), width=3)


def end_card():
    cv_ = stage(); d = ImageDraw.Draw(cv_)
    logo = Image.open(LOGO).convert('RGBA'); logo = logo.resize((230, int(230 * logo.height / logo.width)), Image.LANCZOS)
    m = Image.open(MASCOT).convert('RGBA').resize((280, 280), Image.LANCZOS)
    cv_.alpha_composite(logo, (W // 2 - 290 - 115, 250)); glow(cv_, m, (W // 2 + 290 - 140, 230), 20, 0.5); cv_.alpha_composite(m, (W // 2 + 290 - 140, 230))
    d.line((W // 2 - 290 + 130, 370, W // 2 + 290 - 140, 370), fill=BLUE + (255,), width=9)
    for s, y, f, c in [('Plovane Atlas', 560, F(92, 'Bold'), (245, 246, 250)), ('Know what your AI built.', 680, F(44, 'Medium'), (160, 168, 190))]:
        tw = d.textlength(s, font=f); d.text(((W - tw) / 2, y), s, font=f, fill=c)
    bw, bh = 430, 96; btn = Image.linear_gradient('L').rotate(90).resize((bw, bh))
    btn = rounded(Image.composite(Image.new('RGB', (bw, bh), (150, 92, 245)), Image.new('RGB', (bw, bh), (84, 118, 255)), btn), 48)
    db = ImageDraw.Draw(btn); f = F(38, 'Bold'); tw = db.textlength('Join the waitlist', font=f); db.text(((bw - tw) / 2, 24), 'Join the waitlist', font=f, fill=(255, 255, 255))
    glow(cv_, btn, ((W - bw) // 2, 800), 26, 0.9); cv_.alpha_composite(btn, ((W - bw) // 2, 800))
    return cv_.convert('RGB')


OLD = lambda t: Image.open(os.path.join(OPS, f'f_{t}.png')).convert('RGB')     # frames from the earlier Northstar build recording
op = lambda t: Image.open(os.path.join(OPS, f'op_{t:.2f}.png')).convert('RGB')
def main():
    # (time range, title, look, on-screen text, motion / sound note)
    PANELS = [
        ('0:00 – 0:02', 'Problem', op(1.0), '"AI writes code fast."', 'Words fade up one by one on white. Code windows start popping in.'),
        ('0:01 – 0:04', 'Everyone is coding with AI', op(3.6), '—', '8 code windows pop in, tilted in 3D; code types itself; cursors You / AI / AI agent / Dev 2 / Dev 3.'),
        ('0:04 – 0:06', 'Nobody knows what it built', op(5.6), '"Nobody knows what it built."', 'Red error cards stack: key exposed, 500, 0 tests, build failed, TypeError, "Who wrote this? 531 lines". Shake starts.'),
        ('0:06.5 – 0:08', 'Until it breaks', op(7.2), '"Until it breaks." (red)', 'Peak chaos. Sound: riser.'),
        ('0:08 – 0:09.2', 'Contract', op(8.6), '—', 'Everything is sucked into one point, then a soft flash. Sound: hit at 0:09.'),
        ('0:09 – 0:11.4', 'Meet Plovane', op(10.6), '"Meet Plovane."', 'Logo unfolds with a little overshoot.'),
        ('0:11.4 – 0:13', 'Meet Atlas', op(12.3), '"Meet Atlas."', 'Logo slides left, a line draws out, the Atlas bot pops in and floats. Sound: cute blip.'),
        ('0:13 – 0:15.5', 'What Atlas is', op(14.5), '"The AI agent that reads your code and draws the map."', 'Hold, then a fast whip-swipe to the screen.'),
        ('0:15.5 – 0:20', '1 · Reads and draws', demo_look('A0_atlas_draws', 0.6, (150, 300, 1290, 712), 'Atlas reads your project and draws the map.', (1480, 600), 600, 14, magic),
         '"Atlas reads your project and draws the map."', 'Whip-cut from white into the dark stage. The glowing screen swings in; light sweep and sparkles as the map draws itself.'),
        ('0:20 – 0:24', '2 · From across the globe', globe_scene(),
         '"The Plovane library gathers code from across the globe." / "From libraries like Hugging Face and GitHub."', 'A realistic Earth turns slowly. Arcs light up from all over the world; code pieces travel along them into the Plovane library.'),
        ('0:24 – 0:28.5', '3 · Recommendation engine', demo_look(OLD(98), 0, (300, 210, 1290, 920), 'Plovane assembles it. You just watch.', (1480, 620), 0, -12, assemble),
         '"Plovane assembles it. You just watch." + "Recommendation engine" + "2,097 tokens saved"', "Plovane's recommendation engine picks the pieces that fit (windowed, chunked from more-itertools; backoff from boltons) and snaps them into the code template behind your back. Counter rolls up."),
        ('0:28.5 – 0:33', '4 · Many agents, one context', demo_look(OLD(40), 0, (500, 175, 1680, 255), 'Many agents. One context.', (1300, 260), 900, 12),
         '"Many agents. One context." / "You see what each one is doing."', 'Agent chips (architect, data, model, web, sentinel) pop out one by one; their folders light up as they work in parallel.'),
        ('0:33 – 0:37', '5 · Every arrow is real code', demo_look('A2_arrow', 0.45, (300, 420, 1140, 900), 'Every arrow leads to real code.', (1480, 600), 600, -12),
         '"Every arrow leads to real code."', 'Whip-swipe. Click an arrow; the code behind it slides out.'),
        ('0:37 – 0:41.5', '6 · See what could break', demo_look('A3_security', 0.45, (862, 55, 1181, 439), 'See what could break.', (0, 0), 0, 12, security_flash),
         '"See what could break."', 'Quick flashing switch, ~0.3 s each: Vulnerabilities in code → Leaked secrets → Endpoints with no login check. Each row lights up with a cyan outline and its flagged blocks flash on the map.'),
        ('0:41.5 – 0:45.5', '7 · The exact line', demo_look('A4_risky_line', 0.7, (975, 405, 1418, 500), 'Atlas shows you the exact line.', (1480, 480), 680, -12),
         '"Atlas shows you the exact line."', 'Line 4 (the key) highlights; the "risky code" note pops out.'),
        ('0:45.5 – 0:49.5', '8 · Fix it in one prompt', demo_look('A5_fix', 0.25, (150, 755, 1290, 810), 'Fix it in one prompt.', (1300, 520), 900, 12),
         '"Fix it in one prompt."', '"fix all of them" types into the prompt box, which lifts out; cut straight to the files changing (no approval dialog shown).'),
        ('0:49.5 – 0:53.5', '9 · Know what you built', demo_look('A6_final', 0.7, (820, 490, 990, 600), 'Now you know what your AI built.', (1480, 560), 520, -12),
         '"Now you know what your AI built."', 'Warnings gone, new test file shows up; screen settles centre and flattens.'),
        ('0:53.5 – 0:58.5', 'End card', end_card(), '"Plovane Atlas" / "Know what your AI built." / [Join the waitlist]', 'Dark stage. Logo and Atlas side by side; the waitlist button glows and pops with a shine. Music resolves.'),
    ]


    def wrap(d, s, f, width):
        out, cur = [], ''
        for w in s.split():
            if d.textlength((cur + ' ' + w).strip(), font=f) > width and cur: out.append(cur); cur = w
            else: cur = (cur + ' ' + w).strip()
        return out + ([cur] if cur else [])


    PW, PH = 640, 360; COLS = 4; CW, CH = PW + 36, PH + 230
    for pi, (lo, hi) in enumerate([(0, 8), (8, len(PANELS))]):
        page = PANELS[lo:hi]; rows = (len(page) + COLS - 1) // COLS
        sheet = Image.new('RGB', (COLS * CW + 64, rows * CH + 170), (245, 245, 247)); d = ImageDraw.Draw(sheet)
        d.text((40, 34), f'Plovane Atlas ad · storyboard · {"Opener" if pi == 0 else "Demo + end"}', font=F(44, 'Bold'), fill=INK)
        d.text((40, 94), 'Opener frames rendered from the code · demo frames are real frames from the Atlas recording · blue box = the part that pops out',
               font=F(22, 'Medium'), fill=GREY)
        for k, (tc, title, look, onscreen, motion) in enumerate(page):
            n = lo + k + 1; x0 = 40 + (k % COLS) * CW; y0 = 150 + (k // COLS) * CH
            d.text((x0, y0), f'{n:02d}', font=F(28, 'Bold'), fill=BLUE); d.text((x0 + 48, y0 + 3), title, font=F(23, 'Bold'), fill=INK)
            tw = d.textlength(tc, font=F(20, 'Medium')); d.text((x0 + PW - tw, y0 + 6), tc, font=F(20, 'Medium'), fill=GREY)
            sheet.paste(look.resize((PW, PH), Image.LANCZOS), (x0, y0 + 42))
            d.rectangle((x0, y0 + 42, x0 + PW - 1, y0 + 42 + PH - 1), outline=(220, 220, 226), width=2)
            y = y0 + 42 + PH + 14
            for line in wrap(d, onscreen, F(21, 'SemiBold'), PW):
                d.text((x0, y), line, font=F(21, 'SemiBold'), fill=INK); y += 28
            y += 4
            for line in wrap(d, motion, F(19, 'Regular'), PW):
                d.text((x0, y), line, font=F(19, 'Regular'), fill=GREY); y += 25
        sheet.save(os.path.join(OUT, f'ad_storyboard_p{pi + 1}.png'), optimize=True)
    print('wrote', OUT)


if __name__ == '__main__':
    main()
