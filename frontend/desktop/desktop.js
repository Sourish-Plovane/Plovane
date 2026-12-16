/*
Input: Authentication and project connection actions
Output: Auth screens, session state, and whiteboard connection status
Processing: Handles email signup/login, verification, session persistence,
and project selection for the Plovane desktop app using the Vercel auth API
Changed by: Aarav
Date: 2026-11-14
*/

const AUTH_BASE_URL = 'https://login-signup-infrastructure-try2.vercel.app/api/v1';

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
let pendingEmail = null;
let pendingPassword = null;
let isSignupMode = false;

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

async function api(route, options = {}) {
  const headers = { 'Content-Type': 'application/json', ...options.headers };
  const response = await fetch(`${AUTH_BASE_URL}${route}`, {
    ...options,
    headers,
  });
  let body;
  try { body = await response.json(); } catch { body = {}; }
  if (!response.ok) {
    const err = (body && body.error) || {};
    throw new Error(err.message || `HTTP ${response.status}`);
  }
  return body;
}

async function apiWithToken(route, options = {}) {
  const session = await window.plovaneAuth.loadSession();
  const token = session && session.access_token;
  const headers = { 'Content-Type': 'application/json', ...options.headers };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(`${AUTH_BASE_URL}${route}`, {
    ...options,
    headers,
  });
  let body;
  try { body = await response.json(); } catch { body = {}; }
  if (!response.ok) {
    const err = (body && body.error) || {};
    throw new Error(err.message || `HTTP ${response.status}`);
  }
  return body;
}

function showStatus(text, kind = '') {
  statusText.textContent = text;
  status.className = `status ${kind}`;
}

// ---- Auth mode toggle ----

function setAuthMode(signup) {
  isSignupMode = signup;

  if (signup) {
    authTitle.textContent = 'Create a Plovane account';
    authDescription.textContent = 'Enter your email and choose a password.';
    authHint.textContent = 'We’ll send a confirmation email to verify your address.';
    authSwitch.textContent = 'Already have an account? Sign in';
    authContinue.textContent = 'Create account';
    authPassword.hidden = false;
    authPassword.required = true;
  } else {
    authTitle.textContent = 'Sign in to Plovane';
    authDescription.textContent = 'Enter your email to sign in to your account.';
    authHint.textContent = 'We’ll send a verification link to your inbox.';
    authSwitch.textContent = "Don't have an account? Create one";
    authContinue.textContent = 'Continue';
    authPassword.hidden = true;
    authPassword.required = false;
  }
  showError(authError, '');
  authEmail.focus();
}

// ---- Auth: login / signup ----

async function startAuth() {
  const email = authEmail.value.trim();
  const password = authPassword.value.trim();

  if (!email) { showError(authError, 'Enter your email address.'); return; }
  if (isSignupMode && !password) { showError(authError, 'Choose a password.'); return; }

  const endpoint = isSignupMode ? '/auth/register' : '/auth/login';
  pendingEmail = email;
  pendingPassword = password;

  setLoading(authLoading, true);
  showError(authError, '');
  try {
    const result = await api(endpoint, {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    });

    // Login may return tokens directly if email is already verified.
    const tokens = result.tokens;
    if (tokens && tokens.access_token) {
      await finishAuth({
        access_token: tokens.access_token,
        refresh_token: tokens.refresh_token,
        user: result.user || { email },
      });
      return;
    }

    // Otherwise (register, or login with unverified email), go to verification.
    showCard(verifyCard);
    verifyEmail.textContent = email;
    verifyCode.value = '';
    showError(verifyError, '');
  } catch (error) {
    // If login fails because email is not verified, go to verification screen.
    if (isSignupMode === false && error.message && (
      error.message.toLowerCase().includes('verify') ||
      error.message.toLowerCase().includes('unverified') ||
      error.message.toLowerCase().includes('confirm')
    )) {
      showCard(verifyCard);
      verifyEmail.textContent = email;
      verifyCode.value = '';
      showError(verifyError, '');
      return;
    }
    showError(authError, error.message);
    pendingEmail = null;
    pendingPassword = null;
  } finally {
    setLoading(authLoading, false);
  }
}

authContinue.addEventListener('click', startAuth);

authEmail.addEventListener('keypress', e => { if (e.key === 'Enter') startAuth(); });
authPassword.addEventListener('keypress', e => { if (e.key === 'Enter') startAuth(); });

authSwitch.addEventListener('click', () => {
  setAuthMode(!isSignupMode);
});

// ---- Auth: verify email (code) ----

verifyContinue.addEventListener('click', async () => {
  const code = verifyCode.value.trim();
  if (!code) { showError(verifyError, 'Enter the verification code.'); return; }
  await completeVerification({ email: pendingEmail, code });
});

verifyCode.addEventListener('keypress', e => { if (e.key === 'Enter') verifyContinue.click(); });

verifyResend.addEventListener('click', async () => {
  if (!pendingEmail) return;
  await startAuth();
});

// ---- Auth: complete verification ----

async function completeVerification(payload) {
  setLoading(verifyLoading, true);
  showError(verifyError, '');
  try {
    await api('/auth/verify-email', {
      method: 'POST',
      body: JSON.stringify({ token: payload.code }),
    });
    // Verification succeeded. Now log in to get access tokens.
    await api('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email: pendingEmail, password: pendingPassword }),
    }).then(result => {
      const tokens = result.tokens;
      finishAuth({
        access_token: tokens.access_token,
        refresh_token: tokens.refresh_token,
        user: result.user || { email: pendingEmail },
      });
    });
  } catch (error) {
    showError(verifyError, error.message);
  } finally {
    setLoading(verifyLoading, false);
  }
}

async function finishAuth({ access_token, refresh_token, user }) {
  if (!access_token) throw new Error('No access token received.');

  const session = {
    access_token,
    refresh_token,
    user_id: user.id,
    email: user.email,
  };

  await window.plovaneAuth.saveSession(session);
  showCard(projectCard);
  showStatus('Signed in', 'connected');
}

// ---- Session restore on load ----

async function restoreSession() {
  const session = await window.plovaneAuth.loadSession();
  if (!session || !session.access_token) return false;

  try {
    const user = await apiWithToken('/users/me');
    pendingEmail = user.email;
    showCard(projectCard);
    showStatus('Signed in', 'connected');
    return true;
  } catch {
    await window.plovaneAuth.clearSession();
    return false;
  }
}

// ---- Logout ----

logoutButton.addEventListener('click', async () => {
  const session = await window.plovaneAuth.loadSession();
  if (session && session.access_token) {
    try {
      await api('/auth/logout', {
        method: 'POST',
        body: JSON.stringify({ session_token: session.access_token }),
        headers: { Authorization: `Bearer ${session.access_token}` },
      });
    } catch {
      // Ignore logout errors; clear session anyway.
    }
  }
  await window.plovaneAuth.clearSession();
  showCard(authCard);
  authEmail.value = '';
  authPassword.value = '';
  showError(authError, '');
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
