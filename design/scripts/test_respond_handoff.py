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
        code, out, err = run("receipt", "--artifact-dir", str(self.art), "--staging",
                             str(self.root / "out"))
        self.assertEqual(code, 0, err)
        run_id = json.loads(out)["run_id"]
        # receipt exists but the save has not happened yet
        self.assertEqual(run("close", "--artifact-dir", str(self.art), "--reason",
                             "consumed", "--run-id", run_id)[0], 1)
        (self.art / "03-design.md").write_text((self.root / "out" / "03-design.md").read_text())
        self.assertEqual(run("close", "--artifact-dir", str(self.art), "--reason",
                             "consumed", "--run-id", "other-run")[0], 1)
        code, _, err = run("close", "--artifact-dir", str(self.art), "--reason",
                           "consumed", "--run-id", run_id)
        self.assertEqual(code, 0, err)
        self.assertFalse((self.art / "respond-handoff.json").exists())
        self.assertEqual(run("check", "--artifact-dir", str(self.art))[0], rh.EXIT_NO_HANDOFF)

    def receipt(self, staging):
        code, out, err = run("receipt", "--artifact-dir", str(self.art), "--staging", str(staging))
        self.assertEqual(code, 0, err)
        return json.loads(out)["run_id"]

    def test_close_rejects_same_phrase_elsewhere(self):
        # old evidence: "after" text anywhere in the file counted as consumed
        DOC = "header\nold\nseparator\nkeep\nnew\ntail\n"
        (self.art / "03-design.md").write_text(DOC)
        self.snapshot()
        self.edit_candidate("03-design.md", "header\nold\n", "header\nnew\n")
        self.assertEqual(self.write()[0], 0)
        data = json.loads((self.art / "respond-handoff.json").read_text())
        edit = data["approved_edits"][0]
        self.assertEqual((edit["before"], edit["after"]), ("old\n", "new\n"))
        self.assertIn(edit["after"], DOC)   # the old match-anywhere check passed here
        self.apply()
        run_id = self.receipt(self.root / "out")
        code, _, err = run("close", "--artifact-dir", str(self.art), "--reason",
                           "consumed", "--run-id", run_id)
        self.assertEqual(code, 1, "closed although the canonical file is unchanged")
        self.assertTrue((self.art / "respond-handoff.json").exists())

    def test_close_after_chained_accepted_proposal(self):
        (self.art / "03-design.md").write_text("Title\n\nStatus: Open\n\nEnd\n")
        self.snapshot()
        self.edit_candidate("03-design.md", "Status: Open", "Status: Closed")
        proposed = self.staging / "proposed" / "03-design.md"
        proposed.parent.mkdir(parents=True)
        proposed.write_text("Title\n\nStatus: Done\n\nEnd\n")
        self.assertEqual(self.write()[0], 0)
        pid = json.loads((self.art / "respond-handoff.json").read_text())["proposals"][0]["id"]
        self.assertEqual(self.apply("--accept-proposal", pid)[0], 0)
        out = self.root / "out"
        # an independently approved later revise edit in the same run
        (out / "03-design.md").write_text((out / "03-design.md").read_text().replace("End", "End.\n"))
        run_id = self.receipt(out)
        for path in out.rglob("*.md"):
            target = self.art / path.relative_to(out)
            target.write_text(path.read_text())
        code, _, err = run("close", "--artifact-dir", str(self.art), "--reason",
                           "consumed", "--run-id", run_id)
        self.assertEqual(code, 0, err)

    def test_close_needs_receipt_and_rejects_partial_save(self):
        self.defer()
        self.apply()
        self.assertEqual(run("close", "--artifact-dir", str(self.art), "--reason",
                             "consumed", "--run-id", "x")[0], 1)       # no receipt
        out = self.root / "out"
        run_id = self.receipt(out)
        (self.art / "03-design.md").write_text((out / "03-design.md").read_text())
        (self.art / "04-testplan.md").write_text("partial\n")
        self.assertEqual(run("close", "--artifact-dir", str(self.art), "--reason",
                             "consumed", "--run-id", run_id)[0], 1)
        self.assertTrue((self.art / "respond-handoff.json").exists())

    def test_receipt_records_intended_testplan_deletion(self):
        self.snapshot()
        self.cand("04-testplan.md").unlink()
        self.assertEqual(self.write("--delete", "04-testplan.md")[0], 0)
        self.apply()
        out = self.root / "out"
        self.assertFalse((out / "04-testplan.md").exists())
        run_id = self.receipt(out)
        data = json.loads((self.art / "respond-handoff.json").read_text())
        self.assertIsNone(data["receipt"]["files"]["04-testplan.md"])
        self.assertEqual(run("close", "--artifact-dir", str(self.art), "--reason",
                             "consumed", "--run-id", run_id)[0], 1)    # still on disk
        (self.art / "04-testplan.md").unlink()
        self.assertEqual(run("close", "--artifact-dir", str(self.art), "--reason",
                             "consumed", "--run-id", run_id)[0], 0)

    def test_receipt_covers_staged_epics_and_coverage(self):
        self.defer()
        self.apply()
        out = self.root / "out"
        (self.art / "05-epics.md").write_text("Order: 1\n")
        (out / "05-epics.md").write_text("Order: 2\n")
        run_id = self.receipt(out)
        data = json.loads((self.art / "respond-handoff.json").read_text())
        self.assertIn("05-epics.md", data["receipt"]["files"])
        self.assertNotIn("07-coverage.md", data["receipt"]["files"])  # absent optional file
        for path in out.rglob("*.md"):
            if path.name != "05-epics.md":
                (self.art / path.relative_to(out)).write_text(path.read_text())
        self.assertEqual(run("close", "--artifact-dir", str(self.art), "--reason",
                             "consumed", "--run-id", run_id)[0], 1)    # epics not saved
        (self.art / "05-epics.md").write_text("Order: 2\n")
        self.assertEqual(run("close", "--artifact-dir", str(self.art), "--reason",
                             "consumed", "--run-id", run_id)[0], 0)

    def test_receipt_declined_new_file_proposal_stays_absent(self):
        self.snapshot()
        self.edit_candidate("03-design.md", "30 seconds", "10 seconds")
        new = self.staging / "proposed" / "06-stories" / "epic-1" / "story-09-new.md"
        new.parent.mkdir(parents=True)
        new.write_text("Interface Changes: IC-1\n")
        self.assertEqual(self.write()[0], 0)
        self.apply()                                  # proposal declined (not accepted)
        out = self.root / "out"
        self.assertFalse((out / "06-stories/epic-1/story-09-new.md").exists())
        run_id = self.receipt(out)
        data = json.loads((self.art / "respond-handoff.json").read_text())
        self.assertIsNone(data["receipt"]["files"]["06-stories/epic-1/story-09-new.md"])
        self.assertFalse(any(e.get("delete") for e in data["approved_edits"]))
        (self.art / "03-design.md").write_text((out / "03-design.md").read_text())
        self.assertEqual(run("close", "--artifact-dir", str(self.art), "--reason",
                             "consumed", "--run-id", run_id)[0], 0)

    def test_receipt_missing_existing_file_is_not_a_deletion(self):
        self.defer()
        self.apply()
        out = self.root / "out"
        (out / "04-testplan.md").unlink()             # arbitrary missing file
        code, _, err = run("receipt", "--artifact-dir", str(self.art), "--staging", str(out))
        self.assertEqual(code, 1)
        self.assertIn("not a removal", err)
        self.assertNotIn("receipt", json.loads((self.art / "respond-handoff.json").read_text()))
        # an independently approved deletion in this run is an expected absence
        code, out_json, err = run("receipt", "--artifact-dir", str(self.art), "--staging",
                                  str(out), "--delete", "04-testplan.md")
        self.assertEqual(code, 0, err)
        self.assertIsNone(json.loads(out_json)["files"]["04-testplan.md"])

    def test_receipt_recovered_unchanged_testplan_stays_remote_only(self):
        (self.art / "publish-metadata.json").write_text(json.dumps({"testplan_file_path": "t.md"}))
        (self.art / "04-testplan.md").unlink()
        published = self.root / "published.md"
        published.write_text(TESTPLAN)
        code, _, err = run("snapshot", "--artifact-dir", str(self.art), "--staging",
                           str(self.staging), "--recovered-testplan", str(published))
        self.assertEqual(code, 0, err)
        self.edit_candidate("03-design.md", "30 seconds", "10 seconds")
        proposed = self.staging / "proposed" / "04-testplan.md"
        proposed.parent.mkdir(parents=True)
        proposed.write_text(TESTPLAN.replace("30 seconds", "10 seconds"))
        self.assertEqual(self.write()[0], 0)
        code, _, err = run("apply", "--artifact-dir", str(self.art), "--out-dir",
                           str(self.root / "out"), "--published-testplan", str(published))
        self.assertEqual(code, 0, err)
        out = self.root / "out"
        (out / "04-testplan.md").write_text(TESTPLAN)   # revise staged the unchanged copy
        code, out_json, err = run("receipt", "--artifact-dir", str(self.art), "--staging",
                                  str(out), "--published-testplan", str(published))
        self.assertEqual(code, 0, err)
        run_id = json.loads(out_json)["run_id"]
        self.assertIsNone(json.loads(out_json)["files"]["04-testplan.md"])
        (self.art / "03-design.md").write_text((out / "03-design.md").read_text())
        self.assertFalse((self.art / "04-testplan.md").exists())   # not copied locally
        self.assertEqual(run("close", "--artifact-dir", str(self.art), "--reason",
                             "consumed", "--run-id", run_id)[0], 0)

    def test_close_rejects_changed_or_old_receipt(self):
        self.defer()
        self.apply()
        out = self.root / "out"
        old_run = self.receipt(out)
        new_run = self.receipt(out)                    # a later run replaces the receipt
        for path in out.rglob("*.md"):
            (self.art / path.relative_to(out)).write_text(path.read_text())
        self.assertEqual(run("close", "--artifact-dir", str(self.art), "--reason",
                             "consumed", "--run-id", old_run)[0], 1)
        handoff = self.art / "respond-handoff.json"
        data = json.loads(handoff.read_text())
        data["receipt"]["handoff_created_at"] = "2000-01-01T00:00:00+00:00"
        handoff.write_text(json.dumps(data))
        self.assertEqual(run("close", "--artifact-dir", str(self.art), "--reason",
                             "consumed", "--run-id", new_run)[0], 1)
        self.assertTrue(handoff.exists())

    def test_content_hash_ignores_only_the_rendered_footer(self):
        footer = ("\n---\n\n## Provenance\n\nAuthored: x\n\n"
                  "<!-- ai-workflow-provenance:{\"schema_version\":1} -->\n")
        a, b, c = self.root / "a.md", self.root / "b.md", self.root / "c.md"
        a.write_text("# T\n\nbody\n")
        b.write_text("# T\n\nbody\n" + footer)
        c.write_text("# T\n\nbody changed\n" + footer)
        self.assertEqual(rh.content_hash(a), rh.content_hash(b))
        self.assertNotEqual(rh.content_hash(a), rh.content_hash(c))
        d = self.root / "d.md"
        d.write_text("# T\n\n## Provenance\n\nnot a footer\n\n## Later\n\nbody\n")
        e = self.root / "e.md"
        e.write_text("# T\n\n## Later\n\nbody\n")
        self.assertNotEqual(rh.content_hash(d), rh.content_hash(e))

    def test_recorded_urls_are_redacted(self):
        userinfo = "fixture-user" + ":" + "fixture-placeholder"   # synthetic, not a credential
        self.assertEqual(rh.redact_url(f"https://{userinfo}@example.invalid/org/docs.git"),
                         "https://example.invalid/org/docs.git")
        self.assertNotIn("fixture-placeholder",
                         rh.redact_url(f"https://{userinfo}@example.invalid:8443/x.git"))

    def superseding_round(self, *extra, edit=True):
        self.defer()
        created = json.loads(run("check", "--artifact-dir", str(self.art))[1])["created_at"]
        import shutil
        shutil.rmtree(self.staging)
        self.snapshot()
        if edit:
            self.edit_candidate("03-design.md", "IC-1:", "IC-1 :")
        return created, run("commit", "--artifact-dir", str(self.art), "--staging",
                            str(self.staging), "--supersedes-handoff", *extra or (created,))

    def test_superseded_handoff_retired_after_local_save(self):
        created, (code, out, err) = self.superseding_round()
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["superseded_handoff"], "retired")
        self.assertFalse((self.art / "respond-handoff.json").exists())
        self.assertIn("IC-1 :", (self.art / "03-design.md").read_text())

    def test_supersede_with_stale_identity_saves_nothing(self):
        _, (code, _, err) = self.superseding_round("2000-01-01T00:00:00+00:00")
        self.assertEqual(code, rh.EXIT_STALE, err)
        self.assertTrue((self.art / "respond-handoff.json").exists())
        self.assertNotIn("IC-1 :", (self.art / "03-design.md").read_text())

    def test_supersede_noop_round_keeps_handoff(self):
        _, (code, out, _) = self.superseding_round(edit=False)
        self.assertEqual(json.loads(out)["status"], "no-op")
        self.assertTrue((self.art / "respond-handoff.json").exists())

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


class TestCommitBoundary(Base):
    def commit(self, *extra):
        return run("commit", "--artifact-dir", str(self.art), "--staging",
                   str(self.staging), *extra)

    def test_later_file_changed_blocks_before_any_write(self):
        self.snapshot()
        self.edit_candidate("03-design.md", "30 seconds", "10 seconds")
        self.edit_candidate("06-stories/epic-1/story-01-x.md", "IC-3", "IC-4")
        self.story.write_text("Interface Changes: IC-1, IC-3, IC-9\n")  # edit during approval
        code, _, err = self.commit()
        self.assertEqual(code, rh.EXIT_STALE, err)
        self.assertEqual((self.art / "03-design.md").read_text(), DESIGN)  # earlier file untouched
        self.assertTrue(self.cand("03-design.md").exists())                # candidate retained
        self.assertFalse((self.art / "respond-publish.json").exists())

    def test_previously_absent_file_created_blocks(self):
        self.snapshot()
        new = self.cand("06-stories/epic-1/story-02-new.md")
        new.write_text("Interface Changes: IC-1\n")
        (self.art / "06-stories/epic-1/story-02-new.md").write_text("someone else\n")
        self.assertEqual(self.commit()[0], rh.EXIT_STALE)
        (self.art / "06-stories/epic-1/story-02-new.md").unlink()
        (self.art / "04-testplan.md").unlink()
        self.assertEqual(self.commit()[0], rh.EXIT_STALE)              # recorded file vanished

    def test_commit_writes_changed_files_and_noop(self):
        self.snapshot()
        code, out, _ = self.commit()
        self.assertEqual(json.loads(out)["status"], "no-op")
        self.edit_candidate("03-design.md", "30 seconds", "10 seconds")
        code, out, err = self.commit("--comment-id", "7")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["written"], ["03-design.md"])
        self.assertIn("10 seconds", (self.art / "03-design.md").read_text())
        self.assertFalse((self.art / "respond-publish.json").exists())   # unpublished design


COMPANION = """# HW Validation

#### TC-NFR3-01: Stress test

Expected: system stable under load.
"""
COMPANION_EDITED = """# HW Validation

#### TC-NFR3-01: Updated stress test

Expected: system stable under sustained load for 48 hours.
"""

VALID_INDEX = {
    "schema_version": "1.0",
    "primary_testplan": "04-testplan.md",
    "artifacts": [
        {"local": "04-testplan.md", "published_as": "testplan.md", "type": "testplan"},
        {"local": "04-hw-validation.md", "published_as": "hw-validation.md",
         "type": "companion", "purpose": "HW", "audience": "QE"},
    ],
}


class TestCompanionArtifact(Base):
    """Companion-only changes must flow through snapshot, commit, and publication."""

    def setUp(self):
        super().setUp()
        (self.art / "04-hw-validation.md").write_text(COMPANION)
        (self.art / "validation-index.json").write_text(json.dumps(VALID_INDEX))
        meta = {
            "branch": "design/FEAT-123",
            "design_file_path": "v1/my-feature/design.md",
            "testplan_file_path": "v1/my-feature/testplan.md",
        }
        (self.art / "publish-metadata.json").write_text(json.dumps(meta))

    def _init_docs_repo(self):
        """Create a local bare+work git repo pair with published content."""
        import subprocess
        self.bare_repo = self.root / "docs-bare"
        self.docs_repo = self.root / "docs-work"
        subprocess.run(["git", "init", "--bare", str(self.bare_repo)],
                       check=True, capture_output=True)
        subprocess.run(["git", "clone", str(self.bare_repo), str(self.docs_repo)],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "config",
                        "user.email", "test@test.local"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "config",
                        "user.name", "Test"], check=True, capture_output=True)
        feature = self.docs_repo / "v1" / "my-feature"
        feature.mkdir(parents=True)
        (feature / "design.md").write_text(DESIGN)
        (feature / "testplan.md").write_text(TESTPLAN)
        (feature / "hw-validation.md").write_text(COMPANION)
        subprocess.run(["git", "-C", str(self.docs_repo), "add", "."],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "commit", "-m", "init"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "push"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "checkout", "-b",
                        "design/FEAT-123"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "push", "-u", "origin",
                        "design/FEAT-123"], check=True, capture_output=True)

    def test_invalid_index_rejected_at_snapshot(self):
        """A present-but-invalid validation-index.json stops snapshot."""
        bad_index = {"version": 1, "artifacts": [{"local": "04-testplan.md"}]}
        (self.art / "validation-index.json").write_text(json.dumps(bad_index))
        code, _, err = run("snapshot", "--artifact-dir", str(self.art),
                           "--staging", str(self.root / "bad-staging"))
        self.assertNotEqual(code, 0, "invalid index must stop snapshot")
        self.assertIn("invalid", err.lower())

    def test_snapshot_includes_companion(self):
        result = self.snapshot()
        self.assertIn("04-hw-validation.md", result["files"],
                      "snapshot must include indexed companion artifact")
        self.assertIn("04-testplan.md", result["files"],
                      "snapshot must include indexed primary")

    def test_companion_only_commit_records_change(self):
        self._init_docs_repo()
        self.snapshot()
        self.cand("04-hw-validation.md").write_text(COMPANION_EDITED)
        code, out, err = run("commit", "--artifact-dir", str(self.art),
                             "--staging", str(self.staging),
                             "--comment-id", "42",
                             "--docs-repo", str(self.docs_repo),
                             "--push-remote", "origin",
                             "--push-url", rh.redact_url(str(self.bare_repo)))
        self.assertEqual(code, 0, f"commit failed: {err}")
        result = json.loads(out)
        self.assertIn("04-hw-validation.md", result["written"],
                      "companion-only change must appear in written list")
        self.assertTrue(result["pending_publication"],
                        "published design with companion change must create pending publication")
        pending = json.loads((self.art / "respond-publish.json").read_text())
        pub_set = pending.get("files", {})
        self.assertIn("04-hw-validation.md", pub_set,
                      "pending files must include companion local name")
        self.assertNotIn("03-design.md", pub_set,
                         "unchanged design must not be in pending files")
        self.assertNotIn("04-testplan.md", pub_set,
                         "unchanged primary must not be in pending files")

    def test_companion_only_publication_committed_accepts_correct_commit(self):
        import subprocess
        self._init_docs_repo()
        self.snapshot()
        self.cand("04-hw-validation.md").write_text(COMPANION_EDITED)
        raw_url = str(self.bare_repo)
        code, out, err = run("commit", "--artifact-dir", str(self.art),
                             "--staging", str(self.staging),
                             "--comment-id", "42",
                             "--docs-repo", str(self.docs_repo),
                             "--push-remote", "origin",
                             "--push-url", rh.redact_url(raw_url))
        self.assertEqual(code, 0, f"commit failed: {err}")
        # Create a docs commit with ONLY the companion change
        feature = self.docs_repo / "v1" / "my-feature"
        (feature / "hw-validation.md").write_text(COMPANION_EDITED)
        subprocess.run(["git", "-C", str(self.docs_repo), "add",
                        "v1/my-feature/hw-validation.md"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "commit", "-m",
                        "Design FEAT-123: companion update"],
                       check=True, capture_output=True)
        sha = subprocess.run(["git", "-C", str(self.docs_repo), "rev-parse", "HEAD"],
                             check=True, capture_output=True, text=True).stdout.strip()
        code, out, err = run("publication", "--artifact-dir", str(self.art),
                             "committed",
                             "--docs-repo", str(self.docs_repo),
                             "--sha", sha)
        self.assertEqual(code, 0, f"publication committed failed: {err}")
        result = json.loads(out)
        self.assertEqual(result["state"], "committed")
        # Verify actual git diff matches ONLY the companion path
        diff_out = subprocess.run(
            ["git", "-C", str(self.docs_repo), "diff", "--name-only", f"{sha}^", sha],
            check=True, capture_output=True, text=True).stdout.strip()
        self.assertEqual(diff_out, "v1/my-feature/hw-validation.md",
                         "docs commit must touch only the companion published path")

    def test_publication_committed_rejects_extra_path(self):
        import subprocess
        self._init_docs_repo()
        self.snapshot()
        self.cand("04-hw-validation.md").write_text(COMPANION_EDITED)
        raw_url = str(self.bare_repo)
        code, _, err = run("commit", "--artifact-dir", str(self.art),
                           "--staging", str(self.staging),
                           "--comment-id", "42",
                           "--docs-repo", str(self.docs_repo),
                           "--push-remote", "origin",
                           "--push-url", rh.redact_url(raw_url))
        self.assertEqual(code, 0, err)
        feature = self.docs_repo / "v1" / "my-feature"
        (feature / "hw-validation.md").write_text(COMPANION_EDITED)
        (feature / "design.md").write_text(DESIGN + "\nextra\n")
        subprocess.run(["git", "-C", str(self.docs_repo), "add", "."],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "commit", "-m",
                        "Design FEAT-123: too many paths"],
                       check=True, capture_output=True)
        sha = subprocess.run(["git", "-C", str(self.docs_repo), "rev-parse", "HEAD"],
                             check=True, capture_output=True, text=True).stdout.strip()
        code, _, err = run("publication", "--artifact-dir", str(self.art),
                           "committed",
                           "--docs-repo", str(self.docs_repo),
                           "--sha", sha)
        self.assertNotEqual(code, 0, "extra-path commit must be rejected")

    def test_publication_committed_rejects_wrong_content(self):
        import subprocess
        self._init_docs_repo()
        self.snapshot()
        self.cand("04-hw-validation.md").write_text(COMPANION_EDITED)
        raw_url = str(self.bare_repo)
        code, _, err = run("commit", "--artifact-dir", str(self.art),
                           "--staging", str(self.staging),
                           "--comment-id", "42",
                           "--docs-repo", str(self.docs_repo),
                           "--push-remote", "origin",
                           "--push-url", rh.redact_url(raw_url))
        self.assertEqual(code, 0, err)
        feature = self.docs_repo / "v1" / "my-feature"
        (feature / "hw-validation.md").write_text("wrong content\n")
        subprocess.run(["git", "-C", str(self.docs_repo), "add",
                        "v1/my-feature/hw-validation.md"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "commit", "-m",
                        "Design FEAT-123: bad content"],
                       check=True, capture_output=True)
        sha = subprocess.run(["git", "-C", str(self.docs_repo), "rev-parse", "HEAD"],
                             check=True, capture_output=True, text=True).stdout.strip()
        code, _, _ = run("publication", "--artifact-dir", str(self.art),
                         "committed",
                         "--docs-repo", str(self.docs_repo),
                         "--sha", sha)
        self.assertNotEqual(code, 0, "wrong-content commit must be rejected")

    def test_legacy_no_index_still_works(self):
        """Without validation-index.json, behavior is unchanged."""
        (self.art / "validation-index.json").unlink()
        result = self.snapshot()
        self.assertNotIn("04-hw-validation.md", result["files"])
        self.assertIn("04-testplan.md", result["files"])
        self.assertIsNone(result.get("index_digest"),
                          "legacy layout must have no index_digest")

    def test_companion_only_commit_records_index_digest(self):
        """The pending publication must include the index digest."""
        self._init_docs_repo()
        result = self.snapshot()
        self.assertIsNotNone(result.get("index_digest"),
                             "indexed layout must have an index_digest")
        self.cand("04-hw-validation.md").write_text(COMPANION_EDITED)
        code, out, err = run("commit", "--artifact-dir", str(self.art),
                             "--staging", str(self.staging),
                             "--comment-id", "42",
                             "--docs-repo", str(self.docs_repo),
                             "--push-remote", "origin",
                             "--push-url", rh.redact_url(str(self.bare_repo)))
        self.assertEqual(code, 0, f"commit failed: {err}")
        pending = json.loads((self.art / "respond-publish.json").read_text())
        self.assertIsNotNone(pending.get("index_digest"),
                             "pending publication must include index_digest")
        self.assertEqual(pending["index_digest"], result["index_digest"],
                         "pending index_digest must match the snapshot")


# Custom primary name + companion: used for end-to-end production path tests
CUSTOM_PRIMARY_CONTENT = """# Security Tests

#### TC-FR1-01: Auth check

Expected: 401 on bad creds.
"""
CUSTOM_PRIMARY_EDITED = """# Security Tests

#### TC-FR1-01: Auth check

Expected: 401 on bad credentials with detailed error message.
"""

CUSTOM_INDEX = {
    "schema_version": "1.0",
    "primary_testplan": "04-security-tests.md",
    "artifacts": [
        {"local": "04-security-tests.md", "published_as": "security-tests.md",
         "type": "testplan"},
        {"local": "04-hw-validation.md", "published_as": "hw-validation.md",
         "type": "companion", "purpose": "HW", "audience": "QE"},
    ],
}


class TestProductionPublicationPath(Base):
    """End-to-end publication test using the same runtime path the guide invokes.

    Uses a custom primary name (04-security-tests.md) plus a companion
    (04-hw-validation.md) to verify that staged validation operates on
    the actual verified inventory, not the hardcoded 04-testplan.md.
    """

    def setUp(self):
        super().setUp()
        # Remove the default testplan and set up custom primary
        (self.art / "04-testplan.md").unlink()
        (self.art / "04-security-tests.md").write_text(CUSTOM_PRIMARY_CONTENT)
        (self.art / "04-hw-validation.md").write_text(COMPANION)
        (self.art / "validation-index.json").write_text(json.dumps(CUSTOM_INDEX))
        self.meta = {
            "branch": "design/FEAT-456",
            "design_file_path": "v2/my-feature/design.md",
            "testplan_file_path": "v2/my-feature/security-tests.md",
        }
        (self.art / "publish-metadata.json").write_text(json.dumps(self.meta))

    def _init_docs_repo(self):
        """Create a docs repo with published content including published index."""
        import subprocess
        self.bare_repo = self.root / "docs-bare"
        self.docs_repo = self.root / "docs-work"
        subprocess.run(["git", "init", "--bare", str(self.bare_repo)],
                       check=True, capture_output=True)
        subprocess.run(["git", "clone", str(self.bare_repo), str(self.docs_repo)],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "config",
                        "user.email", "test@test.local"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "config",
                        "user.name", "Test"], check=True, capture_output=True)
        feature = self.docs_repo / "v2" / "my-feature"
        feature.mkdir(parents=True)
        (feature / "design.md").write_text(DESIGN)
        (feature / "security-tests.md").write_text(CUSTOM_PRIMARY_CONTENT)
        (feature / "hw-validation.md").write_text(COMPANION)
        # Generate published index with the existing transform
        vi = rh._load_vi()
        published_index = vi.transform_for_publish(CUSTOM_INDEX)
        (feature / "validation-index.json").write_text(
            json.dumps(published_index, indent=2) + "\n")
        subprocess.run(["git", "-C", str(self.docs_repo), "add", "."],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "commit", "-m", "init"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "push"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "checkout", "-b",
                        "design/FEAT-456"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "push", "-u", "origin",
                        "design/FEAT-456"], check=True, capture_output=True)

    def test_full_production_path_companion_only(self):
        """Full production path: snapshot -> commit -> prepare -> copy/stage
        -> docs commit -> publication committed verifier.

        Companion-only edit with unchanged index, design, and custom primary.
        Uses prepare's publish set to determine what to copy, NOT a
        hand-written expected commit.
        """
        import subprocess, shutil
        self._init_docs_repo()

        # 1. Snapshot with index digest tracking
        snap = self.snapshot()
        self.assertIn("04-security-tests.md", snap["files"],
                      "snapshot must include custom primary")
        self.assertIn("04-hw-validation.md", snap["files"],
                      "snapshot must include companion")
        self.assertIsNotNone(snap.get("index_digest"),
                             "snapshot must record index digest")

        # 2. Edit only the companion in staging candidate
        self.cand("04-hw-validation.md").write_text(COMPANION_EDITED)

        # 3. Commit boundary
        raw_url = str(self.bare_repo)
        push_url = rh.redact_url(raw_url)
        code, out, err = run("commit", "--artifact-dir", str(self.art),
                             "--staging", str(self.staging),
                             "--comment-id", "99",
                             "--docs-repo", str(self.docs_repo),
                             "--push-remote", "origin",
                             "--push-url", push_url)
        self.assertEqual(code, 0, f"commit failed: {err}")
        result = json.loads(out)
        self.assertIn("04-hw-validation.md", result["written"],
                      "companion must be in written list")
        self.assertNotIn("04-security-tests.md", result["written"],
                         "unchanged custom primary must not be written")
        self.assertNotIn("03-design.md", result["written"],
                         "unchanged design must not be written")
        self.assertTrue(result["pending_publication"])
        # Verify pending publication has index_digest
        pending = json.loads((self.art / "respond-publish.json").read_text())
        self.assertEqual(pending["index_digest"], snap["index_digest"])

        # 4. Publication prepare (the production pre-write gate)
        code, out, err = run("publication", "--artifact-dir", str(self.art),
                             "prepare", "--docs-repo", str(self.docs_repo))
        self.assertEqual(code, 0, f"prepare failed: {err}")
        status = json.loads(out)
        self.assertEqual(status["status"], "pending-publish",
                         "prepare must return pending-publish for a valid state")

        # 5. Use the publish set to do the actual file copies
        #    (reproducing the guide's copy/stage sequence, not a hand-written commit)
        publish_set = status["publish"]
        companion_pub_path = "v2/my-feature/hw-validation.md"
        self.assertIn(companion_pub_path, publish_set,
                      "publish set must include companion's published path")
        self.assertEqual(publish_set[companion_pub_path], "write")
        # Design and custom primary must NOT be in the publish set
        self.assertNotIn("v2/my-feature/design.md", publish_set)
        self.assertNotIn("v2/my-feature/security-tests.md", publish_set)

        # Copy exactly the files in the publish set
        for docs_path, action in publish_set.items():
            if action == "write":
                # Map published path back to local file via pending target
                paths_map = rh._published_paths(pending["target"])
                local_map = {v: k for k, v in paths_map.items()}
                local_name = local_map.get(docs_path)
                self.assertIsNotNone(local_name,
                                     f"publish path {docs_path} must map back to a local file")
                src = self.art / local_name
                dst = self.docs_repo / docs_path
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(src), str(dst))
                subprocess.run(["git", "-C", str(self.docs_repo), "add", docs_path],
                               check=True, capture_output=True)

        # 6. Create docs commit
        subprocess.run(["git", "-C", str(self.docs_repo), "commit", "-m",
                        "Design FEAT-456: address review feedback"],
                       check=True, capture_output=True)
        sha = subprocess.run(["git", "-C", str(self.docs_repo), "rev-parse", "HEAD"],
                             check=True, capture_output=True, text=True).stdout.strip()

        # 7. Verify with publication committed
        code, out, err = run("publication", "--artifact-dir", str(self.art),
                             "committed", "--docs-repo", str(self.docs_repo),
                             "--sha", sha)
        self.assertEqual(code, 0, f"publication committed failed: {err}")
        result = json.loads(out)
        self.assertEqual(result["state"], "committed")

        # 8. Assert exact staged/committed paths — ONLY the companion changed
        diff_out = subprocess.run(
            ["git", "-C", str(self.docs_repo), "diff", "--name-only", f"{sha}^", sha],
            check=True, capture_output=True, text=True).stdout.strip()
        self.assertEqual(diff_out, companion_pub_path,
                         "docs commit must touch only the companion published path")

        # 9. Assert unchanged files at docs repo
        self.assertEqual(
            (self.docs_repo / "v2/my-feature/design.md").read_text(), DESIGN,
            "design must be unchanged")
        self.assertEqual(
            (self.docs_repo / "v2/my-feature/security-tests.md").read_text(),
            CUSTOM_PRIMARY_CONTENT,
            "custom primary testplan must be unchanged")
        self.assertEqual(
            (self.docs_repo / "v2/my-feature/hw-validation.md").read_text(),
            COMPANION_EDITED,
            "companion must have the edited content")
        # Published index must be unchanged
        pub_index = json.loads(
            (self.docs_repo / "v2/my-feature/validation-index.json").read_text())
        self.assertEqual(pub_index["primary_testplan"], "security-tests.md",
                         "published index primary must be unchanged")

        # 10. Local validation-index.json must be unchanged
        local_index = json.loads(
            (self.art / "validation-index.json").read_text())
        self.assertEqual(local_index, CUSTOM_INDEX,
                         "local validation-index.json must be unchanged")

    def test_full_production_path_primary_only(self):
        """Full production path: custom primary edit with unchanged companion.

        This is the regression that the diagnostic exposed: before the fix,
        _published_paths keyed the primary by TESTPLAN ("04-testplan.md")
        instead of the actual indexed primary ("04-security-tests.md"),
        causing prepare to return local-only with an empty publish set.
        """
        import subprocess, shutil
        self._init_docs_repo()

        # 1. Snapshot
        snap = self.snapshot()
        self.assertIn("04-security-tests.md", snap["files"])
        self.assertIn("04-hw-validation.md", snap["files"])

        # 2. Edit ONLY the custom primary in staging candidate
        self.cand("04-security-tests.md").write_text(CUSTOM_PRIMARY_EDITED)

        # 3. Commit boundary
        raw_url = str(self.bare_repo)
        push_url = rh.redact_url(raw_url)
        code, out, err = run("commit", "--artifact-dir", str(self.art),
                             "--staging", str(self.staging),
                             "--comment-id", "88",
                             "--docs-repo", str(self.docs_repo),
                             "--push-remote", "origin",
                             "--push-url", push_url)
        self.assertEqual(code, 0, f"commit failed: {err}")
        result = json.loads(out)
        self.assertIn("04-security-tests.md", result["written"],
                      "custom primary must be in written list")
        self.assertNotIn("04-hw-validation.md", result["written"],
                         "unchanged companion must not be written")
        self.assertTrue(result["pending_publication"])
        # Verify pending has custom primary in files, not 04-testplan.md
        pending = json.loads((self.art / "respond-publish.json").read_text())
        self.assertIn("04-security-tests.md", pending["files"],
                      "pending files must include the custom primary")
        self.assertNotIn("04-testplan.md", pending["files"],
                         "pending files must not have hardcoded testplan name")
        # Verify target carries primary_local
        self.assertEqual(pending["target"].get("primary_local"),
                         "04-security-tests.md",
                         "target must carry primary_local for custom-named primary")

        # 4. Publication prepare (the production pre-write gate)
        code, out, err = run("publication", "--artifact-dir", str(self.art),
                             "prepare", "--docs-repo", str(self.docs_repo))
        self.assertEqual(code, 0, f"prepare failed: {err}")
        status = json.loads(out)
        self.assertEqual(status["status"], "pending-publish",
                         "prepare must return pending-publish (not local-only)")

        # 5. Use the publish set for scoped docs write
        publish_set = status["publish"]
        primary_pub_path = "v2/my-feature/security-tests.md"
        self.assertIn(primary_pub_path, publish_set,
                      "publish set must include custom primary's published path")
        self.assertEqual(publish_set[primary_pub_path], "write")
        # Companion and design must NOT be in the publish set
        self.assertNotIn("v2/my-feature/design.md", publish_set)
        self.assertNotIn("v2/my-feature/hw-validation.md", publish_set)

        # Copy exactly the files in the publish set
        for docs_path, action in publish_set.items():
            if action == "write":
                paths_map = rh._published_paths(pending["target"])
                local_map = {v: k for k, v in paths_map.items()}
                local_name = local_map.get(docs_path)
                self.assertIsNotNone(local_name,
                                     f"publish path {docs_path} must map to a local file")
                src = self.art / local_name
                dst = self.docs_repo / docs_path
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(src), str(dst))
                subprocess.run(["git", "-C", str(self.docs_repo), "add", docs_path],
                               check=True, capture_output=True)

        # 6. Create docs commit
        subprocess.run(["git", "-C", str(self.docs_repo), "commit", "-m",
                        "Design FEAT-456: update custom primary"],
                       check=True, capture_output=True)
        sha = subprocess.run(["git", "-C", str(self.docs_repo), "rev-parse", "HEAD"],
                             check=True, capture_output=True, text=True).stdout.strip()

        # 7. Verify with publication committed
        code, out, err = run("publication", "--artifact-dir", str(self.art),
                             "committed", "--docs-repo", str(self.docs_repo),
                             "--sha", sha)
        self.assertEqual(code, 0, f"publication committed failed: {err}")
        self.assertEqual(json.loads(out)["state"], "committed")

        # 8. Assert exact staged/committed paths — ONLY the primary changed
        diff_out = subprocess.run(
            ["git", "-C", str(self.docs_repo), "diff", "--name-only", f"{sha}^", sha],
            check=True, capture_output=True, text=True).stdout.strip()
        self.assertEqual(diff_out, primary_pub_path,
                         "docs commit must touch only the custom primary published path")

        # 9. Assert unchanged files at docs repo
        self.assertEqual(
            (self.docs_repo / "v2/my-feature/design.md").read_text(), DESIGN,
            "design must be unchanged")
        self.assertEqual(
            (self.docs_repo / "v2/my-feature/security-tests.md").read_text(),
            CUSTOM_PRIMARY_EDITED,
            "custom primary must have the edited content")
        self.assertEqual(
            (self.docs_repo / "v2/my-feature/hw-validation.md").read_text(),
            COMPANION,
            "companion must be unchanged")
        # Published index and local index must be unchanged
        pub_index = json.loads(
            (self.docs_repo / "v2/my-feature/validation-index.json").read_text())
        self.assertEqual(pub_index["primary_testplan"], "security-tests.md")
        self.assertEqual(
            json.loads((self.art / "validation-index.json").read_text()),
            CUSTOM_INDEX)


class TestIndexPreflight(Base):
    """Negative cases: invalid index, mapping drift, non-file index.

    These test the pre-write gate at the real handler level, asserting
    that no docs, index, or approval state is mutated on preflight refusal.
    """

    def setUp(self):
        super().setUp()
        (self.art / "04-testplan.md").unlink()
        (self.art / "04-security-tests.md").write_text(CUSTOM_PRIMARY_CONTENT)
        (self.art / "04-hw-validation.md").write_text(COMPANION)
        (self.art / "validation-index.json").write_text(json.dumps(CUSTOM_INDEX))
        self.meta = {
            "branch": "design/FEAT-456",
            "design_file_path": "v2/my-feature/design.md",
            "testplan_file_path": "v2/my-feature/security-tests.md",
        }
        (self.art / "publish-metadata.json").write_text(json.dumps(self.meta))

    def test_directory_index_not_treated_as_legacy(self):
        """validation-index.json that is a directory must fail, not fall
        through to legacy behavior.  Static: no docs-repo needed."""
        (self.art / "validation-index.json").unlink()
        (self.art / "validation-index.json").mkdir()
        code, _, err = run("snapshot", "--artifact-dir", str(self.art),
                           "--staging", str(self.root / "bad-staging"))
        self.assertNotEqual(code, 0, "directory index must stop snapshot")
        self.assertIn("not a regular file", err)
        self.assertFalse((self.root / "bad-staging").exists()
                         and any((self.root / "bad-staging").iterdir()),
                         "no staging output on failure")

    def test_dangling_symlink_index_not_treated_as_legacy(self):
        """validation-index.json that is a dangling symlink must fail.
        Static: no docs-repo needed."""
        (self.art / "validation-index.json").unlink()
        (self.art / "validation-index.json").symlink_to("/nonexistent")
        code, _, err = run("snapshot", "--artifact-dir", str(self.art),
                           "--staging", str(self.root / "bad-staging"))
        self.assertNotEqual(code, 0, "symlink index must stop snapshot")
        self.assertIn("symlink", err)

    def test_index_drift_blocks_commit(self):
        """Index changed between snapshot and commit must block.
        Static: no docs-repo needed for the drift detection itself."""
        import copy
        self.snapshot()
        self.cand("04-hw-validation.md").write_text(COMPANION_EDITED)
        # Mutate the index after snapshot (deep copy to avoid polluting CUSTOM_INDEX)
        mutated = copy.deepcopy(CUSTOM_INDEX)
        mutated["primary_testplan"] = "04-hw-validation.md"
        mutated["artifacts"] = list(reversed(mutated["artifacts"]))
        mutated["artifacts"][0]["type"] = "testplan"
        mutated["artifacts"][1]["type"] = "companion"
        mutated["artifacts"][1]["purpose"] = "HW"
        mutated["artifacts"][1]["audience"] = "QE"
        (self.art / "validation-index.json").write_text(json.dumps(mutated))
        code, _, err = run("commit", "--artifact-dir", str(self.art),
                           "--staging", str(self.staging))
        self.assertEqual(code, rh.EXIT_STALE,
                         "index drift must block commit with EXIT_STALE")
        self.assertIn("validation-index.json changed", err)
        # Canonical files must be unchanged
        self.assertEqual(
            (self.art / "04-hw-validation.md").read_text(), COMPANION,
            "no canonical file mutation on blocked commit")
        self.assertFalse((self.art / "respond-publish.json").exists(),
                         "no pending publication on blocked commit")

    def test_index_drift_blocks_publication_prepare(self):
        """Index changed between commit and publication must block prepare."""
        import copy
        self._init_docs_repo()
        self.snapshot()
        self.cand("04-hw-validation.md").write_text(COMPANION_EDITED)
        raw_url = str(self.bare_repo)
        push_url = rh.redact_url(raw_url)
        code, _, err = run("commit", "--artifact-dir", str(self.art),
                           "--staging", str(self.staging),
                           "--comment-id", "42",
                           "--docs-repo", str(self.docs_repo),
                           "--push-remote", "origin",
                           "--push-url", push_url)
        self.assertEqual(code, 0, err)
        # Mutate the local index after commit (keep it valid but different)
        drifted = copy.deepcopy(CUSTOM_INDEX)
        drifted["artifacts"][1]["purpose"] = "Changed"
        (self.art / "validation-index.json").write_text(json.dumps(drifted))
        code, out, err = run("publication", "--artifact-dir", str(self.art),
                             "prepare", "--docs-repo", str(self.docs_repo))
        self.assertNotEqual(code, 0, "index drift must block prepare")
        status = json.loads(out)
        self.assertIn("validation-index.json changed", str(status.get("blocked")))
        self.assertEqual(status["status"], "blocked")
        # Pending publication record must be preserved (not cleared)
        self.assertTrue((self.art / "respond-publish.json").exists())

    def _init_docs_repo(self):
        """Create a docs repo with published content including published index."""
        import subprocess
        self.bare_repo = self.root / "docs-bare"
        self.docs_repo = self.root / "docs-work"
        subprocess.run(["git", "init", "--bare", str(self.bare_repo)],
                       check=True, capture_output=True)
        subprocess.run(["git", "clone", str(self.bare_repo), str(self.docs_repo)],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "config",
                        "user.email", "test@test.local"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "config",
                        "user.name", "Test"], check=True, capture_output=True)
        feature = self.docs_repo / "v2" / "my-feature"
        feature.mkdir(parents=True)
        (feature / "design.md").write_text(DESIGN)
        (feature / "security-tests.md").write_text(CUSTOM_PRIMARY_CONTENT)
        (feature / "hw-validation.md").write_text(COMPANION)
        vi = rh._load_vi()
        published_index = vi.transform_for_publish(CUSTOM_INDEX)
        (feature / "validation-index.json").write_text(
            json.dumps(published_index, indent=2) + "\n")
        subprocess.run(["git", "-C", str(self.docs_repo), "add", "."],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "commit", "-m", "init"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "push"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "checkout", "-b",
                        "design/FEAT-456"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "push", "-u", "origin",
                        "design/FEAT-456"], check=True, capture_output=True)

    def test_published_mapping_mismatch_blocks_prepare(self):
        """When the published index at the docs root has a different artifact
        set than the pending target, prepare must block."""
        import subprocess
        self._init_docs_repo()
        self.snapshot()
        self.cand("04-hw-validation.md").write_text(COMPANION_EDITED)
        raw_url = str(self.bare_repo)
        push_url = rh.redact_url(raw_url)
        code, _, err = run("commit", "--artifact-dir", str(self.art),
                           "--staging", str(self.staging),
                           "--comment-id", "42",
                           "--docs-repo", str(self.docs_repo),
                           "--push-remote", "origin",
                           "--push-url", push_url)
        self.assertEqual(code, 0, err)
        # Mutate the published index at the docs repo (add an extra artifact)
        feature = self.docs_repo / "v2" / "my-feature"
        (feature / "extra-tests.md").write_text("# Extra\n")
        pub_index = json.loads((feature / "validation-index.json").read_text())
        pub_index["artifacts"].append(
            {"file": "extra-tests.md", "type": "companion",
             "purpose": "Extra", "audience": "Dev"})
        (feature / "validation-index.json").write_text(
            json.dumps(pub_index, indent=2) + "\n")
        subprocess.run(["git", "-C", str(self.docs_repo), "add", "."],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "commit", "-m",
                        "add extra artifact"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.docs_repo), "push"],
                       check=True, capture_output=True)
        code, out, err = run("publication", "--artifact-dir", str(self.art),
                             "prepare", "--docs-repo", str(self.docs_repo))
        self.assertNotEqual(code, 0, "mapping mismatch must block prepare")
        status = json.loads(out)
        self.assertEqual(status["status"], "blocked")
        # At least one blocked reason must mention the mapping
        self.assertTrue(
            any("artifact set" in b or "content changed" in b
                for b in status.get("blocked", [])),
            f"blocked reasons must mention artifact set: {status['blocked']}")

    def test_legacy_snapshot_has_no_index_digest(self):
        """Legacy layout: index_digest is None; no drift check can fire.
        Static: distinguishes unrun indexed runtime from legacy path."""
        (self.art / "validation-index.json").unlink()
        (self.art / "04-security-tests.md").unlink()
        (self.art / "04-hw-validation.md").unlink()
        (self.art / "04-testplan.md").write_text(TESTPLAN)
        (self.art / "publish-metadata.json").unlink()
        result = self.snapshot()
        self.assertIsNone(result.get("index_digest"),
                          "legacy layout must not have index_digest")
        self.assertIn("04-testplan.md", result["files"])
        # Commit with no index must succeed without drift check
        self.cand("03-design.md").write_text(
            self.cand("03-design.md").read_text().replace("30 seconds", "10 seconds"))
        code, out, _ = run("commit", "--artifact-dir", str(self.art),
                           "--staging", str(self.staging))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["written"], ["03-design.md"])

    def test_custom_primary_does_not_track_hardcoded_testplan(self):
        """When an index defines a custom primary, snapshot tracks the actual
        primary name and does not add the hardcoded 04-testplan.md.  Static."""
        result = self.snapshot()
        self.assertIn("04-security-tests.md", result["files"],
                      "snapshot must include the custom primary")
        # Hardcoded 04-testplan.md must NOT be in the files record at all
        self.assertNotIn("04-testplan.md", result["files"],
                         "04-testplan.md must not appear when a custom primary is defined")


if __name__ == "__main__":
    unittest.main()
