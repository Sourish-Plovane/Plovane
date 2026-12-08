"""Render the demo + end card part of the Plovane Atlas ad (0:15.5 -> 0:58.5) as video.
Real recordings play on the floating screen (take 1 of the Atlas shots, plus two stills from the earlier Northstar
build recording); everything around them is motion graphics. Same looks as the storyboard (storyboard_ad.py).
usage: python render_demo.py <out.mp4> [fps] [workers]        env STILLS="t1,t2" -> save PNGs at those ad times instead
"""
import glob, math, os, subprocess, sys
from functools import lru_cache
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault('OPS', os.path.join(HERE, 'assets/frames'))
sys.path.insert(0, HERE)
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import storyboard_ad as SB

W, H = 1920, 1080
CYAN = (110, 214, 255)
T0 = 15.5                                       # where this part starts in the ad
clamp = lambda x, a=0.0, b=1.0: max(a, min(b, x))
def seg(t, a, b): return clamp((t - a) / (b - a))
def out_cubic(x): return 1 - (1 - x) ** 3
def in_cubic(x): return x ** 3
def out_back(x, s=1.7): x -= 1; return 1 + x * x * ((s + 1) * x + s)
def inout(x): return 4 * x ** 3 if x < .5 else 1 - (-2 * x + 2) ** 3 / 2

STAGE = SB.stage()


@lru_cache(maxsize=None)
def shot_files(shot): return sorted(glob.glob(os.path.join(SB.TAKE, shot, 'f*.jpg')))


def rec(shot, frac):
    fs = shot_files(shot); return Image.open(fs[int(clamp(frac) * (len(fs) - 1))]).convert('RGB')


@lru_cache(maxsize=4)
def old(t): return Image.open(os.path.join(HERE, 'assets/frames', f'f_{t}.png')).convert('RGB')


def text(cv_, s, y, size=64, alpha=1.0, weight='Bold', col=(245, 246, 250), x=None):
    if alpha <= 0: return
    f = SB.F(size, weight); d0 = ImageDraw.Draw(cv_); tw = d0.textlength(s, font=f)
    lay = Image.new('RGBA', (W, H), (0, 0, 0, 0)); ImageDraw.Draw(lay).text((x if x is not None else (W - tw) / 2, y), s, font=f, fill=col + (int(255 * alpha),))
    cv_.alpha_composite(lay)


def hblur(img, k):
    """Horizontal motion blur for whip moves."""
    k = int(k)
    if k < 3: return img
    arr = np.asarray(img).astype(np.float32); ker = np.ones((1, k), np.float32) / k
    return Image.fromarray(np.clip(cv2.filter2D(arr, -1, ker), 0, 255).astype(np.uint8), 'RGBA')


def screen_scene(t, dur, src, crop, caption, pop_at=(1480, 560), pop_w=640, tilt_deg=12, extra=None, sub=None,
                 pop_t=(0.9, 1.45), pop_out=None, exit=True, flatten=False):
    """Floating screen with the live recording, whip in/out, caption, and the cropped part popping out of it."""
    cv_ = STAGE.copy(); layer = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    e = out_cubic(seg(t, 0, 0.5)); x_in = (1 - e) * 1500
    x_out = -in_cubic(seg(t, dur - 0.32, dur)) * 1700 if exit else 0
    shift = x_in + x_out; speed = abs((1 - out_cubic(seg(t + 1 / 30, 0, 0.5))) * 1500 - (1 - e) * 1500) + (abs(x_out) > 0) * 60
    tilt_now = tilt_deg * (1 - seg(t, dur - 1.2, dur - 0.3) if flatten else 1) + (1 - e) * 16 * (1 if tilt_deg >= 0 else -1)
    SW = 1240; s = SW / src.width; scr = src.resize((SW, int(src.height * s)), Image.LANCZOS)
    scr_r, M = SB.tilt(SB.add_rim(SB.rounded(scr, 22), 22, 5), tilt_now); sx, sy = 120, 250
    SB.shadow(layer, scr_r, (sx, sy)); SB.glow(layer, scr_r, (sx, sy), 30, 0.85); layer.alpha_composite(scr_r, (sx, sy))
    x0, y0, x1, y1 = [v * s for v in crop]
    q = cv2.perspectiveTransform(np.float32([[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]), M)[0] + (sx, sy)
    d = ImageDraw.Draw(layer)
    if pop_w:
        k = out_back(seg(t, *pop_t));
        if pop_out: k *= 1 - in_cubic(seg(t, *pop_out))
        if k > 0.01:
            a_box = clamp(seg(t, pop_t[0] - 0.25, pop_t[0]) * 2)
            d.line([tuple(p) for p in q] + [tuple(q[0])], fill=CYAN + (int(255 * a_box),), width=5)
            part = src.crop(crop); pw = pop_w; ph = int(part.height * pw / part.width)
            if ph > 520: ph = 520; pw = int(part.width * ph / part.height)
            qc = q.mean(0); cx, cy = qc[0] + (pop_at[0] - qc[0]) * clamp(k), qc[1] + (pop_at[1] - qc[1]) * clamp(k)
            sc = 0.35 + 0.65 * k; w2, h2 = max(8, int(pw * sc)), max(8, int(ph * sc))
            pop = SB.add_rim(SB.rounded(part.resize((w2, h2), Image.LANCZOS), 18), 18, 3)
            px, py = int(cx - w2 / 2), int(cy - h2 / 2)
            if k > 0.5: d.line([tuple(q[1]), (px, py + h2 / 2)], fill=CYAN + (200,), width=4)
            SB.shadow(layer, pop, (px, py), 36, 0.35, 26); SB.glow(layer, pop, (px, py), 24, 0.9 * clamp(k)); layer.alpha_composite(pop, (px, py))
    if extra: extra(layer, q, t)
    if abs(shift) > 1: layer = hblur(layer, min(60, speed * 0.5))
    cv_.alpha_composite(layer, (int(shift), 0))
    ca = out_cubic(seg(t, 0.15, 0.55)) * (1 - seg(t, dur - 0.3, dur - 0.1) if exit else 1)
    text(cv_, caption, 70 + (1 - ca) * 20, 64, ca)
    if sub: sa = out_cubic(seg(t, sub[1], sub[1] + 0.4)) * ca; text(cv_, sub[0], 150 + (1 - sa) * 14, 34, sa, 'Medium', (150, 175, 230))
    return cv_


# ---------------- scenes (local time t, seconds) ----------------
def s_reads(t):
    dur = 4.5
    def magic(layer, q, t):
        sweep = Image.new('L', (W, H), 0); x = -300 + 2400 * seg(t, 0.6, 2.6)
        ImageDraw.Draw(sweep).polygon([(x, 250), (x + 160, 250), (x - 140, 1000), (x - 300, 1000)], fill=150)
        lay = Image.new('RGBA', (W, H), (190, 215, 255, 255)); lay.putalpha(sweep.filter(ImageFilter.GaussianBlur(40))); layer.alpha_composite(lay)
        dg = ImageDraw.Draw(layer)
        for i, (x0, y0, r) in enumerate([(1380, 230, 34), (1300, 330, 18), (1560, 300, 24), (1450, 820, 28), (1620, 700, 16), (300, 230, 20), (1180, 200, 14)]):
            tw = 0.5 + 0.5 * math.sin(t * 7 + i * 1.7); a = seg(t, 0.7 + 0.12 * i, 1.0 + 0.12 * i)
            if a > 0: SB.sparkle(dg, x0, y0 - 30 * t, r * (0.6 + 0.5 * tw) * a, (255, 255, 255, int(230 * a)))
    cv_ = screen_scene(t, dur, rec('A0_atlas_draws', 0.30 + 0.5 * t / dur), (150, 300, 1290, 712),
                       'Atlas reads your project and draws the map.', (1480, 600), 600, 14, magic)
    w = 1 - seg(t, 0, 0.35)                                                                    # out of the white opener
    if w > 0: cv_ = Image.blend(cv_.convert('RGB'), Image.new('RGB', (W, H), (255, 255, 255)), w).convert('RGBA')
    return cv_


def s_globe(t):
    dur = 4.0; cv_ = STAGE.copy(); R, LAT0 = 560, 28; LON0 = -40 + 14 * t / dur
    fade = 1 - seg(t, dur - 0.3, dur)
    g = SB.render_globe(R, LON0, LAT0, t); gs = 0.9 + 0.1 * out_cubic(seg(t, 0, 0.8))
    if gs < 1: g = g.resize((int(g.width * gs), int(g.height * gs)), Image.LANCZOS)
    gx, gy = 1380 - g.width // 2, 880 - g.height // 2 + int((1 - out_cubic(seg(t, 0, 0.8))) * 120); cv_.alpha_composite(g, (gx, gy))
    hub = (1380, 175); lines = Image.new('RGBA', (W, H), (0, 0, 0, 0)); dl = ImageDraw.Draw(lines); dots = []
    for i, (la, lo) in enumerate(SB.CITIES):
        p = SB.project(la, lo, R, LON0, LAT0)
        if not p: continue
        p = (p[0] * gs + gx, p[1] * gs + gy); pts = SB.arc_pts(p, hub, 120 + 40 * (i % 3))
        st = 0.4 + 0.09 * i; a = seg(t, st, st + 0.6)
        if a > 0: dl.line(pts[:max(2, int(len(pts) * a))], fill=(120, 200, 255, 170), width=3)
        dots.append((p, pts, st))
    cv_.alpha_composite(lines.filter(ImageFilter.GaussianBlur(4))); cv_.alpha_composite(lines)
    d = ImageDraw.Draw(cv_)
    for p, pts, st in dots:
        if t > st: d.ellipse((p[0] - 7, p[1] - 7, p[0] + 7, p[1] + 7), fill=(140, 220, 255, 255))
        for off in (0.0, 0.5):                                                                 # pieces travel up the arcs
            u = (t - st - 0.5) * 0.45 + off
            if t - st > 0.5 and 0 <= u % 1 < 0.97:
                m = pts[int((u % 1) * (len(pts) - 1))]; cv_.alpha_composite(SB.small_piece((110, 160, 255), 40, 26), (int(m[0] - 26), int(m[1] - 20)))
    k = out_back(seg(t, 0.15, 0.6))
    if k > 0.02:
        card = SB.add_rim(SB.rounded(Image.new('RGB', (380, 96), (18, 20, 30)), 22), 22, 3); dc = ImageDraw.Draw(card)
        lg = Image.open(SB.LOGO).convert('RGBA').resize((60, 62), Image.LANCZOS); card.alpha_composite(lg, (24, 17))
        dc.text((100, 28), 'Plovane library', font=SB.F(32, 'Bold'), fill=(255, 255, 255))
        cw = card.resize((max(4, int(380 * k)), max(4, int(96 * k))), Image.LANCZOS); xy = (int(hub[0] - cw.width / 2), int(hub[1] - 12 - cw.height / 2))
        SB.glow(cv_, cw, xy, 26, 1.0); cv_.alpha_composite(cw, xy)
    by_x = sorted(dots, key=lambda e: e[0][0])
    if by_x:
        for j, (name, entry, tt, big) in enumerate([('Hugging Face', by_x[-1], 0.38, True), ('GitHub', by_x[0], 0.40, False),
                                                   ('open-source libraries', by_x[len(by_x) // 2], 0.12, False)]):
            a = out_back(seg(t, 1.5 + 0.2 * j, 1.85 + 0.2 * j))
            if a <= 0.02: continue
            pts = entry[1]; m = pts[int(len(pts) * tt)]; f = SB.F(32 if big else 26, 'Bold'); tw = d.textlength(name, font=f); hh = 54 if big else 44
            x0 = m[0] + 30 if name != 'GitHub' else m[0] - 30 - tw - 36; x0 = min(x0, W - 60 - tw - 36)
            lab = SB.rounded(Image.new('RGB', (int(tw + 36), hh), (255, 255, 255)), hh // 2); ImageDraw.Draw(lab).text((18, (hh - (38 if big else 31)) / 2), name, font=f, fill=SB.INK)
            lab = lab.resize((max(4, int(lab.width * a)), max(4, int(lab.height * a))), Image.LANCZOS)
            SB.glow(cv_, lab, (int(x0), int(m[1] - lab.height / 2)), 18, 0.9 if big else 0.6); cv_.alpha_composite(lab, (int(x0), int(m[1] - lab.height / 2)))
    for i, line in enumerate(['The Plovane library', 'gathers code from', 'across the globe.']):
        a = out_cubic(seg(t, 0.25 + 0.15 * i, 0.65 + 0.15 * i)); text(cv_, line, 400 + 78 * i + (1 - a) * 18, 62, a, x=110)
    a = out_cubic(seg(t, 1.0, 1.4)); text(cv_, 'From libraries like Hugging Face and GitHub.', 660, 30, a, 'Medium', (150, 175, 230), x=112)
    if fade < 1: cv_ = Image.blend(Image.new('RGB', (W, H), (9, 10, 15)), cv_.convert('RGB'), fade).convert('RGBA')
    return cv_


def s_assemble(t):
    dur = 4.5
    def extra(layer, q, t):
        g = SB.render_globe(430, 10 + 6 * t, 25, t); layer.alpha_composite(g, (2010 - g.width // 2, 600 - g.height // 2))
        d = ImageDraw.Draw(layer)
        k = out_back(seg(t, 0.4, 0.8))
        if k > 0.02:
            chip = SB.add_rim(SB.rounded(Image.new('RGB', (380, 64), (18, 20, 30)), 32), 32, 3)
            ImageDraw.Draw(chip).text((30, 14), 'Recommendation engine', font=SB.F(28, 'Bold'), fill=CYAN)
            chip = chip.resize((max(4, int(380 * k)), max(4, int(64 * k))), Image.LANCZOS); SB.glow(layer, chip, (1300, 160), 20, 0.9); layer.alpha_composite(chip, (1300, 160))
        for i, ((lab, src), (x, y), (tx, ty)) in enumerate(zip(SB.PICKS, [(1330, 260), (1480, 470), (1320, 690)], [(980, 430), (1080, 560), (980, 700)])):
            fly = out_cubic(seg(t, 0.6 + 0.3 * i, 1.3 + 0.3 * i)); snap = inout(seg(t, 2.1 + 0.3 * i, 2.6 + 0.3 * i))
            if fly <= 0: continue
            sx_, sy_ = 1840, 560
            px, py = sx_ + (x - sx_) * fly, sy_ + (y - sy_) * fly
            px, py = px + (tx - 160 - px) * snap, py + (ty - 60 - py) * snap
            p = SB.puzzle_piece(lab, src); sc = 1 - 0.55 * snap
            p = p.resize((int(p.width * sc), int(p.height * sc)), Image.LANCZOS); p.putalpha(p.getchannel('A').point(lambda v: int(v * (1 - 0.6 * seg(t, 2.6 + 0.3 * i, 2.9 + 0.3 * i)))))
            SB.glow(layer, p, (int(px), int(py)), 20, 0.9); layer.alpha_composite(p, (int(px), int(py)))
            lock = seg(t, 2.55 + 0.3 * i, 2.95 + 0.3 * i)                                   # lock-in ring where it lands
            if 0 < lock < 1:
                r = 20 + 70 * lock; d.ellipse((tx - r, ty - r, tx + r, ty + r), outline=CYAN + (int(255 * (1 - lock)),), width=5)
        c = out_back(seg(t, 2.0, 2.4))
        if c > 0.02:
            n = int(2097 * out_cubic(seg(t, 2.2, 3.7)))
            card = SB.add_rim(SB.rounded(Image.new('RGB', (520, 180), (18, 20, 30)), 28), 28, 3); dc = ImageDraw.Draw(card)
            dc.text((34, 22), f'{n:,}', font=SB.F(80, 'Bold'), fill=(255, 255, 255)); dc.text((282, 56), 'tokens saved', font=SB.F(30, 'SemiBold'), fill=(170, 180, 205))
            dc.text((36, 126), '3 verified pieces reused · 244 lines not written', font=SB.F(21, 'Medium'), fill=CYAN)
            card = card.resize((max(4, int(520 * c)), max(4, int(180 * c))), Image.LANCZOS); SB.glow(layer, card, (1330, 870), 22, 0.8); layer.alpha_composite(card, (1330, 870))
    return screen_scene(t, dur, old(98), (300, 210, 1290, 920), 'Plovane assembles it. You just watch.', (0, 0), 0, -12, extra)


def s_agents(t):
    dur = 4.5; src = old(40); crop = (500, 175, 1680, 255)
    def extra(layer, q, t):
        part = src.crop(crop); n = int(5 * seg(t, 0.9, 2.4)) + (1 if t > 0.9 else 0); n = min(5, n)
        if n <= 0: return
        pw = 900; ph = int(part.height * pw / part.width); full = part.resize((pw, ph), Image.LANCZOS)
        shown = full.crop((0, 0, int(pw * n / 5), ph))
        pop = SB.add_rim(SB.rounded(shown, 18), 18, 3); px, py = 1300 - pw // 2, 300 - ph // 2
        d = ImageDraw.Draw(layer); d.line([tuple(p) for p in q] + [tuple(q[0])], fill=CYAN + (255,), width=5)
        SB.glow(layer, pop, (px, py), 24, 0.9); layer.alpha_composite(pop, (px, py))
        for i in range(n):                                                                      # a ring pulses on each new agent
            a = seg(t, 0.9 + 0.3 * i, 1.3 + 0.3 * i)
            if 0 < a < 1:
                cx = px + pw * (i + 0.5) / 5; r = 30 + 60 * a; d.ellipse((cx - r, py + ph / 2 - r, cx + r, py + ph / 2 + r), outline=CYAN + (int(255 * (1 - a)),), width=4)
    return screen_scene(t, dur, src, crop, 'Many agents. One context.', (0, 0), 0, 12, extra, sub=('You see what each one is doing.', 1.8))


def s_arrow(t):
    return screen_scene(t, 4.0, rec('A2_arrow', 0.2 + 0.35 * t / 4.0), (300, 420, 1140, 900), 'Every arrow leads to real code.', (1480, 600), 600, -12)


def s_security(t):
    dur = 4.5
    def extra(layer, q, t):
        rows = rec('A3_security', 0.45).crop(SB.MENU).crop((0, 150, 319, 245)); s = 1.75
        d = ImageDraw.Draw(layer)
        active = int(((t - 0.8) / 0.3)) % 3 if t > 0.8 else -1                                  # quick flashing switch, 0.3 s each
        for i, (name, ry) in enumerate(SB.ROWS):
            k = out_back(seg(t, 0.6 + 0.3 * i, 0.9 + 0.3 * i))
            if k <= 0.02: continue
            card = rows.resize((int(rows.width * s), int(rows.height * s)), Image.LANCZOS)
            if active != i: card = Image.blend(card, Image.new('RGB', card.size), 0.35)
            card = SB.add_rim(SB.rounded(card, 14), 14, 3); dc = ImageDraw.Draw(card); y = (ry - 150) * s
            if active == i: dc.rounded_rectangle((22, y - 22, card.width - 12, y + 22), 10, outline=CYAN + (255,), width=5)
            card = card.resize((max(4, int(card.width * k)), max(4, int(card.height * k))), Image.LANCZOS)
            x, yy = 1300, 300 + i * 220
            SB.glow(layer, card, (x, yy), 20 if active != i else 30, 0.35 if active != i else 1.0); layer.alpha_composite(card, (x, yy))
            d.text((x - 56, yy + 52), f'{i + 1}', font=SB.F(44, 'Bold'), fill=CYAN + (255,) if active == i else (90, 110, 150, 255))
    return screen_scene(t, dur, rec('A3_security', 0.42 + 0.3 * t / dur), (862, 55, 1181, 439), 'See what could break.', (0, 0), 0, 12, extra)


def s_line(t):
    return screen_scene(t, 4.0, rec('A4_risky_line', 0.45 + 0.4 * t / 4.0), (975, 405, 1418, 500), 'Atlas shows you the exact line.', (1480, 480), 680, -12)


def s_fix(t):
    dur = 4.0
    frac = 0.08 + 0.24 * seg(t, 0, 2.0) if t < 2.0 else 0.56 + 0.4 * seg(t, 2.0, dur)            # skips the approval dialog (34-55 %)
    cv_ = screen_scene(t, dur, rec('A5_fix', frac), (150, 755, 1290, 810), 'Fix it in one prompt.', (1300, 520), 900, 12,
                       pop_t=(0.6, 1.1), pop_out=(1.7, 2.0))
    f = 1 - seg(t, 2.0, 2.2)                                                                    # little flash on the cut
    if 0 < f < 1 and t >= 2.0: cv_ = Image.blend(cv_.convert('RGB'), Image.new('RGB', (W, H), (200, 225, 255)), 0.35 * f).convert('RGBA')
    return cv_


def s_final(t):
    dur = 4.0
    cv_ = screen_scene(t, dur, rec('A6_final', 0.5 + 0.45 * t / dur), (820, 490, 990, 600), 'Now you know what your AI built.', (1480, 560), 520, -12,
                       exit=False, flatten=True, pop_out=(2.6, 3.0))
    f = seg(t, dur - 0.45, dur)
    if f > 0: cv_ = Image.blend(cv_.convert('RGB'), Image.new('RGB', (W, H), (9, 10, 15)), f).convert('RGBA')
    return cv_


def s_end(t):
    cv_ = STAGE.copy(); d = ImageDraw.Draw(cv_)
    logo = Image.open(SB.LOGO).convert('RGBA'); logo = logo.resize((230, int(230 * logo.height / logo.width)), Image.LANCZOS)
    k = out_back(seg(t, 0.15, 0.7), 1.4)
    if k > 0.02:
        l2 = logo.resize((max(4, int(logo.width * k)), max(4, int(logo.height * k))), Image.LANCZOS)
        cv_.alpha_composite(l2, (int(W // 2 - 290 - l2.width / 2), int(250 + logo.height / 2 - l2.height / 2)))
    ln = out_cubic(seg(t, 0.6, 1.0))
    if ln > 0: d.line((W // 2 - 160, 370, W // 2 - 160 + 310 * ln, 370), fill=SB.BLUE + (255,), width=9)
    kb = out_back(seg(t, 0.9, 1.4), 1.8)
    if kb > 0.02:
        m = Image.open(SB.MASCOT).convert('RGBA').resize((max(4, int(280 * kb)), max(4, int(280 * kb))), Image.LANCZOS)
        xy = (int(W // 2 + 290 - m.width / 2), int(370 - m.height / 2 + math.sin(t * 2.4) * 5 * seg(t, 1.5, 2.0)))
        SB.glow(cv_, m, xy, 20, 0.5); cv_.alpha_composite(m, xy)
    a = out_cubic(seg(t, 1.3, 1.8)); text(cv_, 'Plovane Atlas', 560 + (1 - a) * 20, 92, a)
    a = out_cubic(seg(t, 1.6, 2.1)); text(cv_, 'Know what your AI built.', 680 + (1 - a) * 14, 44, a, 'Medium', (160, 168, 190))
    kb = out_back(seg(t, 2.0, 2.45), 1.8)
    if kb > 0.02:
        bw, bh = 430, 96; g = Image.linear_gradient('L').rotate(90).resize((bw, bh))
        btn = SB.rounded(Image.composite(Image.new('RGB', (bw, bh), (150, 92, 245)), Image.new('RGB', (bw, bh), (84, 118, 255)), g), 48)
        db = ImageDraw.Draw(btn); f = SB.F(38, 'Bold'); tw = db.textlength('Join the waitlist', font=f); db.text(((bw - tw) / 2, 24), 'Join the waitlist', font=f, fill=(255, 255, 255))
        sh = seg(t, 2.7, 3.3)                                                                     # shine sweeping across
        if 0 < sh < 1:
            m_ = Image.new('L', (bw, bh), 0); x = -120 + (bw + 240) * sh
            ImageDraw.Draw(m_).polygon([(x, 0), (x + 60, 0), (x + 20, bh), (x - 40, bh)], fill=150)
            m_ = Image.composite(m_, Image.new('L', (bw, bh), 0), btn.getchannel('A')).filter(ImageFilter.GaussianBlur(6))
            wl = Image.new('RGBA', (bw, bh), (255, 255, 255, 255)); wl.putalpha(m_); btn.alpha_composite(wl)
        b2 = btn.resize((max(4, int(bw * kb)), max(4, int(bh * kb))), Image.LANCZOS); xy = (int((W - b2.width) / 2), int(848 - b2.height / 2))
        SB.glow(cv_, b2, xy, 26, 0.9); cv_.alpha_composite(b2, xy)
    return cv_


SCENES = [(4.5, s_reads), (4.0, s_globe), (4.5, s_assemble), (4.5, s_agents), (4.0, s_arrow),
          (4.5, s_security), (4.0, s_line), (4.0, s_fix), (4.0, s_final), (5.0, s_end)]
DUR = sum(d for d, _ in SCENES)


def frame_at(tt):
    """tt = time within this part (0 .. DUR)."""
    acc = 0.0
    for d, fn in SCENES:
        if tt < acc + d or fn is SCENES[-1][1]: return fn(min(tt - acc, d - 1e-3))
        acc += d


def render(i_fps):
    i, fps = i_fps; return np.asarray(frame_at(i / fps).convert('RGB')).tobytes()


if __name__ == '__main__':
    out = sys.argv[1]; fps = int(sys.argv[2]) if len(sys.argv) > 2 else 30; workers = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    stills = os.environ.get('STILLS')
    if stills:
        for s in stills.split(','):
            frame_at(float(s) - T0).convert('RGB').save(f'{out}_{float(s):.2f}.png')
        sys.exit()
    n = int(DUR * fps)
    ff = subprocess.Popen(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(fps), '-i', '-',
                           '-c:v', 'libx264', '-preset', 'slow', '-crf', '16', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', out], stdin=subprocess.PIPE)
    with Pool(workers) as pool:
        for k, buf in enumerate(pool.imap(render, [(i, fps) for i in range(n)], chunksize=4)):
            ff.stdin.write(buf)
            if k % 60 == 0: print(f'{k}/{n}', flush=True)
    ff.stdin.close(); ff.wait(); print('wrote', out, n, 'frames', DUR, 's')
