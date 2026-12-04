"""Storyboard for the Plovane Atlas ad. Opener panels are stills rendered by opener.py; demo panels are real frames
from the Atlas recording (take 1) laid out the way the scene will look: floating screen + the part that pops out.
usage: python storyboard_ad.py <opener_stills_dir> <take_dir> <logo.png> <mascot.png> <out_dir>
"""
import glob, math, os, sys
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OPS, TAKE, LOGO, MASCOT, OUT = sys.argv[1:6]
os.makedirs(OUT, exist_ok=True)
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


def tilt(rgba, deg):
    """Turn a flat layer slightly around its vertical axis (the floating-screen look)."""
    w, h = rgba.size; t = math.radians(deg); f = 2200.0; pts = []
    for x, y in [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]:
        z = x * math.sin(t); xx = x * math.cos(t); k = f / (f + z); pts.append((w / 2 + xx * k, h / 2 + y * k))
    M = cv2.getPerspectiveTransform(np.float32([(0, 0), (w, 0), (w, h), (0, h)]), np.float32(pts))
    arr = cv2.warpPerspective(np.asarray(rgba), M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    return Image.fromarray(arr), M


def frame_at(shot, frac):
    fs = sorted(glob.glob(os.path.join(TAKE, shot, 'f*.jpg'))); return Image.open(fs[int((len(fs) - 1) * frac)]).convert('RGB')


def demo_look(shot, frac, crop, caption, pop_at=(1450, 520), pop_w=720):
    """White stage, the real recording on a tilted floating screen, the cropped part lifted out toward the camera."""
    src = frame_at(shot, frac); cv_ = Image.new('RGBA', (W, H), (255, 255, 255, 255))
    SW = 1240; s = SW / src.width; scr = src.resize((SW, int(src.height * s)), Image.LANCZOS)
    scr = Image.blend(scr, Image.new('RGB', scr.size, (255, 255, 255)), 0.10)        # screen recedes a touch
    scr_r, M = tilt(rounded(scr, 22), 9); sx, sy = 120, 250
    shadow(cv_, scr_r, (sx, sy)); cv_.alpha_composite(scr_r, (sx, sy))
    # where the crop sits on the screen (through the tilt) -> outline + connector to the pop-out
    x0, y0, x1, y1 = [v * s for v in crop]
    q = cv2.perspectiveTransform(np.float32([[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]), M)[0] + (sx, sy)
    d = ImageDraw.Draw(cv_); d.line([tuple(p) for p in q] + [tuple(q[0])], fill=BLUE + (255,), width=5)
    part = src.crop(crop); pw = pop_w; ph = int(part.height * pw / part.width)
    if ph > 520: ph = 520; pw = int(part.width * ph / part.height)
    pop = rounded(part.resize((pw, ph), Image.LANCZOS), 18)
    border = rounded(Image.new('RGB', (pw + 16, ph + 16), (255, 255, 255)), 24)
    px, py = int(pop_at[0] - pw / 2), int(pop_at[1] - ph / 2)
    d.line([tuple(q[1]), (px, py + ph / 2)], fill=BLUE + (200,), width=4)
    shadow(cv_, border, (px - 8, py - 8), 36, 0.35, 26); cv_.alpha_composite(border, (px - 8, py - 8)); cv_.alpha_composite(pop, (px, py))
    f = F(64, 'Bold'); tw = d.textlength(caption, font=f); d.text(((W - tw) / 2, 70), caption, font=f, fill=INK)
    return cv_.convert('RGB')


def end_card():
    cv_ = Image.new('RGBA', (W, H), (255, 255, 255, 255)); d = ImageDraw.Draw(cv_)
    logo = Image.open(LOGO).convert('RGBA'); logo = logo.resize((250, int(250 * logo.height / logo.width)), Image.LANCZOS)
    m = Image.open(MASCOT).convert('RGBA').resize((250, 250), Image.LANCZOS)
    cv_.alpha_composite(logo, (W // 2 - 300 - 125, 330)); cv_.alpha_composite(m, (W // 2 + 300 - 125, 330))
    d.line((W // 2 - 300 + 135, 460, W // 2 + 300 - 135, 460), fill=BLUE + (255,), width=9)
    for s, y, f, c in [('Plovane Atlas', 650, F(92, 'Bold'), INK), ('Know what your AI built.', 770, F(44, 'Medium'), GREY),
                       ('[ your call to action ]', 880, F(36, 'SemiBold'), BLUE)]:
        tw = d.textlength(s, font=f); d.text(((W - tw) / 2, y), s, font=f, fill=c)
    return cv_.convert('RGB')


op = lambda t: Image.open(os.path.join(OPS, f'op_{t:.2f}.png')).convert('RGB')
# (time range, title, look, on-screen text, motion / sound note)
PANELS = [
    ('0:00 – 0:02', 'Problem', op(1.0), '"AI writes code fast."', 'White. Words fade up one by one. Code windows start popping in.'),
    ('0:01 – 0:04', 'Everyone is coding with AI', op(3.6), '—', '8 code windows pop in, tilted in 3D; code types itself; cursors You / AI / AI agent / Dev 2 / Dev 3.'),
    ('0:04 – 0:06', 'Nobody knows what it built', op(5.6), '"Nobody knows what it built."', 'Red error cards stack: key exposed, 500, 0 tests, build failed, TypeError, "Who wrote this? 531 lines". Shake starts.'),
    ('0:06.5 – 0:08', 'Until it breaks', op(7.2), '"Until it breaks." (red)', 'Peak chaos. Sound: riser.'),
    ('0:08 – 0:09.2', 'Contract', op(8.6), '—', 'Everything is sucked into one point, then a soft flash. Sound: hit at 0:09.'),
    ('0:09 – 0:11.4', 'Meet Plovane', op(10.6), '"Meet Plovane."', 'Logo unfolds with a little overshoot.'),
    ('0:11.4 – 0:13', 'Meet Atlas', op(12.3), '"Meet Atlas."', 'Logo slides left, a line draws out, the Atlas bot pops in and floats. Sound: cute blip.'),
    ('0:13 – 0:15.5', 'What Atlas is', op(14.5), '"The AI agent that reads your code and draws the map."', 'Hold. Then swipe to the screen.'),
    ('0:15.5 – 0:22', '1 · Atlas draws the map', demo_look('A0_atlas_draws', 0.6, (150, 300, 1290, 712), 'Atlas reads your folders and draws the map.', (1480, 600), 640),
     '"Atlas reads your folders and draws the map."', 'Floating screen glides in; the diagram builds live and lifts out.'),
    ('0:22 – 0:27', '2 · One picture', demo_look('A1_map', 0.6, (324, 450, 1160, 680), 'Your whole system. One picture.'),
     '"Your whole system. One picture."', 'Swipe. Push in on Inference; the arrows pop out with their labels.'),
    ('0:27 – 0:33', '3 · Every arrow is real code', demo_look('A2_arrow', 0.45, (300, 420, 1140, 900), 'Every arrow leads to real code.', (1480, 600), 600),
     '"Every arrow leads to real code."', 'Swipe. Click an arrow; the code behind it slides out.'),
    ('0:33 – 0:39', '4 · See what could break', demo_look('A3_security', 0.85, (340, 560, 1120, 705), 'See what could break.'),
     '"See what could break."', 'Swipe. Security overlay on; the flagged cards pop out with their warnings.'),
    ('0:39 – 0:45', '5 · The exact line', demo_look('A4_risky_line', 0.7, (975, 405, 1418, 500), 'Atlas shows you the exact line.', (1480, 480), 680),
     '"Atlas shows you the exact line."', 'Swipe. Line 4 (the key) highlights; the "risky code" note pops out.'),
    ('0:45 – 0:53', '6 · Fix it in one prompt', demo_look('A5_fix', 0.42, (420, 160, 1030, 740), 'Fix it in one prompt.', (1500, 600), 520),
     '"Fix it in one prompt."', 'Type "fix all of them"; the 3-line fix plan pops out; approve; files update.'),
    ('0:53 – 0:59', '7 · Know what you built', demo_look('A6_final', 0.7, (820, 490, 990, 600), 'Now you know what your AI built.', (1480, 560), 520),
     '"Now you know what your AI built."', 'Warnings gone, new test file shows up; screen settles centre. Slow pull-back.'),
    ('0:59 – 1:05', 'End card', end_card(), '"Plovane Atlas — Know what your AI built." + your CTA', 'Logo and Atlas side by side. Music resolves.'),
]


def wrap(d, s, f, width):
    out, cur = [], ''
    for w in s.split():
        if d.textlength((cur + ' ' + w).strip(), font=f) > width and cur: out.append(cur); cur = w
        else: cur = (cur + ' ' + w).strip()
    return out + ([cur] if cur else [])


PW, PH = 640, 360; COLS = 4; CW, CH = PW + 36, PH + 230
for pi in range(2):
    page = PANELS[pi * 8:(pi + 1) * 8]
    sheet = Image.new('RGB', (COLS * CW + 64, 2 * CH + 170), (245, 245, 247)); d = ImageDraw.Draw(sheet)
    d.text((40, 34), f'Plovane Atlas ad · storyboard · {"Opener" if pi == 0 else "Demo + end"}', font=F(44, 'Bold'), fill=INK)
    d.text((40, 94), 'Opener frames rendered from the code · demo frames are real frames from the Atlas recording · blue box = the part that pops out',
           font=F(22, 'Medium'), fill=GREY)
    for k, (tc, title, look, onscreen, motion) in enumerate(page):
        n = pi * 8 + k + 1; x0 = 40 + (k % COLS) * CW; y0 = 150 + (k // COLS) * CH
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
