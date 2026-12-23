"""Run with: python3 -m unittest discover demo-video/tests"""
import hashlib, io, json, os, shutil, signal, subprocess, sys, tempfile, threading, time, unittest, wave
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from demo import SCRIPTS
from test_run import BROWSER

FAST = {**os.environ, "DEMO_PROGRESS_SECONDS": "0.3"}


class ProgressLog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name)

    def log(self):
        return (self.ws / "out/progress.log").read_text()

    def python(self, body):
        code = f"import sys, time; sys.path.insert(0, {str(SCRIPTS)!r})\nfrom progress import Progress\nwith Progress({str(self.ws)!r}, 'work') as p:\n    " + body.replace("\n", "\n    ")
        return subprocess.Popen([sys.executable, "-B", "-c", code], env=FAST, stderr=subprocess.DEVNULL)

    def test_a_step_counts_its_items_and_corrects_the_time_left(self):
        # Expected 600 s, but the first item took a fraction of its share.
        self.python("p.plan({'a': 300, 'b': 300}, measured=True)\np.start('a')\np.finish('a')\np.start('b')\np.finish('b')").wait()
        self.assertRegex(self.log(), r"\[1/2\] a, about 10 min left\n.*\[2/2\] b, (about [0-4] min|under a minute) left\n.*done in 0 s\n$")

    def test_no_time_left_is_claimed_before_there_is_anything_to_go_by(self):
        self.python("p.plan({'a': 1, 'b': 1})\np.start('a')").wait()
        self.assertRegex(self.log(), r"\[1/2\] a\n")

    def test_a_silent_stretch_and_a_kill_are_visible(self):
        p = self.python("p.plan({'a': 1})\np.start('a')\ntime.sleep(60)")
        time.sleep(1.5)
        p.send_signal(signal.SIGTERM)
        self.assertEqual(p.wait(5), -signal.SIGTERM)
        self.assertIn("[1/1] a, still working", self.log())
        self.assertRegex(self.log(), r"stopped after \d s\n$")

    def test_a_failure_is_the_last_line_with_its_reason(self):
        self.python("p.stage('x')\nsys.exit('no such voice')").wait()
        self.assertRegex(self.log(), r"FAILED after 0 s: no such voice\n$")

    def test_nothing_to_do_writes_nothing(self):
        self.python("p.plan({})").wait()
        self.assertFalse((self.ws / "out/progress.log").exists())

    def test_the_reset_template_reports_its_steps_and_its_end(self):
        shutil.copy(SCRIPTS.parent / "templates/reset.sh", self.ws)
        self.assertEqual(subprocess.run(["bash", str(self.ws / "reset.sh")], capture_output=True).returncode, 1)
        self.assertRegex(self.log(), r"^\d\d:\d\d:\d\d  reset       \[1/1\] clearing.*\n.*FAILED after \d s: exit code 1\n$")
        text = (self.ws / "reset.sh").read_text()
        (self.ws / "reset.sh").write_text(text[:text.index('echo "reset.sh is still')])
        subprocess.run(["bash", str(self.ws / "reset.sh")], check=True, capture_output=True)
        self.assertRegex(self.log(), r"done in \d s\n$")

    def rehearse(self, steps):
        for d in ("build", "shots", "node_modules/playwright-core"):
            (self.ws / d).mkdir(parents=True, exist_ok=True)
        for name, text in {"node_modules/playwright-core/index.js": BROWSER.replace("waitFor: async () => {", "toString: () => l, waitFor: async () => {").replace("waitFor: async () => {", "waitFor: async () => { if (l === 'slow') await new Promise(r => setTimeout(r, 1000));"),
                           "steps.js": steps, "script.md": "", "build/script.sha1": hashlib.sha1(b"").hexdigest(), "package.json": "{}", "demo.config.json": '{"baseUrl": "http://shop.test"}',
                           "build/shots.json": json.dumps({"1.0": {"sys": 1}, "1.1": {"sys": 1}})}.items():
            (self.ws / name).write_text(text)
        return subprocess.Popen(["node", str(SCRIPTS / "run.js"), str(self.ws), "--dry"], env=FAST, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def test_a_rehearsal_names_what_it_waits_for_and_remembers_the_times(self):
        steps = "exports.shots = { '1.0': async d => { await d.waitFor('slow'); }, '1.1': async d => {} };"
        self.assertEqual(self.rehearse(steps).wait(), 0)
        self.assertRegex(self.log(), r"rehearse    starting the browser.*\n.*\[1/2\] 1\.0\n(.*waiting for slow, [01] s of at most 120 s\n)+(.*still working\n)*.*\[2/2\] 1\.1, under a minute left\n(.*still working\n)*.*done in \d s\n$")
        self.assertGreaterEqual(json.loads((self.ws / "out/shot-times.json").read_text())["1.0"]["waited"], 0.99)  # timers may fire a millisecond early

    def test_a_failed_and_a_stopped_rehearsal_say_so(self):
        self.assertEqual(self.rehearse("exports.shots = { '1.0': async d => { await d.check('missing'); }, '1.1': async d => {} };").wait(), 1)
        self.assertRegex(self.log(), r"FAILED after \d s: 1\.0 FAILED: not on screen: missing.*\n$")
        p = self.rehearse("exports.shots = { '1.0': async d => { await d.sleep(60000); }, '1.1': async d => {} };")
        time.sleep(1.5)
        p.terminate()
        self.assertEqual(p.wait(5), 143)
        self.assertRegex(self.log(), r"stopped after \d s\n$")

    def test_voice_goes_on_after_a_failed_clip_and_then_knows_its_speed(self):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setparams((1, 2, 8000, 0, "NONE", ""))
            w.writeframes(b"\x00\x20" * 8000)

        class Voicebox(BaseHTTPRequestHandler):
            def reply(self, data):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(data if isinstance(data, bytes) else json.dumps(data).encode())

            def do_GET(self):
                self.reply([{"id": 1, "name": "Me"}] if self.path == "/profiles" else buf.getvalue() if "export" in self.path
                           else {"models": [{"engine": "qwen", "model_name": "q-1B", "downloaded": True}]})

            def do_POST(self):
                time.sleep(0.2)
                body = self.rfile.read(int(self.headers["Content-Length"]))
                self.reply({"text": "hello"} if self.path == "/transcribe" else {"id": 1, "status": "failed" if b"bad" in body else "completed", "error": "out of memory"})

            def log_message(self, *_):
                pass

        server = HTTPServer(("127.0.0.1", 0), Voicebox)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        (self.ws / "build").mkdir()
        (self.ws / "demo.config.json").write_text(json.dumps({"voice": {"profile": "Me", "api": f"http://127.0.0.1:{server.server_port}"}}))
        (self.ws / "build/shots.json").write_text(json.dumps({i: {"tts": t, "text": t, "speak": 1} for i, t in (("1.0", "hello"), ("1.1", "bad"), ("1.2", "hello"))}))
        voice = lambda *a: subprocess.run([sys.executable, "-B", str(SCRIPTS / "voice.py"), str(self.ws), *a], env=FAST, capture_output=True).returncode
        self.assertEqual(voice("generate"), 1)
        self.assertRegex(self.log(), r"\[1/3\] 1\.0\n.*\[2/3\] 1\.1.*\n.*1\.1 FAILED: out of memory\n.*\[3/3\] 1\.2.*\n.*FAILED after \d s: failed: 1\.1\n$")
        voice("generate")
        self.assertRegex(self.log(), r"\[1/1\] 1\.1, under a minute left\n")
        self.assertEqual(voice("check", "1.0", "1.2"), 0)
        self.assertRegex(self.log(), r"voice-check \[2/2\] 1\.2.*\n.*voice-check done in \d s\n$")


if __name__ == "__main__":
    unittest.main()
