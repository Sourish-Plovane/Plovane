"""v6: Built. Reviewed. Tested. A clean three-lane scene in place of the busy app view: one change moves from the builder
(code types in) to the reviewer (one comment, one fix, approved) to the test-writer (tests turn green), then lands.
brt_frame(u, L) -> float RGB (RH, RW, 3).   python brtscene.py 1,4.5,7.5  -> render/brt_*.png
"""
import os, sys
import numpy as np
from PIL import Image, ImageDraw
import film3 as F
from film3 import smooth, seg, RW, RH, SS
from film2 import FD, FT, MONO

INK = (24, 27, 38); MUTE = (120, 126, 142); LINE = (226, 229, 237); GREEN = (34, 150, 90); VIO = (124, 92, 240)
LANES = [('C', 'claude', 'builds', (40, 180, 190)), ('R', 'reviewer', 'reviews', (70, 110, 220)), ('TW', 'test-writer', 'tests', (40, 160, 100))]
CODE = ['def refund(charge_id, amount):', '    charge = charges.get(charge_id)', '    if amount > charge.amount:',
        '        raise RefundTooLarge()', '    entry = ledger.post(-amount)', '    return Refund(entry.id)']
TESTS = ['test_refund_full', 'test_refund_partial', 'test_rejects_too_large', 'test_rejects_zero_amount', 'test_ledger_balances']
CX = [370, 960, 1550]; W, H, TOP = 500, 560, 250

def brt_frame(u, L):
    s = SS; im = Image.new('RGB', (RW, RH), (248, 248, 251)); d = ImageDraw.Draw(im, 'RGBA')
    def P(x, y): return (x * s, y * s)
    def text(x, y, t, font, fill, anchor='la'): d.text(P(x, y), t, font=font, fill=fill, anchor=anchor)
    stage = [(0.3, 3.0), (3.3, 5.9), (6.2, 8.0)]
    for i, (ini, name, role, col) in enumerate(LANES):
        a_in = smooth(seg(u, 0.1 + 0.15 * i, 0.6 + 0.15 * i)); dy = (1 - a_in) * 30
        on = smooth(seg(u, stage[i][0] - 0.2, stage[i][0] + 0.1))
        al = int(255 * a_in)
        x0, y0 = CX[i] - W / 2, TOP + dy
        d.rounded_rectangle([*P(x0 + 4, y0 + 10), *P(x0 + W + 4, y0 + H + 14)], radius=22 * s, fill=(20, 30, 60, int(14 * a_in)))
        d.rounded_rectangle([*P(x0, y0), *P(x0 + W, y0 + H)], radius=20 * s, fill=(255, 255, 255, al),
                            outline=(col + (int(al * (0.25 + 0.75 * on)),)), width=int((1.5 + 1.5 * on) * s))
        d.ellipse([*P(x0 + 28, y0 + 26), *P(x0 + 76, y0 + 74)], fill=col + (al,))
        text(x0 + 52, y0 + 50, ini, FD(20 * s), (255, 255, 255, al), 'mm')
        text(x0 + 92, y0 + 28, name, FD(26 * s), INK + (al,)); text(x0 + 92, y0 + 58, role, FT(18 * s), MUTE + (al,))
        d.line([P(x0 + 28, y0 + 96), P(x0 + W - 28, y0 + 96)], fill=LINE + (al,), width=int(1.5 * s))
        # status pill top right
        done = u > stage[i][1]
        st, sc = ('✓ ' + ['built', 'approved', '5 passed'][i], GREEN) if done else (('working…', col) if u > stage[i][0] else ('waiting', MUTE))
        text(x0 + W - 28, y0 + 42, st, FT(18 * s, 'SemiBold'), sc + (al,), 'ra')
        yy = y0 + 124
        if i == 0:                                                   # code types in
            text(x0 + 28, yy, 'refunds/api.py', MONO(17 * s), MUTE + (al,)); yy += 40
            k = (u - 0.4) / 2.4 * sum(len(c) for c in CODE)
            for c in CODE:
                n = int(max(0, min(len(c), k))); k -= len(c)
                if n: text(x0 + 28, yy, c[:n], MONO(16.5 * s), INK + (al,))
                yy += 34
        elif i == 1 and u > 3.3:                                     # the review
            a2 = int(255 * smooth(seg(u, 3.3, 3.7)))
            text(x0 + 28, yy, 'refunds/api.py · 6 lines', MONO(17 * s), MUTE + (a2,)); yy += 40
            for j, c in enumerate(CODE):
                hl = j == 2 and 3.9 < u
                if hl:
                    fixed = u > 4.9; colr = (GREEN if fixed else (220, 90, 60))
                    d.rounded_rectangle([*P(x0 + 20, yy - 6), *P(x0 + W - 20, yy + 28)], radius=6 * s, fill=colr + (28,))
                    c = '    if amount <= 0 or amount > charge.amount:' if fixed else c
                text(x0 + 28, yy, c[:44], MONO(15 * s if hl else 16.5 * s), INK + (a2,)); yy += 34
            if u > 4.0:                                              # comment bubble
                a3 = int(255 * smooth(seg(u, 4.0, 4.3)))
                by = y0 + 400
                d.rounded_rectangle([*P(x0 + 28, by), *P(x0 + W - 28, by + 70)], radius=12 * s, fill=(246, 244, 255, a3), outline=VIO + (a3,), width=int(1.5 * s))
                text(x0 + 48, by + 14, 'reviewer', FT(16 * s, 'SemiBold'), VIO + (a3,))
                text(x0 + 48, by + 38, 'Refunds of 0 should be rejected.' if u < 4.9 else '✓ Fixed. Approved.', FT(17 * s), INK + (a3,))
        elif i == 2 and u > 6.2:                                     # tests go green one by one
            text(x0 + 28, yy, 'tests/test_refunds.py', MONO(17 * s), MUTE); yy += 44
            for j, tn in enumerate(TESTS):
                tj = 6.4 + j * 0.3; a4 = int(255 * smooth(seg(u, tj - 0.25, tj)))
                ok = u > tj + 0.12
                d.ellipse([*P(x0 + 30, yy + 2), *P(x0 + 52, yy + 24)], fill=(GREEN if ok else LINE) + (a4,))
                if ok: text(x0 + 41, yy + 13, '✓', FT(14 * s, 'Bold'), (255, 255, 255, a4), 'mm')
                text(x0 + 66, yy + 2, tn, MONO(16.5 * s), INK + (a4,)); yy += 48
    # hand-off arrows between lanes
    for i, (t0, t1) in enumerate([(2.9, 3.35), (5.8, 6.25)]):
        k = smooth(seg(u, t0, t1))
        if k <= 0: continue
        xa, xb, y = CX[i] + W / 2 + 8, CX[i + 1] - W / 2 - 8, TOP + H / 2
        xe = xa + (xb - xa) * k
        d.line([P(xa, y), P(xe, y)], fill=VIO + (230,), width=int(3 * s))
        d.polygon([P(xe, y), P(xe - 12, y - 8), P(xe - 12, y + 8)], fill=VIO + (230,))
    # it lands
    if u > 8.0:
        a5 = int(255 * smooth(seg(u, 8.0, 8.3)))
        d.rounded_rectangle([*P(960 - 250, 880), *P(960 + 250, 940)], radius=30 * s, fill=(255, 255, 255, a5), outline=GREEN + (a5,), width=int(2 * s))
        text(960, 910, '✓ Merged. Nothing lands untested.', FT(22 * s, 'SemiBold'), GREEN + (a5,), 'mm')
    cv = np.asarray(im).astype(np.float32) / 255
    F.words(cv, u, [('Built.', False, 0.6), ('Reviewed.', False, 3.4), ('Tested.', True, 6.2)], 140, size=84, t_out=L - 0.2)
    w_ = max(1 - smooth(seg(u, 0, 0.3)), smooth(seg(u, L - 0.25, L))); cv = cv * (1 - w_) + w_
    return cv

if __name__ == '__main__':
    for s_ in sys.argv[1].split(','):
        cv = brt_frame(float(s_), 8.83)
        Image.fromarray((np.clip(cv, 0, 1) * 255).astype(np.uint8)).resize((1920, 1080), Image.LANCZOS).save(os.path.join(F.HERE, 'render', f'brt_{float(s_):04.1f}.png'))
