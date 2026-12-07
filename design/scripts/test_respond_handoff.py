#!/usr/bin/env python3
"""Unit tests for respond_handoff.py (behavioral: they run the real code)."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import respond_handoff as rh

DESIGN = """# Design

## 2. Behavior

Delivery completes within 10 seconds.

## 4. Acceptance Criteria

- AC-FR2: Delivered within 30 seconds.

## 5. Interface Changes

- IC-1: `POST /alerts`
- IC-3: `DELETE /alerts/{id}`
"""
TESTPLAN = """# Testplan

#### TC-FR2-01: Deliver

Expected: within 30 seconds.
"""


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = rh.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.art = self.root / "art"
        (self.art / "06-stories" / "epic-1").mkdir(parents=True)
        (self.art / "03-design.md").write_text(DESIGN)
        (self.art / "04-testplan.md").write_text(TESTPLAN)
        self.story = self.art / "06-stories" / "epic-1" / "story-01-x.md"
        self.story.write_text("Interface Changes: IC-1, IC-3\n")
        self.staging = self.root / "staging"

    def tearDown(self):
        self._tmp.cleanup()

    def snapshot(self):
        code, out, err = run("snapshot", "--artifact-dir", str(self.art),
                             "--staging", str(self.staging))
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def cand(self, rel):
        return self.staging / "candidate" / rel

    def edit_candidate(self, rel, old, new):
        path = self.cand(rel)
        path.write_text(path.read_text().replace(old, new))

    def write(self, *extra):
        return run("write", "--artifact-dir", str(self.art), "--staging",
                   str(self.staging), "--reason", "declined", *extra)


class TestMakeAndApplyEdits(unittest.TestCase):
    def test_round_trip_with_repeated_lines(self):
        a = "x\nsame\ny\nsame\nz\n"
        b = "x\nsame\nY\nsame\nz\nnew\n"
        edits = rh.make_edits("f", a, b, "E")
        for edit in edits:
            self.assertEqual(a.count(edit["before"]), 1)
        self.assertEqual(rh.apply_edits(a, edits), b)

    def test_identical_text_has_no_edits(self):
        self.assertEqual(rh.make_edits("f", "a\n", "a\n", "E"), [])

    def test_apply_rejects_missing_or_ambiguous_before(self):
        with self.assertRaises(rh.HandoffError):
            rh.apply_edits("a\n", [{"id": "E1", "file": "f", "before": "b\n", "after": ""}])
        with self.assertRaises(rh.HandoffError):
            rh.apply_edits("b\nb\n", [{"id": "E1", "file": "f", "before": "b\n", "after": ""}])


class TestSnapshot(Base):
    def test_baseline_is_read_only_and_records_hashes(self):
        result = self.snapshot()
        self.assertIn("03-design.md", result["files"])
        base = self.staging / "baseline" / "03-design.md"
        self.assertEqual(base.read_text(), DESIGN)
        self.assertFalse(base.stat().st_mode & 0o222)
        self.assertEqual(self.cand("04-testplan.md").read_text(), TESTPLAN)

    def test_absent_testplan_is_recorded_absent(self):
        (self.art / "04-testplan.md").unlink()
        self.assertIsNone(self.snapshot()["files"]["04-testplan.md"])

    def test_refuses_existing_staging_and_missing_design(self):
        self.snapshot()
        code, _, err = run("snapshot", "--artifact-dir", str(self.art),
                           "--staging", str(self.staging))
        self.assertEqual(code, 1)
        self.assertIn("another run", err)
        (self.art / "03-design.md").unlink()
        code, _, _ = run("snapshot", "--artifact-dir", str(self.art),
                         "--staging", str(self.root / "other"))
        self.assertEqual(code, 1)


class TestWrite(Base):
    def test_records_approved_edits_and_unapproved_proposals(self):
        self.snapshot()
        self.edit_candidate("03-design.md", "within 30 seconds", "within 10 seconds")
        proposed = self.staging / "proposed" / "04-testplan.md"
        proposed.parent.mkdir(parents=True)
        proposed.write_text(TESTPLAN.replace("30 seconds", "10 seconds"))
        code, _, err = self.write("--comment-id", "42")
        self.assertEqual(code, 0, err)
        data = json.loads((self.art / "respond-handoff.json").read_text())
        self.assertEqual([e["file"] for e in data["approved_edits"]], ["03-design.md"])
        self.assertEqual([e["file"] for e in data["proposals"]], ["04-testplan.md"])
        self.assertEqual(data["comment_ids"], ["42"])
        self.assertEqual(set(data["baseline"]), {"03-design.md", "04-testplan.md"})
        # canonical files untouched
        self.assertEqual((self.art / "03-design.md").read_text(), DESIGN)

    def test_early_canonical_save_is_rejected(self):
        self.snapshot()
        self.edit_candidate("03-design.md", "30 seconds", "10 seconds")
        (self.art / "03-design.md").write_text(self.cand("03-design.md").read_text())
        code, _, err = self.write()
        self.assertEqual(code, rh.EXIT_STALE)
        self.assertIn("before the commit boundary", err)
        self.assertFalse((self.art / "respond-handoff.json").exists())

    def test_absent_candidate_file_is_not_a_removal(self):
        self.snapshot()
        self.cand("04-testplan.md").unlink()
        code, _, err = self.write()
        self.assertEqual(code, 1)
        self.assertIn("not a removal", err)
        code, _, err = self.write("--delete", "04-testplan.md")
        self.assertEqual(code, 0, err)
        data = json.loads((self.art / "respond-handoff.json").read_text())
        self.assertEqual(data["approved_edits"][0]["delete"], True)

    def test_story_deletion_is_never_allowed(self):
        self.snapshot()
        code, _, err = self.write("--delete", "06-stories/epic-1/story-01-x.md")
        self.assertEqual(code, 1)

    def test_pending_handoff_needs_supersede(self):
        self.snapshot()
        self.edit_candidate("03-design.md", "30 seconds", "10 seconds")
        self.assertEqual(self.write()[0], 0)
        code, _, err = self.write()
        self.assertEqual(code, 1)
        self.assertIn("--supersede", err)
        self.assertEqual(self.write("--supersede")[0], 0)

    def test_nothing_to_hand_off(self):
        self.snapshot()
        self.assertEqual(self.write()[0], 1)

    def test_tampered_baseline_copy_is_rejected(self):
        self.snapshot()
        base = self.staging / "baseline" / "03-design.md"
        base.chmod(0o644)
        base.write_text("changed\n")
        self.edit_candidate("03-design.md", "30 seconds", "10 seconds")
        self.assertEqual(self.write()[0], 1)


class TestConsume(Base):
    def defer(self):
        self.snapshot()
        self.edit_candidate("03-design.md", "within 30 seconds", "within 10 seconds")
        self.edit_candidate("03-design.md", "- IC-3: `DELETE /alerts/{id}`\n", "")
        proposed = self.staging / "proposed" / "04-testplan.md"
        proposed.parent.mkdir(parents=True)
        proposed.write_text(TESTPLAN.replace("30 seconds", "10 seconds"))
        self.assertEqual(self.write()[0], 0)

    def apply(self, *extra, out="out"):
        return run("apply", "--artifact-dir", str(self.art), "--out-dir",
                   str(self.root / out), *extra)

    def test_fresh_apply_reproduces_approved_work_only(self):
        self.defer()
        self.assertEqual(run("check", "--artifact-dir", str(self.art))[0], 0)
        code, out, err = self.apply()
        self.assertEqual(code, 0, err)
        design = (self.root / "out" / "03-design.md").read_text()
        self.assertIn("within 10 seconds", design)
        self.assertNotIn("IC-3", design)
        self.assertIn("IC-1", design)
        # proposal is not applied without explicit acceptance
        self.assertIn("30 seconds", (self.root / "out" / "04-testplan.md").read_text())
        # canonical still untouched
        self.assertEqual((self.art / "03-design.md").read_text(), DESIGN)

    def test_accepted_proposal_is_applied(self):
        self.defer()
        pid = json.loads((self.art / "respond-handoff.json").read_text())["proposals"][0]["id"]
        self.assertEqual(self.apply("--accept-proposal", pid)[0], 0)
        self.assertIn("10 seconds", (self.root / "out" / "04-testplan.md").read_text())
        self.assertEqual(self.apply("--accept-proposal", "P9.9", out="o2")[0], 1)

    def test_proposal_rendered_on_approved_edit_in_same_file(self):
        self.snapshot()
        self.edit_candidate("03-design.md", "within 30 seconds", "within 10 seconds")
        proposed = self.staging / "proposed" / "03-design.md"
        proposed.parent.mkdir(parents=True)
        proposed.write_text(self.cand("03-design.md").read_text().replace(
            "- AC-FR2: Delivered within 10 seconds.",
            "- AC-FR2: Delivered within 10 seconds to every channel."))
        self.assertEqual(self.write()[0], 0)
        pid = json.loads((self.art / "respond-handoff.json").read_text())["proposals"][0]["id"]
        code, _, err = self.apply("--accept-proposal", pid)
        self.assertEqual(code, 0, err)
        self.assertIn("within 10 seconds to every channel",
                      (self.root / "out" / "03-design.md").read_text())

    def test_declined_approved_edit_is_skipped_and_not_consumed(self):
        self.defer()
        data = json.loads((self.art / "respond-handoff.json").read_text())
        ic3 = [e["id"] for e in data["approved_edits"] if "IC-3" in e["before"]]
        self.assertEqual(len(ic3), 1)
        code, out, err = self.apply("--decline", ic3[0])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["declined"], ic3)
        design = (self.root / "out" / "03-design.md").read_text()
        self.assertIn("IC-3", design)
        self.assertIn("within 10 seconds", design)
        (self.art / "03-design.md").write_text(design)
        self.assertEqual(run("close", "--artifact-dir", str(self.art), "--reason", "consumed")[0], 1)
        self.assertEqual(run("close", "--artifact-dir", str(self.art), "--reason", "superseded")[0], 0)
        self.assertEqual(self.apply("--decline", "A9.9", out="o9")[0], rh.EXIT_NO_HANDOFF)

    def test_stale_requires_reconfirmation_and_exact_text(self):
        self.defer()
        (self.art / "03-design.md").write_text(DESIGN.replace("# Design", "# Design v2"))
        self.assertEqual(run("check", "--artifact-dir", str(self.art))[0], rh.EXIT_STALE)
        self.assertEqual(self.apply()[0], rh.EXIT_STALE)
        self.assertEqual(self.apply("--reconfirmed-stale", out="o2")[0], 0)
        (self.art / "03-design.md").write_text("unrelated\n")
        self.assertEqual(self.apply("--reconfirmed-stale", out="o3")[0], 1)

    def test_unrelated_story_change_keeps_handoff_fresh(self):
        self.defer()
        self.story.write_text("Interface Changes: IC-1\n")
        self.assertEqual(run("check", "--artifact-dir", str(self.art))[0], 0)

    def test_close_consumed_only_after_save(self):
        self.defer()
        code, _, err = run("close", "--artifact-dir", str(self.art), "--reason", "consumed")
        self.assertEqual(code, 1)
        self.assertIn("not consumed", err)
        self.assertTrue((self.art / "respond-handoff.json").exists())
        self.apply()
        (self.art / "03-design.md").write_text((self.root / "out" / "03-design.md").read_text())
        code, _, err = run("close", "--artifact-dir", str(self.art), "--reason", "consumed")
        self.assertEqual(code, 0, err)
        self.assertFalse((self.art / "respond-handoff.json").exists())
        self.assertEqual(run("check", "--artifact-dir", str(self.art))[0], rh.EXIT_NO_HANDOFF)

    def test_close_abandoned_is_explicit(self):
        self.defer()
        self.assertEqual(run("close", "--artifact-dir", str(self.art), "--reason", "abandoned")[0], 0)

    def test_invalid_handoff_is_kept(self):
        (self.art / "respond-handoff.json").write_text("{not json")
        self.assertEqual(run("check", "--artifact-dir", str(self.art))[0], 1)
        self.assertEqual(run("close", "--artifact-dir", str(self.art), "--reason", "abandoned")[0], 1)
        self.assertTrue((self.art / "respond-handoff.json").exists())


class TestPublishedTestplanUnavailable(Base):
    def publish_meta(self):
        (self.art / "publish-metadata.json").write_text(json.dumps(
            {"testplan_file_path": "rel/FIX/testplan.md", "branch": "b"}))
        (self.art / "04-testplan.md").unlink()

    def test_missing_published_testplan_is_unavailable_not_absent(self):
        self.publish_meta()
        result = self.snapshot()
        self.assertEqual(result["unavailable"], ["04-testplan.md"])
        self.assertIsNone(result["files"]["04-testplan.md"])

    def test_unpublished_missing_testplan_is_just_absent(self):
        (self.art / "04-testplan.md").unlink()
        self.assertEqual(self.snapshot()["unavailable"], [])

    def test_unavailable_testplan_cannot_be_recorded_as_deleted(self):
        self.publish_meta()
        self.snapshot()
        self.edit_candidate("03-design.md", "30 seconds", "10 seconds")
        code, _, err = self.write("--delete", "04-testplan.md")
        self.assertEqual(code, 1)
        self.assertIn("unavailable", err)

    def snapshot_recovered(self):
        recovered = self.root / "recovered.md"
        recovered.write_text(TESTPLAN)
        code, out, err = run("snapshot", "--artifact-dir", str(self.art), "--staging",
                             str(self.staging), "--recovered-testplan", str(recovered))
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def test_recovered_copy_is_read_only_baseline_and_unchanged_is_no_edit(self):
        self.publish_meta()
        result = self.snapshot_recovered()
        self.assertEqual(result["unavailable"], [])
        self.assertIn("04-testplan.md", result["recovered"])
        self.assertEqual((self.staging / "baseline" / "04-testplan.md").read_text(), TESTPLAN)
        self.edit_candidate("03-design.md", "30 seconds", "10 seconds")
        proposed = self.staging / "proposed" / "04-testplan.md"
        proposed.parent.mkdir(parents=True)
        proposed.write_text(TESTPLAN.replace("30 seconds", "10 seconds"))
        self.assertEqual(self.write()[0], 0)
        data = json.loads((self.art / "respond-handoff.json").read_text())
        self.assertEqual([e["file"] for e in data["approved_edits"]], ["03-design.md"])
        self.assertEqual(data["proposals"][0]["before"], "")
        self.assertFalse((self.art / "04-testplan.md").exists())
        pid = data["proposals"][0]["id"]
        published = self.root / "recovered.md"

        def apply(out, *extra):
            return run("apply", "--artifact-dir", str(self.art), "--out-dir",
                       str(self.root / out), "--accept-proposal", pid, *extra)[0]
        # the recovered comparison must be supplied and unchanged
        self.assertEqual(apply("o1"), rh.EXIT_STALE)
        self.assertEqual(run("check", "--artifact-dir", str(self.art))[0], rh.EXIT_STALE)
        self.assertEqual(run("check", "--artifact-dir", str(self.art),
                             "--published-testplan", str(published))[0], 0)
        self.assertEqual(apply("out", "--published-testplan", str(published)), 0)
        self.assertEqual((self.root / "out" / "04-testplan.md").read_text(),
                         TESTPLAN.replace("30 seconds", "10 seconds"))
        published.write_text(TESTPLAN + "upstream change\n")
        self.assertEqual(apply("o2", "--published-testplan", str(published)), rh.EXIT_STALE)

    def test_design_only_handoff_needs_no_published_copy(self):
        self.publish_meta()
        self.snapshot_recovered()
        self.edit_candidate("03-design.md", "30 seconds", "10 seconds")
        self.assertEqual(self.write()[0], 0)
        data = json.loads((self.art / "respond-handoff.json").read_text())
        self.assertEqual(data["recovered"], {})
        self.assertEqual(run("check", "--artifact-dir", str(self.art))[0], 0)

    def test_mixed_early_defer_keeps_readable_approved_test_edit(self):
        self.snapshot()
        self.edit_candidate("03-design.md", "30 seconds", "10 seconds")   # design edit
        self.edit_candidate("04-testplan.md", "Expected: within 30 seconds.",
                            "Expected: within 30 seconds; logs the alert ID.")  # Pass 1
        code, _, err = run("write", "--artifact-dir", str(self.art), "--staging",
                           str(self.staging), "--reason", "uncertain")
        self.assertEqual(code, 0, err)
        data = json.loads((self.art / "respond-handoff.json").read_text())
        plan = [e for e in data["approved_edits"] if e["file"] == "04-testplan.md"]
        self.assertEqual(len(plan), 1)
        self.assertIn("logs the alert ID", plan[0]["after"])
        self.assertEqual(data["proposals"], [])
        self.assertEqual((self.art / "04-testplan.md").read_text(), TESTPLAN)

    def test_unrecoverable_testplan_only_round_creates_nothing(self):
        self.publish_meta()
        self.snapshot()
        self.assertFalse(self.cand("04-testplan.md").exists())
        code, _, err = self.write()
        self.assertEqual(code, 1)          # no empty handoff is forced
        self.assertIn("nothing to hand off", err)
        self.assertFalse((self.art / "04-testplan.md").exists())
        self.assertFalse((self.art / "respond-handoff.json").exists())

    def test_recovered_unchanged_snapshot_is_comparison_only(self):
        self.publish_meta()
        result = self.snapshot_recovered()
        self.assertEqual(result["unavailable"], [])
        self.assertIsNone(result["files"]["04-testplan.md"])        # canonical absent
        self.assertEqual((self.staging / "baseline" / "04-testplan.md").read_text(),
                         self.cand("04-testplan.md").read_text())     # identical copies
        self.assertFalse((self.art / "04-testplan.md").exists())
        self.edit_candidate("03-design.md", "30 seconds", "10 seconds")
        self.assertEqual(self.write("--reason", "declined")[0], 0)
        data = json.loads((self.art / "respond-handoff.json").read_text())
        self.assertEqual({e["file"] for e in data["approved_edits"]}, {"03-design.md"})
        self.assertEqual(data["recovered"], {})                      # plan unchanged

    def test_recovered_changed_and_deleted_are_explicit_edits(self):
        self.publish_meta()
        self.snapshot_recovered()
        self.edit_candidate("04-testplan.md", "30 seconds", "10 seconds")
        self.assertEqual(self.write()[0], 0)
        data = json.loads((self.art / "respond-handoff.json").read_text())
        plan = [e for e in data["approved_edits"] if e["file"] == "04-testplan.md"]
        self.assertEqual(plan[0]["before"], "")                      # creates the file
        self.assertIn("04-testplan.md", data["recovered"])
        run("close", "--artifact-dir", str(self.art), "--reason", "abandoned")
        import shutil
        shutil.rmtree(self.staging)
        self.snapshot_recovered()
        self.cand("04-testplan.md").unlink()
        self.assertEqual(self.write()[0], 1)                         # absence is not deletion
        self.assertEqual(self.write("--delete", "04-testplan.md")[0], 0)
        data = json.loads((self.art / "respond-handoff.json").read_text())
        self.assertTrue(data["approved_edits"][0]["delete"])

    def test_empty_or_failed_recovery_does_not_count(self):
        self.publish_meta()
        empty = self.root / "empty.md"
        empty.write_text("")
        code, _, err = run("snapshot", "--artifact-dir", str(self.art), "--staging",
                           str(self.staging), "--recovered-testplan", str(empty))
        self.assertEqual(code, 1)
        self.assertIn("successful read", err)
        self.assertFalse(self.staging.exists() and any(self.staging.iterdir()))

    def test_recovered_flag_rejected_when_local_testplan_exists(self):
        recovered = self.root / "recovered.md"
        recovered.write_text(TESTPLAN)
        code, _, _ = run("snapshot", "--artifact-dir", str(self.art), "--staging",
                         str(self.staging), "--recovered-testplan", str(recovered))
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
