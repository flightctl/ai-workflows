"""Run with: python3 -m unittest discover demo-video/tests"""
import json, os, resource, subprocess, sys, unittest

from demo import SCRIPTS, Demo


class FeedbackThatNeedsNoJudgementIsAppliedByScript(unittest.TestCase):
    def setUp(self):
        self.d = Demo(self)
        self.d.shot("1.0", "Old words here.", [("red", 6)])
        self.d.shot("1.1", "Other words.", [("green", 6)])

    def test_an_edited_narration_replaces_only_that_shots_text(self):
        self.d.feedback({"shot": "1.0", "tag": "narration", "from": "Old words here.", "to": "New words. [pause 0.4] Better."})
        self.d.run("feedback.py", "apply", "1")
        plan = json.loads((self.d.ws / "build/shots.json").read_text())
        self.assertEqual([s["tts"] for s in plan.values()], ["New words. [pause 0.4] Better.", "Other words."])

    def test_a_cut_is_added_to_the_shots_other_edits(self):
        self.d.edits({"1.0": {"gap": 1, "cut": [[0, 1]]}, "1.1": {"speed": 2}})
        self.d.feedback({"shot": "1.0", "tag": "cut", "film": self.d.films["1.0"]["run"], "clipOffset": 2.5, "clipEnd": 4})
        self.d.run("feedback.py", "apply", "1")
        self.assertEqual(json.loads((self.d.ws / "edits.json").read_text()), {"1.0": {"gap": 1, "cut": [[0, 1], [2.5, 4]]}, "1.1": {"speed": 2}})

    def test_an_edited_narration_replaces_every_paragraph_and_keeps_the_other_fields(self):
        script = self.d.ws / "script.md"
        script.write_text(script.read_text().replace("  > Old words here.\n", "  > Old words\n  > here.\n\n  > More old words.\n- **Screen:** Orders list.\n"))
        self.d.feedback({"shot": "1.0", "tag": "narration", "to": "New words."})
        self.d.run("feedback.py", "apply", "1")
        plan = json.loads((self.d.ws / "build/shots.json").read_text())
        self.assertEqual([(s["tts"], s["screen"]) for s in plan.values()], [("New words.", "Orders list."), ("Other words.", "")])

    def test_a_cut_chosen_before_a_reshoot_is_refused_and_leaves_the_draft(self):
        cut = {"shot": "1.0", "tag": "cut", "film": self.d.films["1.0"]["run"], "clipOffset": 2, "clipEnd": 4, "note": ""}
        self.d.feedback(cut)
        draft = {"items": [cut, {**cut, "shot": "1.1", "film": self.d.films["1.1"]["run"]}], "approved": {}}
        (self.d.ws / "feedback/draft-shots.json").write_text(json.dumps(draft))
        self.d.film("1.0", [("blue", 6)])
        self.assertIn("1.0 was filmed again", self.d.run("feedback.py", "apply", "1", ok=False))
        self.assertFalse((self.d.ws / "edits.json").exists())
        code = "import sys; from pathlib import Path; from review import Review; print([i['shot'] for i in Review(Path(sys.argv[1]), 'shots').page_data()['draft']['items']])"
        code += "; print([i['shot'] for i in Review(Path(sys.argv[1]), 'shots').page_data()['dropped']])"
        out = subprocess.run([sys.executable, "-B", "-c", code, str(self.d.ws)], env={**os.environ, "PYTHONPATH": str(SCRIPTS)}, capture_output=True, text=True, check=True).stdout
        self.assertEqual(out.splitlines()[-2:], ["['1.1']", "['1.0']"])

    def test_words_that_do_not_build_leave_everything_as_it_was(self):
        cut = {"shot": "1.1", "tag": "cut", "film": self.d.films["1.1"]["run"], "clipOffset": 2, "clipEnd": 4}
        self.d.feedback(cut, {"shot": "1.0", "tag": "narration", "to": "New. [pause .] Words."})
        files = [self.d.ws / f for f in ("script.md", "build/shots.json", "feedback/round-001.json")]
        before = [f.read_text() for f in files]
        self.assertIn("1.0: not a number of seconds: [pause .]", self.d.run("feedback.py", "apply", "1", "2", ok=False))
        self.assertEqual([f.read_text() for f in files], before)
        self.assertFalse((self.d.ws / "edits.json").exists())

    def test_after_a_failed_write_the_same_command_finishes_the_job(self):
        self.d.feedback({"shot": "1.1", "tag": "cut", "film": self.d.films["1.1"]["run"], "clipOffset": 2, "clipEnd": 4},
                        {"shot": "1.0", "tag": "narration", "to": "New words."})
        script = self.d.ws / "script.md"
        before = script.read_text()
        p = subprocess.run([sys.executable, "-B", str(SCRIPTS / "feedback.py"), str(self.d.ws), "apply", "1", "2"], capture_output=True,
                           preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (100, 100)))
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(script.read_text(), before)
        self.assertTrue((self.d.ws / "edits.json").exists())
        self.d.run("feedback.py", "apply", "1", "2")
        self.assertEqual(json.loads((self.d.ws / "edits.json").read_text()), {"1.1": {"cut": [[2, 4]]}})
        self.assertEqual(json.loads((self.d.ws / "build/shots.json").read_text())["1.0"]["tts"], "New words.")
        self.assertIn("no open flags", self.d.run("feedback.py"))

    def test_a_flag_that_needs_judgement_is_refused_and_nothing_is_changed(self):
        self.d.feedback({"shot": "1.0", "tag": "cut", "film": self.d.films["1.0"]["run"], "clipOffset": 2, "clipEnd": 4}, {"shot": "1.1", "tag": "wrong-screen"})
        self.assertIn("2 (wrong-screen) needs a decision", self.d.run("feedback.py", "apply", "1", "2", ok=False))
        self.assertFalse((self.d.ws / "edits.json").exists())

    def test_the_list_shows_open_flags_until_they_are_closed(self):
        self.d.feedback({"shot": "1.0", "tag": "cut", "film": self.d.films["1.0"]["run"], "clipOffset": 2, "clipEnd": 4}, {"shot": "1.1", "tag": "other", "note": "Logo is old"})
        self.d.run("feedback.py", "apply", "1")
        listed = self.d.run("feedback.py")
        self.assertIn("Logo is old", listed)
        self.assertNotIn("cut", listed)
        self.d.run("feedback.py", "close", "2", "The product shows this logo.", "--not-fixed")
        self.assertIn("no open flags", self.d.run("feedback.py"))
        items = json.loads((self.d.ws / "feedback/round-001.json").read_text())["items"]
        self.assertEqual([(i["status"], i["reply"]) for i in items], [("fixed", "Cut."), ("not fixed", "The product shows this logo.")])


if __name__ == "__main__":
    unittest.main()
