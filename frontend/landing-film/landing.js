/*
Input: Scrolling, menu and play clicks, and the beta application form
Output: Revealed sections, the film player, and a sent application
Processing: Fades sections in, opens the film, checks the form, then inserts it as a row
  in the Supabase table beta_applications using the public key in supabase-config.js
  (the same table as frontend/landing). With no key set, it says applications cannot be
  sent and points to email; nothing is kept in the browser.
Changed by: Claude Code
Date: 2026-12-20
*/

document.documentElement.classList.add('js');

// Nav: hairline once scrolled, mobile menu
const nav = document.getElementById('nav');
const onScroll = () => nav.classList.toggle('scrolled', window.scrollY > 8);
onScroll();
window.addEventListener('scroll', onScroll, { passive: true });

const toggle = document.querySelector('.nav-toggle');
const links = document.getElementById('nav-links');
const setMenu = (open) => {
  toggle.setAttribute('aria-expanded', String(open));
  toggle.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
  links.classList.toggle('open', open);
};
toggle.addEventListener('click', () => setMenu(toggle.getAttribute('aria-expanded') !== 'true'));
links.addEventListener('click', (e) => { if (e.target.closest('a')) setMenu(false); });

// Reveal on scroll
const io = new IntersectionObserver((entries) => {
  entries.forEach((en) => {
    if (en.isIntersecting) { en.target.classList.add('in'); io.unobserve(en.target); }
  });
}, { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });
document.querySelectorAll('.reveal').forEach((el) => io.observe(el));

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
