"""Part B animation elements, drawn from the numbers the live app displayed (numbers.json).
Transparent 1920x1080 at 24 fps: a PNG sequence per element and a ProRes 4444 .mov (alpha kept).
White text, one gold accent (#E9B44C), Inter. B_security_markers alone also uses red, as briefed.
usage: python3 anim.py numbers.json out_dir [A B C D]
numbers.json: {"token_start": int, "token_end": int, "risks": [str, ...], "build_seconds": float, "reused": int}
An element whose number is missing (null) is skipped and reported.
"""
import json, math, os, shutil, subprocess, sys
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1920, 1080, 24
WHITE, GOLD, RED = (255, 255, 255), (0xE9, 0xB4, 0x4C), (0xE5, 0x48, 0x4D)
FONT = '/usr/share/fonts/opentype/inter/Inter-{}.otf'
font = lambda size, w='SemiBold': ImageFont.truetype(FONT.format(w), size)
ease = lambda t: 1 - (1 - max(0, min(1, t))) ** 3          # ease-out cubic
fade = lambda t, a=0.35: max(0.0, min(1.0, t / a))


def text_c(d, xy, s, f, fill, alpha=1.0):
    x, y = xy; b = d.textbbox((0, 0), s, font=f)
    d.text((x - (b[2] - b[0]) / 2 - b[0], y - (b[3] - b[1]) / 2 - b[1]), s, font=f, fill=fill + (int(255 * alpha),))


def frame():
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0)); return im, ImageDraw.Draw(im)


def counter(n_frames, label, value_at, accent_w=360):
    out = []
    for i in range(n_frames):
        t = i / FPS; im, d = frame(); a = fade(t)
        text_c(d, (W / 2, H / 2 - 120), label, font(46, 'Medium'), WHITE, 0.72 * a)
        text_c(d, (W / 2, H / 2 + 10), value_at(i), font(170, 'Bold'), WHITE, a)
        w = accent_w * ease(t / 1.2)
        d.rounded_rectangle((W / 2 - w / 2, H / 2 + 125, W / 2 + w / 2, H / 2 + 131), 3, fill=GOLD + (int(255 * a),))
        out.append(im)
    return out


def A(n):   # token counter, ~6 s: real start count to real final count
    s, e = n['token_start'], n['token_end']; total, run = 6 * FPS, 4.6 * FPS
    return counter(total, 'Tokens', lambda i: f"{round(s + (e - s) * ease(i / run)):,}")


def C(n):   # build timer, 0 to the real build time, sped up to ~5 s
    secs = n['build_seconds']; total, run = 5 * FPS, 4.2 * FPS
    def v(i):
        x = secs * min(1, (i / run)); return f"{int(x // 60):02d}:{x % 60:04.1f}"
    return counter(total, 'Northstar build time', v, 420)


def D(n):   # "Verified blocks reused: N", ~4 s
    N = n['reused']; total, run = 4 * FPS, 2.6 * FPS
    out = []
    for i in range(total):
        t = i / FPS; im, d = frame(); a = fade(t)
        k = round(N * ease(i / run)) if N else 0
        f = font(84, 'SemiBold'); label = 'Verified blocks reused: '
        lw = d.textlength(label, font=f); nw = d.textlength(str(N), font=f); x0 = W / 2 - (lw + nw) / 2
        d.text((x0, H / 2 - 50), label, font=f, fill=WHITE + (int(255 * a),))
        d.text((x0 + lw, H / 2 - 50), str(k), font=f, fill=GOLD + (int(255 * a),))
        out.append(im)
    return out


def B(n):   # one marker per real risk: red, turning gold with a check as each is fixed, ~6 s
    risks = n['risks']; k = len(risks); total = 6 * FPS
    gap = min(300, 1500 / max(1, k)); r = min(54, gap * 0.28); x0 = W / 2 - gap * (k - 1) / 2
    fix_start, fix_end = 1.4, 5.0
    out = []
    for i in range(total):
        t = i / FPS; im, d = frame(); a = fade(t)
        for j, name in enumerate(risks):
            cx, cy = x0 + j * gap, H / 2 - 30
            tf = fix_start + (fix_end - fix_start) * (j / max(1, k - 1) if k > 1 else 0)   # when this one is fixed
            p = ease((t - tf) / 0.45)
            col = tuple(int(RED[c] + (GOLD[c] - RED[c]) * p) for c in range(3))
            pop = 1 + 0.18 * math.sin(math.pi * min(1, max(0, (t - tf) / 0.45)))
            rr = r * pop
            d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), outline=col + (int(255 * a),), width=max(4, int(r / 9)))
            if p < 0.5:
                text_c(d, (cx, cy), '!', font(int(r * 1.1), 'Bold'), col, a * (1 - 2 * p))
            else:
                q = (p - 0.5) * 2; s = rr * 0.42
                pts = [(cx - s, cy), (cx - s * 0.25, cy + s * 0.72), (cx + s, cy - s * 0.65)]
                seg = q * 2
                if seg > 0:
                    e1 = pts[0][0] + (pts[1][0] - pts[0][0]) * min(1, seg), pts[0][1] + (pts[1][1] - pts[0][1]) * min(1, seg)
                    d.line([pts[0], e1], fill=GOLD + (int(255 * a),), width=max(5, int(r / 7)), joint='curve')
                if seg > 1:
                    e2 = pts[1][0] + (pts[2][0] - pts[1][0]) * (seg - 1), pts[1][1] + (pts[2][1] - pts[1][1]) * (seg - 1)
                    d.line([pts[1], e2], fill=GOLD + (int(255 * a),), width=max(5, int(r / 7)), joint='curve')
            words = name.split(); lines, cur = [], ''
            for w_ in words:
                if d.textlength((cur + ' ' + w_).strip(), font=font(26, 'Medium')) > gap * 0.92 and cur: lines.append(cur); cur = w_
                else: cur = (cur + ' ' + w_).strip()
            lines.append(cur)
            for li, line in enumerate(lines[:3]):
                text_c(d, (cx, cy + r + 46 + li * 34), line, font(26, 'Medium'), WHITE, 0.85 * a)
        out.append(im)
    return out


NAMES = {'A': 'A_token_counter', 'B': 'B_security_markers', 'C': 'C_build_timer', 'D': 'D_reuse_tally'}
NEEDS = {'A': ['token_start', 'token_end'], 'B': ['risks'], 'C': ['build_seconds'], 'D': ['reused']}

if __name__ == '__main__':
    n = json.load(open(sys.argv[1])); out = sys.argv[2]; which = sys.argv[3:] or list(NAMES)
    os.makedirs(out, exist_ok=True)
    for key in which:
        if any(n.get(f) in (None, []) for f in NEEDS[key]):
            print(f'skipped {NAMES[key]}: the app did not display {", ".join(NEEDS[key])}'); continue
        frames = globals()[key](n); seq = os.path.join(out, NAMES[key] + '_png')
        shutil.rmtree(seq, ignore_errors=True); os.makedirs(seq)
        for i, im in enumerate(frames): im.save(os.path.join(seq, f'{NAMES[key]}_{i:04d}.png'))
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-framerate', str(FPS), '-i', os.path.join(seq, f'{NAMES[key]}_%04d.png'),
                        '-c:v', 'prores_ks', '-profile:v', '4444', '-pix_fmt', 'yuva444p10le', '-vendor', 'apl0',
                        os.path.join(out, NAMES[key] + '.mov')], check=True)
        print('wrote', NAMES[key], len(frames), 'frames')
