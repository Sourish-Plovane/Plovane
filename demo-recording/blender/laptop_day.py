"""The Build shot of the Plovane film, in Blender (Cycles): a bright, sunlit room, a silver laptop on an oak desk by a
big window onto a garden. The screen plays the real Plovane app recording; the camera starts wide in the room and
pushes in until the screen sits where the flat motion graphics take over (screen ~69% of the frame width, a touch low).
Shares the setup and helpers of desk_room.py; surfaces, plants and props are CC0 Poly Haven scans (./ph/).
usage: python laptop_day.py <screen.mp4> <out_dir/ | out.png>     env FRAME, RES, SAMPLES, FSTART/FSTEP as desk_room.py
"""
import math, os, sys
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'desk_room.py')).read()
exec(_src.split('# ' + '-' * 97 + ' the room')[0])          # scene setup + helpers
N = int(os.environ.get('FRAMES', '150')); sc.frame_end = N
D_ = os.environ.get

# ------------------------------------------------------------------------------------------------- the room (metres; floor z = 0)
RX0, RX1, RY0, RY1, RZ = -2.2, 2.2, -3.2, 0.75, 2.75
wall = ph_tex('wall', D_('PH_WALL', 'painted_plaster_wall'), 0.7, tint=(0.97, 0.96, 0.93), bump=0.2)
floor = ph_tex('floor', D_('PH_FLOOR', 'herringbone_parquet'), 0.6, tint=(1.0, 0.95, 0.9), bump=0.3)
box('floor', (RX1 - RX0 + 0.4, RY1 - RY0 + 0.4, 0.04), (0, (RY0 + RY1) / 2, -0.02), floor)
box('ceiling', (RX1 - RX0 + 0.4, RY1 - RY0 + 0.4, 0.04), (0, (RY0 + RY1) / 2, RZ + 0.02), principled('ceil', (0.9, 0.9, 0.88), 0.9))
box('right', (0.1, RY1 - RY0 + 0.4, RZ), (RX1 + 0.05, (RY0 + RY1) / 2, RZ / 2), wall)
box('left', (0.1, RY1 - RY0 + 0.4, RZ), (RX0 - 0.05, (RY0 + RY1) / 2, RZ / 2), wall)
box('front', (RX1 - RX0 + 0.4, 0.1, RZ), (0, RY0 - 0.05, RZ / 2), wall)
# back wall with a big window behind and left of the desk (x -1.9 .. 0.2, z 0.55 .. 2.4)
WX0, WX1, WZ0, WZ1 = -1.95, 0.15, 0.55, 2.4
YW = RY1 + 0.05
box('back_l', (WX0 - RX0 + 0.2, 0.12, RZ), ((RX0 - 0.2 + WX0) / 2, YW, RZ / 2), wall)
box('back_r', (RX1 + 0.2 - WX1, 0.12, RZ), ((WX1 + RX1 + 0.2) / 2, YW, RZ / 2), wall)
box('back_b', (WX1 - WX0, 0.12, WZ0), ((WX0 + WX1) / 2, YW, WZ0 / 2), wall)
box('back_t', (WX1 - WX0, 0.12, RZ - WZ1), ((WX0 + WX1) / 2, YW, (WZ1 + RZ) / 2), wall)
frame_m = principled('frame', (0.12, 0.12, 0.125), 0.4, 0.3)
for x in (WX0, (WX0 + WX1) / 2, WX1): box('mullion', (0.04, 0.14, WZ1 - WZ0), (x, YW, (WZ0 + WZ1) / 2), frame_m, 0.004)
for z in (WZ0, 1.75, WZ1): box('transom', (WX1 - WX0, 0.14, 0.04), ((WX0 + WX1) / 2, YW, z), frame_m, 0.004)
box('sill', (WX1 - WX0 + 0.1, 0.25, 0.03), ((WX0 + WX1) / 2, RY1 - 0.06, WZ0 - 0.015), principled('sill', (0.92, 0.91, 0.89), 0.35), 0.005)
glass = bpy.data.materials.new('glass'); glass.use_nodes = True; gnt = glass.node_tree
for x in list(gnt.nodes): gnt.remove(x) if False else None
gb = gnt.nodes['Principled BSDF']; gb.inputs['Roughness'].default_value = 0.0
lp = gnt.nodes.new('ShaderNodeLightPath'); trn = gnt.nodes.new('ShaderNodeBsdfTransparent'); mxg = gnt.nodes.new('ShaderNodeMixShader')
gnt.links.new(lp.outputs['Is Camera Ray'], mxg.inputs[0]); gnt.links.new(trn.outputs[0], mxg.inputs[1]); gnt.links.new(trn.outputs[0], mxg.inputs[2])
gnt.links.new(mxg.outputs[0], gnt.nodes['Material Output'].inputs['Surface'])
box('glass', (WX1 - WX0, 0.006, WZ1 - WZ0), ((WX0 + WX1) / 2, YW, (WZ0 + WZ1) / 2), glass)
skirt = principled('skirt', (0.95, 0.94, 0.92), 0.4)
box('sk_r', (0.015, RY1 - RY0, 0.08), (RX1 - 0.008, (RY0 + RY1) / 2, 0.04), skirt, 0.003)
box('sk_b', (RX1 - WX1, 0.015, 0.08), ((WX1 + RX1) / 2, RY1 - 0.008, 0.04), skirt, 0.003)

# ------------------------------------------------------------------------------------------------- desk, laptop, props
DZ = 0.74; DX0, DX1, DY0, DY1 = -0.9, 0.9, -0.2, 0.55
oak = ph_tex('oak', D_('PH_DESK', 'oak_veneer_01'), 1.0, tint=(1.0, 0.95, 0.9), rough_mul=0.85, bump=0.15)
box('desk', (DX1 - DX0, DY1 - DY0, 0.03), (0, (DY0 + DY1) / 2, DZ - 0.015), oak, 0.004)
leg_m = principled('leg_oak', (0.55, 0.42, 0.3), 0.5)
for x in (DX0 + 0.08, DX1 - 0.08):
    for y in (DY0 + 0.08, DY1 - 0.08):
        cyl('leg', 0.022, DZ - 0.03, (x, y, (DZ - 0.03) / 2), oak, 0.002, verts=32)

alu = principled('aluminium', (0.80, 0.81, 0.83), 0.28, 1.0)
keys_m = principled('keys', (0.05, 0.05, 0.055), 0.5); bezel_m = principled('bezel', (0.006, 0.006, 0.008), 0.12)
W, Dp, T = 0.31, 0.215, 0.008
LX, LY = 0.0, 0.08                                             # laptop centre on the desk
box('base', (W, Dp, T), (LX, LY, DZ + T / 2), alu, 0.003)
box('kbwell', (W * 0.86, Dp * 0.42, 0.0006), (LX, LY + 0.018, DZ + T + 0.0001), principled('well', (0.15, 0.15, 0.16), 0.5), 0.0004)
k0 = box('key', (0.0158, 0.0145, 0.0012), (LX - 0.1215, LY + 0.058, DZ + T + 0.0007), keys_m, 0.0012)
a1 = k0.modifiers.new('cols', 'ARRAY'); a1.count = 14; a1.relative_offset_displace = (1.17, 0, 0)
a2 = k0.modifiers.new('rows', 'ARRAY'); a2.count = 5; a2.relative_offset_displace = (0, -1.2, 0)
box('trackpad', (W * 0.4, Dp * 0.28, 0.0004), (LX, LY - 0.062, DZ + T + 0.0001), principled('pad', (0.72, 0.73, 0.75), 0.22, 1.0), 0.001)
hinge = bpy.data.objects.new('hinge', None); sc.collection.objects.link(hinge)
th = math.radians(float(D_('LID', '18')))
hinge.location = (LX, LY + Dp / 2, DZ + T); hinge.rotation_euler = (-th, 0, 0)
LH = 0.205
box('lid', (W, 0.005, LH), (0, 0.0025, LH / 2), alu, 0.003, parent=hinge)
box('bezel', (W - 0.003, 0.0004, LH - 0.003), (0, -0.0002, LH / 2), bezel_m, parent=hinge)
SW = W - 0.02; SH = SW * 10 / 16; SZ = LH / 2 + 0.003
bpy.ops.mesh.primitive_plane_add(size=1, location=(0, -0.0006, SZ), rotation=(math.radians(90), 0, 0))
scr = bpy.context.object; scr.name = 'screen'; scr.scale = (SW, SH, 1); scr.parent = hinge
sm = bpy.data.materials.new('screen'); sm.use_nodes = True; n = sm.node_tree.nodes; l = sm.node_tree.links
for x in list(n): n.remove(x)
img = n.new('ShaderNodeTexImage'); img.image = bpy.data.images.load(os.path.abspath(src)); img.interpolation = 'Cubic'; img.extension = 'EXTEND'
if src.lower().endswith(('.mp4', '.mov')):
    img.image.source = 'MOVIE'; img.image_user.frame_duration = N; img.image_user.frame_start = 1; img.image_user.use_auto_refresh = True
em = n.new('ShaderNodeEmission'); em.inputs['Strength'].default_value = float(D_('SCREEN', '1.6'))
gl = n.new('ShaderNodeBsdfGlossy'); gl.inputs['Roughness'].default_value = 0.05
fr = n.new('ShaderNodeLayerWeight'); fr.inputs['Blend'].default_value = 0.06
blk = n.new('ShaderNodeEmission'); blk.inputs['Strength'].default_value = 0
mxs = n.new('ShaderNodeMixShader'); ad = n.new('ShaderNodeAddShader'); o = n.new('ShaderNodeOutputMaterial')
l.new(img.outputs['Color'], em.inputs['Color']); l.new(fr.outputs['Fresnel'], mxs.inputs[0]); l.new(blk.outputs[0], mxs.inputs[1]); l.new(gl.outputs[0], mxs.inputs[2])
l.new(em.outputs[0], ad.inputs[0]); l.new(mxs.outputs[0], ad.inputs[1]); l.new(ad.outputs[0], o.inputs['Surface']); scr.data.materials.append(sm)

ceramic = principled('ceramic', (0.93, 0.92, 0.89), 0.12, coat=0.4)
bpy.ops.mesh.primitive_cylinder_add(radius=0.042, depth=0.098, location=(0.4, 0.0, DZ + 0.049), vertices=64)
mug = bpy.context.object; mug.data.materials.append(ceramic); sol = mug.modifiers.new('shell', 'SOLIDIFY'); sol.thickness = 0.004
mug.modifiers.new('sub', 'SUBSURF').levels = 2; bpy.ops.object.shade_smooth()
bpy.ops.mesh.primitive_torus_add(major_radius=0.026, minor_radius=0.006, location=(0.445, 0.0, DZ + 0.055), rotation=(math.radians(90), 0, 0))
h = bpy.context.object; h.data.materials.append(ceramic); bpy.ops.object.shade_smooth()
cyl('coffee', 0.038, 0.002, (0.4, 0.0, DZ + 0.075), principled('coffee', (0.03, 0.015, 0.008), 0.05))
box('notebook', (0.15, 0.21, 0.012), (-0.45, -0.02, DZ + 0.006), principled('cover', (0.36, 0.45, 0.38), 0.6), 0.003, rot=(0, 0, math.radians(14)))
box('pages', (0.146, 0.205, 0.004), (-0.45, -0.02, DZ + 0.014), principled('paper', (0.95, 0.94, 0.9), 0.8), 0.001, rot=(0, 0, math.radians(14)))
box('pen', (0.008, 0.14, 0.008), (-0.35, -0.08, DZ + 0.004), principled('pen', (0.1, 0.1, 0.12), 0.3, 1.0), 0.003, rot=(0, 0, math.radians(-20)))
ph_model(D_('PH_PLANT', 'potted_plant_02'), (-0.68, 0.38, DZ), 0.4, fit_height=0.45)
ph_model('potted_plant_01', (-1.65, 0.2, 0.0), 0.0, fit_height=1.25)
ph_model(D_('PH_BOOKS', 'book_encyclopedia_set_01'), (0.62, 0.42, DZ), math.radians(-90), fit_height=0.22)
ph_model('ceramic_vase_01', (0.82, 0.25, DZ), 0.0, fit_height=0.2)
ph_model('Shelf_01', (1.35, RY1 - 0.15, 1.2), 0.0, fit_height=0.9)
for e in filter(None, D_('PH_EXTRA', '').split(';')):
    s_, x_, y_, z_, r_, h_ = e.split(','); ph_model(s_, (float(x_), float(y_), float(z_)), math.radians(float(r_)), fit_height=float(h_))

# ------------------------------------------------------------------------------------------------- daylight: garden HDRI through the window, low sun, soft bounce
world = bpy.data.worlds.new('world'); world.use_nodes = True; wn = world.node_tree.nodes; wl = world.node_tree.links
envn = wn.new('ShaderNodeTexEnvironment'); hp = os.path.join(PH, D_('PH_DAY', 'garden_nook') + '.hdr')
if os.path.exists(hp): envn.image = bpy.data.images.load(hp)
mp = wn.new('ShaderNodeMapping'); tco = wn.new('ShaderNodeTexCoord'); mp.inputs['Rotation'].default_value = (0, 0, math.radians(float(D_('HDRI_ROT', '0'))))
wl.new(tco.outputs['Generated'], mp.inputs['Vector']); wl.new(mp.outputs['Vector'], envn.inputs['Vector'])
wl.new(envn.outputs['Color'], wn['Background'].inputs['Color']); wn['Background'].inputs['Strength'].default_value = float(D_('SKY', '1.0'))
sc.world = world
sun = bpy.data.lights.new('sun', 'SUN'); sun.energy = float(D_('SUN', '4.5')); sun.angle = math.radians(1.0); sun.color = (1.0, 0.93, 0.84)
so = bpy.data.objects.new('sun', sun); sc.collection.objects.link(so)
so.rotation_euler = Vector((0.55, -1.0, -0.55)).to_track_quat('-Z', 'Y').to_euler()      # through the window, across the desk
win = light('window_sky', 'AREA', ((WX0 + WX1) / 2, RY1 - 0.05, (WZ0 + WZ1) / 2), float(D_('WIN', '180')), (0.92, 0.96, 1.0), (WX1 - WX0, WZ1 - WZ0),
            rot=(math.radians(90), 0, 0))
light('bounce', 'AREA', (0.5, -2.6, 2.2), float(D_('BOUNCE', '60')), (1.0, 0.97, 0.93), (2.5, 1.5), rot=(math.radians(60), 0, 0))

# ------------------------------------------------------------------------------------------------- camera: wide in the room -> the screen, framed for the hand-off
cam_d = bpy.data.cameras.new('cam'); cam_d.lens = 40; cam_d.sensor_width = 36; cam_d.clip_start = 0.01
cam_d.dof.use_dof = True; cam_d.dof.aperture_fstop = 2.0
cam = bpy.data.objects.new('cam', cam_d); sc.collection.objects.link(cam); sc.camera = cam
aim = bpy.data.objects.new('aim', None); sc.collection.objects.link(aim)
tc = cam.constraints.new('TRACK_TO'); tc.target = aim; tc.track_axis = 'TRACK_NEGATIVE_Z'; tc.up_axis = 'UP_Y'; cam_d.dof.focus_object = aim
bpy.context.view_layer.update()
scr_c = scr.matrix_world.translation.copy()
nrm = Vector((0, -math.cos(th), math.sin(th))); up = Vector((0, math.sin(th), math.cos(th)))
vis_w = SW / 0.69; dist = vis_w * cam_d.lens / cam_d.sensor_width
end_a = scr_c + up * (SH * 0.05); end_c = end_a + nrm * dist
start_c, start_a = Vector((0.85, -1.9, 1.45)), Vector((-0.25, 0.25, 1.0))
cam.location = start_c; cam.keyframe_insert('location', frame=1); aim.location = start_a; aim.keyframe_insert('location', frame=1)
cam.location = end_c; cam.keyframe_insert('location', frame=N); aim.location = end_a; aim.keyframe_insert('location', frame=N)
for ob in (cam, aim):
    for fc in ob.animation_data.action.fcurves:
        k0_, k1_ = fc.keyframe_points; k0_.interpolation = 'BEZIER'; k0_.easing = 'EASE_IN_OUT'
        k0_.handle_right_type = k1_.handle_left_type = 'AUTO_CLAMPED'
key(cam_d.dof, 'aperture_fstop', [(0, 2.0), ((N - 1) / FPS, 4.0)])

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
