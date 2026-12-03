// Records the LIVE Plovane whiteboard (Sourish branch server, real Claude API, nothing intercepted).
// usage: node live.js <name> <project_dir> <mode: build|final> ["prompt"]
// Same window for every recording: 1440x900 CSS px at 2x. Slow cursor, 2 s still at start and end.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const [name, project, mode = 'build', prompt = ''] = process.argv.slice(2);
const OUT = `${process.env.WORK || '/tmp/plovane-rec'}/frames_${name}`;
const W = 1440, H = 900, DPR = 2;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const log = [];
const stamp = (what, extra = {}) => { const e = { what, at: new Date().toISOString(), ...extra }; log.push(e); console.log(e.at, what, JSON.stringify(extra)); };

(async () => {
  fs.rmSync(OUT, { recursive: true, force: true }); fs.mkdirSync(OUT, { recursive: true });
  const token = JSON.parse(fs.readFileSync(path.join(project, '.plovane/server.json'))).token;
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: DPR });
  const page = await ctx.newPage();
  page.on('pageerror', e => console.log('PAGEERR', e.message));
  const css = fs.readFileSync(__dirname + '/live.css', 'utf8');
  await page.addInitScript(({ css }) => {
    localStorage.setItem('plovane-theme', 'dark');
    document.addEventListener('DOMContentLoaded', () => {
      const s = document.createElement('style'); s.textContent = css; document.head.append(s);
      const c = document.createElement('div'); c.id = 'cursor';
      c.innerHTML = '<svg width="26" height="30" viewBox="0 0 26 30"><path d="M3 2 L3 24 L8.6 18.8 L12.4 27.4 L16 25.8 L12.3 17.4 L20 17.4 Z" fill="#fff" stroke="#111" stroke-width="1.6" stroke-linejoin="round"/></svg>';
      document.documentElement.append(c);
      addEventListener('mousemove', e => { c.style.transform = `translate(${e.clientX}px, ${e.clientY}px)`; }, true);
    });
  }, { css });

  // Watch the real API traffic (read only) so the report uses what the app itself returned.
  page.on('response', async r => {
    const u = r.url();
    if (/prompt\/(plan|apply)|whiteboard\/build/.test(u)) {
      let body = null; try { body = await r.json(); } catch {}
      stamp('response ' + u.split('/whiteboard/')[1], { status: r.status(), tokens: body?.data?.tokens, library: body?.data?.library_candidates, error: body?.error });
    }
  });

  const cdp = await ctx.newCDPSession(page);
  const frames = []; let n = 0, recording = false;
  cdp.on('Page.screencastFrame', f => {
    cdp.send('Page.screencastFrameAck', { sessionId: f.sessionId }).catch(() => {});
    if (!recording) return;
    const file = path.join(OUT, `f${String(n++).padStart(6, '0')}.jpg`);
    frames.push({ file, t: f.metadata.timestamp });
    fs.writeFile(file, Buffer.from(f.data, 'base64'), () => {});
  });

  let mx = W / 2, my = H / 2;
  const ease = t => t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
  async function move(x, y, ms) {   // slow: at least 900 ms per move
    const d = Math.hypot(x - mx, y - my); ms = ms ?? Math.max(900, Math.min(1600, 500 + d * 0.9));
    const sx = mx, sy = my, t0 = Date.now();
    for (;;) { const k = Math.min(1, (Date.now() - t0) / ms), e = ease(k); await page.mouse.move(sx + (x - sx) * e, sy + (y - sy) * e); if (k >= 1) break; await sleep(8); }
    mx = x; my = y;
  }
  async function center(sel) { const b = await page.locator(sel).first().boundingBox(); return [b.x + b.width / 2, b.y + b.height / 2]; }
  async function click(sel, after = 500) { await move(...await center(sel)); await sleep(350); await page.mouse.down(); await sleep(80); await page.mouse.up(); await sleep(after); }
  async function type(text) { for (const ch of text) { await page.keyboard.type(ch); await sleep(45 + Math.random() * 30); } }
  const tokenText = () => page.locator('#token-count').innerText().catch(() => '');

  await page.goto('http://127.0.0.1:8712/whiteboard');
  await page.waitForSelector('#prompt-input', { timeout: 20000 });
  await page.mouse.move(mx, my); await sleep(2500);
  await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 90, maxWidth: W * DPR, maxHeight: H * DPR, everyNthFrame: 1 });
  recording = true;
  await sleep(2000);                                   // 2 s still at the start

  if (mode === 'build') {
    await click('#prompt-input');
    await type(prompt); await sleep(800);
    stamp('prompt sent', { tokens_shown: await tokenText() });
    await click('#send-prompt', 300);
    // Approve every plan the live planner proposes, until the board stops changing.
    let idleSince = Date.now(), lastSig = '';
    const t0 = Date.now();
    while (Date.now() - t0 < 15 * 60 * 1000) {
      if (await page.locator('[data-action="approve-prompt-plan"]').count()) {
        stamp('plan shown'); await sleep(2500);
        await page.locator('[data-action="approve-prompt-plan"]').first().scrollIntoViewIfNeeded();
        await click('[data-action="approve-prompt-plan"]', 800); stamp('plan approved');
      }
      const sig = await page.evaluate(() => { const b = window.PlovaneWhiteboard?.board?.board; return b ? Object.keys(b.blocks || {}).length + ':' + Object.keys(b.arrows || {}).length : ''; });
      if (sig !== lastSig) { lastSig = sig; idleSince = Date.now(); }
      if (Date.now() - idleSince > 20000 && lastSig) break;   // nothing new for 20 s
      await sleep(1000);
    }
    stamp('build finished', { tokens_shown: await tokenText(), board: lastSig });
    if (process.env.EXPLAIN) {                         // 01_simple: zoom into one block, open "what each line does"
      await page.evaluate(() => window.__explainTarget = null);
      const sel = process.env.EXPLAIN;
      await click(sel, 1600); await sleep(1500);
      await move(...await center('text=What each line does')); await sleep(3000);
    }
  } else {                                             // final: slow zoom out, then hold still 10 s
    await move(W / 2, H / 2 - 40, 1200);
    for (let i = 0; i < 30; i++) { await page.mouse.wheel(0, 40); await sleep(120); }
    await sleep(800);
    await sleep(10000);
  }
  await sleep(2000);                                   // 2 s still at the end
  recording = false;
  await cdp.send('Page.stopScreencast'); await sleep(600);
  fs.writeFileSync(path.join(OUT, 'frames.json'), JSON.stringify(frames));
  fs.writeFileSync(`${process.env.WORK || '/tmp/plovane-rec'}/${name}_log.json`, JSON.stringify(log, null, 1));
  console.log('frames', frames.length);
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
