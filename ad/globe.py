"""A realistic Earth for the ad, rendered from the real land/ocean map bundled in `global-land-mask` (pip).
Real coastlines; oceans with coastal shallows and a sun glint; climate-zone land colour; ice caps; drifting clouds;
a soft day/night edge; atmosphere glow. Orthographic view, any centre lon/lat.
render_globe(r, lon0, lat0, t) -> RGBA PIL image of size (2r+2*halo)^2 ; project(lat, lon, ...) -> screen xy or None.
"""
import math
import cv2
import numpy as np
from PIL import Image
from global_land_mask import globe as _glm

TW, TH = 4096, 2048
_tex = {}


def _noise(w, h, seed, octaves=(8, 16, 32, 64, 128), falloff=0.55):
    rng = np.random.default_rng(seed); out = np.zeros((h, w), np.float32); amp, tot = 1.0, 0.0
    for o in octaves:
        g = rng.random((max(2, o // 2), o)).astype(np.float32)
        g = np.concatenate([g, g[:, :1]], 1)                                    # wrap around in longitude
        out += amp * cv2.resize(g, (w + w // o, h), interpolation=cv2.INTER_CUBIC)[:, :w]; tot += amp; amp *= falloff
    return out / tot


def textures():
    """Equirectangular colour + cloud + land textures, built once."""
    if _tex: return _tex
    lat = np.linspace(90, -90, TH)[:, None] * np.ones((1, TW)); lon = np.linspace(-180, 180, TW)[None, :] * np.ones((TH, 1))
    land = _glm.is_land(np.clip(lat, -89.9, 89.9), np.clip(lon, -179.9, 179.9)).astype(np.float32)
    n = _noise(TW, TH, 1); n2 = _noise(TW, TH, 2, (32, 64, 128, 256))
    alat = np.abs(lat)
    # land colour: rainforest / savanna / temperate / boreal / tundra with soft transitions, deserts where they really are
    rain = np.array([30, 70, 32]); sav = np.array([110, 112, 60]); temp = np.array([62, 94, 46])
    boreal = np.array([40, 64, 40]); tundra = np.array([122, 118, 100]); desert = np.array([198, 166, 116]); ice = np.array([236, 240, 246])
    def w(c, s): return np.exp(-((alat - c) / s) ** 2)
    ws = [(rain, w(0, 9)), (sav, w(16, 6)), (temp, w(42, 10)), (boreal, w(58, 6)), (tundra, w(70, 5))]
    col = sum(c * wt[..., None] for c, wt in ws) / np.maximum(sum(wt for _, wt in ws), 1e-3)[..., None]
    inland = cv2.distanceTransform(land.astype(np.uint8), cv2.DIST_L2, 5)
    big = _noise(TW, TH, 3, (8, 16, 32, 64))
    des = np.zeros_like(lat)
    for la0, la1, lo0, lo1 in [(15, 33, -17, 60), (12, 30, 35, 60), (-32, -19, 115, 145), (-28, -17, 12, 26), (28, 37, -120, -103),
                               (38, 47, 88, 115), (36, 46, 52, 75), (-30, -18, -71, -68), (24, 32, 60, 72)]:
        box = (np.clip((lat - la0) / 3, 0, 1) * np.clip((la1 - lat) / 3, 0, 1) * np.clip((lon - lo0) / 4, 0, 1) * np.clip((lo1 - lon) / 4, 0, 1))
        des = np.maximum(des, box)
    des = np.clip(des * (0.55 + big) * (0.6 + np.clip(inland / 25, 0, 0.6)), 0, 1)
    col = col * (1 - des[..., None]) + desert * des[..., None]
    col = col * (0.80 + 0.40 * n2[..., None])
    icy = np.clip((alat - 70) / 6, 0, 1) + ((lat > 60) & (lon > -60) & (lon < -18)) * 1.0      # polar caps + Greenland
    icy = np.clip(icy + (lat < -62) * 1.0, 0, 1)[..., None]
    col = col * (1 - icy) + ice * icy
    # ocean: deep blue with lighter coastal shallows
    dist = cv2.distanceTransform((1 - land).astype(np.uint8), cv2.DIST_L2, 5)
    shallow = np.exp(-dist / 6.0)[..., None]
    ocean = np.array([6, 26, 64]) * (1 - shallow) + np.array([22, 86, 128]) * shallow
    ocean = ocean * (0.9 + 0.2 * n[..., None])
    soft = cv2.GaussianBlur(land, (0, 0), 0.8)[..., None]
    colour = ocean * (1 - soft) + col * soft
    # clouds: more at mid-latitudes and the equator, swirly
    c = _noise(TW, TH, 7, (16, 32, 64, 128, 256), 0.6)
    belt = 0.55 + 0.45 * (np.exp(-((alat - 50) / 14) ** 2) + 0.6 * np.exp(-(alat / 8) ** 2))
    clouds = np.clip((c * belt - 0.37) * 2.4, 0, 0.85)
    import os
    E = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assets', 'earth')
    if os.path.exists(os.path.join(E, 'earth-blue-marble.jpg')):                # NASA Blue Marble (public domain)
        rd = lambda f, m='RGB': np.asarray(Image.open(os.path.join(E, f)).convert(m).resize((TW, TH), Image.LANCZOS)).astype(np.float32) / 255
        bm = rd('earth-blue-marble.jpg'); colour = (bm ** 1.08) * 255                             # a touch deeper
        clouds = np.clip(rd('clouds.png', 'RGBA')[..., 3] * 0.85, 0, 0.85)
        night = rd('earth-night.jpg')
        _tex.update(night=night)
    _tex.update(colour=colour.astype(np.float32) / 255, clouds=clouds.astype(np.float32), land=land)
    return _tex


def _rot(lon0, lat0):
    a, b = math.radians(lon0), math.radians(lat0)
    Ry = np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])     # spin about the pole
    Rx = np.array([[1, 0, 0], [0, math.cos(b), math.sin(b)], [0, -math.sin(b), math.cos(b)]])     # tilt (north toward viewer)
    return Ry @ Rx


def render_globe(r, lon0=-30.0, lat0=22.0, t=0.0, halo=None, fx=0.0, fy=0.0):
    T = textures(); halo = halo or int(r * 0.22); S = 2 * (r + halo)
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32); x = (xx - S / 2 - fx) / r; y = -(yy - S / 2 - fy) / r
    rr = x * x + y * y; inside = rr <= 1.0; z = np.sqrt(np.clip(1 - rr, 0, 1))
    v = np.stack([x, y, z], -1) @ _rot(lon0, lat0).T                                         # view -> world
    lat = np.degrees(np.arcsin(np.clip(v[..., 1], -1, 1))); lon = np.degrees(np.arctan2(v[..., 0], v[..., 2]))
    mx = ((lon + 180) / 360 * TW).astype(np.float32) % TW; my = ((90 - lat) / 180 * (TH - 1)).astype(np.float32)
    col = cv2.remap(T['colour'], mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
    cmx = (mx + t * 6.0) % TW                                                                  # clouds drift
    cl = cv2.remap(T['clouds'], cmx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)[..., None]
    lnd = cv2.remap(T['land'], mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)[..., None]
    n = np.stack([x, y, z], -1); L = np.array([-0.55, 0.42, 0.72]); L /= np.linalg.norm(L)
    ndl = (n @ L)[..., None]
    day = np.clip(ndl * 1.25 + 0.15, 0, 1) ** 0.9
    H_ = L + np.array([0, 0, 1.0]); H_ /= np.linalg.norm(H_)
    spec = (np.clip(n @ H_, 0, 1) ** 140)[..., None] * (1 - lnd) * (1 - cl) * 0.45
    img = col * (0.06 + 0.94 * day)
    if 'night' in T:                                                                           # city lights on the night side
        nl = cv2.remap(T['night'], mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
        img = img + nl * np.array([1.0, 0.85, 0.6]) * np.clip(1 - day * 2.2, 0, 1) * 0.9 * (1 - cl)
    img = img * (1 - cl) + np.array([0.95, 0.97, 1.0]) * cl * (0.10 + 0.9 * day)
    img += spec * np.array([1.0, 0.95, 0.85])
    limb = (1 - z)[..., None] ** 3                                                             # atmosphere thickening at the edge
    img = img * (1 - 0.55 * limb) + np.array([0.35, 0.6, 1.0]) * 0.55 * limb * (0.25 + 0.75 * day)
    rgba = np.zeros((S, S, 4), np.float32); rgba[..., :3] = np.clip(img, 0, 1); rgba[..., 3] = inside
    # outer atmosphere glow
    d = np.sqrt(rr); g = np.clip(1 - (d - 1) / (halo / r), 0, 1) ** 2.2 * (d > 1)
    lit = np.clip((np.stack([x, y], -1) @ L[:2]) / np.maximum(d, 1e-3) * 0.6 + 0.55, 0.15, 1)
    ga = g * 0.75 * lit
    rgba[..., :3] = np.where((d > 1)[..., None], np.array([0.4, 0.65, 1.0]), rgba[..., :3]); rgba[..., 3] = np.maximum(rgba[..., 3], ga)
    a = cv2.GaussianBlur(inside.astype(np.float32), (0, 0), 0.7); rgba[..., 3] = np.where(d <= 1.01, np.maximum(a, ga), rgba[..., 3])
    return Image.fromarray((rgba * 255).astype(np.uint8), 'RGBA')


def project(lat, lon, r, lon0=-30.0, lat0=22.0, halo=None):
    """Screen position (within the render_globe image) of a lat/lon, or None if on the far side."""
    halo = halo or int(r * 0.22); S = 2 * (r + halo)
    la, lo = math.radians(lat), math.radians(lon)
    w = np.array([math.cos(la) * math.sin(lo), math.sin(la), math.cos(la) * math.cos(lo)])
    v = _rot(lon0, lat0).T @ w                                                                  # world -> view
    if v[2] < 0.05: return None
    return (S / 2 + v[0] * r, S / 2 - v[1] * r)


if __name__ == '__main__':
    import sys
    render_globe(int(sys.argv[2]) if len(sys.argv) > 2 else 500).save(sys.argv[1])
