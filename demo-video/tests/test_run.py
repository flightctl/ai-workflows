"""Run with: python3 -m unittest discover demo-video/tests"""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

RUN = Path(__file__).resolve().parent.parent / "scripts/run.js"
# Just enough of a browser for shots that navigate, wait and check.
BROWSER = """
let url = 'about:blank';
const page = {
  goto: async u => { url = u; }, url: () => url, screenshot: async () => {},
  waitForTimeout: ms => new Promise(r => setTimeout(r, ms)),
  locator: l => ({ first: () => ({ waitFor: async () => { if (l === 'missing') throw new Error('not on screen: ' + l); } }) }),
};
const context = { newPage: async () => page, addInitScript: async () => {} };
exports.chromium = { launch: async () => ({ newContext: async () => context, close: async () => {} }) };
"""
STEPS = """
exports.shots = {
  '1.0': async d => { await d.goto('/orders'); d.vars.order = 'A7'; },
  '1.1': async d => { await d.offCamera(() => d.offCamera(() => d.sleep(1000))); },
  '1.2': async d => { console.log(`at ${d.page.url()} with ${d.vars.order}`); await d.check(process.env.LOOK_FOR || 'h1'); },
};
"""


# A page that never shows what is waited for in time: it appears after 2 s.
RELOADS = """
exports.shots = { '1.0': async d => {
  d.page.reload = async () => {};
  const late = { waitFor: ({ timeout }) => new Promise((ok, no) => timeout < 2000 ? setTimeout(() => no(new Error('timeout')), timeout) : setTimeout(ok, 2000)) };
  await d.waitFor(late, { reload: true, timeout: 1000 });
}, '1.1': async () => {}, '1.2': async () => {} };
"""
CAMERA = """
const jpeg = require('fs').readFileSync(__dirname + '/frame.jpg').toString('base64');
let frame;
const cdp = { on: (_, f) => { frame = f; }, send: async m => { if (m === 'Page.startScreencast') frame({ data: jpeg, metadata: { timestamp: 0 } }); } };
page.mouse = { move: async () => {} };
page.context = () => ({ newCDPSession: async () => cdp });
"""


class DryRun(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name)
        for d in ("build", "shots", "node_modules/playwright-core"):
            (self.ws / d).mkdir(parents=True)
        for name, text in {"node_modules/playwright-core/index.js": BROWSER, "steps.js": STEPS, "script.md": "", "build/script.sha1": hashlib.sha1(b"").hexdigest(), "package.json": "{}",
                           "demo.config.json": json.dumps({"baseUrl": "http://shop.test"}),
                           "build/shots.json": json.dumps({i: {"sys": 1} for i in ("1.0", "1.1", "1.2")})}.items():
            (self.ws / name).write_text(text)

    def dry(self, *args, ok=True, **env):
        return self.go("--dry", *args, ok=ok, **env)

    def go(self, *args, ok=True, **env):
        p = subprocess.run(["node", str(RUN), str(self.ws), *args], env={**os.environ, **env}, capture_output=True, text=True)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def test_a_resumed_run_starts_where_the_previous_shot_ended(self):
        self.dry("--to", "1.1")
        self.assertIn("at http://shop.test/orders with A7", self.dry("--from", "1.2"))

    def test_a_script_with_windows_line_endings_is_the_one_it_was_built_from(self):
        script = self.ws / "script.md"
        script.write_bytes(b"".join(b"### %s Shot\r\n<!--sys=1-->\r\n" % i for i in (b"1.0", b"1.1", b"1.2")))
        self.assertIn("not built from this script.md", self.dry(ok=False))
        subprocess.run([sys.executable, "-B", str(RUN.parent / "build_script.py"), str(self.ws)], check=True, capture_output=True)
        self.dry()

    def test_a_new_full_run_forgets_where_the_old_one_ended(self):
        self.dry()
        self.dry("--to", "1.0")
        self.assertIn("1.1 left no saved state", self.dry("--from", "1.2"))

    def test_waiting_is_reported_apart_from_action_and_nested_waits_count_once(self):
        action, waited = map(float, re.search(r"1\.1 ok \(action (\S+) s, waited (\S+) s", self.dry()).groups())
        self.assertLess(action, 0.5)
        self.assertTrue(0.99 <= waited < 1.5, waited)

    def test_a_shot_that_did_not_reach_its_result_fails_the_run(self):
        self.assertIn("1.2 FAILED: not on screen", self.dry(ok=False, LOOK_FOR="missing"))

    def test_an_option_without_its_value_is_refused(self):
        for args in (["--record", "--only"], ["--dry", "--from"], ["--dry", "--to", "--ring"]):
            self.assertIn("needs a value", self.go(*args, ok=False))

    def test_waiting_with_reloads_stops_at_its_timeout(self):
        (self.ws / "steps.js").write_text(RELOADS)
        self.assertIn("1.0 FAILED: never appeared", self.dry(ok=False))

    def test_credentials_inside_the_workspace_are_refused_also_through_a_link(self):
        (self.ws / "private.env").write_text("DEMO_USER=me\n")
        (self.ws / "private.env").chmod(0o600)
        with tempfile.TemporaryDirectory() as outside:
            link, real = Path(outside) / "link.env", Path(outside) / "real.env"
            link.symlink_to(self.ws / "private.env")
            real.write_text("DEMO_USER=me\n")
            real.chmod(0o600)
            for file, ok in ((link, False), (real, True)):
                (self.ws / "demo.config.json").write_text(json.dumps({"baseUrl": "http://shop.test", "credentialsFile": str(file)}))
                self.assertEqual("outside the workspace" in self.dry(ok=ok), not ok)

    def test_a_reshoot_that_cannot_be_encoded_leaves_the_current_clip(self):
        module = self.ws / "node_modules/playwright-core"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=320x180", "-frames:v", "1", str(module / "frame.jpg")], check=True)
        (module / "index.js").write_text(BROWSER + CAMERA)
        (self.ws / "steps.js").write_text("exports.shots = { '1.0': async d => {}, '1.1': async d => {}, '1.2': async d => {} };")
        self.go("--record", "--to", "1.0")
        clip, manifest = self.ws / "out/shots/1.0.mp4", self.ws / "out/shots/manifest.json"
        before = clip.read_bytes(), manifest.read_text()
        fake = self.ws / "bin"
        fake.mkdir()
        (fake / "ffmpeg").write_text(f'#!/bin/bash\n[[ "$*" == *-encoders* ]] && exec {shutil.which("ffmpeg")} "$@"\nfor out; do :; done; echo broken > "$out"; exit 1\n')
        (fake / "ffmpeg").chmod(0o755)
        self.go("--record", "--to", "1.0", ok=False, PATH=f"{fake}:{os.environ['PATH']}")
        self.assertEqual((clip.read_bytes(), manifest.read_text()), before)
        self.go("--record", "--to", "1.0")
        self.assertEqual((self.ws / "out/shots/1.0.prev.mp4").read_bytes(), before[0])


if __name__ == "__main__":
    unittest.main()
