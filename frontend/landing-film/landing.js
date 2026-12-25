/*
Input: Scrolling, resizing, the pointer, menu, layer, play and cookie clicks, and the beta application form
Output: The hero and map scene, the whiteboard assembling itself, the story of a costly AI fix, the moving sections,
  the cookie notice and a sent application
Processing: Draws one simple swell of dotted hills with WebGL and flattens it into a map with the scroll, builds the hero whiteboard
  from pieces of a real screenshot, plays the story, the drawing and the whiteboard clips, lifts the layers apart, then checks the form and
  inserts it as a row in the Supabase table beta_applications using the public key in supabase-config.js
  (the same table as frontend/landing). With no key set, it says applications cannot be
  sent and points to email. The browser keeps only the cookie answer (localStorage, plovane-cookies).
Changed by: Claude Code
Date: 2026-12-24
*/

const root = document.documentElement;
root.classList.add('js');
const still = window.matchMedia('(prefers-reduced-motion: reduce)');
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const clamp01 = (n) => Math.min(1, Math.max(0, n));
const ramp = (a, b, n) => { const t = clamp01((n - a) / (b - a)); return t * t * (3 - 2 * t); };
const mix = (a, b, t) => a + (b - a) * t;

// Nav: the menu on phones, the section being read, the colours of the sky behind it, and the fill along its edge
const nav = $('#nav');
const toggle = $('.nav-toggle');
const links = $('#nav-links');
const setMenu = (open) => {
  toggle.setAttribute('aria-expanded', String(open));
  toggle.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
  links.classList.toggle('open', open);
  nav.classList.toggle('menu-open', open);
};
toggle.addEventListener('click', () => setMenu(toggle.getAttribute('aria-expanded') !== 'true'));
links.addEventListener('click', (e) => { if (e.target.closest('a')) setMenu(false); });
const navLinks = $$('a', links);
const navTargets = navLinks.map((a) => $(a.getAttribute('href')));
const beta = $('#beta');
const drawNav = (vh, night) => {
  const room = root.scrollHeight - vh;
  nav.style.setProperty('--page', (room > 0 ? clamp01(window.scrollY / room) : 1).toFixed(4));
  nav.classList.toggle('top', window.scrollY < 24);
  nav.classList.toggle('night', night);
  let current = -1;
  navTargets.forEach((el, i) => { if (el && el.getBoundingClientRect().top < vh * 0.45) current = i; });
  if (beta.getBoundingClientRect().top < vh * 0.45) current = -1;
  navLinks.forEach((a, i) => {
    a.classList.toggle('on', i === current);
    if (i === current) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current');
  });
};

// Scene: rows of dots shaped into one slow, smooth swell of hills. The same dots flatten into the product's map:
// `flat` runs from the hills (0) to straight down (1), `dawn` from night to day. Every dot is violet or yellow (`tone`)
const TAN = Math.tan(Math.PI / 8);
const TOP = { h: 9, z: -9 };
const VERT = `
attribute vec2 aLow, aFlat; attribute vec2 aInfo;
uniform float uTime, uFlat, uDawn, uIntro, uPx, uAspect, uTan, uQuietK; uniform vec3 uCam; uniform vec2 uPitch, uTop; uniform vec4 uQuiet;
varying vec4 vCol;
float swell(vec2 p){ return sin(p.x*.34+p.y*.16+uTime*.1)*.6+sin(p.y*.42-p.x*.1-uTime*.07)*.4; }
void main(){
  float kind=aInfo.x, tone=aInfo.y, b=swell(aLow), dist=-aLow.y;
  vec3 ink=mix(vec3(.36,.30,.94),vec3(.86,.62,.0),tone);
  vec2 g=mix(aLow, vec2(aFlat.x*uTop.x, ${TOP.z.toFixed(1)}-aFlat.y*uTop.y), uFlat);
  vec3 p=vec3(g.x,b*(.32+.155*dist)*(1.-uFlat),g.y)-uCam;
  float vy=p.y*uPitch.x+p.z*uPitch.y, depth=p.y*uPitch.y-p.z*uPitch.x;
  gl_Position=vec4(p.x/(uTan*uAspect), vy/uTan, 0., depth);
  if(depth<.2){ gl_Position=vec4(2.,2.,2.,1.); }
  vec2 ndc=gl_Position.xy/gl_Position.w;
  float h=clamp(b*.5+.5,0.,1.), fog=1.-smoothstep(9.,24.,dist)*.75;
  vec3 night=mix(mix(vec3(.38,.30,.95),vec3(.74,.69,1.),h),mix(vec3(.62,.43,.02),vec3(1.,.82,.27),h),tone);
  vec3 day=mix(mix(mix(vec3(.72,.68,.98),vec3(1.,.84,.42),tone),ink,h*h),ink,uFlat);
  float a=(.34+.66*h)*fog*smoothstep(0.,1.,uIntro*1.2-dist*.045), size=clamp((20.+6.*h)/depth,2.,6.);
  a=mix(a,.17,uFlat); size=mix(size,1.7,uFlat);
  if(kind>.5){ a=smoothstep(.9,1.,uFlat)*(kind>1.5?1.:.45); size=kind>1.5?8.5:1.9; }
  vec2 q=smoothstep(uQuiet.xy-.16,uQuiet.xy,ndc)*(1.-smoothstep(uQuiet.zw,uQuiet.zw+.16,ndc));
  a*=mix(1.,.2,q.x*q.y*uQuietK);
  gl_PointSize=size*uPx;
  vCol=vec4(mix(night,day,uDawn),a);
}`;
const FRAG = `
precision mediump float; varying vec4 vCol;
void main(){
  float a=smoothstep(1.,.6,length(gl_PointCoord*2.-1.))*vCol.a;
  gl_FragColor=vec4(vCol.rgb*a,a);
}`;
// The fourteen files on the flat map, in columns by folder: web, auth, payments, refunds, ledger, then the other two.
// Each entry is [column, row]; payments is yellow, the rest violet
const FILES = [[3, 1], [2, 0], [0, 0], [1, 0], [4, 0], [2, 1], [5, 1], [3, 0], [5, 0], [1, 1], [0, 1], [2, 2], [3, 2], [4, 1]];
const FOLDER_YELLOW = [0, 0, 1, 0, 0, 0];
const spotFor = ([c, r], w) => {
  if (w > 1080) return [0.05 + c * 0.16, 0.54 + r * 0.13];
  if (w >= 760) return [0.08 + (c % 3) * 0.31, (c < 3 ? 0.42 : 0.7) + r * 0.08];
  return [0.06 + (c % 2) * 0.475, [0.36, 0.53, 0.77][c >> 1] + r * 0.07];
};
const rand = (n) => { const s = Math.sin(n * 127.1 + 311.7) * 43758.5453; return s - Math.floor(s); };
const makeHills = (canvas) => {
  const gl = canvas.getContext('webgl', { alpha: true, antialias: false, premultipliedAlpha: true });
  const hills = { w: 1, h: 1, count: 0, files: [], state: { time: 14, flat: 0, dawn: 0, intro: 9, cam: [0, 1.25, 0], pitch: 0.12, quiet: [0, 0, 0, 0], quietK: 0 } };
  let u = null, dpr = 1;
  if (gl) {
    const prog = gl.createProgram();
    [[gl.VERTEX_SHADER, VERT], [gl.FRAGMENT_SHADER, FRAG]].forEach(([type, src]) => {
      const sh = gl.createShader(type); gl.shaderSource(sh, src); gl.compileShader(sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) console.error(gl.getShaderInfoLog(sh));
      gl.attachShader(prog, sh);
    });
    gl.linkProgram(prog);
    if (gl.getProgramParameter(prog, gl.LINK_STATUS)) {
      gl.useProgram(prog);
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
      [['aLow', 0], ['aFlat', 8], ['aInfo', 16]].forEach(([name, off]) => { const at = gl.getAttribLocation(prog, name); gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 24, off); });
      u = new Proxy({}, { get: (seen, k) => (k in seen ? seen[k] : (seen[k] = gl.getUniformLocation(prog, k))) });
      gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.clearColor(0, 0, 0, 0);
    }
  }
  hills.live = Boolean(u);
  hills.size = () => {
    const w = canvas.clientWidth, h = canvas.clientHeight, narrow = w < 760, aspect = w / h;
    dpr = Math.min(window.devicePixelRatio || 1, narrow ? 1.75 : 2);
    hills.w = w; hills.h = h; hills.aspect = aspect;
    canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
    const out = [], spread = 0.5 * aspect + 0.12, put = (low, map, kind, tone) => out.push(low[0], low[1], map[0], map[1], kind, tone);
    const cols = Math.round(Math.min(150, Math.max(56, w / 10))), rows = narrow ? 44 : 56, step = narrow ? 22 : 28;
    for (let j = 0; j < rows; j += 1) {
      const d = 2.4 + 22 * Math.pow(j / (rows - 1), 1.6);
      for (let i = 0; i <= cols; i += 1) {
        const x = (i / cols) * 2 - 1;
        put([x * (1.4 + d * spread), -d], [(Math.round(((x * 1.04 + 1) / 2) * w / step) * step / w) * 2 - 1, 1 - (Math.round((1.04 - (j / (rows - 1)) * 1.08) * h / step) * step / h) * 2], 0, Number(x + (rand(i * 1.7 + j * 31.3) - 0.5) * 0.3 < -0.3));
      }
    }
    // The map's lights, and one straight line down each folder
    hills.files = FILES.map((f) => { const [x, y] = spotFor(f, w); return { folder: f[0], x: x * w, y: y * h, map: [x * 2 - 1, 1 - y * 2] }; });
    const low = ([x, y]) => [x * 5 * aspect, -9 + y * 4];
    FOLDER_YELLOW.forEach((tone, c) => {
      const col = hills.files.filter((f) => f.folder === c).sort((p, q) => p.y - q.y), top = col[0], end = col[col.length - 1], n = Math.round((end.y - top.y) / 1.5);
      for (let i = 0; i <= n; i += 1) { const m = [top.map[0], mix(top.map[1], end.map[1], i / n)]; put(low(m), m, 1, tone); }
      col.forEach((f) => put(low(f.map), f.map, 2, tone));
    });
    hills.count = out.length / 6;
    if (u) { gl.viewport(0, 0, canvas.width, canvas.height); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(out), gl.STATIC_DRAW); }
  };
  hills.draw = () => {
    if (!u) return;
    const s = hills.state;
    gl.uniform1f(u.uTime, s.time); gl.uniform1f(u.uFlat, s.flat); gl.uniform1f(u.uDawn, ramp(0.5, 0.82, s.dawn)); gl.uniform1f(u.uIntro, s.intro);
    gl.uniform1f(u.uPx, dpr); gl.uniform1f(u.uAspect, hills.aspect); gl.uniform1f(u.uTan, TAN); gl.uniform3fv(u.uCam, s.cam); gl.uniform2f(u.uPitch, Math.cos(s.pitch), Math.sin(s.pitch));
    gl.uniform2f(u.uTop, TOP.h * TAN * hills.aspect, TOP.h * TAN); gl.uniform4fv(u.uQuiet, s.quiet); gl.uniform1f(u.uQuietK, s.quietK);
    gl.clear(gl.COLOR_BUFFER_BIT); gl.drawArrays(gl.POINTS, 0, hills.count);
  };
  return hills;
};

// Scene, hero to product: the hills belong to the hero and fade out with it; the statement is on plain dark; the
// same dots come back on white as the product's map
const journey = $('#journey');
const scene = $('.scene');
const hero = $('.hero');
const heroCopy = $('.hero-copy');
const rise = $('.rise');
const shot = $('.product-shot');
const canvas = $('.scene-canvas');
const hills = makeHills(canvas);
if (!hills.live) root.classList.add('no-gl');
const fileBox = $('.scene-files');
const fileTags = $$('span', fileBox);
const aim = { flat: 0, dawn: 0, tags: 0, seen: true };
const readJourney = (vh) => {
  const top = rise.getBoundingClientRect().top, up = (vh - top) / vh, s = up / (rise.offsetHeight / vh / 2.5);
  const here = ramp(0, 0.45, hero.getBoundingClientRect().bottom / vh), exit = clamp01((vh * 0.98 - shot.getBoundingClientRect().top) / (vh * 0.5));
  const shown = Math.max(here, ramp(0.85, 1.05, up) * (1 - exit));
  aim.dawn = ramp(0.3, 0.88, s);
  aim.flat = still.matches ? Number(s > 0.5) : ramp(0.55, 1.3, s);
  aim.tags = ramp(1.2, 1.5, s);
  aim.seen = shown > 0 && journey.getBoundingClientRect().bottom > 0;
  canvas.style.opacity = shown.toFixed(3); fileBox.style.opacity = (1 - exit).toFixed(3);
  scene.style.setProperty('--here', here.toFixed(3)); root.classList.toggle('past-hero', here === 0);
  fileTags.forEach((tag, i) => { tag.style.opacity = clamp01(aim.tags * 2.2 - i * 0.08); });
  return top > 28;
};
const placeQuiet = () => {
  const r = heroCopy.getBoundingClientRect(), y = window.scrollY;
  hills.state.quiet = [(r.left / hills.w) * 2 - 1, 1 - ((r.bottom + y) / hills.h) * 2, (r.right / hills.w) * 2 - 1.1, 1 - ((r.top + y) / hills.h) * 2];
  hills.files.forEach((f, i) => { fileTags[i].style.transform = `translate(${(f.x + 12).toFixed(1)}px, ${(f.y - 6).toFixed(1)}px)`; });
};
// The hills drift at 30 frames a second. Flattening follows the scroll at full speed, and the finished map does not redraw
const FRAME = 1000 / 30 - 4;
let sceneRaf = 0, last = 0, began = 0;
const drawScene = (now) => {
  sceneRaf = 0;
  const s = hills.state, moving = Math.abs(aim.flat - s.flat) > 0.0005 || Math.abs(aim.dawn - s.dawn) > 0.0005;
  if (!moving && s.flat > 0.999) return;
  if (!moving && !still.matches && now - last < FRAME) { wakeScene(); return; }
  const dt = Math.min(0.05, (now - last) / 1000 || 0.016), k = still.matches ? 1 : 1 - Math.exp(-dt * 9);
  last = now; began = began || now;
  s.intro = still.matches ? 9 : (now - began) / 1000;
  if (!still.matches) s.time += dt;
  s.flat = mix(s.flat, aim.flat, k); s.dawn = mix(s.dawn, aim.dawn, k);
  if (Math.abs(aim.flat - s.flat) < 0.0005) s.flat = aim.flat;
  // Low over the hills, then straight up until it looks down on the map
  const F = s.flat * s.flat * (3 - 2 * s.flat);
  s.cam = [0, mix(1.7, TOP.h, F), mix(0, TOP.z, F)];
  s.pitch = mix(0.13, -Math.PI / 2, F);
  s.quietK = clamp01(1 - (window.scrollY / hills.h) * 2);
  hills.draw();
  if (!still.matches) wakeScene();
};
const wakeScene = () => { if (!sceneRaf && aim.seen && !document.hidden) sceneRaf = requestAnimationFrame(drawScene); };
document.addEventListener('visibilitychange', wakeScene);
// The hero's whiteboard leans a little toward the pointer
if (window.matchMedia('(hover: hover)').matches && !still.matches) {
  const demoEl = $('#demo');
  hero.addEventListener('pointermove', (e) => {
    demoEl.style.setProperty('--tx', ((e.clientX / window.innerWidth) * 2 - 1).toFixed(3)); demoEl.style.setProperty('--ty', ((e.clientY / window.innerHeight) * 2 - 1).toFixed(3));
  }, { passive: true });
}

// Hero: three-quarters of a second after the page loads, the whiteboard takes shape from pieces of its real screenshot: files, links, then panels (2 seconds)
const buildBoard = () => {
  const board = $('.demo-board'), full = $('.demo-full'), W = 1440, H = 757;
  const cards = [[683, 350, 141, 64], [417, 350, 141, 64], [948, 348, 142, 64], [266, 613, 174, 66], [266, 519, 174, 64], [471, 519, 174, 64], [725, 519, 151, 64], [907, 519, 151, 64], [1089, 519, 151, 64], [725, 614, 151, 64], [907, 614, 151, 64], [1089, 614, 151, 64]];
  const wires = ['M557 381H683', 'M823 381H948', 'M440 646H487V590H801V583', 'M440 640H464V514H1164V519', 'M440 608H982V583', 'M353 679V684H892q10 0 10-10V646H907', 'M446 552V734H1164V678'];
  const panels = [[0, 0, 1440, 57, 0, -24], [0, 57, 1440, 49, 0, -24], [0, 106, 1440, 43, 0, -24], [12, 352, 58, 112, -28, 0], [1279, 164, 144, 100, 32, 0], [250, 185, 1010, 100, 0, 14], [658, 709, 124, 35, 0, 24], [1315, 711, 108, 31, 32, 0]];
  const bits = document.createElement('div'); bits.className = 'demo-bits'; bits.setAttribute('aria-hidden', 'true');
  const put = ([x, y, w, h]) => {
    const el = document.createElement('i'); el.className = 'demo-bit';
    el.style.cssText = `left:${x / W * 100}%;top:${y / H * 100}%;width:${w / W * 100}%;height:${h / H * 100}%;background-image:url(${full.getAttribute('src')});background-size:${W / w * 100}% ${H / h * 100}%;background-position:${w === W ? 0 : x / (W - w) * 100}% ${y / (H - h) * 100}%`;
    bits.append(el); return el;
  };
  const out = 'cubic-bezier(0.16, 1, 0.3, 1)', play = (el, frames, delay, duration, easing = out) => el.animate(frames, { delay, duration, easing, fill: 'both' });
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('class', 'demo-lines');
  wires.forEach((d, i) => {
    const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    p.setAttribute('d', d); p.setAttribute('pathLength', '1'); p.setAttribute('stroke-dasharray', '1 1'); if (i % 4 === 1) p.classList.add('g'); svg.append(p);
    play(p, [{ strokeDashoffset: 1 }, { strokeDashoffset: 0 }], 440 + i * 50, 550, 'ease-in-out');
  });
  bits.append(svg);
  cards.forEach((c, i) => {
    play(put(c), [{ opacity: 0, transform: 'scale(0.94)' }, { opacity: 1, transform: 'none' }], i * 33, 440);
  });
  panels.forEach((p, i) => play(put(p), [{ opacity: 0, transform: `translate(${p[4]}px, ${p[5]}px)` }, { opacity: 1, transform: 'none' }], 840 + i * 43, 550));
  board.append(bits);
  play(full, [{ opacity: 0 }, { opacity: 1 }], 1350, 650, 'ease-in-out').onfinish = () => { bits.remove(); full.getAnimations().forEach((a) => a.cancel()); full.style.opacity = ''; };
};
if (still.matches) hero.classList.add('lit');
else {
  const full = $('.demo-full'); full.style.opacity = '0';
  let ready = false, near = false, built = false;
  const go = () => { if (ready && near && !built) { built = true; buildBoard(); } };
  setTimeout(() => hero.classList.add('lit'), 650);
  Promise.all([new Promise((r) => setTimeout(r, 750)), full.decode().catch(() => {})]).then(() => { ready = true; go(); });
  new IntersectionObserver(([e]) => { near = e.isIntersecting; go(); }, { threshold: 0.4 }).observe($('.demo-board'));
}

// Statement: the story plays once when it is mostly in view and rests on its last frame; the button plays it again.
// Every part shares one clock, so each line below reads as "at this moment, look like this". The clock runs at
// three-quarter speed, just under ten seconds in all, and moves 30 times a second
(() => {
  const story = $('#story'), again = $('.story-again', story), svg = $('svg', story);
  const homes = [[168, 285], [58, 196], [58, 388], [168, 164], [168, 406]], pile = [[504, 412], [504, 384], [504, 356], [504, 328], [504, 300]];
  const at = (x, y, k = 1) => ({ transform: `translate(${x}px, ${y}px) scale(${k})` });
  const who = $$('.who', story), bills = $$('.bill', story), sum = $('.sum', story);
  // At rest: every stranger is back outside holding a note
  who.forEach((el, i) => Object.assign(el.style, at(...homes[i])));
  bills.forEach((el, i) => Object.assign(el.style, at(homes[i][0], homes[i][1] - 54, 0.5)));
  if (still.matches) return;
  const END = 7200, SPEED = 0.75, parts = [];
  const track = (el, steps) => {
    const all = steps[0][0] ? [[0, steps[0][1]], ...steps] : steps, end = all[all.length - 1];
    if (end[0] < END) all.push([END, end[1]]);
    const a = el.animate(all.map(([t, look, easing = 'ease-in-out']) => ({ offset: t / END, easing, ...look })), { duration: END, fill: 'both' });
    a.pause(); parts.push(a); return a;
  };
  const off = { opacity: 0 }, on = { opacity: 1 }, says = $$('.story-says span', story);
  track(says[0], [[0, on], [2200, on], [2400, off]]);
  track(says[1], [[2350, off], [2600, on], [4250, on], [4450, off]]);
  track(says[2], [[4400, off], [4650, on]]);
  // Today: one stranger tries the door and the login turns them away
  track($('.lock', story), [[1000, { opacity: 1, transform: 'none' }], [1090, { opacity: 1, transform: 'scale(1.09)' }], [1300, { opacity: 1, transform: 'none' }], [2950, { opacity: 1, transform: 'none' }], [3500, { opacity: 0, transform: 'translate(-30px, 120px) rotate(-24deg)' }, 'ease-in']]);
  // The fix lands on the login and knocks it off
  track($('.fix', story), [[2400, { opacity: 0, transform: 'translateY(-120px)' }], [2650, { opacity: 1, transform: 'translateY(-50px)' }, 'ease-in'], [2950, { opacity: 1, transform: 'translateY(12px)' }, 'ease-out'], [3150, { opacity: 1, transform: 'none' }], [3650, { opacity: 1, transform: 'none' }], [3950, { opacity: 0, transform: 'translateY(-40px)' }]]);
  track($('.gone', story), [[3150, off], [3500, on]]);
  // Time passes
  track($('.when-now', story), [[3900, { transform: 'none' }], [4700, { transform: 'translateX(580px)' }]]);
  track($('.when-past', story), [[3900, { strokeDashoffset: 1 }], [4700, { strokeDashoffset: 0 }]]);
  track($('.when-next', story), [[4300, { fill: '#6d63b8' }], [4700, { fill: '#ffffff' }]]);
  track($('text.when', story), [[3900, { fill: '#ffffff' }], [4500, { fill: '#6d63b8' }]]);
  // Version 2: five strangers walk in, take a note each and walk out
  const sums = [sum, ...[1, 2, 3, 4, 5].map((n) => { const el = sum.cloneNode(); el.textContent = `$${n}0,000`; svg.insertBefore(el, sum.nextSibling); return el; })];
  const leaves = [];
  who.forEach((el, i) => {
    const go = 4650 + i * 230, grab = go + 640, [hx, hy] = homes[i], top = pile[4 - i], note = bills[i];
    leaves.push(grab + 160);
    const trip = [[go, at(hx, hy)], [go + 330, at(330, 300)], [grab, at(top[0] - 74, 330)], [go + 950, at(330, 300)], [go + 1300, at(hx, hy)]];
    track(el, i ? [[4250, { ...at(hx - 26, hy), ...off }], [4550, { ...at(hx, hy), ...on }], ...trip.map(([t, look]) => [t, { ...look, ...on }])]
      : [[450, at(hx, hy)], [1000, at(220, hy), 'ease-out'], [1350, at(hx - 16, hy)], [1550, at(hx, hy)], ...trip]);
    track(note, [[grab, at(...top)], [go + 950, at(330, 246, 0.5)], [go + 1300, at(hx, hy - 54, 0.5)]]);
  });
  sums.forEach((el, n) => { const from = n === 5 ? 0 : leaves[4 - n], to = n ? leaves[5 - n] : END; track(el, [[0, n === 5 ? on : off, 'step-end'], ...(from ? [[from, on, 'step-end']] : []), ...(n ? [[to, off, 'step-end']] : [])]); });
  track($('.room', story), [[0, { stroke: '#ffc629' }], [leaves[2], { stroke: '#ffc629' }], [leaves[4] + 300, { stroke: 'rgba(201, 194, 251, 0.34)' }]]);
  const play = () => {
    let clock = 0, last = 0;
    const tick = (now) => {
      if (now - last >= FRAME) {
        clock = Math.min(END, clock + (last ? Math.min(100, now - last) * SPEED : 0)); last = now;
        parts.forEach((a) => { a.currentTime = clock; });
      }
      if (clock < END) requestAnimationFrame(tick); else again.hidden = false;
    };
    again.hidden = true; requestAnimationFrame(tick);
  };
  again.addEventListener('click', play);
  new IntersectionObserver(([e], seen) => { if (e.isIntersecting) { seen.disconnect(); play(); } }, { threshold: 0.7 }).observe(svg);
})();

// Drawing: the example project draws itself once, in about three seconds, when it scrolls into view (landing.css holds the timing)
(() => {
  const draw = $('.draw');
  new IntersectionObserver(([e], seen) => { if (e.isIntersecting) { seen.disconnect(); draw.classList.add('play'); } }, { rootMargin: '0px 0px -40% 0px' }).observe(draw);
})();

// Layers: the sheets lift apart as they scroll in; each name is joined to its sheet by a trace (yellow for the whiteboard, violet for the rest), and choosing one isolates it
const stack = $('#stack');
const sheets = $$('.sheet', stack);
const names = $$('.stack-names button', stack);
const traces = $('.stack-traces', stack);
const NS = 'http://www.w3.org/2000/svg';
const lines = names.map((b) => { const p = traces.appendChild(document.createElementNS(NS, 'path')), c = traces.appendChild(document.createElementNS(NS, 'circle')); c.setAttribute('r', '4'); if (Number(b.dataset.layer) === 0) [p, c].forEach((el) => el.classList.add('g')); return { p, c }; });
let chosen = -1;
const choose = (n) => {
  chosen = n; stack.classList.toggle('solo', n >= 0);
  sheets.forEach((s, i) => s.classList.toggle('on', i === n));
  names.forEach((b, i) => { const on = Number(b.dataset.layer) === n; b.setAttribute('aria-pressed', String(on)); lines[i].p.classList.toggle('on', on); });
};
names.forEach((b) => b.addEventListener('click', () => choose(chosen === Number(b.dataset.layer) ? -1 : Number(b.dataset.layer))));
// Joins each name to its sheet; also used for the smaller copy in the last benefit
const drawTraces = (box, names, sheets, lines) => {
  const ends = names.map((b) => { const r = b.getBoundingClientRect(), q = $('.pin', sheets[Number(b.dataset.layer)]).getBoundingClientRect(); return { x: r.right - box.left + 14, y: r.top + r.height / 2 - box.top, X: q.left - box.left, Y: q.top - box.top }; });
  const start = Math.max(...ends.map((e) => e.x)) + 10;
  ends.forEach((e, i) => {
    const up = e.Y < e.y, turn = Math.min(start + (up ? i : ends.length - 1 - i) * 14, e.X - 16), r = Math.min(14, Math.abs(e.Y - e.y) / 2), v = up ? -1 : 1;
    lines[i].p.setAttribute('d', `M${e.x} ${e.y}H${turn - r}Q${turn} ${e.y} ${turn} ${e.y + v * r}V${e.Y - v * r}Q${turn} ${e.Y} ${turn + r} ${e.Y}H${e.X}`);
    lines[i].c.setAttribute('cx', e.X); lines[i].c.setAttribute('cy', e.Y);
  });
};
const drawLayers = (vh) => {
  const box = stack.getBoundingClientRect();
  if (box.top > vh * 1.2 || box.bottom < -200) return;
  stack.style.setProperty('--lift', (still.matches ? 1 : ramp(0.05, 0.85, (vh - box.top) / (box.height * 0.5 + vh * 0.5))).toFixed(4));
  if (window.innerWidth > 760) drawTraces(box, names, sheets, lines);
};

// Weak spots: the same five sheets, copied small into the last benefit, with the security sheet in orange (landing.css). The photo there is only for visitors without JavaScript
(() => {
  const pic = $('.weak');
  if (!pic) return;
  const copy = stack.cloneNode(true), labels = $$('.stack-names button', copy);
  copy.removeAttribute('id'); copy.setAttribute('aria-hidden', 'true');
  const names = labels.map((b) => { const s = document.createElement('span'); s.textContent = b.textContent; s.dataset.layer = b.dataset.layer; b.replaceWith(s); return s; });
  const paths = $$('.stack-traces path', copy), dots = $$('.stack-traces circle', copy), lines = names.map((n, i) => ({ p: paths[i], c: dots[i] }));
  [lines[0].p, lines[0].c].forEach((el) => el.classList.add('hot'));
  pic.setAttribute('role', 'img');
  pic.setAttribute('aria-label', 'The five layers of the project map, with the cyber security layer in orange marking a block that has no login check');
  pic.replaceChildren(copy);
  new ResizeObserver(() => { if (window.innerWidth > 760) drawTraces(copy.getBoundingClientRect(), names, $$('.sheet', copy), lines); }).observe(pic);
})();

// Benefits: the headline nearest the middle of the screen is lit, and its picture shows
const benefits = $$('.benefit');
const drawBenefits = (vh) => {
  let best = 0, gap = Infinity;
  benefits.forEach((b, i) => { const r = b.firstElementChild.getBoundingClientRect(), d = Math.abs(r.top + r.height / 2 - vh / 2); if (d < gap) { gap = d; best = i; } });
  benefits.forEach((b, i) => b.classList.toggle('on', i === best));
};

// Film: the frame grows from a little over half the screen to nearly all of it
const film = $('#film-frame');
const drawFilm = (vh) => { film.style.setProperty('--g', still.matches ? 1 : (0.56 + 0.44 * ramp(0, 1, (vh - (film.parentElement.getBoundingClientRect().top + film.offsetTop)) / (vh * 0.85))).toFixed(4)); };

// One pass per scrolled frame moves everything above
let queued = false;
const drawAll = () => {
  queued = false;
  const vh = window.innerHeight;
  drawNav(vh, readJourney(vh)); drawLayers(vh); drawBenefits(vh); drawFilm(vh); wakeScene();
};
const queueAll = () => { if (!queued) { queued = true; requestAnimationFrame(drawAll); } };
window.addEventListener('scroll', queueAll, { passive: true });
if ('ResizeObserver' in window) new ResizeObserver(queueAll).observe(document.body);
let sizeTimer = 0;
const sizeScene = () => { hills.size(); placeQuiet(); queueAll(); };
window.addEventListener('resize', () => { clearTimeout(sizeTimer); sizeTimer = setTimeout(() => { if (hills.w !== canvas.clientWidth || hills.h !== canvas.clientHeight) sizeScene(); else queueAll(); }, 120); });
sizeScene();

// Cookies: the notice shows until it is answered; YouTube loads on its own only after "Accept", otherwise when play is pressed
const filmVideo = document.getElementById('film-video');
const filmCover = document.getElementById('film-cover');
const loadFilm = (extra = '') => {
  filmCover.hidden = true;
  if (!filmVideo.src) filmVideo.src = filmVideo.dataset.src + extra;
};
filmCover.addEventListener('click', (e) => { e.preventDefault(); loadFilm('&autoplay=1'); filmVideo.focus({ preventScroll: true }); });
(() => {
  const KEY = 'plovane-cookies';
  const notice = document.getElementById('cookies');
  let answer = null;
  try { answer = localStorage.getItem(KEY); } catch { /* storage is blocked: ask on every visit */ }
  if (answer === 'accepted') loadFilm();
  notice.hidden = answer === 'accepted' || answer === 'declined';
  notice.addEventListener('click', (e) => {
    const button = e.target.closest('[data-cookies]');
    if (!button) return;
    try { localStorage.setItem(KEY, button.dataset.cookies); } catch { /* not kept: the answer lasts for this visit */ }
    notice.hidden = true;
    if (button.dataset.cookies === 'accepted') loadFilm();
  });
})();

// Teaser window: a second copy of the YouTube player, there only while the window is open, so closing it stops the sound
const modal = document.getElementById('modal');
const modalFilm = document.getElementById('modal-film');
let lastFocus = null;
const openFilm = () => {
  lastFocus = document.activeElement;
  modal.hidden = false;
  document.body.style.overflow = 'hidden';
  modal.querySelector('.modal-close').focus();
  const player = filmVideo.cloneNode();
  player.removeAttribute('id'); player.loading = 'eager'; player.src = `${filmVideo.dataset.src}&autoplay=1`;
  modalFilm.replaceChildren(player);
};
const closeFilm = () => {
  modalFilm.replaceChildren();
  modal.hidden = true;
  document.body.style.overflow = '';
  if (lastFocus) lastFocus.focus({ preventScroll: true });
};
document.querySelectorAll('[data-play]').forEach((b) => b.addEventListener('click', openFilm));
modal.querySelector('.modal-close').addEventListener('click', closeFilm);
modal.addEventListener('click', (e) => { if (e.target === modal) closeFilm(); });
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  if (!modal.hidden) closeFilm();
  setMenu(false);
});

// Beta application: rows go to Supabase (supabase-config.js, supabase/beta_applications.sql)
const SUPABASE = window.PLOVANE_SUPABASE || {};
const form = document.getElementById('apply');
const toolChoices = [...form.querySelectorAll('input[name="tools"]')];
const noneChoice = toolChoices.find((el) => el.value === 'None yet');
toolChoices.forEach((choice) => choice.addEventListener('change', () => {
  if (choice === noneChoice && choice.checked) {
    toolChoices.forEach((el) => { if (el !== noneChoice) el.checked = false; });
  } else if (choice !== noneChoice && choice.checked) {
    noneChoice.checked = false;
  }
}));
const errorBox = document.getElementById('form-error');
const thanks = document.getElementById('thanks');
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

const markField = (el, bad) => {
  const wrap = el.closest('.field, .consent');
  if (wrap) wrap.classList.toggle('invalid', bad);
  el.setAttribute('aria-invalid', String(bad));
};

const check = () => {
  let firstBad = null;
  form.querySelectorAll('[required]').forEach((el) => {
    const v = el.type === 'checkbox' ? el.checked : el.value.trim();
    const bad = !v || (el.type === 'email' && !EMAIL.test(el.value.trim()));
    markField(el, bad);
    if (bad && !firstBad) firstBad = el;
  });
  return firstBad;
};

form.addEventListener('input', (e) => {
  if (e.target.closest('.invalid')) markField(e.target, false);
});

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  errorBox.hidden = true;
  if (noneChoice.checked && toolChoices.some((el) => el !== noneChoice && el.checked)) {
    noneChoice.checked = false;
  }
  const bad = check();
  if (bad) {
    errorBox.textContent = bad.type === 'email' && bad.value ? 'Please check your email address.' : 'Please fill in the highlighted fields.';
    errorBox.hidden = false;
    bad.focus();
    return;
  }
  const data = new FormData(form);
  if (data.get('website')) return;            // a bot filled the hidden field
  if (!SUPABASE.url || !SUPABASE.key) {
    errorBox.textContent = 'Applications cannot be sent right now. Please email info@plovane.com instead.';
    errorBox.hidden = false;
    return;
  }
  const text = (k) => (data.get(k) || '').toString().trim() || null;
  const row = {
    name: text('name'),
    email: text('email'),
    company: text('company'),
    role: text('role'),
    team_size: text('team_size'),
    country: text('country'),
    projects: text('projects'),
    links: text('links'),
    tools: data.getAll('tools'),
    plans: text('plans'),
    source: text('source'),
    consent: data.get('consent') === 'on',
  };

  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  button.textContent = 'Sending…';
  try {
    const res = await fetch(`${SUPABASE.url.replace(/\/$/, '')}/rest/v1/beta_applications`, {
      method: 'POST',
      headers: {
        apikey: SUPABASE.key,
        'Content-Type': 'application/json',
        Prefer: 'return=minimal',
      },
      body: JSON.stringify(row),
    });
    // 409: this email already applied. Show the same thank-you either way.
    if (!res.ok && res.status !== 409) throw new Error(String(res.status));
    document.getElementById('thanks-name').textContent = String(row.name).split(' ')[0];
    form.hidden = true;
    thanks.hidden = false;
    thanks.focus();
  } catch (err) {
    errorBox.textContent = 'Something went wrong sending your application. Please try again.';
    errorBox.hidden = false;
    button.disabled = false;
    button.textContent = 'Submit application';
  }
});

document.getElementById('year').textContent = new Date().getFullYear();

// Beta: the hills once more, drawn once and left still, in daylight
(() => {
  const canvas = $('.beta-hills');
  const draw = () => {
    const calm = draw.hills || (draw.hills = makeHills(canvas));
    calm.size();
    Object.assign(calm.state, { dawn: 1, cam: [0, 1.7, 0], pitch: 0.0, intro: 9 });
    calm.draw();
  };
  new IntersectionObserver(([e], io) => { if (e.isIntersecting) { io.disconnect(); draw(); let t = 0; window.addEventListener('resize', () => { clearTimeout(t); t = setTimeout(draw, 160); }); } }, { rootMargin: '600px 0px' }).observe(canvas);
})();

// Templates: the command types itself once, then the clip under it starts
(() => {
  const cmd = $('.cmd-text'), clip = $('.reel[data-wait]');
  const start = () => { clip.removeAttribute('data-wait'); clip.dispatchEvent(new Event('go')); };
  if (still.matches) { start(); return; }
  const text = cmd.textContent;
  cmd.parentElement.setAttribute('aria-label', text);
  cmd.textContent = '';
  const io = new IntersectionObserver(([e]) => {
    if (!e.isIntersecting) return;
    io.disconnect();
    let i = 0;
    const type = () => { i += 1; cmd.textContent = text.slice(0, i); if (i < text.length) setTimeout(type, 42 + Math.random() * 46); else setTimeout(start, 350); };
    setTimeout(type, 250);
  }, { threshold: 0.9 });
  io.observe(cmd.parentElement);
})();

// Reels: whiteboard clips as crossfading frames; a zoom step pushes in toward the point being zoomed on
(() => {
  $$('.reel').forEach((reel) => {
    const list = (reel.dataset.frames || '').split(',').map((f) => f.trim()).filter(Boolean);
    if (list.length < 2 || still.matches) return;
    const poster = $('.reel-frame', reel);
    const holds = (reel.dataset.hold || '').split(',').map(Number);
    const zooms = (reel.dataset.zoom || '').split(';').map((p) => (p.trim() === '-' || !p.trim() ? null : p.split(',').map(Number)));
    const frames = list.map((src, k) => {
      const img = k === 0 ? poster : document.createElement('img');
      if (k > 0) { img.className = 'reel-frame'; img.alt = ''; img.decoding = 'async'; img.dataset.src = src; reel.appendChild(img); }
      else if (poster.getAttribute('src') !== src) img.dataset.src = src;
      return img;
    });
    let i = 0, timer = 0, visible = false, loaded = false, shown = false;
    const load = () => { if (loaded) return; loaded = true; frames.forEach((f) => { if (f.dataset.src) { f.src = f.dataset.src; delete f.dataset.src; } }); };
    const step = () => {
      timer = 0;
      if (!visible || document.hidden) return;
      const prev = (i + frames.length - 1) % frames.length, z = shown ? zooms[prev] : null;
      frames.forEach((f, k) => {
        if (k === i) { f.classList.add('show'); return; }
        if (z && k === prev) {
          f.style.transformOrigin = `${z[0] * 100}% ${z[1] * 100}%`; f.style.transform = `scale(${Math.min(z[2] || 1.2, 1.2)})`;   // capped so the app's fixed bars don't visibly double
          setTimeout(() => { f.style.transition = 'none'; f.style.transform = ''; void f.offsetWidth; f.style.transition = ''; }, 950);
        }
        f.classList.remove('show');
      });
      shown = true;
      const hold = holds[i] || 1200;
      i = (i + 1) % frames.length;
      timer = setTimeout(step, hold);
    };
    const run = () => {
      const go = visible && !document.hidden && !reel.hasAttribute('data-wait');
      if (go && !timer) step();
      if (!go && timer) { clearTimeout(timer); timer = 0; }
    };
    new IntersectionObserver(([e]) => { if (e.isIntersecting) load(); }, { rootMargin: '400px 0px' }).observe(reel);
    new IntersectionObserver(([e]) => { visible = e.isIntersecting; run(); }, { threshold: 0.35 }).observe(reel);
    document.addEventListener('visibilitychange', run);
    reel.addEventListener('go', run);
  });
})();
