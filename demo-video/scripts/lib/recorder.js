// Films shots: one clip per shot, from Chrome's screencast (timestamped JPEG
// frames), encoded with the system ffmpeg. The screencast runs all the time, but
// frames are kept only while a shot is rolling.
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

// Chrome's JPEG frames are full-range BT.601. Convert to what players assume for
// video and say so in the file: left as they are, light greys play as white.
const COLOURS = 'in_range=full:in_color_matrix=bt601:out_range=limited:out_color_matrix=bt709,format=yuv420p,' +
  'setparams=range=limited:colorspace=bt709:color_primaries=bt709:color_trc=bt709';
const TAGS = ['-color_range', 'tv', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709'];

function encoderArgs() {
  const have = execFileSync('ffmpeg', ['-hide_banner', '-encoders'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] });
  if (/\blibx264\b/.test(have)) return ['-c:v', 'libx264', '-crf', '16', '-preset', 'medium'];
  if (/\blibopenh264\b/.test(have)) return ['-c:v', 'libopenh264', '-b:v', '12M', '-maxrate', '16M'];
  throw new Error('ffmpeg has neither libx264 nor libopenh264');
}

async function startCamera(page, dir, { width, height }) {
  const enc = encoderArgs(); // fail before filming, not after it
  fs.rmSync(dir, { recursive: true, force: true });
  const cdp = await page.context().newCDPSession(page);
  const now = () => Date.now() / 1000;
  let last = null, shot = null;
  const keep = (data, t) => {
    const file = `${String(shot.frames.length).padStart(6, '0')}.jpg`;
    fs.writeFileSync(path.join(shot.dir, file), Buffer.from(data, 'base64'));
    shot.frames.push({ file, t: Math.max(0, t - shot.start - shot.skipped) });
  };
  cdp.on('Page.screencastFrame', ({ data, metadata, sessionId }) => {
    last = data;
    if (shot && !shot.pausedAt && metadata.timestamp > shot.start) keep(data, metadata.timestamp);
    cdp.send('Page.screencastFrameAck', { sessionId }).catch(() => {});
  });
  await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 92, maxWidth: width, maxHeight: height, everyNthFrame: 1 });
  for (let i = 0; !last; i++) {
    if (i > 100) throw new Error('no screencast frames after 10 s');
    await page.mouse.move(959 + (i % 2), 540); // a static page emits no frame until something changes
    await page.waitForTimeout(100);
  }
  const camera = {
    roll(id) { // calling it again restarts the shot
      shot = { id, dir: path.join(dir, id), frames: [], start: now(), skipped: 0, pausedAt: 0 };
      fs.rmSync(shot.dir, { recursive: true, force: true });
      fs.mkdirSync(shot.dir, { recursive: true });
      keep(last, shot.start);
    },
    get rolling() { return !!shot; },
    pause() { if (shot && !shot.pausedAt) shot.pausedAt = now(); },
    async resume() {
      if (!shot || !shot.pausedAt) return;
      await page.waitForTimeout(150); // let the last frame of the new state arrive
      shot.skipped += now() - shot.pausedAt; shot.pausedAt = 0;
      keep(last, now());
    },
    time: () => now() - shot.start - shot.skipped,
    cut() { const s = { ...shot, seconds: camera.time() }; shot = null; return s; },
    encode({ dir: d, frames, seconds }, out) {
      const lines = ['ffconcat version 1.0'];
      const add = (f, secs) => lines.push(`file '${f.file}'`, `duration ${Math.max(0.001, secs).toFixed(4)}`);
      frames.slice(0, -1).forEach((f, i) => add(f, frames[i + 1].t - f.t));
      // ffmpeg ignores the last entry's duration, so hold a static ending with short repeats.
      const end = frames[frames.length - 1];
      for (let t = end.t; t < seconds; t += 0.1) add(end, 0.1);
      const list = path.join(d, 'frames.ffconcat');
      fs.writeFileSync(list, lines.join('\n'));
      // -fps_mode cfr keeps real time here; the fps filter stretched the video.
      execFileSync('ffmpeg', ['-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', list, '-fps_mode', 'cfr', '-r', '30',
        '-vf', `scale=${width}:${height}:flags=lanczos:${COLOURS}`, ...enc, ...TAGS, out], { stdio: 'inherit' });
      const length = Number(execFileSync('ffprobe', ['-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', out], { encoding: 'utf8' }));
      if (!(length > 0)) throw new Error(`ffmpeg wrote no usable clip: ${out}`);
      fs.rmSync(d, { recursive: true, force: true });
      return length;
    },
  };
  return camera;
}
module.exports = { startCamera };
