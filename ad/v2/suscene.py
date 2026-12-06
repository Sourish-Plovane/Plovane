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

def blender(u):
    k = 1 + min(SU_N - 1, int(round(u * 30))); p = os.path.join(SU_DIR, f'f_{k:04d}.png')
    if not os.path.exists(p): return None
    im = cv2.cvtColor(cv2.imread(p), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    return cv2.resize(im, (RW, RH), interpolation=cv2.INTER_CUBIC) if (im.shape[1], im.shape[0]) != (RW, RH) else im

def su_frame(u, L):
    if u >= HAND: return wall(u)
    b = blender(u)
    if b is None: return wall(u)                                     # look-dev without the Blender frames
    k = smooth(seg(u, HAND - 0.3, HAND))
    return b if k <= 0 else b * (1 - k) + wall(u) * k
