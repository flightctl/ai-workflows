"""Run with: python3 -m unittest discover demo-video/tests"""
import json, os, unittest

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

    def test_timings_older_than_the_script_are_refused(self):
        self.d.shot("1.0", "One two.", [("red", 1)], voice=1)
        built = (self.d.ws / "build/shots.json").stat().st_mtime
        os.utime(self.d.ws / "script.md", (built + 5, built + 5))
        for command in (["mix.py"], ["voice.py", "generate"], ["review.py", "--stage", "shots"], ["check.py"]):
            self.assertIn("script.md is newer", self.d.run(*command, ok=False))


if __name__ == "__main__":
    unittest.main()
