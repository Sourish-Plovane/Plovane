"""Atlas bot icon concepts, drawn in the Plovane logo's language: one thick gold line, round ends, ring nodes at the
ends of paths. Writes transparent 1024px PNGs + a comparison sheet.
usage: python atlas_icon.py <out_dir>
"""
import os, sys
from PIL import Image, ImageDraw, ImageFont

OUT = sys.argv[1]; os.makedirs(OUT, exist_ok=True)
S = 2048                       # draw at 2x, downsample to 1024
LW = 104                       # stroke width at 2x (~5% of size, like the logo)
GOLD_HI, GOLD_LO = (247, 210, 120), (205, 150, 52)


def gradient_fill(mask):
    """Fill a mask with a diagonal gold gradient, like the logo's metal."""
    g = Image.linear_gradient('L').rotate(-35, expand=False).resize((S, S))
    hi = Image.new('RGB', (S, S), GOLD_HI); lo = Image.new('RGB', (S, S), GOLD_LO)
    col = Image.composite(lo, hi, g)
    im = col.convert('RGBA'); im.putalpha(mask)
    return im.resize((1024, 1024), Image.LANCZOS)


class Pen:
    def __init__(self): self.m = Image.new('L', (S, S), 0); self.d = ImageDraw.Draw(self.m)
    def dot(self, p, r=LW / 2): self.d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=255)
    def line(self, pts, closed=False):
        pts = [tuple(map(float, p)) for p in pts] + ([tuple(map(float, pts[0]))] if closed else [])
        self.d.line(pts, fill=255, width=LW, joint='curve')
        for p in pts: self.dot(p)
    def ring(self, c, r):    # node ring, same as the logo's line ends; r = radius to the middle of the stroke
        R = r + LW / 2; self.d.ellipse((c[0] - R, c[1] - R, c[0] + R, c[1] + R), outline=255, width=LW)
    def star(self, c, r):    # small solid 4-point sparkle = "AI"
        k = r * 0.28
        self.d.polygon([(c[0], c[1] - r), (c[0] + k, c[1] - k), (c[0] + r, c[1]), (c[0] + k, c[1] + k),
                        (c[0], c[1] + r), (c[0] - k, c[1] + k), (c[0] - r, c[1]), (c[0] - k, c[1] - k)], fill=255)


def concept_map():
    """A: folded map, a route runs across it from node to node."""
    p = Pen()
    xs = [330, 760, 1290, 1720]; top = [520, 390, 520, 390]; bot = [1620, 1490, 1620, 1490]
    p.line([(xs[0], top[0]), (xs[1], top[1]), (xs[2], top[2]), (xs[3], top[3]),
            (xs[3], bot[3]), (xs[2], bot[2]), (xs[1], bot[1]), (xs[0], bot[0])], closed=True)
    p.line([(xs[1], top[1]), (xs[1], bot[1])]); p.line([(xs[2], top[2]), (xs[2], bot[2])])
    p.line([(560, 1270), (900, 1060), (1130, 1210), (1450, 905)])
    p.ring((470, 1330), 110); p.ring((1530, 830), 110)
    p.star((1700, 210), 150)
    return p.m


def concept_bot():
    """B: a friendly bot head; its eyes are the logo's ring nodes, its mouth is a little route."""
    p = Pen()
    p.d.rounded_rectangle((380, 620, 1668, 1700), radius=230, outline=255, width=LW)
    p.line([(1024, 620), (1024, 470)]); p.ring((1024, 330), 120)
    p.ring((770, 1040), 125); p.ring((1278, 1040), 125)
    p.line([(800, 1400), (1024, 1490), (1248, 1400)])
    p.line([(380, 1060), (250, 1060)]); p.line([(1668, 1060), (1798, 1060)])
    return p.m


def concept_mapbot():
    """C: Atlas = a bot whose head is a folded map. Ring-node eyes, an antenna that ends in a node, a route for a mouth."""
    p = Pen()
    xs = [400, 830, 1218, 1648]; top = [720, 620, 720, 620]; bot = [1660, 1760, 1660, 1760]
    p.line([(xs[0], top[0]), (xs[1], top[1]), (xs[2], top[2]), (xs[3], top[3]),
            (xs[3], bot[3]), (xs[2], bot[2]), (xs[1], bot[1]), (xs[0], bot[0])], closed=True)
    p.line([(xs[1], top[1]), (xs[1], top[1] + 120)]); p.line([(xs[2], top[2]), (xs[2], top[2] + 120)])
    p.line([(xs[1], bot[1]), (xs[1], bot[1] - 120)]); p.line([(xs[2], bot[2]), (xs[2], bot[2] - 120)])
    p.ring((640, 1120), 125); p.ring((1408, 1120), 125)
    p.line([(830, 1420), (1024, 1500), (1218, 1420)])
    p.line([(1024, 670), (1024, 500), (1180, 380)]); p.ring((1290, 300), 120)
    p.star((560, 330), 130)
    return p.m


CONCEPTS = [('A_map', 'A  ·  Folded map', 'A route across a folded map, node to node. Says "map" fastest; the sparkle says AI.', concept_map),
            ('B_bot', 'B  ·  Bot head', 'A friendly agent face. Eyes are the logo\'s ring nodes; the mouth is a small route.', concept_bot),
            ('C_mapbot', 'C  ·  Map bot  (recommended)', 'The bot\'s head is a folded map: the map and the agent that draws it, in one mark.', concept_mapbot)]

F = lambda s, w='SemiBold': ImageFont.truetype(f'/usr/share/fonts/opentype/inter/Inter-{w}.otf', s)
sheet = Image.new('RGB', (3 * 620 + 80, 1060), (255, 255, 255)); d = ImageDraw.Draw(sheet)
d.text((40, 36), 'Atlas bot icon  ·  3 concepts', font=F(44, 'Bold'), fill=(17, 17, 20))
d.text((40, 96), 'Same line language as the Plovane logo: one gold stroke, round ends, ring nodes.', font=F(24, 'Medium'), fill=(110, 112, 120))
for i, (key, title, desc, fn) in enumerate(CONCEPTS):
    icon = gradient_fill(fn()); icon.save(os.path.join(OUT, f'atlas_icon_{key}.png'))
    x = 40 + i * 620
    d.rounded_rectangle((x, 160, x + 580, 740), 36, fill=(247, 247, 249))
    sheet.paste(icon.resize((440, 440), Image.LANCZOS), (x + 70, 230), icon.resize((440, 440), Image.LANCZOS))
    dark = Image.new('RGB', (130, 130), (24, 24, 28)); sheet.paste(dark, (x + 430, 590))
    small = icon.resize((96, 96), Image.LANCZOS); sheet.paste(small, (x + 447, 607), small)
    d.text((x, 770), title, font=F(30, 'Bold'), fill=(17, 17, 20))
    words, line, y = desc.split(), '', 820
    for w in words:
        if d.textlength(line + ' ' + w, font=F(23, 'Regular')) > 570: d.text((x, y), line.strip(), font=F(23, 'Regular'), fill=(90, 92, 100)); line, y = w, y + 32
        else: line += ' ' + w
    d.text((x, y), line.strip(), font=F(23, 'Regular'), fill=(90, 92, 100))
sheet.save(os.path.join(OUT, 'atlas_icon_concepts.png'))
print('wrote', OUT)
