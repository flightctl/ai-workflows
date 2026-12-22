#!/usr/bin/env node
// Can we reach and log in to the UI? Always logs in from scratch, so a saved
// session can't hide a wrong password.   node check-ui.js <workspace>
const path = require('path');
const { openSession, fail } = require('./lib/session');

(async () => {
  if (!process.argv[2]) fail('usage: check-ui.js <workspace>');
  const ws = path.resolve(process.argv[2]);
  const { browser, page, demo, config } = await openSession(ws, { fresh: true });
  const shot = path.join(ws, 'shots', 'check-ui.png');
  let ok = true;
  if (demo.loggedIn) ok = await demo.loggedIn(page).first().waitFor({ state: 'visible', timeout: 15000 }).then(() => true, () => false);
  await page.screenshot({ path: shot });
  console.log(`url: ${page.url()}\nscreenshot: ${shot}`);
  await browser.close();
  if (!ok) fail('UI NOT READY: the page loaded, but exports.loggedIn in steps.js never appeared');
  console.log(demo.loggedIn ? `UI READY: ${config.baseUrl}, logged in` : `UI REACHABLE: ${config.baseUrl}, login not verified (no exports.loggedIn)`);
})().catch(e => {
  const m = e.message.split('\n')[0];
  const hint = /ERR_CERT/.test(m) ? 'untrusted certificate: trust its CA, or set ignoreHTTPSErrors if this is a known self-signed deployment'
    : /NAME_NOT_RESOLVED/.test(m) ? 'this machine cannot resolve the host name: DNS, VPN or /etc/hosts'
    : /REFUSED|TIMED_OUT|UNREACHABLE|Timeout.*goto/i.test(m) ? 'nothing answered: is it running, and is a VPN, tunnel or firewall rule needed?' : '';
  fail(`UI NOT READY: ${m}${hint ? '\n' + hint : ''}`);
});
