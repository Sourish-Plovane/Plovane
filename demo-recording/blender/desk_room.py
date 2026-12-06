"""The opening shot of the Plovane film, in Blender (Cycles): a small home office at night, lit by one yellow desk lamp
and the monitor. The AI loop plays on the monitor; then Plovane boots, its light fills the room and dawn comes in
through the blinds; the camera flies into the screen until it fills the frame (where the 2D film takes over).
Furniture, plants and surfaces are CC0 scans from Poly Haven (fetched by ph_fetch.py into ./ph/); the monitor,
keyboard and blinds are modelled here.
usage: python desk_room.py <screen.mp4> <out_dir/ | out.png>
  env FRAME=n  one still (look-dev)      env RES=50  smaller      env SAMPLES=256
  env FSTART / FSTEP  render every FSTEP-th frame from FSTART (one process per GPU)
"""
import math, os, sys
import bpy
from mathutils import Vector

src, out = sys.argv[1], sys.argv[2]
FPS = 30; N = 16 * FPS + 1                                     # frames 1..481 = opener time 0..16 s
def F(t): return 1 + round(t * FPS)
PH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ph')
A = {  # Poly Haven slugs (CC0)
    'wall': os.environ.get('PH_WALL', 'painted_plaster_wall'), 'floor': os.environ.get('PH_FLOOR', 'wood_floor_deck'),
    'desk_tex': os.environ.get('PH_DESK', 'wood_table_001'),
    'night': os.environ.get('PH_NIGHT', 'moonless_golf'), 'dawn': os.environ.get('PH_DAWN', 'kloofendal_misty_morning_puresky'),
    'lamp': os.environ.get('PH_LAMP', 'desk_lamp_arm_01'), 'plant': os.environ.get('PH_PLANT', 'potted_plant_04'),
    'mug': os.environ.get('PH_MUG', ''), 'books': os.environ.get('PH_BOOKS', 'book_encyclopedia_set_01'),
    'chair': os.environ.get('PH_CHAIR', ''), 'extra': os.environ.get('PH_EXTRA', ''),
}

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = 'CYCLES'
prefs = bpy.context.preferences.addons['cycles'].preferences
for kind in ('OPTIX', 'CUDA'):
    try:
        prefs.compute_device_type = kind; prefs.get_devices()
        if any(d.type == kind for d in prefs.devices):
            for d in prefs.devices: d.use = d.type == kind
            sc.cycles.device = 'GPU'; break
    except Exception as e: print('no', kind, e)
print('Cycles device:', sc.cycles.device, prefs.compute_device_type)
sc.cycles.samples = int(os.environ.get('SAMPLES', '384')); sc.cycles.adaptive_threshold = 0.008
sc.cycles.use_denoising = True
try: sc.cycles.denoiser = 'OPTIX' if sc.cycles.device == 'GPU' else 'OPENIMAGEDENOISE'
except Exception: pass
sc.cycles.max_bounces = 10; sc.cycles.glossy_bounces = 4; sc.cycles.transparent_max_bounces = 16
sc.cycles.caustics_reflective = sc.cycles.caustics_refractive = False; sc.cycles.blur_glossy = 1.0
sc.render.use_persistent_data = True
sc.render.resolution_x, sc.render.resolution_y, sc.render.fps = 1920, 1080, FPS
sc.render.resolution_percentage = int(os.environ.get('RES', '100'))
sc.render.use_motion_blur = True; sc.render.motion_blur_shutter = 0.25
sc.view_settings.view_transform = 'AgX'; sc.view_settings.look = 'AgX - Medium High Contrast'; sc.view_settings.exposure = float(os.environ.get('EXPOSURE', '0.0'))
sc.frame_start, sc.frame_end = 1, N
sc.render.image_settings.file_format = 'PNG'; sc.render.image_settings.color_depth = '8'


# ------------------------------------------------------------------------------------------------- helpers
def principled(name, color=(0.8, 0.8, 0.8), rough=0.5, metal=0.0, coat=0.0, spec=0.5):
    m = bpy.data.materials.new(name); m.use_nodes = True; b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*color, 1); b.inputs['Roughness'].default_value = rough; b.inputs['Metallic'].default_value = metal
    try: b.inputs['Coat Weight'].default_value = coat
    except KeyError: pass
    return m

def ph_tex(name, slug, scale=1.0, tint=None, rough_mul=1.0, bump=0.4, rot=0.0):
    """A Poly Haven texture set as a material, box-projected in object space (so any box gets it at real scale)."""
    d = os.path.join(PH, slug)
    if not os.path.isdir(d): print('missing texture', slug); return principled(name, tint or (0.7, 0.7, 0.7), 0.6)
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; b = nt.nodes['Principled BSDF']
    tc = nt.nodes.new('ShaderNodeTexCoord'); mp = nt.nodes.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value = (scale,) * 3
    mp.inputs['Rotation'].default_value = (0, 0, rot); nt.links.new(tc.outputs['Object'], mp.inputs['Vector'])
    def img(kind, color):
        for ext in ('jpg', 'png'):
            p = os.path.join(d, f'{kind}.{ext}')
            if os.path.exists(p):
                n = nt.nodes.new('ShaderNodeTexImage'); n.image = bpy.data.images.load(p); n.projection = 'BOX'; n.projection_blend = 0.2
                if not color: n.image.colorspace_settings.name = 'Non-Color'
                nt.links.new(mp.outputs['Vector'], n.inputs['Vector']); return n
    dif = img('Diffuse', True)
    if dif:
        out = dif.outputs['Color']
        if tint:
            mx = nt.nodes.new('ShaderNodeMix'); mx.data_type = 'RGBA'; mx.blend_type = 'MULTIPLY'; mx.inputs['Factor'].default_value = 1.0
            nt.links.new(out, mx.inputs['A']); mx.inputs['B'].default_value = (*tint, 1); out = mx.outputs['Result']
        nt.links.new(out, b.inputs['Base Color'])
    r = img('Rough', False)
    if r:
        mm = nt.nodes.new('ShaderNodeMath'); mm.operation = 'MULTIPLY'; mm.inputs[1].default_value = rough_mul
        nt.links.new(r.outputs['Color'], mm.inputs[0]); nt.links.new(mm.outputs[0], b.inputs['Roughness'])
    nrm = img('nor_gl', False)
    if nrm:
        nm = nt.nodes.new('ShaderNodeNormalMap'); nm.inputs['Strength'].default_value = bump
        nt.links.new(nrm.outputs['Color'], nm.inputs['Color']); nt.links.new(nm.outputs['Normal'], b.inputs['Normal'])
    return m

def box(name, size, loc, material, bevel=0.0, rot=(0, 0, 0), parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.object; o.name = name; o.scale = size; bpy.ops.object.transform_apply(scale=True)
    if bevel: mo = o.modifiers.new('bevel', 'BEVEL'); mo.width = bevel; mo.segments = 4; mo.limit_method = 'ANGLE'
    o.data.materials.append(material); bpy.ops.object.shade_smooth()
    if parent: o.parent = parent
    return o

def cyl(name, r, h, loc, material, bevel=0.0, rot=(0, 0, 0), verts=64):
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, location=loc, rotation=rot, vertices=verts)
    o = bpy.context.object; o.name = name; o.data.materials.append(material)
    if bevel: mo = o.modifiers.new('bevel', 'BEVEL'); mo.width = bevel; mo.segments = 3; mo.limit_method = 'ANGLE'
    bpy.ops.object.shade_smooth(); return o

def ph_model(slug, loc, rot_z=0.0, scale=1.0, fit_height=None):
    """Import a Poly Haven glTF model, put its lowest point on loc (z) and centre it on loc (x, y)."""
    p = os.path.join(PH, slug, f'{slug}.gltf')
    if not slug or not os.path.exists(p): print('missing model', slug); return None
    before = set(bpy.data.objects); bpy.ops.import_scene.gltf(filepath=p); new = [o for o in bpy.data.objects if o not in before]
    root = bpy.data.objects.new(slug + '_root', None); sc.collection.objects.link(root)
    for o in new:
        if o.parent is None: o.parent = root
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(c) for o in new if o.type == 'MESH' for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))); hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    s = scale * (fit_height / (hi.z - lo.z) if fit_height else 1.0)
    for o in new:
        if o.parent is root: o.location = (o.location - Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z)))
    root.scale = (s, s, s); root.rotation_euler = (0, 0, rot_z); root.location = loc
    bpy.context.view_layer.update(); return root

def light(name, kind, loc, energy, color, size=0.1, rot=None, spot=None):
    d = bpy.data.lights.new(name, kind); d.energy = energy; d.color = color
    if kind in ('POINT', 'SPOT'): d.shadow_soft_size = size
    if kind == 'AREA': d.shape = 'RECTANGLE'; d.size, d.size_y = size
    if kind == 'SPOT' and spot: d.spot_size = math.radians(spot[0]); d.spot_blend = spot[1]
    o = bpy.data.objects.new(name, d); o.location = loc; sc.collection.objects.link(o)
    if rot is not None: o.rotation_euler = rot
    return o

def key(datablock, path, pairs, interp='BEZIER'):
    """Keyframe datablock.path at (time s, value) pairs."""
    for t, v in pairs:
        setattr(datablock, path, v) if not isinstance(v, tuple) else setattr(datablock, path, v)
        datablock.keyframe_insert(path, frame=F(t))
    ad = datablock.animation_data if hasattr(datablock, 'animation_data') else None
    if ad and ad.action:
        for fc in ad.action.fcurves:
            for kp in fc.keyframe_points: kp.interpolation = interp

def track_to(o, target_loc):
    o.rotation_euler = (Vector(target_loc) - o.location).to_track_quat('-Z', 'Y').to_euler()


# ------------------------------------------------------------------------------------------------- the room (metres; floor z = 0)
RX0, RX1, RY0, RY1, RZ = -1.9, 1.7, -2.6, 0.62, 2.6           # the desk stands against the back wall (y = RY1)
wall = ph_tex('wall', A['wall'], 0.7, tint=(0.80, 0.78, 0.74), bump=0.25)
floor = ph_tex('floor', A['floor'], 0.6, tint=(0.75, 0.68, 0.62), bump=0.3)
box('floor', (RX1 - RX0 + 0.4, RY1 - RY0 + 0.4, 0.04), ((RX0 + RX1) / 2, (RY0 + RY1) / 2, -0.02), floor)
box('ceiling', (RX1 - RX0 + 0.4, RY1 - RY0 + 0.4, 0.04), ((RX0 + RX1) / 2, (RY0 + RY1) / 2, RZ + 0.02), principled('ceil', (0.82, 0.81, 0.79), 0.9))
box('back', (RX1 - RX0 + 0.4, 0.1, RZ), ((RX0 + RX1) / 2, RY1 + 0.05, RZ / 2), wall)
box('right', (0.1, RY1 - RY0 + 0.4, RZ), (RX1 + 0.05, (RY0 + RY1) / 2, RZ / 2), wall)
box('front', (RX1 - RX0 + 0.4, 0.1, RZ), ((RX0 + RX1) / 2, RY0 - 0.05, RZ / 2), wall)
# left wall with a window (y -0.9 .. 0.4, z 0.95 .. 2.25) and venetian blinds
WY0, WY1, WZ0, WZ1 = -1.05, 0.35, 0.92, 2.28
for nm, sy, cy, sz, cz in (('l_a', WY0 - RY0 + 0.2, (RY0 - 0.2 + WY0) / 2, RZ, RZ / 2), ('l_b', RY1 + 0.2 - WY1, (WY1 + RY1 + 0.2) / 2, RZ, RZ / 2),
                           ('l_c', WY1 - WY0, (WY0 + WY1) / 2, WZ0, WZ0 / 2), ('l_d', WY1 - WY0, (WY0 + WY1) / 2, RZ - WZ1, (WZ1 + RZ) / 2)):
    box(nm, (0.16, sy, sz), (RX0 - 0.08, cy, cz), wall)
trim = principled('trim', (0.86, 0.85, 0.82), 0.35)
for z in (WZ0, WZ1): box('frame_h', (0.2, WY1 - WY0 + 0.08, 0.05), (RX0 - 0.06, (WY0 + WY1) / 2, z), trim, 0.006)
for y in (WY0, WY1): box('frame_v', (0.2, 0.05, WZ1 - WZ0), (RX0 - 0.06, y, (WZ0 + WZ1) / 2), trim, 0.006)
box('sill', (0.26, WY1 - WY0 + 0.16, 0.03), (RX0 + 0.04, (WY0 + WY1) / 2, WZ0 - 0.02), trim, 0.005)
glass = bpy.data.materials.new('glass'); glass.use_nodes = True; gb = glass.node_tree.nodes['Principled BSDF']
gb.inputs['Roughness'].default_value = 0.0; gb.inputs['IOR'].default_value = 1.45
try: gb.inputs['Transmission Weight'].default_value = 1.0
except KeyError: gb.inputs['Transmission'].default_value = 1.0
glass.node_tree.nodes.remove(glass.node_tree.nodes['Material Output']); go = glass.node_tree.nodes.new('ShaderNodeOutputMaterial')
# glass: transparent to light rays so the sun gets through cleanly, glossy for the camera
lp = glass.node_tree.nodes.new('ShaderNodeLightPath'); tr = glass.node_tree.nodes.new('ShaderNodeBsdfTransparent'); mx = glass.node_tree.nodes.new('ShaderNodeMixShader')
glass.node_tree.links.new(lp.outputs['Is Camera Ray'], mx.inputs[0]); glass.node_tree.links.new(tr.outputs[0], mx.inputs[1])
glass.node_tree.links.new(gb.outputs[0], mx.inputs[2]); glass.node_tree.links.new(mx.outputs[0], go.inputs['Surface'])
box('glass', (0.006, WY1 - WY0, WZ1 - WZ0), (RX0 - 0.1, (WY0 + WY1) / 2, (WZ0 + WZ1) / 2), glass)
slat_m = principled('slat', (0.88, 0.87, 0.84), 0.45)
slat = box('slat', (0.025, WY1 - WY0 - 0.04, 0.0015), (RX0 + 0.03, (WY0 + WY1) / 2, WZ1 - 0.04), slat_m, 0.0, rot=(0, math.radians(-38), 0))
ar = slat.modifiers.new('slats', 'ARRAY'); ar.use_relative_offset = False; ar.use_constant_offset = True
ar.constant_offset_displace = (0, 0, -0.022); ar.count = int((WZ1 - WZ0 - 0.06) / 0.022)
box('blind_rail', (0.04, WY1 - WY0 - 0.02, 0.03), (RX0 + 0.03, (WY0 + WY1) / 2, WZ1 - 0.015), slat_m, 0.004)
for y in ((WY0 + 0.12), (WY1 - 0.12)): cyl('cord', 0.0012, WZ1 - WZ0 - 0.04, (RX0 + 0.045, y, (WZ0 + WZ1) / 2 + 0.01), slat_m, verts=8)
# skirting
for nm, sz, lc in (('sk_b', (RX1 - RX0, 0.015, 0.08), ((RX0 + RX1) / 2, RY1 - 0.008, 0.04)), ('sk_r', (0.015, RY1 - RY0, 0.08), (RX1 - 0.008, (RY0 + RY1) / 2, 0.04))):
    box(nm, sz, lc, trim, 0.003)

# ------------------------------------------------------------------------------------------------- the desk and what is on it
DZ = 0.74; DX0, DX1, DY0, DY1 = -0.95, 0.95, -0.15, 0.6
desk_top = ph_tex('desk', A['desk_tex'], 1.0, tint=(0.82, 0.74, 0.66), rough_mul=0.9, bump=0.2)
box('desk', (DX1 - DX0, DY1 - DY0, 0.03), ((DX0 + DX1) / 2, (DY0 + DY1) / 2, DZ - 0.015), desk_top, 0.003)
blk = principled('steel_black', (0.03, 0.03, 0.032), 0.38, 1.0)
for x in (DX0 + 0.06, DX1 - 0.06):
    box('leg', (0.05, 0.05, DZ - 0.03), (x, DY0 + 0.06, (DZ - 0.03) / 2), blk, 0.004); box('leg', (0.05, 0.05, DZ - 0.03), (x, DY1 - 0.06, (DZ - 0.03) / 2), blk, 0.004)
    box('rail', (0.04, DY1 - DY0 - 0.1, 0.04), (x, (DY0 + DY1) / 2, DZ - 0.06), blk, 0.003)
box('rail_back', (DX1 - DX0 - 0.1, 0.04, 0.04), ((DX0 + DX1) / 2, DY1 - 0.06, DZ - 0.06), blk, 0.003)

# the monitor: a 27" 16:9 panel (0.597 x 0.336 m picture), thin bezels, a dark grey matte body on a stand
plast = principled('monitor_plastic', (0.025, 0.025, 0.028), 0.42, coat=0.0)
plast_back = principled('monitor_back', (0.05, 0.05, 0.055), 0.55)
SW, SH = 0.597, 0.336; BZ = 0.008; MC = Vector((0.0, 0.33, DZ + 0.135 + SH / 2 + 0.02))   # screen centre
tilt = math.radians(-4)                                                              # tipped back a little
mon = bpy.data.objects.new('monitor', None); sc.collection.objects.link(mon); mon.location = MC; mon.rotation_euler = (tilt, 0, 0)
box('panel', (SW + 2 * BZ, 0.012, SH + 2 * BZ + 0.012), (0, 0.006, -0.006), plast, 0.003, parent=mon)
box('panel_back', (SW * 0.9, 0.03, SH * 0.82), (0, 0.025, -0.01), plast_back, 0.012, parent=mon)
box('chin_logo', (0.03, 0.001, 0.004), (0, -0.0005, -SH / 2 - 0.009), principled('logo', (0.2, 0.2, 0.21), 0.3, 1.0), parent=mon)
bpy.ops.mesh.primitive_plane_add(size=1, location=(0, -0.0008, 0), rotation=(math.radians(90), 0, 0))
scr = bpy.context.object; scr.name = 'screen'; scr.scale = (SW, SH, 1); scr.parent = mon
sm = bpy.data.materials.new('screen'); sm.use_nodes = True; n = sm.node_tree.nodes; l = sm.node_tree.links
for x in list(n): n.remove(x)
img = n.new('ShaderNodeTexImage'); img.image = bpy.data.images.load(os.path.abspath(src)); img.interpolation = 'Cubic'
img.extension = 'EXTEND'
if src.lower().endswith(('.mp4', '.mov')):
    img.image.source = 'MOVIE'; img.image_user.frame_duration = N; img.image_user.frame_start = 1; img.image_user.use_auto_refresh = True
em = n.new('ShaderNodeEmission'); em.inputs['Strength'].default_value = float(os.environ.get('SCREEN', '2.2'))
gl = n.new('ShaderNodeBsdfGlossy'); gl.inputs['Roughness'].default_value = 0.22; gl.inputs['Color'].default_value = (1, 1, 1, 1)
fr = n.new('ShaderNodeLayerWeight'); fr.inputs['Blend'].default_value = 0.08
ad = n.new('ShaderNodeAddShader'); mxs = n.new('ShaderNodeMixShader'); o = n.new('ShaderNodeOutputMaterial'); bl = n.new('ShaderNodeEmission')
bl.inputs['Strength'].default_value = 0.0
l.new(img.outputs['Color'], em.inputs['Color'])
l.new(fr.outputs['Fresnel'], mxs.inputs[0]); l.new(bl.outputs[0], mxs.inputs[1]); l.new(gl.outputs[0], mxs.inputs[2])
l.new(em.outputs[0], ad.inputs[0]); l.new(mxs.outputs[0], ad.inputs[1]); l.new(ad.outputs[0], o.inputs['Surface'])
scr.data.materials.append(sm)
# stand
alu = principled('stand', (0.6, 0.6, 0.62), 0.35, 1.0)
neck_top = MC + Vector((0, 0.05, -0.02))
box('neck', (0.06, 0.02, MC.z - DZ - 0.02), (0, MC.y + 0.075, (MC.z + DZ) / 2 - 0.02), alu, 0.008, rot=(math.radians(-8), 0, 0))
box('foot', (0.24, 0.17, 0.008), (0, MC.y + 0.04, DZ + 0.004), alu, 0.006)

# keyboard and mouse (modelled): low profile, dark keys
kb_body = principled('kb_body', (0.06, 0.06, 0.065), 0.45, 0.6)
kb_keys = principled('kb_keys', (0.035, 0.035, 0.04), 0.5)
kb = box('keyboard', (0.36, 0.125, 0.012), (-0.03, 0.03, DZ + 0.006), kb_body, 0.003, rot=(math.radians(1.5), 0, 0))
k0 = box('key', (0.0165, 0.0165, 0.006), (-0.03 - 0.165, 0.03 - 0.045, DZ + 0.0135), kb_keys, 0.002)
a1 = k0.modifiers.new('cols', 'ARRAY'); a1.count = 18; a1.relative_offset_displace = (1.16, 0, 0)
a2 = k0.modifiers.new('rows', 'ARRAY'); a2.count = 5; a2.relative_offset_displace = (0, 1.16, 0)
m_ = principled('mouse', (0.05, 0.05, 0.055), 0.35)
bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=(0.27, 0.0, DZ + 0.012), segments=48, ring_count=24)
mo = bpy.context.object; mo.scale = (0.031, 0.056, 0.016); mo.data.materials.append(m_); bpy.ops.object.shade_smooth()
box('mat', (0.82, 0.36, 0.003), (0.04, 0.05, DZ + 0.0015), principled('deskmat', (0.08, 0.085, 0.09), 0.85), 0.002)

# a mug (modelled if no scan), a notebook and pen, a phone face down
ceramic = principled('ceramic', (0.86, 0.85, 0.82), 0.12, coat=0.4)
if not ph_model(A['mug'], (0.52, 0.1, DZ), math.radians(30), fit_height=0.1):
    bpy.ops.mesh.primitive_cylinder_add(radius=0.042, depth=0.098, location=(0.52, 0.1, DZ + 0.049), vertices=64)
    mug = bpy.context.object; mug.data.materials.append(ceramic)
    sol = mug.modifiers.new('shell', 'SOLIDIFY'); sol.thickness = 0.004; mug.modifiers.new('sub', 'SUBSURF').levels = 2
    bpy.ops.object.shade_smooth()
    bpy.ops.mesh.primitive_torus_add(major_radius=0.026, minor_radius=0.006, location=(0.565, 0.1, DZ + 0.055), rotation=(math.radians(90), 0, 0))
    h = bpy.context.object; h.data.materials.append(ceramic); bpy.ops.object.shade_smooth()
    cyl('coffee', 0.038, 0.002, (0.52, 0.1, DZ + 0.075), principled('coffee', (0.03, 0.015, 0.008), 0.05))
box('notebook', (0.15, 0.21, 0.012), (-0.6, 0.02, DZ + 0.006), principled('cover', (0.13, 0.16, 0.2), 0.7), 0.003, rot=(0, 0, math.radians(12)))
box('pen', (0.008, 0.14, 0.008), (-0.5, -0.03, DZ + 0.004), principled('pen', (0.6, 0.6, 0.62), 0.25, 1.0), 0.003, rot=(0, 0, math.radians(-18)))
box('phone', (0.072, 0.15, 0.008), (0.62, -0.06, DZ + 0.004), principled('phone', (0.02, 0.02, 0.022), 0.25), 0.004, rot=(0, 0, math.radians(-8)))

# scanned props
lamp = ph_model(A['lamp'], (-0.72, 0.42, DZ), math.radians(35), fit_height=float(os.environ.get('LAMP_H', '0.48')))
if lamp and os.environ.get('LAMP_BLACK', '1') == '1':                 # a matte black lamp: the red paint pulls the eye
    for o in lamp.children_recursive:
        for sl in getattr(o, 'material_slots', []):
            b = sl.material.node_tree.nodes.get('Principled BSDF') if sl.material and sl.material.use_nodes else None
            if b:
                for lk in list(b.inputs['Base Color'].links): sl.material.node_tree.links.remove(lk)
                b.inputs['Base Color'].default_value = (0.025, 0.025, 0.027, 1); b.inputs['Roughness'].default_value = 0.5
ph_model(A['plant'], (0.8, 0.45, DZ), 0.0, fit_height=0.42)
ph_model(A['books'], (-0.45, 0.5, DZ), math.radians(-90), fit_height=0.24)
ph_model(A['chair'], (0.1, -0.62, 0.0), math.radians(180), fit_height=0.95)
for e in filter(None, A['extra'].split(';')):                 # "slug,x,y,z,rotdeg,height"
    s_, x_, y_, z_, r_, h_ = e.split(','); ph_model(s_, (float(x_), float(y_), float(z_)), math.radians(float(r_)), fit_height=float(h_))

# ------------------------------------------------------------------------------------------------- light: the story is told with it
T_ON0, T_ON1 = 13.0, 14.8                                      # Plovane boots: the room warms out of the gloom
# the world: night outside, then dawn (mix of two Poly Haven HDRIs)
world = bpy.data.worlds.new('world'); world.use_nodes = True; wn = world.node_tree.nodes; wl = world.node_tree.links
for x in list(wn): wn.remove(x)
def env(slug):
    e = wn.new('ShaderNodeTexEnvironment'); p = os.path.join(PH, slug + '.hdr')
    if os.path.exists(p): e.image = bpy.data.images.load(p)
    return e
en, ed = env(A['night']), env(A['dawn'])
bgn, bgd = wn.new('ShaderNodeBackground'), wn.new('ShaderNodeBackground'); wmix = wn.new('ShaderNodeMixShader'); wo = wn.new('ShaderNodeOutputWorld')
wl.new(en.outputs['Color'], bgn.inputs['Color']); wl.new(ed.outputs['Color'], bgd.inputs['Color'])
wl.new(bgn.outputs[0], wmix.inputs[1]); wl.new(bgd.outputs[0], wmix.inputs[2]); wl.new(wmix.outputs[0], wo.inputs['Surface'])
bgn.inputs['Strength'].default_value = 0.25; bgd.inputs['Strength'].default_value = 1.0
sc.world = world
key(wmix.inputs['Fac'], 'default_value', [(0, 0.0), (T_ON0, 0.0), (T_ON1 + 0.6, 1.0)])

# the desk lamp: a sickly, dim yellow pool; after the boot, a clean warm white
lamp_head = Vector((float(os.environ.get('LAMP_X', '-0.52')), float(os.environ.get('LAMP_Y', '0.30')), DZ + float(os.environ.get('LAMP_Z', '0.40'))))
bulb = light('lamp_bulb', 'SPOT', lamp_head, 38, (1.0, 0.62, 0.24), 0.03, spot=(115, 0.6))
track_to(bulb, (-0.25, 0.08, DZ))
key(bulb.data, 'energy', [(0, 38), (T_ON0, 38), (T_ON1, 26)])
key(bulb.data, 'color', [(0, (1.0, 0.62, 0.24)), (T_ON0, (1.0, 0.62, 0.24)), (T_ON1, (1.0, 0.82, 0.62))])
glow = light('lamp_glow', 'POINT', lamp_head + Vector((0, 0, 0.03)), 3.0, (1.0, 0.6, 0.25), 0.04)   # a little spill up the wall
# the sun through the blinds (dawn)
sun = bpy.data.lights.new('sun', 'SUN'); sun.angle = math.radians(0.6); sun.color = (1.0, 0.78, 0.55)
so = bpy.data.objects.new('sun', sun); sc.collection.objects.link(so)
so.rotation_euler = Vector((0.95, -0.12, -0.42)).to_track_quat('-Z', 'Y').to_euler()        # low, from the window side
key(sun, 'energy', [(0, 0.0), (T_ON0 + 0.2, 0.0), (T_ON1 + 0.8, float(os.environ.get('SUN', '9.0')))])
# soft skylight from the window and a faint bounce, both rising with the dawn
win = light('window_sky', 'AREA', (RX0 + 0.05, (WY0 + WY1) / 2, (WZ0 + WZ1) / 2), 0.0, (0.85, 0.9, 1.0), (WY1 - WY0, WZ1 - WZ0),
            rot=(0, math.radians(90), 0))
key(win.data, 'energy', [(0, 1.5), (T_ON0, 1.5), (T_ON1 + 0.8, 60.0)])
fill = light('bounce', 'AREA', (0.3, -1.6, 2.4), 0.0, (1.0, 0.95, 0.9), (2.0, 2.0), rot=(math.radians(35), 0, 0))
key(fill.data, 'energy', [(0, 0.0), (T_ON0, 0.0), (T_ON1 + 0.6, 45.0)])

# ------------------------------------------------------------------------------------------------- the camera
cam_d = bpy.data.cameras.new('cam'); cam_d.lens = 35; cam_d.sensor_width = 36; cam_d.clip_start = 0.01
cam_d.dof.use_dof = True; cam_d.dof.aperture_fstop = 2.2
cam = bpy.data.objects.new('cam', cam_d); sc.collection.objects.link(cam); sc.camera = cam
aim = bpy.data.objects.new('aim', None); sc.collection.objects.link(aim)
tc = cam.constraints.new('TRACK_TO'); tc.target = aim; tc.track_axis = 'TRACK_NEGATIVE_Z'; tc.up_axis = 'UP_Y'
cam_d.dof.focus_object = aim
nrm = Vector((0, -math.cos(tilt), -math.sin(tilt)))           # the screen's normal (towards the viewer)
sx = Vector((1, 0, 0)); sy = Vector((0, -math.sin(tilt), math.cos(tilt))) * -1 * -1
sy = Vector((0, math.sin(-tilt) * -1, math.cos(tilt)))
def on_screen(u, v): return MC + sx * ((u - 0.5) * SW) + Vector((0, -math.sin(tilt), math.cos(tilt))) * ((0.5 - v) * SH)   # u, v from top-left
fill_d = SW * cam_d.lens / cam_d.sensor_width                  # distance at which the picture fills the frame exactly
counter = on_screen(0.90, 0.035)                              # the token count, top right of the chat
CAM = [  # (t, camera position, aim point)
    (0.0, Vector((0.62, -1.75, 1.32)), MC + Vector((-0.1, 0, -0.08))),
    (9.0, Vector((0.30, -0.95, 1.20)), MC + Vector((0.0, 0, -0.03))),
    (10.4, counter + nrm * 0.30 + Vector((0.02, 0, 0.0)), counter),
    (11.9, counter + nrm * 0.27 + Vector((0.01, 0, 0.0)), counter),
    (12.7, Vector((0.16, -0.95, 1.18)), MC),
    (13.9, MC + nrm * 0.92 + Vector((0.05, 0, 0.02)), MC),
    (16.0, MC + nrm * fill_d, MC),
]
for t, c, a in CAM:
    cam.location = c; cam.keyframe_insert('location', frame=F(t)); aim.location = a; aim.keyframe_insert('location', frame=F(t))
key(cam_d.dof, 'aperture_fstop', [(0, 2.2), (9.0, 2.2), (10.4, 4.0), (11.9, 4.0), (12.7, 2.4), (13.9, 2.4), (15.4, 4.0), (16.0, 8.0)])

# ------------------------------------------------------------------------------------------------- render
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
