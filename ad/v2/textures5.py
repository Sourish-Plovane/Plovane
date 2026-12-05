"""Screen textures for the v5 Blender scenes.
  python textures5.py startups   -> assets/startups/s_XX.png   (product screens for the projects scene; fictional startups)
  python textures5.py dcmap      -> render/dcmap.mp4            (the Plovane code map that floats in the data center; black = clear)
"""
import math, os, random, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
def FT(s, w='Medium'):
    for p in (f'/usr/share/fonts/opentype/inter/Inter-{w}.otf', f'/usr/share/fonts/truetype/inter/Inter-{w}.ttf'):
        if os.path.exists(p): return ImageFont.truetype(p, s)
    return ImageFont.load_default()
def MONO(s):
    p = '/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Regular.ttf'
    return ImageFont.truetype(p, s) if os.path.exists(p) else FT(s)
PURPLE = (124, 92, 255); GREEN = (40, 190, 120); RED = (240, 84, 84); AMBER = (245, 166, 35); BLUE = (60, 140, 250)

# ------------------------------------------------------------------------------------------------- startup screens
STARTUPS = [  # (name, what it does, template, accent)  - all fictional
    ('Orbitwatch', 'Satellite imagery, every hour', 'globe', BLUE), ('Fleetmind', 'Warehouse robots', 'robots', GREEN),
    ('Helix Lab', 'Protein design', 'helix', PURPLE), ('Gridwise', 'Energy trading', 'chart', AMBER),
    ('Ledgerline', 'Payments for platforms', 'table', PURPLE), ('Cartwheel', 'Marketplace', 'cards', (236, 90, 140)),
    ('Pulse', 'Patient monitoring', 'ecg', RED), ('Skyroute', 'Drone delivery', 'map', BLUE),
    ('Tutorly', 'An AI tutor', 'chat', GREEN), ('Farmlens', 'Crop analytics', 'heat', GREEN),
    ('Quanta', 'GPU cloud', 'bars', PURPLE), ('Voicebox', 'Speech AI', 'wave', (236, 90, 140)),
    ('Harbor', 'Freight logistics', 'map', AMBER), ('Spark', 'EV charging network', 'globe', GREEN),
    ('Cutroom', 'Video editing', 'timeline', AMBER), ('Kitchen OS', 'Restaurant orders', 'cards', RED),
    ('Atlas Bio', 'Lab automation', 'robots', BLUE), ('Northwind', 'Climate risk', 'heat', BLUE),
    ('Ferry', 'Travel booking', 'table', BLUE), ('Signal', 'Fraud detection', 'chart', RED),
    ('Nimbus', 'Weather models', 'wave', BLUE), ('Courtside', 'Sports analytics', 'bars', AMBER),
    ('Forge', 'Factory digital twin', 'robots', AMBER), ('Mosaic', 'Design tool', 'cards', PURPLE),
]

def startup(i, W=1280, H=800):
    name, what, tpl, acc = STARTUPS[i]; r = random.Random(i * 7 + 1); dark = i % 3 == 1
    bg, fg, sub, card, line = ((16, 18, 26), (236, 238, 246), (140, 146, 166), (28, 31, 42), (44, 48, 64)) if dark else \
                              ((248, 248, 252), (22, 24, 34), (120, 124, 140), (255, 255, 255), (228, 230, 238))
    im = Image.new('RGB', (W, H), bg); d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 64), fill=card); d.line((0, 64, W, 64), fill=line, width=2)
    d.rounded_rectangle((24, 18, 52, 46), 8, fill=acc); d.text((66, 32), name, font=FT(24, 'SemiBold'), fill=fg, anchor='lm')
    d.text((66 + d.textlength(name, font=FT(24, 'SemiBold')) + 16, 33), what, font=FT(18), fill=sub, anchor='lm')
    pill = 'built with Plovane'; pw = d.textlength(pill, font=FT(15, 'SemiBold')) + 40
    d.rounded_rectangle((W - 24 - pw, 18, W - 24, 46), 14, fill=(*PURPLE,) if not dark else (60, 48, 130)); d.ellipse((W - 14 - pw, 28, W - 6 - pw, 36), fill=(255, 255, 255))
    d.text((W - 24 - pw / 2 + 8, 32), pill, font=FT(15, 'SemiBold'), fill=(255, 255, 255), anchor='mm')
    # side stats
    for k in range(3):
        y0 = 92 + k * 150; d.rounded_rectangle((24, y0, 300, y0 + 130), 16, fill=card, outline=line, width=2)
        lab = ['Active', 'Uptime', 'Agents'][k]; val = [f'{r.randint(12, 980)}k', f'{r.uniform(99.5, 99.99):.2f}%', str(r.randint(8, 64))][k]
        d.text((44, y0 + 32), lab, font=FT(17), fill=sub, anchor='lm'); d.text((44, y0 + 82), val, font=FT(40, 'SemiBold'), fill=fg, anchor='lm')
    d.rounded_rectangle((24, 552, 300, H - 24), 16, fill=card, outline=line, width=2)
    for k in range(4):
        y = 590 + k * 40; ok = r.random() > 0.12
        d.ellipse((44, y - 6, 56, y + 6), fill=GREEN if ok else AMBER)
        d.text((68, y), ['api', 'workers', 'tests', 'deploy'][k], font=FT(17), fill=fg, anchor='lm')
        d.text((280, y), 'passing' if ok else 'review', font=FT(15), fill=sub, anchor='rm')
    X0, Y0, X1, Y1 = 324, 92, W - 24, H - 24
    d.rounded_rectangle((X0, Y0, X1, Y1), 18, fill=card, outline=line, width=2)
    cx, cy, w, h = (X0 + X1) / 2, (Y0 + Y1) / 2, X1 - X0, Y1 - Y0
    if tpl == 'chart' or tpl == 'ecg':
        for g in range(5): y = Y0 + 60 + g * (h - 100) / 4; d.line((X0 + 40, y, X1 - 30, y), fill=line, width=1)
        pts = []; v = 0.5
        for k in range(120):
            x = X0 + 40 + k * (w - 70) / 119
            if tpl == 'ecg': v = 0.55 - (0.35 if k % 24 == 10 else 0) + (0.18 if k % 24 == 11 else 0) + r.uniform(-0.01, 0.01)
            else: v = min(0.9, max(0.1, v + r.uniform(-0.05, 0.055)))
            pts.append((x, Y0 + 40 + (1 - v) * (h - 80)))
        if tpl == 'chart': d.polygon(pts + [(pts[-1][0], Y1 - 30), (pts[0][0], Y1 - 30)], fill=tuple(int(c * 0.18 + b * 0.82) for c, b in zip(acc, card)))
        d.line(pts, fill=acc, width=4, joint='curve')
    elif tpl in ('globe',):
        R = h * 0.38; d.ellipse((cx - R, cy - R, cx + R, cy + R), outline=line, width=3)
        for k in range(1, 6): rr = R * math.cos(k * math.pi / 12); d.ellipse((cx - rr, cy - R, cx + rr, cy + R), outline=line, width=1)
        for k in range(1, 6): yy = R * math.sin((k - 3) * math.pi / 7); ww = math.sqrt(max(0, R * R - yy * yy)); d.line((cx - ww, cy + yy, cx + ww, cy + yy), fill=line, width=1)
        for k in range(60):
            a = r.uniform(0, 6.28); b = r.uniform(-1.2, 1.2); x = cx + R * math.cos(b) * math.sin(a); y = cy + R * math.sin(b) * 0.95
            if math.cos(a) > -0.2: d.ellipse((x - 4, y - 4, x + 4, y + 4), fill=acc)
        d.ellipse((cx - R * 1.35, cy - R * 0.4, cx + R * 1.35, cy + R * 0.4), outline=acc, width=2)
    elif tpl in ('map', 'heat'):
        for gx in range(int(X0 + 30), int(X1 - 20), 40): d.line((gx, Y0 + 20, gx, Y1 - 20), fill=line)
        for gy in range(int(Y0 + 20), int(Y1 - 20), 40): d.line((X0 + 30, gy, X1 - 20, gy), fill=line)
        if tpl == 'heat':
            for gx in range(int(X0 + 30), int(X1 - 60), 40):
                for gy in range(int(Y0 + 20), int(Y1 - 60), 40):
                    v = 0.5 + 0.5 * math.sin(gx * 0.011 + i) * math.cos(gy * 0.013)
                    col = tuple(int(c * v + b * (1 - v)) for c, b in zip(acc, card)); d.rectangle((gx + 2, gy + 2, gx + 38, gy + 38), fill=col)
        else:
            nodes = sorted((r.uniform(X0 + 60, X1 - 60), r.uniform(Y0 + 60, Y1 - 60)) for _ in range(9))
            for a_, b_ in zip(nodes, nodes[1:]): d.line((a_, b_), fill=acc, width=4)
            for x, y in nodes: d.ellipse((x - 9, y - 9, x + 9, y + 9), fill=card, outline=acc, width=4)
    elif tpl == 'robots':
        for gx in range(int(X0 + 40), int(X1 - 40), 70):
            for gy in range(int(Y0 + 40), int(Y1 - 40), 70):
                d.rounded_rectangle((gx, gy, gx + 56, gy + 56), 8, outline=line, width=2)
                if r.random() < 0.3: d.rounded_rectangle((gx + 14, gy + 14, gx + 42, gy + 42), 6, fill=acc)
    elif tpl == 'helix':
        for k in range(46):
            x = X0 + 50 + k * (w - 100) / 45; a = k * 0.42; y1 = cy + math.sin(a) * h * 0.3; y2 = cy - math.sin(a) * h * 0.3
            d.line((x, y1, x, y2), fill=line, width=3); d.ellipse((x - 7, y1 - 7, x + 7, y1 + 7), fill=acc); d.ellipse((x - 7, y2 - 7, x + 7, y2 + 7), fill=PURPLE if acc != PURPLE else BLUE)
    elif tpl == 'bars':
        n = 16
        for k in range(n):
            x = X0 + 50 + k * (w - 100) / n; v = r.uniform(0.25, 0.95); d.rounded_rectangle((x, Y1 - 40 - v * (h - 100), x + (w - 100) / n - 14, Y1 - 40), 6, fill=acc)
    elif tpl == 'wave':
        for k in range(160):
            x = X0 + 40 + k * (w - 80) / 159; a = abs(math.sin(k * 0.21) * math.sin(k * 0.047 + i)) * h * 0.38 + 4
            d.line((x, cy - a, x, cy + a), fill=acc, width=4)
    elif tpl == 'table':
        for k in range(10):
            y = Y0 + 40 + k * 56; d.line((X0 + 30, y + 40, X1 - 30, y + 40), fill=line)
            d.text((X0 + 40, y + 18), f'#{r.randint(10000, 99999)}', font=MONO(18), fill=fg, anchor='lm')
            d.text((X0 + 260, y + 18), r.choice(['Paid', 'Refunded', 'Pending', 'Paid', 'Paid']), font=FT(18), fill=sub, anchor='lm')
            d.text((X1 - 40, y + 18), f'${r.uniform(5, 900):,.2f}', font=FT(18, 'SemiBold'), fill=fg, anchor='rm')
    elif tpl == 'cards':
        for k in range(8):
            gx = X0 + 30 + (k % 4) * (w - 60) / 4; gy = Y0 + 30 + (k // 4) * (h - 60) / 2
            d.rounded_rectangle((gx, gy, gx + (w - 60) / 4 - 20, gy + (h - 60) / 2 - 20), 14, fill=bg, outline=line, width=2)
            d.rounded_rectangle((gx + 14, gy + 14, gx + (w - 60) / 4 - 34, gy + 170), 10, fill=tuple(int(c * 0.35 + b * 0.65) for c, b in zip(acc, card)))
            d.text((gx + 16, gy + 200), ['Lamp', 'Chair', 'Shoes', 'Bag', 'Desk', 'Plant', 'Mug', 'Coat'][k], font=FT(18, 'SemiBold'), fill=fg, anchor='lm')
    elif tpl == 'chat':
        msgs = [('What is a derivative?', True), ('The rate something changes. Want an example?', False), ('Yes, with a car.', True),
                ('Speed is the derivative of distance over time.', False)]
        y = Y0 + 40
        for m, me in msgs:
            tw = d.textlength(m, font=FT(20)) + 40; x0 = X1 - 30 - tw if me else X0 + 30
            d.rounded_rectangle((x0, y, x0 + tw, y + 52), 18, fill=acc if me else bg); d.text((x0 + 20, y + 26), m, font=FT(20), fill=(255, 255, 255) if me else fg, anchor='lm'); y += 76
    elif tpl == 'timeline':
        for k in range(4):
            y = Y0 + 60 + k * 120; x = X0 + 40
            while x < X1 - 80:
                ww = r.uniform(80, 260); d.rounded_rectangle((x, y, min(X1 - 40, x + ww), y + 90), 10, fill=[acc, PURPLE, BLUE, GREEN][k]); x += ww + 8
        d.line((cx, Y0 + 30, cx, Y1 - 30), fill=RED, width=3)
    return im

# ------------------------------------------------------------------------------------------------- the data-center code map
NODES = {  # name: (x, y) on a 1920 x 1080 canvas
    'api-gateway': (300, 260), 'auth': (300, 520), 'payments': (640, 260), 'refunds': (640, 520), 'ledger-db': (640, 800),
    'scheduler': (1000, 260), 'feature-store': (1000, 640), 'training-jobs': (1360, 260), 'gpu-pool-a': (1360, 520),
    'gpu-pool-b': (1360, 780), 'inference': (1680, 400), 'model-registry': (1680, 700)}
EDGES = [('api-gateway', 'auth'), ('api-gateway', 'payments'), ('payments', 'refunds'), ('refunds', 'ledger-db'), ('payments', 'ledger-db'),
         ('api-gateway', 'scheduler'), ('scheduler', 'training-jobs'), ('scheduler', 'feature-store'), ('feature-store', 'gpu-pool-a'),
         ('training-jobs', 'gpu-pool-a'), ('training-jobs', 'gpu-pool-b'), ('gpu-pool-a', 'inference'), ('gpu-pool-b', 'model-registry'),
         ('model-registry', 'inference'), ('ledger-db', 'feature-store')]
TRACE = ['inference', 'gpu-pool-a', 'feature-store']           # the failure, walked back to its cause
DC_LEN = 9.6

def sm(x): x = min(1, max(0, x)); return x * x * (3 - 2 * x)
def dcmap(t, W=1920, H=1080):
    im = Image.new('RGB', (W, H), (0, 0, 0)); d = ImageDraw.Draw(im)
    a_in = sm(t / 0.8)
    def C(c, a=1.0): return tuple(int(v * a * a_in) for v in c)
    d.text((80, 90), 'Plovane map  ·  hpc-cluster-east', font=FT(34, 'SemiBold'), fill=C((220, 226, 255)), anchor='lm')
    d.text((80, 140), '12 services  ·  4,096 GPUs  ·  live', font=FT(24), fill=C((140, 150, 190)), anchor='lm')
    bad = [sm((t - (2.2 + 0.7 * k)) / 0.4) for k in range(len(TRACE))]
    for k, (a, b) in enumerate(EDGES):
        p = sm((t - 0.3 - k * 0.06) / 0.6); (x0, y0), (x1, y1) = NODES[a], NODES[b]
        hot = a in TRACE and b in TRACE
        hb = min(bad[TRACE.index(a)], bad[TRACE.index(b)]) if hot else 0
        col = tuple(int(c0 * (1 - hb) + c1 * hb) for c0, c1 in zip((90, 110, 190), RED))
        d.line((x0, y0, x0 + (x1 - x0) * p, y0 + (y1 - y0) * p), fill=C(col), width=4 if not hot else 4 + int(4 * hb))
    for k, (n, (x, y)) in enumerate(NODES.items()):
        p = sm((t - 0.2 - k * 0.05) / 0.5)
        if p <= 0: continue
        b = bad[TRACE.index(n)] if n in TRACE else 0
        edge = tuple(int(c0 * (1 - b) + c1 * b) for c0, c1 in zip((150, 170, 255), RED))
        tw = d.textlength(n, font=FT(26, 'SemiBold')) + 56; w2 = tw / 2 * p
        d.rounded_rectangle((x - w2, y - 32, x + w2, y + 32), 16, fill=C((14, 16, 30), p), outline=C(edge, p), width=3 + int(3 * b))
        if p > 0.6: d.text((x, y), n, font=FT(26, 'SemiBold'), fill=C((235, 238, 255) if not b else (255, 200, 200), p), anchor='mm')
        if b > 0 and n == TRACE[0]: d.text((x, y - 62), '✗ p99 latency 4.8 s', font=FT(22, 'SemiBold'), fill=C(RED, b * (1 - sm((t - 7.2) / 0.5))), anchor='mm')
    rc = sm((t - 4.6) / 0.6)                                     # the cause, in plain English
    if rc > 0:
        bx0, by0 = 80, 868
        d.rounded_rectangle((bx0, by0, bx0 + 760, by0 + 190), 20, fill=(30, 10, 14), outline=C(RED, rc), width=3)
        d.text((bx0 + 30, by0 + 44), 'Root cause  ·  feature-store/loader.py:88', font=FT(26, 'SemiBold'), fill=C((255, 190, 190), rc), anchor='lm')
        d.text((bx0 + 30, by0 + 98), 'Reads the whole table on every batch.', font=FT(24), fill=C((235, 235, 245), rc), anchor='lm')
        d.text((bx0 + 30, by0 + 146), 'Fix: cache by shard  ·  agent ready', font=FT(24, 'SemiBold'), fill=C((130, 230, 170), rc), anchor='lm')
    fx = sm((t - 7.2) / 0.6)                                     # fixed: everything turns green
    if fx > 0:
        for n in TRACE:
            x, y = NODES[n]; tw = d.textlength(n, font=FT(26, 'SemiBold')) + 56
            d.rounded_rectangle((x - tw / 2, y - 32, x + tw / 2, y + 32), 16, fill=(14, 16, 30), outline=C(tuple(int(r_ * (1 - fx) + g * fx) for r_, g in zip(RED, GREEN))), width=5)
            d.text((x, y), n, font=FT(26, 'SemiBold'), fill=C((235, 238, 255)), anchor='mm')
        d.text((W - 80, 115), '✓ fixed  ·  p99 0.21 s', font=FT(30, 'SemiBold'), fill=C(GREEN, fx), anchor='rm')
    return im

if __name__ == '__main__':
    if sys.argv[1] == 'startups':
        out = os.path.join(HERE, 'assets', 'startups'); os.makedirs(out, exist_ok=True)
        for i in range(len(STARTUPS)): startup(i).save(os.path.join(out, f's_{i:02d}.png'))
        print('wrote', len(STARTUPS), out)
    else:
        n = int(DC_LEN * 30) + 1; out = os.path.join(HERE, 'render', 'dcmap.mp4')
        ff = subprocess.Popen(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '1920x1080', '-r', '30', '-i', '-',
                               '-c:v', 'libx264', '-crf', '12', '-pix_fmt', 'yuv420p', out], stdin=subprocess.PIPE)
        for k in range(n): ff.stdin.write(dcmap(k / 30).tobytes())
        ff.stdin.close(); ff.wait(); print('wrote', out)
