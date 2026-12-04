"""The ad's background: mostly white with faint, fluid colour (sky blue, mint green, peach orange) that drifts slowly.
stage_bg(t) -> float32 (H, W, 3) in 0..1. Computed small and scaled up, so it is cheap per frame."""
import cv2
import numpy as np

# (colour, centre x, centre y, radius, drift x, drift y, speed)  — positions in 0..1 of the frame
BLOBS = [((140, 180, 255), 0.12, 0.25, 0.42, 0.06, 0.05, 0.21),   # sky blue
         ((150, 225, 190), 0.85, 0.75, 0.42, 0.05, 0.06, 0.17),   # mint green (the app's "tested"/verified green, softened)
         ((255, 190, 135), 0.82, 0.12, 0.32, 0.07, 0.04, 0.25),   # peach orange (the app's warning tags, softened)
         ((140, 180, 255), 0.25, 0.92, 0.30, 0.06, 0.05, 0.19)]   # sky blue
STRENGTH = 0.0          # plain white (colour wash turned off; raise to bring it back)


def stage_bg(t=0.0, w=1920, h=1080):
    sw, sh = 192, 108
    x = np.linspace(0, 1, sw)[None, :]; y = np.linspace(0, 1, sh)[:, None]
    # gentle domain warp so the colour edges flow instead of sitting as round spots
    xw = x + 0.05 * np.sin(6.0 * y + 0.6 * t); yw = y + 0.05 * np.sin(5.0 * x - 0.5 * t)
    img = np.ones((sh, sw, 3), np.float32)
    for col, cx, cy, r, dx, dy, sp in BLOBS:
        px = cx + dx * np.sin(sp * t * 2 * np.pi * 0.5); py = cy + dy * np.cos(sp * t * 2 * np.pi * 0.5)
        d2 = ((xw - px) * 16 / 9) ** 2 + (yw - py) ** 2
        a = (np.exp(-d2 / (2 * r * r)) * STRENGTH)[..., None]
        img = img * (1 - a) + (np.array(col, np.float32) / 255) * a
    return cv2.resize(img, (w, h), interpolation=cv2.INTER_CUBIC).astype(np.float32)
