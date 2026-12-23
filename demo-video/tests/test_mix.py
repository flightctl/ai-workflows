"""Run with: python3 -m unittest discover demo-video/tests"""
import json, os, shutil, unittest, unittest.mock

from demo import Demo


class Mix(unittest.TestCase):
    def setUp(self):
        self.d = Demo(self)

    def timeline(self):
        self.d.run("mix.py", "shots")
        return json.loads((self.d.ws / "out/preview/timeline.json").read_text())

    def test_a_live_screen_keeps_its_own_speed_and_moves_until_the_narration_ends(self):
        # 12 s of action, then what the recorder adds for a live shot: the voice plus 3 s.
        self.d.shot("1.0", "One two three four.", [("red", 12), ("green", 4), ("blue", 3)], voice=4, marker="sys=12;after;fast;live")
        manifest = self.d.ws / "out/shots/manifest.json"
        films = json.loads(manifest.read_text())
        films["1.0"]["actionEnd"] = 12
        manifest.write_text(json.dumps(films))
        shot = self.timeline()[0]
        self.assertEqual(shot["parts"], [[0.0, 12, 3], [12, 19, 1.0]])
        self.assertAlmostEqual(shot["narrationStart"], 4.2)
        self.assertEqual([c for c, _ in self.d.check()["1.0"]][-1], "blue")
        self.assertIn("held 0.0", self.d.run("mix.py"))

    def test_a_new_reading_speed_changes_a_silent_shot_and_an_unchanged_one_is_kept(self):
        self.d.config(source="none")
        self.d.shot("1.0", "One two three four five six seven eight.", [("red", 1)])
        key = self.timeline()[0]["key"]
        self.d.run("build_script.py")
        self.assertEqual(self.timeline()[0]["key"], key)
        (self.d.ws / "demo.config.json").write_text(json.dumps({"wordsPerMinute": 60, "voice": {"source": "none"}}))
        self.d.run("build_script.py")
        self.assertNotEqual(self.timeline()[0]["key"], key)

    def test_a_live_shot_too_short_for_its_new_voice_is_named(self):
        self.d.shot("1.0", "One two three four.", [("red", 5)], voice=2, marker="sys=1;live")
        self.assertNotIn("stop moving", self.d.run("mix.py", "shots"))
        self.d.voice("1.0", 8)
        self.assertIn("stop moving before the voice ends, reshoot them: 1.0", self.d.run("mix.py", "shots"))

    def test_a_failed_mix_leaves_the_finished_video(self):
        self.d.shot("1.0", "One two.", [("red", 1)], voice=1)
        self.d.run("mix.py")
        final, before = self.d.ws / "out/final.mp4", (self.d.ws / "out/final.mp4").read_bytes()
        fake = self.d.ws / "bin"
        fake.mkdir()
        (fake / "ffmpeg").write_text(f'#!/bin/bash\n[[ "$*" == *"-f concat"* ]] && exit 1\nexec {shutil.which("ffmpeg")} "$@"\n')
        (fake / "ffmpeg").chmod(0o755)
        with unittest.mock.patch.dict(os.environ, PATH=f"{fake}:{os.environ['PATH']}"):
            self.d.run("mix.py", ok=False)
        self.assertEqual(final.read_bytes(), before)
        self.assertFalse((self.d.ws / "out/final.prev.mp4").exists())

    def test_timings_of_another_script_are_refused_whatever_its_date(self):
        self.d.shot("1.0", "One two.", [("red", 1)], voice=1)
        script = self.d.ws / "script.md"
        script.write_text(script.read_text().replace("One two.", "One three."))
        os.utime(script, (1, 1))
        for command in (["mix.py"], ["voice.py", "generate"], ["review.py", "--stage", "shots"], ["check.py"]):
            self.assertIn("not built from this script.md", self.d.run(*command, ok=False))


if __name__ == "__main__":
    unittest.main()
