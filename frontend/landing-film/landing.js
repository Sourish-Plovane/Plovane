/*
Input: Scrolling, resizing, menu, carousel and play clicks, and the beta application form
Output: The drawn wire, the current section in the nav, the benefits carousel, growing pictures,
  the film player, and a sent application
Processing: Settles the hero's dot wave into a live map, plays the whiteboard reels, types the template
  command, tilts the product shot level, draws the wire down the page as you scroll and turns each section's node on once passed,
  underlines the section you are reading in the nav, grows the product shot and film into place,
  moves the benefits carousel a card at a time, opens the film, checks the form, then inserts it as a row
  in the Supabase table beta_applications using the public key in supabase-config.js
  (the same table as frontend/landing). With no key set, it says applications cannot be
  sent and points to email; nothing is kept in the browser.
Changed by: Claude Code
Date: 2026-12-21
*/

document.documentElement.classList.add('js');

// Nav: mobile menu
const toggle = document.querySelector('.nav-toggle');
const links = document.getElementById('nav-links');
const setMenu = (open) => {
  toggle.setAttribute('aria-expanded', String(open));
  toggle.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
  links.classList.toggle('open', open);
};
toggle.addEventListener('click', () => setMenu(toggle.getAttribute('aria-expanded') !== 'true'));
links.addEventListener('click', (e) => { if (e.target.closest('a')) setMenu(false); });
// Nav: the glass sheen follows the pointer on devices that hover
const pill = document.querySelector('.nav-inner');
if (pill && window.matchMedia('(hover: hover)').matches) {
  pill.addEventListener('pointermove', (e) => {
    const r = pill.getBoundingClientRect();
    pill.style.setProperty('--mx', `${e.clientX - r.left}px`); pill.style.setProperty('--my', `${e.clientY - r.top}px`);
  }, { passive: true });
  pill.addEventListener('pointerleave', () => { pill.style.removeProperty('--mx'); pill.style.removeProperty('--my'); });
}

const clamp01 = (n) => Math.min(1, Math.max(0, n));

// The wire: how far you have scrolled (0 at the top, 1 at the bottom) is how far down the whole wire
// is filled, so it is empty at the top of the page and full at the bottom. Each section's share of
// the fill is its --p, and its node turns on once the fill passes it.
const lanes = [...document.querySelectorAll('[data-wire]')];
const wires = lanes.map((lane) => lane.querySelector('.wire'));
const nodes = lanes.map((lane) => lane.querySelector('.node'));
const navLinks = [...links.querySelectorAll('a')];
const navTargets = navLinks.map((a) => document.querySelector(a.getAttribute('href')));
const growers = [...document.querySelectorAll('[data-grow]')];
const still = window.matchMedia('(prefers-reduced-motion: reduce)');
let ticking = false;
const drawWire = () => {
  ticking = false;
  const vh = window.innerHeight;
  const room = document.documentElement.scrollHeight - vh;
  const done = room > 0 ? clamp01(window.scrollY / room) : 1;
  const first = wires[0].getBoundingClientRect().top;
  const last = wires[wires.length - 1].getBoundingClientRect().bottom;
  const fill = first + done * (last - first);       // where the fill ends, in screen pixels
  lanes.forEach((lane, i) => {
    const w = wires[i].getBoundingClientRect();
    const n = nodes[i].getBoundingClientRect();
    lane.style.setProperty('--p', (w.height ? clamp01((fill - w.top) / w.height) : 0).toFixed(4));
    lane.classList.toggle('on', done > 0 && fill >= n.top + n.height / 2);
  });
  // Nav: underline the last section whose top has passed 40% of the screen, until the beta form
  let current = -1;
  navTargets.forEach((el, i) => { if (el && el.getBoundingClientRect().top < vh * 0.4) current = i; });
  const beta = document.getElementById('beta');
  if (beta && beta.getBoundingClientRect().top < vh * 0.4) current = -1;
  navLinks.forEach((a, i) => {
    a.classList.toggle('on', i === current);
    if (i === current) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current');
  });
  // Pictures grow from 88% to full size as their top rises from the bottom of the screen to 30% down
  growers.forEach((el) => {
    if (still.matches) { el.style.removeProperty('--g'); return; }
    const top = el.parentElement.getBoundingClientRect().top + el.offsetTop;
    el.style.setProperty('--g', (0.88 + 0.12 * clamp01((vh - top) / (vh * 0.7))).toFixed(4));
  });
};
const requestWire = () => { if (!ticking) { ticking = true; requestAnimationFrame(drawWire); } };
window.addEventListener('scroll', requestWire, { passive: true });
window.addEventListener('resize', requestWire);
// Pictures that load late change the page's height without a scroll, so redraw when the page resizes
if ('ResizeObserver' in window) new ResizeObserver(requestWire).observe(document.body);

// Benefits carousel: the arrows move one card; each arrow turns off at its end
const rail = document.getElementById('rail');
const railBtns = [...document.querySelectorAll('.rail-btn')];
const railEnds = () => {
  const max = rail.scrollWidth - rail.clientWidth - 2;
  railBtns.forEach((b) => { b.disabled = b.dataset.dir === '-1' ? rail.scrollLeft <= 2 : rail.scrollLeft >= max; });
};
railBtns.forEach((b) => b.addEventListener('click', () => {
  const card = rail.querySelector('.card');
  const step = card.getBoundingClientRect().width + parseFloat(getComputedStyle(rail).columnGap || 20);
  rail.scrollBy({ left: Number(b.dataset.dir) * step, behavior: still.matches ? 'auto' : 'smooth' });
}));
rail.addEventListener('scroll', railEnds, { passive: true });
window.addEventListener('resize', railEnds);
railEnds();

// Fonts change the page's height, so redraw the wire once they have loaded
if (document.fonts) document.fonts.ready.then(drawWire);
drawWire();

// Film modal
const modal = document.getElementById('modal');
const modalVideo = document.getElementById('modal-video');
let lastFocus = null;
const openFilm = () => {
  lastFocus = document.activeElement;
  modal.hidden = false;
  document.body.style.overflow = 'hidden';
  modal.querySelector('.modal-close').focus();
  modalVideo.play().catch(() => {});
};
const closeFilm = () => {
  modalVideo.pause();
  modal.hidden = true;
  document.body.style.overflow = '';
  if (lastFocus) lastFocus.focus();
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

// Hero: a violet dot wave settles into a live map of services and the paths between them,
// and the map's nodes light as the headline comes in
(() => {
  const hero = document.querySelector('.hero');
  const canvas = hero && hero.querySelector('.hero-map');
  if (!canvas || !canvas.getContext) { if (hero) hero.classList.add('lit'); return; }
  const ctx = canvas.getContext('2d');
  const MAP = [
    ['web app', 0.58, 0.14], ['auth', 0.82, 0.14], ['payments API', 0.86, 0.40], ['Stripe', 0.93, 0.60],
    ['refunds worker', 0.86, 0.72], ['ledger DB', 0.70, 0.94], ['checkout', 0.30, 0.94], ['tests', 0.94, 0.92],
  ];
  const LINKS = [[0, 1], [0, 2], [2, 3], [2, 4], [4, 5], [2, 5], [6, 0], [5, 7], [1, 3]];
  const headline = hero.querySelector('.headline');
  let w = 0, h = 0, dpr = 1, nodes = [], dots = [], paths = [], start = 0, raf = 0, seen = true, lit = false, quiet = null, blocks = [];
  const ease = (t) => 1 - Math.pow(1 - t, 3);
  const place = () => {
    const narrow = w < 760;
    nodes = MAP.map(([name, x, y]) => narrow
      ? { name, x: (0.16 + ((x - 0.3) / 0.64) * 0.76) * w, y: (0.1 + y * 0.26) * h }
      : { name, x: x * w, y: y * h });
    // Each link is a circuit trace: across, then down, with one elbow
    // A node (and its label) that lands on the headline or the frosted panel moves to the open row above or below it
    nodes.forEach((n) => {
      const lw = n.name.length * 6.6 + 20;
      blocks.forEach((b) => {
        if (!(n.x + lw > b.x0 && n.x - 10 < b.x1 && n.y + 12 > b.y0 && n.y - 12 < b.y1)) return;
        const up = b.y0 - 22, down = b.y1 + 22;
        const near = n.y - b.y0 < b.y1 - n.y ? [up, down] : [down, up];
        const rows = [...near, near[0] + (near[0] === up ? -26 : 26), near[1] + (near[1] === up ? -26 : 26)];
        const free = rows.filter((y) => y > 16 && y < h - 16 && !nodes.some((m) => m !== n && Math.abs(m.y - y) < 24 && Math.abs(m.x - n.x) < lw + 12));
        n.y = (free[0] !== undefined ? free[0] : rows[0]);
      });
    });
    paths = LINKS.map(([a, b]) => [nodes[a], { x: nodes[b].x, y: nodes[a].y }, nodes[b]]);
    const count = Math.round(Math.min(narrow ? 260 : 720, (w * h) / 1800));
    dots = [];
    for (let i = 0; i < count; i += 1) {
      let tx, ty;
      if (i % 3 === 0) {               // a third of the dots gather into the nodes
        const n = nodes[i % nodes.length], a = Math.random() * Math.PI * 2, r = 4 + Math.random() * 16;
        tx = n.x + Math.cos(a) * r; ty = n.y + Math.sin(a) * r;
      } else {                         // the rest line up along the traces
        const [p, q, s] = paths[i % paths.length], t = Math.random();
        const lenA = Math.abs(q.x - p.x), lenB = Math.abs(s.y - q.y), d = t * (lenA + lenB);
        if (d < lenA) { tx = p.x + Math.sign(q.x - p.x) * d; ty = p.y; } else { tx = q.x; ty = q.y + Math.sign(s.y - q.y) * (d - lenA); }
      }
      const sx = Math.random() * w;
      dots.push({ sx, sy: h * 0.55 + Math.sin(sx / w * Math.PI * 3) * h * 0.12 + (Math.random() - 0.5) * h * 0.1,
        tx, ty, delay: Math.random() * 0.5, r: 0.7 + Math.random() * 1.1, shade: Math.random() });
    }
  };
  const size = () => {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    w = canvas.clientWidth; h = canvas.clientHeight;
    canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    // Dots behind the headline stay faint so the words read cleanly
    const c = canvas.getBoundingClientRect(), r = headline.getBoundingClientRect();
    quiet = { x0: r.left - c.left - 12, x1: r.right - c.left + 12, y0: r.top - c.top - 8, y1: r.bottom - c.top + 8 };
    const foot = hero.querySelector('.hero-foot'), f = foot ? foot.getBoundingClientRect() : null;
    // Nodes keep clear of the headline's lines of text (not its full-width box) and of the frosted panel
    const range = document.createRange(); range.selectNodeContents(headline);
    blocks = [...range.getClientRects()].filter((l) => l.width > 40)
      .map((l) => ({ x0: l.left - c.left - 12, x1: l.right - c.left + 12, y0: l.top - c.top - 8, y1: l.bottom - c.top + 8 }));
    if (f) blocks.push({ x0: f.left - c.left - 14, x1: f.right - c.left + 14, y0: f.top - c.top - 14, y1: f.bottom - c.top + 14 });
    place();
  };
  const draw = (time) => {
    const t = (time - start) / 2400;                 // the settle takes 2.4 seconds
    ctx.clearRect(0, 0, w, h);
    const settled = ease(Math.min(1, Math.max(0, t)));
    // Traces fade in under the dots as they settle
    ctx.lineWidth = 1;
    ctx.strokeStyle = `rgba(91, 76, 240, ${0.16 * settled})`;
    paths.forEach(([p, q, s]) => { ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(q.x, q.y); ctx.lineTo(s.x, s.y); ctx.stroke(); });
    dots.forEach((d) => {
      const k = ease(Math.min(1, Math.max(0, (t - d.delay) / (1 - d.delay * 0.6))));
      const drift = Math.sin(time / 1400 + d.sx) * 1.2 * k;
      const x = d.sx + (d.tx - d.sx) * k + drift, y = d.sy + (d.ty - d.sy) * k;
      ctx.globalAlpha = x > quiet.x0 && x < quiet.x1 && y > quiet.y0 && y < quiet.y1 ? 0.28 : 1;
      ctx.fillStyle = d.shade < 0.4 ? 'rgba(201, 194, 251, 0.9)' : d.shade < 0.8 ? 'rgba(91, 76, 240, 0.55)' : 'rgba(58, 47, 176, 0.7)';
      ctx.beginPath(); ctx.arc(x, y, d.r, 0, Math.PI * 2); ctx.fill();
    });
    ctx.globalAlpha = 1;
    // A call travels each trace once the map has settled
    if (t > 1) {
      paths.forEach(([p, q, s], i) => {
        const u = ((time / 3200) + i * 0.37) % 1, lenA = Math.abs(q.x - p.x), lenB = Math.abs(s.y - q.y), d = u * (lenA + lenB);
        const x = d < lenA ? p.x + Math.sign(q.x - p.x) * d : q.x, y = d < lenA ? p.y : q.y + Math.sign(s.y - q.y) * (d - lenA);
        ctx.fillStyle = 'rgba(91, 76, 240, 0.8)'; ctx.beginPath(); ctx.arc(x, y, 2, 0, Math.PI * 2); ctx.fill();
      });
    }
    // Nodes light as the headline comes in
    const glow = Math.min(1, Math.max(0, (t - 0.55) / 0.5));
    if (glow > 0 && !lit) { lit = true; hero.classList.add('lit'); }
    ctx.font = '500 12px -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", sans-serif';
    nodes.forEach((n, i) => {
      const g = Math.min(1, Math.max(0, glow * 1.6 - i * 0.07));
      if (!g) return;
      ctx.fillStyle = `rgba(255, 255, 255, ${g})`; ctx.strokeStyle = `rgba(91, 76, 240, ${0.85 * g})`; ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.arc(n.x, n.y, 6, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      ctx.fillStyle = `rgba(91, 76, 240, ${g})`; ctx.beginPath(); ctx.arc(n.x, n.y, 2.5, 0, Math.PI * 2); ctx.fill();
      if (w >= 760) { ctx.fillStyle = `rgba(110, 110, 115, ${g})`; const tw = ctx.measureText(n.name).width; ctx.fillText(n.name, n.x + 12 + tw > w - 8 ? n.x - 12 - tw : n.x + 12, n.y + 4); }
    });
  };
  const loop = (time) => { raf = 0; draw(time); if (seen && !document.hidden) raf = requestAnimationFrame(loop); };
  const play = () => { if (!raf && seen && !document.hidden) raf = requestAnimationFrame(loop); };
  size();
  if (still.matches) { start = -1e6; draw(0); hero.classList.add('lit'); window.addEventListener('resize', () => { size(); draw(0); }); return; }
  start = performance.now();
  play();
  setTimeout(() => hero.classList.add('lit'), 2600);   // the headline shows even if no frame was drawn
  let resizeTimer = 0;
  window.addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => { size(); play(); }, 150); });
  if ('IntersectionObserver' in window) new IntersectionObserver(([e]) => { seen = e.isIntersecting; play(); }).observe(hero);
  document.addEventListener('visibilitychange', play);
})();

// Product: the screenshot tilts back and levels out as it scrolls in
(() => {
  const shot = document.querySelector('.hero-product');
  if (!shot || still.matches) return;
  let queued = false;
  const tilt = () => {
    queued = false;
    const top = shot.getBoundingClientRect().top, vh = window.innerHeight;
    shot.style.setProperty('--t', clamp01((vh - top) / (vh * 0.75)).toFixed(4));
  };
  window.addEventListener('scroll', () => { if (!queued) { queued = true; requestAnimationFrame(tilt); } }, { passive: true });
  tilt();
})();

// Templates: the command types itself once when it scrolls in
(() => {
  const cmd = document.querySelector('.cmd-text');
  if (!cmd || still.matches || !('IntersectionObserver' in window)) return;
  const text = cmd.textContent;
  cmd.parentElement.setAttribute('aria-label', text);
  cmd.textContent = '';
  const io = new IntersectionObserver(([e]) => {
    if (!e.isIntersecting) return;
    io.disconnect();
    let i = 0;
    const type = () => { i += 1; cmd.textContent = text.slice(0, i); if (i < text.length) setTimeout(type, 38 + Math.random() * 40); };
    setTimeout(type, 300);
  }, { threshold: 0.8 });
  io.observe(cmd.parentElement);
})();

// Reels: whiteboard clips as crossfading frames with a cursor that moves and clicks between them
(() => {
  const CURSOR = '<svg viewBox="0 0 18 22" aria-hidden="true"><path d="M1.5 1.5v16.2l4.1-3.9 2.7 6.2 2.9-1.3-2.7-6h5.8z" fill="#1d1d1f" stroke="#ffffff" stroke-width="1.4" stroke-linejoin="round"/></svg><i></i>';
  document.querySelectorAll('.reel').forEach((reel) => {
    const list = (reel.dataset.frames || '').split(',').map((s) => s.trim()).filter(Boolean);
    if (list.length < 2 || still.matches) return;
    const poster = reel.querySelector('.reel-frame');
    const holds = (reel.dataset.hold || '').split(',').map(Number);
    const points = (reel.dataset.pointer || '').split(';').map((p) => (p.trim() === '-' || !p.trim() ? null : p.split(',').map(Number)));
    const clicks = (reel.dataset.click || '').split(',').map((c) => c.trim() === '1');
    const zooms = (reel.dataset.zoom || '').split(';').map((p) => (p.trim() === '-' || !p.trim() ? null : p.split(',').map(Number)));
    // Frames fill the reel with object-fit: cover from the top left, so map a frame point to reel pixels the same way
    const at = (p) => {
      const W = reel.clientWidth, H = reel.clientHeight;
      const iw = poster.naturalWidth || Number(poster.getAttribute('width')) || W, ih = poster.naturalHeight || Number(poster.getAttribute('height')) || H;
      const s = Math.max(W / iw, H / ih);
      return [p[0] * iw * s, p[1] * ih * s];
    };
    const frames = list.map((src, i) => {
      const img = i === 0 ? poster : document.createElement('img');
      if (i > 0) { img.className = 'reel-frame'; img.alt = ''; img.decoding = 'async'; img.dataset.src = src; reel.appendChild(img); }
      else if (poster.getAttribute('src') !== src) img.dataset.src = src;
      return img;
    });
    // Frames that already show the real pointer get no drawn cursor
    const cursor = document.createElement('span');
    cursor.className = 'reel-cursor'; cursor.setAttribute('aria-hidden', 'true'); cursor.innerHTML = CURSOR;
    if (points.some(Boolean)) reel.appendChild(cursor);
    let i = 0, timer = 0, visible = false, loaded = false, shown = false;
    const load = () => { if (loaded) return; loaded = true; frames.forEach((f) => { if (f.dataset.src) { f.src = f.dataset.src; delete f.dataset.src; } }); };
    const step = () => {
      timer = 0;
      if (!visible || document.hidden) return;
      // A zoom step: the last frame pushes in toward the point being zoomed on as the next one fades in over it
      const prev = (i + frames.length - 1) % frames.length, z = shown && zooms[prev] ? at(zooms[prev]) : null;
      const r = z ? Math.min(zooms[prev][2] || 1.2, 1.2) : 1;   // capped so the app's fixed bars don't visibly double
      const origin = z ? `${z[0]}px ${z[1]}px` : '';
      frames.forEach((f, k) => {
        if (k === i) {
          f.classList.add('show');
        } else {
          if (z && k === prev) {
            f.style.transformOrigin = origin; f.style.transform = `scale(${r})`;
            setTimeout(() => { f.style.transition = 'none'; f.style.transform = ''; void f.offsetWidth; f.style.transition = ''; }, 950);
          }
          f.classList.remove('show');
        }
      });
      shown = true;
      const p = points[i];
      if (p) { const [x, y] = at(p); cursor.style.transform = `translate(${x}px, ${y}px)`; }
      const hold = holds[i] || 1200;
      if (clicks[i]) setTimeout(() => { cursor.classList.remove('press'); void cursor.offsetWidth; cursor.classList.add('press'); }, Math.min(900, hold * 0.6));
      i = (i + 1) % frames.length;
      timer = setTimeout(step, hold);
    };
    const run = () => {
      const go = visible && !document.hidden;
      reel.classList.toggle('playing', go);
      if (go && !timer) step();
      if (!go && timer) { clearTimeout(timer); timer = 0; }
    };
    if ('IntersectionObserver' in window) {
      new IntersectionObserver(([e]) => { if (e.isIntersecting) load(); }, { rootMargin: '400px 0px' }).observe(reel);
      new IntersectionObserver(([e]) => { visible = e.isIntersecting; run(); }, { threshold: 0.35 }).observe(reel);
    } else { load(); visible = true; run(); }
    document.addEventListener('visibilitychange', run);
  });
})();
