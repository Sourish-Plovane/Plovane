/*
Input: The visitor's age answer and consent on book-demo.html, and the link in booking-config.js
Output: The scheduler embedded on the page, or a message saying why it is not shown
Processing: Checks age (13 or older) and agreement to the Terms and Privacy notice before
  anything else loads; only then embeds the booking link, so the scheduler never sees a
  visitor who has not passed. With no link set, says booking opens soon and points to email.
Changed by: Claude Code
Date: 2026-12-20
*/

const BOOKING = window.PLOVANE_BOOKING || {};
const check = document.getElementById('demo-check');
const status = document.getElementById('demo-status');
const scheduler = document.getElementById('scheduler');

// Only a full https:// link is embedded; anything else counts as not set.
const bookingUrl = () => {
  try {
    const url = new URL(String(BOOKING.url || '').trim());
    return url.protocol === 'https:' ? url.href : '';
  } catch {
    return '';
  }
};

const say = (text) => { status.textContent = text; };

check.addEventListener('change', () => {
  check.querySelectorAll('.invalid').forEach((el) => el.classList.remove('invalid'));
});

check.addEventListener('submit', (event) => {
  event.preventDefault();
  const age = check.elements.age.value;
  const consent = check.elements.consent;

  if (age === 'under13') {
    say('You must be 13 or older to book a demo.');
    return;
  }
  if (age !== '13plus' || !consent.checked) {
    const missing = age !== '13plus' ? check.querySelector('.choices') : consent.closest('.consent');
    missing.classList.add('invalid');
    say('Confirm you are 13 or older and agree to the Terms before continuing.');
    (age !== '13plus' ? check.elements.age[0] : consent).focus();
    return;
  }

  check.hidden = true;
  scheduler.hidden = false;
  const url = bookingUrl();
  if (!url) {
    document.getElementById('scheduler-closed').hidden = false;
    status.classList.add('sr-only'); // the panel already says this on screen; screen readers still hear it
    say('Demo booking is not open yet. Email info@plovane.com to arrange one.');
    scheduler.focus();
    return;
  }

  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const frame = document.createElement('iframe');
  frame.src = url;
  frame.title = 'Choose a time for your Plovane demo';
  frame.className = 'scheduler-frame';
  frame.addEventListener('load', () => say(`Available times are shown in your time zone${zone ? ` (${zone})` : ''}.`), { once: true });
  document.getElementById('scheduler-open').hidden = false;
  document.getElementById('scheduler-slot').append(frame);
  say('Loading available times…');
  scheduler.focus();
});
