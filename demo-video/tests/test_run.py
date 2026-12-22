"""Run with: python3 -m unittest discover demo-video/tests"""
import json, os, re, subprocess, tempfile, unittest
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


class DryRun(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name)
        for d in ("build", "shots", "node_modules/playwright-core"):
            (self.ws / d).mkdir(parents=True)
        for name, text in {"node_modules/playwright-core/index.js": BROWSER, "steps.js": STEPS, "script.md": "", "package.json": "{}",
                           "demo.config.json": json.dumps({"baseUrl": "http://shop.test"}),
                           "build/shots.json": json.dumps({i: {"sys": 1} for i in ("1.0", "1.1", "1.2")})}.items():
            (self.ws / name).write_text(text)

    def dry(self, *args, ok=True, **env):
        p = subprocess.run(["node", str(RUN), str(self.ws), "--dry", *args], env={**os.environ, **env}, capture_output=True, text=True)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def test_a_resumed_run_starts_where_the_previous_shot_ended(self):
        self.dry("--to", "1.1")
        self.assertIn("at http://shop.test/orders with A7", self.dry("--from", "1.2"))

    def test_a_new_full_run_forgets_where_the_old_one_ended(self):
        self.dry()
        self.dry("--to", "1.0")
        self.assertIn("1.1 left no saved state", self.dry("--from", "1.2"))

    def test_waiting_is_reported_apart_from_action_and_nested_waits_count_once(self):
        action, waited = map(float, re.search(r"1\.1 ok \(action (\S+) s, waited (\S+) s", self.dry()).groups())
        self.assertLess(action, 0.5)
        self.assertTrue(1 <= waited < 1.5, waited)

    def test_a_shot_that_did_not_reach_its_result_fails_the_run(self):
        self.assertIn("1.2 FAILED: not on screen", self.dry(ok=False, LOOK_FOR="missing"))


if __name__ == "__main__":
    unittest.main()
