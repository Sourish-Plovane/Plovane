"""v6 startup rooms: the screen content the Blender scene plays (and the 2D film takes over when the camera reaches the wall).
  wall3.mp4  Northbank's wall screen: a full sign-up (email, password, passkey, two-factor) with its Plovane map as an
             overlay; then every startup on one map; an Overlay switch (Product / Security / Engineering / QA) gives each
             team its own view; then a zoom into one line of code, which turns into plain English.
  holo1.mp4  Orbitwatch's map, hologram style (black = transparent).    holo2.mp4  Fleetline's map, the same.
Scene time u (s) = frame / 30.   usage: python suscreens.py [wall3|holo1|holo2|still u]   -> render/su/
"""
import math, os, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from film2 import FD, FT, MONO

HERE = os.path.dirname(os.path.abspath(__file__)); OUT = '/tmp/claude-0/-home-user-Plovane/ac62ef69-d19a-5965-abb4-f3ef96998170/scratchpad/oldtex'; os.makedirs(OUT, exist_ok=True)
FPS = 30; LEN = 25.28; N = int(round(LEN * FPS)) + 1
W, H = 1920, 1080
INK = (22, 25, 36); MUTE = (118, 124, 140); LINE = (226, 229, 237); BG = (247, 248, 251); WHITE = (255, 255, 255)
VIO = (124, 92, 240); GREEN = (30, 150, 90); AMBER = (214, 140, 30); BLUE = (58, 108, 224); TEAL = (18, 148, 150)

def sm(x): x = min(1.0, max(0.0, x)); return x * x * (3 - 2 * x)
def sg(t, a, b): return min(1.0, max(0.0, (t - a) / (b - a)))
def lerp(a, b, k): return a + (b - a) * k
def mix(c1, c2, k): return tuple(int(lerp(a, b, k)) for a, b in zip(c1, c2))
def ease_out(x): x = min(1.0, max(0.0, x)); return 1 - (1 - x) ** 3

# ------------------------------------------------------------------------------------------------- the one map (world px)
NB = {'web-app': (900, 300), 'auth-api': (1190, 430), 'passkeys': (1500, 290), 'otp-sender': (1580, 540),
      'rate-limit': (980, 610), 'risk-engine': (1310, 700), 'sessions': (1620, 790), 'users-db': (1060, 870)}
NB_E = [('web-app', 'auth-api'), ('auth-api', 'passkeys'), ('auth-api', 'otp-sender'), ('auth-api', 'rate-limit'), ('auth-api', 'risk-engine'),
        ('auth-api', 'users-db'), ('auth-api', 'sessions'), ('risk-engine', 'users-db'), ('rate-limit', 'users-db')]
OW = {'ingest': (-760, 120), 'tiler': (-470, 60), 'cloud-mask': (-560, 300), 'detector': (-260, 250), 'alerts': (-140, 60), 'archive': (-800, 380)}
OW_E = [('ingest', 'tiler'), ('ingest', 'archive'), ('tiler', 'cloud-mask'), ('cloud-mask', 'detector'), ('detector', 'alerts'), ('tiler', 'detector')]
FL = {'fleet-state': (-700, 820), 'route-planner': (-420, 700), 'vision': (-200, 880), 'chargers': (-760, 1050), 'task-queue': (-430, 1000), 'safety': (-160, 1080)}
FL_E = [('fleet-state', 'route-planner'), ('route-planner', 'vision'), ('fleet-state', 'chargers'), ('fleet-state', 'task-queue'), ('task-queue', 'route-planner'), ('vision', 'safety')]
CLUSTERS = [('Northbank', 'banking · sign-up & accounts', NB, NB_E, VIO, (1260, 175)), ('Orbitwatch', 'satellite imagery', OW, OW_E, BLUE, (-470, -30)),
            ('Fleetline', 'warehouse robots', FL, FL_E, (226, 120, 40), (-460, 600))]
MODES = ['Product', 'Security', 'Engineering', 'QA']; MCOL = [VIO, GREEN, BLUE, TEAL]
TEAM = ['Design team', 'Security team', 'Backend team', 'QA team']
BADGE = {
    'Product': {'web-app': 'Sign up · Log in · Reset', 'auth-api': '3 user flows', 'passkeys': 'Face ID or key', 'otp-sender': 'SMS or email code',
                'rate-limit': 'friendly lockout screen', 'risk-engine': '“Is this you?” prompt', 'sessions': 'stay signed in 30 days', 'users-db': 'profile & settings'},
    'Security': {'web-app': 'TLS only', 'auth-api': 'secrets in vault', 'passkeys': 'phishing-proof', 'otp-sender': '! codes live 10 min',
                 'rate-limit': '5 tries, then lock', 'risk-engine': 'new-device check', 'sessions': 'rotated hourly', 'users-db': 'encrypted at rest'},
    'Engineering': {'web-app': 'Next.js · 14 routes', 'auth-api': 'POST /signup · p99 120 ms', 'passkeys': 'WebAuthn', 'otp-sender': 'queue · 3 workers',
                    'rate-limit': 'Redis · 0.4 ms', 'risk-engine': 'model v4 · 9 ms', 'sessions': 'Redis cluster', 'users-db': 'Postgres · 42 migrations'},
    'QA': {'web-app': '✓ 36 tests', 'auth-api': '✓ 48 tests', 'passkeys': '✓ 12 tests', 'otp-sender': '✓ 9 tests', 'rate-limit': '✓ 7 tests',
           'risk-engine': '✓ 15 tests', 'sessions': '✓ 11 tests', 'users-db': '✓ 22 tests'}}
OTHER = {'Product': '{n} screens', 'Security': '✓ no open issues', 'Engineering': '{n} services · healthy', 'QA': '✓ {t} tests passing'}

# ------------------------------------------------------------------------------------------------- timing (scene u)
REG0, REG1 = 11.6, 14.6            # the sign-up
ONE0, ONE1 = 14.9, 16.0            # pull back: every startup on one map
CLICKS = [17.1, 18.1, 19.1, 20.1]  # the overlay switch
ZM0, ZM1 = 21.2, 22.3              # into auth-api, the code opens
EN0 = 23.2                         # the line turns into English
STEPS = [(11.6, 12.5, ['web-app', 'auth-api', 'users-db']), (12.5, 13.1, ['rate-limit', 'risk-engine']), (13.1, 13.7, ['passkeys']),
         (13.7, 14.3, ['otp-sender']), (14.3, 14.9, ['sessions'])]

def mode_at(u):
    """(mode index, blend 0..1 from previous) of the overlay switch"""
    if u < CLICKS[0]: return 0, 1.0
    i = max(j for j, c in enumerate(CLICKS) if u >= c)
    return i, sm(sg(u, CLICKS[i] + 0.08, CLICKS[i] + 0.45))

def view(u):
    """world -> screen: scale and offset. Register: identity. One map: everything. Zoom: into auth-api."""
    s0, o0 = 1.0, np.array([0.0, 0.0])
    s1 = 0.66; c1 = np.array([410.0, 540.0]); o1 = np.array([W / 2, H / 2 + 40]) - c1 * s1
    k = sm(sg(u, ONE0, ONE1)); s = math.exp(lerp(math.log(s0), math.log(s1), k)); o = o0 * (1 - k) + o1 * k
    k3 = sm(sg(u, 16.3, 17.0))                   # then lean in on Northbank while the overlay switches
    s3 = 0.9; c3 = np.array([1060.0, 560.0]); o3 = np.array([W / 2 + 120, H / 2 + 50]) - c3 * s3
    s = math.exp(lerp(math.log(s), math.log(s3), k3)); o = o * (1 - k3) + o3 * k3
    if u > ZM0:
        z = sm(sg(u, ZM0, ZM1)); a = np.array(NB['auth-api'], float); p = a * s + o
        s2 = s * lerp(1, 5.0, z); o = p - a * s2 + (np.array([W / 2, H / 2]) - p) * z; s = s2
    return s, o

def rr(d, box, r, fill=None, outline=None, width=1): d.rounded_rectangle([int(v) for v in box], radius=int(r), fill=fill, outline=outline, width=int(width))

def shadow(im, box, r, a=26, blur=18, dy=10):
    x0, y0, x1, y1 = [int(v) for v in box]; pad = blur * 3
    sh = Image.new('L', (x1 - x0 + 2 * pad, y1 - y0 + 2 * pad), 0); ImageDraw.Draw(sh).rounded_rectangle([pad, pad, pad + x1 - x0, pad + y1 - y0], radius=int(r), fill=a)
    sh = sh.filter(ImageFilter.GaussianBlur(blur)); blk = Image.new('RGB', sh.size, (20, 26, 50)); im.paste(blk, (x0 - pad, y0 - pad + dy), sh)

# ------------------------------------------------------------------------------------------------- wall3
def node(d, im, x, y, s, name, col, on=0.0, badge=None, bcol=None, ba=1.0, big=True):
    w, h = (215 if big else 170) * s, 54 * s
    box = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
    if s > 0.5: shadow(im, box, 12 * s, a=int(18 + 20 * on), blur=max(2, int(10 * s)), dy=int(5 * s))
    rr(d, box, 12 * s, fill=mix(WHITE, mix(col, WHITE, 0.86), on), outline=mix(LINE, col, 0.35 + 0.65 * on), width=max(1, (1.5 + 1.5 * on) * s))
    d.ellipse([x - w / 2 + 16 * s, y - 6 * s, x - w / 2 + 28 * s, y + 6 * s], fill=col)
    d.text((x - w / 2 + 38 * s, y), name, font=FT(max(6, 21 * s), 'SemiBold'), fill=INK, anchor='lm')
    if badge and ba > 0.01:
        warn = badge.startswith('!'); t = badge.lstrip('! '); c = AMBER if warn else (bcol or MUTE)
        f = FT(max(6, 19 * s), 'SemiBold'); tw = d.textlength(t, font=f) + 26 * s
        bx = (x - tw / 2, y + h / 2 + 8 * s, x + tw / 2, y + h / 2 + 40 * s)
        rr(d, bx, 13 * s, fill=mix(WHITE, mix(c, WHITE, 0.85), ba), outline=mix(WHITE, c, 0.6 * ba), width=max(1, s))
        d.text(((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2), t, font=f, fill=mix(WHITE, c, ba), anchor='mm')

def edge(d, p, q, s, col, a, pulse=None):
    d.line([tuple(p), tuple(q)], fill=mix(BG, col, a), width=max(1, int(2.2 * s)))
    if pulse is not None:
        for k in (pulse % 1.0, (pulse + 0.5) % 1.0):
            m = p + (q - p) * k; r = 5 * s; d.ellipse([m[0] - r, m[1] - r, m[0] + r, m[1] + r], fill=col)

def card_signup(im, d, u, a):
    """the Northbank sign-up card on the left: email, password, passkey, code, done"""
    if a <= 0: return
    dx = -60 * (1 - a); x0, y0, x1, y1 = 130 + dx, 150, 700 + dx, 930
    shadow(im, (x0, y0, x1, y1), 28, a=int(34 * a)); rr(d, (x0, y0, x1, y1), 28, fill=WHITE, outline=LINE, width=2)
    d.rounded_rectangle([x0 + 40, y0 + 40, x0 + 84, y0 + 84], radius=12, fill=(18, 40, 90)); d.text((x0 + 62, y0 + 62), 'N', font=FD(26), fill=WHITE, anchor='mm')
    d.text((x0 + 100, y0 + 62), 'Northbank', font=FD(26), fill=INK, anchor='lm')
    step = 0 if u < 13.1 else 1 if u < 13.7 else 2 if u < 14.3 else 3
    titles = ['Create your account', 'Add a passkey', 'Check your phone', 'You’re in']
    subs = ['Open an account in two minutes.', 'Sign in with your face or fingerprint.', 'We sent a 6-digit code to •••• 4417.', 'Your account is ready.']
    d.text((x0 + 40, y0 + 140), titles[step], font=FD(40), fill=INK); d.text((x0 + 40, y0 + 196), subs[step], font=FT(20), fill=MUTE)
    for i in range(4):                                                    # progress dots
        c = VIO if i <= step else LINE; d.rounded_rectangle([x0 + 40 + i * 62, y0 + 236, x0 + 92 + i * 62, y0 + 242], radius=3, fill=c)
    fy = y0 + 290
    if step == 0:
        email = 'maya@studio.design'; n = int(len(email) * sg(u, 11.75, 12.35))
        d.text((x0 + 40, fy), 'Email', font=FT(17, 'SemiBold'), fill=MUTE)
        rr(d, (x0 + 40, fy + 28, x1 - 40, fy + 92), 14, fill=WHITE, outline=VIO if u < 12.5 else LINE, width=2)
        d.text((x0 + 60, fy + 60), email[:n] + ('|' if u < 12.45 and int(u * 3) % 2 == 0 else ''), font=FT(22), fill=INK, anchor='lm')
        if u > 12.35: d.text((x1 - 60, fy + 60), '✓', font=FT(24, 'SemiBold'), fill=GREEN, anchor='rm')
        fy += 130; d.text((x0 + 40, fy), 'Password', font=FT(17, 'SemiBold'), fill=MUTE)
        rr(d, (x0 + 40, fy + 28, x1 - 40, fy + 92), 14, fill=WHITE, outline=VIO if u >= 12.5 else LINE, width=2)
        k = sg(u, 12.5, 13.0); nd = int(14 * k)
        for i in range(nd): d.ellipse([x0 + 62 + i * 22, fy + 52, x0 + 76 + i * 22, fy + 66], fill=INK)
        cols = [(220, 80, 70), AMBER, (150, 180, 50), GREEN]; lv = min(3, int(k * 4))
        for i in range(4): d.rounded_rectangle([x0 + 40 + i * 126, fy + 108, x0 + 156 + i * 126, fy + 116], radius=4, fill=cols[lv] if i <= lv and k > 0 else LINE)
        d.text((x0 + 40, fy + 130), ['', 'Weak', 'Okay', 'Good', 'Strong · not found in any breach'][lv + 1 if k > 0 else 0], font=FT(17, 'SemiBold'), fill=cols[lv] if k > 0 else MUTE)
        fy += 200; rr(d, (x0 + 40, fy, x1 - 40, fy + 68), 16, fill=VIO); d.text(((x0 + x1) / 2, fy + 34), 'Continue', font=FT(22, 'SemiBold'), fill=WHITE, anchor='mm')
        fy += 96; d.text(((x0 + x1) / 2, fy), 'or continue with SSO  ·  magic link', font=FT(17), fill=MUTE, anchor='mm')
    elif step == 1:
        cx, cy = (x0 + x1) / 2, fy + 170; pr = sg(u, 13.15, 13.6)
        d.ellipse([cx - 110, cy - 110, cx + 110, cy + 110], outline=LINE, width=6)
        d.arc([cx - 110, cy - 110, cx + 110, cy + 110], -90, -90 + 360 * pr, fill=VIO, width=6)
        for i in range(5):                                                # a fingerprint, drawn as arcs
            r = 22 + i * 15; d.arc([cx - r, cy - r * 1.15, cx + r, cy + r * 1.15], 200 + i * 6, 340 - i * 4, fill=mix(LINE, VIO, pr), width=5)
        d.text((cx, cy + 160), 'Passkey saved on this device' if pr >= 1 else 'Touch the sensor…', font=FT(20, 'SemiBold'), fill=GREEN if pr >= 1 else MUTE, anchor='mm')
    elif step == 2:
        code = '481903'; n = int(6 * sg(u, 13.75, 14.15)) if u < 14.3 else 6
        for i in range(6):
            bx = x0 + 40 + i * 82; rr(d, (bx, fy + 60, bx + 68, fy + 146), 14, fill=WHITE, outline=VIO if i == n else (INK if i < n else LINE), width=2)
            if i < n: d.text((bx + 34, fy + 103), code[i], font=FD(40), fill=INK, anchor='mm')
        d.text((x0 + 40, fy + 190), 'Code expires in 9:58  ·  Resend', font=FT(18), fill=MUTE)
    else:
        cx, cy = (x0 + x1) / 2, fy + 150; k = ease_out(sg(u, 14.3, 14.6))
        d.ellipse([cx - 80 * k, cy - 80 * k, cx + 80 * k, cy + 80 * k], fill=GREEN)
        if k > 0.6: d.line([(cx - 34, cy + 2), (cx - 8, cy + 28), (cx + 38, cy - 24)], fill=WHITE, width=10, joint='curve')
        for i, t in enumerate(['✓ Email verified', '✓ Passkey added', '✓ Two-factor on']):
            d.text((x0 + 150, cy + 130 + i * 40), t, font=FT(20, 'SemiBold'), fill=GREEN)

def toggle(d, im, u):
    a = sm(sg(u, ONE1 - 0.3, ONE1 + 0.2)) * (1 - sm(sg(u, ZM0, ZM0 + 0.4)))
    if a <= 0: return
    mi, k = mode_at(u); segw, segh = 210, 58; x0 = W / 2 - 2 * segw - 8; y0 = 44 - 30 * (1 - a)
    shadow(im, (x0 - 8, y0 - 8, x0 + 4 * segw + 24, y0 + segh + 8), 36, a=int(30 * a))
    rr(d, (x0 - 8, y0 - 8, x0 + 4 * segw + 24, y0 + segh + 8), 36, fill=WHITE, outline=LINE, width=2)
    d.text((x0 - 30, y0 + segh / 2), 'Overlay', font=FT(20, 'SemiBold'), fill=MUTE, anchor='rm')
    prev = mi - 1 if mi > 0 else 0; px = lerp(x0 + prev * (segw + 8 / 3), x0 + mi * (segw + 8 / 3), k)
    c = mix(MCOL[prev], MCOL[mi], k); rr(d, (px, y0, px + segw, y0 + segh), 29, fill=c)
    for i, m in enumerate(MODES):
        sx = x0 + i * (segw + 8 / 3); sel = (i == mi) * k + (i == prev) * (1 - k) if mi != prev else float(i == mi)
        d.text((sx + segw / 2, y0 + segh / 2), m, font=FT(22, 'SemiBold'), fill=mix(INK, WHITE, sel), anchor='mm')
    # who is looking
    ti = mi if (k > 0.5 or mi == 0) else mi - 1
    tx = W - 70; d.text((tx, y0 + segh / 2 - 12), TEAM[ti] + '’s view', font=FD(26), fill=mix(INK, MCOL[ti], 0.3), anchor='rm')
    d.text((tx, y0 + segh / 2 + 18), 'same project, their perspective', font=FT(17), fill=MUTE, anchor='rm')
    # the cursor, moving to each segment and clicking
    tgt = None
    for j, cl in enumerate(CLICKS):
        if u < cl + 0.5: tgt = (j, cl); break
    if tgt and u > ONE1:
        j, cl = tgt; jx = x0 + j * (segw + 8 / 3) + segw * 0.6; pj = x0 + max(0, j - 1) * (segw + 8 / 3) + segw * 0.6 if j > 0 else W / 2 + 300
        mv = sm(sg(u, cl - 0.6, cl - 0.05)); cx = lerp(pj, jx, mv); cy = lerp(y0 + segh + 140, y0 + segh * 0.7, mv) if j == 0 else y0 + segh * 0.7
        if 0 <= u - cl < 0.4:
            r = 10 + 60 * (u - cl); d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=mix(WHITE, c, 1 - (u - cl) / 0.4), width=3)
        pts = [(cx, cy), (cx, cy + 34), (cx + 9, cy + 26), (cx + 16, cy + 42), (cx + 22, cy + 39), (cx + 15, cy + 23), (cx + 26, cy + 23)]
        d.polygon(pts, fill=INK, outline=WHITE)

CODE = ['def log_in(user, password):', '    if not verify(password, user.hash):', '        user.failed_logins += 1',
        '        if user.failed_logins >= 5:', '            lock(user, minutes=15)', '        return Denied()', '    user.failed_logins = 0',
        '    return start_session(user)']

def code_scene(im, d, u):
    a = sm(sg(u, ZM0 + 0.65, ZM0 + 1.1))
    if a <= 0: return
    sc_in = lerp(0.9, 1.0, ease_out(sg(u, ZM0 + 0.65, ZM1 + 0.3)))
    z = sm(sg(u, ZM1 + 0.1, EN0 - 0.2))                                      # zoom onto lines 4-5
    e = sm(sg(u, EN0, EN0 + 0.7))                                           # code -> English
    s = lerp(1.0, 1.75, z) * sc_in; cx, cy = W / 2, H / 2; fy = lerp(0, 3.5 * 52 - 4 * 52 + 26, z)
    base = Image.new('RGB', (W, H), BG); bd = ImageDraw.Draw(base)
    x0, y0 = cx - 620 * s, cy - (300 + fy) * s; x1, y1 = cx + 620 * s, y0 + 600 * s
    shadow(base, (x0, y0, x1, y1), 24 * s, a=30); rr(bd, (x0, y0, x1, y1), 24 * s, fill=WHITE, outline=LINE, width=2)
    bd.text((x0 + 40 * s, y0 + 46 * s), 'auth/login.py', font=MONO(22 * s), fill=MUTE, anchor='lm')
    bd.text((x1 - 40 * s, y0 + 46 * s), 'auth-api · Northbank', font=FT(20 * s, 'SemiBold'), fill=VIO, anchor='rm')
    bd.line([(x0, y0 + 86 * s), (x1, y0 + 86 * s)], fill=LINE, width=2)
    for i, ln in enumerate(CODE):
        ly = y0 + (130 + i * 52) * s; hl = i in (3, 4)
        if hl and u > ZM1 + 0.1:
            ha = sm(sg(u, ZM1 + 0.1, ZM1 + 0.5)); bd.rectangle([x0 + 2, ly - 24 * s, x1 - 2, ly + 26 * s], fill=mix(WHITE, mix(VIO, WHITE, 0.88), ha))
        dim = 1 - 0.75 * z * (not hl)
        bd.text((x0 + 40 * s, ly), str(i + 1), font=MONO(20 * s), fill=mix(WHITE, (170, 175, 188), dim), anchor='lm')
        col = mix(WHITE, INK, dim)
        bd.text((x0 + 90 * s, ly), ln, font=MONO(24 * s), fill=col, anchor='lm')
    if e > 0:                                                               # the two lines fold into one plain sentence
        ov = Image.new('RGB', (W, H), BG); od = ImageDraw.Draw(ov)
        rr(od, (x0, y0, x1, y1), 24 * s, fill=WHITE, outline=LINE, width=2)
        pill = 'Plain English'; f = FT(24, 'SemiBold'); tw = od.textlength(pill, font=f) + 44
        rr(od, (cx - tw / 2, cy - 190, cx + tw / 2, cy - 140), 25, fill=mix(VIO, WHITE, 0.86)); od.text((cx, cy - 165), pill, font=f, fill=VIO, anchor='mm')
        for j, t in enumerate(['After five wrong passwords,', 'the account locks for 15 minutes.']):
            od.text((cx, cy - 40 + j * 84 + 18 * (1 - e)), t, font=FD(64), fill=INK, anchor='mm')
        od.text((cx, cy + 170), 'auth/login.py · lines 4–5', font=MONO(22), fill=MUTE, anchor='mm')
        base = Image.blend(base, ov, e)
    im.paste(Image.blend(im, base, a))

def wall3(u):
    im = Image.new('RGB', (W, H), BG); d = ImageDraw.Draw(im)
    if u < REG0 - 0.6:                                                      # idle: Northbank's home, quiet
        d.text((W / 2, H / 2 - 20), 'Northbank', font=FD(96), fill=INK, anchor='mm'); d.text((W / 2, H / 2 + 60), 'Banking that answers back.', font=FT(30), fill=MUTE, anchor='mm')
        return im
    s, o = view(u); P = lambda p: np.array(p, float) * s + o
    mi, mk = mode_at(u); modes_on = u >= ONE1 - 0.2
    reg = 1 - sm(sg(u, ONE0, ONE0 + 0.6)); one = sm(sg(u, ONE0, ONE1)); fade_out = 1 - sm(sg(u, ZM0 + 0.2, ZM0 + 0.6))
    for name, sub, nodes, edges, col, lab in CLUSTERS:
        hero = name == 'Northbank'; ca = 1.0 if hero else one * (1 - sm(sg(u, 16.3, 16.9)))
        if ca <= 0.01: continue
        ca *= fade_out
        mcol = MCOL[mi] if modes_on else col
        for a_, b_ in edges:
            act = 0.0
            if hero and u < ONE0:
                for t0, t1, ns in STEPS:
                    if t0 <= u and (a_ in ns or b_ in ns): act = max(act, 1 - 0.6 * sm(sg(u, t1, t1 + 0.6)))
            pulse = (u * 1.4 + hash(a_) % 7 / 7) if (act > 0.3 or (modes_on and hero)) else None
            edge(d, P(nodes[a_]), P(nodes[b_]), s, mix(LINE, mcol if modes_on else col, (0.35 + 0.65 * act) * ca), 1.0, pulse if ca > 0.5 else None)
        for nm, p in nodes.items():
            q = P(p); on = 0.0
            if hero and u < ONE0 + 0.4:
                for t0, t1, ns in STEPS:
                    if t0 <= u and nm in ns: on = max(on, 1 - 0.7 * sm(sg(u, t1, t1 + 0.6)))
            badge = None; ba = 0
            if modes_on:
                m = MODES[mi]; ba = mk * ca
                badge = BADGE[m][nm] if hero else (OTHER[m].format(n=len(nodes) + 2, t=60 + 13 * len(nm)) if nm == list(nodes)[0] else None)
            ncol = mix(col, MCOL[mi], 0.6) if modes_on else col
            if modes_on and hero and mi > 0 and mk < 1:                       # the previous view's badges hand over
                node(d, im, q[0], q[1], s, nm, mix(LINE, ncol, ca), on, BADGE[MODES[mi - 1]][nm], MCOL[mi - 1], (1 - mk) * ca, big=hero)
                if mk < 0.5: continue
            node(d, im, q[0], q[1], s, nm, mix(LINE, ncol, ca), on, badge, MCOL[mi], ba, big=hero)
        lp = P(lab); la = ca
        if la > 0.01:
            d.text((lp[0], lp[1]), name, font=FD(max(8, 40 * s)), fill=mix(BG, INK, la), anchor='mm')
            d.text((lp[0], lp[1] + 40 * s), sub, font=FT(max(6, 20 * s)), fill=mix(BG, MUTE, la), anchor='mm')
    ra = sm(sg(u, 14.35, 14.8)) * (1 - sm(sg(u, 16.5, 16.9)))
    if ra > 0:                                                              # what reliable code earned Northbank
        bx = (260, 945 + 30 * (1 - ra), W - 260, 1060 + 30 * (1 - ra)); shadow(im, bx, 24, a=int(30 * ra))
        rr(d, bx, 24, fill=mix(BG, WHITE, ra), outline=mix(BG, LINE, ra), width=2)
        stats = [('0', 'sign-up bugs reached customers'), ('4.8★', 'app rating'), ('+34%', 'more sign-ups finished'), ('+22%', 'revenue this quarter')]
        cw = (bx[2] - bx[0]) / 4
        for i, (n_, t_) in enumerate(stats):
            k = sm(sg(u, 14.45 + 0.18 * i, 14.85 + 0.18 * i)) * ra; cx_ = bx[0] + cw * (i + 0.5)
            d.text((cx_, bx[1] + 46), n_, font=FD(44), fill=mix(WHITE, GREEN if i != 1 else INK, k), anchor='mm')
            d.text((cx_, bx[1] + 90), t_, font=FT(18), fill=mix(WHITE, MUTE, k), anchor='mm')
    ca_ = sm(sg(u, 16.9, 17.3)) * (1 - sm(sg(u, ZM0 - 0.1, ZM0 + 0.3)))    # after the results strip has gone, so they never overlap
    if one > 0.05 and ca_ > 0:
        d.text((W / 2, H - 52), 'All your projects · one map', font=FT(22, 'SemiBold'), fill=mix(BG, MUTE, one * fade_out * ca_), anchor='mm')
    if reg > 0 and u < ONE0 + 0.6:                                          # overlay lines: the card's fields to the services they call
        card_signup(im, d, min(u, ONE0), reg * sm(sg(u, REG0 - 0.6, REG0)))
        if u >= REG0 and reg > 0.5:
            fld = (700, 470 if u < 13.1 else 520); tgt = {0: 'web-app', 1: 'passkeys', 2: 'otp-sender', 3: 'sessions'}[0 if u < 13.1 else 1 if u < 13.7 else 2 if u < 14.3 else 3]
            q = P(NB[tgt]); c = VIO
            for k in range(26):
                if k % 2: continue
                p0 = np.array(fld) + (q - np.array(fld)) * (k / 26); p1 = np.array(fld) + (q - np.array(fld)) * ((k + 1) / 26)
                d.line([tuple(p0), tuple(p1)], fill=mix(BG, c, reg), width=2)
    toggle(d, im, u)
    code_scene(im, d, u)
    return im

# ------------------------------------------------------------------------------------------------- holograms (additive: black = nothing)
HOLO = {'holo1': ('orbitwatch', 'satellite imagery · 214 orbits', ['ingest', 'tiler', 'cloud-mask', 'detector', 'alerts', 'archive', 'api', 'dashboard'], (90, 170, 255)),
        'holo2': ('fleetline', 'warehouse robots · 64 on shift', ['fleet-state', 'route-planner', 'vision', 'chargers', 'task-queue', 'safety', 'telemetry', 'ops-ui'], (255, 170, 80))}
HPOS = [(150, 250), (370, 180), (330, 400), (560, 300), (690, 170), (140, 500), (520, 520), (680, 450)]
RESULTS = {'holo1': (0.8, [('2 days', 2, ' days', 'for a new engineer to understand the code', 'was 3 weeks'), ('4 min', 4, ' min', 'to trace a bug to its exact line', 'was half a day'),
                           ('31 h', 31, ' h', 'saved per engineer, every month', 'less time reading, more shipping')]),
           'holo2': (6.9, [('68%', 68, '%', 'of new code reused from the library', 'tested once, used everywhere'), ('-64%', 64, '%', 'tokens per feature', '1.9M down to 0.7M'),
                           ('$4,100', 4100, '', 'saved on AI this month', 'no wheel rebuilt twice')])}
HE = [(0, 1), (0, 5), (1, 2), (2, 3), (1, 3), (3, 4), (3, 6), (6, 7), (4, 7)]

def holo(name, u, Wh=1280, Hh=720):
    title, sub, names, col = HOLO[name]
    im = Image.new('RGB', (Wh, Hh), (0, 0, 0)); d = ImageDraw.Draw(im)
    c2 = tuple(int(c * 0.45) for c in col)
    d.rounded_rectangle([12, 12, Wh - 12, Hh - 12], radius=26, outline=c2, width=3)
    d.text((48, 50), title, font=FD(40), fill=col, anchor='lm'); d.text((48, 92), sub, font=FT(22), fill=c2, anchor='lm')
    d.text((Wh - 48, 50), 'Plovane map', font=FT(22, 'SemiBold'), fill=col, anchor='rm')
    oy = 80
    for a_, b_ in HE:
        p, q = np.array(HPOS[a_]) + (0, oy), np.array(HPOS[b_]) + (0, oy); d.line([tuple(p), tuple(q)], fill=c2, width=3)
        k = (u * 0.7 + (a_ * 3 + b_) * 0.13) % 1.0; m = p + (q - p) * k; d.ellipse([m[0] - 6, m[1] - 6, m[0] + 6, m[1] + 6], fill=(255, 255, 255))
    for i, (x, y) in enumerate(HPOS):
        y += oy; pul = 0.5 + 0.5 * math.sin(u * 2.2 + i)
        d.rounded_rectangle([x - 86, y - 26, x + 86, y + 26], radius=12, fill=tuple(int(c * (0.10 + 0.06 * pul)) for c in col), outline=col, width=2)
        d.text((x, y), names[i], font=FT(21, 'SemiBold'), fill=(235, 240, 255), anchor='mm')
        d.text((x, y + 44), '✓ healthy', font=FT(16), fill=(110, 220, 150), anchor='mm')
    t0, rows = RESULTS[name]; x0 = 800
    a0 = sm(sg(u, t0, t0 + 0.5))
    if a0 > 0:
        d.text((x0, 150), 'What changed with Plovane', font=FT(24, 'SemiBold'), fill=tuple(int(c * a0) for c in col), anchor='lm')
        for i, (txt, val, suf, what, was) in enumerate(rows):
            k = sm(sg(u, t0 + 0.4 + i * 0.55, t0 + 1.4 + i * 0.55))
            if k <= 0: continue
            y = 220 + i * 150; v = int(round(val * k))
            num = txt if k >= 1 else (('-' if txt.startswith('-') else '') + ('$' if txt.startswith('$') else '') + (f'{v:,}' if val > 999 else str(v)) + suf)
            wc = tuple(int(c * k) for c in (240, 245, 255))
            d.text((x0, y + 10), num, font=FD(64), fill=wc, anchor='lm')
            d.text((x0, y + 62), what, font=FT(21, 'SemiBold'), fill=tuple(int(c * k) for c in col), anchor='lm')
            d.text((x0, y + 90), was, font=FT(18), fill=tuple(int(c * 0.5 * k) for c in col), anchor='lm')
    g = im.filter(ImageFilter.GaussianBlur(10)); return Image.fromarray(np.clip(np.asarray(im, np.float32) + np.asarray(g, np.float32) * 0.9, 0, 255).astype(np.uint8))

def write(name, fn, size):
    p = os.path.join(OUT, name + '.mp4')
    ff = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{size[0]}x{size[1]}', '-r', str(FPS), '-i', '-',
                           '-c:v', 'libx264', '-crf', '14', '-preset', 'medium', '-pix_fmt', 'yuv420p', p], stdin=subprocess.PIPE)
    for f in range(N): ff.stdin.write(np.asarray(fn(f / FPS).convert('RGB')).tobytes())
    ff.stdin.close(); ff.wait(); print('wrote', p, N, 'frames')

if __name__ == '__main__':
    what = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if what == 'still':
        for v in sys.argv[2].split(','): wall3(float(v)).save(os.path.join(OUT, f'w_{float(v):05.2f}.png'))
    if what in ('wall3', 'all'): write('wall3', wall3, (W, H))
    for h in ('holo1', 'holo2'):
        if what in (h, 'all'): write(h, lambda u, h=h: holo(h, u), (1280, 720))
