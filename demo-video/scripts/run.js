#!/usr/bin/env node
// Goes through the demo's shots in order, because each depends on the state
// before it, and films one clip per shot.
//   node run.js <workspace> --dry                 rehearse: a screenshot per shot
//   node run.js <workspace> --record              film every shot
//   node run.js <workspace> --record --only 3.7,4.2
//        from a clean reset: replay the earlier shots quickly without filming,
//        film only these, and stop after the last one
//   --from <id> / --to <id>   part of the demo, without replay. Reopens the page
//        and d.vars the shot before it left; the product's data must still match
//   --ring                    ring pointed-at elements while filming
const fs = require('fs');
const path = require('path');
const { createHash } = require('crypto');
const { exec, execFileSync } = require('child_process');
const { openSession, fail, readJson } = require('./lib/session');
const { moveTo } = require('./lib/cursor');
const { startCamera } = require('./lib/recorder');
const { progress } = require('./lib/progress');

const args = process.argv.slice(2);
const opt = n => { const i = args.indexOf(n); if (i < 0) return null; const v = args[i + 1]; if (!v || v.startsWith('--')) fail(`${n} needs a value`); return v; };
const DRY = args.includes('--dry'), RECORD = args.includes('--record');
if (!args[0] || args[0].startsWith('--') || DRY === RECORD) fail('usage: run.js <workspace> --dry|--record [--only id,id] [--from id] [--to id] [--ring]');
const ws = path.resolve(args[0]);
const at = (...p) => path.join(ws, ...p);
const RING = DRY || args.includes('--ring');
const misses = [];
let camera = null, step = null; // step: this run in the progress log

// What each shot function receives.
function toolkit({ page, config, url }) {
  const sleep = ms => page.waitForTimeout(ms);
  const loc = l => (typeof l === 'string' ? page.locator(l).first() : l);
  // Time spent waiting, so a slow run shows which shots wait. Nested waits count once.
  let depth = 0;
  const waiting = async fn => {
    const start = Date.now(); depth++;
    try { return await fn(); } finally { if (!--depth) d.waited += Date.now() - start; }
  };
  let hidden = 0;
  const d = {
    waited: 0,
    page, config, url, sleep, vars: {}, fast: true, // fast: rehearsing or replaying, not filming
    downloads: at('downloads'),
    // Film from here: what the shot did so far is preparation the viewer skips.
    roll() { if (camera?.rolling) camera.roll(d.shot); },
    // Do something the viewer doesn't see. The clip jumps from before to after.
    offCamera: fn => waiting(async () => {
      if (!hidden++) camera?.pause();
      try { return await fn(); } finally { if (!--hidden) await camera?.resume(); }
    }),
    async goto(p) { await page.goto(url(p), { waitUntil: 'load' }); await sleep(500); },
    async click(l) {
      const el = loc(l);
      await el.waitFor({ state: 'visible' });
      for (let i = 0; !(await el.isEnabled()); i++) { if (i > 150) throw new Error('still disabled after 30 s: ' + el); await sleep(200); }
      await moveTo(page, el); await sleep(250);
      await page.mouse.down(); await sleep(60); await page.mouse.up(); await sleep(400);
    },
    // Real keystrokes: readable on video, and controlled inputs often ignore fill().
    async type(l, text, { commit } = {}) {
      await d.click(l);
      await page.keyboard.press('ControlOrMeta+A');
      await page.keyboard.type(String(text), { delay: d.fast ? 15 : 55 });
      if (commit) await page.keyboard.press(commit); // 'Tab' for number fields, 'Enter' for chips
      await sleep(300);
    },
    // Move to what the narration names. A miss is reported at the end, not fatal.
    async point(l, ms = 1800) {
      try {
        const b = await moveTo(page, loc(l), 5000);
        if (RING) await page.evaluate(([b, ms]) => window.__demoRing(b, ms), [b, ms]);
        await sleep(d.fast ? 200 : ms);
      } catch { misses.push(`${d.shot}: ${loc(l)}`); }
    },
    async scroll(dy) { for (let i = 0; i < 10; i++) { await page.mouse.wheel(0, dy / 10); await sleep(30); } await sleep(300); },
    // Wait for backend state to show up, off camera. Reload when the UI doesn't
    // update itself.
    waitFor: (l, o) => d.offCamera(() => d.waitOnCamera(l, o)),
    waitOnCamera: (l, { timeout = 120000, reload = false } = {}) => waiting(() => step.waiting(loc(l), timeout, async () => {
      const el = loc(l);
      if (!reload) { await el.waitFor({ state: 'visible', timeout }); return el; }
      const end = Date.now() + timeout;
      const left = () => { const ms = end - Date.now(); if (ms <= 0) throw new Error('never appeared: ' + el); return ms; };
      for (;;) {
        const ms = Math.min(3000, left());
        try { await el.waitFor({ state: 'visible', timeout: ms }); return el; } catch { /* not yet */ }
        try { await page.reload({ waitUntil: 'load', timeout: left() }); } catch (e) { left(); throw e; }
      }
    })),
    // Prove the shot worked: fails the run unless this is on screen within 5 s.
    async check(l) { await loc(l).waitFor({ state: 'visible', timeout: 5000 }); },
    async download(l) {
      const [dl] = await Promise.all([page.waitForEvent('download'), d.click(l)]);
      const file = path.join(d.downloads, dl.suggestedFilename());
      await dl.saveAs(file);
      return file;
    },
    // Run a real command, shown in a terminal window over the page.
    async term(cmd, { cwd = config.terminal?.cwd || ws, timeout = 240000, linger = 2000 } = {}) {
      const run = () => step.waiting(`$ ${cmd}`, timeout, () => new Promise((res, rej) => exec(cmd, { cwd: path.resolve(ws, cwd), timeout },
        (e, so, se) => e ? rej(new Error(`${cmd}: ${(se || e.message).trim().split('\n').pop()}`)) : res(so.trim()))));
      console.log(`   $ ${cmd}`);
      if (d.fast) { const out = await waiting(run); console.log('   ' + out.replace(/\n/g, '\n   ')); return out; }
      const add = (text, color) => page.evaluate(([t, c]) => {
        const s = document.createElement('span'); s.textContent = t; if (c) s.style.color = c;
        document.getElementById('__demoTermBody').appendChild(s);
      }, [text, color]);
      await page.evaluate(title => {
        const w = document.createElement('div'); w.id = '__demoTerm';
        w.style.cssText = 'position:fixed;left:50%;top:50%;transform:translate(-50%,-50%);width:1150px;max-width:90vw;z-index:2147483600;border-radius:10px;overflow:hidden;box-shadow:0 20px 60px rgba(0,0,0,.45);font:24px/1.45 "DejaVu Sans Mono",Menlo,monospace';
        const bar = document.createElement('div'); bar.textContent = title; bar.style.cssText = 'background:#2d2d2d;color:#ccc;font:15px sans-serif;padding:9px 14px';
        const pre = document.createElement('pre'); pre.id = '__demoTermBody'; pre.style.cssText = 'margin:0;background:#1e1e1e;color:#e6e6e6;padding:22px 26px;min-height:230px;white-space:pre-wrap';
        w.append(bar, pre); document.body.appendChild(w);
      }, config.terminal?.title || 'Terminal');
      await add('$ ', '#7ec27e'); await sleep(700);
      for (const ch of cmd) { await add(ch); await sleep(70); }
      await sleep(500); await add('\n');
      const out = await d.offCamera(run);
      console.log('   ' + out.replace(/\n/g, '\n   '));
      await add(out + '\n'); await add('$ ', '#7ec27e'); await sleep(linger);
      await page.evaluate(() => document.getElementById('__demoTerm').remove());
      return out;
    },
  };
  return d;
}

(async () => {
  const plan = readJson(at('build/shots.json'), 'run build_script.py first');
  const built = fs.existsSync(at('build/script.sha1')) && fs.readFileSync(at('build/script.sha1'), 'utf8');
  // Line endings as Python reads them, so that the digest is the one build_script.py wrote.
  const script = fs.readFileSync(at('script.md'), 'utf8').replace(/\r\n?/g, '\n');
  if (built !== createHash('sha1').update(script).digest('hex')) fail('build/shots.json was not built from this script.md: run build_script.py');
  const fns = require(at('steps.js')).shots;
  const ids = Object.keys(plan); // the script decides the order
  const only = opt('--only')?.split(',');
  if (only && (DRY || opt('--from') || opt('--to'))) fail('--only goes with --record alone; it always starts at the first shot');
  const from = opt('--from') || ids[0], to = only ? ids.filter(i => only.includes(i)).pop() : opt('--to') || ids[ids.length - 1];
  for (const i of [...(only || []), from, to]) if (!plan[i]) fail(`no such shot: ${i}`);
  const todo = ids.slice(ids.indexOf(from), ids.indexOf(to) + 1);
  const diff = [...ids.filter(i => !fns[i]).map(i => `${i} has no function in steps.js`), ...Object.keys(fns).filter(i => !plan[i]).map(i => `${i} is not in script.md`)];
  if (diff.length) {
    if (RECORD) fail('script.md and steps.js disagree:\n  ' + diff.join('\n  '));
    console.log('note, script.md and steps.js disagree:\n  ' + diff.join('\n  '));
  }
  const load = f => (fs.existsSync(at(f)) ? readJson(at(f)) : {});
  const manifest = load('out/shots/manifest.json'), voice = load('out/voice/manifest.json');
  const filmed = [], run = new Date().toISOString();

  // How long each shot took last time, for the time left. Rehearsed actions are
  // faster than filmed ones, but both wait equally long.
  const timesFile = at('out/shot-times.json'), times = load('out/shot-times.json');
  const films = id => RECORD && (!only || only.includes(id));
  const spoken = id => (voice[id]?.tts === plan[id].tts ? voice[id].duration : plan[id].speak);
  const expected = id => {
    const t = times[id] || {}, wait = t.waited || 0;
    if (!films(id)) return wait + (t.rehearsed ?? plan[id].sys);
    return wait + (t.filmed ?? Math.max(t.rehearsed || 0, plan[id].sys) + (plan[id].live ? spoken(id) + 3 : 0));
  };
  step = progress(ws, RECORD ? 'film' : 'rehearse');
  step.stage('starting the browser and logging in');

  const s = await openSession(ws);
  const d = toolkit(s);
  // Where each shot left the browser, so --from can start there. Only the shots
  // before this run's first one still describe the current environment.
  const stateFile = at('shots/state.json'), saved = load('shots/state.json'), state = {};
  for (const i of ids.slice(0, ids.indexOf(from))) if (saved[i]) state[i] = saved[i];
  const saveState = () => fs.writeFileSync(stateFile, JSON.stringify(state, null, 1), { mode: 0o600 });
  saveState();
  const before = ids[ids.indexOf(from) - 1];
  if (state[before]) {
    Object.assign(d.vars, state[before].vars);
    await s.page.goto(state[before].url, { waitUntil: 'load' });
    await d.sleep(500);
    console.log(`starting where ${before} ended: ${state[before].url}`);
  } else if (before) console.log(`note: ${before} left no saved state, so ${from} starts on the start page with empty d.vars`);
  if (RECORD) camera = await startCamera(s.page, at('out/capture'), s.viewport);
  const t0 = Date.now(), running = todo.filter(i => fns[i]);
  step.plan(Object.fromEntries(running.map(i => [i, expected(i)])), running.every(i => times[i]));
  let failure = null;
  const waits = [];
  for (const id of todo) {
    if (!fns[id]) continue;
    const film = films(id), start = Date.now();
    step.start(id + (RECORD && !film ? ', not filmed' : ''));
    Object.assign(d, { shot: id, fast: !film, waited: 0 });
    if (film) camera.roll(id);
    try { await fns[id](d); } catch (e) {
      const shot = at('shots', `run-${id}-FAIL.png`);
      await s.page.screenshot({ path: shot }).catch(() => {});
      failure = `${id} FAILED: ${e.message}\nscreenshot: ${shot}`;
      break;
    }
    if (film) {
      const actionEnd = camera.time();
      // Moving content can't be frozen, so film it for as long as the voice needs.
      await d.sleep(plan[id].live ? (spoken(id) + 3) * 1000 : 400);
      filmed.push({ id, actionEnd, ...camera.cut() });
    }
    if (DRY) { await d.sleep(400); await s.page.screenshot({ path: at('shots', `run-${id}.png`) }); }
    try { state[id] = { url: s.page.url(), vars: JSON.parse(JSON.stringify(d.vars)) }; saveState(); } catch (e) { console.log(`note: ${id}: d.vars can't be saved for --from: ${e.message.split('\n')[0]}`); }
    waits.push([id, d.waited / 1000]);
    step.finish(id);
    times[id] = { ...times[id], [film ? 'filmed' : 'rehearsed']: (Date.now() - start - d.waited) / 1000, waited: d.waited / 1000 };
    fs.writeFileSync(timesFile, JSON.stringify(times, null, 1));
    console.log(`${id} ${film ? 'filmed' : DRY ? 'ok' : 'replayed'} (action ${((Date.now() - start - d.waited) / 1000).toFixed(1)} s, waited ${(d.waited / 1000).toFixed(1)} s, planned ${plan[id].sys} s)`);
  }
  await s.browser.close();
  if (failure) step.fail(failure); else step.done();

  // Keep what was filmed even if a later shot failed.
  fs.mkdirSync(at('out/shots'), { recursive: true });
  const edits = load('edits.json');
  const encoding = filmed.length ? progress(ws, 'encode') : null;
  encoding?.plan(Object.fromEntries(filmed.map(f => [f.id, f.seconds])), false);
  for (const f of filmed) {
    encoding.start(f.id);
    const out = at('out/shots', `${f.id}.mp4`), fresh = at('out/shots', `${f.id}.part.mp4`);
    const duration = camera.encode(f, fresh); // the current clip stays until this has worked
    if (fs.existsSync(out)) fs.renameSync(out, at('out/shots', `${f.id}.prev.mp4`));
    fs.renameSync(fresh, out);
    encoding.finish(f.id);
    manifest[f.id] = { duration, actionEnd: Math.min(f.actionEnd, duration), run };
    fs.writeFileSync(at('out/shots/manifest.json'), JSON.stringify(manifest, null, 1));
    if (edits[f.id]?.cut) { delete edits[f.id].cut; fs.writeFileSync(at('edits.json'), JSON.stringify(edits, null, 1)); console.log(`${f.id}: dropped its cuts from edits.json, they were for the old clip`); }
  }
  encoding?.done();
  if (filmed.length) console.log(`filmed ${filmed.length} shots, ${filmed.reduce((n, f) => n + manifest[f.id].duration, 0).toFixed(1)} s, in out/shots`);
  // Where shots of different runs meet, put both sides of the join in one picture.
  if (only) for (let i = 1; i < ids.length; i++) {
    const [a, b] = [ids[i - 1], ids[i]];
    if (!manifest[a] || !manifest[b] || (manifest[a].run === run) === (manifest[b].run === run)) continue;
    const pic = at('shots', `join-${a}-${b}.png`);
    execFileSync('ffmpeg', ['-v', 'error', '-y', '-sseof', '-0.1', '-i', at('out/shots', `${a}.mp4`), '-i', at('out/shots', `${b}.mp4`),
      '-filter_complex', '[0:v]scale=960:-2[a];[1:v]scale=960:-2[b];[a][b]hstack', '-frames:v', '1', pic]);
    console.log(`check the join: ${pic}`);
  }
  console.log(misses.length ? `POINT MISSES (${misses.length}):\n  ${misses.join('\n  ')}` : 'no point misses');
  const total = waits.reduce((n, w) => n + w[1], 0), longest = waits.filter(w => w[1] >= 5).sort((a, b) => b[1] - a[1]).slice(0, 5);
  console.log(`waited ${total.toFixed(0)} s in total${longest.length ? ', longest: ' + longest.map(([i, t]) => `${i} (${t.toFixed(0)} s)`).join(', ') : ''}`);
  if (failure) fail(failure);
  console.log(`done: ${todo.length} shots in ${((Date.now() - t0) / 1000).toFixed(0)} s`);
})().catch(e => { step?.fail(e.message); fail(e.stack); });
