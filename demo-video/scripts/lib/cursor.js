// A visible cursor for headless recordings: Chrome draws none, so viewers would
// see buttons press themselves. An arrow follows the real mouse events, clicks
// ripple, and rehearsals can ring whatever the narration points at.
const INIT = () => {
  const KEY = '__demoCursor';
  const install = () => {
    if (window !== window.top || document.getElementById(KEY)) return;
    // A constructed stylesheet in a shadow root: it works under a strict
    // Content-Security-Policy, which blocks <style>, and the page can't replace it.
    const host = document.createElement('div');
    host.id = KEY;
    const root = host.attachShadow({ mode: 'open' }), sheet = new CSSStyleSheet();
    sheet.replaceSync(`
      .${KEY}{position:fixed;left:0;top:0;width:28px;height:28px;z-index:2147483647;pointer-events:none;
        transform:translate(-3px,-2px);filter:drop-shadow(0 1px 2px rgba(0,0,0,.45))}
      .${KEY}-ripple{position:fixed;z-index:2147483646;pointer-events:none;width:14px;height:14px;margin:-7px 0 0 -7px;
        border-radius:50%;border:3px solid rgba(0,102,204,.9);animation:${KEY}-r .55s ease-out forwards}
      @keyframes ${KEY}-r{from{transform:scale(.6);opacity:1}to{transform:scale(3.2);opacity:0}}
      .${KEY}-ring{position:fixed;z-index:2147483645;pointer-events:none;border:3px solid #f0ab00;border-radius:8px;
        box-shadow:0 0 0 4px rgba(240,171,0,.25)}`);
    root.adoptedStyleSheets = [sheet];
    // Built without innerHTML, which a page can forbid too (Trusted Types).
    const svg = (tag, attrs) => { const e = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const k in attrs) e.setAttribute(k, attrs[k]); return e; };
    const c = document.createElement('div'), arrow = svg('svg', { viewBox: '0 0 24 24', width: 28, height: 28 });
    c.className = KEY;
    arrow.append(svg('path', { d: 'M3 2l7.5 19 2.6-7.6L21 11z', fill: '#fff', stroke: '#111', 'stroke-width': 1.6, 'stroke-linejoin': 'round' }));
    c.append(arrow);
    root.append(c);
    document.documentElement.appendChild(host);
    const put = (x, y) => { c.style.left = x + 'px'; c.style.top = y + 'px'; };
    // Kept across page loads so the arrow doesn't jump on navigation.
    put(...JSON.parse(sessionStorage.getItem(KEY) || '[960,540]'));
    addEventListener('mousemove', e => { put(e.clientX, e.clientY); sessionStorage.setItem(KEY, JSON.stringify([e.clientX, e.clientY])); }, true);
    addEventListener('mousedown', e => {
      const r = document.createElement('div'); r.className = `${KEY}-ripple`;
      r.style.left = e.clientX + 'px'; r.style.top = e.clientY + 'px';
      root.append(r); setTimeout(() => r.remove(), 700);
    }, true);
    window.__demoRing = (b, ms) => {
      const r = document.createElement('div'); r.className = `${KEY}-ring`;
      Object.assign(r.style, { left: b.x - 6 + 'px', top: b.y - 6 + 'px', width: b.width + 12 + 'px', height: b.height + 12 + 'px' });
      root.append(r); setTimeout(() => r.remove(), ms);
    };
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', install); else install();
};

let pos = [960, 540];
async function glide(page, x, y) {
  const [x0, y0] = pos;
  const dist = Math.hypot(x - x0, y - y0);
  const steps = Math.max(6, Math.min(40, Math.round(dist / 20)));
  for (let i = 1; i <= steps; i++) {
    const t = i / steps, e = t * t * (3 - 2 * t); // ease in and out
    await page.mouse.move(x0 + (x - x0) * e, y0 + (y - y0) * e);
    await page.waitForTimeout(12);
  }
  pos = [x, y];
}
async function moveTo(page, locator, timeout = 30000) {
  await locator.waitFor({ state: 'visible', timeout });
  await locator.scrollIntoViewIfNeeded({ timeout });
  const b = await locator.boundingBox();
  if (!b) throw new Error('element has no box: ' + locator);
  await glide(page, b.x + b.width / 2, b.y + b.height / 2);
  return b;
}
module.exports = { installCursor: ctx => ctx.addInitScript(INIT), moveTo };
