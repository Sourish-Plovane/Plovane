"""Opener for the Plovane Atlas ad: AI-written code piles up across many windows, errors stack up,
kinetic text lands, then everything contracts to a point and the Plovane logo unfolds ("Meet Plovane."),
then slides aside as the Atlas bot pops in beside it ("Meet Atlas.").
White background, near-black type, gold #E9B44C accent. Code and the warnings come from the real demo project.
usage: python opener.py <content.json> <logo.png> <out.mp4> [fps]
"""
import json, math, os, random, subprocess, sys
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

CONTENT, LOGO, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
FPS = int(sys.argv[4]) if len(sys.argv) > 4 else 30
W, H = 1920, 1080
DUR = 9.4                                                          # output length (s)
def src_time(t):  # output time -> scene time: chaos 0-8.1 s plays in 6.5 s, then real time
    return t * (8.1 / 6.5) if t < 6.5 else t + 1.6
GOLD, INK, RED = (233, 180, 76), (17, 17, 20), (226, 72, 77)
BLUE = (70, 130, 245)                                              # Atlas's colour
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stage import stage_bg                                         # faint fluid colour background
from rim import add_rim, glow_of, GLOW                             # luminous edge on dark windows

random.seed(7)

F = lambda s, w='SemiBold': ImageFont.truetype(f'/usr/share/fonts/opentype/inter/Inter-{w}.otf', s)
MONO = lambda s: ImageFont.truetype('/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Regular.ttf', s)

clamp = lambda x, a=0.0, b=1.0: max(a, min(b, x))
def seg(t, a, b): return clamp((t - a) / (b - a))
def out_cubic(x): return 1 - (1 - x) ** 3
def in_cubic(x): return x ** 3
def out_back(x, s=1.6): x -= 1; return 1 + x * x * ((s + 1) * x + s)
def inout(x): return 4 * x ** 3 if x < .5 else 1 - (-2 * x + 2) ** 3 / 2

files = json.load(open(CONTENT))['files']

# ---------------- assets ----------------
KEYWORDS = {'def', 'return', 'import', 'from', 'if', 'not', 'for', 'in', 'class', 'async', 'await', 'const', 'function', 'with', 'as', 'raise', 'try', 'except'}
def code_window(path, w=620, h=400):
    """A dark editor window with the real file's code; returns (RGBA image, list of code-line y positions)."""
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), 16, fill=(24, 25, 30, 255), outline=(52, 54, 62, 255), width=2)
    d.rounded_rectangle((0, 0, w - 1, 44), 16, fill=(33, 34, 41, 255)); d.rectangle((0, 28, w - 1, 44), fill=(33, 34, 41, 255))
    for i, c in enumerate([(255, 95, 87), (254, 188, 46), (40, 200, 64)]): d.ellipse((18 + i * 22, 16, 30 + i * 22, 28), fill=c + (255,))
    d.text((100, 13), path, font=MONO(17), fill=(170, 172, 182, 255))
    ys, f = [], MONO(17); y = 62
    for n, line in enumerate(files[path].splitlines()[:16]):
        d.text((18, y), f'{n + 1:>2}', font=f, fill=(90, 92, 102, 255)); x = 58
        for tok in line.replace('\t', '    ').split(' '):
            col = (198, 146, 255) if tok.strip('():,') in KEYWORDS else (240, 200, 120) if tok[:1] in '"\'' else (152, 220, 170) if '=' in tok or tok[:1].isdigit() else (228, 230, 236)
            if 'sk-live' in tok: col = (255, 120, 110)
            d.text((x, y), tok, font=f, fill=col + (255,)); x += d.textlength(tok + ' ', font=f)
            if x > w - 20: break
        ys.append(y); y += 25
        if y > h - 24: break
    return im, ys          # no Plovane rim here: these windows are 'any AI tool', the glow is Plovane's alone

def toast(kind, text, sub):
    f1, f2 = F(22, 'Bold'), F(18, 'Medium')
    w = int(max(ImageDraw.Draw(Image.new('RGB', (1, 1))).textlength(text, font=f1), ImageDraw.Draw(Image.new('RGB', (1, 1))).textlength(sub, font=f2)) + 92)
    im = Image.new('RGBA', (w, 84), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, 83), 18, fill=(255, 255, 255, 255), outline=(232, 232, 236, 255), width=2)
    d.ellipse((20, 24, 56, 60), fill=RED + (255,)); d.text((31, 23), '!', font=F(28, 'Bold'), fill=(255, 255, 255, 255))
    d.text((72, 14), text, font=f1, fill=INK + (255,)); d.text((72, 46), sub, font=f2, fill=(110, 112, 120, 255))
    return im

def cursor_label(label, col):
    f = F(18, 'Bold'); tw = int(ImageDraw.Draw(Image.new('RGB', (1, 1))).textlength(label, font=f))
    im = Image.new('RGBA', (tw + 60, 64), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.polygon([(4, 2), (4, 26), (10, 20), (14, 29), (18, 27), (14, 19), (22, 19)], fill=col + (255,), outline=(255, 255, 255, 255))
    d.rounded_rectangle((20, 28, 20 + tw + 24, 58), 15, fill=col + (255,)); d.text((32, 31), label, font=f, fill=(255, 255, 255, 255))
    return im

def shadow_of(rgba, blur=26, alpha=0.30):
    a = rgba.split()[-1]; pad = blur * 2
    s = Image.new('L', (rgba.width + pad * 2, rgba.height + pad * 2), 0); s.paste(a, (pad, pad + 14))
    s = s.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * alpha))
    return s, pad

WINDOWS = [  # path, centre x, centre y, appear time, tilt (deg), cursor label, cursor colour
    ('src/inference/answer.py', 520, 330, 1.2, -8, 'You', (40, 40, 46)),
    ('src/gateway/routes.py', 1400, 300, 1.7, 7, 'AI', (120, 92, 230)),
    ('src/training/config.py', 980, 640, 2.2, -4, 'AI agent', (36, 160, 120)),
    ('src/ingestion/ingest.py', 360, 760, 2.6, 6, 'Dev 2', (220, 120, 40)),
    ('src/evals/harness.py', 1560, 770, 3.0, -7, 'AI', (120, 92, 230)),
    ('src/vectordb/store.py', 1000, 190, 3.3, 3, 'Dev 3', (60, 130, 220)),
    ('src/web/ask.ts', 200, 230, 3.7, -3, 'AI', (120, 92, 230)),
    ('src/retriever/search.py', 1720, 470, 4.0, 5, 'AI agent', (36, 160, 120)),
]
TOASTS = [  # text, sub, x, y, time
    ('Key exposed', 'MODEL_API_KEY written into src/training/config.py', 760, 470, 4.2),
    ('500 on POST /ask', 'gateway/routes.py · no login check', 1180, 900, 4.6),
    ('0 tests', 'src/evals/harness.py has no tests', 300, 520, 5.0),
    ('Build failed', 'tests/test_northstar.py · 1 failing', 1420, 120, 5.3),
    ('TypeError', "'NoneType' object is not subscriptable", 620, 960, 5.6),
    ('Who wrote this?', '531 lines · no one has read them all', 1000, 380, 5.9),
]
win_assets = []
for path, cx, cy, t0, tilt, label, col in WINDOWS:
    im, ys = code_window(path); sh, pad = shadow_of(im); gl, _ = glow_of(im.split()[-1], 22, 0.8)
    win_assets.append(dict(im=np.asarray(im).astype(np.float32) / 255, sh=np.asarray(sh).astype(np.float32) / 255, pad=pad, ys=ys,
                           gl=np.asarray(gl).astype(np.float32) / 255,
                           cx=cx, cy=cy, t0=t0, tilt=tilt, cur=np.asarray(cursor_label(label, col)).astype(np.float32) / 255))
toast_assets = []
for text, sub, x, y, t0 in TOASTS:
    im = toast('err', text, sub); sh, pad = shadow_of(im, 18, 0.22)
    toast_assets.append(dict(im=np.asarray(im).astype(np.float32) / 255, sh=np.asarray(sh).astype(np.float32) / 255, pad=pad, cx=x, cy=y, t0=t0))
logo = Image.open(LOGO).convert('RGBA'); logo = logo.resize((360, int(360 * logo.height / logo.width)), Image.LANCZOS)
LOGO_A = np.asarray(logo).astype(np.float32) / 255
ICON = os.environ.get('ATLAS_ICON', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assets/atlas_bot/atlas_bot.png'))
atlas = Image.open(ICON).convert('RGBA').resize((300, 300), Image.LANCZOS); ATLAS_A = np.asarray(atlas).astype(np.float32) / 255

# ---------------- compositing ----------------
def over(canvas, rgba, M):
    """Warp rgba (h,w,4 float) by 3x3 M onto canvas (H,W,3 float), alpha-over."""
    warped = cv2.warpPerspective(rgba, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    a = warped[..., 3:4]; canvas *= (1 - a); canvas += warped[..., :3] * a

def shade(canvas, sh, M, color=(0, 0, 0)):
    a = cv2.warpPerspective(sh, M, (W, H), flags=cv2.INTER_LINEAR)[..., None]; canvas *= (1 - a); canvas += np.array(color, np.float32) * a

def place(w, h, cx, cy, scale=1.0, tilt_deg=0.0, rot_deg=0.0):
    """Homography: a w x h layer centred at (cx, cy), scaled, turned in-plane and tilted around the vertical axis."""
    ty = math.radians(tilt_deg); f = 1400.0
    pts = []
    for x, y in [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]:
        x, y = x * scale, y * scale
        r = math.radians(rot_deg); x, y = x * math.cos(r) - y * math.sin(r), x * math.sin(r) + y * math.cos(r)
        z = x * math.sin(ty); x = x * math.cos(ty); k = f / (f + z)
        pts.append((cx + x * k, cy + y * k))
    return cv2.getPerspectiveTransform(np.float32([(0, 0), (w, 0), (w, h), (0, h)]), np.float32(pts))

def text_layer(s, size, color, weight='Bold', blur=0.0, alpha=1.0, glow=False):
    f = F(size, weight); d0 = ImageDraw.Draw(Image.new('RGB', (1, 1))); b = d0.textbbox((0, 0), s, font=f)
    pad = 90; im = Image.new('RGBA', (b[2] - b[0] + pad * 2, b[3] - b[1] + pad * 2), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    if glow:  # solid white plate with a soft shadow so the line reads clearly over the chaos
        tw, th = b[2] - b[0], b[3] - b[1]; px, py = 44, 30
        box = (pad - px, pad - py, pad + tw + px, pad + th + py)
        sh = Image.new('L', im.size, 0); ImageDraw.Draw(sh).rounded_rectangle((box[0], box[1] + 10, box[2], box[3] + 10), 34, fill=90)
        im.paste(Image.new('RGBA', im.size, (0, 0, 0, 255)), (0, 0), sh.filter(ImageFilter.GaussianBlur(16)))
        plate = Image.new('L', im.size, 0); ImageDraw.Draw(plate).rounded_rectangle(box, 34, fill=250)
        im.paste(Image.new('RGBA', im.size, (255, 255, 255, 255)), (0, 0), plate)
    d.text((pad - b[0], pad - b[1]), s, font=f, fill=color + (255,))
    if blur > 0.3: im = im.filter(ImageFilter.GaussianBlur(blur))
    arr = np.asarray(im).astype(np.float32) / 255; arr[..., 3] *= alpha
    return arr

def kinetic(canvas, s, t, t_in, t_out, y, size=92, color=INK, glow=True):
    """A phrase that snaps in from a small blur-zoom and leaves upward."""
    if t < t_in or t > t_out + 0.35: return
    k = out_cubic(seg(t, t_in, t_in + 0.45)); leave = in_cubic(seg(t, t_out, t_out + 0.35))
    lay = text_layer(s, size, color, blur=(1 - k) * 10 + leave * 8, alpha=k * (1 - leave), glow=glow)
    h, w = lay.shape[:2]; over(canvas, lay, place(w, h, W / 2, y - 30 * leave + (1 - k) * 18, 0.92 + 0.08 * k + 0.04 * leave))

# ---------------- timeline ----------------
T_SUCK, T_POINT, T_LOGO = 8.1, 9.0, 9.15
T_SIDE = 1e9                                                       # Atlas is introduced later, inside the story (render_story.py)
BLACK = np.array([9, 10, 15], np.float32) / 255                    # 'Meet Plovane.' happens on black
CENTER = np.array([W / 2, H / 2])

def frame(t):
    canvas = stage_bg(t, W, H)
    b = seg(t, T_POINT - 0.15, T_POINT + 0.05)
    if b > 0: canvas = canvas * (1 - b) + BLACK * b
    suck = in_cubic(seg(t, T_SUCK, T_POINT))                       # 0 → 1 as everything is pulled into the centre
    push = 1 + 0.06 * seg(t, 1.0, T_SUCK)                          # slow camera push-in while the chaos builds
    shake = 4 * seg(t, 5.0, T_SUCK) * (1 - suck)
    sx, sy = shake * math.sin(t * 37), shake * math.cos(t * 29)
    def cam(cx, cy):
        p = (np.array([cx, cy]) - CENTER) * push + CENTER + (sx, sy)
        return p + (CENTER - p) * suck
    if t < T_POINT:
        for a in win_assets:
            if t < a['t0']: continue
            k = out_back(seg(t, a['t0'], a['t0'] + 0.5)); h, w = a['im'].shape[:2]
            cx, cy = cam(a['cx'], a['cy']); sc = (0.55 + 0.45 * k) * (1 - 0.97 * suck) * 0.82 * push
            rot = a['tilt'] * 0.3 + suck * 40 * (1 if a['tilt'] > 0 else -1)
            layer = a['im'].copy()
            shown = int(len(a['ys']) * seg(t, a['t0'] + 0.3, a['t0'] + 2.6))   # lines type in
            cut = a['ys'][shown] - 4 if shown < len(a['ys']) else h
            layer[cut:h - 6, 50:w - 6, :3] = layer[cut + 2:cut + 3, 50:w - 6, :3] if cut + 3 < h else layer[cut:h - 6, 50:w - 6, :3]
            layer[..., 3] *= clamp(k)
            M = place(w, h, cx, cy, sc, a['tilt'] * (1 - suck), rot)
            sh = a['sh']; Ms = place(sh.shape[1], sh.shape[0], cx, cy + 10 * sc, sc, a['tilt'] * (1 - suck), rot)
            shade(canvas, sh * clamp(k) * (1 - suck), Ms)
            over(canvas, layer, M)
            if 0 < shown < len(a['ys']) and suck == 0:            # labelled cursor typing in this window
                cy0 = a['ys'][shown - 1] + 10
                tx, ty_ = (a['cx'] - w * 0.82 / 2 + (180 + 140 * math.sin(t * 3 + a['cx'])) * 0.82), (a['cy'] - h * 0.82 / 2 + cy0 * 0.82)
                px, py = cam(tx, ty_); cu = a['cur']; over(canvas, cu, place(cu.shape[1], cu.shape[0], px + cu.shape[1] / 2, py + cu.shape[0] / 2, push))
        for a in toast_assets:
            if t < a['t0']: continue
            k = out_back(seg(t, a['t0'], a['t0'] + 0.4), 2.2); h, w = a['im'].shape[:2]
            cx, cy = cam(a['cx'], a['cy'] + (1 - clamp(k)) * 30); sc = (0.7 + 0.3 * k) * (1 - 0.97 * suck) * push
            layer = a['im'].copy(); layer[..., 3] *= clamp(k)
            sh = a['sh']; shade(canvas, sh * clamp(k) * (1 - suck), place(sh.shape[1], sh.shape[0], cx, cy + 8, sc, 0, suck * 60))
            over(canvas, layer, place(w, h, cx, cy, sc, 0, suck * 60))
        # kinetic type over the chaos
        kinetic(canvas, 'AI writes code fast.', t, 0.25, 2.3, H / 2, glow=False)
        kinetic(canvas, 'Nobody knows what it built.', t, 4.3, 6.2, H / 2)
        kinetic(canvas, 'Until it breaks.', t, 6.45, 7.9, H / 2, color=RED)
    # the point: a flash, then the logo unfolds from it
    if T_SUCK + 0.75 <= t < T_LOGO + 0.5:
        r = 6 + 900 * out_cubic(seg(t, T_POINT - 0.05, T_LOGO + 0.45)); a = 1 - seg(t, T_POINT, T_LOGO + 0.45)
        flash = np.zeros((H, W, 4), np.float32); cv2.circle(flash, (W // 2, H // 2), int(r), (1, 1, 1, 1), -1, cv2.LINE_AA)
        flash = cv2.GaussianBlur(flash, (0, 0), 30); g = np.array([GOLD[2], GOLD[1], GOLD[0]], np.float32)[::-1] / 255
        canvas[:] = canvas * (1 - flash[..., 3:4] * a * 0.35) + g * flash[..., 3:4] * a * 0.35
    if t >= T_LOGO:
        # 1) the Plovane logo unfolds: "Meet Plovane."  2) it slides left, the Atlas bot pops in beside it: "Meet Atlas."
        k = out_back(seg(t, T_LOGO, T_LOGO + 0.8), 1.4); h, w = LOGO_A.shape[:2]
        lift = out_cubic(seg(t, 10.0, 10.6)) * 70
        mv = inout(seg(t, T_SIDE, T_SIDE + 0.7))
        lx = W / 2 - 300 * mv; ly = H / 2 - lift + 40 * mv; ls = max(0.02, k) * (1 - 0.32 * mv)
        lay = LOGO_A.copy(); lay[..., 3] *= clamp(seg(t, T_LOGO, T_LOGO + 0.25))
        over(canvas, lay, place(w, h, lx, ly, ls, 0, (1 - clamp(k)) * -25))
        if 10.05 <= t < T_SIDE + 0.4:
            kk = out_cubic(seg(t, 10.05, 10.6)) * (1 - seg(t, T_SIDE, T_SIDE + 0.35))
            lay = text_layer('Meet Plovane.', 76, (245, 246, 250), alpha=kk, blur=(1 - kk) * 6); hh, ww = lay.shape[:2]
            over(canvas, lay, place(ww, hh, W / 2, H / 2 + 190 + (1 - kk) * 20))
        if t >= T_SIDE + 0.25:
            # gold path from the logo's ring node to Atlas, like the lines in the logo itself
            p = out_cubic(seg(t, T_SIDE + 0.25, T_SIDE + 0.75)); gc = (BLUE[0] / 255, BLUE[1] / 255, BLUE[2] / 255)
            x0, x1, y = int(lx + 125), int(W / 2 + 300 - 135), int(ly + 4)
            cv2.line(canvas, (x0, y), (int(x0 + (x1 - x0) * p), y), gc, 9, cv2.LINE_AA)
            ka = out_back(seg(t, T_SIDE + 0.55, T_SIDE + 1.25), 1.7); ih, iw = ATLAS_A.shape[:2]
            lay = ATLAS_A.copy(); lay[..., 3] *= clamp(seg(t, T_SIDE + 0.55, T_SIDE + 0.75))
            bob = math.sin((t - T_SIDE) * 2.4) * 5 * seg(t, T_SIDE + 1.3, T_SIDE + 1.8)      # it's alive: a gentle float
            over(canvas, lay, place(iw, ih, W / 2 + 300, ly - bob, max(0.02, ka), 0, (1 - clamp(ka)) * 20))
        if t >= T_SIDE + 1.0:
            kk = out_cubic(seg(t, T_SIDE + 1.0, T_SIDE + 1.5))
            lay = text_layer('Meet Atlas.', 76, INK, alpha=kk, blur=(1 - kk) * 6); hh, ww = lay.shape[:2]
            over(canvas, lay, place(ww, hh, W / 2, H / 2 + 230 + (1 - kk) * 20))
            line = out_cubic(seg(t, T_SIDE + 1.4, T_SIDE + 1.9))
            f = F(76, 'Bold'); d0 = ImageDraw.Draw(Image.new('RGB', (1, 1)))
            full = d0.textlength('Meet Atlas.', font=f); pre = d0.textlength('Meet ', font=f); at = d0.textlength('Atlas', font=f)
            xx = W / 2 - full / 2 + pre; yy = H / 2 + 230 + 52
            if line > 0: cv2.line(canvas, (int(xx), int(yy)), (int(xx + at * line), int(yy)), (BLUE[0] / 255, BLUE[1] / 255, BLUE[2] / 255), 8, cv2.LINE_AA)
        if t >= T_SIDE + 1.8:
            kk = out_cubic(seg(t, T_SIDE + 1.8, T_SIDE + 2.3))
            lay = text_layer('The AI agent that reads your code and draws the map.', 38, (110, 112, 120), 'Medium', alpha=kk)
            hh, ww = lay.shape[:2]; over(canvas, lay, place(ww, hh, W / 2, H / 2 + 330 + (1 - kk) * 14))
    return canvas

if __name__ == '__main__':
    n = int(DUR * FPS)
    ff = subprocess.Popen(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
                           '-c:v', 'libx264', '-preset', 'slow', '-crf', '16', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', OUT], stdin=subprocess.PIPE)
    only = os.environ.get('STILLS')
    for i in range(n):
        t = src_time(i / FPS)
        if only and not any(abs(t - float(s)) < 0.5 / FPS for s in only.split(',')): continue
        img = (np.clip(frame(t), 0, 1) * 255).astype(np.uint8)
        if only: Image.fromarray(img).save(f'{OUT}_{t:.2f}.png'); continue
        ff.stdin.write(img.tobytes())
    ff.stdin.close(); ff.wait(); print('wrote', OUT, n, 'frames')
