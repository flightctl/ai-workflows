#!/usr/bin/env node
// Look at one page: saves a screenshot and prints its visible controls, so
// selectors come from the real UI.
//   node probe.js <workspace> <path> [shot-name] [--eval "await page.getByRole(...).click()"]
const path = require('path');
const { openSession, fail } = require('./lib/session');

(async () => {
  const args = process.argv.slice(2);
  const i = args.indexOf('--eval');
  const code = i >= 0 ? args.splice(i, 2)[1] : null;
  const [wsArg, target, name = 'probe'] = args;
  if (!wsArg || !target) fail('usage: probe.js <workspace> <path> [shot-name] [--eval "<js using page>"]');
  const ws = path.resolve(wsArg);
  const { browser, page, url } = await openSession(ws);
  try {
    await page.goto(url(target), { waitUntil: 'load' });
    await page.waitForTimeout(1500);
    if (code) { await new Function('page', `return (async () => { ${code} })()`)(page); await page.waitForTimeout(1000); }
  } catch (e) { console.error('probe action failed: ' + e.message); process.exitCode = 1; }
  const shot = path.join(ws, 'shots', `${name}.png`);
  await page.screenshot({ path: shot });
  const controls = await page.evaluate(() => [...document.querySelectorAll('a,button,input,textarea,select,[role=tab],[role=menuitem],[role=option],[role=dialog],label,h1,h2,h3')]
    .filter(e => { const r = e.getBoundingClientRect(); return r.width && r.height; })
    .map(e => {
      const t = (e.getAttribute('aria-label') || e.innerText || e.placeholder || '').trim().replace(/\s+/g, ' ').slice(0, 70);
      const at = ['id', 'name', 'type', 'role', 'data-testid', 'href'].map(a => e.getAttribute(a) && `[${a}=${e.getAttribute(a)}]`).filter(Boolean).join('');
      return `${e.tagName.toLowerCase()}${at}${e.disabled ? ' DISABLED' : ''} :: ${t}`;
    }));
  console.log(`url: ${page.url()}\nscreenshot: ${shot}\n${controls.join('\n')}`);
  await browser.close();
})().catch(e => fail(e.stack));
