import cv2, numpy as np
DIS = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
def flow(a, b):
    ga = cv2.cvtColor(cv2.resize(a, (960, 540), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    gb = cv2.cvtColor(cv2.resize(b, (960, 540), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    f = DIS.calc(ga, gb, None); f = cv2.GaussianBlur(f, (0, 0), 2.0)
    return cv2.resize(f, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_LINEAR) * (a.shape[1] / 960)
_G = None
def grid(h, w):
    global _G
    if _G is None or _G[0].shape != (h, w):
        _G = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return _G
def mid(a, b, al, fab=None, fba=None):
    """frame at fraction al between a and b (uint8 BGR)"""
    al = float(al)
    if al <= 1e-4: return a
    if al >= 1 - 1e-4: return b
    fab = flow(a, b) if fab is None else fab; fba = flow(b, a) if fba is None else fba
    h, w = a.shape[:2]; X, Y = grid(h, w)
    wa = cv2.remap(a, X - al * fab[..., 0], Y - al * fab[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    wb = cv2.remap(b, X - (1 - al) * fba[..., 0], Y - (1 - al) * fba[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    out = wa * (1 - al) + wb * al
    err = cv2.GaussianBlur(np.abs(wa - wb).max(2), (0, 0), 3)
    k = np.clip((err - 18) / 30, 0, 1)[..., None]                     # flow disagrees: fall back to a plain blend there
    blend = a.astype(np.float32) * (1 - al) + b.astype(np.float32) * al
    return np.clip(out * (1 - k) + blend * k, 0, 255).astype(np.uint8)
