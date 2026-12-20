/*
Input: Authentication and project connection actions
Output: Auth screens, session state, and whiteboard connection status
Processing: Handles email signup/login, verification, session persistence,
and project selection for the Plovane desktop app using the Vercel auth API
Changed by: Claude Code
Date: 2026-12-20
*/

const AUTH_BASE_URL = 'http://127.0.0.1:8000/api/v1';
const APP_ID = 'HstO3jPPl0KyVB5hx0GEBW16ksVo_KTW';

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

const forgotLink = document.querySelector('#auth-forgot-link');
const forgotCard = document.querySelector('#forgot-card');
const forgotEmail = document.querySelector('#forgot-email');
const forgotContinue = document.querySelector('#forgot-continue');
const forgotBack = document.querySelector('#forgot-back');
const forgotError = document.querySelector('#forgot-error');
const forgotLoading = document.querySelector('#forgot-loading');
const forgotSent = document.querySelector('#forgot-sent');
const forgotForm = document.querySelector('#forgot-form');
const verifyTitle = document.querySelector('#verify-title');

const chooseButton = document.querySelector('#choose-project');
const openButton = document.querySelector('#open-whiteboard');
const pathLabel = document.querySelector('#project-path');
const status = document.querySelector('#status');
const statusText = document.querySelector('#status-text');
const logoutButton = document.querySelector('#auth-logout');

let whiteboardUrl;
let pendingEmail = null;
let pendingPassword = null;
let pendingChallenge = null;
let isSignupMode = false;
let isOtpMode = false;

// ---- Helpers ----

function showCard(card) {
  authCard.hidden = true;
  verifyCard.hidden = true;
  forgotCard.hidden = true;
  projectCard.hidden = true;
  card.hidden = false;
}

function showError(target, message) {
  target.textContent = message || '';
}

function setLoading(el, loading) {
  el.hidden = !loading;
  const inputs = document.querySelectorAll('input, button');
  inputs.forEach(i => i.disabled = loading);
}

function friendlyError(message) {
  const lower = (message || '').toLowerCase();
  if (lower.includes('invalid or expired otp code')) {
    return 'Invalid or expired code. Please request a new one.';
  }
  if (lower.includes('invalid email or password') || lower.includes('invalid password') || lower.includes('account not found') || lower.includes('http 401')) {
    return 'Invalid email or password. Please try again.';
  }
  if (lower.includes('email already exists')) {
    return 'An account with this email already exists. Try signing in instead.';
  }
  if (lower.includes('account is inactive')) {
    return 'Your account is inactive. Please contact support.';
  }
  if (lower.includes('password must be at least 8 characters')) {
    return 'Password must be at least 8 characters.';
  }
  // Debug: show raw error
  return message;
}

async function api(route, options = {}) {
  const headers = { 'Content-Type': 'application/json', 'X-App-Id': APP_ID, ...options.headers };
  const response = await fetch(`${AUTH_BASE_URL}${route}`, {
    ...options,
    headers,
  });
  let body;
  try { body = await response.json(); } catch { body = {}; }
  if (!response.ok) {
    const err = (body && body.error) || {};
    throw new Error(friendlyError(err.message || `HTTP ${response.status}`));
  }
  return body;
}

async function apiWithToken(route, options = {}) {
  const session = await window.plovaneAuth.loadSession();
  const token = session && session.access_token;
  const headers = { 'Content-Type': 'application/json', 'X-App-Id': APP_ID, ...options.headers };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(`${AUTH_BASE_URL}${route}`, {
    ...options,
    headers,
  });
  let body;
  try { body = await response.json(); } catch { body = {}; }
  if (!response.ok) {
    const err = (body && body.error) || {};
    throw new Error(friendlyError(err.message || `HTTP ${response.status}`));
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
  isOtpMode = false;
  pendingChallenge = null;

  if (signup) {
    authTitle.textContent = 'Create a Plovane account';
    authDescription.textContent = 'Enter your email and choose a password.';
    authHint.textContent = 'At least 8 characters. We’ll email you a code to confirm your address.';
    authSwitch.textContent = 'I already have an account';
    authContinue.textContent = 'Create account';
    authPassword.autocomplete = 'new-password';
    authPassword.placeholder = 'At least 8 characters';
    forgotLink.hidden = true;
  } else {
    authTitle.textContent = 'Sign in to Plovane';
    authDescription.textContent = 'Enter your email and password to sign in.';
    authHint.textContent = 'We’ll email you a 6-digit code to finish signing in.';
    authSwitch.textContent = 'Create an account';
    authContinue.textContent = 'Sign in';
    authPassword.autocomplete = 'current-password';
    authPassword.placeholder = 'Your password';
    forgotLink.hidden = false;
  }
  // Don't carry a revealed password across a mode switch.
  const passwordToggle = document.querySelector('.password-toggle[data-toggles="auth-password"]');
  if (passwordToggle) setPasswordShown(passwordToggle, false);
  showError(authError, '');
  authEmail.focus();
}

// ---- Auth: login / signup ----

async function startAuth() {
  const email = authEmail.value.trim();
  const password = authPassword.value.trim();

  if (!email) { showError(authError, 'Enter your email address.'); return; }
  if (!password) { showError(authError, isSignupMode ? 'Choose a password.' : 'Enter your password.'); return; }
  if (isSignupMode && password.length < 8) { showError(authError, 'Password must be at least 8 characters.'); return; }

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
        session_id: result.session_id,
      });
      return;
    }

    // OTP flow: server requires OTP code before issuing tokens.
    if (result.otp_required && result.challenge) {
      isOtpMode = true;
      pendingChallenge = result.challenge;
      verifyEmail.textContent = email;
      verifyCode.value = '';
      showError(verifyError, '');
      verifyTitle.textContent = 'Check your email';
      showCard(verifyCard);
      verifyCode.focus();
      return;
    }

    // Otherwise (register, or login with unverified email), go to verification.
    verifyTitle.textContent = 'Confirm your email';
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
    pendingChallenge = null;
    isOtpMode = false;
  } finally {
    setLoading(authLoading, false);
  }
}

// Show/hide a password field. The label and aria-pressed follow the field, so
// a screen reader says which state it is in.
function setPasswordShown(toggle, shown) {
  const input = document.getElementById(toggle.dataset.toggles);
  if (!input) return;
  input.type = shown ? 'text' : 'password';
  toggle.textContent = shown ? 'Hide' : 'Show';
  toggle.setAttribute('aria-label', shown ? 'Hide password' : 'Show password');
  toggle.setAttribute('aria-pressed', String(shown));
}

document.querySelectorAll('.password-toggle').forEach(toggle => {
  toggle.addEventListener('click', () => {
    const input = document.getElementById(toggle.dataset.toggles);
    setPasswordShown(toggle, input.type === 'password');
    input.focus();
  });
});

authContinue.addEventListener('click', startAuth);

authEmail.addEventListener('keypress', e => { if (e.key === 'Enter') startAuth(); });
authPassword.addEventListener('keypress', e => { if (e.key === 'Enter') startAuth(); });

authSwitch.addEventListener('click', () => {
  setAuthMode(!isSignupMode);
});

// ---- Forgot password ----

forgotLink.addEventListener('click', () => {
  showCard(forgotCard);
  forgotEmail.value = authEmail.value.trim();
  forgotSent.hidden = true;
  forgotForm.hidden = false;
  showError(forgotError, '');
  forgotEmail.focus();
});

forgotEmail.addEventListener('keypress', e => { if (e.key === 'Enter') forgotContinue.click(); });

forgotBack.addEventListener('click', () => {
  showCard(authCard);
  showError(forgotError, '');
});

forgotContinue.addEventListener('click', async () => {
  const email = forgotEmail.value.trim();
  if (!email) { showError(forgotError, 'Enter your email address.'); return; }

  setLoading(forgotLoading, true);
  showError(forgotError, '');
  try {
    await api('/auth/forgot-password', {
      method: 'POST',
      body: JSON.stringify({ email }),
    });
    // Same message whether or not the account exists, so the form can't reveal who has one.
    forgotSent.textContent = `If an account exists for ${email}, we’ve sent a link to reset your password. Check your inbox and spam folder.`;
    forgotSent.hidden = false;
    forgotForm.hidden = true;
    authEmail.value = email;
  } catch (error) {
    showError(forgotError, error.message);
  } finally {
    setLoading(forgotLoading, false);
  }
});

// ---- Auth: verify email (code) ----

verifyContinue.addEventListener('click', async () => {
  const code = verifyCode.value.trim();
  if (!code) { showError(verifyError, 'Enter the verification code.'); return; }
  if (isOtpMode) {
    await completeVerification({ challenge: pendingChallenge, code });
  } else {
    await completeVerification({ email: pendingEmail, code });
  }
});

verifyCode.addEventListener('keypress', e => { if (e.key === 'Enter') verifyContinue.click(); });

verifyResend.addEventListener('click', async () => {
  if (!pendingEmail) return;
  pendingChallenge = null;
  isOtpMode = false;
  await startAuth();
});

// ---- Auth: complete verification ----

// Sign-in codes come with a challenge (verify-otp). Sign-up codes confirm the email
// (verify-email), then sign in with the password the person just chose.
async function completeVerification(payload) {
  setLoading(verifyLoading, true);
  showError(verifyError, '');
  try {
    let result;
    if (payload.challenge) {
      result = await api('/auth/verify-otp', {
        method: 'POST',
        body: JSON.stringify({ challenge: payload.challenge, otp_code: payload.code }),
      });
    } else {
      await api('/auth/verify-email', {
        method: 'POST',
        body: JSON.stringify({ token: payload.code }),
      });
      result = await api('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email: pendingEmail, password: pendingPassword }),
      });
      if (result.otp_required && result.challenge) {
        // The server wants a sign-in code as well: ask for it on the same screen.
        isOtpMode = true;
        pendingChallenge = result.challenge;
        verifyTitle.textContent = 'Check your email';
        verifyCode.value = '';
        showError(verifyError, 'Email confirmed. We sent a new code to finish signing in.');
        return;
      }
    }
    const tokens = result.tokens;
    if (tokens && tokens.access_token) {
      await finishAuth({
        access_token: tokens.access_token,
        refresh_token: tokens.refresh_token,
        user: result.user || { email: pendingEmail },
        session_id: result.session_id,
      });
    } else {
      showError(verifyError, 'Something went wrong signing you in. Please try again.');
    }
  } catch (error) {
    showError(verifyError, error.message);
  } finally {
    setLoading(verifyLoading, false);
  }
}

async function finishAuth({ access_token, refresh_token, user, session_id }) {
  if (!access_token) throw new Error('No access token received.');

  const session = {
    access_token,
    refresh_token,
    session_id,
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
  isOtpMode = false;
  pendingChallenge = null;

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
  if (session && session.session_id) {
    try {
      await api('/auth/logout', {
        method: 'POST',
        body: JSON.stringify({ session_id: session.session_id }),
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
