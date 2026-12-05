"""Atlas mascot: a cute blue bot. Rounded head, white face screen, big sparkly eyes, rosy cheeks, a little smile,
and an antenna topped with a map pin (Atlas draws the map). Writes a transparent 1024px PNG + a preview on white/dark.
usage: python atlas_mascot.py <out.png>
"""
import sys
from PIL import Image, ImageDraw, ImageFilter

OUT = sys.argv[1]
S = 4096; k = S / 1024                                           # draw at 4x, downsample
BLUE_HI, BLUE_LO, NAVY = (110, 170, 255), (52, 112, 240), (22, 34, 74)
c = lambda *v: tuple(x * k for x in v)


def vgrad(box, top, bot):
    x0, y0, x1, y1 = [int(v) for v in box]; g = Image.linear_gradient('L').resize((x1 - x0, y1 - y0))
    return Image.composite(Image.new('RGB', g.size, bot), Image.new('RGB', g.size, top), g)


def shape(fn):
    m = Image.new('L', (S, S), 0); fn(ImageDraw.Draw(m)); return m


im = Image.new('RGBA', (S, S), (0, 0, 0, 0))
def paint(mask, fill):
    """Lay a colour (or an RGBA layer) through a soft mask, keeping colour at the soft edges (no dark fringes)."""
    layer = Image.new('RGBA', (S, S), fill) if isinstance(fill, tuple) else fill.copy()
    a = layer.getchannel('A'); a = Image.composite(a, Image.new('L', (S, S), 0), mask)
    from PIL import ImageChops; a = ImageChops.multiply(layer.getchannel('A'), mask)
    layer.putalpha(a); im.alpha_composite(layer)
def grad_layer(box, top, bot):
    L = Image.new('RGBA', (S, S), (0, 0, 0, 0)); L.paste(vgrad(box, top, bot).convert('RGBA'), (int(box[0]), int(box[1]))); return L

# antenna stem + map pin on top
paint(shape(lambda d: d.rounded_rectangle(c(497, 200, 527, 330), radius=15 * k, fill=255)), (80, 140, 250, 255))
pin = shape(lambda d: (d.ellipse(c(432, 70, 592, 230), fill=255), d.polygon([c(448.4, 198.5), c(575.6, 198.5), c(512, 282)], fill=255)))
paint(pin, grad_layer(c(432, 70, 592, 280), (255, 140, 150), (240, 90, 110)))
paint(shape(lambda d: d.ellipse(c(484, 122, 540, 178), fill=255)), (255, 255, 255, 255))
# ears
for x in (150, 806):
    paint(shape(lambda d, x=x: d.rounded_rectangle(c(x, 520, x + 68, 700), radius=34 * k, fill=255)), (60, 120, 235, 255))
# head
head_box = c(190, 300, 834, 900)
paint(shape(lambda d: d.rounded_rectangle(head_box, radius=230 * k, fill=255)), grad_layer(head_box, BLUE_HI, BLUE_LO))
# soft top highlight on the head
hl = shape(lambda d: d.rounded_rectangle(c(280, 330, 600, 380), radius=25 * k, fill=255)).filter(ImageFilter.GaussianBlur(8 * k))
paint(hl.point(lambda v: v * 0.45), (255, 255, 255, 255))
# face screen
paint(shape(lambda d: d.rounded_rectangle(c(260, 420, 764, 830), radius=170 * k, fill=255)), (248, 251, 255, 255))
# eyes with sparkles
for x in (395, 629):
    paint(shape(lambda d, x=x: d.ellipse(c(x - 58, 540, x + 58, 680), fill=255)), NAVY + (255,))
    paint(shape(lambda d, x=x: d.ellipse(c(x - 30, 560, x + 6, 598), fill=255)), (255, 255, 255, 255))
    paint(shape(lambda d, x=x: d.ellipse(c(x + 14, 625, x + 32, 643), fill=255)), (255, 255, 255, 255))
# cheeks
for x in (325, 699):
    paint(shape(lambda d, x=x: d.ellipse(c(x - 46, 680, x + 46, 728), fill=255)).filter(ImageFilter.GaussianBlur(3 * k)), (255, 150, 170, 200))
# smile
paint(shape(lambda d: d.arc(c(462, 660, 562, 750), 20, 160, fill=255, width=int(16 * k))), NAVY + (255,))
import math
for ang in (20, 160):   # round the smile's ends
    x = 512 + 42 * math.cos(math.radians(ang)); y = 705 + 37 * math.sin(math.radians(ang))
    paint(shape(lambda d, x=x, y=y: d.ellipse(c(x - 8, y - 8, x + 8, y + 8), fill=255)), NAVY + (255,))

im = im.resize((1024, 1024), Image.LANCZOS); im.save(OUT)
prev = Image.new('RGB', (2048 + 60, 1024 + 40), (255, 255, 255)); prev.paste(im, (20, 20), im)
dk = Image.new('RGB', (1024, 1024), (24, 24, 28)); prev.paste(dk, (1064, 20)); prev.paste(im, (1064, 20), im)
prev.save(OUT.replace('.png', '_preview.png')); print('wrote', OUT)
