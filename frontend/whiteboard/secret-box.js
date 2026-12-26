/*
Input: Prompts to Atlas such as "set up my agents" or "connect Claude", an API key in any prompt, command, dialog or field, clicks in the key card
Output: Atlas's short line in the chat, then an app-drawn card: choose a provider (with how the agents work, which
  scrolls), the secure (masked) key box, the saved confirmation (…last 4) with replace, remove (shown "Removed" at once)
  and an opt-in connection test; a key icon for the AI providers button (iconFor, decorateProvidersButton)
Processing: Catches setup requests before the chat sends them (capture phase, loaded before agent-chat.js), asks the
  server for Atlas's answer (POST atlas/setup, no model call), and sends a typed key only to PUT secrets/<provider>
  on this local server. The key never enters the chat, the prompt history, the page's HTML, or any other request.
Changed by: Claude Code
Date: 2026-12-25
*/
(() => {
  const root = typeof window !== 'undefined' ? window : globalThis;
  const LABELS = { anthropic: 'Claude', openai: 'OpenAI', deepseek: 'DeepSeek' };
  const ORDER = ['anthropic', 'openai', 'deepseek'];
  // The rules of backend/whiteboard/secret_store.py (a setup request, or something that looks like a key), held to
  // requests about the AI itself: only words like "my" or "a new" may stand before what is set up, and nothing that
  // makes it part of the project may follow ("add API key checks to the login route" is work, not setup).
  const FILL = '(?:(?:my|the|this|a|an|your|our|own|some|new|old|current|two|three|first|second|next|another|other|all|of|up|to|with|plovane|coding|ai|api|claude|anthropic|openai|chatgpt|gpt|deepseek)(?:\'s)?\\s+)*';
  const ENDS = '(?=\\s*(?:$|[.,;:!?)]|(?:please|now|here|again|first|so|and|then|account)\\b|(?:for|with|using|to|from)\\s+(?:(?:my|the|this|your)\\s+)?(?:agents?|ai|atlas|plovane|me|it|project|whiteboard|board|claude|anthropic|openai|chatgpt|gpt|deepseek)\\b))';
  // "with my own key", "to a new one"; "an agent for the backend" is still about the agent, when nothing more is asked of it.
  const STOP = '(?=\\s*(?:$|[.,;:!?)]|(?:please|now|here|again|first|so|and|then)\\b))';
  const WITH_KEY = `(?=\\s+(?:with|using|to|by)\\s+${FILL}(?:(?:different|fresh)\\s+)?(?:api[ -]?)?keys?${STOP})`, NEW_ONE = `(?=\\s+(?:to|with|by|for)\\s+(?:(?:a|the|my)\\s+)?(?:new|different|fresh|another|other|second)\\s+(?:one|(?:api )?key)${STOP}|\\s+(?:to|with|by|for)\\s+another${STOP})`;
  const FOR_WORK = `(?=\\s+for\\s+(?:the|my|our|your|this|each|every)\\s+[\\w-]+(?:\\s+[\\w-]+)?(?:${STOP}|${WITH_KEY}))`;
  // "use my own key", "enter a new key", "replace my key": a key of the person, and nothing after it that makes it part of the project.
  const MY_KEY = `(?:use\\s+(?:my|our)|(?:enter|paste|save)\\s+(?:a|my|the)|(?:change|replace|update|remove|delete|rotate)\\s+my)\\s+(?:(?:own|new|old|current|other|api|claude|anthropic|openai|gpt|deepseek)\\s+)*keys?\\b(?:${STOP}|${NEW_ONE})`;
  const SETUP_A = new RegExp(`\\b(?:(?:set[ -]?up|configure)\\s+${FILL}agents?\\b${FOR_WORK}|(?:set[ -]?up|configure|connect|hook up)\\s+${FILL}(?:claude code|(?:claude|anthropic|openai|chatgpt|gpt|deepseek) api|agents?|ai|llms?|claude|anthropic|openai|chatgpt|gpt|deepseek|(?:ai )?providers?|api[ -]?keys?|keys?)\\b(?:${ENDS}|${WITH_KEY}))`, 'i');
  const SETUP_B = new RegExp(`\\b(?:${MY_KEY}|(?:add|enter|change|replace|update|remove|delete|paste|save|rotate)\\s+${FILL}(?:api[ -]?keys?|(?:claude|anthropic|openai|deepseek|gpt) keys?|keys? for (?:claude|anthropic|openai|deepseek))\\b(?:${ENDS}|${NEW_ONE}))`, 'i');
  // What may stand around the request in its sentence: a greeting, a question or a wish before it, and after a comma or
  // "and" another request about the AI, or words about the person. "Draw a job to remove the API keys" and "add an API
  // key, a user table and a login page" name keys as part of the work, and go to Atlas.
  const LEAD = /^(?:(?:hi|hey|hello|ok|okay|yes|no|so|then|and|but|also|now|first|next|please|just|atlas|plovane|can|could|would|will|should|do|does|must|have|has|had|need|needs|want|wants|like|love|trying|try|going|gonna|wanna|let|let's|lets|me|us|you|i|i'd|i'm|i'll|we|we'd|we'll|it's|is|are|am|it|to|how|where|when|what|which|why|way|time|the|a|best|easiest|there|here|help|show|tell|explain|before|after|because|if|not|never|don't|didn't|can't|how's|again|still|really|and)[\s,]*)*$/i;
  const NEXT = /^(?:$|please\b|thanks?\b|then\b|so\b|now\b|first\b|again\b|here\b|after\b|before\b|because\b|since\b|if\b|when\b|but\b|i\b|i['’]\w+|it\b|we\b|they\b|you\b|how\b|what\b|where\b|why\b|which\b|can\b|could\b|is\b|do\b|don['’]t\b|let\b|help\b|tell\b|show me\b|use\b|ask\b|test\b|check\b|(?:add|enter|paste|save|change|use)\s+(?:(?:my|the|a|an|your)\s+)?keys?\b)/i;
  const WORK = /^(?:please\s+)?(?:add|draw|make|create|build|write|design|sketch|show|put|implement|model|plan|include|give|connect|link|move|rename|delete|remove|generate|refactor|fix|update|change)\b/i;
  const PROVIDER = new RegExp(`^${FILL}(?:agents?|ai|llms?|claude|anthropic|openai|chatgpt|gpt|deepseek|cursor|codex|copilot|gemini|mistral|ollama|providers?|api[ -]?keys?|keys?)\\b\\s*(?=$|[.,;:!?)]|and\\b|please\\b|to\\b|for\\b|with\\b)`, 'i');
  const KEYISH = /\bsk-[A-Za-z0-9_-]{12,}/g;
  // A name such as sk-learn-pipelines-v2: words, short forms (ML, k8s), versions and years, with a number in two of them at most. What follows a provider's own start is a key, however it reads.
  const NAME = /^sk(?=[-_]+[^-_]+[-_])(?:[-_]+(?:[A-Z]?[a-z]{1,14}\d{0,3}|[a-z]{15,24}|[A-Z]{2,5}|[a-z]\d{1,2}[a-z]|[vV]?\d{1,2}[a-z]?|(?:19|20)\d\d))+[-_]*$/, KEY_START = /^sk-(?:ant|proj|live|test|svcacct|admin|or)-/;
  const isName = found => NAME.test(found) && !KEY_START.test(found) && (found.match(/\d+/g) || []).length <= 2;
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
   * Input: text (string)
   * Output: string: the first thing in it that looks like an API key, or ''
   * Processing: Look for a key anywhere in the text, whoever it is for and whatever stands before it. A name made of words (isName) is not one, nor is a file or folder in a path without digits or capitals.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function keyIn(text) {
    const all = String(text || '');
    for (const { 0: found, index } of all.matchAll(KEYISH)) {
      if (isName(found)) continue;
      const inPath = /[\w.]\/$/.test(all.slice(0, index)) || /^(?:\.\w|\/)/.test(all.slice(index + found.length));
      if (!inPath || /[A-Z0-9]/.test(found)) return found;
    }
    return '';
  }

  /**
   * Input: text (string): what was typed in a dialog or field
   * Output: string[]: the API keys in it
   * Processing: As keyIn, but a name goes in many of these fields, so what has no digits or capitals is not one either.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function typedKeys(text) {
    return [...String(text || '').matchAll(KEYISH)].map(m => m[0]).filter(found => /[A-Z0-9]/.test(found) && !isName(found));
  }

  /**
   * Input: text (string), keys (string[])
   * Output: string
   * Processing: The text with those keys taken out.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function without(text, keys) {
    return keys.reduce((rest, key) => rest.replaceAll(key, ''), text).trim();
  }

  /**
   * Input: text (string)
   * Output: boolean
   * Processing: Whether the text asks to set up the AI itself: a setup request that is a sentence's own point, not a part of work to draw or build. Each list item after it (", …" or "and …") must be about the AI or the person too.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function asksSetup(text) {
    return text.split(/(?<=[.!?;\n])\s+/).some(sentence => {
      const at = [SETUP_A.exec(sentence), SETUP_B.exec(sentence)].filter(Boolean).sort((a, b) => a.index - b.index)[0]
      if (!at) return false
      const before = sentence.slice(0, at.index), clause = before.slice(before.search(/[^,:]*$/)).trim()
      if (!LEAD.test(clause) || (WORK.test(before) && !asksSetup(before.replace(/[\s,]+(?:and|then)?\s*$/, '')))) return false
      const after = sentence.slice(at.index + at[0].length).replace(/^\s*(?:account|please|now|here|again|first)\b/i, '')
      return after.split(/\s*,\s*(?:and\b\s*)?|\s+and\s+|^\s*and\s+/i).slice(1)
        .every(item => NEXT.test(item) || PROVIDER.test(item) || new RegExp(`^(?:${SETUP_A.source}|${SETUP_B.source})`, 'i').test(item))
    })
  }

  /**
   * Input: text (string): what the person typed in the prompt box; toAgent (boolean): plain text goes to an agent, as in its own tab
   * Output: object | null: {message, key, provider} for a setup request (key: a pasted key, kept out of the chat), else null
   * Processing: A pasted key is caught first, whoever the message is for and also in a /command. Then strip a /atlas or /whiteboard prefix; other /commands are never setup requests, and neither is a message to an agent.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function wantsSetup(text, toAgent = false) {
    let rest = String(text || '').trim();
    const key = keyIn(rest);
    if (key) return { message: '', key, provider: providerIn(key) || providerIn(rest) };
    const prefixed = rest.match(/^[/@](atlas|whiteboard)\b\s*([\s\S]*)$/i);
    if (prefixed) rest = prefixed[2].trim();
    else if (rest.startsWith('/') || rest.startsWith('@')) return null;
    if ((prefixed || !toAgent) && asksSetup(rest)) return { message: rest, key: '', provider: providerIn(rest) };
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
        <b>${esc(p.label)}</b><small>${p.configured ? `Key saved ${esc(p.masked)}` : p.configured === false ? 'No key yet' : ''}</small></button>`).join('');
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

  root.PlovaneSecretBox = { wantsSetup, keyIn, typedKeys, providerIn, attachMaskedInput, cardHtml, removedState, iconFor, decorateProvidersButton, PROVIDERS_BUTTON_CLASS, LABELS };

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
  let asked = 0;  // counts what was asked of the box, so a late answer never opens a box that was closed or changed since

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
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function show(card) {
    asked++;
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
   * Processing: Open the key box for a provider (from the provider list or another script). When the server does not
   *   answer, a closed box still opens, with the reason, and a key that was pasted waits in it to be saved.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function open(provider) {
    const mine = ++asked;
    try {
      const data = await ask(provider ? { provider } : { message: 'set up my agents' });
      if (mine === asked && data && data.card) show(data.card);
    } catch (error) {
      if (mine !== asked) return;
      if (!state.phase || box.value()) show(provider ? { kind: 'key', provider } : { kind: 'choose_provider', providers: ORDER.map(name => ({ provider: name, label: LABELS[name] })) });
      state.error = error.message;
      render();
    }
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Send the key to this server's secret route (the only request that ever carries it), then confirm with
   *   …last 4. A box closed meanwhile stays closed; the chat says how it ended.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function save() {
    const key = box.value();
    if (!key || state.busy || state.phase !== 'key') { if (!key) { state.error = 'Paste the key first.'; render(); } return; }
    const saving = state;
    state.busy = true; state.error = ''; render();
    try {
      const data = await wb.request(`secrets/${encodeURIComponent(saving.provider)}`, { method: 'PUT', body: JSON.stringify({ key }) });
      markPicker(data.provider, true);
      say(`Key saved for ${LABELS[data.provider]} (${data.masked}). Your agents can use it now. Testing the connection is optional and off unless you click it.`);
      if (state !== saving) return;
      box.clear();
      state = { phase: 'saved', provider: data.provider, masked: data.masked, where: data.where === 'keychain' ? "your Mac's keychain" : 'a private file only you can read' };
    } catch (error) {
      if (state !== saving) { say(`Could not save the ${LABELS[saving.provider]} key: ${error.message}`); return; }
      state.busy = false; state.error = error.message;
    }
    render();
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Remove the provider's key: show "Removed" in the card at once (optimistic), then ask the server; on
   *   an error put the card back as it was, with the message; the chat says it when the box shows something else by then.
   * Changed by: Claude Code
   * Date: 2026-12-25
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
      else say(`Could not remove the ${LABELS[provider]} key: ${error.message}`);
    }
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: The connection test, only after the person confirmed it. A box closed meanwhile stays closed; the chat
   *   says how the test ended.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function runTest() {
    const testing = state;
    state.busy = true; render();
    try {
      const data = await wb.request(`secrets/${encodeURIComponent(testing.provider)}/test`, { method: 'POST', body: JSON.stringify({ confirm: true }) });
      say(data.message);
      if (state !== testing) return;
      state = { ...state, phase: 'saved', busy: false, result: data, error: '' };
    } catch (error) {
      if (state !== testing) { say(`Could not test the ${LABELS[testing.provider]} key: ${error.message}`); return; }
      state = { ...state, phase: 'saved', busy: false, error: error.message };
    }
    render();
  }

  /**
   * Input: none
   * Output: void
   * Processing: Close the card and forget anything typed.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function close() {
    asked++;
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
   * Input: text (string): what was typed in the prompt box, the CLI or a task for an agent
   * Output: boolean: whether it held a key, so the caller sends and shows nothing of it
   * Processing: Move a key into the masked field, say so in the chat without the key, and open the box for its provider.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function takeKey(text) {
    const wanted = wantsSetup(text);
    if (!wanted?.key) return false;
    keepKey(wanted.key, wanted.provider);
    return true;
  }

  /**
   * Input: key (string), provider (string)
   * Output: void
   * Processing: Put a key into the masked field, say so in the chat without the key, and open the box for its provider.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function keepKey(key, provider) {
    field.value = key;  // only into the masked field, never the chat
    say('That looks like an API key, so I kept it out of the chat and moved it into the secure box. Check the provider and click Save key.');
    open(provider);
  }

  /**
   * Input: typed (HTMLElement): a field of a dialog, or a name edited in place, before its text is sent or saved
   * Output: boolean: whether it held a key, so the caller sends and saves nothing
   * Processing: Take every key out of the field, and out of the prompt box it may have come from, and the first one into the secure box, as takeKey does. Open dialogs close, since the box cannot be used behind them.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function takeFrom(typed) {
    const at = 'value' in typed ? 'value' : 'textContent', text = typed[at], keys = typedKeys(text), key = keys[0];
    if (!key) return false;
    typed[at] = without(text, keys);
    typed.dispatchEvent(new Event('input', { bubbles: true }));
    if (keys.some(k => prompt.value.includes(k))) {
      prompt.value = without(prompt.value, keys);
      prompt.dispatchEvent(new Event('input', { bubbles: true }));
    }
    doc.querySelectorAll('dialog[open]').forEach(d => d.close());
    keepKey(key, providerIn(key) || providerIn(text));
    return true;
  }

  /**
   * Input: text (string), was (string: what is saved there already)
   * Output: boolean: whether a key was typed, so the caller saves nothing
   * Processing: For Agent memory and the agent sheets, which cover the secure box and hold unsaved text: say what is wrong and leave the text where it is.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function refuseKey(text, was = '') {
    if (!typedKeys(text).some(key => !was.includes(key))) return false;
    wb.toast('That looks like an API key, so nothing was sent or saved. Take it out of the text; keys go in “AI providers and API keys”.', true);
    return true;
  }

  /**
   * Input: none
   * Output: void
   * Processing: Take a key out of the workspace name this browser kept, from when such a name was saved as typed, and say so.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function dropStoredKey() {
    const stored = root.localStorage.getItem('plovane-workspace-name') || '', keys = typedKeys(stored);
    if (!keys.length) return;
    const rest = without(stored, keys);
    if (rest) root.localStorage.setItem('plovane-workspace-name', rest);
    else root.localStorage.removeItem('plovane-workspace-name');
    $('#workspace-name').textContent = rest || $('.project-name').textContent;
    wb.toast('There was an API key in the workspace name, so I took it out. Keys go in “AI providers and API keys”.', true);
  }

  /**
   * Input: event (Event): Enter in a field of the library, or a click on a button that sends its text
   * Output: void
   * Processing: Keep a key typed in the library's search or folder field from being sent: the library closes and the secure box opens with it.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function interceptLibrary(event) {
    if (![...doc.querySelectorAll('.lib-sheet input')].some(takeFrom)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    root.PlovaneLibrary.close(false);
  }

  /**
   * Input: event (Event): Enter in the prompt box or a click on its send button
   * Output: void
   * Processing: Take a setup request (or a pasted key) before the chat or the planner sees it: the prompt box is
   *   emptied at once, a pasted key moves into the masked field, and Atlas answers with its card. A request the server
   *   does not answer goes back in the prompt box.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function intercept(event) {
    const typed = prompt.value.trim(), wanted = wantsSetup(typed, root.PlovaneChat?.toAgent);
    if (!wanted) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    prompt.value = '';
    prompt.dispatchEvent(new Event('input'));
    const menu = $('#autocomplete');
    if (menu) menu.hidden = true;
    if (takeKey(typed)) return;
    try {
      const data = await ask({ message: wanted.message });
      if (!data || !data.intent) { wb.plan(wanted.message); return; }
      say(data.say, wanted.message);
      show(data.card);
    } catch (error) {
      doc.dispatchEvent(new CustomEvent('plovane:prompt', { detail: { status: 'sent', prompt: wanted.message } }));
      doc.dispatchEvent(new CustomEvent('plovane:prompt', { detail: { status: 'error', text: root.PlovaneChat?.giveBack(typed, error.message) ?? error.message } }));
    }
  }
  // Capture phase and loaded before agent-chat.js, so this runs before the chat routes the prompt.
  doc.addEventListener('keydown', e => {
    if (e.target === prompt && e.key === 'Enter' && !e.shiftKey && !e.isComposing) intercept(e);
  }, true);
  doc.addEventListener('click', e => { if (e.target.closest && e.target.closest('#send-prompt')) intercept(e); }, true);
  doc.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.isComposing && e.target.matches?.('.lib-sheet input')) interceptLibrary(e); }, true);
  doc.addEventListener('click', e => { if (e.target.closest?.('.lib-sheet [data-lib="meaning"], .lib-sheet [data-lib="insert"]')) interceptLibrary(e); }, true);
  dropStoredKey();
  root.PlovaneSecretBox.takeKey = takeKey;  // for the CLI and the task of an AI run
  root.PlovaneSecretBox.takeFrom = takeFrom;
  root.PlovaneSecretBox.refuseKey = refuseKey;
  root.PlovaneSecretBox.open = open;
  root.PlovaneSecretBox.close = close;
  decorateProvidersButton($('.top-right button[data-action="account"]'));
})();
