const { chromium } = require('playwright-core');
const D = 'http://127.0.0.1:7845/', M = encodeURIComponent(process.argv[2]);
const PAGES = { portfolio: '#/portfolio', overview: '#/factory', run: '#/factory/run/build-9-d210', 'run-repos': '#/factory/run/build-73-3ae2',
  wf: '#/factory/runs', missions: '#/factory/missions/' + M, shipyard: process.argv[3], costs: '#/platform/costs', doctor: '#/platform/clinic' };
(async () => { const b = await chromium.launch();
  for (const [name, hash] of Object.entries(PAGES)) { const c = await b.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: 'light' }); const p = await c.newPage();
    const errs = []; p.on('pageerror', e => errs.push(String(e)));
    await p.goto(D + hash); await p.waitForTimeout(1800); await p.mouse.move(1400, 880);
    await p.screenshot({ path: `${__dirname}/../img/${name}.jpg`, type: 'jpeg', quality: 84 }); console.log(name, hash, errs.length ? errs : 'ok'); await c.close(); }
  await b.close(); })();
