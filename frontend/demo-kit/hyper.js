/*
Input: The whiteboard page after the app has loaded
Output: Boot sequence, starfield, cursor glow, click sparks, card tilt, data packets on arrows, demo HUD
Processing: Adds body.hx (which switches on hyper.css) and the decorative layers. Purely visual:
  it never calls the app or the API.
Changed by: Claude Code
Date: 2026-12-03
*/

(() => {
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const body = document.body;
  body.classList.add('hx');
  if (localStorage.getItem('hx-calm') === '1') body.classList.add('hx-calm');

  // ---- background: aurora, grid floor, starfield ----
  const bg = document.createElement('div');
  bg.className = 'hx-bg';
  bg.innerHTML = '<div class="hx-aurora"><i></i><i></i><i></i></div><canvas></canvas><div class="hx-floor"></div><div class="hx-noise"></div><div class="hx-vignette"></div>';
  body.prepend(bg);
  const scan = document.createElement('div');
  scan.className = 'hx-scan';
  body.append(scan);

  const sky = bg.querySelector('canvas'), ctx = sky.getContext('2d');
  let W = 0, H = 0, warp = reduced ? 0 : 1, mx = 0, my = 0;
  const stars = Array.from({ length: 420 }, () => ({ x: Math.random() * 2 - 1, y: Math.random() * 2 - 1, z: Math.random() }));
  function resize() { W = sky.width = innerWidth * devicePixelRatio; H = sky.height = innerHeight * devicePixelRatio; }
  resize(); addEventListener('resize', resize);
  function drawSky() {
    ctx.fillStyle = `rgba(4,1,13,${warp > 0.05 ? 0.25 : 1})`;
    ctx.globalCompositeOperation = 'source-over';
    ctx.clearRect(0, 0, W, H);
    const speed = 0.0007 + warp * 0.03;
    for (const s of stars) {
      const pz = s.z;
      s.z -= speed;
      if (s.z <= 0.01) { s.x = Math.random() * 2 - 1; s.y = Math.random() * 2 - 1; s.z = 1; continue; }
      const k = 0.5 / s.z, ox = mx * 30 * (1 - s.z), oy = my * 30 * (1 - s.z);
      const x = W / 2 + s.x * W * k + ox, y = H / 2 + s.y * H * k + oy;
      const px = W / 2 + s.x * W * (0.5 / pz) + ox, py = H / 2 + s.y * H * (0.5 / pz) + oy;
      const a = Math.min(1, (1 - s.z) * 1.4);
      ctx.strokeStyle = s.x > 0.6 ? `rgba(255,120,230,${a})` : s.y > 0.6 ? `rgba(120,255,240,${a})` : `rgba(220,230,255,${a})`;
      ctx.lineWidth = (1 - s.z) * 2.2 * devicePixelRatio;
      ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(x, y); ctx.stroke();
    }
    warp *= 0.975;
    if (!body.classList.contains('hx-calm')) requestAnimationFrame(drawSky);
  }
  requestAnimationFrame(drawSky);

  // ---- boot sequence (once per tab; click or any key skips it) ----
  if (!reduced && !sessionStorage.getItem('hx-booted')) {
    sessionStorage.setItem('hx-booted', '1');
    const boot = document.createElement('div');
    boot.className = 'hx-boot';
    boot.innerHTML = '<div class="hx-boot-inner"><div class="hx-boot-logo">PLOVANE<small>HYPERDRIVE · DEMO BUILD</small></div><div class="hx-boot-log"></div><div class="hx-boot-bar"><i></i></div><div class="hx-boot-skip">CLICK OR PRESS ANY KEY TO SKIP</div></div>';
    body.append(boot);
    const log = boot.querySelector('.hx-boot-log'), bar = boot.querySelector('.hx-boot-bar i');
    const lines = [
      ['› mounting whiteboard engine', 'ok'], ['› loading project nebula-pay · 20 blocks · 8 arrows', 'ok'],
      ['› verified library index · 1,284,113 functions', 'ok'], ['› agents online: claude, reviewer, test-writer', 'ok'],
      ['› backend: none (demo mode, everything runs in your browser)', 'warn'], ['› engaging hyperdrive', 'ok'],
    ];
    let i = 0, done = false;
    const finish = () => { if (done) return; done = true; warp = 1; boot.classList.add('hx-out'); setTimeout(() => boot.remove(), 1000); };
    const tick = () => {
      if (done) return;
      if (i >= lines.length) { setTimeout(finish, 350); return; }
      const [t, cls] = lines[i++];
      log.insertAdjacentHTML('beforeend', `${t} <span class="${cls}">[${cls === 'ok' ? ' OK ' : 'NOTE'}]</span>\n`);
      bar.style.width = `${(i / lines.length) * 100}%`;
      setTimeout(tick, 260 + Math.random() * 220);
    };
    setTimeout(tick, 500);
    boot.addEventListener('click', finish);
    addEventListener('keydown', finish, { once: true });
  } else { warp = reduced ? 0 : 0.6; }

  // ---- cursor glow and click sparks ----
  const glow = document.createElement('div'); glow.className = 'hx-cursor'; body.append(glow);
  const sparkCanvas = document.createElement('canvas'); sparkCanvas.className = 'hx-sparks'; body.append(sparkCanvas);
  const sc = sparkCanvas.getContext('2d'); let sparks = [], sparking = false;
  const sizeSparks = () => { sparkCanvas.width = innerWidth; sparkCanvas.height = innerHeight; };
  sizeSparks(); addEventListener('resize', sizeSparks);
  addEventListener('pointermove', e => {
    glow.style.transform = `translate(${e.clientX}px, ${e.clientY}px)`;
    mx = e.clientX / innerWidth - 0.5; my = e.clientY / innerHeight - 0.5;
  }, { passive: true });
  addEventListener('pointerdown', e => {
    if (reduced || body.classList.contains('hx-calm')) return;
    const hues = [186, 312, 260, 88];
    for (let n = 0; n < 22; n++) {
      const a = Math.random() * Math.PI * 2, v = 2 + Math.random() * 4;
      sparks.push({ x: e.clientX, y: e.clientY, vx: Math.cos(a) * v, vy: Math.sin(a) * v, life: 1, h: hues[n % 4] });
    }
    if (!sparking) { sparking = true; requestAnimationFrame(drawSparks); }
  }, { passive: true });
  function drawSparks() {
    sc.clearRect(0, 0, sparkCanvas.width, sparkCanvas.height);
    sparks = sparks.filter(s => (s.life -= 0.03) > 0);
    for (const s of sparks) {
      s.x += s.vx; s.y += s.vy; s.vx *= 0.94; s.vy = s.vy * 0.94 + 0.08;
      sc.fillStyle = `hsla(${s.h},100%,65%,${s.life})`; sc.shadowColor = sc.fillStyle; sc.shadowBlur = 12;
      sc.beginPath(); sc.arc(s.x, s.y, 2.4 * s.life + 0.6, 0, Math.PI * 2); sc.fill();
    }
    if (sparks.length) requestAnimationFrame(drawSparks); else { sparking = false; sc.clearRect(0, 0, sparkCanvas.width, sparkCanvas.height); }
  }

  // ---- 3D tilt and spotlight on board cards ----
  document.addEventListener('pointermove', e => {
    const card = e.target.closest && e.target.closest('.nest-card');
    document.querySelectorAll('.nest-card.hx-tilt').forEach(c => { if (c !== card) { c.classList.remove('hx-tilt'); c.style.removeProperty('--hx-rx'); c.style.removeProperty('--hx-ry'); } });
    if (!card || reduced) return;
    const r = card.getBoundingClientRect(), px = (e.clientX - r.left) / r.width, py = (e.clientY - r.top) / r.height;
    card.classList.add('hx-tilt');
    card.style.setProperty('--hx-rx', `${(0.5 - py) * 10}deg`);
    card.style.setProperty('--hx-ry', `${(px - 0.5) * 12}deg`);
    card.style.setProperty('--hx-mx', `${px * 100}%`);
    card.style.setProperty('--hx-my', `${py * 100}%`);
  }, { passive: true });

  // ---- after every board redraw: packets on arrows, staggered sheen, glitchy title ----
  const NS = 'http://www.w3.org/2000/svg';
  function decorate() {
    const svg = document.getElementById('connections');
    if (svg && !svg.querySelector('.hx-packet')) {
      svg.querySelectorAll('path[d]').forEach((p, n) => {
        if (p.closest('marker,defs')) return;
        for (let k = 0; k < 2; k++) {
          const dot = document.createElementNS(NS, 'circle');
          dot.setAttribute('r', '3.2'); dot.setAttribute('class', 'hx-packet');
          const move = document.createElementNS(NS, 'animateMotion');
          move.setAttribute('dur', `${1.8 + (n % 4) * 0.4}s`); move.setAttribute('repeatCount', 'indefinite');
          move.setAttribute('begin', `${-k * 0.9 - n * 0.3}s`); move.setAttribute('path', p.getAttribute('d'));
          dot.append(move); svg.append(dot);
        }
      });
    }
    document.querySelectorAll('.nest-card').forEach((c, n) => c.style.setProperty('--hx-delay', `${(n * 0.83) % 7}s`));
  }
  new MutationObserver(() => { clearTimeout(decorate.t); decorate.t = setTimeout(decorate, 60); })
    .observe(document.getElementById('canvas-world') || body, { childList: true, subtree: true });
  setInterval(() => {
    const title = document.querySelector('.nest-frame > header b');
    if (!title || body.classList.contains('hx-calm')) return;
    title.classList.add('hx-glitching'); setTimeout(() => title.classList.remove('hx-glitching'), 400);
  }, 5200);

  // ---- rotating example prompts in the prompt box ----
  const input = document.getElementById('prompt-input');
  const ideas = ['Add a rate limiter to the Payments API…', 'Add a Redis cache for the ledger…', 'Create a fraud-check service…', 'Add a webhook service for Stripe…', 'Type / to see all 142 commands…'];
  let idea = 0;
  setInterval(() => { if (input && !input.value && document.activeElement !== input) input.placeholder = ideas[idea++ % ideas.length]; }, 3200);

  // ---- HUD: demo badge, fake telemetry sparkline, hyper and calm toggles ----
  const hud = document.createElement('div');
  hud.className = 'hx-hud';
  hud.innerHTML = '<span class="hx-dot"></span><span><b>DEMO</b> · NO BACKEND</span><span class="hx-sep">|</span><canvas width="180" height="44"></canvas><span class="hx-rps">0 req/s</span><button data-hx="hyper" title="Hyper mode (or the Konami code)">⚡ HYPER</button><button data-hx="calm" title="Turn the motion off">◐ CALM</button>';
  body.append(hud);
  const spark = hud.querySelector('canvas').getContext('2d'), rps = hud.querySelector('.hx-rps');
  const series = Array.from({ length: 40 }, () => 40 + Math.random() * 20);
  setInterval(() => {
    series.push(Math.max(8, Math.min(98, series[series.length - 1] + (Math.random() - 0.48) * 18))); series.shift();
    spark.clearRect(0, 0, 180, 44);
    const g = spark.createLinearGradient(0, 0, 180, 0); g.addColorStop(0, '#00eaff'); g.addColorStop(1, '#ff2bd6');
    spark.strokeStyle = g; spark.lineWidth = 2.5; spark.shadowColor = '#00eaff'; spark.shadowBlur = 6; spark.beginPath();
    series.forEach((v, n) => { const x = (n / (series.length - 1)) * 180, y = 44 - (v / 100) * 40; n ? spark.lineTo(x, y) : spark.moveTo(x, y); });
    spark.stroke();
    rps.textContent = `${Math.round(series[series.length - 1] * 3.7)} req/s`;
  }, 450);
  hud.addEventListener('click', e => {
    const which = e.target.dataset.hx;
    if (which === 'hyper') { body.classList.toggle('hx-hyper'); warp = 1; }
    if (which === 'calm') {
      const calm = body.classList.toggle('hx-calm');
      localStorage.setItem('hx-calm', calm ? '1' : '0');
      if (!calm) requestAnimationFrame(drawSky);
    }
  });
  const konami = ['ArrowUp', 'ArrowUp', 'ArrowDown', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'ArrowLeft', 'ArrowRight', 'b', 'a'];
  let pos = 0;
  addEventListener('keydown', e => {
    pos = e.key === konami[pos] ? pos + 1 : (e.key === konami[0] ? 1 : 0);
    if (pos === konami.length) { pos = 0; body.classList.toggle('hx-hyper'); warp = 1; }
  });
})();
