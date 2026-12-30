// The site's video: a feature shaped live, approved on its issue, then built and merged on the dashboard.
const { chromium } = require('playwright-core');
const { execFileSync } = require('child_process');
const HERE = __dirname, DASH = 'http://127.0.0.1:7843/', REPO = process.env.RW_TREE + ':' + process.env.RW_TREE + '/plugins/runwright', RUN = '#/factory/run/build-58-4c1e';
const stage = n => execFileSync('python3', [HERE + '/story.py', HERE + '/story.db', 'stage', String(n)], { env: { ...process.env, PYTHONPATH: REPO } });
const OVERLAY = () => { const every = setInterval; window.setInterval = (f, ms, ...r) => every(f, ms === 3000 ? 500 : ms, ...r); addEventListener('DOMContentLoaded', () => {
  const c = document.createElement('div');
  c.style.cssText = 'position:fixed;z-index:99999;width:18px;height:18px;margin:-9px 0 0 -9px;border-radius:50%;background:rgba(170,20,90,.35);border:2px solid rgba(170,20,90,.9);pointer-events:none;left:-50px;top:-50px;transition:transform .12s';
  document.body.appendChild(c);
  addEventListener('mousemove', e => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; }, true);
  addEventListener('mousedown', () => { c.style.transform = 'scale(.6)'; }, true); addEventListener('mouseup', () => { c.style.transform = ''; }, true);
  if (location.protocol.startsWith('http')) { const chapter = document.createElement('div'); chapter.textContent = '3 · Watch the run';
    chapter.style.cssText = 'position:fixed;z-index:99998;left:28px;bottom:24px;padding:7px 16px;border-radius:999px;background:#fff;border:1px solid #ddd8cc;font:600 17px -apple-system,sans-serif;color:#0f1b2d;box-shadow:0 6px 18px rgba(15,27,45,.18)'; document.body.appendChild(chapter); } }); };
(async () => {
  stage(0);
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: 'light', recordVideo: { dir: HERE + '/vid', size: { width: 1440, height: 900 } } });
  const page = await context.newPage(); await page.addInitScript(OVERLAY);
  const errors = []; page.on('pageerror', e => errors.push(String(e)));
  const wait = ms => page.waitForTimeout(ms), t0 = Date.now(), marks = [], mark = name => marks.push(`${name} ${((Date.now() - t0) / 1000).toFixed(1)}`);
  const go = async (selector, pause = 1200) => { const target = page.locator(selector).first(); await target.scrollIntoViewIfNeeded(); const box = await target.boundingBox();
    await page.mouse.move(box.x + Math.min(box.width / 2, 70), box.y + box.height / 2, { steps: 24 }); await wait(300); await target.click(); await wait(pause); };
  const scroll = async (by, pause = 700) => { for (let i = 0; i < 20; i++) { await page.mouse.wheel(0, by / 20); await wait(22); } await wait(pause); };
  mark('terminal'); await page.goto('file://' + HERE + '/terminal.html'); await page.waitForFunction(() => document.title === 'done', null, { timeout: 30000 }); await wait(900);
  mark('issue'); await page.goto('file://' + HERE + '/issue.html'); await page.mouse.move(700, 500); await wait(900);
  await go('#status', 500); await go('#ready', 1500); stage(2);
  mark('portfolio'); await page.goto(DASH + '#/portfolio'); await page.mouse.move(700, 450, { steps: 8 }); await wait(1500);
  await go('nav.head a[href^="#/factory"]', 500); await go('a[href="#/factory/runs"]', 1100); mark('runs');
  await go(`a[href="${RUN}"], [data-href="${RUN}"]`, 1500); mark('run page');
  for (const n of [3, 4, 5, 6]) { stage(n); await wait(n === 4 ? 2400 : 1900); mark('stage ' + n); }
  await wait(1600); mark('end');
  await context.close(); await browser.close();
  console.log(marks.join(' | ')); console.log(errors.length ? errors : 'no page error');
})().catch(e => { console.error('FAILED', e.message); process.exit(1); });
