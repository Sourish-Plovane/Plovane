"""v5 end map: a big system (hundreds of services in fourteen domains) that stays readable. The camera starts on the whole
map, zooms into one domain, where the dots become named services, and then into one service, which opens into its files,
with tests and owners. Semantic zoom: each level shows only what can be read at that size. 2D (PIL), white like the app.
map_frame(u, L) -> float RGB (RH, RW, 3).   python mapscene.py 0.5,3,6.5  -> render/map_*.png
"""
import math, os, sys
import numpy as np
from PIL import Image, ImageDraw
import film3 as F
from film3 import smooth, seg, RW, RH, SS
from film2 import FD, FT, MONO

rng = np.random.default_rng(11)
DOMAINS = ['payments', 'identity', 'search', 'checkout', 'messaging', 'billing', 'catalog', 'analytics',
           'media', 'risk', 'notifications', 'inventory', 'ml-platform', 'storage']
PAL = [(86, 120, 220), (64, 160, 140), (210, 130, 60), (150, 100, 200), (200, 80, 110), (90, 150, 200), (120, 150, 70),
       (180, 110, 160), (70, 130, 170), (200, 100, 70), (110, 110, 190), (60, 150, 110), (170, 120, 60), (100, 120, 140)]
SVC = {'payments': ['ledger-api', 'charge-worker', 'refunds', 'fx-rates', 'payouts', 'disputes', 'card-vault', 'webhooks',
                    'settlement', 'invoices', 'tax-calc', 'fraud-score', 'reconcile', 'wallets', 'limits', 'receipts']}
# domains on a loose ring of rings; payments near the middle-left
cen = []
for i, d in enumerate(DOMAINS):
    a = i / len(DOMAINS) * 2 * math.pi + 0.3; r = 520 if i % 2 else 900
    cen.append(np.array([math.cos(a) * r * 1.35, math.sin(a) * r * 0.85]))
cen[0] = np.array([-260.0, -40.0])
nodes = []                                                           # (x, y, domain index, name, size)
for i, d in enumerate(DOMAINS):
    names = SVC.get(d) or [f'{d}-{k:02d}' for k in range(int(rng.integers(22, 44)))]
    n = len(names) if d in SVC else len(names)
    for k in range(n):
        a = k * 2.39996; r = 26 * math.sqrt(k + 1) * (1.25 if d in SVC else 1.0)
        nodes.append((cen[i][0] + math.cos(a) * r, cen[i][1] + math.sin(a) * r, i, names[k], 5 + rng.random() * 4))
P = np.array([(x, y) for x, y, *_ in nodes]); DI = np.array([n[2] for n in nodes])
edges = []
for j in range(len(nodes)):
    same = np.where(DI == DI[j])[0]
    for t in rng.choice(same, 2): edges.append((j, int(t)))
    if rng.random() < 0.12: edges.append((j, int(rng.integers(len(nodes)))))
HERO = next(j for j, n in enumerate(nodes) if n[3] == 'ledger-api')
FILES = [('src/ledger/post.py', 'post_entry · balance_check', '✓ 14 tests', 'payments team'),
         ('src/ledger/accounts.py', 'open · close · freeze', '✓ 9 tests', 'payments team'),
         ('src/ledger/fx.py', 'convert · cache_rates', '✓ 6 tests', 'fx-rates'),
         ('src/api/routes.py', 'POST /entries · GET /balance', '✓ 11 tests', 'agent: read only'),
         ('src/db/migrations/', '42 migrations', '✓ applied', 'payments team')]

def cam(u):
    """camera centre (world) and scale (px per world unit at 1920 wide)"""
    s0, s1, s2 = 0.42, 2.1, 9.0
    c0, c1, c2 = np.array([0.0, 0.0]), cen[0], P[HERO] + np.array([0.0, 6.0])
    k1 = smooth(seg(u, 1.9, 3.6)); k2 = smooth(seg(u, 4.4, 6.0))
    ls = math.log(s0) + (math.log(s1) - math.log(s0)) * k1 + (math.log(s2) - math.log(s1)) * k2
    s = math.exp(ls)
    # keep the target still on screen while zooming: interpolate in the zoom's own measure
    w1 = (s - s0) / (s1 - s0) if s <= s1 else 1.0; w2 = 0.0 if s <= s1 else (s - s1) / (s2 - s1)
    c = c0 + (c1 - c0) * min(1, max(0, w1)); c = c + (c2 - c1) * min(1, max(0, w2))
    return c, s

def map_frame(u, L, white=True):
    c, s = cam(u); k = SS * s
    im = Image.new('RGB', (RW, RH), (250, 250, 252)); dr = ImageDraw.Draw(im, 'RGBA')
    def xy(p): return ((p[0] - c[0]) * k + RW / 2, (p[1] - c[1]) * k + RH / 2)
    a_edge = int(60 * (1 - 0.8 * smooth(seg(s, 4, 9))))
    for a, b in edges:
        pa, pb = xy(P[a]), xy(P[b])
        if max(pa[0], pb[0]) < -50 or min(pa[0], pb[0]) > RW + 50 or max(pa[1], pb[1]) < -50 or min(pa[1], pb[1]) > RH + 50: continue
        dr.line([pa, pb], fill=(120, 125, 140, a_edge), width=max(1, int(0.6 * k)) if s < 3 else max(1, int(SS * 1.5)))
    show_names = smooth(seg(s, 1.4, 2.0))
    hero_card = smooth(seg(s, 4.5, 8.0))
    for j, (x, y, di, name, sz) in enumerate(nodes):
        px, py = xy((x, y))
        if not (-300 < px < RW + 300 and -200 < py < RH + 200): continue
        col = PAL[di]
        if show_names > 0 and DOMAINS[di] == 'payments':
            # a domain's dots become small labelled cards
            w, h = 64 * k, 18 * k
            if j == HERO and hero_card > 0: continue
            al = int(255 * show_names * (1 - smooth(seg(hero_card, 0.0, 0.5))))
            if al <= 0: continue
            dr.rounded_rectangle([px - w / 2, py - h / 2, px + w / 2, py + h / 2], radius=4 * k, fill=(255, 255, 255, al), outline=col + (al,), width=max(1, int(0.8 * k)))
            if 7 * k > 9: dr.text((px, py), name, font=FT(7.5 * k, 'Medium'), fill=(40, 44, 56, al), anchor='mm')
        else:
            r = max(SS * 2.2, sz * k * 0.5)
            dr.ellipse([px - r, py - r, px + r, py + r], fill=col + (235,))
    # domain names (overview)
    a_dom = int(255 * (1 - smooth(seg(s, 0.9, 1.6))))
    if a_dom > 0:
        for i, d in enumerate(DOMAINS):
            px, py = xy(cen[i] + np.array([0, -175 if d != 'payments' else -205]))
            dr.text((px, py), d, font=FD(30 * SS), fill=(30, 34, 46, a_dom), anchor='mm')
    # the hero service opens into its files
    if hero_card > 0:
        px, py = xy(P[HERO])
        w = (64 + (150 - 64) * hero_card) * k; h = (18 + (52 - 18) * hero_card) * k
        x0, y0 = px - w / 2, py - h / 2
        dr.rounded_rectangle([x0, y0, x0 + w, y0 + h], radius=5 * k, fill=(255, 255, 255, 255), outline=PAL[0] + (255,), width=max(2, int(0.5 * k)))
        f = k / 9.0                                                 # 1 at full zoom (px per "card unit" * SS)
        dr.text((x0 + 26 * f * SS / SS * 1, y0 + 20 * f), 'ledger-api', font=FD(38 * f), fill=(25, 28, 38))
        dr.text((x0 + w - 26 * f, y0 + 30 * f), 'payments · 4 callers · p99 0.18 s', font=FT(20 * f), fill=(110, 115, 130), anchor='ra')
        al = int(255 * smooth(seg(hero_card, 0.55, 1.0)))
        for i, (fn, what, tst, own) in enumerate(FILES):
            yy = y0 + (88 + i * 64) * f
            dr.line([(x0 + 26 * f, yy - 12 * f), (x0 + w - 26 * f, yy - 12 * f)], fill=(225, 228, 236, al), width=max(1, int(1.5 * f)))
            dr.text((x0 + 26 * f, yy + 4 * f), fn, font=MONO(24 * f), fill=(30, 34, 46, al))
            dr.text((x0 + 26 * f, yy + 34 * f), what, font=FT(18 * f), fill=(120, 125, 140, al))
            dr.text((x0 + w - 330 * f, yy + 8 * f), tst, font=FT(20 * f, 'SemiBold'), fill=(40, 150, 90, al))
            dr.text((x0 + w - 26 * f, yy + 8 * f), own, font=FT(18 * f), fill=(120, 125, 140, al), anchor='ra')
    cv = np.asarray(im).astype(np.float32) / 255
    w_ = (1 - smooth(seg(u, 0, 0.35))) if white else 0.0; cv = cv * (1 - w_) + w_
    F.words(cv, u, [('Hundreds', False, 0.4), ('of', False, 0.55), ('services.', True, 0.7)], 980, size=72, t_out=3.4)
    F.words(cv, u, [('Still', False, 5.9), ('clear.', True, 6.05)], 980, size=84, t_out=L - 0.25)
    return cv

if __name__ == '__main__':
    os.makedirs(os.path.join(F.HERE, 'render'), exist_ok=True)
    for s_ in sys.argv[1].split(','):
        cv = map_frame(float(s_), 7.92); out = (np.clip(cv, 0, 1) * 255).astype(np.uint8)
        Image.fromarray(out).resize((1920, 1080), Image.LANCZOS).save(os.path.join(F.HERE, 'render', f'map_{float(s_):04.1f}.png')); print(s_)
