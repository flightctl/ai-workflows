// One function per shot id in script.md. Each receives the toolkit `d`:
//   d.page, d.goto(path), d.click(l), d.type(l, text, {commit:'Tab'|'Enter'}),
//   d.point(l), d.scroll(dy), d.waitFor(l, {reload, timeout}), d.download(l),
//   d.term(cmd), d.sleep(ms), d.vars (plain values carried between shots),
//   d.check(l)          fail unless l is on screen: end each shot with it
// What the clip shows: everything from the start of the function, except
//   d.roll()            start the clip here instead
//   d.offCamera(fn)     skip this; d.waitFor and a command's run time are skipped
//   d.waitOnCamera(l)   like d.waitFor, but filmed
// `l` is a Playwright locator or a CSS selector.

// Runs before capture starts, so credentials are never on camera. Must be a
// no-op when the saved session is still valid. Delete it if there is no login.
exports.login = async ({ page, env }) => {
  const user = page.locator('#username');
  if (!(await user.isVisible().catch(() => false))) return;
  if (!env.DEMO_USER || !env.DEMO_PASSWORD) throw new Error('DEMO_USER and DEMO_PASSWORD are not set');
  await user.fill(env.DEMO_USER);
  await page.locator('#password').fill(env.DEMO_PASSWORD);
  await page.locator('button[type=submit]').click();
  await user.waitFor({ state: 'hidden' });
};

// Something only a logged-in user sees; check-ui.js waits for it.
// exports.loggedIn = page => page.getByRole('button', { name: 'User menu' });

exports.shots = {
  '1.0': async d => { await d.goto('/'); await d.check('h1'); },
};
