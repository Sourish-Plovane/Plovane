"""The laptop's screen content for the room shot: the real board building itself (film time 11.2 -> 16.0), 1920x1200, 30 fps."""
import os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('SS', '1')
import cv2, numpy as np
import film2 as F
out = sys.argv[1]; n = int(sys.argv[2]) if len(sys.argv) > 2 else 150
ff = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '1920x1200', '-r', '30', '-i', '-',
                       '-c:v', 'libx264', '-crf', '12', '-pix_fmt', 'yuv420p', out], stdin=subprocess.PIPE)
for i in range(n):
    u = i / 30 - 0.3
    im = F.compose_build(max(u, 0)) if u < 3.2 else F.img('app_full.png')
    if u > 3.4: a = min(1, (u - 3.4) / 0.4); im = im * (1 - a) + F.img('app_agents.png') * a
    ff.stdin.write((np.clip(cv2.resize(im, (1920, 1200), interpolation=cv2.INTER_AREA), 0, 1) * 255).astype(np.uint8).tobytes())
ff.stdin.close(); ff.wait(); print('wrote', out)
