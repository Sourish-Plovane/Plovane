import json, subprocess, sys
src, out = sys.argv[1], sys.argv[2]
f = json.load(open(f'{src}/frames.json'))
lines = []
for a, b in zip(f, f[1:] + [None]):
    dur = (b['t'] - a['t']) if b else 1.0
    lines += [f"file '{a['file']}'", f"duration {dur:.4f}"]
lines.append(f"file '{f[-1]['file']}'")
open(f'{src}/list.txt', 'w').write('\n'.join(lines) + '\n')
subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', f'{src}/list.txt',
    '-vf', 'fps=60,scale=1920:1200:flags=lanczos,format=yuv420p', '-c:v', 'libx264', '-preset', 'slow', '-crf', '17',
    '-profile:v', 'high', '-movflags', '+faststart', out], check=True)
print('wrote', out)
