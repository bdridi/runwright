const { chromium } = require('playwright-core');
(async () => { const b = await chromium.launch(); const p = await (await b.newContext({ viewport: { width: 1200, height: 630 } })).newPage();
  await p.goto('file://' + __dirname + '/og.html'); await p.evaluate(() => document.fonts.ready); await p.waitForTimeout(800);
  await p.screenshot({ path: __dirname + '/../img/og.jpg', type: 'jpeg', quality: 86 }); await b.close(); })();
