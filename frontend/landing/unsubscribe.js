/*
Input: The unsubscribe form, ?email= in the page address
Output: A row in Supabase email_unsubscribes and the confirmation, or the ready-made unsubscribe email
Processing: Checks the address and tries to insert it with the public key; 409 (already unsubscribed) counts as done; if the table is missing or the save fails, shows a mailto link to info@plovane.com with the address filled in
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

  const fail = (text) => { errorBox.textContent = text; errorBox.hidden = false; };

  const show = (id) => {
    document.getElementById('unsub-ask').hidden = true;
    const el = document.getElementById(id);
    el.hidden = false;
    el.focus();
  };

  // Saving is not possible: hand the person a filled-in email to info@plovane.com instead.
  const viaEmail = (email, reason) => {
    const body = `Please remove ${email} from Plovane update emails.` + (reason ? `\nReason: ${reason}` : '');
    document.getElementById('unsub-mail-link').href =
      `mailto:info@plovane.com?subject=${encodeURIComponent('Unsubscribe')}&body=${encodeURIComponent(body)}`;
    document.getElementById('unsub-mail-who').textContent = email;
    show('unsub-mail');
  };

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    errorBox.hidden = true;
    const email = input.value.trim();
    if (!EMAIL.test(email)) { fail('Please enter the email address you want to unsubscribe.'); input.focus(); return; }
    const reason = new FormData(form).get('reason') || null;
    if (!SUPABASE.url || !SUPABASE.key) { viaEmail(email, reason); return; }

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
      show('unsub-done');
    } catch (err) {
      viaEmail(email, reason);
    }
  });

  document.getElementById('year').textContent = new Date().getFullYear();
})();
