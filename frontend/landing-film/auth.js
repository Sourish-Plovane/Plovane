document.querySelectorAll('[data-auth-form]').forEach(form => {
  form.addEventListener('submit', event => {
    event.preventDefault();
    const notice = document.querySelector('#auth-status');
    if (!notice) return;

    if (form.id === 'password-reset-form') {
      const password = form.querySelector('[name="new-password"]');
      const confirmation = form.querySelector('[name="confirm-password"]');
      if (password.value !== confirmation.value) {
        notice.textContent = 'Passwords do not match.';
        confirmation.focus();
        return;
      }
    }

    notice.textContent = 'Email authentication is not connected yet. Nothing was sent or changed.';
  });
});

document.querySelectorAll('[data-auth-action="send-code"]').forEach(button => {
  button.addEventListener('click', () => {
    const notice = document.querySelector('#auth-status');
    const email = button.closest('form')?.querySelector('input[type="email"]');
    if (email && !email.reportValidity()) return;
    if (notice) notice.textContent = 'Email authentication is not connected yet. No code was sent.';
  });
});
