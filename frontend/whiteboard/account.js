/*
Input: The whiteboard page (index.html) and GET /api/v1/whiteboard/me
Output: Signed in: a chip in the top bar with the email and a "Sign out" menu. Otherwise: the "Sign in" button
Processing: Asks the local server who is signed in; adds auth.css and the chip next to the top-right buttons; Sign out
  posts /api/v1/whiteboard/auth/logout (the server ends the session and clears its cookie) and reloads into the sign-in page.
Changed by: Claude Code
Date: 2026-12-26
*/
(function () {
  'use strict';

  // Input: none  Output: none  Processing: Show the top bar's "Sign in" button; it starts hidden so it never flashes for a signed-in person.
  function offerSignIn() {
    const button = document.querySelector('.sign-in-btn');
    if (button) button.hidden = false;
  }

  if (location.protocol === 'file:') { offerSignIn(); return; }

  // Input: route (string), options (object)  Output: Promise<object | null>  Processing: Fetch a JSON envelope from the local server.
  async function call(route, options) {
    try {
      const response = await fetch(route, { credentials: 'same-origin', ...options });
      return await response.json();
    } catch (_) {
      return null;
    }
  }

  // Input: email (string)  Output: string  Processing: The address with its name cut to four letters and three dots, for when the top bar is short of room; a name of four or fewer stays whole.
  // Changed by: Claude Code
  // Date: 2026-12-26
  function shorten(email) {
    const at = email.lastIndexOf('@');
    return at > 4 ? `${email.slice(0, 4)}...${email.slice(at)}` : email;
  }

  // Input: user ({id, email})  Output: none  Processing: Put the account chip and its menu in the top bar.
  function mount(user) {
    const sheet = document.createElement('link');
    sheet.rel = 'stylesheet';
    sheet.href = '/whiteboard/auth.css';
    document.head.append(sheet);
    const holder = document.querySelector('.top-right') || document.body;
    const wrap = document.createElement('div');
    wrap.className = 'pv-account';
    const email = String(user.email || 'Signed in');
    wrap.innerHTML = '<button type="button" class="pv-account-button" aria-haspopup="true" aria-expanded="false"><span class="pv-account-initial"></span><span class="pv-account-email"></span><span class="pv-account-short" aria-hidden="true"></span></button>'
      + '<div class="pv-account-menu" role="menu" hidden><small>Signed in as</small><b></b><button type="button" role="menuitem" data-pv-signout>Sign out</button></div>';
    wrap.querySelector('.pv-account-initial').textContent = email.charAt(0);
    wrap.querySelector('.pv-account-email').textContent = email;
    wrap.querySelector('.pv-account-short').textContent = shorten(email);
    wrap.querySelector('.pv-account-menu b').textContent = email;
    const button = wrap.querySelector('.pv-account-button');
    const menu = wrap.querySelector('.pv-account-menu');
    button.title = `Signed in as ${email}`;
    button.setAttribute('aria-label', button.title);
    document.body.append(menu); // above the board's own layers, whatever stacking the top bar has
    // Input: open (boolean)  Output: none  Processing: Show or hide the menu, placed under the chip.
    const setOpen = open => {
      if (open) {
        const box = button.getBoundingClientRect();
        menu.style.top = `${Math.round(box.bottom + 6)}px`;
        menu.style.right = `${Math.max(8, Math.round(window.innerWidth - box.right))}px`;
      }
      menu.hidden = !open;
      button.setAttribute('aria-expanded', String(open));
      if (open) menu.querySelector('button').focus();
    };
    button.addEventListener('click', event => { event.stopPropagation(); setOpen(menu.hidden); });
    document.addEventListener('click', event => { if (!wrap.contains(event.target) && !menu.contains(event.target)) setOpen(false); });
    [wrap, menu].forEach(el => el.addEventListener('keydown', event => { if (event.key === 'Escape') { setOpen(false); button.focus(); } }));
    menu.querySelector('[data-pv-signout]').addEventListener('click', async event => {
      event.target.disabled = true;
      event.target.textContent = 'Signing out…';
      await call('/api/v1/whiteboard/auth/logout', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      location.replace('/whiteboard');
    });
    const avatar = holder.querySelector('.avatar');
    holder.insertBefore(wrap, avatar || null);
  }

  // Input: none  Output: Promise<void>  Processing: Show the chip when this browser is signed in to an account, else the "Sign in" button.
  async function start() {
    const reply = await call('/api/v1/whiteboard/me', {});
    const data = reply && reply.ok ? reply.data : null;
    if (data && data.mode === 'accounts' && data.user) mount(data.user);
    else offerSignIn();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
