# Swaps the startup names in the rendered Blender rooms: adds the tone-matched difference between new- and old-name
# screen textures (both rendered with PYTHONHASHSEED=0 from suscreens.py / tools/suscreens_oldnames.py), projected with
# the scene camera (export_cam.py, bpy 4.2). usage: python namepatch.py <out_dir> <first frame> <last frame>
import json, os, sys, numpy as np, cv2
S = '/tmp/claude-0/-home-user-Plovane/ac62ef69-d19a-5965-abb4-f3ef96998170/scratchpad'
OLD = S + '/oldtex'; NEW = S + '/tex2'; SRC = '/home/user/Plovane/shots/su_orig'; DST = sys.argv[1]
cam = json.load(open(S + '/cam.json')); os.makedirs(DST, exist_ok=True)
def frames(p):
    c = cv2.VideoCapture(p); out = []
    while True:
        ok, f = c.read()
        if not ok: return out
        out.append(f)
F0, F1 = int(sys.argv[2]), int(sys.argv[3])
class Seq:
    def __init__(s, p):
        s.c = cv2.VideoCapture(p); s.i = -1; s.f = None
    def __getitem__(s, k):
        while s.i < k:
            ok, fr = s.c.read(); s.i += 1
            if ok: s.f = fr
        return s.f
tex = {s: (Seq(f'{OLD}/{s}.mp4'), Seq(f'{NEW}/{s}.mp4')) for s in ['holo1', 'holo2', 'wall3']}; log = open(f'{DST}/log_{F0}.txt', 'w')
for f in range(F0, F1 + 1):
    im = cv2.imread(f'{SRC}/f_{f:04d}.png').astype(np.float32) / 255; out = im.copy(); H_, W_ = im.shape[:2]
    for s, (to, tn) in tex.items():
        o = to[f - 1].astype(np.float32) / 255; n = tn[f - 1].astype(np.float32) / 255; th, tw = o.shape[:2]
        d = (np.abs(n - o).max(2) > 0.08).astype(np.uint8)
        nc, lab, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(d, np.ones((3, 3), np.uint8)))
        keep = np.zeros(nc, bool); keep[1:] = st[1:, 4] >= 40                 # letters, not single-pixel codec noise
        fm = keep[lab].astype(np.uint8); dm = cv2.dilate(fm, np.ones((7, 7), np.uint8))
        n = o + (n - o) * cv2.GaussianBlur(dm.astype(np.float32), (0, 0), 1.5)[..., None]
        if dm.sum() == 0: continue
        pts = cam['f'][str(f)][s]
        if min(p[4] for p in pts) <= 0.05: continue
        # four distinct uv corners
        cs = {}
        for u, v, x, y, z in pts: cs[(round(u), round(v))] = (x, y)
        if len(cs) < 4: continue
        src = np.float32([[u * tw, (1 - v) * th] for (u, v) in cs]); dst = np.float32([cs[k] for k in cs])
        Hm = cv2.getPerspectiveTransform(src[:4], dst[:4])
        wo = cv2.warpPerspective(o, Hm, (W_, H_), flags=cv2.INTER_AREA if False else cv2.INTER_LINEAR)
        scale = np.sqrt(abs(np.linalg.det(Hm[:2, :2]))) if True else 1
        wd = cv2.warpPerspective(n - o, Hm, (W_, H_), flags=cv2.INTER_LINEAR)
        wm = cv2.warpPerspective(np.ones((th, tw), np.float32), Hm, (W_, H_))
        reg = cv2.warpPerspective(cv2.dilate(dm, np.ones((41, 41), np.uint8)).astype(np.float32), Hm, (W_, H_)) * (wm > 0.99)
        ys, xs = np.nonzero(reg > 0.5)
        if len(ys) < 200: continue
        y0, y1, x0, x1 = max(ys.min() - 20, 0), min(ys.max() + 21, H_), max(xs.min() - 20, 0), min(xs.max() + 21, W_)
        R = im[y0:y1, x0:x1]; WO = wo[y0:y1, x0:x1]; WD = wd[y0:y1, x0:x1]; M = reg[y0:y1, x0:x1] > 0.5
        g = lambda x: cv2.cvtColor(x, cv2.COLOR_BGR2GRAY)
        Mi = cv2.warpPerspective(np.ones((th, tw), np.uint8), Hm, (W_, H_))[y0:y1, x0:x1] if False else (wm[y0:y1, x0:x1] > 0.99).astype(np.uint8)
        try:
            wp = np.eye(2, 3, dtype=np.float32)
            for sg0 in [3, 1.2]:
                _, wp = cv2.findTransformECC(cv2.GaussianBlur(g(WO), (0, 0), sg0), cv2.GaussianBlur(g(R), (0, 0), sg0), wp, cv2.MOTION_AFFINE,
                                             (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 200, 1e-6), Mi, 5)
            if np.abs(wp[:, 2]).max() < 25 and np.abs(wp[:, :2] - np.eye(2)).max() < 0.05:
                ww = lambda x: cv2.warpAffine(x, wp, (x.shape[1], x.shape[0]), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
                WO, WD = ww(WO), ww(WD)
        except cv2.error: wp = None
        ch0 = cv2.dilate((np.abs(WD).max(2) > 0.06).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
        if (ch0 & M).sum() > 150: M = ch0 & M
        best = None
        for sg in [0, 0.8, 1.4, 2.2, 3.2, 4.5, 6.5]:
            bo = cv2.GaussianBlur(WO, (0, 0), sg) if sg else WO
            A = np.stack([bo[M], np.ones_like(bo[M])], -1)            # per channel
            co, res = [], 0
            for c in range(3):
                x, *_ = np.linalg.lstsq(A[..., c, :] if A.ndim == 3 else A, R[..., c][M], rcond=None)
                co.append(x); res += np.mean((A[:, c, :] @ x - R[..., c][M]) ** 2)
            vr = sum(np.var(R[..., c][M]) for c in range(3)) + 1e-9
            if best is None or res < best[0]: best = (res, sg, co, 1 - res / vr)
        res, sg, co, r2 = best
        bo = cv2.GaussianBlur(WO, (0, 0), sg) if sg else WO
        bn = cv2.GaussianBlur(WO + WD, (0, 0), sg) if sg else WO + WD
        ch = np.abs(WD).max(2) > 0.06                                   # texture pixels that change
        tb = np.median(bo[M], 0); rb = np.median(R[M], 0)
        dev = np.abs(bo - tb).max(2); ink = ch & (np.abs(WO - tb).max(2) > 0.25) & M
        if ink.sum() < 15: ink = (dev >= np.percentile(dev[M], 99)) & M
        q = dev[ink] >= np.percentile(dev[ink], 70); te = bo[ink][q].mean(0); re = R[ink][q].mean(0)
        sl = np.where(np.abs(te - tb) > 0.05, (re - rb) / (te - tb + 1e-6), 0.0)
        mp = lambda x: rb + (x - tb) * sl
        wbg = (1 - cv2.dilate(ch.astype(np.uint8), np.ones((int(7 + 4 * sg) | 1,) * 2, np.uint8))).astype(np.float32)
        lowres = cv2.GaussianBlur((R - mp(bo)) * wbg[..., None], (0, 0), 8) / (cv2.GaussianBlur(wbg, (0, 0), 8)[..., None] + 1e-4)
        err = cv2.GaussianBlur(np.abs(R - mp(bo) - lowres).max(2), (0, 0), 6)
        vis = np.clip(1 - (err - 0.15) / 0.1, 0, 1)
        reg2 = cv2.GaussianBlur(cv2.dilate(ch.astype(np.uint8), np.ones((int(5 + 3 * sg) | 1,) * 2, np.uint8)).astype(np.float32), (0, 0), 1.5 + sg)
        wmc = cv2.GaussianBlur(wm[y0:y1, x0:x1], (0, 0), 1.0)
        k = (np.clip(reg2 * 2, 0, 1) * vis * wmc)[..., None]
        if os.environ.get('DBG'): print('dbg', s, 'vis_ch', round(float(vis[ch].mean()),3), 'k_ch', round(float(k[...,0][ch].mean()),3), 'tb', np.round(tb,2), 'te', np.round(te,2), 'rb', np.round(rb,2), 're', np.round(re,2), 'errmax', round(float(err[ch].max()),3))
        R = np.clip(R * (1 - k) + np.clip(mp(bn) + lowres, 0, 1) * k, 0, 1); gain = np.round(sl, 2)
        out[y0:y1, x0:x1] = R
        print(f, s, 'wp', None if wp is None else np.round(wp[:,2],2), 'sg', sg, 'r2', round(r2, 3), 'gain', np.round(gain, 2), file=log, flush=True)
    cv2.imwrite(f'{DST}/f_{f:04d}.png', (out * 255 + 0.5).astype(np.uint8))
