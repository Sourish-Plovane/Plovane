"""v6: three startup rooms in one continuous camera move (Cycles). The camera walks through doorways from room to room:
  1. Orbitwatch, satellite mission control: a holographic globe with orbits and satellites; its Plovane map floats beside it.
  2. Fleetline, a robot warehouse: shelving, robots driving their lanes; the fleet's Plovane map hangs over the floor.
  3. Northbank, a bright bank office: the wall screen runs the sign-up, the one map and the overlay switch; the camera
     pushes in until the screen fills the frame exactly (the 2D film takes over there).
Screen content comes from suscreens.py (wall3.mp4, holo1.mp4, holo2.mp4).
usage: python startups.py <dir with the mp4s> <out_dir/ | out.png>   env FRAME, RES, SAMPLES, FSTART/FSTEP as desk_room.py
"""
import math, os, random, sys
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'desk_room.py')).read()
exec(_src.split('# ' + '-' * 97 + ' the room')[0])          # scene setup + helpers
N = int(os.environ.get('FRAMES', '661')); sc.frame_end = N   # scene time u = 0 .. 22.0 s
VID = os.path.abspath(src); VN = 759
random.seed(7)
HW_ = 4.5; HT = 3.6                                            # half width, height of every room

def emission(name, color, strength):
    m = bpy.data.materials.new(name); m.use_nodes = True; n = m.node_tree.nodes
    for x in list(n): n.remove(x)
    e = n.new('ShaderNodeEmission'); e.inputs['Color'].default_value = (*color, 1); e.inputs['Strength'].default_value = strength
    o = n.new('ShaderNodeOutputMaterial'); m.node_tree.links.new(e.outputs[0], o.inputs['Surface']); return m, e

def video_mat(name, fname, strength, additive=False):
    m = bpy.data.materials.new(name); m.use_nodes = True; n = m.node_tree.nodes; l = m.node_tree.links
    for x in list(n): n.remove(x)
    img = n.new('ShaderNodeTexImage'); img.image = bpy.data.images.load(os.path.join(VID, fname)); img.image.source = 'MOVIE'
    img.image_user.frame_duration = VN; img.image_user.frame_start = 1; img.image_user.use_auto_refresh = True; img.extension = 'CLIP'
    e = n.new('ShaderNodeEmission'); e.inputs['Strength'].default_value = strength; l.new(img.outputs['Color'], e.inputs['Color'])
    o = n.new('ShaderNodeOutputMaterial')
    if additive:
        t = n.new('ShaderNodeBsdfTransparent'); a = n.new('ShaderNodeAddShader'); l.new(e.outputs[0], a.inputs[0]); l.new(t.outputs[0], a.inputs[1]); l.new(a.outputs[0], o.inputs['Surface'])
    else: l.new(e.outputs[0], o.inputs['Surface'])
    return m

def plane(name, w, h, loc, rot, mat):
    bpy.ops.mesh.primitive_plane_add(size=1, location=loc, rotation=rot); o = bpy.context.object; o.name = name; o.scale = (w, h, 1)
    bpy.ops.object.transform_apply(scale=True); o.data.materials.append(mat); return o

def noshadow(o):
    try: o.visible_shadow = False
    except Exception: pass

def noisy(name, c1, c2, scale, rough=0.5, metal=0.0):
    m = principled(name, c1, rough, metal); nt = m.node_tree; b = nt.nodes['Principled BSDF']
    tc = nt.nodes.new('ShaderNodeTexCoord'); nz = nt.nodes.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = scale; nz.inputs['Detail'].default_value = 8
    nt.links.new(tc.outputs['Object'], nz.inputs['Vector'])
    cr = nt.nodes.new('ShaderNodeValToRGB'); cr.color_ramp.elements[0].color = (*c1, 1); cr.color_ramp.elements[1].color = (*c2, 1)
    nt.links.new(nz.outputs['Fac'], cr.inputs['Fac']); nt.links.new(cr.outputs['Color'], b.inputs['Base Color']); return m

def wall_with_door(y, mat, trim):
    """a cross wall at y with a doorway (1.8 m x 2.5 m) in the middle"""
    dw, dh = 1.8, 2.5
    for sx in (-1, 1): box('wall', (HW_ - dw / 2, 0.2, HT), (sx * (dw / 2 + (HW_ - dw / 2) / 2), y, HT / 2), mat)
    box('lintel', (dw, 0.2, HT - dh), (0, y, dh + (HT - dh) / 2), mat)
    for sx in (-1, 1): box('jamb', (0.06, 0.26, dh), (sx * (dw / 2 + 0.03), y, dh / 2), trim)
    box('head', (dw + 0.12, 0.26, 0.06), (0, y, dh + 0.03), trim)

def shell(y0, y1, wall_m, floor_m, ceil_m):
    L_ = y1 - y0
    box('floor', (2 * HW_, L_, 0.04), (0, (y0 + y1) / 2, -0.02), floor_m)
    box('ceil', (2 * HW_, L_, 0.04), (0, (y0 + y1) / 2, HT + 0.02), ceil_m)
    for sx in (-1, 1): box('side', (0.2, L_, HT), (sx * (HW_ + 0.1), (y0 + y1) / 2, HT / 2), wall_m)

world = bpy.data.worlds.new('world'); world.use_nodes = True; sc.world = world
world.node_tree.nodes['Background'].inputs['Color'].default_value = (0.002, 0.0025, 0.004, 1)

# ================================================================================================= 1. Orbitwatch (y 0..10)
navy = principled('navy', (0.025, 0.03, 0.05), 0.6); floor1 = principled('floor1', (0.02, 0.022, 0.03), 0.18, 0.2)
shell(0, 10, navy, floor1, principled('ceil1', (0.015, 0.016, 0.02), 0.8))
box('back1', (2 * HW_, 0.2, HT), (0, -0.1, HT / 2), navy)
trim = principled('trim', (0.6, 0.62, 0.66), 0.35, 0.8)
wall_with_door(10.0, navy, trim)
GC = Vector((1.5, 5.4, 1.75))                                   # the globe
core, _ = emission('core', (0.02, 0.05, 0.12), 1.0)
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.82, location=GC, segments=64, ring_count=32); g_in = bpy.context.object; g_in.data.materials.append(core)
gridm, _ = emission('grid', (0.25, 0.6, 1.0), 3.5)
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.86, location=GC, segments=48, ring_count=24); grid = bpy.context.object
wf = grid.modifiers.new('wire', 'WIREFRAME'); wf.thickness = 0.0028; grid.data.materials.append(gridm); noshadow(grid)
key(grid, 'rotation_euler', [(0, (0, 0, 0)), (22, (0, 0, math.radians(110)))], 'LINEAR')
ringm, _ = emission('ring', (0.35, 0.8, 1.0), 5.0); satm = principled('sat', (0.8, 0.82, 0.85), 0.3, 0.9); panm = principled('pan', (0.05, 0.08, 0.2), 0.2, 0.6)
for i, (r, tilt, spd) in enumerate([(1.25, 18, 60), (1.45, -28, -45), (1.7, 52, 35)]):
    piv = bpy.data.objects.new(f'orbit{i}', None); sc.collection.objects.link(piv); piv.location = GC; piv.rotation_euler = (math.radians(tilt), math.radians(10 * i), 0)
    bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=0.004, location=(0, 0, 0), major_segments=128, minor_segments=8)
    tor = bpy.context.object; tor.data.materials.append(ringm); tor.parent = piv; noshadow(tor)
    spin = bpy.data.objects.new(f'spin{i}', None); sc.collection.objects.link(spin); spin.parent = piv
    key(spin, 'rotation_euler', [(0, (0, 0, math.radians(40 * i))), (22, (0, 0, math.radians(40 * i + spd * 22 / 6)))], 'LINEAR')
    for j in range(2):
        a = j * math.pi
        s_ = box('sat', (0.06, 0.06, 0.06), (r * math.cos(a), r * math.sin(a), 0), satm, 0.004, parent=spin)
        for sx in (-1, 1): box('panel', (0.16, 0.05, 0.004), (r * math.cos(a) + sx * 0.12, r * math.sin(a), 0), panm, parent=spin)
holo1 = plane('holo1', 2.4, 1.35, (-1.85, 6.1, 1.95), (math.radians(90), 0, math.radians(12)), video_mat('h1', 'holo1.mp4', 2.8, True)); noshadow(holo1)
deskm = principled('desk1', (0.06, 0.065, 0.08), 0.4, 0.3); monm, _ = emission('mon1', (0.12, 0.35, 0.8), 1.6); bez = principled('bez', (0.01, 0.01, 0.012), 0.4)
for sx in (-1, 1):
    for k in range(3):
        y = 2.2 + k * 2.4; x = sx * 3.3
        box('desk', (1.2, 1.8, 0.05), (x, y, 0.74), deskm, 0.01)
        box('dleg', (1.1, 0.05, 0.72), (x, y - 0.85, 0.36), deskm); box('dleg', (1.1, 0.05, 0.72), (x, y + 0.85, 0.36), deskm)
        for m in (-0.45, 0.45):
            box('monb', (0.04, 0.72, 0.44), (x + sx * 0.35, y + m, 1.1), bez, 0.004)
            box('mons', (0.005, 0.68, 0.4), (x + sx * 0.325 - sx * 0.0, y + m, 1.1), monm)
s1m, _ = emission('strip1', (0.5, 0.7, 1.0), 1.2)
for x in (-2.5, 2.5): box('strip', (0.04, 9.6, 0.02), (x, 5, HT - 0.01), s1m)
light('globe_glow', 'POINT', GC, 120, (0.3, 0.6, 1.0), 0.6)
light('fill1', 'AREA', (0, 5, HT - 0.1), 60, (0.6, 0.75, 1.0), (6, 8), rot=(0, 0, 0))

# ================================================================================================= 2. Fleetline (y 10..20)
conc = noisy('conc', (0.32, 0.31, 0.3), (0.42, 0.41, 0.39), 6.0, 0.55)
shell(10, 20, principled('wall2', (0.45, 0.44, 0.42), 0.8), conc, principled('ceil2', (0.12, 0.12, 0.12), 0.8))
wall2 = principled('wall2b', (0.85, 0.85, 0.83), 0.7)
wall_with_door(20.0, wall2, trim)
lane, _ = emission('lane', (1.0, 0.75, 0.1), 0.0); lane_m = principled('lanepaint', (0.9, 0.7, 0.05), 0.6)
for x in (-1.25, 1.25): box('lane', (0.06, 9.8, 0.003), (x, 15, 0.002), lane_m)
for y in (12.5, 17.5): box('lanex', (6.0, 0.06, 0.003), (0, y, 0.002), lane_m)
steel = principled('steel', (0.2, 0.22, 0.25), 0.4, 0.9); beam = principled('beam', (0.9, 0.35, 0.05), 0.45, 0.2)
card = noisy('card', (0.55, 0.4, 0.24), (0.62, 0.47, 0.3), 30.0, 0.85)
for sx in (-1, 1):
    x = sx * 3.55
    for y in [10.6 + i * 1.5 for i in range(7)]: box('post', (0.06, 0.06, 3.2), (x - sx * 0.4, y, 1.6), steel); box('post', (0.06, 0.06, 3.2), (x + sx * 0.4, y, 1.6), steel)
    for z in (0.15, 1.15, 2.15, 3.1): box('beam', (0.06, 9.2, 0.08), (x - sx * 0.4, 15.1, z), beam); box('beam', (0.06, 9.2, 0.08), (x + sx * 0.4, 15.1, z), beam); box('shelf', (0.86, 9.2, 0.03), (x, 15.1, z + 0.05), steel)
    for z in (0.2, 1.2, 2.2):
        y = 10.8
        while y < 19.4:
            w_ = random.uniform(0.35, 0.7); h_ = random.uniform(0.3, 0.75)
            if random.random() < 0.85: box('carton', (random.uniform(0.5, 0.75), w_ - 0.04, h_), (x + random.uniform(-0.05, 0.05), y + w_ / 2, z + h_ / 2), card, 0.01)
            y += w_
robo = principled('robo', (0.92, 0.93, 0.95), 0.3, 0.1); robo_d = principled('robod', (0.05, 0.05, 0.06), 0.5)
glow2, _ = emission('robolight', (0.2, 0.9, 1.0), 8.0)
ROB = [(-1.25, 10.6, 19.4, 0.0), (1.25, 19.4, 10.6, 1.5), (-1.25, 14.0, 19.4, 3.0), (1.25, 16.0, 10.6, 4.4), (0.0, 12.5, 12.5, 0.0)]
for i, (x, ya, yb, ph) in enumerate(ROB):
    r = bpy.data.objects.new(f'robot{i}', None); sc.collection.objects.link(r)
    box('rbody', (0.62, 0.78, 0.22), (0, 0, 0.17), robo, 0.05, parent=r); box('rtop', (0.5, 0.66, 0.03), (0, 0, 0.3), robo_d, 0.01, parent=r)
    box('rlight', (0.5, 0.02, 0.03), (0, 0.395, 0.2), glow2, parent=r); box('rlight', (0.5, 0.02, 0.03), (0, -0.395, 0.2), glow2, parent=r)
    box('tote', (0.5, 0.6, 0.3), (0, 0, 0.47), principled(f'tote{i}', [(0.15, 0.3, 0.7), (0.85, 0.5, 0.1), (0.2, 0.55, 0.3), (0.6, 0.15, 0.2), (0.15, 0.3, 0.7)][i], 0.5), 0.02, parent=r)
    if i == 4: key(r, 'location', [(0, (-3.0, 12.5, 0)), (22, (3.0, 12.5, 0))], 'LINEAR'); r.rotation_euler = (0, 0, math.radians(90))
    else:
        pts = []
        for t in range(0, 23):
            k = ((t * 0.35 + ph / 4) % 2.0); y = ya + (yb - ya) * (k if k < 1 else 2 - k); pts.append((t, (x, y, 0)))
        key(r, 'location', pts, 'LINEAR')
glass2 = principled('glass2', (0.01, 0.012, 0.02), 0.15, 0.0); g2n = glass2.node_tree.nodes; g2b = g2n['Principled BSDF']
g2b.inputs['Alpha'].default_value = 0.72; glass2.blend_method = 'BLEND' if hasattr(glass2, 'blend_method') else None
back2 = plane('holo2back', 2.7, 1.55, (1.0 + 0.02 * math.sin(math.radians(23)), 17.2 + 0.02, 2.0), (math.radians(86), 0, math.radians(-23)), glass2); noshadow(back2)
holo2 = plane('holo2', 2.6, 1.46, (1.0, 17.2, 2.0), (math.radians(86), 0, math.radians(-23)), video_mat('h2', 'holo2.mp4', 5.0, True)); noshadow(holo2)
for y in (12.0, 15.0, 18.0):
    box('lamp', (1.2, 0.3, 0.06), (0, y, HT - 0.15), principled('lampbody', (0.1, 0.1, 0.1), 0.5))
    light(f'bay{y}', 'AREA', (0, y, HT - 0.2), 180, (1.0, 0.82, 0.6), (1.2, 0.3), rot=(0, 0, 0))
light('fill2', 'AREA', (0, 15, HT - 0.3), 80, (1.0, 0.9, 0.8), (7, 9), rot=(0, 0, 0))

# ================================================================================================= 3. Northbank (y 20..31)
white = principled('white3', (0.88, 0.88, 0.86), 0.75); oak = noisy('oak', (0.55, 0.42, 0.3), (0.66, 0.53, 0.4), 3.0, 0.35)
shell(20, 31, white, oak, principled('ceil3', (0.9, 0.9, 0.9), 0.9))
box('end3', (2 * HW_, 0.2, HT), (0, 31.1, HT / 2), white)
SCW, SCH = 5.6, 5.6 * 9 / 16; SCZ = 1.9; SCY = 30.98
box('bezel', (SCW + 0.08, 0.06, SCH + 0.08), (0, SCY + 0.03, SCZ), principled('bezel3', (0.02, 0.02, 0.022), 0.3, 0.2), 0.01)
wall_screen = plane('wall3', SCW, SCH, (0, SCY - 0.002, SCZ), (math.radians(90), 0, 0), video_mat('w3', 'wall3.mp4', float(os.environ.get('WALL', '1.8'))))
noshadow(wall_screen)
# windows on the left wall: daylight
sky, _ = emission('sky', (0.85, 0.92, 1.0), float(os.environ.get('SKY', '6.0')))
for y in (22.5, 25.5, 28.5):
    plane('skyp', 2.2, 2.4, (-HW_ - 0.6, y, 1.75), (math.radians(90), 0, math.radians(90)), sky)
    for dz, hz in ((0.35, 0.7), (3.25, 0.7)): pass
side_cut = [o for o in bpy.data.objects if o.name.startswith('side') and abs(o.location.y - 25.5) < 1 and o.location.x < 0]
for o in side_cut: bpy.data.objects.remove(o)                 # the left wall of room 3 becomes window wall
frame3 = principled('frame3', (0.15, 0.15, 0.16), 0.4, 0.6)
for y in (21.0, 24.0, 27.0, 30.0, 31.0, 20.0): box('mullion', (0.2, 0.12, HT), (-HW_ - 0.1, y, HT / 2), white if y in (20.0, 31.0) else frame3)
box('sill', (0.25, 11, 0.55), (-HW_ - 0.1, 25.5, 0.275), white); box('head3', (0.25, 11, 0.6), (-HW_ - 0.1, 25.5, HT - 0.3), white)
sun = light('sun', 'SUN', (0, 0, 10), float(os.environ.get('SUN', '4.0')), (1.0, 0.94, 0.85)); sun.rotation_euler = (math.radians(58), 0, math.radians(-62))
light('fill3b', 'AREA', (0, 22.0, HT - 0.1), 300, (1.0, 0.98, 0.95), (6, 3), rot=(0, 0, 0))
light('fill3', 'AREA', (0, 26.5, HT - 0.1), 650, (1.0, 0.98, 0.95), (6, 9), rot=(0, 0, 0))
# furniture: a long table, chairs, plants
tabm = principled('tab', (0.92, 0.92, 0.9), 0.35)
box('table', (1.1, 3.6, 0.05), (2.6, 25.2, 0.75), oak, 0.01);
for dy in (-1.6, 1.6): box('tleg', (0.9, 0.06, 0.72), (2.6, 25.2 + dy, 0.36), tabm)
chm = principled('chair', (0.25, 0.27, 0.32), 0.6)
for dy in (-1.1, 0.0, 1.1):
    for sx in (-1, 1):
        cx_ = 2.6 + sx * 0.85; box('seat', (0.46, 0.46, 0.06), (cx_, 25.2 + dy, 0.46), chm, 0.02); box('back', (0.06, 0.44, 0.42), (cx_ + sx * 0.22, 25.2 + dy, 0.72), chm, 0.02)
        box('cleg', (0.04, 0.04, 0.44), (cx_, 25.2 + dy, 0.22), tabm)
slat = noisy('slat', (0.42, 0.3, 0.2), (0.52, 0.38, 0.26), 4.0, 0.45)
for k in range(22): box('slat', (0.04, 0.05, 2.8), (HW_ - 0.03, 27.4 + k * 0.14, 1.5), slat)     # oak slats on the right wall
for k in range(10): box('slat', (0.05, 0.04, 2.8), (-4.2 + k * 0.13, SCY - 0.03, 1.5), slat)    # and either side of the screen
for k in range(10): box('slat', (0.05, 0.04, 2.8), (3.03 + k * 0.13, SCY - 0.03, 1.5), slat)
box('credenza', (3.6, 0.45, 0.32), (0, SCY - 0.3, 0.16), principled('cred', (0.12, 0.12, 0.13), 0.5), 0.01)

# ================================================================================================= camera
cam_d = bpy.data.cameras.new('cam'); cam_d.lens = 28; cam_d.sensor_width = 36; cam_d.sensor_fit = 'HORIZONTAL'; cam_d.clip_start = 0.05
cam_d.dof.use_dof = True; cam_d.dof.aperture_fstop = 4.0
cam = bpy.data.objects.new('cam', cam_d); sc.collection.objects.link(cam); sc.camera = cam
aim = bpy.data.objects.new('aim', None); sc.collection.objects.link(aim)
tcn = cam.constraints.new('TRACK_TO'); tcn.target = aim; tcn.track_axis = 'TRACK_NEGATIVE_Z'; tcn.up_axis = 'UP_Y'; cam_d.dof.focus_object = aim
SC = Vector((0, SCY, SCZ)); D_FILL = SCW * 35 / 36            # at 35 mm the screen fills the frame from this distance
CAMK = [  # (t, camera, aim)
    (0.0, (-0.9, 0.8, 1.5), (0.9, 5.4, 1.75)),
    (2.6, (-1.2, 3.2, 1.75), (-0.6, 5.8, 1.85)),
    (4.5, (-0.15, 7.0, 1.6), (0.0, 10.0, 1.45)),
    (5.7, (0.0, 9.1, 1.55), (0.1, 12.5, 1.45)),
    (6.6, (-0.1, 11.2, 1.6), (0.8, 15.5, 1.75)),
    (8.6, (-0.6, 13.4, 1.75), (1.0, 17.2, 2.0)),
    (10.0, (0.25, 16.9, 1.6), (0.0, 20.0, 1.45)),
    (11.0, (0.0, 19.1, 1.55), (0.0, 24.0, 1.6)),
    (12.0, (0.0, 21.2, 1.65), tuple(SC)),
    (14.8, (0.15, 22.5, 1.8), tuple(SC)),
    (16.6, (0.1, 23.0, 1.84), tuple(SC)),
    (20.1, (0.0, 24.2, 1.88), tuple(SC)),
    (21.8, (0.0, SCY - D_FILL, SCZ), tuple(SC)),
    (22.5, (0.0, SCY - D_FILL, SCZ), tuple(SC)),
]
for t, c, a in CAMK:
    cam.location = c; cam.keyframe_insert('location', frame=F(t)); aim.location = a; aim.keyframe_insert('location', frame=F(t))
key(cam_d, 'lens', [(0, 28.0), (11.0, 28.0), (13.5, 35.0), (22.5, 35.0)])

if os.environ.get('FRAME'):
    for fr in os.environ['FRAME'].split(','):
        sc.frame_set(int(fr)); sc.render.filepath = os.path.abspath(out if ',' not in os.environ['FRAME'] else out.replace('.png', f'_{int(fr):04d}.png'))
        bpy.ops.render.render(write_still=True)
else:
    os.makedirs(out, exist_ok=True)
    a, step = int(os.environ.get('FSTART', '1')), int(os.environ.get('FSTEP', '1'))
    for f in range(a, N + 1, step):
        p = os.path.join(os.path.abspath(out), f'f_{f:04d}.png')
        if os.path.exists(p): continue
        sc.frame_set(f); sc.render.filepath = p; bpy.ops.render.render(write_still=True); print('frame', f, flush=True)
print('rendered', out, 'on', sc.cycles.device)
