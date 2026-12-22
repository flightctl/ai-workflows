"""Run with: python3 -m unittest discover demo-video/tests"""
import json, unittest

from demo import Demo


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
        self.d.feedback({"shot": "1.0", "tag": "cut", "clipOffset": 2.5, "clipEnd": 4})
        self.d.run("feedback.py", "apply", "1")
        self.assertEqual(json.loads((self.d.ws / "edits.json").read_text()), {"1.0": {"gap": 1, "cut": [[0, 1], [2.5, 4]]}, "1.1": {"speed": 2}})

    def test_a_flag_that_needs_judgement_is_refused_and_nothing_is_changed(self):
        self.d.feedback({"shot": "1.0", "tag": "cut", "clipOffset": 2, "clipEnd": 4}, {"shot": "1.1", "tag": "wrong-screen"})
        self.assertIn("2 (wrong-screen) needs a decision", self.d.run("feedback.py", "apply", "1", "2", ok=False))
        self.assertFalse((self.d.ws / "edits.json").exists())

    def test_the_list_shows_open_flags_until_they_are_closed(self):
        self.d.feedback({"shot": "1.0", "tag": "cut", "clipOffset": 2, "clipEnd": 4}, {"shot": "1.1", "tag": "other", "note": "Logo is old"})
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
