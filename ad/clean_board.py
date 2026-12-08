"""Redraw the board's architecture diagram cleanly, from the app's own data.

The app's screenshot has arrow labels that overlap the blocks and lines that are a pixel off straight. This draws the
same ten blocks, the same nine connections and the same labels, in the same places, but with straight right-angle
routes and labels that never touch a block. It is drawn into every board still (the overview and the closer stills)
in each still's own coordinates, so the camera moves line up exactly.

writes assets/film/clean_<tag>.png and assets/film/clean_paths.json (routes + label boxes, world css)
"""
import json, math, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__)); A = os.path.join(HERE, 'assets', 'film')
LV = {d['tag']: d for d in json.load(open(os.path.join(A, 'levels.json')))}
DPR = 3
FONT = lambda s, w: ImageFont.truetype(f'/usr/share/fonts/opentype/inter/Inter-{w}.otf', max(1, int(round(s))))

PANEL_BG = (30, 34, 41); CARD = (37, 41, 50); EDGE = (64, 69, 82)
NAME = (238, 240, 244); SUB = (146, 152, 164); LABEL = (206, 210, 218)
GREEN = (96, 190, 140); LAV = (170, 162, 204)
ERASE = (189, 238, 1251, 613)                       # the diagram area inside the panel (world css), below its subtitle


def box(name):
    for b in LV['B0']['boxes']:
        if (b.get('name') or '').strip().startswith(name): return b
    raise KeyError(name)


NAMES = ['Eval harness', 'Fine-tune', 'Ingestion', 'Web app', 'Model registry', 'API gateway', 'Inference', 'Retriever', 'Model API', 'Vector DB']
KIND = {'Model registry': 'database', 'Vector DB': 'database', 'Model API': 'outside system'}
R = lambda n: box(n)['x'] + box(n)['w']; L = lambda n: box(n)['x']; T = lambda n: box(n)['y']; Bo = lambda n: box(n)['y'] + box(n)['h']
CX = lambda n: box(n)['x'] + box(n)['w'] / 2; CY = lambda n: box(n)['y'] + box(n)['h'] / 2

# the routes: (src, dst, kind, polyline in world css, label text, label centre, bridges on this line)
y9 = 522.0
ROUTES = [
    ('eval-harness', 'model-registry', 'database', [(R('Eval harness'), CY('Eval harness')), (CX('Model registry'), CY('Eval harness')), (CX('Model registry'), T('Model registry'))],
     'scores models', None),
    ('fine-tune', 'model-registry', 'database', [(R('Fine-tune'), CY('Model registry')), (L('Model registry'), CY('Model registry'))], 'registers\nmodels', None),
    ('model-registry', 'inference', 'calls', [(R('Model registry'), CY('Model registry')), (CX('Inference'), CY('Model registry')), (CX('Inference'), T('Inference'))],
     'serves the live model', None),
    ('api-gateway', 'inference', 'calls', [(R('API gateway'), CY('API gateway')), (CX('Inference'), CY('API gateway')), (CX('Inference'), Bo('Inference'))],
     'routes the question', 'below'),
    ('inference', 'retriever', 'calls', [(R('Inference'), CY('Inference')), (830, CY('Inference')), (830, CY('Retriever')), (L('Retriever'), CY('Retriever'))],
     'finds\npassages', 'fork-up'),
    ('inference', 'model-api', 'external', [(R('Inference'), CY('Inference')), (830, CY('Inference')), (830, CY('Model API')), (L('Model API'), CY('Model API'))],
     'asks the\nmodel', 'fork-down'),
    ('retriever', 'vector-db', 'database', [(R('Retriever'), CY('Retriever')), (1050, CY('Retriever')), (1050, CY('Vector DB')), (L('Vector DB'), CY('Vector DB'))],
     'nearest\nvectors', 'fork-up'),
    ('web-app', 'api-gateway', 'calls', [(R('Web app'), CY('Web app')), (CX('API gateway'), CY('Web app')), (CX('API gateway'), Bo('API gateway'))], 'POST /ask', None),
    ('ingestion', 'vector-db', 'database', [(R('Ingestion'), CY('Ingestion')), (390, CY('Ingestion')), (390, y9), (CX('Vector DB'), y9), (CX('Vector DB'), Bo('Vector DB'))],
     'stores embeddings', 'long'),
]
BRIDGES = {'ingestion': [(CX('API gateway'), y9)]}   # where the long line passes under "POST /ask"
LABEL_PT = 9.6                                       # label size, css


def rounded_poly(pts, r=7.0, step=1.0):
    """Densely sampled polyline with rounded corners (world css)."""
    out = []
    P = [np.array(p, float) for p in pts]
    for i in range(len(P) - 1):
        a, b = P[i], P[i + 1]; d = b - a; Ln = np.linalg.norm(d); u = d / max(Ln, 1e-6)
        ra = min(r, Ln / 2) if i > 0 else 0; rb = min(r, Ln / 2) if i < len(P) - 2 else 0
        s0, s1 = a + u * ra, b - u * rb
        n = max(2, int(np.linalg.norm(s1 - s0) / step))
        out += [tuple(s0 + (s1 - s0) * k / n) for k in range(n + 1)]
        if i < len(P) - 2:                                           # quarter arc to the next segment
            c = P[i + 1]; v = (P[i + 2] - c) / max(np.linalg.norm(P[i + 2] - c), 1e-6)
            for k in range(1, 9):
                t = k / 9; q0 = c - u * rb; q2 = c + v * rb       # quadratic bezier through the corner
                out.append(tuple((1 - t) ** 2 * q0 + 2 * (1 - t) * t * c + t ** 2 * q2))
    return out


def label_box(route):
    src, dst, kind, pts, text, where = route
    f = FONT(LABEL_PT * 10, 'Medium'); lines = text.split('\n')
    w = max(f.getlength(t) for t in lines) / 10; h = LABEL_PT * 1.25 * len(lines)
    if where == 'below':
        y = pts[0][1] + 5; x = (pts[0][0] + pts[1][0]) / 2 - w / 2
    elif where == 'fork-up':
        x = pts[1][0] - w / 2; y = min(pts[0][1], pts[2][1]) - 5 - h
    elif where == 'fork-down':
        x = pts[1][0] - w / 2; y = max(pts[0][1], pts[2][1]) + 5
    elif where == 'long':
        x = 700 - w / 2; y = pts[2][1] - 5 - h
    else:                                                            # above the first horizontal run
        x = (pts[0][0] + pts[1][0]) / 2 - w / 2; y = pts[0][1] - 5 - h
    return [x, y, w, h]


def icon_rect(b):
    """Find the block's icon in the overview still (world css): the saturated blob at the block's left."""
    a = np.asarray(Image.open(os.path.join(A, 'still_B0.png')).convert('RGB')).astype(np.int16)
    x0, y0, x1, y1 = [int(v * DPR) for v in (b['x'] + 9, b['y'] + 4, b['x'] + 33, b['y'] + b['h'] - 18)]
    sub = a[y0:y1, x0:x1]; sat = sub.max(-1) - sub.min(-1); m = (sat > 40) | (sub.sum(-1) > 3 * 150)
    ys, xs = np.nonzero(m)
    return ((x0 + xs.min()) / DPR - 0.6, (y0 + ys.min()) / DPR - 0.6, (xs.max() - xs.min()) / DPR + 1.2, (ys.max() - ys.min()) / DPR + 1.2)


def draw_still(tag, xf, icons, ss=2):
    k, ox, oy = xf
    a = Image.open(os.path.join(A, f'still_{tag}.png')).convert('RGB'); W, H = a.size
    S = k * DPR                                                       # still px per world css
    P = lambda x, y: ((x * k + ox) * DPR, (y * k + oy) * DPR)
    ex0, ey0 = P(ERASE[0], ERASE[1]); ex1, ey1 = P(ERASE[2], ERASE[3])
    rx0, ry0, rx1, ry1 = max(0, int(ex0)), max(0, int(ey0)), min(W, int(math.ceil(ex1))), min(H, int(math.ceil(ey1)))
    if rx1 <= rx0 or ry1 <= ry0: a.save(os.path.join(A, f'clean_{tag}.png')); return
    src = np.asarray(a)
    cw, chh = (rx1 - rx0) * ss, (ry1 - ry0) * ss
    cv = Image.new('RGB', (cw, chh), PANEL_BG); d = ImageDraw.Draw(cv)
    Q = lambda x, y: ((P(x, y)[0] - rx0) * ss, (P(x, y)[1] - ry0) * ss)
    s = S * ss                                                        # canvas px per world css
    # connections
    for r in ROUTES:
        col = GREEN if r[2] == 'database' else LAV
        pts = rounded_poly(r[3]); lw = max(1, int(round(1.5 * s)))
        brid = BRIDGES.get(r[0], [])
        run = []
        for p in pts:
            if any(abs(p[0] - bx) < 5 and abs(p[1] - by) < 1 for bx, by in brid):
                if len(run) > 1: d.line([Q(*q) for q in run], fill=col, width=lw, joint='curve')
                run = []; continue
            run.append(p)
        if len(run) > 1: d.line([Q(*q) for q in run], fill=col, width=lw, joint='curve')
        (x1, y1), (x2, y2) = r[3][-2], r[3][-1]                        # arrowhead, tip on the block's edge
        ux, uy = np.sign(x2 - x1), np.sign(y2 - y1); hl, hw = 6.5, 3.6
        tip = (x2 - ux * 0.6, y2 - uy * 0.6)
        base = (tip[0] - ux * hl, tip[1] - uy * hl)
        d.polygon([Q(*tip), Q(base[0] - uy * hw, base[1] + ux * hw), Q(base[0] + uy * hw, base[1] - ux * hw)], fill=col)
    # labels
    fl = FONT(LABEL_PT * s, 'Medium')
    for r in ROUTES:
        x, y, w, h = label_box(r)
        lines = r[4].split('\n'); lh = h / len(lines)
        for i, tx in enumerate(lines):
            d.text(Q(x + w / 2, y + lh * (i + 0.5)), tx, font=fl, fill=LABEL, anchor='mm')
    # blocks
    fn, fs = FONT(14.2 * s, 'SemiBold'), FONT(9.6 * s, 'Regular')
    for n in NAMES:
        b = box(n); x, y, w, h = b['x'], b['y'], b['w'], b['h']
        d.rounded_rectangle((*Q(x, y), *Q(x + w, y + h)), int(5 * s), fill=CARD, outline=EDGE, width=max(1, int(round(1.0 * s))))
        if n == 'Model API':                                          # an outside system: dashed edge
            d.rounded_rectangle((*Q(x, y), *Q(x + w, y + h)), int(5 * s), fill=CARD)
            per = 6.0; t = 0.0; perim = [(x + 5, y), (x + w - 5, y), (x + w, y + 5), (x + w, y + h - 5), (x + w - 5, y + h), (x + 5, y + h), (x, y + h - 5), (x, y + 5)]
            for (sx, sy), (tx, ty) in [(perim[0], perim[1]), (perim[2], perim[3]), (perim[4], perim[5]), (perim[6], perim[7])]:
                Ls = math.hypot(tx - sx, ty - sy); m = int(Ls / per)
                for i in range(m):
                    if i % 2: continue
                    a0, a1 = i / m, min(1, (i + 1) / m)
                    d.line([Q(sx + (tx - sx) * a0, sy + (ty - sy) * a0), Q(sx + (tx - sx) * a1, sy + (ty - sy) * a1)], fill=EDGE, width=max(1, int(round(1.0 * s))))
        ix, iy, iw, ih = icons[n]
        icx, icy = x + 19, y + 24                                    # icon centred on the name line
        sx0, sy0 = P(ix, iy); sx1, sy1 = P(ix + iw, iy + ih)
        if sx0 >= 0 and sy0 >= 0 and sx1 <= W and sy1 <= H:
            ic = Image.fromarray(src[int(sy0):int(math.ceil(sy1)), int(sx0):int(math.ceil(sx1))])
            tw, th = max(1, int(iw * s)), max(1, int(ih * s)); ic = ic.resize((tw, th), Image.LANCZOS)
            px, py = Q(icx - iw / 2, icy - ih / 2); cv.paste(ic, (int(px), int(py)))
        d.text(Q(x + 33, y + 24), n, font=fn, fill=NAME, anchor='lm')
        d.text(Q(x + 33, y + 43), KIND.get(n, 'service'), font=fs, fill=SUB, anchor='lm')
    cv = cv.resize((rx1 - rx0, ry1 - ry0), Image.LANCZOS)
    a.paste(cv, (rx0, ry0)); a.save(os.path.join(A, f'clean_{tag}.png'))


def main():
    sys.path.insert(0, HERE)
    icons = {n: icon_rect(box(n)) for n in NAMES}
    # world -> still transforms, aligned on the same reference blocks film.py uses
    fams = {'board': ('B0', ['B0', 'BI1', 'BI2', 'BI3', 'BI4', 'BI5'], 'Inference'), 'fine': ('B0', ['BF1', 'BF2', 'BF3'], 'Fine-tune')}
    def ref(tag, name):
        for b in LV[tag]['boxes']:
            if (b.get('name') or '').strip().startswith(name): return (b['x'], b['y'], b['w'], b['h'])
    for fam, (base, tags, rn) in fams.items():
        b0 = ref(base, rn)
        for tg in tags:
            b = ref(tg, rn); k = b[2] / b0[2]
            draw_still(tg, (k, b[0] - b0[0] * k, b[1] - b0[1] * k), icons); print('clean', tg, flush=True)
    paths = [{'src': r[0], 'dst': r[1], 'cls': r[2] + ' built routed', 'pts': [list(map(float, p)) for p in rounded_poly(r[3], step=2.0)]} for r in ROUTES]
    labels = [{'text': r[4], 'src': r[0], 'dst': r[1], 'box': label_box(r)} for r in ROUTES]
    json.dump({'paths': paths, 'labels': labels}, open(os.path.join(A, 'clean_paths.json'), 'w'))


if __name__ == '__main__':
    main()
