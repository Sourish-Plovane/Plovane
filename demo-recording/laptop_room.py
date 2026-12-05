"""A bright, sunlit room: a silver laptop on a light-oak desk by a window, built procedurally in Blender (no downloaded
models). The screen plays a real recording of the Plovane app; the camera starts wide in the room and pushes in until
the screen sits where the flat motion graphics take over (screen ~69% of frame width, centred slightly low).
usage: python laptop_room.py <screen: image or mp4> <out.png | out_dir/> [frames] [samples]
  env FRAME=n renders only frame n to out.png (look-dev); env RES=50 renders at 50% size.
"""
import math, os, random, sys
import bpy

src, out = sys.argv[1], sys.argv[2]
frames = int(sys.argv[3]) if len(sys.argv) > 3 else 1
samples = int(sys.argv[4]) if len(sys.argv) > 4 else 128
random.seed(4)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = samples
try:
    prefs = bpy.context.preferences.addons['cycles'].preferences
    for kind in ('OPTIX', 'CUDA'):
        prefs.compute_device_type = kind; prefs.get_devices()
        if any(d.type == kind for d in prefs.devices):
            for d in prefs.devices: d.use = d.type == kind
            sc.cycles.device = 'GPU'; break
except Exception as e:
    print('GPU not available:', e)
print('Cycles device:', sc.cycles.device)
sc.cycles.use_denoising = True; sc.cycles.max_bounces = 8; sc.cycles.caustics_reflective = False; sc.cycles.caustics_refractive = False
sc.cycles.light_sampling_threshold = 0.01
sc.render.resolution_x, sc.render.resolution_y, sc.render.fps = 1920, 1080, 30
sc.render.resolution_percentage = int(os.environ.get('RES', '100'))
sc.view_settings.view_transform = 'AgX'; sc.view_settings.look = 'AgX - Medium High Contrast'; sc.view_settings.exposure = -0.2
sc.frame_start, sc.frame_end = 1, frames


def mat(name, color, rough=0.5, metal=0.0, coat=0.0):
    m = bpy.data.materials.new(name); m.use_nodes = True; b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*color, 1); b.inputs['Roughness'].default_value = rough; b.inputs['Metallic'].default_value = metal
    if coat:
        try: b.inputs['Coat Weight'].default_value = coat
        except KeyError: pass
    return m


def box(name, size, loc, material, bevel=0.0, parent=None, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.object; o.name = name; o.scale = size; bpy.ops.object.transform_apply(scale=True)
    if bevel: m = o.modifiers.new('bevel', 'BEVEL'); m.width = bevel; m.segments = 4
    o.data.materials.append(material)
    if parent: o.parent = parent
    bpy.ops.object.shade_smooth(); return o


def cyl(name, r, h, loc, material, bevel=0.0, verts=64):
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, location=loc, vertices=verts)
    o = bpy.context.object; o.name = name; o.data.materials.append(material)
    if bevel: m = o.modifiers.new('bevel', 'BEVEL'); m.width = bevel; m.segments = 3
    bpy.ops.object.shade_smooth(); return o


def wood_mat(name, c0, c1, scale=(0.15, 1.6, 0.15)):
    m = mat(name, c0, 0.42, coat=0.15); nt = m.node_tree
    noise = nt.nodes.new('ShaderNodeTexNoise'); noise.inputs['Scale'].default_value = 2.0; noise.inputs['Detail'].default_value = 6
    wave = nt.nodes.new('ShaderNodeTexWave'); wave.inputs['Scale'].default_value = 0.9; wave.inputs['Distortion'].default_value = 9
    wave.inputs['Detail'].default_value = 6; wave.inputs['Detail Scale'].default_value = 1.5
    mp = nt.nodes.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value = scale; tc = nt.nodes.new('ShaderNodeTexCoord')
    mix = nt.nodes.new('ShaderNodeMath'); mix.operation = 'ADD'; ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (*c0, 1); ramp.color_ramp.elements[1].color = (*c1, 1)
    nt.links.new(tc.outputs['Object'], mp.inputs['Vector']); nt.links.new(mp.outputs['Vector'], noise.inputs['Vector'])
    nt.links.new(mp.outputs['Vector'], wave.inputs['Vector']); nt.links.new(noise.outputs['Fac'], mix.inputs[0]); nt.links.new(wave.outputs['Fac'], mix.inputs[1])
    mul = nt.nodes.new('ShaderNodeMath'); mul.operation = 'MULTIPLY'; mul.inputs[1].default_value = 0.5
    nt.links.new(mix.outputs[0], mul.inputs[0]); nt.links.new(mul.outputs[0], ramp.inputs['Fac']); nt.links.new(ramp.outputs['Color'], nt.nodes['Principled BSDF'].inputs['Base Color'])
    return m


# ---------------------------------------------------------------- the room (1 unit = 10 cm; desk top at z = 0)
FLOOR, CEIL = -7.4, 19.0; XL, XR, YF, YB = -15.0, 15.0, -17.0, 12.0
wall = mat('wall', (0.83, 0.81, 0.78), 0.9)
floor_m = wood_mat('floor', (0.30, 0.20, 0.12), (0.46, 0.33, 0.22))
box('floor', (XR - XL, YB - YF, 0.2), (0, (YF + YB) / 2, FLOOR - 0.1), floor_m)
box('ceiling', (XR - XL, YB - YF, 0.2), (0, (YF + YB) / 2, CEIL + 0.1), wall)
box('front', (XR - XL, 0.2, CEIL - FLOOR), (0, YF - 0.1, (CEIL + FLOOR) / 2), wall)
box('right', (0.2, YB - YF, CEIL - FLOOR), (XR + 0.1, (YF + YB) / 2, (CEIL + FLOOR) / 2), wall)
box('left', (0.2, YB - YF, CEIL - FLOOR), (XL - 0.1, (YF + YB) / 2, (CEIL + FLOOR) / 2), wall)
# back wall with a tall window behind the desk, on the left (x -13 .. -2, z -2 .. 15)
WX0, WX1, WZ0, WZ1 = -13.0, -2.0, -2.0, 15.0
box('back_a', (WX0 - XL, 0.4, CEIL - FLOOR), ((XL + WX0) / 2, YB + 0.2, (CEIL + FLOOR) / 2), wall)
box('back_b', (XR - WX1, 0.4, CEIL - FLOOR), ((WX1 + XR) / 2, YB + 0.2, (CEIL + FLOOR) / 2), wall)
box('back_c', (WX1 - WX0, 0.4, WZ0 - FLOOR), ((WX0 + WX1) / 2, YB + 0.2, (FLOOR + WZ0) / 2), wall)
box('back_d', (WX1 - WX0, 0.4, CEIL - WZ1), ((WX0 + WX1) / 2, YB + 0.2, (WZ1 + CEIL) / 2), wall)
frame_m = mat('window_frame', (0.15, 0.15, 0.16), 0.4)
for x in (WX0, (WX0 + WX1) / 2, WX1): box('mullion', (0.25, 0.5, WZ1 - WZ0), (x, YB + 0.2, (WZ0 + WZ1) / 2), frame_m)
for z in (WZ0, 9.0, WZ1): box('transom', (WX1 - WX0, 0.5, 0.25), ((WX0 + WX1) / 2, YB + 0.2, z), frame_m)
box('sill', (WX1 - WX0 + 0.6, 1.2, 0.25), ((WX0 + WX1) / 2, YB - 0.4, WZ0 - 0.1), mat('sill', (0.9, 0.9, 0.9), 0.4), 0.05)
# outside: a soft green garden far away (just colour through the glass, blurred by depth of field)
gm = bpy.data.materials.new('garden'); gm.use_nodes = True; gn = gm.node_tree.nodes; gl_ = gm.node_tree.links
for x_ in list(gn): gn.remove(x_)
gnz = gn.new('ShaderNodeTexNoise'); gnz.inputs['Scale'].default_value = 0.35; gnz.inputs['Detail'].default_value = 4
grp = gn.new('ShaderNodeValToRGB'); grp.color_ramp.elements[0].color = (0.30, 0.42, 0.22, 1); grp.color_ramp.elements[1].color = (0.80, 0.88, 0.72, 1)
gem = gn.new('ShaderNodeEmission'); gem.inputs['Strength'].default_value = 2.2; gout = gn.new('ShaderNodeOutputMaterial')
gl_.new(gnz.outputs['Fac'], grp.inputs['Fac']); gl_.new(grp.outputs['Color'], gem.inputs['Color']); gl_.new(gem.outputs[0], gout.inputs['Surface'])
box('garden', (90, 0.5, 70), (0, YB + 25, FLOOR + 30), gm)

# ---------------------------------------------------------------- desk and things on it
oak = wood_mat('oak', (0.40, 0.26, 0.15), (0.62, 0.45, 0.29))
box('desk', (17, 8.5, 0.4), (0, 0.6, -0.2), oak, 0.04)
leg = mat('leg', (0.12, 0.12, 0.13), 0.35, 1.0)
for x in (-7.8, 7.8):
    for y in (-2.9, 4.1): box('leg', (0.35, 0.35, -FLOOR - 0.4), (x, y, (FLOOR - 0.4) / 2), leg, 0.05)

ceramic = mat('ceramic', (0.92, 0.91, 0.88), 0.18, coat=0.3)
mug = cyl('mug', 0.42, 0.95, (4.4, -0.9, 0.475), ceramic, 0.03)
bpy.ops.mesh.primitive_torus_add(major_radius=0.27, minor_radius=0.06, location=(4.85, -0.9, 0.5), rotation=(math.radians(90), 0, 0))
h = bpy.context.object; h.data.materials.append(ceramic); bpy.ops.object.shade_smooth()
cyl('coffee', 0.37, 0.02, (4.4, -0.9, 0.86), mat('coffee', (0.06, 0.03, 0.015), 0.08))
box('notebook', (2.2, 2.9, 0.14), (-4.5, -0.6, 0.07), mat('cover', (0.36, 0.45, 0.38), 0.6), 0.03, rot=(0, 0, math.radians(14)))
box('pages', (2.12, 2.82, 0.1), (-4.5, -0.6, 0.14), mat('paper', (0.95, 0.94, 0.9), 0.8), 0.01, rot=(0, 0, math.radians(14)))
box('pen', (0.07, 1.6, 0.07), (-3.4, -1.4, 0.06), mat('pen', (0.1, 0.1, 0.12), 0.3, 1.0), 0.03, rot=(0, 0, math.radians(-20)))

leaf = mat('leaf', (0.09, 0.28, 0.1), 0.45); pot = mat('terracotta', (0.62, 0.33, 0.22), 0.8)
def plant(x, y, z, s, n):
    cyl('pot', 0.6 * s, 1.0 * s, (x, y, z + 0.5 * s), pot, 0.04)
    for i in range(n):
        a = i * 2.39996; r = random.uniform(0.0, 0.35) * s; tilt = random.uniform(15, 55)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=(x + math.cos(a) * r, y + math.sin(a) * r, z + (1.0 + random.uniform(0.3, 1.2)) * s),
                                             rotation=(math.radians(tilt), 0, a + math.pi / 2), segments=24, ring_count=12)
        o = bpy.context.object; o.scale = (0.14 * s, 0.07 * s, random.uniform(0.55, 0.9) * s); o.data.materials.append(leaf); bpy.ops.object.shade_smooth()
plant(-6.2, 2.6, 0.0, 1.0, 22)
plant(-12.5, 9.0, FLOOR, 3.4, 34)

# shelf with books on the back wall
shelf = wood_mat('shelf', (0.5, 0.37, 0.25), (0.66, 0.5, 0.34))
cols = [(0.62, 0.55, 0.45), (0.25, 0.32, 0.42), (0.75, 0.68, 0.6), (0.45, 0.25, 0.2), (0.85, 0.82, 0.76), (0.3, 0.4, 0.33), (0.55, 0.5, 0.62)]
for z in (5.5, 10.0):
    box('plank', (10, 2.2, 0.25), (7.5, YB - 1.1, z), shelf, 0.03); x = 2.8
    while x < 11.6:
        w = random.uniform(0.22, 0.45); hgt = random.uniform(1.8, 2.8)
        box('book', (w, 1.6, hgt), (x + w / 2, YB - 1.2, z + 0.125 + hgt / 2), mat('book', random.choice(cols), 0.7), 0.01); x += w + 0.02
        if random.random() < 0.08: x += 0.9
    cyl('vase', 0.35, 1.2, (11.9, YB - 1.1, z + 0.7), ceramic, 0.02)
box('frame', (0.1, 4.2, 3.0), (XR - 0.06, 2.0, 8.5), mat('frame', (0.12, 0.12, 0.12), 0.4), 0.02)
box('art', (0.05, 3.7, 2.5), (XR - 0.12, 2.0, 8.5), mat('art', (0.86, 0.78, 0.68), 0.9))

# ---------------------------------------------------------------- the laptop (silver, 16:10)
alu = mat('aluminium', (0.80, 0.81, 0.83), 0.28, 1.0); keys = mat('keys', (0.07, 0.07, 0.075), 0.55); bezel = mat('bezel', (0.008, 0.008, 0.01), 0.15)
W, D, T = 3.1, 2.2, 0.08
box('base', (W, D, T), (0, 0, T / 2), alu, 0.03)
box('kbwell', (W * 0.86, D * 0.42, 0.006), (0, 0.18, T + 0.0005), mat('well', (0.2, 0.2, 0.21), 0.5), 0.004)
key = box('key', (0.16, 0.14, 0.012), (-1.215, 0.56, T + 0.008), keys, 0.012)
a1 = key.modifiers.new('cols', 'ARRAY'); a1.count = 14; a1.relative_offset_displace = (1.17, 0, 0)
a2 = key.modifiers.new('rows', 'ARRAY'); a2.count = 5; a2.relative_offset_displace = (0, -1.2, 0)
box('trackpad', (W * 0.38, D * 0.26, 0.004), (0, -0.62, T + 0.0005), mat('pad', (0.74, 0.75, 0.77), 0.22, 1.0), 0.01)
hinge = bpy.data.objects.new('hinge', None); sc.collection.objects.link(hinge)
hinge.location = (0, D / 2, T); hinge.rotation_euler = (math.radians(-22), 0, 0)
LH = 2.05
box('lid', (W, 0.06, LH), (0, 0.03, LH / 2), alu, 0.03, hinge)
box('bezel', (W - 0.04, 0.004, LH - 0.04), (0, -0.002, LH / 2), bezel, 0.0, hinge)
SW = W - 0.2; SH = SW * 10 / 16
bpy.ops.mesh.primitive_plane_add(size=1, location=(0, -0.006, LH / 2 + 0.02), rotation=(math.radians(90), 0, 0))
scr = bpy.context.object; scr.name = 'screen'; scr.scale = (SW, SH, 1); scr.parent = hinge
sm = bpy.data.materials.new('screen'); sm.use_nodes = True; n = sm.node_tree.nodes; l = sm.node_tree.links
for x in list(n): n.remove(x)
img = n.new('ShaderNodeTexImage'); img.image = bpy.data.images.load(os.path.abspath(src)); img.interpolation = 'Cubic'
if src.lower().endswith(('.mp4', '.mov')):
    img.image.source = 'MOVIE'; img.image_user.frame_duration = max(frames, 1); img.image_user.use_auto_refresh = True
em = n.new('ShaderNodeEmission'); em.inputs['Strength'].default_value = float(os.environ.get('SCREEN', '0.85'))
gl = n.new('ShaderNodeBsdfGlossy'); gl.inputs['Roughness'].default_value = 0.05
fr = n.new('ShaderNodeFresnel'); fr.inputs['IOR'].default_value = 1.5
mix = n.new('ShaderNodeMixShader'); o = n.new('ShaderNodeOutputMaterial')
l.new(fr.outputs[0], mix.inputs['Fac']); l.new(img.outputs['Color'], em.inputs['Color']); l.new(em.outputs[0], mix.inputs[1]); l.new(gl.outputs[0], mix.inputs[2])
l.new(mix.outputs[0], o.inputs['Surface']); scr.data.materials.append(sm)

# ---------------------------------------------------------------- daylight: sky through the window, sun, soft fill
world = bpy.data.worlds.new('sky'); world.use_nodes = True; wn = world.node_tree.nodes
sky = wn.new('ShaderNodeTexSky')
for st in ('MULTIPLE_SCATTERING', 'NISHITA', 'SINGLE_SCATTERING', 'HOSEK_WILKIE'):
    try: sky.sky_type = st; break
    except Exception: pass
try: sky.sun_elevation = math.radians(32); sky.sun_rotation = math.radians(200)
except Exception: pass
world.node_tree.links.new(sky.outputs['Color'], wn['Background'].inputs['Color']); wn['Background'].inputs['Strength'].default_value = 0.35
sc.world = world
sd = bpy.data.lights.new('sun', 'SUN'); sd.energy = 5.5; sd.angle = math.radians(1.2); sd.color = (1.0, 0.93, 0.83)
from mathutils import Vector
sun = bpy.data.objects.new('sun', sd); sun.rotation_euler = Vector((0.42, -0.62, -0.55)).to_track_quat('-Z', 'Y').to_euler(); sc.collection.objects.link(sun)
def area(name, loc, rot, energy, size, color=(1, 1, 1), sx=None):
    d = bpy.data.lights.new(name, 'AREA'); d.energy = energy; d.color = color
    if sx: d.shape = 'RECTANGLE'; d.size, d.size_y = sx
    else: d.size = size
    ob = bpy.data.objects.new(name, d); ob.location = loc; ob.rotation_euler = [math.radians(r) for r in rot]; sc.collection.objects.link(ob)
area('window_fill', ((WX0 + WX1) / 2, YB - 0.6, 6.5), (-90, 0, 0), 2600, 0, (0.92, 0.96, 1.0), (11, 17))     # the window's skylight, into the room
area('bounce', (8, -12, 8), (70, 0, 35), 500, 10, (1.0, 0.97, 0.92))

# ---------------------------------------------------------------- camera: wide in the room -> the screen, framed for the hand-off
cam_d = bpy.data.cameras.new('cam'); cam_d.lens = 40; cam_d.dof.use_dof = True; cam_d.dof.aperture_fstop = 1.6; cam_d.dof.focus_object = scr
cam = bpy.data.objects.new('cam', cam_d); sc.collection.objects.link(cam); sc.camera = cam
target = bpy.data.objects.new('target', None); sc.collection.objects.link(target)
tr = cam.constraints.new('TRACK_TO'); tr.target = target; tr.track_axis = 'TRACK_NEGATIVE_Z'; tr.up_axis = 'UP_Y'
th = math.radians(22); cy, cz = D / 2 + 0.392, T + 0.971                 # screen centre (world)
nrm = (0, -math.cos(th), math.sin(th)); up = (0, math.sin(th), math.cos(th))
dist = 4.64; aim_up = 0.17
end_t = (0, cy + up[1] * aim_up, cz + up[2] * aim_up)
end_c = (0, end_t[1] + nrm[1] * dist, end_t[2] + nrm[2] * dist)
start_c, start_t = (6.0, -10.8, 2.6), (-0.9, 1.7, 1.6)
for f, c, t_ in ((1, start_c, start_t), (max(frames, 2), end_c, end_t)):
    cam.location = c; cam.keyframe_insert('location', frame=f); target.location = t_; target.keyframe_insert('location', frame=f)
if frames == 1 or os.environ.get('FRAME'):
    sc.frame_set(int(os.environ.get('FRAME', '1'))); sc.render.filepath = os.path.abspath(out); bpy.ops.render.render(write_still=True)
else:
    os.makedirs(out, exist_ok=True); sc.render.filepath = os.path.join(os.path.abspath(out), 'f_'); bpy.ops.render.render(animation=True)
print('rendered', out, 'on', sc.cycles.device)
