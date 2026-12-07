"""v6 startup rooms in the film: the Blender frames (shots/su/f_NNNN.png, scene time u = (n - 1) / 30) until the camera
has the wall screen filling the frame, then the screen's own 2D content (render/su/wall3.mp4) takes over.
su_frame(u, L) -> float RGB (RH, RW, 3).
"""
import os
from functools import lru_cache
import numpy as np, cv2
import film3 as F
from film3 import smooth, seg, RW, RH

SU_DIR = os.path.join(os.path.dirname(F.HERE), '..', 'shots', 'su'); SU_N = 661
WALL = os.path.join(F.HERE, 'render', 'su', 'wall3.mp4')
HAND = 21.8                                                          # the screen fills the frame (startups.py)

@lru_cache(2)
def _wall_frames():
    cap = cv2.VideoCapture(WALL); out = []
    while True:
        ok, fr = cap.read()
        if not ok: break
        out.append(fr)
    return out

def wall(u):
    fr = _wall_frames(); im = fr[min(len(fr) - 1, int(round(u * 30)))]
    im = cv2.cvtColor(im, cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    return cv2.resize(im, (RW, RH), interpolation=cv2.INTER_CUBIC) if (im.shape[1], im.shape[0]) != (RW, RH) else im

HOLO0, HOLO1 = 300, 310                                              # the camera flies through Fleetline's hologram here: fade it out
def _clean_through(k, im):
    """frame k with the hologram faded out: the clean frame HOLO1, aligned to k's camera (ORB homography), blended in"""
    cl = cv2.cvtColor(cv2.imread(os.path.join(SU_DIR, f'f_{HOLO1:04d}.png')), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    g = lambda x: cv2.cvtColor((cv2.resize(x, (960, 540)) * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY)
    o = cv2.ORB_create(5000); k1, d1 = o.detectAndCompute(g(cl), None); k2, d2 = o.detectAndCompute(g(im), None)
    m = sorted(cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(d1, d2), key=lambda q: q.distance)[:800]
    H, _ = cv2.findHomography(np.float32([k1[q.queryIdx].pt for q in m]), np.float32([k2[q.trainIdx].pt for q in m]), cv2.RANSAC, 3.0)
    sx = im.shape[1] / 960; S_ = np.diag([sx, sx, 1.0]); H = S_ @ H @ np.linalg.inv(S_)
    wcl = cv2.warpPerspective(cl, H, (im.shape[1], im.shape[0]), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    w = smooth((k - HOLO0) / (HOLO1 - HOLO0)); return im * (1 - w) + wcl * w

def blender(u):
    k = 1 + min(SU_N - 1, int(round(u * 30))); p = os.path.join(SU_DIR, f'f_{k:04d}.png')
    if not os.path.exists(p): return None
    im = cv2.cvtColor(cv2.imread(p), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    if HOLO0 < k < HOLO1: im = _clean_through(k, im)
    return cv2.resize(im, (RW, RH), interpolation=cv2.INTER_CUBIC) if (im.shape[1], im.shape[0]) != (RW, RH) else im

@lru_cache(1)
def _note():
    """a small, quiet note: the startups and their numbers are examples"""
    from PIL import Image, ImageDraw
    import film2 as F2
    im = Image.new('RGBA', (RW, RH), (0, 0, 0, 0)); d = ImageDraw.Draw(im); sc = RW / 1920
    f = F2.FT(16 * sc, 'Medium'); t = 'Illustrative examples'; tw = d.textlength(t, font=f); x1, y1 = RW - 36 * sc, RH - 30 * sc
    d.rounded_rectangle((x1 - tw - 28 * sc, y1 - 30 * sc, x1, y1), radius=int(15 * sc), fill=(20, 22, 30, 110))
    d.text((x1 - 14 * sc, y1 - 15 * sc), t, font=f, fill=(255, 255, 255, 235), anchor='rm')
    a = np.asarray(im).astype(np.float32) / 255; return a[..., :3], a[..., 3:]

def su_frame(u, L):
    im = _su_frame(u, L); col, al = _note(); k = smooth(seg(u, 0.6, 1.2)) * (1 - smooth(seg(u, L - 0.8, L - 0.3)))
    if k <= 0: return im
    return im * (1 - al * k) + col * al * k

def _su_frame(u, L):
    if u >= HAND: return wall(u)
    b = blender(u)
    if b is None: return wall(u)                                     # look-dev without the Blender frames
    k = smooth(seg(u, HAND - 0.3, HAND))
    return b if k <= 0 else b * (1 - k) + wall(u) * k
