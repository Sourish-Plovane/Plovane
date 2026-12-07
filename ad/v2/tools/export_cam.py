import os, sys, json
here = '/home/user/Plovane/demo-recording/blender'
sys.argv = ['startups.py', '/tmp/claude-0/-home-user-Plovane/ac62ef69-d19a-5965-abb4-f3ef96998170/scratchpad/tex', '/tmp/x/']
__file__ = os.path.join(here, 'startups.py'); os.chdir(here)
s = open(__file__).read().split("if os.environ.get('FRAME'):")[0]
exec(s)
from bpy_extras.object_utils import world_to_camera_view
W, H = sc.render.resolution_x * sc.render.resolution_percentage / 100, sc.render.resolution_y * sc.render.resolution_percentage / 100
print('res', W, H, 'mblur', sc.render.use_motion_blur, 'dof', sc.camera.data.dof.use_dof, flush=True)
out = {}
for f in range(1, N + 1):
    sc.frame_set(f); d = {}
    for name in ['holo1', 'holo2', 'wall3']:
        o = bpy.data.objects[name]; me = o.data; uv = me.uv_layers.active.data; pts = []
        for poly in me.polygons:
            for li in poly.loop_indices:
                vi = me.loops[li].vertex_index; co = o.matrix_world @ me.vertices[vi].co
                p = world_to_camera_view(sc, sc.camera, co); pts.append([uv[li].uv[0], uv[li].uv[1], p.x * W, (1 - p.y) * H, p.z])
        d[name] = pts
    out[f] = d
json.dump({'W': W, 'H': H, 'f': out}, open('/tmp/claude-0/-home-user-Plovane/ac62ef69-d19a-5965-abb4-f3ef96998170/scratchpad/cam.json', 'w'))
print('done', flush=True)
