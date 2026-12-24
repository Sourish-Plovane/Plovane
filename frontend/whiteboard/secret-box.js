/*
Input: Prompts to Atlas such as "set up my agents" or "connect Claude", a pasted API key, clicks in the key card
Output: Atlas's short line in the chat, then an app-drawn card: choose a provider (with how the agents work, which
  scrolls), the secure (masked) key box, the saved confirmation (…last 4) with replace, remove (shown "Removed" at once)
  and an opt-in connection test; a key icon for the AI providers button (iconFor, decorateProvidersButton)
Processing: Catches setup requests before the chat sends them (capture phase, loaded before agent-chat.js), asks the
  server for Atlas's answer (POST atlas/setup, no model call), and sends a typed key only to PUT secrets/<provider>
  on this local server. The key never enters the chat, the prompt history, the page's HTML, or any other request.
Changed by: Claude Opus 5.5
Date: 2026-12-22
*/
(() => {
  const root = typeof window !== 'undefined' ? window : globalThis;
  const LABELS = { anthropic: 'Claude', openai: 'OpenAI', deepseek: 'DeepSeek' };
  const ORDER = ['anthropic', 'openai', 'deepseek'];
  // Same rules as backend/whiteboard/secret_store.py: a setup request, or something that looks like a key.
  const SETUP_A = /\b(set ?up|configure|connect|hook up)\b.{0,30}\b(agents?|ai|llms?|claude|anthropic|openai|chatgpt|gpt|deepseek|providers?|api[ -]?keys?|keys?)\b/i;
  const SETUP_B = /\b(add|enter|change|replace|update|remove|delete|paste|save|rotate)\b.{0,20}\b(api[ -]?keys?|(claude|anthropic|openai|deepseek|gpt) (api )?keys?|keys? for (claude|anthropic|openai|deepseek))\b/i;
  const KEYISH = /\bsk-[A-Za-z0-9_-]{12,}/;
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  /**
   * Input: text (string)
   * Output: string
   * Processing: The provider a message or key points to ('anthropic', 'openai', 'deepseek'), or ''.
   */
  function providerIn(text) {
    const low = String(text || '').toLowerCase();
    if (/\bsk-ant-/.test(low) || /\b(claude|anthropic)\b/.test(low)) return 'anthropic';
    if (/\b(openai|chatgpt|gpt)\b/.test(low)) return 'openai';
    if (/\bdeepseek\b/.test(low)) return 'deepseek';
    return '';
  }

  /**
   * Input: text (string): what the person typed in the prompt box
   * Output: object | null: {message, key, provider} for a setup request (key: a pasted key, kept out of the chat), else null
   * Processing: Strip a /atlas or /whiteboard prefix; other /commands are never setup requests.
   */
  function wantsSetup(text) {
    let rest = String(text || '').trim();
    const prefixed = rest.match(/^[/@](atlas|whiteboard)\b\s*([\s\S]*)$/i);
    if (prefixed) rest = prefixed[2].trim();
    else if (rest.startsWith('/') || rest.startsWith('@')) return null;
    const key = (rest.match(KEYISH) || [''])[0];
    if (key) return { message: '', key, provider: providerIn(key) || providerIn(rest) };
    if (SETUP_A.test(rest) || SETUP_B.test(rest)) return { message: rest, key: '', provider: providerIn(rest) };
    return null;
  }

  /**
   * Input: input (an <input> or any EventTarget with value), handlers ({onSubmit(value), onCancel()})
   * Output: object: {value(), clear()}
   * Processing: Make the field a masked key box: type password, no autocomplete, autocorrect or spellcheck; a paste
   *   keeps the key without stray spaces or line breaks; Enter submits, Esc cancels and empties it; its keys never
   *   reach the whiteboard's shortcuts. The value goes only to onSubmit.
   */
  function attachMaskedInput(input, handlers = {}) {
    input.type = 'password';
    const attrs = { autocomplete: 'off', autocorrect: 'off', autocapitalize: 'off', spellcheck: 'false',
      'data-lpignore': 'true', 'data-1p-ignore': 'true', 'aria-label': 'API key (hidden as you type)' };
    for (const [name, value] of Object.entries(attrs)) input.setAttribute(name, value);
    input.spellcheck = false;
    input.addEventListener('paste', event => {
      const text = event.clipboardData && event.clipboardData.getData('text');
      if (typeof text !== 'string') return;  // let the browser paste
      event.preventDefault();
      input.value = text.replace(/\s+/g, '');
      if (handlers.onInput) handlers.onInput();
    });
    input.addEventListener('input', () => { if (handlers.onInput) handlers.onInput(); });
    input.addEventListener('keydown', event => {
      event.stopPropagation();  // typing a key never triggers board shortcuts
      if (event.key === 'Enter' && !event.isComposing) {
        event.preventDefault();
        const value = String(input.value || '').trim();
        if (value && handlers.onSubmit) handlers.onSubmit(value);
      } else if (event.key === 'Escape') {
        event.preventDefault();
        input.value = '';
        if (handlers.onCancel) handlers.onCancel();
      }
    });
    return { value: () => String(input.value || '').trim(), clear: () => { input.value = ''; } };
  }

  const ICONS = {
    // A key: the AI providers / API keys button, so it never reads as a second person's avatar.
    key: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="8" cy="15" r="4"/><path d="M10.85 12.15 19 4"/><path d="m16 7 2.5 2.5"/><path d="m14 9 2 2"/></svg>',
  };
  const PROVIDERS_BUTTON_CLASS = 'sb-providers-btn';

  /**
   * Input: name (string): 'key' (also 'providers' or 'account', the same icon)
   * Output: string: inline SVG markup (aria-hidden), '' for an unknown name
   * Processing: The icon for the AI providers button and the key card.
   */
  function iconFor(name) {
    return ICONS[{ providers: 'key', account: 'key' }[name] || name] || '';
  }

  /**
   * Input: button (HTMLElement | null): the top bar's AI providers button
   * Output: boolean: whether it was changed
   * Processing: Show a key icon instead of the letter "A" and name the button, so it does not look like a person's
   *   avatar; keeps its classes and data-action (account.js places the account chip before it). Safe to call twice.
   */
  function decorateProvidersButton(button) {
    if (!button || button.classList.contains(PROVIDERS_BUTTON_CLASS)) return false;
    button.classList.add(PROVIDERS_BUTTON_CLASS);
    button.innerHTML = iconFor('key');
    button.setAttribute('aria-label', 'AI providers and API keys');
    button.title = 'AI providers and API keys';
    return true;
  }

  /**
   * Input: state (object): {phase, provider, providers, about, where, configured, masked, removed, error, busy, result, hint}; never the key
   * Output: string: the card's HTML (header, a body that scrolls, actions that stay in view), with a [data-sb-slot] where the key field goes
   * Processing: One card per step: choose a provider (with how the agents work), type the key (or "Removed" right
   *   after a remove), saved (with replace, remove, opt-in test), confirm a test.
   */
  function cardHtml(state) {
    const label = LABELS[state.provider] || '';
    const where = esc(state.where || "your Mac's keychain");
    const head = title => `<header><span class="sb-avatar" aria-hidden="true">✦</span><b>${esc(title)}</b><button type="button" class="sb-x" data-sb="close" aria-label="Close">×</button></header>`;
    const body = html => `<div class="sb-body">${html}</div>`;
    const actions = html => `<div class="sb-actions">${html}</div>`;
    const error = state.error ? `<p class="sb-error" role="alert">${esc(state.error)}</p>` : '';
    const busy = state.busy ? ' disabled' : '';
    if (state.phase === 'choose') {
      const rows = (state.providers || []).map(p => `<button type="button" class="sb-provider" data-sb-provider="${esc(p.provider)}"${busy}>
        <b>${esc(p.label)}</b><small>${p.configured ? `Key saved ${esc(p.masked)}` : 'No key yet'}</small></button>`).join('');
      const about = (state.about || []).length ? `<details class="sb-about" open><summary>How your agents work</summary><ul>${state.about.map(row => `<li><b>${esc(row.title)}</b> ${esc(row.text)}</li>`).join('')}</ul>
        <p class="sb-note">All of them think with an AI provider, using your API key. It goes straight to ${where}, never into the chat.</p></details>` : '';
      // The explanation scrolls; the provider choice stays in view below it, however short the window.
      return `${head('Atlas · Set up your agents')}${about ? body(about) : ''}<div class="sb-foot"><p>Which AI provider should your agents use?</p><div class="sb-providers">${rows}</div>${error}</div>`;
    }
    if (state.phase === 'key') {
      const removed = state.removed ? `<p class="sb-ok sb-removed" role="status">✓ Removed the ${esc(label)} key (${esc(state.removed)}). Agents that use ${esc(label)} stop until you add one.</p>` : '';
      const current = state.configured ? `<p class="sb-note">A ${esc(label)} key is saved (${esc(state.masked)}). Saving a new one replaces it.</p>` : '';
      return `${head(state.removed ? `Atlas · ${label} key removed` : `Atlas · ${label} API key`)}${body(`${removed}
        <p class="sb-lock"><span aria-hidden="true">🔒</span> Secure key box. The key goes to ${where}, never into the chat.</p>${current}
        <label class="sb-field"><span>${esc(label)} API key</span><span data-sb-slot></span></label>
        <small class="sb-hint">${esc(state.hint || '')} Enter saves, Esc cancels.</small>${error}`)}
        ${actions(`${state.configured ? `<button type="button" class="sb-danger" data-sb="remove"${busy}>Remove key</button>` : ''}
          <button type="button" class="sb-secondary" data-sb="back"${busy}>Other provider</button>
          ${state.removed ? '<button type="button" class="sb-secondary" data-sb="close">Done</button>' : ''}
          <button type="button" class="sb-primary" data-sb="save"${busy}>${state.busy ? 'Saving…' : 'Save key'}</button>`)}`;
    }
    if (state.phase === 'saved') {
      const result = state.result ? `<p class="${state.result.ok ? 'sb-ok' : 'sb-error'}" role="status">${esc(state.result.message)}</p>` : '';
      return `${head(`Atlas · ${label} connected`)}${body(`
        <p class="sb-ok" role="status">✓ Key saved for ${esc(label)} (${esc(state.masked)}) in ${where}.</p>
        <p>Your agents can use ${esc(label)} now.</p>${result}${error}`)}
        ${actions(`<button type="button" class="sb-danger" data-sb="remove"${busy}>Remove key</button>
          <button type="button" class="sb-secondary" data-sb="replace"${busy}>Replace key</button>
          <button type="button" class="sb-secondary" data-sb="test"${busy} title="Off unless you click it: sends one real request to ${esc(label)}">Test connection…</button>
          <button type="button" class="sb-primary" data-sb="close">Done</button>`)}`;
    }
    if (state.phase === 'confirm-test') {
      return `${head(`Atlas · Test ${label}`)}${body(`
        <p class="sb-warn">This sends one real request to ${esc(label)} with your key (it asks for the list of models).
          That request is normally free, but it is a real API call on your account, so it only runs if you click below.</p>${error}`)}
        ${actions(`<button type="button" class="sb-secondary" data-sb="untest"${busy}>Cancel</button>
          <button type="button" class="sb-primary" data-sb="run-test"${busy}>${state.busy ? 'Testing…' : 'Send one test request'}</button>`)}`;
    }
    return '';
  }

  /**
   * Input: state (object): the card's state before a remove
   * Output: object: the state to show at once: the key box with "Removed" (…last 4), nothing busy
   * Processing: The optimistic step of a remove; the caller puts the old state back if the server refuses.
   */
  function removedState(state) {
    return { ...state, phase: 'key', configured: false, removed: state.masked || 'saved key', masked: '', busy: false, error: '', result: null };
  }

  root.PlovaneSecretBox = { wantsSetup, providerIn, attachMaskedInput, cardHtml, removedState, iconFor, decorateProvidersButton, PROVIDERS_BUTTON_CLASS, LABELS };

  // ------------------------------------------------------------------ in the page ----
  const wb = root.PlovaneWhiteboard;
  const doc = root.document;
  if (!wb || !doc || !doc.body) return;
  const $ = (s, r = doc) => r.querySelector(s);
  const prompt = $('#prompt-input');
  if (!prompt) return;
  const sheet = doc.createElement('link');
  sheet.rel = 'stylesheet';
  sheet.href = `${typeof whiteboardAssetRoot === 'string' ? whiteboardAssetRoot : '/whiteboard/'}secret-box.css`;
  doc.head.append(sheet);

  const host = doc.createElement('section');
  host.className = 'secret-box';
  host.hidden = true;
  host.setAttribute('role', 'dialog');
  host.setAttribute('aria-label', 'Set up your agents');
  doc.body.append(host);
  // One key field for the page's life, moved into each card, so a redraw never loses or copies what was typed.
  const field = doc.createElement('input');
  field.className = 'sb-input';
  field.name = 'plovane-api-key';
  field.placeholder = 'Paste your API key';
  const box = attachMaskedInput(field, { onSubmit: () => save(), onCancel: () => close(), onInput: () => { if (state.error) { state.error = ''; render(); } } });
  let state = { phase: '', provider: '' };

  /**
   * Input: text (string)
   * Output: void
   * Processing: Atlas says something in the chat (agent-chat.js shows "plovane:prompt" events); user text only when given.
   */
  function say(text, userText) {
    if (userText) doc.dispatchEvent(new CustomEvent('plovane:prompt', { detail: { status: 'sent', prompt: userText } }));
    doc.dispatchEvent(new CustomEvent('plovane:prompt', { detail: { status: 'done', text, commands: [] } }));
  }

  /**
   * Input: none
   * Output: void
   * Processing: Draw the card for the current step and put the key field in its slot.
   */
  function render() {
    host.hidden = !state.phase;
    host.innerHTML = state.phase ? cardHtml(state) : '';
    const slot = $('[data-sb-slot]', host);
    if (slot) {
      field.placeholder = `Paste your ${LABELS[state.provider] || ''} API key`;
      field.disabled = !!state.busy;
      slot.replaceWith(field);
    }
  }

  /**
   * Input: card (object): Atlas's card from the server
   * Output: void
   * Processing: Show a card from Atlas: the provider choice or the key box.
   */
  function show(card) {
    if (card.kind === 'choose_provider') state = { phase: 'choose', providers: card.providers, about: card.about, where: card.where };
    else state = { phase: 'key', provider: card.provider, configured: card.configured, masked: card.masked, hint: card.hint, where: card.where };
    render();
    if (state.phase === 'key') setTimeout(() => field.focus(), 0);
  }

  /**
   * Input: provider (string), configured (boolean)
   * Output: void
   * Processing: Keep the prompt box's AI picker in step: drop or add its "(no key)" mark for the provider.
   */
  function markPicker(provider, configured) {
    const option = $(`#provider-select option[value="${provider}"]`);
    if (!option) return;
    const name = LABELS[provider] || option.textContent.replace(/ \(no key\)$/, '');
    option.textContent = configured ? name : `${name} (no key)`;
  }

  /**
   * Input: body (object)
   * Output: Promise<object>
   * Processing: Ask the server for Atlas's setup answer.
   */
  const ask = body => wb.request('atlas/setup', { method: 'POST', body: JSON.stringify(body) });

  /**
   * Input: provider (string)
   * Output: Promise<void>
   * Processing: Open the key box for a provider (from the provider list or another script).
   */
  async function open(provider) {
    try {
      const data = await ask(provider ? { provider } : { message: 'set up my agents' });
      if (data && data.card) show(data.card);
    } catch (error) { state.error = error.message; render(); }
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Send the key to this server's secret route (the only request that ever carries it), then confirm with …last 4.
   */
  async function save() {
    const key = box.value();
    if (!key || state.busy || state.phase !== 'key') { if (!key) { state.error = 'Paste the key first.'; render(); } return; }
    state.busy = true; state.error = ''; render();
    try {
      const data = await wb.request(`secrets/${encodeURIComponent(state.provider)}`, { method: 'PUT', body: JSON.stringify({ key }) });
      box.clear();
      markPicker(data.provider, true);
      state = { phase: 'saved', provider: data.provider, masked: data.masked, where: data.where === 'keychain' ? "your Mac's keychain" : 'a private file only you can read' };
      say(`Key saved for ${LABELS[data.provider]} (${data.masked}). Your agents can use it now. Testing the connection is optional and off unless you click it.`);
    } catch (error) {
      state.busy = false; state.error = error.message;
    }
    render();
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Remove the provider's key: show "Removed" in the card at once (optimistic), then ask the server; on
   *   an error put the card back as it was, with the message.
   */
  async function remove() {
    if (state.busy || state.removing) return;
    const before = state;
    const provider = state.provider;
    state = { ...removedState(state), removing: true };
    render();
    markPicker(provider, false);
    try {
      await wb.request(`secrets/${encodeURIComponent(provider)}`, { method: 'DELETE' });
      say(`Removed the ${LABELS[provider]} key. Agents that use ${LABELS[provider]} stop until you add one.`);
      if (state.provider === provider) state = { ...state, removing: false };
    } catch (error) {
      markPicker(provider, true);
      if (state.provider === provider) { state = { ...before, busy: false, error: `Could not remove the key: ${error.message}` }; render(); }
    }
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: The connection test, only after the person confirmed it.
   */
  async function runTest() {
    state.busy = true; render();
    try {
      const data = await wb.request(`secrets/${encodeURIComponent(state.provider)}/test`, { method: 'POST', body: JSON.stringify({ confirm: true }) });
      state = { ...state, phase: 'saved', busy: false, result: data, error: '' };
      say(data.message);
    } catch (error) { state = { ...state, phase: 'saved', busy: false, error: error.message }; }
    render();
  }

  /**
   * Input: none
   * Output: void
   * Processing: Close the card and forget anything typed.
   */
  function close() {
    box.clear();
    state = { phase: '', provider: '' };
    render();
  }

  host.addEventListener('click', event => {
    const pick = event.target.closest('[data-sb-provider]');
    if (pick) { open(pick.dataset.sbProvider); return; }
    const action = event.target.closest('[data-sb]')?.dataset.sb;
    if (action === 'close') close();
    else if (action === 'save') save();
    else if (action === 'remove') remove();
    else if (action === 'back') { box.clear(); open(''); }
    else if (action === 'replace') { state = { ...state, phase: 'key', configured: true, result: null, error: '' }; render(); field.focus(); }
    else if (action === 'test') { state = { ...state, phase: 'confirm-test', error: '' }; render(); }
    else if (action === 'untest') { state = { ...state, phase: 'saved' }; render(); }
    else if (action === 'run-test') runTest();
  });
  host.addEventListener('keydown', event => { if (event.key === 'Escape') close(); });

  /**
   * Input: event (Event): Enter in the prompt box or a click on its send button
   * Output: void
   * Processing: Take a setup request (or a pasted key) before the chat or the planner sees it: the prompt box is
   *   emptied at once, a pasted key moves into the masked field, and Atlas answers with its card.
   */
  async function intercept(event) {
    const asked = wantsSetup(prompt.value);
    if (!asked) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    prompt.value = '';
    prompt.dispatchEvent(new Event('input'));
    const menu = $('#autocomplete');
    if (menu) menu.hidden = true;
    if (asked.key) {
      field.value = asked.key;  // only into the masked field, never the chat
      say('That looks like an API key, so I kept it out of the chat and moved it into the secure box. Check the provider and click Save key.');
      if (asked.provider) await open(asked.provider);
      else { await open(''); }
      return;
    }
    try {
      const data = await ask({ message: asked.message });
      if (!data || !data.intent) { wb.plan(asked.message); return; }
      say(data.say, asked.message);
      show(data.card);
    } catch (error) { say(error.message, asked.message); }
  }
  // Capture phase and loaded before agent-chat.js, so this runs before the chat routes the prompt.
  doc.addEventListener('keydown', e => {
    if (e.target === prompt && e.key === 'Enter' && !e.shiftKey && !e.isComposing) intercept(e);
  }, true);
  doc.addEventListener('click', e => { if (e.target.closest && e.target.closest('#send-prompt')) intercept(e); }, true);
  root.PlovaneSecretBox.open = open;
  root.PlovaneSecretBox.close = close;
  decorateProvidersButton($('.top-right button[data-action="account"]'));
})();
