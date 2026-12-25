/*
Input: Typed commands and terminal actions
Output: Command results, suggestions, and connection status
Processing: Sends commands to the whiteboard API and updates the terminal. A line with an API key in it goes to the secure key box instead
Changed by: Claude Code
Date: 2026-12-25
*/

(() => {
  const API = '/api/v1/whiteboard';
  const output = document.querySelector('#terminal-output');
  const input = document.querySelector('#terminal-input');
  const status = document.querySelector('#connection-status');
  const completions = document.querySelector('#completion-list');
  const history = JSON.parse(sessionStorage.getItem('plovane-cli-history') || '[]');
  let historyIndex = history.length;
  let commands = [];
  let matches = [];
  let matchIndex = -1;
  let pendingConfirmation = null;

  function line(text, kind = '') {
    const element = document.createElement('div');
    element.className = `terminal-line ${kind}`.trim();
    element.textContent = text;
    output.append(element);
    output.scrollTop = output.scrollHeight;
  }

  // The server puts the person's token in the page; every API call needs it.
  // The board's page renews its own when the server is started again (whiteboard.js renewToken), so that one is read first.
  const own = parent === window;  // opened as a page of its own, with no board around it
  const token = () => parent.document.querySelector('meta[name="plovane-token"]')?.content || document.querySelector('meta[name="plovane-token"]')?.content || '';

  /**
   * Input: path (string), options (RequestInit)
   * Output: Promise<object>
   * Processing: Call the whiteboard API with the person token and return the envelope's data. A server started again wants a new token: the board's page fetches it (whiteboard.js renewToken), and the call is made once more. With the server away it says so in the board's words.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function request(path, options) {
    const sent = token();
    let response;
    try { response = await fetch(`${API}/${path}`, {
      ...options,
      headers: { 'Content-Type': 'application/json', ...(token() ? { Authorization: `Bearer ${token()}` } : {}),
        ...(options?.headers || {}) },
    }); } catch (_) { if (own) setStatus(false); throw new Error("Can't reach the whiteboard server. Is it still running? Start it again with: plovane open"); }
    if (own) setStatus(true);
    const envelope = await response.json();
    if (envelope.error?.code === 'UNAUTHENTICATED' && !options?.renewed) {
      if (token() === sent) await (own ? renewToken() : parent.PlovaneWhiteboard?.renewToken?.());
      if (token() !== sent) return request(path, { ...options, renewed: true });
    }
    if (!response.ok || !envelope.ok) {
      throw new Error(envelope.error?.message || `Request failed (${response.status})`);
    }
    return envelope.data;
  }

  /**
   * Input: there (boolean)
   * Output: void
   * Processing: Write in the head whether the server answers.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function setStatus(there) { status.textContent = there ? 'Backend connected' : 'Backend unavailable'; }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: On a page of its own, read the token of a server that was started again from this page's address, as reloading would.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function renewToken() {
    const mine = document.querySelector('meta[name="plovane-token"]');
    try {
      const page = await fetch(location.pathname, { cache: 'no-store' });
      const fresh = new DOMParser().parseFromString(await page.text(), 'text/html').querySelector('meta[name="plovane-token"]')?.content;
      if (mine && fresh) mine.content = fresh;
    } catch (_) { /* the call itself says it cannot be reached */ }
  }

  function updateTheme() {
    try {
      document.body.dataset.theme = parent.document.body.dataset.theme || 'light';
      const colors = getComputedStyle(parent.document.documentElement);
      for (const name of ['accent', 'on-accent']) {
        const color = colors.getPropertyValue(`--${name}`).trim();
        if (color) document.documentElement.style.setProperty(`--terminal-${name}`, color);
      }
    } catch (_) {
      document.body.dataset.theme = 'light';
    }
  }

  let chosen = false;  // a row was picked with the arrow keys, so Enter takes it instead of running what is typed
  function showCompletions() {
    const value = input.value.trimStart();
    matches = value.startsWith('/')
      ? commands.filter(command => command.command.startsWith(value) || command.example.startsWith(value)).slice(0, 8)
      : [];
    matchIndex = matches.length ? 0 : -1;
    chosen = false;
    completions.replaceChildren();
    for (const [index, command] of matches.entries()) {
      const button = document.createElement('button');
      button.type = 'button';
      button.setAttribute('aria-selected', String(index === matchIndex));
      button.append(document.createTextNode(command.command));
      const summary = document.createElement('small');
      summary.textContent = command.summary || '';
      button.append(summary);
      button.addEventListener('click', () => {
        input.value = command.example || command.command;
        completions.hidden = true;
        input.focus();
      });
      completions.append(button);
    }
    completions.hidden = matches.length === 0;
  }

  function selectCompletion(direction) {
    if (!matches.length) return false;
    matchIndex = (matchIndex + direction + matches.length) % matches.length;
    chosen = true;
    [...completions.children].forEach((button, index) => {
      button.setAttribute('aria-selected', String(index === matchIndex));
    });
    completions.children[matchIndex]?.scrollIntoView({ block: 'nearest' });
    return true;
  }

  function useCompletion() {
    if (completions.hidden || matchIndex < 0 || !matches[matchIndex]) return false;
    input.value = (matches[matchIndex].example || matches[matchIndex].command).split(/\s+or\s+(?=\/)/)[0];  // some show two ways to write it
    completions.hidden = true;
    return true;
  }

  function normalizeGitCommand(value) {
    const command = value.trim();
    if (/^git\s+status$/i.test(command)) return '/git status';
    if (/^git\s+pull$/i.test(command)) return '/git sync --pull';
    if (/^git\s+push$/i.test(command)) return '/git sync --push';
    return command;
  }

  async function execute(command, confirm = false) {
    const result = await request('command', {
      method: 'POST',
      body: JSON.stringify({ command, confirm }),
    });
    if (result.status === 'needs_confirmation') return { confirmation: result };
    if (parent.PlovaneWhiteboard?.refresh) await parent.PlovaneWhiteboard.refresh();
    return { result };
  }

  function printResult(result) {
    const display = result?.result ?? result;
    line(typeof display === 'string' ? display : JSON.stringify(display, null, 2));
  }

  async function run(raw) {
    let command = normalizeGitCommand(raw);
    if (!command) return;
    line(`$ ${raw}`, 'command');

    if (pendingConfirmation) {
      const pending = pendingConfirmation;
      pendingConfirmation = null;
      if (/^(y|yes)$/i.test(command)) {
        try {
          printResult(await execute(pending.command, true));
        } catch (error) {
          line(error.message, 'error');
        }
      } else {
        line(/^(n|no)$/i.test(command) ? 'Cancelled.' : 'Confirmation cancelled.');
      }
      return;
    }

    if (command === 'help' || command === '/help') {
      line('Plovane CLI: enter any slash command from the MCP command set.');
      line('Built-ins: /help, clear, history. Git aliases: git status, git pull, git push.');
      line(`${commands.length} backend commands loaded. Use / to browse commands.`);
      return;
    }
    if (command === 'clear') {
      output.replaceChildren();
      return;
    }
    if (command === 'history') {
      history.forEach((entry, index) => line(`${index + 1}  ${entry}`));
      return;
    }
    if (!command.startsWith('/')) {
      line('Unknown command. Use /help, a slash command, or git status/pull/push.', 'error');
      return;
    }

    try {
      const response = await execute(command);
      if (response.confirmation) {
        pendingConfirmation = { command };
        line(JSON.stringify(response.confirmation.preview || response.confirmation, null, 2));
        line(`${response.confirmation.message || 'This command needs confirmation.'} Type y to apply or n to cancel.`, 'muted');
      } else {
        printResult(response.result);
      }
    } catch (error) {
      line(error.message, 'error');
    }
  }

  /**
   * Input: command (string)
   * Output: boolean: whether it held an API key, so it is not run, printed or kept in the history
   * Processing: Move the key to the board's secure key box; without the board around this page, say where a key goes.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function keptKey(command) {
    if (!PlovaneSecretBox.keyIn(command)) return false;
    const moved = parent.PlovaneSecretBox?.takeKey?.(command);
    line(`That looks like an API key, so the line was not run. ${moved ? 'The key is in the secure box now: check the provider there and click Save key.' : 'Add keys on the whiteboard, under AI providers and API keys.'}`, 'muted');
    return true;
  }

  document.querySelector('#terminal-form').addEventListener('submit', async event => {
    event.preventDefault();
    const command = input.value.trim();
    if (!command) return;
    input.value = '';
    completions.hidden = true;
    if (keptKey(command)) return;
    if (!['clear', 'history', 'help', '/help'].includes(command)) {
      history.push(command);
      if (history.length > 100) history.shift();
      sessionStorage.setItem('plovane-cli-history', JSON.stringify(history));
    }
    historyIndex = history.length;
    await run(command);
  });

  /**
   * Input: none
   * Output: void
   * Processing: Close the list of suggested commands. It belongs to what is being typed, so it goes when typing stops: the box loses focus (a press elsewhere here or on the board), or the CLI is closed or opened again.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function closeCompletions() { completions.hidden = true; }

  // A press on a suggestion keeps the focus in the box, so the list is still there for the click that picks it.
  completions.addEventListener('pointerdown', event => event.preventDefault());
  completions.addEventListener('mousedown', event => event.preventDefault());
  input.addEventListener('blur', closeCompletions);
  input.addEventListener('input', showCompletions);
  input.addEventListener('keydown', event => {
    if ((event.key === 'Tab' || (event.key === 'Enter' && chosen)) && useCompletion()) {
      event.preventDefault();
    } else if (event.key === 'ArrowDown' && !completions.hidden) {
      event.preventDefault();
      selectCompletion(1);
    } else if (event.key === 'ArrowUp' && !completions.hidden) {
      event.preventDefault();
      selectCompletion(-1);
    } else if (event.key === 'ArrowUp' && completions.hidden) {
      event.preventDefault();
      if (historyIndex > 0) input.value = history[--historyIndex];
    } else if (event.key === 'ArrowDown' && completions.hidden) {
      event.preventDefault();
      if (historyIndex < history.length - 1) input.value = history[++historyIndex];
      else if (historyIndex < history.length) { historyIndex = history.length; input.value = ''; }
    }
  });
  // Anywhere in this frame, not only in the box: a press on the output leaves the focus outside it.
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    // With no suggestions to close, Escape is for what is open on the board: this frame keeps the key from the page.
    if (completions.hidden) parent.PlovaneWhiteboard?.closeTop?.();
    completions.hidden = true;
  });

  document.querySelector('#clear-terminal').addEventListener('click', () => output.replaceChildren());
  window.addEventListener('message', event => {
    if (event.origin !== location.origin || event.data?.type !== 'plovane-cli-focus') return;
    // The whiteboard sends text to prefill, e.g. "/agent add " (agents are added here, in the CLI).
    if (typeof event.data.text === 'string') input.value = event.data.text;
    closeCompletions();
    input.focus();
  });
  // On the board: follow its theme, its theme color (setAccent in whiteboard.js writes it on <html>) and its CLI button.
  // Opened as a page of its own it would watch itself without end, as updateTheme writes what is watched.
  if (parent !== window) {
    const board = parent.document, themed = new MutationObserver(updateTheme);
    themed.observe(board.body, { attributes: true, attributeFilter: ['data-theme'] });
    themed.observe(board.documentElement, { attributes: true, attributeFilter: ['style'] });
    new MutationObserver(() => { if (!board.body.classList.contains('cli-open')) closeCompletions(); })
      .observe(board.body, { attributes: true, attributeFilter: ['class'] });
    // The board's "Not connected" banner sets a style on <body> when it shows or hides.
    new MutationObserver(showConnection).observe(board.body, { attributes: true, attributeFilter: ['style'] });
  }
  updateTheme();
  if (parent.document.body.classList.contains('cli-open')) input.focus();

  /**
   * Input: none (reads the board's "Not connected" banner)
   * Output: void
   * Processing: Say whether the server is there, as the board does. Commands that could not be loaded are loaded once it is back.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function showConnection() {
    const banner = parent.document.querySelector('#offline-banner'), there = !banner || banner.hidden;
    if (there && !commands.length) load();
    else setStatus(there);
  }

  let loading = false, failed = false;
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Load the commands and greet. While that fails it says why once, and tries again every few seconds.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function load() {
    if (loading || commands.length) return;
    loading = true;
    clearTimeout(load.again);
    try {
      commands = (await request('commands')).commands || [];
      setStatus(true);
      line(`Plovane CLI connected. ${commands.length} commands available. Type /help for usage.`, 'muted');
    } catch (error) {
      setStatus(false);
      if (!failed) {
        line(error.message, 'error');
        line('Start the selected project whiteboard server. The CLI connects by itself when it is there.', 'muted');
      }
      failed = true;
      load.again = setTimeout(load, 4000);
    } finally { loading = false; }
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: On a page of its own nothing else watches the server: ask it every few seconds, while the page is looked at, whether it is there.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function watch() {
    if (document.hidden) return;
    if (!commands.length) return load();
    let there = false;
    try { there = (await fetch('/healthz', { cache: 'no-store' })).ok; } catch (_) { /* it is away */ }
    setStatus(there);
  }
  if (own) {
    setInterval(watch, 4000);
    document.addEventListener('visibilitychange', watch);
  }

  load();
})();
