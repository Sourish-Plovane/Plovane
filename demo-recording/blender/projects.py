"""v5: everything you can build. A bright, minimal studio; the camera starts on one startup's product screen and pulls
back as hundreds of others light up around it, on a great curved wall that keeps growing, reflected in a glossy floor.
Screens are the fictional startup products from ad/v2/textures5.py (assets/startups/s_XX.png). ~11.5 s.
usage: python projects.py <startups_dir> <out_dir/ | out.png>     env FRAME, RES, SAMPLES, FSTART/FSTEP as desk_room.py
"""
import glob, math, os, random, sys
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'desk_room.py')).read()
exec(_src.split('# ' + '-' * 97 + ' the room')[0])          # scene setup + helpers
N = int(os.environ.get('FRAMES', '345')); sc.frame_end = N
random.seed(5)
sc.render.use_motion_blur = False
sc.view_settings.view_transform = os.environ.get('VIEW', 'Standard'); sc.view_settings.look = 'None'

imgs = sorted(glob.glob(os.path.join(src, 's_*.png')))
SW, SH = 1.6, 1.0                                              # one screen (16:10), metres
mats = []
for i, p in enumerate(imgs):
    m = bpy.data.materials.new(f'scr{i}'); m.use_nodes = True; n = m.node_tree.nodes; l = m.node_tree.links
    for x in list(n): n.remove(x)
    t = n.new('ShaderNodeTexImage'); t.image = bpy.data.images.load(p); t.interpolation = 'Cubic'
    e = n.new('ShaderNodeEmission'); e.inputs['Strength'].default_value = float(os.environ.get('SCREEN', '1.05'))
    g = n.new('ShaderNodeBsdfGlossy'); g.inputs['Roughness'].default_value = 0.08
    lw = n.new('ShaderNodeLayerWeight'); lw.inputs['Blend'].default_value = 0.1
    bl = n.new('ShaderNodeEmission'); bl.inputs['Strength'].default_value = 0
    mx = n.new('ShaderNodeMixShader'); ad = n.new('ShaderNodeAddShader'); o = n.new('ShaderNodeOutputMaterial')
    l.new(t.outputs['Color'], e.inputs['Color']); l.new(lw.outputs['Fresnel'], mx.inputs[0]); l.new(bl.outputs[0], mx.inputs[1]); l.new(g.outputs[0], mx.inputs[2])
    l.new(e.outputs[0], ad.inputs[0]); l.new(mx.outputs[0], ad.inputs[1]); l.new(ad.outputs[0], o.inputs['Surface'])
    mats.append(m)
bezel = principled('bezel', (0.02, 0.02, 0.025), 0.3, 0.2)

# the wall: rings of screens on a curved surface centred on the camera axis; the hero screen at the centre
R0 = 9.0; COLS, ROWS = 21, 9; GAP = 0.28
screens = []
for r in range(ROWS):
    for c in range(COLS):
        a = (c - (COLS - 1) / 2) * (SW + GAP) / R0             # angle along the arc
        z = 3.2 + (r - (ROWS - 1) / 2) * (SH + GAP)
        pos = Vector((R0 * math.sin(a), R0 * (1 - math.cos(a)), z))
        dist = math.hypot(c - (COLS - 1) / 2, (r - (ROWS - 1) / 2) * 1.6)
        screens.append((pos, a, dist, (r * COLS + c) % len(mats) if (r, c) != ((ROWS - 1) // 2, (COLS - 1) // 2) else 0))
# a second, farther wall for depth
R1 = 16.0
for r in range(13):
    for c in range(31):
        a = (c - 15) * (SW + GAP) / R1 * 1.0; z = 3.2 + (r - 6) * (SH + GAP)
        pos = Vector((R1 * math.sin(a), R1 * (1 - math.cos(a)) + 7.0, z))
        screens.append((pos, a, 14 + math.hypot(c - 15, (r - 6) * 1.6) * 0.6, random.randrange(len(mats))))
T_POP0, T_POP1 = 1.2, 8.5
maxd = max(s_[2] for s_ in screens)
# shared meshes (one plane per picture, one bezel): Cycles instances them, so moving hundreds of screens stays cheap
bpy.ops.mesh.primitive_plane_add(size=1); pl = bpy.context.object; plane_me = pl.data; bpy.data.objects.remove(pl)
bz = box('bz', (SW + 0.04, 0.03, SH + 0.04), (0, 0, 0), bezel, 0.006)
bpy.context.view_layer.objects.active = bz; bpy.ops.object.modifier_apply(modifier='bevel'); bz_me = bz.data; bpy.data.objects.remove(bz)
plane_mes = []
for m in mats:
    me = plane_me.copy(); me.materials.append(m); plane_mes.append(me)
for k, (pos, a, dist, mi) in enumerate(screens):
    o = bpy.data.objects.new(f'scr{k}', plane_mes[mi]); sc.collection.objects.link(o)
    o.location = pos; o.rotation_euler = (math.radians(90), 0, -a); o.scale = (SW, SH, 1)
    bo = bpy.data.objects.new(f'bz{k}', bz_me); sc.collection.objects.link(bo); bo.parent = o
    bo.rotation_euler = (math.radians(-90), 0, 0); bo.scale = (1 / SW, 1, 1 / SH); bo.location = (0, 0, -0.016)
    if dist > 0.01:
        t0 = T_POP0 + (T_POP1 - T_POP0) * (dist / maxd) ** 0.8 + random.uniform(-0.15, 0.15)
        o.scale = (0.0001, 0.0001, 1); o.keyframe_insert('scale', frame=F(max(0.0, t0)))
        o.scale = (SW, SH, 1); o.keyframe_insert('scale', frame=F(t0 + 0.45))

# a glossy white floor, a white world, a soft key
floor = principled('floor', (0.93, 0.93, 0.95), 0.18)
box('floor', (200, 200, 0.02), (0, 20, -0.01), floor)
world = bpy.data.worlds.new('world'); world.use_nodes = True; sc.world = world
world.node_tree.nodes['Background'].inputs['Color'].default_value = (0.95, 0.95, 0.97, 1)
world.node_tree.nodes['Background'].inputs['Strength'].default_value = float(os.environ.get('SKY', '0.9'))
light('key', 'AREA', (-6, -8, 12), 3000, (1.0, 0.98, 0.95), (8, 8), rot=(math.radians(40), 0, math.radians(-30)))

# camera: tight on the hero screen, then a long pull back and up
cam_d = bpy.data.cameras.new('cam'); cam_d.lens = 50; cam_d.sensor_width = 36; cam_d.clip_start = 0.05; cam_d.clip_end = 400
cam_d.dof.use_dof = True; cam_d.dof.aperture_fstop = 2.8
cam = bpy.data.objects.new('cam', cam_d); sc.collection.objects.link(cam); sc.camera = cam
aim = bpy.data.objects.new('aim', None); sc.collection.objects.link(aim)
tcn = cam.constraints.new('TRACK_TO'); tcn.target = aim; tcn.track_axis = 'TRACK_NEGATIVE_Z'; tcn.up_axis = 'UP_Y'; cam_d.dof.focus_object = aim
hero = Vector((0, 0, 3.2)); fill_d = SW * 50 / 36 * 1.05
K = [(0.0, hero + Vector((0, -fill_d, 0)), hero), (1.4, hero + Vector((0, -fill_d * 1.25, 0)), hero),
     (6.0, Vector((0.6, -9.0, 3.6)), hero + Vector((0, 2, 0.1))), (11.5, Vector((-1.2, -22.0, 6.0)), hero + Vector((0, 5, 0.4)))]
for t, c, a in K:
    cam.location = c; cam.keyframe_insert('location', frame=F(t)); aim.location = a; aim.keyframe_insert('location', frame=F(t))
key(cam_d.dof, 'aperture_fstop', [(0, 2.8), (3.0, 5.6), (11.5, 11.0)])

if os.environ.get('FRAME'):
    sc.frame_set(int(os.environ['FRAME'])); sc.render.filepath = os.path.abspath(out); bpy.ops.render.render(write_still=True)
else:
    os.makedirs(out, exist_ok=True)
    a, step = int(os.environ.get('FSTART', '1')), int(os.environ.get('FSTEP', '1'))
    for f in range(a, N + 1, step):
        p = os.path.join(os.path.abspath(out), f'f_{f:04d}.png')
        if os.path.exists(p): continue
        sc.frame_set(f); sc.render.filepath = p; bpy.ops.render.render(write_still=True); print('frame', f, flush=True)
print('rendered', out, 'on', sc.cycles.device)
