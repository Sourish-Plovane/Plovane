/*
Input: a host element and a scene description from memory-board.js (planes, contexts with their filled memory cells, overlaps, sends, agents)
Output: The agent memory in 3D with three.js (frontend/whiteboard/vendor/three, MIT): planes stacked like floors, each
  context a slab whose memory cells rise as tiles, sends as glowing arcs with items travelling along them
Processing: Builds a three.js scene, animates it (tiles rise in, arcs flow, idle orbit) and flies the camera from plane
  to plane down the stack; update() rebuilds it when the memory changes
Changed by: Claude Code
Date: 2026-12-16
*/
import * as THREE from './vendor/three/three.module.js';
import { OrbitControls } from './vendor/three/OrbitControls.js';
import { CSS2DRenderer, CSS2DObject } from './vendor/three/CSS2DRenderer.js';

const FLOOR_GAP = 26;  // cells between stacked planes
const TILE = 0.82;      // a memory tile's side, in cells
const reduced = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
const ease = t => 1 - Math.pow(1 - Math.min(1, Math.max(0, t)), 3);

/**
 * Input: h (number), s (number), l (number)
 * Output: THREE.Color
 * Processing: A colour from hue (degrees), saturation and lightness (0..1).
 * Changed by: Claude Code
 * Date: 2026-12-16
 */
const hsl = (h, s, l) => new THREE.Color().setHSL(((h % 360) + 360) % 360 / 360, s, l);

/**
 * Input: w (number), h (number), r (number), depth (number)
 * Output: THREE.ExtrudeGeometry
 * Processing: A rounded slab of w by h cells and the given thickness, lying flat.
 * Changed by: Claude Code
 * Date: 2026-12-16
 */
function slab(w, h, r, depth) {
  const s = new THREE.Shape();
  r = Math.min(r, w / 2, h / 2);
  s.moveTo(r, 0); s.lineTo(w - r, 0); s.quadraticCurveTo(w, 0, w, r); s.lineTo(w, h - r); s.quadraticCurveTo(w, h, w - r, h);
  s.lineTo(r, h); s.quadraticCurveTo(0, h, 0, h - r); s.lineTo(0, r); s.quadraticCurveTo(0, 0, r, 0);
  const g = new THREE.ExtrudeGeometry(s, { depth, bevelEnabled: true, bevelThickness: depth * 0.25, bevelSize: Math.min(0.18, r * 0.4), bevelSegments: 3, curveSegments: 6 });
  g.rotateX(Math.PI / 2);  // lie flat: x across, z toward the viewer, thickness downward
  g.translate(0, depth, 0);
  return g;
}

let softTexture = null;
/**
 * Input: w (number), h (number), strength (number)
 * Output: THREE.Mesh
 * Processing: A soft contact shadow under a slab (a blurred dark patch), cheaper and calmer than real-time shadows across floors.
 * Changed by: Claude Code
 * Date: 2026-12-16
 */
function softShadow(w, h, strength) {
  if (!softTexture) {
    const c = document.createElement('canvas');
    c.width = c.height = 128;
    const x = c.getContext('2d'), g = x.createRadialGradient(64, 64, 10, 64, 64, 64);
    g.addColorStop(0, 'rgba(60,45,25,0.55)');
    g.addColorStop(1, 'rgba(60,45,25,0)');
    x.fillStyle = g;
    x.fillRect(0, 0, 128, 128);
    softTexture = new THREE.CanvasTexture(c);
  }
  const m = new THREE.Mesh(new THREE.PlaneGeometry(w * 1.25 + 2, h * 1.25 + 2), new THREE.MeshBasicMaterial({ map: softTexture, transparent: true, opacity: strength, depthWrite: false }));
  m.rotation.x = -Math.PI / 2;
  return m;
}

/**
 * Input: html (string), cls (string)
 * Output: CSS2DObject
 * Processing: A crisp HTML label that follows a point in the scene.
 * Changed by: Claude Code
 * Date: 2026-12-16
 */
function label(html, cls) {
  const el = document.createElement('div');
  el.className = `m3-label ${cls}`;
  el.innerHTML = html;
  return new CSS2DObject(el);
}

/**
 * Input: host (HTMLElement), scene (object), hooks ({ onPick })
 * Output: object ({ update, flyTo, dispose, ok })
 * Processing: Mount the 3D memory view in host and keep it running until dispose().
 * Changed by: Claude Code
 * Date: 2026-12-16
 */
export function mount(host, scene, hooks = {}) {
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  } catch (err) {
    return { ok: false, error: err };
  }
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.toneMappingExposure = 1.0;
  renderer.domElement.className = 'm3-canvas';
  const labels = new CSS2DRenderer();
  labels.domElement.className = 'm3-labels';
  host.append(renderer.domElement, labels.domElement);

  const world = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(38, 1, 0.5, 4000);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.maxPolarAngle = Math.PI * 0.49;
  controls.minDistance = 12;
  controls.maxDistance = 900;
  controls.autoRotate = !reduced();
  controls.autoRotateSpeed = 0.35;
  controls.addEventListener('start', () => { controls.autoRotate = false; flight = null; });

  world.add(new THREE.HemisphereLight(0xfff8ef, 0xd9d2c5, 1.15));
  const sun = new THREE.DirectionalLight(0xffffff, 1.6);
  world.add(sun, sun.target);
  const fill = new THREE.DirectionalLight(0xbfd4ff, 0.35);
  fill.position.set(-80, 40, -60);
  world.add(fill);

  let content = new THREE.Group(), tiles = [], flows = [], floors = [], start = performance.now(), flight = null, raf = 0;
  world.add(content);

  /**
   * Input: data (object)
   * Output: void
   * Processing: Build every plane, context, tile, overlap, agent and send from the description.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function build(data) {
    world.remove(content);
    content.traverse(o => { o.geometry?.dispose?.(); if (o.material) [].concat(o.material).forEach(m => m.dispose()); if (o.element) o.element.remove(); });
    content = new THREE.Group();
    tiles = []; flows = []; floors = [];
    const widest = Math.max(20, ...data.planes.map(p => p.w));
    data.planes.forEach((p, i) => {
      // Planes stack down the z axis of memory (drawn downward), each centred under the first.
      const floor = new THREE.Group();
      floor.position.set(-p.w / 2, -i * FLOOR_GAP, -p.h / 2);
      floor.userData = { plane: p.id, centre: new THREE.Vector3(0, -i * FLOOR_GAP, 0), w: p.w, h: p.h, bob: i * 1.7 };
      const glass = new THREE.Mesh(slab(p.w, p.h, 2.2, 0.35), new THREE.MeshPhysicalMaterial({
        color: 0xfffdf8, roughness: 0.35, metalness: 0, transparent: true, opacity: i === 0 ? 0.92 : 0.78, clearcoat: 0.6, clearcoatRoughness: 0.3 }));
      glass.userData.pick = { kind: 'plane', id: p.id };
      floor.add(glass);
      const rim = new THREE.LineSegments(new THREE.EdgesGeometry(slab(p.w, p.h, 2.2, 0.35), 30), new THREE.LineBasicMaterial({ color: 0xc9bfae, transparent: true, opacity: 0.55 }));
      floor.add(rim);
      const name = label(`<div class="m3-plane-in"><b>${p.label}</b><small>${p.meta}</small></div>`, 'm3-plane');
      name.position.set(-1.5, 0.2, p.h * 0.5);  // beside the plane's left edge, clear of its contexts
      floor.add(name);
      for (const c of data.contexts.filter(x => x.plane === p.id)) floor.add(contextNode(c));
      for (const s of data.shared.filter(x => x.plane === p.id)) floor.add(sharedNode(s));
      content.add(floor);
      floors.push(floor);
    });
    for (const s of data.sends) {
      const a = data.contexts.find(c => c.id === s.from), b = data.contexts.find(c => c.id === s.to);
      if (a && b) content.add(sendNode(a, b, s, data));
    }
    world.add(content);
    sun.position.set(widest * 0.6, 120, widest * 0.9);
    sun.target.position.set(0, -FLOOR_GAP * (data.planes.length - 1) / 2, 0);
    start = performance.now();
  }

  /**
   * Input: c (object)
   * Output: THREE.Group
   * Processing: One context: a soft slab over its area, its memory tiles rising from it in address order, its name and agents above.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function contextNode(c) {
    const g = new THREE.Group();
    g.position.set(c.x, 0.35, c.y);
    const base = new THREE.Mesh(slab(c.w, c.h, 0.7, 0.3), new THREE.MeshStandardMaterial({ color: hsl(c.hue, 0.35, 0.94), roughness: 0.55 }));
    const under = softShadow(c.w, c.h, 0.45);
    under.position.set(c.w / 2 + 0.4, 0.02, c.h / 2 + 0.6);
    g.add(under);
    base.userData.pick = { kind: 'context', id: c.id };
    g.add(base);
    const edge = new THREE.LineSegments(new THREE.EdgesGeometry(slab(c.w, c.h, 0.7, 0.3), 30), new THREE.LineBasicMaterial({ color: hsl(c.hue, 0.4, 0.6), transparent: true, opacity: 0.7 }));
    g.add(edge);
    g.add(tileMesh(c.cells, 0.3, c.id));
    const tag = label(`<b>${c.label}</b><small>${c.used}% full</small>`, 'm3-ctx');
    tag.position.set(c.w / 2, 1.7, -0.4);
    g.add(tag);
    c.agents.forEach((a, i) => {
      const orb = new THREE.Mesh(new THREE.SphereGeometry(0.55, 24, 16), new THREE.MeshStandardMaterial({ color: hsl(a.hue, 0.6, 0.55), roughness: 0.3, metalness: 0.1, emissive: hsl(a.hue, 0.7, 0.35), emissiveIntensity: a.working ? 0.6 : 0.15 }));
      orb.position.set(1.2 + i * 1.6, 3.4, c.h + 0.2);
      orb.userData = { bob: a.working, phase: i * 1.3, y: 3.4 };
      const who = label(a.initials, 'm3-agent');
      who.position.set(0, 0, 0);
      orb.add(who);
      g.add(orb);
      tiles.push({ mesh: orb, agent: true });
    });
    return g;
  }

  /**
   * Input: cells (object[]), lift (number), owner (string)
   * Output: THREE.InstancedMesh | THREE.Group
   * Processing: One glossy rounded tile per memory cell, coloured by partition (the project structure in warm amber); they rise in when shown.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function tileMesh(cells, lift, owner) {
    if (!cells.length) return new THREE.Group();
    const geo = new THREE.BoxGeometry(TILE, 1, TILE);
    geo.translate(0, 0.5, 0);
    const mat = new THREE.MeshPhysicalMaterial({ roughness: 0.28, metalness: 0.05, clearcoat: 0.8, clearcoatRoughness: 0.25 });
    const mesh = new THREE.InstancedMesh(geo, mat, cells.length);
    const color = new THREE.Color();
    cells.forEach((cell, i) => {
      color.copy(cell.keep ? hsl(36, 0.95, 0.6) : hsl(cell.tint, 0.72, 0.66));
      mesh.setColorAt(i, color);
    });
    mesh.userData = { cells, lift, owner, pick: { kind: 'memory', owner } };
    tiles.push({ mesh, cells, lift });
    placeTiles(mesh, cells, lift, 0);
    return mesh;
  }

  const dummy = new THREE.Object3D();
  /**
   * Input: mesh (THREE.InstancedMesh), cells (object[]), lift (number), t (number)
   * Output: void
   * Processing: Put each tile on its cell, as tall as how far it has risen (t from 0 to past 1, staggered by address).
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function placeTiles(mesh, cells, lift, t) {
    cells.forEach((cell, i) => {
      const k = ease((t - cell.order * 0.03) / 0.5);
      const height = (cell.keep ? 0.9 : 0.55 + (cell.rank % 3) * 0.08) * Math.max(0.02, k);
      dummy.position.set(cell.q + 0.5, lift, cell.r + 0.5);
      dummy.scale.set(1, height, 1);
      dummy.updateMatrix();
      mesh.setMatrixAt(i, dummy.matrix);
    });
    mesh.instanceMatrix.needsUpdate = true;
  }

  /**
   * Input: s (object)
   * Output: THREE.Group
   * Processing: An overlap: a gold glass volume over the shared cells, with the shared memory's tiles inside.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function sharedNode(s) {
    const g = new THREE.Group();
    g.position.set(s.x, 0.66, s.y);
    const glow = new THREE.Mesh(new THREE.BoxGeometry(s.w, 1.6, s.h), new THREE.MeshPhysicalMaterial({ color: 0xffc46b, transparent: true, opacity: 0.22, roughness: 0.2, emissive: 0xffa53a, emissiveIntensity: 0.25, depthWrite: false }));
    glow.position.set(s.w / 2, 0.8, s.h / 2);
    g.add(glow);
    g.add(tileMesh(s.cells, 0, s.key));
    return g;
  }

  /**
   * Input: a (object), b (object), s (object), data (object)
   * Output: THREE.Group
   * Processing: A send between two contexts (across planes too): a glowing arc with small items travelling along it.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function sendNode(a, b, s, data) {
    const at = c => {
      const i = data.planes.findIndex(p => p.id === c.plane), p = data.planes[i];
      return new THREE.Vector3(c.x + c.w / 2 - p.w / 2, -i * FLOOR_GAP + 1.4, c.y + c.h / 2 - p.h / 2);
    };
    const p1 = at(a), p2 = at(b), mid = p1.clone().lerp(p2, 0.5);
    mid.y = Math.max(p1.y, p2.y) + 3 + p1.distanceTo(p2) * 0.3;
    const curve = new THREE.QuadraticBezierCurve3(p1, mid, p2);
    const g = new THREE.Group();
    const tube = new THREE.Mesh(new THREE.TubeGeometry(curve, 64, 0.09, 8, false), new THREE.MeshBasicMaterial({ color: 0xd9774f, transparent: true, opacity: 0.75 }));
    g.add(tube);
    for (let k = 0; k < 4; k++) {
      const bead = new THREE.Mesh(new THREE.SphereGeometry(0.28, 16, 12), new THREE.MeshBasicMaterial({ color: 0xffb08a }));
      g.add(bead);
      flows.push({ bead, curve, offset: k / 4 });
    }
    return g;
  }

  /**
   * Input: index (number), instant (boolean)
   * Output: void
   * Processing: Fly the camera to a plane in the stack (down the z axis of memory), easing in and out.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function flyTo(index, instant = false) {
    const floor = floors[Math.max(0, Math.min(floors.length - 1, index))];
    if (!floor) return;
    const { centre, w, h } = floor.userData;
    const dist = Math.max(w, h) * 1.05 + 18;
    const target = centre.clone();
    const eye = centre.clone().add(new THREE.Vector3(dist * 0.55, dist * 0.62, dist * 0.72));
    controls.autoRotate = false;
    if (instant || reduced()) { camera.position.copy(eye); controls.target.copy(target); controls.update(); return; }
    flight = { t0: performance.now(), from: camera.position.clone(), to: eye, look0: controls.target.clone(), look: target, ms: 1100 };
  }

  /**
   * Input: none
   * Output: void
   * Processing: Frame the whole stack from the front, a little above.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function overview(instant = false) {
    const n = floors.length, widest = Math.max(20, ...floors.map(f => Math.max(f.userData.w, f.userData.h)));
    const target = new THREE.Vector3(0, -FLOOR_GAP * (n - 1) / 2, 0);
    const dist = widest * 0.85 + FLOOR_GAP * (n - 1) * 1.05 + 12;
    const eye = target.clone().add(new THREE.Vector3(dist * 0.6, dist * 0.42, dist * 0.85));
    if (instant || reduced()) { camera.position.copy(eye); controls.target.copy(target); controls.update(); return; }
    flight = { t0: performance.now(), from: camera.position.clone(), to: eye, look0: controls.target.clone(), look: target, ms: 1000 };
  }

  const ray = new THREE.Raycaster(), pointer = new THREE.Vector2();
  let down = null, held = null;
  renderer.domElement.addEventListener('pointerdown', e => { down = [e.clientX, e.clientY]; held = e.pointerId; });
  /**
   * Input: none
   * Output: void
   * Processing: End a drag whose release the page never saw (a move with no button held, the window losing focus), so the view stops turning with the mouse and nothing is picked.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function letGo() {
    if (held === null) return;
    const id = held;
    down = held = null;
    renderer.domElement.dispatchEvent(new PointerEvent('pointercancel', { pointerId: id, bubbles: true }));
  }
  renderer.domElement.addEventListener('pointermove', e => { if (e.pointerType !== 'touch' && !e.buttons) letGo(); }, true);
  renderer.domElement.addEventListener('pointerup', () => { held = null; }, true);
  window.addEventListener('blur', letGo);
  renderer.domElement.addEventListener('pointerup', e => {
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
    const r = renderer.domElement.getBoundingClientRect();
    pointer.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(pointer, camera);
    const hitObj = ray.intersectObjects(content.children, true).find(h => h.object.userData.pick);
    if (!hitObj) return;
    const pick = { ...hitObj.object.userData.pick };
    if (pick.kind === 'memory' && hitObj.instanceId != null) pick.index = hitObj.object.userData.cells[hitObj.instanceId]?.index;
    hooks.onPick?.(pick);
  });

  /**
   * Input: none
   * Output: void
   * Processing: Match the canvas to its host.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function resize() {
    const w = host.clientWidth || 1, h = host.clientHeight || 1;
    renderer.setSize(w, h, false);
    renderer.domElement.style.width = `${w}px`;
    renderer.domElement.style.height = `${h}px`;
    labels.setSize(w, h);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  const watch = new ResizeObserver(resize);
  watch.observe(host);

  /**
   * Input: now (number)
   * Output: void
   * Processing: One frame: tiles rising, planes breathing, sends flowing, working agents bobbing, the camera flight, then draw.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function frame(now) {
    raf = requestAnimationFrame(frame);
    if (!host.isConnected || host.offsetParent === null) return;
    const t = (now - start) / 1000, still = reduced();
    for (const item of tiles) {
      if (item.agent) {
        const d = item.mesh.userData;
        item.mesh.position.y = d.y + (d.bob && !still ? Math.sin(t * 5 + d.phase) * 0.35 : 0);
      } else if (t < 4) placeTiles(item.mesh, item.cells, item.lift, still ? 9 : t);
    }
    for (const f of floors) f.position.y = f.userData.centre.y + (still ? 0 : Math.sin(t * 0.6 + f.userData.bob) * 0.12);
    for (const f of flows) f.bead.position.copy(f.curve.getPoint((t * 0.22 + f.offset) % 1));
    if (flight) {
      const k = ease((now - flight.t0) / flight.ms);
      camera.position.lerpVectors(flight.from, flight.to, k);
      controls.target.lerpVectors(flight.look0, flight.look, k);
      if (k >= 1) flight = null;
    }
    controls.update();
    renderer.render(world, camera);
    labels.render(world, camera);
  }

  build(scene);
  resize();
  overview(true);
  camera.position.multiplyScalar(1.35);  // start a little farther out and glide in
  overview();
  raf = requestAnimationFrame(frame);

  return {
    ok: true,
    update(data) { build(data); },
    flyTo,
    overview,
    dispose() { cancelAnimationFrame(raf); watch.disconnect(); controls.dispose(); renderer.dispose(); renderer.domElement.remove(); labels.domElement.remove(); },
  };
}
