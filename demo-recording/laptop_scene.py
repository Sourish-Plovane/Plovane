"""A laptop on a desk, built procedurally in Blender (no downloaded models), with a REAL screen recording
playing on its display. The screen content is the untouched recording; only the room around it is 3D.
usage: python laptop_scene.py <screen: image or mp4> <out.png | out_dir/> [frames] [samples]
  out.png     -> one still;   out_dir/ -> a PNG sequence (frames long), camera slowly pushing in.
"""
import math, os, sys
import bpy

src, out = sys.argv[1], sys.argv[2]
frames = int(sys.argv[3]) if len(sys.argv) > 3 else 1
samples = int(sys.argv[4]) if len(sys.argv) > 4 else 64

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = samples
try:   # use the GPU when there is one (the rented Vast box); fall back to CPU here
    prefs = bpy.context.preferences.addons['cycles'].preferences
    for kind in ('OPTIX', 'CUDA'):
        prefs.compute_device_type = kind; prefs.get_devices()
        if any(d.type == kind for d in prefs.devices):
            for d in prefs.devices: d.use = d.type == kind
            sc.cycles.device = 'GPU'; break
except Exception as e:
    print('GPU not available:', e)
print('Cycles device:', sc.cycles.device)
sc.cycles.use_denoising = True
sc.render.resolution_x, sc.render.resolution_y, sc.render.fps = 1920, 1080, 24
sc.view_settings.view_transform = 'AgX'; sc.view_settings.look = 'AgX - Medium High Contrast'
sc.frame_start, sc.frame_end = 1, frames


def mat(name, color, rough=0.5, metal=0.0):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*color, 1); b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    return m


def box(name, size, loc, material, bevel=0.0, parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object; o.name = name; o.scale = size
    bpy.ops.object.transform_apply(scale=True)
    if bevel:
        m = o.modifiers.new('bevel', 'BEVEL'); m.width = bevel; m.segments = 4
    o.data.materials.append(material)
    if parent: o.parent = parent
    bpy.ops.object.shade_smooth()
    return o


alu = mat('aluminium', (0.42, 0.43, 0.45), 0.32, 1.0)
dark = mat('keys', (0.02, 0.02, 0.022), 0.6)
bezel = mat('bezel', (0.01, 0.01, 0.012), 0.25)
wood = mat('desk', (0.09, 0.06, 0.04), 0.55)

# desk: a wood top with a little grain from noise
desk = box('desk', (6, 4, 0.08), (0, 0, -0.04), wood)
nt = wood.node_tree; noise = nt.nodes.new('ShaderNodeTexNoise'); noise.inputs['Scale'].default_value = 6
noise.inputs['Detail'].default_value = 8
mapn = nt.nodes.new('ShaderNodeMapping'); mapn.inputs['Scale'].default_value = (1, 18, 1)
tc = nt.nodes.new('ShaderNodeTexCoord'); ramp = nt.nodes.new('ShaderNodeValToRGB')
ramp.color_ramp.elements[0].color = (0.05, 0.032, 0.02, 1); ramp.color_ramp.elements[1].color = (0.13, 0.085, 0.055, 1)
nt.links.new(tc.outputs['Object'], mapn.inputs['Vector']); nt.links.new(mapn.outputs['Vector'], noise.inputs['Vector'])
nt.links.new(noise.outputs['Fac'], ramp.inputs['Fac']); nt.links.new(ramp.outputs['Color'], nt.nodes['Principled BSDF'].inputs['Base Color'])

# laptop base (16:10 machine, ~31 x 22 cm, scaled x10 for comfortable units)
W, D, T = 3.1, 2.2, 0.08
base = box('base', (W, D, T), (0, 0, T / 2), alu, 0.03)
box('keyboard', (W * 0.86, D * 0.42, 0.01), (0, 0.18, T + 0.001), dark, 0.005)
box('trackpad', (W * 0.38, D * 0.26, 0.004), (0, -0.62, T + 0.0005), mat('pad', (0.36, 0.37, 0.39), 0.25, 1.0), 0.01)
# key grid
key = box('key', (0.16, 0.14, 0.012), (-1.215, 0.56, T + 0.008), mat('keycap', (0.03, 0.03, 0.033), 0.45), 0.012)
a1 = key.modifiers.new('cols', 'ARRAY'); a1.count = 14; a1.relative_offset_displace = (1.17, 0, 0)
a2 = key.modifiers.new('rows', 'ARRAY'); a2.count = 5; a2.relative_offset_displace = (0, -1.2, 0)

# lid, hinged at the back edge, opened to ~112 degrees
hinge = bpy.data.objects.new('hinge', None); sc.collection.objects.link(hinge)
hinge.location = (0, D / 2, T); hinge.rotation_euler = (math.radians(-22), 0, 0)
LH = 2.05
lid = box('lid', (W, 0.06, LH), (0, 0.03, LH / 2), alu, 0.03, hinge)
box('bezel', (W - 0.06, 0.004, LH - 0.06), (0, -0.002, LH / 2), bezel, 0.0, hinge)

# the display: the real recording as an emissive image (16:10 panel)
SW = W - 0.22; SH = SW * 10 / 16
bpy.ops.mesh.primitive_plane_add(size=1, location=(0, -0.006, LH / 2 + 0.02), rotation=(math.radians(90), 0, 0))
scr = bpy.context.object; scr.name = 'screen'; scr.scale = (SW, SH, 1); scr.parent = hinge
sm = bpy.data.materials.new('screen'); sm.use_nodes = True; n = sm.node_tree.nodes; l = sm.node_tree.links
for x in list(n): n.remove(x)
img = n.new('ShaderNodeTexImage'); img.image = bpy.data.images.load(os.path.abspath(src))
if src.lower().endswith(('.mp4', '.mov')):
    img.image.source = 'MOVIE'; img.image_user.frame_duration = max(frames, 1); img.image_user.use_auto_refresh = True
em = n.new('ShaderNodeEmission'); em.inputs['Strength'].default_value = 1.25
gl = n.new('ShaderNodeBsdfGlossy'); gl.inputs['Roughness'].default_value = 0.08
mix = n.new('ShaderNodeMixShader'); mix.inputs['Fac'].default_value = 0.025
o = n.new('ShaderNodeOutputMaterial')
l.new(img.outputs['Color'], em.inputs['Color']); l.new(em.outputs[0], mix.inputs[1]); l.new(gl.outputs[0], mix.inputs[2])
l.new(mix.outputs[0], o.inputs['Surface']); scr.data.materials.append(sm)

# light: soft key from the left, a warm practical from behind, dim cool fill; dark room
def area(name, loc, rot, energy, size, color=(1, 1, 1)):
    d = bpy.data.lights.new(name, 'AREA'); d.energy = energy; d.size = size; d.color = color
    ob = bpy.data.objects.new(name, d); ob.location = loc; ob.rotation_euler = [math.radians(r) for r in rot]
    sc.collection.objects.link(ob)
area('key', (-4.5, -2.5, 4.5), (45, 0, -55), 900, 3.5)
area('rim', (3.5, 4.5, 3.0), (-60, 0, 145), 500, 2.0, (1.0, 0.82, 0.6))
area('fill', (4, -4, 2), (65, 0, 45), 120, 4, (0.75, 0.85, 1.0))
world = bpy.data.worlds.new('room'); world.use_nodes = True
world.node_tree.nodes['Background'].inputs['Color'].default_value = (0.006, 0.006, 0.008, 1); sc.world = world

# camera: three-quarter view, shallow depth of field, slow push-in when animated
cam_d = bpy.data.cameras.new('cam'); cam_d.lens = 50; cam_d.dof.use_dof = True; cam_d.dof.aperture_fstop = 2.2
cam = bpy.data.objects.new('cam', cam_d); sc.collection.objects.link(cam); sc.camera = cam
target = bpy.data.objects.new('target', None); target.location = (0, 0.75, 1.15); sc.collection.objects.link(target)
tr = cam.constraints.new('TRACK_TO'); tr.target = target; tr.track_axis = 'TRACK_NEGATIVE_Z'; tr.up_axis = 'UP_Y'
cam_d.dof.focus_object = scr
start, end = (-3.1, -7.6, 3.0), (-2.2, -5.6, 2.45)
cam.location = start; cam.keyframe_insert('location', frame=1)
if frames > 1:
    cam.location = end; cam.keyframe_insert('location', frame=frames)
    for fc in cam.animation_data.action.fcurves if hasattr(cam.animation_data.action, 'fcurves') else []:
        for k in fc.keyframe_points: k.interpolation = 'BEZIER'

if frames == 1:
    sc.render.filepath = os.path.abspath(out); bpy.ops.render.render(write_still=True)
else:
    os.makedirs(out, exist_ok=True); sc.render.filepath = os.path.join(os.path.abspath(out), 'f_'); bpy.ops.render.render(animation=True)
print('rendered', out, 'on', sc.cycles.device, [d.name for d in bpy.context.preferences.addons['cycles'].preferences.devices if d.use])
