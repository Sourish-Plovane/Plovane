/*
Input: auth.html's form, window.PlovaneAuthForm (auth-form.js), the whiteboard server's /api/v1/whiteboard/auth/* routes
Output: A working sign-in page: sign in, create account, email code, sign-in code, forgot and reset password
Processing: Shows the fields of the current step, checks them, posts JSON to the local server (which holds the
  account service's tokens and sets an httpOnly cookie), shows errors next to the field they concern, sends each
  form once at a time (single-flight: a duplicate submit while one is pending is ignored), disables the
  form while waiting, re-enables it on an error, and reloads into the board once signed in. The password is kept only in this page's memory
  between "Create account" and the code, so the code can sign in at once.
Changed by: Claude Opus 5.5
Date: 2026-12-22
*/
(function () {
  'use strict';
  const F = window.PlovaneAuthForm;
  const $ = selector => document.querySelector(selector);
  const form = $('#auth-form');
  const inputs = { email: $('#auth-email'), password: $('#auth-password'), confirm: $('#auth-confirm'), code: $('#auth-code') };
  const FIELDS_BY_STEP = {
    signin: ['email', 'password'], register: ['email', 'password'], verify: ['code'], otp: ['code'],
    forgot: ['email'], 'forgot-sent': [], reset: ['password', 'confirm'], 'reset-done': [],
  };
  const state = { step: 'signin', email: '', password: '', token: null, busy: false, done: false };

  // Input: route (string), payload (object)  Output: Promise<{ok, data, error}>  Processing: POST JSON to the local server; a network failure becomes an error envelope.
  async function api(route, payload) {
    try {
      const response = await fetch(`/api/v1/whiteboard/auth/${route}`, {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify(payload || {}),
      });
      const body = await response.json().catch(() => null);
      if (body && typeof body.ok === 'boolean') return body;
      return { ok: false, error: { code: 'SERVICE_ERROR', message: `The whiteboard server answered HTTP ${response.status}. Try again.` } };
    } catch (_) {
      return { ok: false, error: { code: 'SERVER_UNREACHABLE', message: 'Can’t reach the whiteboard server. Is it still running?' } };
    }
  }

  // Input: field (string | null), message (string)  Output: none  Processing: Show (or clear) an error under one field.
  function fieldError(field, message) {
    const input = inputs[field];
    const slot = $(`#auth-${field}-error`);
    if (!input || !slot) return;
    slot.textContent = message || '';
    if (message) input.setAttribute('aria-invalid', 'true');
    else input.removeAttribute('aria-invalid');
  }

  // Input: message (string), action (string | null)  Output: none  Processing: The form-level alert, with an optional helpful link.
  function alertBox(message, action) {
    $('#auth-alert').classList.remove('is-hint');
    $('#auth-alert').hidden = !message;
    $('#auth-alert-text').textContent = message || '';
    const button = $('#auth-alert-action');
    const label = { forgot: 'Reset password', register: 'Create account', signin: 'Sign in instead', resend: 'Send a new code', restart: 'Start again' }[action];
    button.hidden = !label;
    button.textContent = label || '';
    button.dataset.action = action || '';
  }

  // Input: none  Output: none  Processing: Clear every error on the page.
  function clearErrors() {
    Object.keys(inputs).forEach(name => fieldError(name, ''));
    alertBox('', null);
  }

  // Input: message (string)  Output: none  Processing: An information line above the form (code sent, email confirmed).
  function notice(message) {
    $('#auth-notice').hidden = !message;
    $('#auth-notice').textContent = message || '';
  }

  // Input: busy (boolean)  Output: none  Processing: Disable the form and say what is happening while a request runs.
  function setBusy(busy) {
    state.busy = busy;
    const words = F.copy(state.step, state.email);
    $('#auth-submit').disabled = busy;
    $('#auth-submit').classList.toggle('is-busy', busy);
    $('#auth-submit-text').textContent = busy ? words.busy : words.submit;
    form.setAttribute('aria-busy', busy ? 'true' : 'false');
    Object.values(inputs).forEach(input => { input.readOnly = busy; });
    document.querySelectorAll('.auth-link, .auth-toggle').forEach(button => { button.disabled = busy; });
  }

  // Input: step (string), options ({email, notice, keep})  Output: none  Processing: Switch the page to one step and focus its first field.
  function show(step, options) {
    const o = options || {};
    state.step = step;
    if (o.email !== undefined) state.email = o.email || '';
    const words = F.copy(step, state.email);
    $('#auth-title').textContent = words.title;
    $('#auth-subtitle').textContent = words.subtitle;
    document.title = `${words.title} — Plovane`;
    const fields = FIELDS_BY_STEP[step] || [];
    document.querySelectorAll('.auth-field').forEach(el => { el.hidden = !fields.includes(el.dataset.field); });
    form.hidden = fields.length === 0;
    $('#auth-after').hidden = fields.length !== 0;
    $('#auth-after-button').textContent = step === 'reset-done' ? 'Sign in' : 'Back to sign in';
    document.querySelectorAll('[data-show]').forEach(el => { el.hidden = !el.dataset.show.split(' ').includes(step); });
    $('#auth-forgot-link').hidden = step !== 'signin';
    $('#auth-password-label').textContent = step === 'reset' ? 'New password' : 'Password';
    inputs.password.autocomplete = step === 'signin' ? 'current-password' : 'new-password';
    $('#auth-password-hint').textContent = step === 'signin' ? '' : `At least ${F.MIN_PASSWORD} characters.`;
    $('#auth-submit-text').textContent = words.submit;
    if (step === 'signin' || step === 'register' || step === 'forgot') inputs.email.value = state.email || inputs.email.value;
    if (step === 'verify' || step === 'otp') inputs.code.value = '';
    if (step === 'reset') { inputs.password.value = ''; inputs.confirm.value = ''; }
    clearErrors();
    notice(o.notice || '');
    const first = fields.map(name => inputs[name]).find(input => !input.value) || inputs[fields[0]];
    (first || $('#auth-after-button')).focus();
  }

  // Input: none  Output: none  Processing: Signed in: say so and load the board (the server now sends it instead of this page).
  function openBoard() {
    $('#auth-title').textContent = 'Signed in';
    $('#auth-subtitle').textContent = 'Opening your whiteboard…';
    form.hidden = true;
    document.querySelectorAll('[data-show]').forEach(el => { el.hidden = true; });
    const target = location.pathname.startsWith('/reset-password') ? '/whiteboard' : location.pathname + location.search;
    location.replace(target);
  }

  // Input: event (SubmitEvent)  Output: none  Processing: Stop the browser's own submit and send the form once (single-flight).
  function submit(event) {
    event.preventDefault();
    if (state.busy || state.done) return;
    sendOnce();
  }

  // Input: none  Output: Promise<void>  Processing: Check the step's fields, send them, then follow the answer or show its error.
  //   Runs inside F.singleFlight: a second submit (auto-submit on the 6th digit plus Enter or a click) while one is
  //   pending is ignored; the form stays disabled until the answer, is re-enabled on an error, and stays disabled once signed in.
  async function send() {
    const step = state.step;
    const fields = { email: inputs.email.value, password: inputs.password.value, confirm: inputs.confirm.value, code: inputs.code.value };
    clearErrors();
    const problem = F.validate(step, fields);
    if (problem) { fieldError(problem.field, problem.message); inputs[problem.field].focus(); return; }
    if (step === 'signin' || step === 'register' || step === 'forgot') state.email = fields.email.trim();
    if (step === 'signin' || step === 'register') state.password = fields.password;
    setBusy(true);
    const reply = await api(F.routeFor(step), F.payloadFor(step, { ...state, ...fields, email: state.email || fields.email, password: step === 'reset' ? fields.password : state.password, token: state.token }));
    const next = reply.ok ? F.nextStep(step, reply.data) : null;
    if (next && next.done) { state.done = true; state.password = ''; openBoard(); return; } // stays disabled while the board loads
    setBusy(false);
    if (!reply.ok) {
      const placed = F.placeError(reply.error, step);
      if (placed.field && inputs[placed.field] && !inputs[placed.field].closest('.auth-field').hidden) {
        fieldError(placed.field, placed.message);
        inputs[placed.field].focus();
        if (inputs[placed.field].select) inputs[placed.field].select();
        const shownAlready = placed.action === 'resend' || (placed.action === 'forgot' && step === 'signin'); // the link is on the page
        if (placed.action && !shownAlready) { alertBox(actionLead(placed.action), placed.action); $('#auth-alert').classList.add('is-hint'); }
      } else {
        alertBox(placed.message, placed.action);
      }
      return;
    }
    show(next.step, { email: next.email !== undefined ? next.email : state.email, notice: next.notice });
  }

  const sendOnce = F.singleFlight(send);

  // Input: action (string)  Output: string  Processing: The short lead-in shown beside a helpful link under a field error.
  function actionLead(action) {
    return { forgot: 'Forgot it?', register: 'New here?', signin: 'Have an account?', resend: 'Code not working?', restart: 'Took too long?' }[action] || '';
  }

  // Input: action (string)  Output: Promise<void>  Processing: Follow a helpful link (reset, create account, new code, start again).
  async function act(action) {
    if (action === 'resend') return resend();
    if (action === 'restart') return show('signin', { email: state.email });
    if (action === 'forgot' || action === 'register' || action === 'signin') return show(action, { email: state.email || inputs.email.value.trim() });
  }

  // Input: none  Output: Promise<void>  Processing: Ask for a new code for the step on screen.
  async function resend() {
    if (state.busy) return;
    clearErrors();
    setBusy(true);
    const reply = await api('resend', { step: state.step, email: state.email });
    setBusy(false);
    if (!reply.ok) {
      const placed = F.placeError(reply.error, state.step);
      if (placed.code === 'CODE_EXPIRED' && state.step === 'otp') { show('signin', { email: state.email, notice: 'That sign-in took too long. Enter your password again.' }); return; }
      alertBox(placed.message, null);
      return;
    }
    inputs.code.value = '';
    notice(`We sent a new code to ${state.email}.`);
    inputs.code.focus();
  }

  form.addEventListener('submit', submit);
  document.addEventListener('click', event => {
    const go = event.target.closest('[data-go]');
    if (go && !go.disabled) {
      event.preventDefault();
      if (go.dataset.go === 'signin' && state.step === 'reset-done') state.password = '';
      if (location.pathname.startsWith('/reset-password') && go.dataset.go === 'signin') { history.replaceState(null, '', '/whiteboard'); }
      show(go.dataset.go, { email: state.email || inputs.email.value.trim() });
      return;
    }
    const toggle = event.target.closest('.auth-toggle');
    if (toggle) {
      const input = document.getElementById(toggle.dataset.for);
      const reveal = input.type === 'password';
      input.type = reveal ? 'text' : 'password';
      toggle.textContent = reveal ? 'Hide' : 'Show';
      toggle.setAttribute('aria-label', reveal ? 'Hide password' : 'Show password');
      input.focus();
      return;
    }
    if (event.target.id === 'auth-alert-action') act(event.target.dataset.action);
    if (event.target.id === 'auth-resend') resend();
  });
  // Codes: digits only; pasting "123 456" works; the form sends itself once all six are in.
  inputs.code.addEventListener('input', () => {
    const clean = F.digits(inputs.code.value);
    if (inputs.code.value !== clean) inputs.code.value = clean;
    if (clean.length < 6) fieldError('code', '');
    if (clean.length === 6 && !state.busy && !state.done && !sendOnce.pending()) form.requestSubmit();
  });
  Object.entries(inputs).forEach(([name, input]) => input.addEventListener('input', () => {
    if (name !== 'code' && input.getAttribute('aria-invalid')) fieldError(name, '');
  }));

  state.token = F.resetToken(location.pathname, location.search);
  if (location.pathname.startsWith('/reset-password')) {
    if (state.token) show('reset');
    else { show('forgot', { notice: 'That reset link is incomplete. Ask for a new one.' }); }
  } else {
    show('signin');
  }
})();
