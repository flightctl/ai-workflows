"""Run with: python3 -m unittest discover demo-video/tests"""
import unittest

from demo import Demo


class FramesShowWhatIsOnScreenWhileEachSentenceIsSpoken(unittest.TestCase):
    def test_pictures_as_each_sentence_starts_and_ends_and_at_the_end(self):
        d = Demo(self)
        d.shot("1.0", "One two three four. Five six seven eight.", [("red", 2), ("green", 3), ("blue", 1)], voice=4)
        self.assertEqual(d.check()["1.0"], [("red", "One two three four."), ("red", "(sentence ends)"), ("green", "Five six seven eight."), ("green", "(sentence ends)"), ("blue", "(end)")])

    def test_a_page_that_leaves_while_its_sentence_is_still_spoken_shows_up(self):
        d = Demo(self)
        d.shot("1.0", "One two three four. Five six seven eight.", [("red", 1), ("green", 5)], voice=4)
        self.assertEqual(d.check()["1.0"][:2], [("red", "One two three four."), ("green", "(sentence ends)")])

    def test_a_page_that_leaves_half_a_second_early_is_not_reported(self):
        d = Demo(self)  # the first sentence runs from 0.2 to 2.2 s
        d.shot("1.0", "One two three four. Five six seven eight.", [("red", 1.7), ("green", 4)], voice=4)
        self.assertEqual(d.check()["1.0"][:2], [("red", "One two three four."), ("red", "(sentence ends)")])

    def test_a_picture_that_has_not_changed_is_shown_once(self):
        d = Demo(self)
        d.shot("1.0", "One two three four. Five six seven eight.", [("red", 2), ("green", 4)], voice=4)
        d.check()
        self.assertEqual(d.pictures["1.0"], 2)

    def test_a_pause_delays_the_next_sentence(self):
        d = Demo(self)
        d.shot("1.0", "One two. [pause 2] Three four.", [("red", 2.5), ("green", 3.5)], voice=4)
        self.assertEqual(d.check()["1.0"], [("red", "One two."), ("red", "(sentence ends)"), ("green", "Three four."), ("green", "(sentence ends)"), ("green", "(end)")])

    def test_a_shot_without_narration_shows_its_start_and_end(self):
        d = Demo(self)
        d.shot("1.0", "", [("red", 1), ("green", 1)])
        self.assertEqual(d.check()["1.0"], [("red", "(no narration)"), ("green", "(end)")])

    def test_a_moving_screen_also_gets_a_picture_every_four_seconds(self):
        d = Demo(self)
        d.shot("1.0", "One two three four five six.", [("red", 4), ("green", 4), ("blue", 5)], voice=10, marker="sys=1;live")
        self.assertEqual(d.check()["1.0"], [("red", "One two three four five six."), ("green", "(still speaking)"),
                                            ("blue", "(still speaking)"), ("blue", "(sentence ends)"), ("blue", "(end)")])

    def test_pictures_follow_cuts_speed_and_held_endings(self):
        d = Demo(self)
        two = "One two three four. Five six seven eight."
        d.shot("1.0", two, [("red", 2), ("white", 3), ("green", 3)], voice=4)
        d.shot("1.1", two, [("red", 4), ("green", 4)], voice=4)
        d.shot("1.2", two, [("red", 2), ("green", 0.5)], voice=4)
        d.edits({"1.0": {"cut": [[2, 5]]}, "1.1": {"speed": 2}})
        expected = [("red", "One two three four."), ("red", "(sentence ends)"), ("green", "Five six seven eight."), ("green", "(sentence ends)"), ("green", "(end)")]
        self.assertEqual(d.check(), {"1.0": expected, "1.1": expected, "1.2": expected})


TWO = "One two three four. Five six seven eight."


class ACheckedShotIsLeftAloneUntilItChanges(unittest.TestCase):
    def setUp(self):
        self.d = Demo(self)
        self.d.shot("1.0", TWO, [("red", 2), ("green", 3)], voice=4)
        self.d.shot("1.1", TWO, [("red", 2), ("green", 3)], voice=4)
        self.d.check()

    def test_only_shots_not_marked_done_are_shown(self):
        self.d.run("check.py", "done", "1.0")
        self.assertEqual(list(self.d.check()), ["1.1"])

    def test_a_refilmed_shot_and_a_new_voice_clip_need_a_new_check(self):
        self.d.run("check.py", "done", "1.0")
        self.d.run("check.py", "done", "1.1")
        self.assertEqual(self.d.check(), {})
        self.d.film("1.0", [("blue", 5)])
        self.assertEqual(self.d.check(), {"1.0": [("blue", "One two three four."), ("blue", "(sentence ends)"), ("blue", "Five six seven eight."),
                                                 ("blue", "(sentence ends)"), ("blue", "(end)")]})
        self.d.voice("1.1", 3)
        self.assertEqual(list(self.d.check()), ["1.0", "1.1"])

    def test_a_check_is_not_the_users_approval(self):
        self.d.run("check.py", "done", "1.0")
        self.d.run("check.py", "done", "1.1")
        self.assertIn("not approved shot by shot: 1.0 1.1", self.d.run("mix.py"))

    def test_an_unknown_shot_is_refused_by_name(self):
        self.assertEqual(self.d.run("check.py", "done", "9.9", ok=False).strip(), "no such shot: 9.9")

    def test_a_shot_refilmed_after_it_was_shown_cannot_be_marked_done(self):
        self.d.check()
        self.d.film("1.0", [("blue", 5)])
        self.assertIn("1.0 changed since it was shown", self.d.run("check.py", "done", "1.0", ok=False))
        self.assertEqual(list(self.d.check()), ["1.0", "1.1"])


class TheReviewPageShowsTheAgentsDoubts(unittest.TestCase):
    def test_a_note_is_on_its_own_shot_until_that_shot_changes(self):
        d = Demo(self)
        d.shot("1.0", TWO, [("red", 2), ("green", 3)], voice=4)
        d.shot("1.1", TWO, [("red", 2), ("green", 3)], voice=4)
        d.check()
        d.run("check.py", "done", "1.0", "The row says Pending.")
        d.run("check.py", "done", "1.1")
        notes = lambda: {i: s["doubt"] for i, s in d.review_page("shots").items()}
        self.assertEqual(notes(), {"1.0": "The row says Pending.", "1.1": ""})
        d.film("1.0", [("blue", 5)])
        self.assertEqual(notes(), {"1.0": "", "1.1": ""})


if __name__ == "__main__":
    unittest.main()
