"""v5: an HPC data center aisle in Blender (Cycles). Two rows of racks, blue status lights, cable trays, cold LED strips.
The Plovane code map floats in the aisle as a hologram (dcmap.mp4, additive); the failure is walked back to one rack,
which glows red, then the fix lands and it turns green. ~9.6 s.
usage: python datacenter.py <dcmap.mp4> <out_dir/ | out.png>     env FRAME, RES, SAMPLES, FSTART/FSTEP as desk_room.py
"""
import math, os, random, sys
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'desk_room.py')).read()
exec(_src.split('# ' + '-' * 97 + ' the room')[0])          # scene setup + helpers
N = int(os.environ.get('FRAMES', '289')); sc.frame_end = N
random.seed(11)

# ------------------------------------------------------------------------------------------------- floor, ceiling
AW = 1.5                                                        # aisle width; racks face the aisle (x = 0)
RW_, RD, RH_ = 0.6, 1.1, 2.2; NR = 18; Y0 = -2.0               # rack width/depth/height, racks per row, first rack y
L = NR * RW_
tile = bpy.data.materials.new('tile'); tile.use_nodes = True; nt = tile.node_tree; b = nt.nodes['Principled BSDF']
b.inputs['Base Color'].default_value = (0.42, 0.43, 0.45, 1); b.inputs['Roughness'].default_value = 0.25
tc = nt.nodes.new('ShaderNodeTexCoord'); br = nt.nodes.new('ShaderNodeTexBrick'); br.inputs['Scale'].default_value = 1.0
br.inputs['Mortar Size'].default_value = 0.006; br.offset = 0.0; br.squash = 1.0
br.inputs['Brick Width'].default_value = 0.6; br.inputs['Row Height'].default_value = 0.6
br.inputs['Color1'].default_value = (0.16, 0.165, 0.175, 1); br.inputs['Color2'].default_value = (0.14, 0.145, 0.155, 1); br.inputs['Mortar'].default_value = (0.08, 0.08, 0.09, 1)
nt.links.new(tc.outputs['Object'], br.inputs['Vector']); nt.links.new(br.outputs['Color'], b.inputs['Base Color'])
box('floor', (12, L + 12, 0.04), (0, Y0 + L / 2, -0.02), tile)
dark = principled('ceil', (0.05, 0.05, 0.055), 0.8)
box('ceiling', (12, L + 12, 0.04), (0, Y0 + L / 2, 3.6), dark)
for x in (-6, 6): box('wall', (0.1, L + 12, 3.6), (x, Y0 + L / 2, 1.8), principled('wallg', (0.18, 0.19, 0.2), 0.7))
box('endwall', (12, 0.1, 3.6), (0, Y0 + L + 4, 1.8), principled('endw', (0.12, 0.13, 0.14), 0.7))

# ------------------------------------------------------------------------------------------------- racks
frame_m = principled('rack', (0.012, 0.012, 0.014), 0.55, 0.2)
mesh_m = bpy.data.materials.new('door'); mesh_m.use_nodes = True; mn = mesh_m.node_tree; mb = mn.nodes['Principled BSDF']
mb.inputs['Base Color'].default_value = (0.02, 0.02, 0.024, 1); mb.inputs['Roughness'].default_value = 0.5; mb.inputs['Metallic'].default_value = 0.6
# perforated door: a fine hex/dot pattern makes parts of the door transparent so the lights behind glow through
vt = mn.nodes.new('ShaderNodeTexVoronoi'); vt.inputs['Scale'].default_value = 140; vt.feature = 'F1'
tco = mn.nodes.new('ShaderNodeTexCoord'); mn.links.new(tco.outputs['Object'], vt.inputs['Vector'])
lt = mn.nodes.new('ShaderNodeMath'); lt.operation = 'LESS_THAN'; lt.inputs[1].default_value = 0.32; mn.links.new(vt.outputs['Distance'], lt.inputs[0])
tr = mn.nodes.new('ShaderNodeBsdfTransparent'); mx = mn.nodes.new('ShaderNodeMixShader')
mn.links.new(lt.outputs[0], mx.inputs[0]); mn.links.new(mb.outputs[0], mx.inputs[1]); mn.links.new(tr.outputs[0], mx.inputs[2])
mn.links.new(mx.outputs[0], mn.nodes['Material Output'].inputs['Surface'])
srv_m = principled('server', (0.03, 0.03, 0.033), 0.4, 0.5); srvface = principled('srvface', (0.08, 0.08, 0.09), 0.35, 0.6)

def led_mat(name, c_ok, bad_driver=None):
    """Status lights: tiny emissive dots that flicker (noise over time); red/green mix keyed for the failing rack."""
    m = bpy.data.materials.new(name); m.use_nodes = True; n = m.node_tree.nodes; l = m.node_tree.links
    for x in list(n): n.remove(x)
    tc_ = n.new('ShaderNodeTexCoord'); nz = n.new('ShaderNodeTexNoise'); nz.noise_dimensions = '4D'; nz.inputs['Scale'].default_value = 30
    l.new(tc_.outputs['Object'], nz.inputs['Vector'])
    drv = nz.inputs['W'].driver_add('default_value'); drv.driver.expression = 'frame / 9'
    th = n.new('ShaderNodeMath'); th.operation = 'GREATER_THAN'; th.inputs[1].default_value = 0.47; l.new(nz.outputs['Fac'], th.inputs[0])
    col = n.new('ShaderNodeMix'); col.data_type = 'RGBA'; col.inputs['A'].default_value = (*c_ok, 1); col.inputs['B'].default_value = (1.0, 0.08, 0.06, 1)
    col.inputs['Factor'].default_value = 0.0
    em = n.new('ShaderNodeEmission'); em.inputs['Strength'].default_value = 14
    mul = n.new('ShaderNodeMath'); mul.operation = 'MULTIPLY'; mul.inputs[1].default_value = 14; l.new(th.outputs[0], mul.inputs[0])
    add = n.new('ShaderNodeMath'); add.operation = 'ADD'; add.inputs[1].default_value = 3.0; l.new(mul.outputs[0], add.inputs[0])
    l.new(col.outputs['Result'], em.inputs['Color']); l.new(add.outputs[0], em.inputs['Strength'])
    o = n.new('ShaderNodeOutputMaterial'); l.new(em.outputs[0], o.inputs['Surface'])
    return m, col
led_ok, _ = led_mat('led', (0.15, 0.45, 1.0))
led_bad, bad_mix = led_mat('led_bad', (0.15, 0.45, 1.0))
BAD = (1, 6)                                                   # (row: 1 = right, rack index)

def rack(x, y, face, bad=False):
    """face = +1: front faces +x; -1: front faces -x."""
    fx = x + face * (RD / 2)                                   # front plane x
    for sy in (-1, 1): box('side', (RD, 0.03, RH_), (x, y + sy * (RW_ / 2 - 0.02), RH_ / 2), frame_m, 0.003)
    for z in (0.03, RH_ - 0.03): box('cap', (RD, RW_ - 0.01, 0.06), (x, y, z), frame_m, 0.003)
    box('back', (0.02, RW_ - 0.04, RH_), (x - face * (RD / 2 - 0.01), y, RH_ / 2), frame_m)
    for u in range(20):                                        # servers: recessed fronts with a strip of status lights each
        z = 0.14 + u * 0.098
        if random.random() < 0.1: continue
        box('srv', (RD - 0.1, RW_ - 0.07, 0.088), (x - face * 0.02, y, z), srv_m, 0.003)
        box('face', (0.004, RW_ - 0.08, 0.02), (x + face * 0.482, y, z - 0.025), srvface)
        w_ = 0.06 + random.random() * 0.18
        box('leds', (0.004, w_, 0.01), (x + face * 0.483, y - 0.2 + w_ / 2 + random.random() * 0.1, z + 0.022), led_bad if bad else led_ok)

for row, face in ((0, 1), (1, -1)):
    x = (-1 if row == 0 else 1) * (AW / 2 + RD / 2)
    for i in range(NR): rack(x, Y0 + i * RW_ + RW_ / 2, face, bad=(row, i) == BAD)
# overhead: cable trays and LED strips along the aisle
tray = principled('tray', (0.35, 0.36, 0.38), 0.4, 1.0)
for x in (-(AW / 2 + RD / 2), AW / 2 + RD / 2): box('tray', (0.4, L + 4, 0.06), (x, Y0 + L / 2, RH_ + 0.35), tray, 0.004)
strip = bpy.data.materials.new('strip'); strip.use_nodes = True; sn = strip.node_tree.nodes
for x_ in list(sn): sn.remove(x_)
se = sn.new('ShaderNodeEmission'); se.inputs['Color'].default_value = (0.85, 0.92, 1.0, 1); se.inputs['Strength'].default_value = float(os.environ.get('STRIP', '9'))
so_ = sn.new('ShaderNodeOutputMaterial'); strip.node_tree.links.new(se.outputs[0], so_.inputs['Surface'])
for x in (-0.35, 0.35): box('strip', (0.05, L + 2, 0.02), (x, Y0 + L / 2, 3.55), strip)
light('fill', 'AREA', (0, Y0 + L / 2, 3.4), float(os.environ.get('FILL', '120')), (0.8, 0.88, 1.0), (1.2, L), rot=(0, 0, 0))

# ------------------------------------------------------------------------------------------------- the hologram: the Plovane map, additive
HW, HH = 2.0, 1.125; HC = Vector((0.0, Y0 + 5.0, 1.55))
bpy.ops.mesh.primitive_plane_add(size=1, location=HC, rotation=(math.radians(90), 0, 0))
holo = bpy.context.object; holo.scale = (HW, HH, 1)
hm = bpy.data.materials.new('holo'); hm.use_nodes = True; hn = hm.node_tree.nodes; hl = hm.node_tree.links
for x_ in list(hn): hn.remove(x_)
img = hn.new('ShaderNodeTexImage'); img.image = bpy.data.images.load(os.path.abspath(src)); img.image.source = 'MOVIE'
img.image_user.frame_duration = N; img.image_user.frame_start = 1; img.image_user.use_auto_refresh = True; img.extension = 'CLIP'
he = hn.new('ShaderNodeEmission'); he.inputs['Strength'].default_value = float(os.environ.get('HOLO', '3.0'))
ht = hn.new('ShaderNodeBsdfTransparent'); hadd = hn.new('ShaderNodeAddShader'); ho = hn.new('ShaderNodeOutputMaterial')
hl.new(img.outputs['Color'], he.inputs['Color']); hl.new(he.outputs[0], hadd.inputs[0]); hl.new(ht.outputs[0], hadd.inputs[1]); hl.new(hadd.outputs[0], ho.inputs['Surface'])
# a faint glass edge so it reads as a panel
hb_ = hn.new('ShaderNodeLightPath')
holo.data.materials.append(hm)
try: holo.visible_shadow = False
except Exception: pass
# a red thread from the root cause on the map down to the failing rack (appears with the root-cause card)
fs_uv = (1000 / 1920, 640 / 1080)
p0 = HC + Vector(((fs_uv[0] - 0.5) * HW, 0, (0.5 - fs_uv[1]) * HH))
bad_front = Vector((AW / 2, Y0 + BAD[1] * RW_ + RW_ / 2, 1.3))
thread_m = bpy.data.materials.new('thread'); thread_m.use_nodes = True; tn = thread_m.node_tree.nodes
for x_ in list(tn): tn.remove(x_)
te = tn.new('ShaderNodeEmission'); te.inputs['Color'].default_value = (1.0, 0.12, 0.08, 1); te.inputs['Strength'].default_value = 0.0
to_ = tn.new('ShaderNodeOutputMaterial'); thread_m.node_tree.links.new(te.outputs[0], to_.inputs['Surface'])
mid = (p0 + bad_front) / 2; v = bad_front - p0
bpy.ops.mesh.primitive_cylinder_add(radius=0.006, depth=v.length, location=mid, vertices=12)
thr = bpy.context.object; thr.rotation_euler = v.to_track_quat('Z', 'Y').to_euler(); thr.data.materials.append(thread_m); thr.hide_render = True
T_RC, T_FIX = 4.6, 7.2
key(te.inputs['Strength'], 'default_value', [(0, 0.0), (T_RC, 0.0), (T_RC + 0.5, 12.0), (T_FIX, 12.0), (T_FIX + 0.5, 0.0)])
key(bad_mix.inputs['Factor'], 'default_value', [(0, 0.0), (2.0, 0.0), (2.6, 1.0), (T_FIX, 1.0), (T_FIX + 0.5, 0.0)])
glow = light('rack_glow', 'POINT', bad_front + Vector((0.3, 0, 0)), 0.0, (1.0, 0.15, 0.1), 0.2)
key(glow.data, 'energy', [(0, 0.0), (2.0, 0.0), (2.6, 60.0), (T_FIX, 60.0), (T_FIX + 0.5, 0.0)])

# haze for depth (light in the air)
world = bpy.data.worlds.new('world'); world.use_nodes = True; sc.world = world
world.node_tree.nodes['Background'].inputs['Color'].default_value = (0.002, 0.003, 0.005, 1)
if os.environ.get('HAZE', '1') == '1':
    vol = world.node_tree.nodes.new('ShaderNodeVolumeScatter'); vol.inputs['Density'].default_value = float(os.environ.get('DENS', '0.025'))
    world.node_tree.links.new(vol.outputs[0], world.node_tree.nodes['World Output'].inputs['Volume'])
    sc.cycles.volume_step_rate = 4.0; sc.cycles.volume_max_steps = 256

# ------------------------------------------------------------------------------------------------- camera
cam_d = bpy.data.cameras.new('cam'); cam_d.lens = 28; cam_d.sensor_width = 36; cam_d.clip_start = 0.05
cam_d.dof.use_dof = True; cam_d.dof.aperture_fstop = 2.8
cam = bpy.data.objects.new('cam', cam_d); sc.collection.objects.link(cam); sc.camera = cam
aim = bpy.data.objects.new('aim', None); sc.collection.objects.link(aim)
tcn = cam.constraints.new('TRACK_TO'); tcn.target = aim; tcn.track_axis = 'TRACK_NEGATIVE_Z'; tcn.up_axis = 'UP_Y'; cam_d.dof.focus_object = aim
CAMK = [  # (t, camera, aim)
    (0.0, Vector((0.2, Y0 - 0.4, 1.1)), HC + Vector((0, 0, -0.1))),
    (2.4, Vector((0.1, Y0 + 2.4, 1.45)), HC),
    (4.4, Vector((-0.3, Y0 + 3.3, 1.5)), p0 + Vector((0.1, 0, 0))),
    (6.4, Vector((-0.45, bad_front.y - 1.5, 1.4)), bad_front),
    (8.0, Vector((-0.35, bad_front.y - 2.0, 1.55)), (bad_front + HC) / 2),
    (9.6, Vector((0.0, Y0 + 0.2, 2.0)), HC + Vector((0, 1.5, 0.1))),
]
for t, c, a in CAMK:
    cam.location = c; cam.keyframe_insert('location', frame=F(t)); aim.location = a; aim.keyframe_insert('location', frame=F(t))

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
