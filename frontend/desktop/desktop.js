/*
Input: Authentication and project connection actions
Output: Auth screens, session state, and whiteboard connection status
Processing: Handles email signup/login, 6-digit codes, session persistence,
and project selection for the Plovane desktop app using the account service
Changed by: Claude Opus 5.6
Date: 2026-12-25
*/

const { validate, digits, singleFlight } = window.PlovaneAuthForm; // ../whiteboard/auth-form.js

// ---- DOM elements ----
const authCard = document.querySelector('#auth-card');
const verifyCard = document.querySelector('#verify-card');
const projectCard = document.querySelector('#project-card');

const authTitle = document.querySelector('#auth-title');
const authDescription = document.querySelector('#auth-description');
const authEmail = document.querySelector('#auth-email');
const authPassword = document.querySelector('#auth-password');
const authHint = document.querySelector('#auth-hint');
const authContinue = document.querySelector('#auth-continue');
const authSwitch = document.querySelector('#auth-switch');
const authError = document.querySelector('#auth-error');
const authLoading = document.querySelector('#auth-loading');

const verifyEmail = document.querySelector('#verify-email');
const verifyTitle = document.querySelector('#verify-title');
const verifyHint = document.querySelector('#verify-hint');
const verifyBack = document.querySelector('#verify-back');
const verifyCode = document.querySelector('#verify-code');
const verifyContinue = document.querySelector('#verify-continue');
const verifyResend = document.querySelector('#verify-resend');
const verifyError = document.querySelector('#verify-error');
const verifyLoading = document.querySelector('#verify-loading');

const chooseButton = document.querySelector('#choose-project');
const openButton = document.querySelector('#open-whiteboard');
const pathLabel = document.querySelector('#project-path');
const status = document.querySelector('#status');
const statusText = document.querySelector('#status-text');
const logoutButton = document.querySelector('#auth-logout');

let whiteboardUrl;
let isSignupMode = false;
let pending = null; // the sign-in waiting for a code: {step: 'verify' | 'otp', email, password, challenge}

// ---- Helpers ----

function showCard(card) {
  authCard.hidden = true;
  verifyCard.hidden = true;
  projectCard.hidden = true;
  card.hidden = false;
}

function showError(target, message) {
  target.textContent = message;
  target.style.display = message ? 'block' : 'none';
}

function setLoading(el, loading) {
  el.style.display = loading ? 'block' : 'none';
  const inputs = document.querySelectorAll('input, button');
  inputs.forEach(i => i.disabled = loading);
}

/**
 * Input: route (string), body (object | undefined), token (string | undefined)
 * Output: Promise<object>
 * Processing: Call the account service through the main process (GET without a body); throws an Error with a plain message and the HTTP status.
 * Changed by: Claude Opus 5.6
 * Date: 2026-12-25
 */
async function api(route, body, token) {
  const { status: code, data } = await window.plovaneAuth.request({ method: body ? 'POST' : 'GET', path: route, body, token });
  if (code >= 200 && code < 300) return data;
  const message = code === 0 ? 'Can’t reach the Plovane sign-in service. Check that it is running and try again.'
    : code === 429 ? 'Too many attempts. Wait a minute and try again.'
      : data.message || `The sign-in service answered HTTP ${code}. Try again.`;
  throw Object.assign(new Error(message), { status: code });
}

function showStatus(text, kind = '') {
  statusText.textContent = text;
  status.className = `status ${kind}`;
}

// ---- Sign in / create account ----

/**
 * Input: signup (boolean)
 * Output: void
 * Processing: Show the start card as "Sign in" or "Create account"; both ask for email and password.
 * Changed by: Claude Opus 5.6
 * Date: 2026-12-25
 */
function setAuthMode(signup) {
  isSignupMode = signup;
  authTitle.textContent = signup ? 'Create a Plovane account' : 'Sign in to Plovane';
  authDescription.textContent = signup ? 'Enter your email and choose a password.' : 'Use your Plovane account.';
  authHint.textContent = signup ? 'At least 8 characters. We’ll email you a 6-digit code to confirm your address.' : '';
  authSwitch.textContent = signup ? 'Already have an account? Sign in' : 'Create an account';
  authContinue.textContent = signup ? 'Create account' : 'Sign in';
  authPassword.autocomplete = signup ? 'new-password' : 'current-password';
  showError(authError, '');
  authEmail.focus();
}

/**
 * Input: next ({step: 'verify' | 'otp', email: string, password: string, challenge: string | undefined})
 * Output: void
 * Processing: Ask for the emailed code of a sign-up (verify) or a sign-in (otp).
 * Changed by: Claude Opus 5.6
 * Date: 2026-12-25
 */
function askForCode(next) {
  pending = next;
  verifyTitle.textContent = next.step === 'otp' ? 'Check your email' : 'Confirm your email';
  verifyEmail.textContent = next.email;
  verifyHint.textContent = 'Enter the code from your email.';
  verifyCode.value = '';
  showError(verifyError, '');
  showCard(verifyCard);
}

/**
 * Input: email (string), password (string)
 * Output: Promise<void>
 * Processing: Sign in; moves to the code card when the service wants a sign-in code or the email is not confirmed yet.
 * Changed by: Claude Opus 5.6
 * Date: 2026-12-25
 */
async function signIn(email, password) {
  const result = await api('/auth/login', { email, password });
  if (result.otp_required) {
    askForCode({ step: 'otp', email, password, challenge: result.challenge });
  } else if (result.email_verification_required) {
    await api('/auth/resend-verification', { email });
    askForCode({ step: 'verify', email, password });
  } else {
    await finishAuth(result);
  }
}

/**
 * Input: none
 * Output: Promise<void>
 * Processing: Check the start card's fields, then create the account or sign in; runs once at a time.
 * Changed by: Claude Opus 5.6
 * Date: 2026-12-25
 */
const startAuth = singleFlight(async () => {
  const email = authEmail.value.trim();
  const password = authPassword.value;
  const problem = validate(isSignupMode ? 'register' : 'signin', { email, password });
  if (problem) { showError(authError, problem.message); return; }

  setLoading(authLoading, true);
  showError(authError, '');
  try {
    if (isSignupMode) {
      await api('/auth/register', { email, password });
      askForCode({ step: 'verify', email, password });
    } else {
      await signIn(email, password);
    }
  } catch (error) {
    showError(authError, error.message);
  } finally {
    setLoading(authLoading, false);
    if (!verifyCard.hidden) verifyCode.focus();
  }
});

authContinue.addEventListener('click', startAuth);
authEmail.addEventListener('keydown', e => { if (e.key === 'Enter') startAuth(); });
authPassword.addEventListener('keydown', e => { if (e.key === 'Enter') startAuth(); });
authSwitch.addEventListener('click', () => setAuthMode(!isSignupMode));

// ---- 6-digit code ----

/**
 * Input: none
 * Output: Promise<void>
 * Processing: Send the typed code for the pending sign-up or sign-in and finish signing in; runs once at a time.
 * Changed by: Claude Opus 5.6
 * Date: 2026-12-25
 */
const submitCode = singleFlight(async () => {
  const problem = validate(pending.step, { code: verifyCode.value });
  if (problem) { showError(verifyError, problem.message); return; }
  const code = digits(verifyCode.value);
  const { step, email, password, challenge } = pending;

  setLoading(verifyLoading, true);
  showError(verifyError, '');
  try {
    const result = step === 'otp'
      ? await api('/auth/verify-otp', { challenge, otp_code: code })
      : await api('/auth/verify-email', { email, token: code, password });
    if (result.tokens) await finishAuth(result);
    else await signIn(email, password);
  } catch (error) {
    showError(verifyError, error.message);
  } finally {
    setLoading(verifyLoading, false);
    if (!verifyCard.hidden) verifyCode.focus();
  }
});

verifyContinue.addEventListener('click', submitCode);
verifyCode.addEventListener('keydown', e => { if (e.key === 'Enter') submitCode(); });
verifyCode.addEventListener('input', () => {
  const clean = digits(verifyCode.value);
  if (verifyCode.value !== clean) verifyCode.value = clean;
  if (clean.length === 6) submitCode();
});

verifyResend.addEventListener('click', async () => {
  setLoading(verifyLoading, true);
  showError(verifyError, '');
  try {
    if (pending.step === 'otp') await api('/auth/resend-otp', { challenge: pending.challenge });
    else await api('/auth/resend-verification', { email: pending.email });
    verifyCode.value = '';
    verifyHint.textContent = 'We sent a new code.';
  } catch (error) {
    showError(verifyError, error.message);
  } finally {
    setLoading(verifyLoading, false);
    verifyCode.focus();
  }
});

verifyBack.addEventListener('click', () => {
  pending = null;
  setAuthMode(false);
  showCard(authCard);
});

// ---- Session ----

/**
 * Input: result ({user: object, tokens: object, session_id: string})
 * Output: Promise<void>
 * Processing: Keep the signed-in session in ~/.plovane/session.json.
 * Changed by: Claude Opus 5.6
 * Date: 2026-12-25
 */
async function storeSession({ user, tokens, session_id }) {
  await window.plovaneAuth.saveSession({
    access_token: tokens.access_token,
    refresh_token: tokens.refresh_token,
    session_id,
    user_id: user.id,
    email: user.email,
  });
}

/**
 * Input: result ({user: object, tokens: object, session_id: string})
 * Output: Promise<void>
 * Processing: Save the session, forget the password and show the project picker.
 * Changed by: Claude Opus 5.6
 * Date: 2026-12-25
 */
async function finishAuth(result) {
  await storeSession(result);
  pending = null;
  authPassword.value = '';
  showCard(projectCard);
  showStatus('Signed in', 'connected');
}

/**
 * Input: none
 * Output: Promise<boolean>
 * Processing: Reuse the saved session, renewing its 15-minute access token when it ran out; forgets it only when the service refuses it.
 * Changed by: Claude Opus 5.6
 * Date: 2026-12-25
 */
async function restoreSession() {
  const session = await window.plovaneAuth.loadSession();
  if (!session || !session.access_token) return false;
  try {
    try {
      await api('/users/me', undefined, session.access_token);
    } catch (error) {
      if (error.status !== 401 || !session.refresh_token) throw error;
      await storeSession(await api('/auth/refresh', { refresh_token: session.refresh_token }));
    }
    showCard(projectCard);
    showStatus('Signed in', 'connected');
    return true;
  } catch (error) {
    if (error.status >= 400 && error.status < 500 && error.status !== 429) await window.plovaneAuth.clearSession();
    return false;
  }
}

logoutButton.addEventListener('click', async () => {
  const session = await window.plovaneAuth.loadSession();
  if (session && session.session_id) {
    await api('/auth/logout', { session_id: session.session_id }).catch(() => {}); // signed out here regardless
  }
  await window.plovaneAuth.clearSession();
  authEmail.value = '';
  authPassword.value = '';
  setAuthMode(false);
  showCard(authCard);
  showStatus('Not connected');
});

// ---- Project picker ----

chooseButton.addEventListener('click', async () => {
  const project = await window.plovaneDesktop.selectProject();
  if (!project) return;
  pathLabel.textContent = project;
  chooseButton.disabled = true;
  openButton.hidden = true;
  showStatus('Starting whiteboard server…');
  try {
    const connection = await window.plovaneDesktop.connectProject(project);
    whiteboardUrl = connection.url;
    showStatus('Connected', 'connected');
    openButton.hidden = false;
  } catch (error) {
    showStatus(error.message, 'error');
  } finally {
    chooseButton.disabled = false;
  }
});

openButton.addEventListener('click', () => {
  if (whiteboardUrl) window.plovaneDesktop.openWhiteboard(whiteboardUrl);
});

const launch = new URLSearchParams(window.location.search);
if (launch.get('error')) {
  if (launch.get('project')) pathLabel.textContent = launch.get('project');
  showStatus(launch.get('error'), 'error');
}

// ---- Boot ----

restoreSession().then(restored => {
  if (!restored) {
    setAuthMode(false);
    showCard(authCard);
  }
});
