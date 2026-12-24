/*
Input: The sign-in page's fields and the whiteboard server's answers ({ok, data, error})
Output: window.PlovaneAuthForm (and module.exports for node tests): pure helpers with no DOM
Processing: Which step the page is on (signin, register, verify, otp, forgot, forgot-sent, reset, reset-done),
  the words each step shows, checks a form before it is sent, where an error belongs (which field, which
  link to offer), which step an answer leads to, and a single-flight guard so a form is sent once at a time.
  auth.js wires these to the page.
Changed by: Claude Opus 5.5
Date: 2026-12-22
*/
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.PlovaneAuthForm = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  const MIN_PASSWORD = 8;
  const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

  // Input: step (string), email (string)  Output: {title, subtitle, submit, busy}  Processing: The words one step shows.
  function copy(step, email) {
    const to = email ? ` to ${email}` : '';
    return {
      signin: { title: 'Sign in to Plovane', subtitle: 'Use your Plovane account to open your whiteboards.', submit: 'Sign in', busy: 'Signing in…' },
      register: { title: 'Create your account', subtitle: 'Pick an email and a password. We’ll email you a code to confirm it.', submit: 'Create account', busy: 'Creating account…' },
      verify: { title: 'Confirm your email', subtitle: `We sent a 6-digit code${to}. Enter it to finish.`, submit: 'Confirm and continue', busy: 'Checking…' },
      otp: { title: 'Check your email', subtitle: `We sent a 6-digit sign-in code${to}.`, submit: 'Sign in', busy: 'Checking…' },
      forgot: { title: 'Reset your password', subtitle: 'Enter your account email and we’ll send you a link to choose a new password.', submit: 'Send reset link', busy: 'Sending…' },
      'forgot-sent': { title: 'Check your email', subtitle: `If an account exists for ${email || 'that address'}, a reset link is on its way. It works once, for 15 minutes.`, submit: '', busy: '' },
      reset: { title: 'Choose a new password', subtitle: 'You’ll use it to sign in to Plovane from now on.', submit: 'Set new password', busy: 'Saving…' },
      'reset-done': { title: 'Password changed', subtitle: 'Sign in with your new password.', submit: '', busy: '' },
    }[step] || { title: 'Plovane', subtitle: '', submit: 'Continue', busy: 'Working…' };
  }

  // Input: value (string)  Output: string  Processing: The digits of a typed or pasted code ("123 456" -> "123456"), at most 6.
  function digits(value) {
    return String(value || '').replace(/\D/g, '').slice(0, 6);
  }

  // Input: step (string), fields ({email, password, confirm, code})  Output: {field, message} | null
  // Processing: What is wrong with a form before it is sent, pointing at the field to fix.
  function validate(step, fields) {
    const f = fields || {};
    const email = String(f.email || '').trim();
    const password = String(f.password || '');
    if (step === 'signin' || step === 'register' || step === 'forgot') {
      if (!email) return { field: 'email', message: 'Enter your email address.' };
      if (!EMAIL.test(email)) return { field: 'email', message: 'That doesn’t look like an email address.' };
    }
    if (step === 'signin' && !password) return { field: 'password', message: 'Enter your password.' };
    if (step === 'register' || step === 'reset') {
      if (!password) return { field: 'password', message: 'Choose a password.' };
      if (password.length < MIN_PASSWORD) return { field: 'password', message: `Use at least ${MIN_PASSWORD} characters (${MIN_PASSWORD - password.length} more).` };
    }
    if (step === 'reset' && password !== String(f.confirm || '')) return { field: 'confirm', message: 'The two passwords don’t match.' };
    if ((step === 'verify' || step === 'otp') && digits(f.code).length !== 6) return { field: 'code', message: 'Enter the 6-digit code from the email.' };
    return null;
  }

  // Input: error ({code, message} | null), step (string)  Output: {field, message, action}
  // Processing: Where an error from the server is shown (a field, or the whole form when field is null) and which link helps.
  function placeError(error, step) {
    const code = (error && error.code) || 'SERVICE_ERROR';
    const message = (error && error.message) || 'Something went wrong. Try again.';
    const at = {
      WRONG_PASSWORD: { field: 'password', action: 'forgot' },
      ACCOUNT_NOT_FOUND: { field: 'email', action: 'register' },
      EMAIL_TAKEN: { field: 'email', action: 'signin' },
      WEAK_PASSWORD: { field: 'password', action: null },
      INVALID_INPUT: { field: step === 'reset' ? 'password' : 'email', action: null },
      CODE_INVALID: { field: 'code', action: 'resend' },
      CODE_EXPIRED: { field: 'code', action: step === 'otp' ? 'restart' : 'resend' },
      LINK_EXPIRED: { field: null, action: 'forgot' },
    }[code] || { field: null, action: null };
    return { field: at.field, message, action: at.action, code };
  }

  // Input: step (string), data (object)  Output: {step, email, notice} | {done: true}
  // Processing: The step a successful answer leads to; done means signed in (open the board).
  function nextStep(step, data) {
    const d = data || {};
    if (d.signed_in) return { done: true };
    if (d.next === 'otp') return { step: 'otp', email: d.email, notice: step === 'verify' ? 'Email confirmed. We sent one more code to finish signing in.' : '' };
    if (d.next === 'verify') return { step: 'verify', email: d.email, notice: d.reason === 'unverified' ? 'Your email isn’t confirmed yet. We sent you a new code.' : '' };
    if (d.next === 'signin') return { step: 'signin', email: d.email, notice: 'Email confirmed. Sign in to continue.' };
    if (step === 'forgot' && d.sent) return { step: 'forgot-sent' };
    if (step === 'reset' && d.reset) return { step: 'reset-done' };
    return { step };
  }

  // Input: step (string)  Output: string  Processing: The sign-in route a step's form posts to.
  function routeFor(step) {
    return { signin: 'login', register: 'register', verify: 'verify-email', otp: 'verify-otp', forgot: 'forgot-password', reset: 'reset-password' }[step] || '';
  }

  // Input: step (string), state ({email, password, confirm, code, token})  Output: object
  // Processing: The JSON a step's form sends (the password goes with the code so confirming also signs in).
  function payloadFor(step, s) {
    const email = String(s.email || '').trim();
    if (step === 'signin' || step === 'register') return { email, password: s.password };
    if (step === 'verify') return { email, code: digits(s.code), password: s.password || '' };
    if (step === 'otp') return { code: digits(s.code) };
    if (step === 'forgot') return { email };
    if (step === 'reset') return { token: s.token, password: s.password };
    return {};
  }

  // Input: pathname (string), search (string)  Output: string | null  Processing: The token of a /reset-password/<token> (or ?token=) link.
  function resetToken(pathname, search) {
    const query = new URLSearchParams(search || '').get('token');
    if (query) return query;
    const match = String(pathname || '').match(/\/reset-password\/([^/?#]+)\/?$/);
    return match ? decodeURIComponent(match[1]) : null;
  }

  // Input: task (async function)  Output: function returning Promise<{skipped, value}> with .pending()
  // Processing: Single-flight: a call made while an earlier one is still running is ignored ({skipped: true}),
  //   so the auto-submit on the 6th digit plus Enter or a click sends the code once; the next call runs after it settles.
  function singleFlight(task) {
    let pending = false;
    const run = async function (...args) {
      if (pending) return { skipped: true, value: undefined };
      pending = true;
      try { return { skipped: false, value: await task.apply(this, args) }; } finally { pending = false; }
    };
    run.pending = () => pending;
    return run;
  }

  return { MIN_PASSWORD, copy, digits, validate, placeError, nextStep, routeFor, payloadFor, resetToken, singleFlight };
});
