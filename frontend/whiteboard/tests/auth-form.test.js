/*
Input: auth-form.js loaded through module.exports
Output: exit code 0 and "auth-form.js ok" when every check passes (node:assert throws otherwise)
Processing: The sign-in page's state logic: checks before sending (email, 8-character passwords, matching reset
  passwords, 6-digit codes), code digits from pasted text, where each server error is shown and which link it
  offers, which step each answer leads to (register -> code -> board, login -> sign-in code -> board, unverified,
  forgot -> sent, reset -> done), the JSON each step sends, the token of a reset link, and the single-flight
  guard that sends a code once when auto-submit and Enter/click race.
Run: node frontend/whiteboard/tests/auth-form.test.js
Changed by: Claude Opus 5.5
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const F = require('../auth-form.js');

// Checks before sending.
assert.deepEqual(F.validate('signin', { email: '', password: 'x' }), { field: 'email', message: 'Enter your email address.' });
assert.equal(F.validate('signin', { email: 'not-an-email', password: 'x' }).field, 'email');
assert.equal(F.validate('signin', { email: 'a@b.co', password: '' }).field, 'password');
assert.equal(F.validate('signin', { email: ' a@b.co ', password: 'short' }), null, 'sign-in does not judge length');
assert.match(F.validate('register', { email: 'a@b.co', password: 'short' }).message, /at least 8 characters \(3 more\)/);
assert.equal(F.validate('register', { email: 'a@b.co', password: '12345678' }), null);
assert.equal(F.validate('reset', { password: '12345678', confirm: '1234567' }).field, 'confirm');
assert.equal(F.validate('reset', { password: '12345678', confirm: '12345678' }), null);
assert.equal(F.validate('verify', { code: '12345' }).field, 'code');
assert.equal(F.validate('otp', { code: '123 456' }), null);
assert.equal(F.validate('forgot', { email: '' }).field, 'email');

// Codes: digits only, pasted with spaces or dashes, at most six.
assert.equal(F.digits('12 3-45 6'), '123456');
assert.equal(F.digits('1234567'), '123456');
assert.equal(F.digits(null), '');

// Where server errors go.
assert.deepEqual(F.placeError({ code: 'WRONG_PASSWORD', message: 'Incorrect password.' }, 'signin'),
  { field: 'password', message: 'Incorrect password.', action: 'forgot', code: 'WRONG_PASSWORD' });
assert.equal(F.placeError({ code: 'ACCOUNT_NOT_FOUND', message: 'm' }, 'signin').action, 'register');
assert.equal(F.placeError({ code: 'EMAIL_TAKEN', message: 'm' }, 'register').action, 'signin');
assert.equal(F.placeError({ code: 'CODE_INVALID', message: 'm' }, 'verify').field, 'code');
assert.equal(F.placeError({ code: 'CODE_EXPIRED', message: 'm' }, 'otp').action, 'restart');
assert.equal(F.placeError({ code: 'CODE_EXPIRED', message: 'm' }, 'verify').action, 'resend');
assert.deepEqual(F.placeError({ code: 'LINK_EXPIRED', message: 'gone' }, 'reset'), { field: null, message: 'gone', action: 'forgot', code: 'LINK_EXPIRED' });
assert.equal(F.placeError({ code: 'SERVICE_UNREACHABLE', message: 'down' }, 'signin').field, null);
assert.equal(F.placeError(null, 'signin').message, 'Something went wrong. Try again.');

// Which step an answer leads to.
assert.deepEqual(F.nextStep('register', { signed_in: false, next: 'verify', email: 'a@b.co' }), { step: 'verify', email: 'a@b.co', notice: '' });
assert.deepEqual(F.nextStep('verify', { signed_in: true }), { done: true });
assert.deepEqual(F.nextStep('signin', { signed_in: false, next: 'otp', email: 'a@b.co' }), { step: 'otp', email: 'a@b.co', notice: '' });
assert.match(F.nextStep('verify', { next: 'otp', email: 'a@b.co' }).notice, /Email confirmed/);
assert.match(F.nextStep('signin', { next: 'verify', email: 'a@b.co', reason: 'unverified' }).notice, /isn’t confirmed/);
assert.equal(F.nextStep('verify', { next: 'signin', email: 'a@b.co' }).step, 'signin');
assert.deepEqual(F.nextStep('forgot', { sent: true }), { step: 'forgot-sent' });
assert.deepEqual(F.nextStep('reset', { reset: true }), { step: 'reset-done' });

// The JSON each step sends.
assert.deepEqual(F.payloadFor('signin', { email: ' a@b.co ', password: ' pw ' }), { email: 'a@b.co', password: ' pw ' }, 'passwords are sent as typed');
assert.deepEqual(F.payloadFor('verify', { email: 'a@b.co', code: '123 456', password: 'secret12' }), { email: 'a@b.co', code: '123456', password: 'secret12' });
assert.deepEqual(F.payloadFor('otp', { email: 'a@b.co', code: '654321', password: 'x' }), { code: '654321' }, 'no password with the sign-in code');
assert.deepEqual(F.payloadFor('reset', { token: 't', password: 'newpass12' }), { token: 't', password: 'newpass12' });
assert.equal(F.routeFor('signin'), 'login');
assert.equal(F.routeFor('verify'), 'verify-email');
assert.equal(F.routeFor('otp'), 'verify-otp');

// Words: every step has a title; submit words exist for steps with a form.
for (const step of ['signin', 'register', 'verify', 'otp', 'forgot', 'forgot-sent', 'reset', 'reset-done']) assert.ok(F.copy(step, 'a@b.co').title, step);
assert.match(F.copy('verify', 'a@b.co').subtitle, /to a@b\.co/);
assert.equal(F.copy('signin').submit, 'Sign in');

// Reset links.
assert.equal(F.resetToken('/reset-password/abc%2Bdef', ''), 'abc+def');
assert.equal(F.resetToken('/reset-password/', '?token=xyz'), 'xyz');
assert.equal(F.resetToken('/whiteboard', ''), null);

// Single-flight submit: the auto-submit on the 6th digit plus Enter/click sends the code once; an error lets it retry.
(async () => {
  let calls = 0;
  let release;
  const sendOnce = F.singleFlight(code => { calls += 1; return new Promise(resolve => { release = () => resolve(`sent ${code}`); }); });
  const first = sendOnce('123456');            // auto-submit on the 6th digit
  assert.equal(sendOnce.pending(), true);
  const enter = await sendOnce('123456');      // Enter while the first is pending
  const click = await sendOnce('123456');      // button click while pending
  assert.deepEqual(enter, { skipped: true, value: undefined });
  assert.equal(click.skipped, true);
  assert.equal(calls, 1, 'one request while pending');
  release();
  assert.deepEqual(await first, { skipped: false, value: 'sent 123456' });
  assert.equal(sendOnce.pending(), false);
  const failing = F.singleFlight(async () => { calls += 1; throw new Error('CODE_INVALID'); });
  await assert.rejects(failing(), /CODE_INVALID/);
  assert.equal(failing.pending(), false, 'an error re-enables sending');
  const retry = sendOnce('654321');
  release();
  assert.equal((await retry).value, 'sent 654321');
  assert.equal(calls, 3);
  console.log('auth-form.js ok');
})().catch(error => { console.error(error); process.exit(1); });
