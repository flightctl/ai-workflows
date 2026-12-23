"""Run with: python3 -m unittest discover demo-video/tests"""
import io, json, resource, shutil, subprocess, sys, threading, unittest, wave
from http.server import BaseHTTPRequestHandler, HTTPServer

from demo import SCRIPTS, Demo


class Voicebox(BaseHTTPRequestHandler):
    def reply(self, data):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(data if isinstance(data, bytes) else json.dumps(data).encode())

    def do_GET(self):
        if self.server.broken:
            return self.send_error(503)
        if self.path == "/profiles":
            return self.reply([{"id": "a", "name": "Ann"}, {"id": "b", "name": "Bob"}])
        if "export" not in self.path:
            return self.reply({"models": [{"engine": "qwen", "model_name": "q-1B", "downloaded": True}]})
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setparams((1, 2, 8000, 0, "NONE", ""))
            w.writeframes(self.server.sample * 8000)
        self.reply(buf.getvalue())

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.sample = b"\x00\x30" if b'"profile_id": "b"' in body else b"\x00\x20"  # Bob is louder than Ann
        self.reply({"id": 1, "status": "completed", "text": "Hello there."})

    def log_message(self, *_):
        pass


class EveryClipIsInTheChosenVoice(unittest.TestCase):
    def setUp(self):
        server = HTTPServer(("127.0.0.1", 0), Voicebox)
        server.broken, self.server = False, server
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.api = f"http://127.0.0.1:{server.server_port}"
        self.d = Demo(self)
        self.d.shot("1.0", "Hello there.", [("red", 1)])
        self.d.shot("1.1", "Good bye.", [("green", 1)])
        self.choose(profile="Ann")

    def choose(self, source="voicebox", **voice):
        (self.d.ws / "demo.config.json").write_text(json.dumps({"wordsPerMinute": 120, "voice": {"source": source, "api": self.api, **voice}}))

    def made(self, *args):
        return [l.split()[0] for l in self.d.run("voice.py", "generate", *args).splitlines()]

    def test_after_a_change_of_narrator_the_rest_is_redone_and_the_mix_waits_for_it(self):
        self.assertEqual(self.made(), ["1.0", "1.1"])
        self.assertEqual(self.made(), [])
        self.d.run("mix.py")
        self.choose(profile="Bob")
        self.assertEqual(self.made("1.0"), ["1.0"])
        before = (self.d.ws / "out/final.mp4").stat().st_mtime_ns
        self.assertIn("made with another voice: 1.1\n", self.d.run("mix.py", ok=False))
        self.assertEqual((self.d.ws / "out/final.mp4").stat().st_mtime_ns, before)
        self.assertEqual({i: s["note"] for i, s in self.d.review_page("shots").items()}, {"1.0": "", "1.1": "not in the chosen voice yet"})
        self.assertEqual(self.made(), ["1.1"])
        self.d.run("mix.py")

    def test_a_restored_clip_in_the_old_voice_is_named_and_redone(self):
        self.made()
        self.choose(profile="Bob")
        self.made()
        self.d.run("mix.py")
        final, voice = self.d.ws / "out/final.mp4", self.d.ws / "out/voice"
        before = final.read_bytes()
        shutil.copy(voice / "1.1.prev.wav", voice / "1.1.wav")
        self.assertRegex(self.d.run("mix.py", ok=False), r"file replaced .*: 1\.1\n")
        self.assertEqual(final.read_bytes(), before)
        self.assertEqual({i: s["note"] for i, s in self.d.review_page("shots").items()}, {"1.0": "", "1.1": "voice file replaced, not confirmed yet"})
        self.assertEqual(self.made(), ["1.1"])
        self.d.run("mix.py")

    def test_a_restored_clip_is_kept_once_adopted(self):
        self.made()
        self.d.voice("1.1", 2)
        self.d.voice("1.1", 3)
        self.assertEqual(self.made(), [])
        self.d.run("mix.py")

    def test_naming_the_engine_already_in_use_or_a_new_seed_keeps_the_clips(self):
        self.made()
        self.choose(profile="ann", engine="qwen", modelSize="1B", seed=7)
        self.assertEqual(self.made(), [])
        self.d.run("mix.py")

    def test_generated_clips_are_not_taken_for_the_users_own(self):
        self.made()
        self.choose(source="user")
        self.assertIn("made with another voice: 1.0 1.1", self.d.run("mix.py", ok=False))
        self.assertIn("still the generated clip, not adopted: 1.0 1.1", self.d.run("voice.py", "adopt", ok=False))
        self.assertIn('voice.source is "user"', self.d.run("voice.py", "generate", ok=False))

    def test_an_own_clip_adopted_among_generated_ones_stays_until_the_voice_changes(self):
        self.made()
        self.d.voice("1.1", 2)
        self.assertEqual(self.made(), [])
        self.d.run("mix.py")
        self.choose(profile="Bob")
        self.assertIn("made with another voice: 1.0 1.1", self.d.run("mix.py", ok=False))

    def test_an_adopted_clip_stays_when_the_engine_in_use_is_named(self):
        self.made()
        self.d.voice("1.1", 2)
        self.choose(profile="Ann", engine="qwen", modelSize="1B")
        self.d.run("mix.py")
        self.assertEqual(self.made(), [])

    def test_clips_can_be_adopted_while_voicebox_answers_with_errors(self):
        self.d.voice("1.0", 2)
        self.server.broken = True
        self.assertIn("1.0 2.0 s", self.d.run("voice.py", "adopt", "1.0"))

    def test_adopting_the_same_recording_again_without_voicebox_keeps_its_voice(self):
        self.d.voice("1.0", 2)
        self.d.voice("1.1", 2)
        manifest = self.d.ws / "out/voice/manifest.json"
        voice = lambda: {s: m.get("voice") for s, m in json.loads(manifest.read_text()).items()}
        ann = {"profile": "Ann", "profileId": "a", "engine": "qwen", "modelSize": "1B", "language": "en"}
        self.assertEqual(voice(), {"1.0": ann, "1.1": ann})
        self.server.broken = True
        self.d.run("voice.py", "adopt")
        self.assertEqual(voice(), {"1.0": ann, "1.1": ann})
        self.d.voice("1.0", 3)  # a new recording
        self.assertEqual(voice(), {"1.0": None, "1.1": ann})
        entries = json.loads(manifest.read_text())
        del entries["1.1"]["sha1"]  # as adopted by an older version
        manifest.write_text(json.dumps(entries))
        self.d.run("voice.py", "adopt", "1.1")
        self.assertEqual(voice(), {"1.0": None, "1.1": ann})
        self.choose(profile="Bob")
        self.d.run("voice.py", "adopt", "1.1")
        self.assertEqual(voice(), {"1.0": None, "1.1": None})

    def test_checking_reports_a_missing_clip_after_the_other_ones(self):
        self.made("1.1")
        out = self.d.run("voice.py", "check", ok=False)
        self.assertIn("1.1 match", out)
        self.assertIn("no clip for: 1.0\n", out)

    def test_a_new_default_engine_is_noticed_once_voicebox_was_asked(self):
        self.made()
        chosen = self.d.ws / "out/voice/chosen.json"
        chosen.write_text(json.dumps({**json.loads(chosen.read_text()), "engine": "other"}))
        self.assertIn("made with another voice: 1.0 1.1", self.d.run("mix.py", ok=False))

    def test_a_clip_that_could_not_be_written_leaves_the_current_one(self):
        self.made()
        wav, manifest = self.d.ws / "out/voice/1.0.wav", self.d.ws / "out/voice/manifest.json"
        before = wav.read_bytes(), manifest.read_text()
        p = subprocess.run([sys.executable, "-B", str(SCRIPTS / "voice.py"), str(self.d.ws), "generate", "--force", "1.0"], capture_output=True,
                           preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (8000, 8000)))
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual((wav.read_bytes(), manifest.read_text()), before)


if __name__ == "__main__":
    unittest.main()
