// Opens the workspace's browser session. playwright-core comes from the
// workspace, so the skill directory stays free of node_modules.
const fs = require('fs');
const os = require('os');
const path = require('path');
const { createRequire } = require('module');
const { installCursor } = require('./cursor');

const fail = msg => { console.error(msg); process.exit(1); };
const readJson = (f, hint) => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { return fail(`cannot read ${f}: ${e.message}${hint ? '\n' + hint : ''}`); } };

// Credentials: the environment wins, then config.credentialsFile (KEY=value lines).
function credentials(config, ws) {
  if (!config.credentialsFile) return process.env;
  const file = config.credentialsFile.replace(/^~(?=\/)/, os.homedir());
  const outside = 'credentialsFile must be an absolute or ~/ path outside the workspace';
  if (!path.isAbsolute(file)) fail(outside);
  if (!fs.existsSync(file)) fail(`credentials file not found: ${file}`);
  if (fs.realpathSync(file).startsWith(fs.realpathSync(ws) + path.sep)) fail(outside); // also through a symlink
  if (fs.statSync(file).mode & 0o077) fail(`others can read ${file}: chmod 600 it`);
  const vars = fs.readFileSync(file, 'utf8').split('\n').map(l => l.match(/^\s*(\w+)=(.*?)\s*$/)).filter(Boolean).map(m => [m[1], m[2]]);
  return { ...Object.fromEntries(vars), ...process.env };
}

async function openSession(ws, { fresh = false } = {}) {
  const config = readJson(path.join(ws, 'demo.config.json'), 'create the workspace with init.sh');
  const { chromium } = createRequire(path.join(ws, 'package.json'))('playwright-core');
  const env = credentials(config, ws);
  const demo = require(path.join(ws, 'steps.js'));
  const authFile = path.join(ws, 'auth.json');
  const viewport = config.viewport || { width: 1920, height: 1080 };
  const browser = await chromium.launch(config.browserPath ? { executablePath: config.browserPath } : { channel: 'chrome' });
  const ctx = await browser.newContext({ viewport, acceptDownloads: true, ignoreHTTPSErrors: !!config.ignoreHTTPSErrors,
    storageState: !fresh && fs.existsSync(authFile) ? authFile : undefined });
  await installCursor(ctx);
  const page = await ctx.newPage();
  const url = p => new URL(p, config.baseUrl).toString();
  await page.goto(url(config.startPath || '/'), { waitUntil: 'load' });
  if (demo.login) {
    await demo.login({ page, config, env, url });
    await ctx.storageState({ path: authFile });
    fs.chmodSync(authFile, 0o600);
  }
  return { browser, ctx, page, config, demo, url, viewport };
}
module.exports = { openSession, fail, readJson };
