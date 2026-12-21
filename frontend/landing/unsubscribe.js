/*
Input: The unsubscribe form, ?email= in the page address
Output: A row in Supabase email_unsubscribes, then the confirmation
Processing: Checks the address, inserts it with the public key; 409 (already unsubscribed) counts as done; any failure offers the email route instead
Changed by: Claude Code
Date: 2026-12-21
*/
(() => {
  const SUPABASE = window.PLOVANE_SUPABASE || {};
  const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
  const form = document.getElementById('unsub-form');
  const input = document.getElementById('unsub-email');
  const errorBox = document.getElementById('unsub-error');
  const button = form.querySelector('button');

  const given = new URLSearchParams(location.search).get('email');
  if (given) input.value = given.trim();

  const fail = (html) => { errorBox.innerHTML = html; errorBox.hidden = false; };
  const fallback = 'Something went wrong. Please try again, or email <a href="mailto:info@plovane.com?subject=Unsubscribe">info@plovane.com</a> with the subject “Unsubscribe”.';

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    errorBox.hidden = true;
    const email = input.value.trim();
    if (!EMAIL.test(email)) { fail('Please enter the email address you want to unsubscribe.'); input.focus(); return; }
    if (!SUPABASE.url || !SUPABASE.key) { fail(fallback); return; }
    const reason = new FormData(form).get('reason') || null;

    button.disabled = true;
    button.textContent = 'Unsubscribing…';
    try {
      const res = await fetch(`${SUPABASE.url.replace(/\/$/, '')}/rest/v1/email_unsubscribes`, {
        method: 'POST',
        headers: { apikey: SUPABASE.key, 'Content-Type': 'application/json', Prefer: 'return=minimal' },
        body: JSON.stringify({ email, reason }),
      });
      if (!res.ok && res.status !== 409) throw new Error(String(res.status));
      document.getElementById('unsub-who').textContent = email;
      document.getElementById('unsub-ask').hidden = true;
      const done = document.getElementById('unsub-done');
      done.hidden = false;
      done.focus();
    } catch (err) {
      fail(fallback);
      button.disabled = false;
      button.textContent = 'Unsubscribe';
    }
  });

  document.getElementById('year').textContent = new Date().getFullYear();
})();
