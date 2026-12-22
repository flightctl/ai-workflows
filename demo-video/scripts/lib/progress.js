// Writes the progress of a step to out/progress.log, in the format described in
// ../progress.py. Without SIGHUP, so that nohup keeps working.
const fs = require('fs');
const path = require('path');

const BEAT = 1000 * (process.env.DEMO_PROGRESS_SECONDS || 15);
const span = s => (s < 90 ? `${s.toFixed(0)} s` : `${(s / 60).toFixed(0)} min`);
const oneLine = (s, max = 300) => String(s).replace(/\s+/g, ' ').trim().slice(0, max);

function progress(ws, name) {
  const log = path.join(ws, 'out/progress.log');
  fs.mkdirSync(path.dirname(log), { recursive: true });
  const t0 = Date.now();
  let last = t0, now = '', ended = false, wait = null;
  let sizes = {}, measured = false, planned = t0, finished = 0, started = 0;
  const write = text => {
    last = Date.now();
    fs.appendFileSync(log, `${new Date().toTimeString().slice(0, 8)}  ${name.padEnd(11)} ${text}\n`);
  };
  const left = () => {
    const total = Object.values(sizes).reduce((a, b) => a + b, 0), spent = (Date.now() - planned) / 1000;
    if (!total || !(measured || finished)) return '';
    const prior = measured ? total / 10 : 0; // see progress.py
    const s = (total - finished) * (spent + prior) / (finished + prior);
    return s < 60 ? ', under a minute left' : `, about ${(s / 60).toFixed(0)} min left`;
  };
  const timer = setInterval(() => {
    if (Date.now() - last < BEAT) return;
    const secs = t => `${Math.round(t / 1000)} s`;
    write(`${now}, ` + (wait ? `waiting for ${wait.what}, ${secs(Date.now() - wait.since)} of at most ${secs(wait.limit)}` : 'still working'));
  }, BEAT / 5);
  timer.unref();
  const end = (how, why = '') => {
    if (ended) return;
    ended = true;
    clearInterval(timer);
    write(`${how} ${span((Date.now() - t0) / 1000)}${why && ': ' + oneLine(why)}`);
  };
  // However the process ends, the log says so.
  const onExit = code => (code > 128 ? end('stopped after') : end('FAILED after', `exit code ${code}`));
  process.on('exit', onExit);
  if (!process.listenerCount('SIGTERM')) for (const [s, n] of [['SIGINT', 2], ['SIGTERM', 15]]) process.on(s, () => process.exit(128 + n));
  return {
    stage(text) { now = text; write(text); },
    // { item: expected seconds }; with measured false, any size that grows with the time.
    plan(s, isMeasured) { sizes = s; measured = isMeasured; planned = Date.now(); },
    start(item) { now = `[${++started}/${Object.keys(sizes).length}] ${item}`; write(now + left()); },
    finish(item) { finished += sizes[item]; },
    // Names what a silent stretch is waiting for.
    async waiting(what, limit, fn) {
      const outer = wait;
      wait = { what: oneLine(what, 100), limit, since: Date.now() };
      try { return await fn(); } finally { wait = outer; }
    },
    done: () => end('done in'),
    fail: why => end('FAILED after', why),
  };
}
module.exports = { progress };
