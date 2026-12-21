/*
Input: Scrolling, resizing, menu, carousel and play clicks, and the beta application form
Output: The drawn wire, the current section in the nav, the benefits carousel, growing pictures,
  the film player, and a sent application
Processing: Draws the wire down the page as you scroll and turns each section's node on once passed,
  underlines the section you are reading in the nav, grows the product shot and film into place,
  moves the benefits carousel a card at a time, opens the film, checks the form, then inserts it as a row
  in the Supabase table beta_applications using the public key in supabase-config.js
  (the same table as frontend/landing). With no key set, it says applications cannot be
  sent and points to email; nothing is kept in the browser.
Changed by: Claude Code
Date: 2026-12-20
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
