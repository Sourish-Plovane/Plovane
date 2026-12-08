"""Storyboard for the Plovane Atlas ad, built from real frames of the Northstar demo recording.
Each panel: the real frame (gold box = the part that pops out of the screen), on-screen text, motion, length.
usage: python storyboard.py <northstar-film-raw.mp4> <out_dir>
"""
import os, subprocess, sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SRC, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
GOLD, WHITE, GREY, BG = (233, 180, 76), (255, 255, 255), (150, 152, 160), (12, 12, 14)
F = lambda s, w='SemiBold': ImageFont.truetype(f'/usr/share/fonts/opentype/inter/Inter-{w}.otf', s)

# (time in the recording or None for a text card, pop-out boxes in 1920x1200 frame px, on-screen text, motion, seconds)
PANELS = [
    ('THE PROBLEM', None, [], 'You ask AI to write your code.', 'White text fades up on black, word by word.', 3),
    ('', None, [], 'It writes thousands of lines in seconds.', 'Real code from the recording scrolls past, blurred, behind the text.', 3),
    ('', None, [], 'But what does it actually do?', 'Code wall freezes and fades; the question stays alone.', 3),
    ('', None, [], 'You ship it anyway. Hoping.', 'Text tightens, then cuts to black.', 2.5),
    ('THE ANSWER', None, [], 'Meet Plovane Atlas.|The map of your code.', 'Title builds letter by letter; gold line draws under "Atlas".', 3.5),
    ('1  DESCRIBE IT', 7, [(211, 1006, 1709, 1083)], 'Describe what you want.', 'Floating screen glides in. The prompt box lifts out toward the camera.', 3.5),
    ('2  REVIEW THE PLAN', 28, [(576, 365, 1344, 480), (576, 749, 1344, 883)], 'See the plan before anything is built.', 'Screen dims; "verified library candidates" and "tokens saved" pop out as two cards.', 4),
    ('3  AGENTS BUILD IT', 40, [(461, 173, 1670, 250)], 'A team of agents builds it.', 'Swipe left. Agent chips float up one by one above the screen.', 3.5),
    ('4  THE MAP', 52, [(211, 472, 1690, 933)], 'Atlas draws the map as it builds.', 'Diagram lifts off the screen and tilts slightly in 3D.', 4),
    ('5  FOLLOW ANY ARROW', 62, [(614, 491, 1344, 799)], 'Every arrow says what talks to what.', 'Push in on the Inference node; arrow labels pop out.', 3.5),
    ('6  READ ANY BLOCK', 78, [(1306, 165, 1901, 607)], 'Zoom into any block.|See what each line does.', 'Swipe left. "What each line does" panel slides out beside the screen.', 4),
    ('7  REUSE VERIFIED CODE', 98, [(326, 242, 768, 307), (1306, 261, 1882, 376)], 'Reuse code that is already verified.', 'Verified badge pops with a gold glint.', 3.5),
    ('8  SEE WHAT COULD BREAK', 126, [(749, 799, 1029, 933), (749, 584, 1029, 719), (384, 584, 672, 719)], 'See what could break. Before launch.', 'Swipe left. The three flagged blocks pop out, each with its warning.', 4),
    ('9  FIX IT IN ONE PROMPT', 131, [(211, 1010, 1690, 1075)], 'Fix it in one prompt.', 'Prompt box lifts out as the request is typed.', 3),
    ('', 134, [(576, 499, 1344, 614)], '', 'The fix plan pops out: one line per fix.', 2.5),
    ('', 140, [(749, 799, 1029, 933), (749, 584, 1029, 719), (384, 584, 672, 719)], 'Fixed.', 'Warnings clear one by one; each flagged card settles back.', 3),
    ('10  THE WHOLE SYSTEM', 150, [], 'Your whole system. At a glance.', 'Slow pull-back; the screen settles centre and holds still.', 4),
    ('END', None, [], 'Plovane Atlas|Know what your AI built.', 'Screen fades; name and line hold on black.', 3.5),
]


def grab(t):
    p = os.path.join(OUT, f'frame_{t}.png')
    if not os.path.exists(p):
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-ss', str(t), '-i', SRC, '-frames:v', '1', p], check=True)
    return Image.open(p).convert('RGB')


def text_card(lines, w, h, code_bg=False):
    im = Image.new('RGB', (w, h), (0, 0, 0))
    if code_bg:
        c = grab(78).crop((0, 300, 1920, 1100)).resize((w, int(w * 800 / 1920))).filter(ImageFilter.GaussianBlur(5))
        im.paste(Image.blend(Image.new('RGB', c.size), c, 0.35), (0, (h - c.height) // 2))
    d = ImageDraw.Draw(im); parts = []
    for i, s in enumerate(lines.split('|')):
        parts += [(i, x) for x in wrap(d, s, F(46 if i == 0 else 30, 'Bold' if i == 0 else 'Medium'), w - 80)]
    for k, (i, s) in enumerate(parts):
        f = F(46 if i == 0 else 30, 'Bold' if i == 0 else 'Medium'); col = WHITE if i == 0 else GOLD
        b = d.textbbox((0, 0), s, font=f); y = h / 2 - (len(parts) - 1) * 32 + k * 64
        d.text(((w - (b[2] - b[0])) / 2, y - (b[3] - b[1]) / 2 - b[1]), s, font=f, fill=col)
    return im


def wrap(d, s, f, width):
    out, cur = [], ''
    for w in s.split():
        if d.textlength((cur + ' ' + w).strip(), font=f) > width and cur: out.append(cur); cur = w
        else: cur = (cur + ' ' + w).strip()
    return out + ([cur] if cur else [])


PW, PH = 720, 450           # frame size in a panel
CW, CH = PW + 40, PH + 250  # panel cell
COLS = 3
pages = [PANELS[i:i + 9] for i in range(0, len(PANELS), 9)]
start = 0.0; n = 0
for pi, page in enumerate(pages):
    rows = (len(page) + COLS - 1) // COLS
    sheet = Image.new('RGB', (COLS * CW + 80, rows * CH + 190), BG); d = ImageDraw.Draw(sheet)
    d.text((40, 40), 'Plovane Atlas  ·  storyboard', font=F(44, 'Bold'), fill=WHITE)
    d.text((40, 100), f'Page {pi + 1} of {len(pages)}   ·   real frames from the Northstar demo recording   ·   gold box = the part that pops out of the screen',
           font=F(24, 'Medium'), fill=GREY)
    for k, (title, t, boxes, onscreen, motion, secs) in enumerate(page):
        n += 1; x0 = 40 + (k % COLS) * CW; y0 = 170 + (k // COLS) * CH
        if t is None:
            img = text_card(onscreen, PW, PH, code_bg=(n == 2))
        else:
            fr = grab(t); dr = ImageDraw.Draw(fr)
            for b in boxes:
                for o in range(6): dr.rectangle((b[0] - o, b[1] - o, b[2] + o, b[3] + o), outline=GOLD)
            img = fr.resize((PW, PH), Image.LANCZOS)
        sheet.paste(img, (x0, y0 + 46))
        d.rectangle((x0, y0 + 46, x0 + PW - 1, y0 + 46 + PH - 1), outline=(45, 46, 52), width=2)
        d.text((x0, y0), f'{n:02d}', font=F(30, 'Bold'), fill=GOLD)
        d.text((x0 + 56, y0 + 4), title or '', font=F(24, 'Bold'), fill=WHITE)
        tc = f'{int(start // 60)}:{start % 60:04.1f} – {int((start + secs) // 60)}:{(start + secs) % 60:04.1f}'
        b = d.textbbox((0, 0), tc, font=F(22, 'Medium')); d.text((x0 + PW - (b[2] - b[0]), y0 + 6), tc, font=F(22, 'Medium'), fill=GREY)
        y = y0 + 46 + PH + 18
        if onscreen:
            d.text((x0, y), 'ON SCREEN', font=F(18, 'Bold'), fill=GOLD); y += 26
            for line in wrap(d, '“' + onscreen.replace('|', ' / ') + '”', F(24, 'SemiBold'), PW):
                d.text((x0, y), line, font=F(24, 'SemiBold'), fill=WHITE); y += 32
            y += 8
        d.text((x0, y), 'MOTION', font=F(18, 'Bold'), fill=GOLD); y += 26
        for line in wrap(d, motion, F(22, 'Regular'), PW):
            d.text((x0, y), line, font=F(22, 'Regular'), fill=GREY); y += 29
        if t is not None:
            d.text((x0, y + 6), f'source: recording at {t} s', font=F(18, 'Regular'), fill=(100, 102, 110))
        start += secs
    sheet.save(os.path.join(OUT, f'storyboard_p{pi + 1}.png'), optimize=True)
print('total length', round(start, 1), 's;', n, 'panels')
