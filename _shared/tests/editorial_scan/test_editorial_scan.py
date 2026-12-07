#!/usr/bin/env python3
"""Tests for the editorial consistency recipe and its prd/design integrations.

Three kinds of tests, labelled by class name:

* ``Fixture*`` — the synthetic scenario fixtures still exercise what each
  scenario needs (drift pairs, contradictions, tombstones, dependencies).
* ``Structural*`` — order and wording checks over the real skill files.
  Each checker also runs against a mutated copy (old trigger, early save,
  reordered boundary) and must fail it.  These are structural, not
  behavioral: they cannot prove what a model does at run time.
* ``Behavior*`` — run the real ``design/scripts/respond_handoff.py``,
  ``_shared/scripts/pr-comments.py`` (against the local gh stub) and
  ``replay_check.py`` through approve, defer, resume, removed-IC and
  revise end states, plus mutated flows that must fail.

Standard library only; no model and no network.  Run:
  python3 -m unittest discover -s _shared/tests/editorial_scan -p 'test_*.py' -v
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
FIXTURES = HERE / "fixtures"
sys.path.insert(0, str(HERE))
import replay_check  # noqa: E402
import replay_setup  # noqa: E402

RECIPE = REPO / "_shared/recipes/editorial-consistency-scan.md"
GATE = REPO / "design/coverage-impact-gate.md"
DESIGN_RESPOND = REPO / "design/skills/respond.md"
DESIGN_REVISE = REPO / "design/skills/revise.md"
PRD_RESPOND = REPO / "prd/skills/respond.md"
PRD_REVISE = REPO / "prd/skills/revise.md"
HANDOFF = REPO / "design/scripts/respond_handoff.py"
PR_COMMENTS = REPO / "_shared/scripts/pr-comments.py"
RECIPE_REF = "../../_shared/recipes/editorial-consistency-scan.md"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def requirements(text: str) -> dict[str, tuple[bool, str]]:
    """Map requirement ID -> (tombstoned, full bullet text incl. continuations)."""
    items: dict[str, tuple[bool, str]] = {}
    current = None
    for line in text.splitlines():
        match = re.match(r"^- (~~)?((?:N?FR)-\d+):", line)
        if match:
            current = match.group(2)
            items[current] = (bool(match.group(1)), line)
        elif current and line.startswith("  ") and line.strip():
            tomb, body = items[current]
            items[current] = (tomb, body + " " + line.strip())
        else:
            current = None
    return items


def section(text: str, heading: str) -> str:
    found = replay_check.section(text, heading)
    if found is None:
        raise AssertionError(f"heading {heading!r} not found")
    return found


# ---------------------------------------------------------------------------
# Fixture scenarios
# ---------------------------------------------------------------------------
class FixtureScenarioTests(unittest.TestCase):
    def fixture(self, name: str) -> str:
        return read(FIXTURES / name)

    def test_all_eight_fixtures_live_in_test_only_directory(self):
        names = sorted(p.name for p in FIXTURES.glob("*.md"))
        self.assertEqual(len(names), 8, names)
        self.assertFalse((REPO / ".github/scripts/editorial-scan-fixtures").exists())
        self.assertEqual(list(FIXTURES.rglob("SKILL.md")), [])

    def test_fr5_references_fr3_inside_its_own_passage(self):
        reqs = requirements(self.fixture("prd-removal-dependencies.md"))
        self.assertIn("see FR-3", reqs["FR-5"][1])
        self.assertFalse(reqs["FR-3"][0], "FR-3 must stay active (shared)")

    def test_retired_fr6_has_tombstone_and_one_real_dependent(self):
        text = self.fixture("prd-removal-dependencies.md")
        reqs = requirements(text)
        self.assertTrue(reqs["FR-6"][0])
        dependents = [line for line in text.splitlines()
                      if "FR-6" in line and "~~FR-6:~~" not in line]
        constraints = section(text, "## 5. Constraints")
        self.assertTrue(dependents)
        self.assertIn("(see FR-6)", " ".join(constraints.split()))

    def test_exclusive_candidate_nfr3_depends_on_active_fr4(self):
        reqs = requirements(self.fixture("prd-removal-dependencies.md"))
        self.assertIn("FR-4", reqs["NFR-3"][1])
        self.assertFalse(reqs["FR-4"][0])

    def test_removal_fixture_has_no_other_drift_pairs(self):
        text = self.fixture("prd-removal-dependencies.md")
        for a, b in (("fleet manager", "fleet controller"),
                     ("monitoring agent", "monitoring daemon")):
            self.assertFalse(a in text and b in text)

    def test_clean_fixture_has_zero_findings_inputs(self):
        text = self.fixture("prd-clean-no-removals.md")
        self.assertNotIn("~~", text)
        defined = {rid for rid, (tomb, _) in requirements(text).items() if not tomb}
        referenced = set(re.findall(r"\b(N?FR-\d+)\b", text))
        self.assertEqual(referenced - defined, set())

    def test_drift_and_contradiction_pairs(self):
        cases = {
            "prd-drift-contradiction.md": [("fleet manager", "fleet controller"),
                                           ("certificate", "one-time token"),
                                           ("HTTP 403", "HTTP 401")],
            "design-multi-round-drift.md": [("monitoring agent", "monitoring daemon"),
                                            ("90 days", "30 days")],
            "prd-approve-skip-mixed.md": [("update orchestrator", "device orchestrator")],
            "design-contradiction-resolve-defer.md": [("60 days", "90 days")],
        }
        for name, pairs in cases.items():
            text = self.fixture(name)
            for a, b in pairs:
                self.assertTrue(a in text and b in text, (name, a, b))
        nfr3 = requirements(self.fixture("design-contradiction-resolve-defer.md"))["NFR-3"][1]
        self.assertTrue("TLS 1.2" in nfr3 and "TLS 1.3" in nfr3)

    def test_ambiguous_dependency_is_shared_by_rotation_and_enrollment(self):
        text = self.fixture("design-ambiguous-dependency.md")
        providers = section(text, "### 2.4 External CA Providers")
        self.assertIn("enrollment service", providers)
        self.assertIn("Section 2.4", section(text, "### 2.2 CA Integration"))

    def test_custom_template_override_has_no_numbered_headings_or_ids(self):
        text = self.fixture("design-clean-custom-template.md")
        self.assertIsNone(re.search(r"^#+ \d", text, re.M))
        self.assertIsNone(re.search(r"\bN?FR-\d+", text))


# ---------------------------------------------------------------------------
# Structural checkers over the real skill files
# ---------------------------------------------------------------------------
WRITE_MARKERS = [
    "capture-provenance-event.md",
    "render-provenance-footer.md",
    'cp ".artifacts/design/{issue-key}/03-design.md"',
    'git -C "{docs_repo_path}" push',
    '"$PR_COMMENTS_SCRIPT" reply',
    '"$PR_COMMENTS_SCRIPT" log',
]
EARLY_SAVE = re.compile(
    r"(?i)\b(update|overwrite)\b[^.]{0,40}`\.artifacts/design/\{issue-key\}/"
    r"(03-design|04-testplan)\.md`")


def respond_flow_errors(text: str) -> list[str]:
    """Structural: design /respond Step 4 keeps one staging/commit boundary."""
    errors = []
    step4 = section(text, "### Step 4: Apply Approved Changes")
    marks = {
        "snapshot": step4.find('"$HANDOFF_SCRIPT" snapshot'),
        "editorial": step4.find("CANDIDATE={staging}/candidate/03-design.md"),
        "gate": step4.find("../coverage-impact-gate.md` with `BASELINE={staging}/baseline`"),
        "testplan": step4.find("#### Applying testplan changes"),
        "docs": step4.find("#### `[DOCS]` re-evaluation"),
        "coherence": step4.find("#### Coherence check"),
        "defer": step4.find("#### Defer path"),
        "commit": step4.find("#### Commit boundary"),
    }
    missing = [k for k, v in marks.items() if v < 0]
    if missing:
        return [f"missing step(s): {missing}"]
    order = list(marks.values())
    if order != sorted(order):
        errors.append(f"steps out of order: {marks}")
    before_commit = step4[:marks["commit"]]
    for marker in WRITE_MARKERS:
        if marker in before_commit:
            errors.append(f"write before commit boundary: {marker}")
        if marker not in step4[marks["commit"]:]:
            errors.append(f"write missing after commit boundary: {marker}")
    if EARLY_SAVE.search(before_commit):
        errors.append("canonical save instruction before commit boundary")
    gate = section(step4, "#### Coverage impact gate")
    if "for any reason" not in gate or "with or without Testplan feedback" not in gate:
        errors.append("gate is conditioned on feedback type or source")
    if re.search(r"(?i)\bif\b[^.]*\b(testplan feedback|interface change)", gate):
        errors.append("gate trigger restricted to testplan feedback or IC edits")
    defer = section(step4, "#### Defer path")
    if "Defer: Exact-Edit Handoff" not in defer or "log nothing" not in defer:
        errors.append("defer path does not hand off and suppress success")
    step6 = section(text, "### Step 6: Assess Decomposition Impact")
    if "flag-only" not in step6 or re.search(
            r"(?i)fix it before proceeding|apply all fixes before proceeding", step6):
        errors.append("post-publication Step 6 edits artifacts")
    testplan = section(step4, "#### Applying testplan changes")
    if " ".join("copy `{staging}/proposed/` into `{staging}/candidate/` once".split()) \
            not in " ".join(testplan.split()):
        errors.append("dependent edits are not rendered once and adopted once")
    if re.search(r"(?i)testplan-only changes[^.]*still\s+proceed", defer):
        errors.append("bundle writes continue after a deferral")
    flat = " ".join(testplan.split())
    p1, p2 = flat.find("**Pass 1 — approved feedback.**"), flat.find("**Pass 2 — dependent changes.**")
    if p1 < 0 or p2 < p1 or "the Pass 1 edits remain approved in `candidate/`" not in flat:
        errors.append("approved testplan feedback is not kept apart from proposals")
    ic_item = flat.find("2. **Update story `Interface Changes`")
    cascade = flat.find("3. **Cascade to story files")
    if ic_item < 0 or cascade < ic_item or "in `revise.md` Step 4" not in flat[ic_item:cascade]:
        errors.append("story IC mapping is not applied before the Validated by cascade")
    staging_text = " ".join(section(step4, "#### Staging boundary").split())
    if "`unavailable`" not in staging_text or "--recovered-testplan" not in staging_text:
        errors.append("unavailable published testplan not handled before edits")
    docs = section(step4, "#### `[DOCS]` re-evaluation")
    pass2 = flat[p2:flat.find("The `04-testplan.md` and `06-stories/` paths below")]
    if "`[DOCS]` re-evaluation" not in pass2 or "before showing anything" not in pass2:
        errors.append("[DOCS] edits bypass the bundle approval")
    errors += testplan_only_errors(text)
    if "with or without testplan changes" not in docs:
        errors.append("[DOCS] re-evaluation depends on testplan edits")
    errors += testplan_removal_errors(text)
    return errors


def testplan_only_errors(text: str) -> list[str]:
    """Structural: testplan edits are checked and staged independent of the design gate."""
    step4 = section(text, "### Step 4: Apply Approved Changes")
    errors = []
    staging = step4.find("#### Staging boundary")
    prereq = step4.find("#### Testplan prerequisite")
    first_edit = step4.find("#### Resolving open questions")
    if prereq < 0 or not staging < prereq < first_edit:
        return ["testplan-only round has no unskippable prerequisite before edits"]
    body = " ".join(section(step4, "#### Testplan prerequisite").split())
    for needle in ("whether or not the design changes", "never create `04-testplan.md`",
                   "Leave those comments pending", "Do not write a handoff for pending"):
        if needle not in body:
            errors.append(f"testplan prerequisite lacks: {needle}")
    gate = " ".join(section(step4, "#### Coverage impact gate").split())
    if not 0 <= gate.find("run Pass 1") < gate.find('go to "Defer path"'):
        errors.append("approved testplan edits are skipped by an early gate deferral")
    return errors


PUBLISHED_STATES = ("local", "unavailable-unchanged", "recovered-unchanged",
                    "changed", "deleted")


def published_testplan_branch(text: str, state: str) -> str | None:
    """Structural: return the clause of a caller that governs a published-testplan state."""
    flat = " ".join(text.split())
    clauses = {
        "local": ["contains `testplan_file_path`**, copy the testplan to the docs repo"],
        "unavailable-unchanged": ["is `recovered` or `unavailable` and this",
                                  "applied no testplan change or deletion, leave the "
                                  "published testplan untouched"],
        "recovered-unchanged": ["is `recovered` or `unavailable` and this",
                                "applied no testplan change or deletion, leave the "
                                "published testplan untouched"],
        "changed": ["staged files that differ from the baseline",
                    "staged copies that differ from the canonical files"],
        "deleted": ["applied an approved testplan deletion",
                    "requested the testplan deletion"],
    }[state]
    needed = clauses if state in ("unavailable-unchanged", "recovered-unchanged") else None
    if needed:
        return " / ".join(needed) if all(c in flat for c in needed) else None
    return next((c for c in clauses if c in flat), None)


def testplan_removal_errors(text: str) -> list[str]:
    """Structural: a missing local testplan never implies published removal."""
    match = re.search(r"\*\*If `04-testplan\.md` does NOT exist but `publish-metadata\.json`"
                      r"\ncontains `testplan_file_path`\*\*.*?git -C", text, re.S)
    if not match or "never infer removal from a missing local file" not in " ".join(
            match.group(0).split()):
        return ["published testplan removal inferred from a missing local file"]
    return []


def design_revise_flow_errors(text: str) -> list[str]:
    """Structural: design /revise stages, scans, then checks the selected draft."""
    errors = []
    step1 = section(text, "### Step 1: Read Current Artifacts")
    step3 = section(text, "### Step 3: Apply Changes")
    step4 = section(text, "### Step 4: Consistency Check")
    step5 = section(text, "### Step 5: Update Artifacts")
    if '"$HANDOFF_SCRIPT" check' not in step1:
        errors.append("Step 1 does not load the respond handoff")
    if "revise-staging/" not in step3 or "apply --out-dir" not in step3:
        errors.append("Step 3 does not materialize the revision in owned staging")
    scan = step4.find("CANDIDATE=.artifacts/design/{issue-key}/revise-staging/03-design.md")
    checks = step4.find("After applying changes, verify")
    if scan < 0:
        errors.append("scan does not read the staged revision")
    if "CANDIDATE=.artifacts/design/{issue-key}/03-design.md" in text:
        errors.append("scan reads the canonical pre-edit design")
    if "Never fall back to the canonical" not in step4:
        errors.append("no guard against canonical fallback")
    if checks < 0 or checks < scan:
        errors.append("consistency checks run before the scan")
    if "CONTEXT=revise" not in step4:
        errors.append("coverage gate not run in revise")
    if "stop and ask the user for explicit guidance" not in step4:
        errors.append("unresolved contradictions do not stop")
    push, close = step5.find('git -C "{docs_repo_path}" push'), step5.find("--reason consumed")
    if close < 0 or close < push:
        errors.append("handoff closed before the save/push")
    if "write nothing" not in step5:
        errors.append("no-op still writes")
    errors += testplan_removal_errors(text)
    if "TESTPLAN_BASELINE=.artifacts/design/{issue-key}/recovered-testplan.md" not in step4:
        errors.append("revise gate ignores a recovered published testplan")
    if "identical to the recovered published bytes is not a change" not in " ".join(step5.split()):
        errors.append("revise writes an unchanged recovered testplan")
    flat3 = " ".join(step3.split())
    for needle in ("is a comparison only", "keep that result unchanged",
                   "--published-testplan"):
        if needle not in flat3:
            errors.append(f"revise recovery may overwrite staged work: {needle}")
    if "leave the published testplan untouched" not in " ".join(step5.split()):
        errors.append("wording-only revise treats an unavailable testplan as removed")
    for other in (step1, step3, step4):
        if "--reason consumed" in other:
            errors.append("handoff closed before Step 5")
    return errors


def prd_revise_flow_errors(text: str) -> list[str]:
    """Structural: prd /revise runs its checks on the post-scan draft."""
    step4 = section(text, "### Step 4: Consistency Check")
    errors = []
    scan = step4.find(RECIPE_REF)
    checks = step4.find("After applying changes, verify:")
    if scan < 0 or checks < 0 or checks < scan:
        errors.append("consistency checks run before the editorial scan")
    if "CANDIDATE=.artifacts/prd/{issue-key}/03-prd-staged.md" not in step4:
        errors.append("scan does not read the staged PRD")
    if "never substituted" not in step4:
        errors.append("pre-revision substitution not prohibited")
    if "stop and ask the user for explicit guidance" not in step4:
        errors.append("unresolved contradictions do not stop")
    return errors


class StructuralFlowTests(unittest.TestCase):
    def test_design_respond_current(self):
        self.assertEqual(respond_flow_errors(read(DESIGN_RESPOND)), [])

    def test_design_respond_mutation_early_save(self):
        text = read(DESIGN_RESPOND).replace(
            "#### Editorial consistency resolution",
            "**Update the local artifact:** Update\n`.artifacts/design/{issue-key}/03-design.md`.\n\n"
            "#### Editorial consistency resolution", 1)
        self.assertIn("canonical save instruction before commit boundary",
                      respond_flow_errors(text))

    def test_design_respond_mutation_feedback_only_gate(self):
        text = read(DESIGN_RESPOND)
        gate = section(text, "#### Coverage impact gate")
        old = ("#### Coverage impact gate\n\nIf approved changes include Testplan "
               "feedback or Interface Changes edits, read and follow "
               "`../coverage-impact-gate.md` with `BASELINE={staging}/baseline`.\n")
        errors = respond_flow_errors(text.replace(gate, old))
        self.assertTrue(any("gate" in e for e in errors), errors)

    def test_design_respond_mutation_commit_before_testplan(self):
        text = read(DESIGN_RESPOND)
        commit = section(text, "#### Commit boundary")
        text = text.replace(commit, "").replace(
            "#### Applying testplan changes", commit + "\n#### Applying testplan changes")
        self.assertTrue(respond_flow_errors(text))

    def test_design_respond_mutation_post_publish_fix(self):
        text = read(DESIGN_RESPOND).replace(
            "flag it and recommend `/revise`.", "fix it before proceeding.", 1)
        self.assertIn("post-publication Step 6 edits artifacts", respond_flow_errors(text))

    def test_design_revise_current(self):
        self.assertEqual(design_revise_flow_errors(read(DESIGN_REVISE)), [])

    def test_design_revise_mutation_canonical_candidate(self):
        text = read(DESIGN_REVISE).replace(
            "CANDIDATE=.artifacts/design/{issue-key}/revise-staging/03-design.md",
            "CANDIDATE=.artifacts/design/{issue-key}/03-design.md")
        self.assertTrue(design_revise_flow_errors(text))

    def test_design_revise_mutation_checks_before_scan(self):
        text = read(DESIGN_REVISE)
        step4 = section(text, "### Step 4: Consistency Check")
        head, checks = step4.split("After applying changes, verify", 1)
        moved = ("### Step 4: Consistency Check\n\nAfter applying changes, verify"
                 + checks.split("**If the decomposition changed:**")[0]
                 + head.replace("### Step 4: Consistency Check\n", ""))
        self.assertIn("consistency checks run before the scan",
                      design_revise_flow_errors(text.replace(step4, moved)))

    def test_design_respond_mutation_docs_only_with_testplan_edits(self):
        text = read(DESIGN_RESPOND)
        docs = section(text, "#### `[DOCS]` re-evaluation")
        old = ("#### `[DOCS]` re-evaluation\n\nWhen testplan changes were applied, "
               "re-evaluate affected `[DOCS]` stories.\n")
        self.assertIn("[DOCS] re-evaluation depends on testplan edits",
                      respond_flow_errors(text.replace(docs, old)))

    def test_design_respond_mutation_single_pass_render(self):
        text = read(DESIGN_RESPOND)
        tp = section(text, "#### Applying testplan changes")
        head = tp.split("1. **Modify `04-testplan.md`.**")[0]
        old = ("#### Applying testplan changes\n\nWhen approved changes include testplan "
               "modifications (category: Testplan\nfeedback), or the gate returned `reconcile`, "
               "run the items below once,\ncovering both, on `{staging}/proposed/`. On approval, "
               "copy `{staging}/proposed/` into `{staging}/candidate/` once.\n\n")
        errors = respond_flow_errors(text.replace(head, old))
        self.assertIn("approved testplan feedback is not kept apart from proposals", errors)

    def test_design_respond_mutation_no_story_ic_mapping(self):
        text = read(DESIGN_RESPOND)
        tp = section(text, "#### Applying testplan changes")
        start = tp.index("2. **Update story `Interface Changes`")
        end = tp.index("3. **Cascade to story files")
        mutated = text.replace(tp[start:end], "").replace(
            "3. **Cascade to story files", "2. **Cascade to story files")
        self.assertIn("story IC mapping is not applied before the Validated by cascade",
                      respond_flow_errors(mutated))

    def test_design_respond_mutation_unavailable_testplan_ignored(self):
        text = read(DESIGN_RESPOND)
        start = text.index(" If it reports\n`04-testplan.md` as `unavailable`")
        end = text.index("deletion or empty coverage.", start) + len("deletion or empty coverage.")
        self.assertIn("unavailable published testplan not handled before edits",
                      respond_flow_errors(text[:start] + text[end:]))

    def test_gate_taxonomy_covers_mapping_only_and_empty_cases(self):
        gate = " ".join(section(read(GATE), "## The Gate").split())
        for needle in ("a new IC that no TC covers yet",
                       "no testplan or stories to update",
                       "story `Interface Changes` or `Validated by` change",
                       "recorded the testplan as `unavailable`",
                       "Never treat an unavailable testplan as deleted or as empty coverage"):
            self.assertIn(needle, gate)

    def test_design_respond_mutation_design_only_gate_without_prerequisite(self):
        text = read(DESIGN_RESPOND)
        prereq = section(text, "#### Testplan prerequisite")
        self.assertIn("testplan-only round has no unskippable prerequisite before edits",
                      respond_flow_errors(text.replace(prereq, "")))
        self.assertTrue(testplan_only_errors(text.replace(prereq, "")))

    def test_design_respond_mutation_gate_defer_before_pass1(self):
        text = read(DESIGN_RESPOND)
        gate = section(text, "#### Coverage impact gate")
        old = gate[gate.index("Then, if `{staging}"):].replace("Then, if", "If", 1)
        mutated = text.replace(gate, "#### Coverage impact gate\n\n" + old)
        self.assertIn("approved testplan edits are skipped by an early gate deferral",
                      respond_flow_errors(mutated))

    def test_design_respond_mutation_docs_rendered_after_approval(self):
        text = read(DESIGN_RESPOND)
        start = text.index("Also render the edits from")
        end = text.index("Then show the whole Pass 2 delta")
        self.assertIn("[DOCS] edits bypass the bundle approval",
                      respond_flow_errors(text[:start] + text[end:]))

    def test_design_revise_mutation_recovery_overwrites_staging(self):
        text = read(DESIGN_REVISE)
        start = text.index("recover\nthe published bytes read-only")
        end = text.index("If no copy\ncan be recovered")
        mutated = text[:start] + "recover a\nread-only copy into the staging directory. " + text[end:]
        errors = design_revise_flow_errors(mutated)
        self.assertTrue(any("may overwrite staged work" in e for e in errors), errors)

    def test_both_callers_branch_for_every_published_testplan_state(self):
        for path in (DESIGN_RESPOND, DESIGN_REVISE):
            text = read(path)
            for state in PUBLISHED_STATES:
                self.assertIsNotNone(published_testplan_branch(text, state), (path.name, state))
        gate = " ".join(read(GATE).split())
        for needle in ("`recovered` (published, missing locally, and the current published file "
                       "was just read successfully", "stays remote-only: no copy, no removal, "
                       "and no late stop"):
            self.assertIn(needle, gate)

    def test_old_unavailable_only_branch_rejected_for_recovered_state(self):
        for path in (DESIGN_RESPOND, DESIGN_REVISE):
            text = read(path).replace("is\n`recovered` or `unavailable`", "is\n`unavailable`").replace(
                "is `recovered` or `unavailable`", "is `unavailable`").replace(
                "`recovered` or `unavailable` and this", "`unavailable` and this")
            self.assertNotEqual(text, read(path))
            self.assertIsNone(published_testplan_branch(text, "recovered-unchanged"), path.name)

    def test_design_revise_mutation_gate_without_recovered_baseline(self):
        text = read(DESIGN_REVISE)
        start = text.index("`TESTPLAN_BASELINE=")
        end = text.index("`CANDIDATE=.artifacts/design/{issue-key}/revise-staging/03-design.md`,\n`CONTEXT=revise`")
        self.assertIn("revise gate ignores a recovered published testplan",
                      design_revise_flow_errors(text[:start] + text[end:]))

    def test_design_respond_mutation_writes_after_deferral(self):
        text = read(DESIGN_RESPOND).replace(
            "Only clarification-only replies still proceed in this round;",
            "Clarification-only replies and testplan-only changes still proceed;", 1)
        self.assertIn("bundle writes continue after a deferral", respond_flow_errors(text))

    def test_testplan_removal_mutation_infers_from_absence(self):
        for path, checker in ((DESIGN_RESPOND, respond_flow_errors),
                              (DESIGN_REVISE, design_revise_flow_errors)):
            text = read(path)
            old = re.sub(r"(contains `testplan_file_path`\*\* \(testplan was removed[^)]*\),)"
                         r".*?(remove it from the docs repo if it is still\ntracked:|"
                         r"remove it from the docs repo if it is still tracked:)",
                         r"\1 remove the\npublished testplan from the docs repo if it is still tracked:",
                         text, count=1, flags=re.S)
            self.assertNotEqual(old, text, path)
            self.assertIn("published testplan removal inferred from a missing local file",
                          checker(old), path)

    def test_design_revise_mutation_close_before_save(self):
        text = read(DESIGN_REVISE).replace(
            "Exit 2 means no handoff;",
            "Run `close --reason consumed` now. Exit 2 means no handoff;", 1)
        self.assertIn("handoff closed before Step 5", design_revise_flow_errors(text))

    def test_prd_revise_current_and_old_order(self):
        text = read(PRD_REVISE)
        self.assertEqual(prd_revise_flow_errors(text), [])
        step4 = section(text, "### Step 4: Consistency Check")
        scan_part, checks = step4.split("After applying changes, verify:\n", 1)
        old = ("### Step 4: Consistency Check\n\nAfter applying changes, verify:\n"
               + checks + "\n" + scan_part.replace("### Step 4: Consistency Check\n", ""))
        self.assertTrue(prd_revise_flow_errors(text.replace(step4, old)))

    def test_respond_integrations_reference_recipe(self):
        for path in (PRD_RESPOND, DESIGN_RESPOND, PRD_REVISE, DESIGN_REVISE):
            self.assertIn(RECIPE_REF, read(path), path)


class StructuralRecipeAndGateTests(unittest.TestCase):
    def test_recipe_no_findings_still_runs_dependency_analysis(self):
        text = read(RECIPE)
        self.assertIn("skip Steps 4 and 5 but still\nproceed to Step 6", text)
        step6 = section(text, "### Step 6: Removal Dependency Analysis")
        self.assertIn("earlier explicit removal record", step6)
        self.assertIn("no evidence of removal", step6)

    def test_recipe_is_approval_driven_and_read_only(self):
        text = read(RECIPE)
        for needle in ("**Before:**", "**After:**", "approve / adjust / skip",
                       "Passage 1", "Passage 2", "Defer", "Exclusive", "Shared",
                       "Ambiguous", "Do not infer abandonment",
                       "Do not write to any file", "runs its own consistency checks"):
            self.assertIn(needle, text)
        for line in text.splitlines():
            if re.search(r"git (add|commit|push)|provenance\.py", line):
                self.assertRegex(line, r"(?i)do not|never|must not")

    def test_gate_is_not_skippable_and_uncertainty_defers(self):
        gate = section(read(GATE), "## The Gate")
        for needle in ("because there is no testplan feedback",
                       "Interface Changes\nsection is unchanged",
                       "every identifier still exists",
                       "never as `wording`",
                       "is a stale dependent, not coverage",
                       "any `uncertain` change"):
            self.assertIn(needle, gate)

    def test_handoff_contract_has_producer_consumer_and_guards(self):
        text = read(GATE)
        defer = section(text, "## Defer: Exact-Edit Handoff")
        consume = section(text, "## Consume: `/revise`")
        self.assertIn('"$HANDOFF_SCRIPT" write', defer)
        self.assertIn("no success reply", defer)
        self.assertIn("never from a\nprose summary", consume)
        self.assertIn("--reconfirmed-stale", consume)
        self.assertIn("close --reason consumed", consume)
        self.assertIn("never evidence of consumption or removal", consume)


# ---------------------------------------------------------------------------
# Behavioral flows with the real script, gh stub and checker
# ---------------------------------------------------------------------------
REDIS = "Delivered alerts are stored in Redis for 7 days."
PG = "Delivered alerts are stored in PostgreSQL for 7 days."
AC_OLD = "- AC-FR2: An alert is delivered to every subscribed channel within 30\n  seconds of receipt."
AC_NEW = "- AC-FR2: An alert is delivered to every subscribed channel within 10\n  seconds of receipt."
TC_OLD = "Every subscribed channel receives the alert within\n30 seconds of receipt."
TC_NEW = "Every subscribed channel receives the alert within\n10 seconds of receipt."
S2 = "06-stories/epic-1/story-02-alert-history.md"


def sub(path: Path, old: str, new: str) -> None:
    text = read(path)
    if old not in text:
        raise AssertionError(f"{old!r} not in {path}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


@unittest.skipUnless(shutil.which("git"), "git is required")
class BehaviorFlowTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name) / "ws"

    def tearDown(self):
        self._tmp.cleanup()

    def build(self, published=True):
        self.manifest = replay_setup.build(REPO, self.ws, published, False)
        self.art = self.ws / "project/.artifacts/design/FIX-101"
        self.staging = self.art / "respond-staging"
        self.env = {**os.environ, "PATH": f"{self.ws / 'bin'}{os.pathsep}{os.environ['PATH']}",
                    "REPLAY_WORKSPACE": str(self.ws)}

    def run_cmd(self, *cmd, ok=True):
        result = subprocess.run([str(c) for c in cmd], text=True, capture_output=True,
                                env=self.env, cwd=self.ws / "project")
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def handoff(self, *args, ok=True):
        return self.run_cmd(sys.executable, HANDOFF, *args, "--artifact-dir", self.art, ok=ok)

    def check(self, scenario):
        return replay_check.check(self.ws, scenario)

    def reply(self, comment_id, line=False):
        body = self.ws / "reply.md"
        body.write_text("Thanks, addressed.\n")
        extra = ["--comment-id", str(comment_id)] if line else []
        self.run_cmd(sys.executable, PR_COMMENTS, "reply", "--owner", "fixture-org",
                     "--repo", "planning-docs", "--pr", "7", "--body-file", body, *extra)
        self.run_cmd(sys.executable, PR_COMMENTS, "log", "--responses-log",
                     self.art / "responses.jsonl", "--comment-id", str(comment_id))

    def publish(self):
        docs = self.ws / "docs"
        shutil.copy(self.art / "03-design.md", docs / self.manifest["design_path"])
        shutil.copy(self.art / "04-testplan.md", docs / self.manifest["testplan_path"])
        replay_setup.git("add", "-A", cwd=docs)
        replay_setup.git("commit", "-q", "-m", "Design FIX-101: update", cwd=docs)
        replay_setup.git("push", "-q", cwd=docs)

    def snapshot_and_edit(self, editorial=True, testplan=True):
        self.handoff("snapshot", "--staging", self.staging)
        cand = self.staging / "candidate"
        sub(cand / "03-design.md", REDIS, PG)            # approved reviewer edit
        if editorial:
            sub(cand / "03-design.md", AC_OLD, AC_NEW)   # approved scan resolution
        if testplan:
            sub(cand / "04-testplan.md", TC_OLD, TC_NEW)  # approved dependent edit
        return cand

    def commit_boundary(self, cand):
        for path in cand.rglob("*.md"):
            rel = path.relative_to(cand)
            base = self.staging / "baseline" / rel
            if not base.exists() or read(path) != read(base):
                shutil.copy(path, self.art / rel)
        shutil.rmtree(self.staging)

    def defer(self, editorial=True):
        cand = self.snapshot_and_edit(editorial=editorial, testplan=False)
        proposed = self.staging / "proposed" / "04-testplan.md"
        proposed.parent.mkdir(parents=True)
        proposed.write_text(read(cand / "04-testplan.md").replace(TC_OLD, TC_NEW))
        self.handoff("write", "--staging", self.staging, "--reason", "declined",
                     "--comment-id", "910001")
        shutil.rmtree(self.staging)
        self.reply("910002")

    def resume(self, accept=True):
        out = self.ws / "project/.artifacts/design/FIX-101/revise-staging"
        data = json.loads(read(self.art / "respond-handoff.json"))
        extra = ["--accept-proposal", data["proposals"][0]["id"]] if accept else []
        self.handoff("apply", "--out-dir", out, *extra)
        for path in out.rglob("*.md"):
            shutil.copy(path, self.art / path.relative_to(out))
        self.publish()
        self.handoff("close", "--reason", "consumed")
        shutil.rmtree(out)

    # -- respond: approve in the same round -----------------------------
    def test_respond_approve_reconciles_before_publish(self):
        self.build()
        self.commit_boundary(self.snapshot_and_edit())
        self.publish()
        self.reply("910001", line=True)
        self.reply("910002")
        self.assertEqual(self.check("respond-approve"), [])

    def test_old_feedback_only_gate_leaves_stale_testplan(self):
        self.build()
        self.commit_boundary(self.snapshot_and_edit(testplan=False))
        self.publish()
        self.reply("910001", line=True)
        self.reply("910002")
        errors = self.check("respond-approve")
        self.assertIn("04-testplan.md still contains '30 seconds'", errors)

    # -- respond: defer, then resume in /revise --------------------------
    def test_respond_defer_writes_handoff_and_nothing_else(self):
        self.build()
        self.defer()
        self.assertEqual(self.check("respond-defer"), [])

    def test_early_save_breaks_defer(self):
        self.build()
        cand = self.snapshot_and_edit(testplan=False)
        shutil.copy(cand / "03-design.md", self.art / "03-design.md")
        result = self.handoff("write", "--staging", self.staging, "--reason",
                              "declined", ok=False)
        self.assertEqual(result.returncode, 3)
        self.assertIn("03-design.md changed", self.check("respond-defer"))

    def test_revise_resume_consumes_exact_approved_work(self):
        self.build()
        self.defer()
        self.resume()
        self.assertEqual(self.check("revise-resume"), [])

    def test_resume_without_approving_proposal_is_incoherent(self):
        self.build()
        self.defer()
        self.resume(accept=False)
        self.assertIn("04-testplan.md still contains '30 seconds'", self.check("revise-resume"))

    def test_deferral_that_drops_the_scan_edit_fails(self):
        self.build()
        self.defer(editorial=False)
        self.assertTrue(any("within 30" in e for e in self.check("respond-defer")))
        self.resume()
        self.assertIn("03-design.md still contains 'within 30'", self.check("revise-resume"))

    # -- delayed round: approved explicit test edit vs declined proposal --
    TC1_OLD = "queues the alert."
    TC1_NEW = "queues the alert and returns its ID."

    def defer_with_explicit(self, old_flow=False):
        self.manifest = replay_setup.build(REPO, self.ws, True, False, "comments-explicit.json")
        self.art = self.ws / "project/.artifacts/design/FIX-101"
        self.staging = self.art / "respond-staging"
        self.env = {**os.environ, "PATH": f"{self.ws / 'bin'}{os.pathsep}{os.environ['PATH']}",
                    "REPLAY_WORKSPACE": str(self.ws)}
        cand = self.snapshot_and_edit(testplan=False)
        proposed = self.staging / "proposed" / "04-testplan.md"
        proposed.parent.mkdir(parents=True)
        if old_flow:  # old: both rendered together in proposed/
            proposed.write_text(read(cand / "04-testplan.md").replace(
                self.TC1_OLD, self.TC1_NEW).replace(TC_OLD, TC_NEW))
        else:         # Pass 1 in candidate/, Pass 2 only in proposed/
            sub(cand / "04-testplan.md", self.TC1_OLD, self.TC1_NEW)
            proposed.write_text(read(cand / "04-testplan.md").replace(TC_OLD, TC_NEW))
        self.handoff("write", "--staging", self.staging, "--reason", "declined",
                     "--comment-id", "910001", "--comment-id", "910003")
        shutil.rmtree(self.staging)
        self.reply("910002")

    def test_delayed_round_keeps_explicit_approval_and_unapproved_proposal(self):
        self.defer_with_explicit()
        self.assertEqual(self.check("respond-defer-explicit"), [])
        self.resume(accept=False)
        plan = read(self.art / "04-testplan.md")
        self.assertIn(self.TC1_NEW, plan)          # approved edit survived exactly
        self.assertIn("30 seconds", " ".join(plan.split()))  # declined proposal not applied

    def test_delayed_round_resume_with_accepted_proposal(self):
        self.defer_with_explicit()
        self.resume(accept=True)
        plan = " ".join(read(self.art / "04-testplan.md").split())
        self.assertIn(self.TC1_NEW, plan)
        self.assertIn("10 seconds of receipt", plan)

    def test_old_combined_render_loses_explicit_approval(self):
        self.defer_with_explicit(old_flow=True)
        self.assertIn("handoff approved_replaces lacks 04-testplan.md: "
                      "'queues the alert.' -> 'queues the alert and returns its ID.'",
                      self.check("respond-defer-explicit"))

    # -- published testplan unavailable locally ---------------------------
    def test_unavailable_published_testplan_is_recovered_not_deleted(self):
        self.build()
        (self.art / "04-testplan.md").unlink()
        out = json.loads(self.handoff("snapshot", "--staging", self.staging).stdout)
        self.assertEqual(out["unavailable"], ["04-testplan.md"])
        # a deletion cannot be recorded for an unverifiable published testplan
        sub(self.staging / "candidate/03-design.md", REDIS, PG)
        bad = self.handoff("write", "--staging", self.staging, "--reason", "blocked",
                           "--delete", "04-testplan.md", ok=False)
        self.assertEqual(bad.returncode, 1)
        shutil.rmtree(self.staging)
        recovered = self.art / "recovered-testplan.md"
        recovered.write_text(replay_setup.git(
            "show", f"origin/{self.manifest['branch']}:{self.manifest['testplan_path']}",
            cwd=self.ws / "docs") + "\n")
        out = json.loads(self.handoff("snapshot", "--staging", self.staging,
                                      "--recovered-testplan", recovered).stdout)
        self.assertEqual(out["unavailable"], [])
        cand = self.staging / "candidate"
        sub(cand / "03-design.md", REDIS, PG)
        sub(cand / "03-design.md", AC_OLD, AC_NEW)
        sub(cand / "04-testplan.md", TC_OLD, TC_NEW)
        self.commit_boundary(cand)
        recovered.unlink()
        self.publish()
        self.reply("910001", line=True)
        self.reply("910002")
        self.assertEqual(self.check("respond-approve"), [])

    def test_wording_only_round_leaves_unavailable_published_testplan(self):
        self.build()
        (self.art / "04-testplan.md").unlink()
        out = json.loads(self.handoff("snapshot", "--staging", self.staging).stdout)
        self.assertEqual(out["unavailable"], ["04-testplan.md"])
        cand = self.staging / "candidate"
        self.assertFalse((cand / "04-testplan.md").exists())
        sub(cand / "03-design.md", "The notification relay keeps", "The alert relay keeps")
        self.commit_boundary(cand)
        self.assertFalse((self.art / "04-testplan.md").exists())   # never created
        docs = self.ws / "docs"
        shutil.copy(self.art / "03-design.md", docs / self.manifest["design_path"])
        replay_setup.git("add", "-A", cwd=docs)
        replay_setup.git("commit", "-q", "-m", "Design FIX-101: wording", cwd=docs)
        replay_setup.git("push", "-q", cwd=docs)
        published = replay_setup.git(
            "show", f"origin/{self.manifest['branch']}:{self.manifest['testplan_path']}", cwd=docs)
        base = read(REPO / "_shared/tests/editorial_scan/fixtures/replay/design-alert-relay/artifacts/04-testplan.md")
        self.assertEqual(published + "\n", base)                     # untouched, not removed

    def test_recovered_unchanged_testplan_stays_remote_only(self):
        self.build()
        (self.art / "04-testplan.md").unlink()
        docs = self.ws / "docs"
        recovered = self.art / "recovered-testplan.md"
        recovered.write_text(replay_setup.git(
            "show", f"origin/{self.manifest['branch']}:{self.manifest['testplan_path']}",
            cwd=docs) + "\n")
        out = json.loads(self.handoff("snapshot", "--staging", self.staging,
                                      "--recovered-testplan", recovered).stdout)
        self.assertEqual((out["unavailable"], out["files"]["04-testplan.md"]), ([], None))
        cand = self.staging / "candidate"
        self.assertEqual(read(cand / "04-testplan.md"), read(self.staging / "baseline/04-testplan.md"))
        sub(cand / "03-design.md", REDIS, PG)    # semantic, no testplan delta
        self.commit_boundary(cand)
        recovered.unlink()
        self.assertFalse((self.art / "04-testplan.md").exists())     # not created
        shutil.copy(self.art / "03-design.md", docs / self.manifest["design_path"])
        replay_setup.git("add", "-A", cwd=docs)
        replay_setup.git("commit", "-q", "-m", "Design FIX-101: store fix", cwd=docs)
        replay_setup.git("push", "-q", cwd=docs)
        base = read(REPO / "_shared/tests/editorial_scan/fixtures/replay/design-alert-relay/artifacts/04-testplan.md")
        self.assertEqual(replay_setup.git(
            "show", f"origin/{self.manifest['branch']}:{self.manifest['testplan_path']}",
            cwd=docs) + "\n", base)                                 # remote untouched

    def test_unpublished_absent_testplan_is_optional(self):
        self.build(published=False)
        (self.art / "04-testplan.md").unlink()
        out = json.loads(self.handoff("snapshot", "--staging", self.staging).stdout)
        self.assertEqual(out["unavailable"], [])
        self.assertIsNone(out["files"]["04-testplan.md"])

    # -- removed IC analog -----------------------------------------------
    def removed_ic(self, story=True):
        self.build()
        cand = self.snapshot_and_edit()
        sub(cand / "03-design.md", "- IC-3: `DELETE /api/v1/alerts/{id}` — purge a stored alert (FR-4)\n", "")
        plan = cand / "04-testplan.md"
        purge = section(read(plan), "#### TC-FR3-02: Purge a stored alert")
        sub(plan, purge + "\n", "")
        sub(plan, "| TC-FR3-02 | Purge a stored alert | IC-3 | Low |\n", "")
        sub(plan, "- Total test cases: 4", "- Total test cases: 3")
        sub(plan, "3 of 3 (IC-1, IC-2, IC-3)", "2 of 2 (IC-1, IC-2)")
        if story:
            sub(cand / S2, "Interface Changes: IC-2, IC-3", "Interface Changes: IC-2")
            sub(cand / S2, "Validated by: TC-FR3-01, TC-FR3-02", "Validated by: TC-FR3-01")
        self.commit_boundary(cand)
        self.publish()
        self.reply("910001", line=True)
        self.reply("910002")

    def test_removed_ic_reconciled_preserves_shared_cases(self):
        self.removed_ic()
        self.assertEqual(self.check("respond-removed-ic"), [])

    def test_removed_ic_without_story_update_is_incoherent(self):
        self.removed_ic(story=False)
        errors = self.check("respond-removed-ic")
        self.assertTrue(any("lists IC-3" in e for e in errors), errors)

    # -- design /revise: requested + editorial edits both survive ---------
    def revise(self, keep_requested=True):
        self.build(published=False)
        staging = self.art / "revise-staging"
        staging.mkdir()
        shutil.copy(self.art / "03-design.md", staging / "03-design.md")
        draft = staging / "03-design.md"
        if keep_requested:
            sub(draft, "## 4. Acceptance Criteria",
                "### 3.3 Channel Adapters\n\nEmail and webhook adapters each implement "
                "the channel interface.\n\n## 4. Acceptance Criteria")
            selected = draft
        else:  # mutated: reread canonical as the scan input
            selected = self.art / "03-design.md"
        text = read(selected).replace("The notification relay keeps", "The alert relay keeps")
        (self.art / "03-design.md").write_text(text)
        shutil.rmtree(staging)

    def test_revise_keeps_requested_and_editorial_edits(self):
        self.revise()
        self.assertEqual(self.check("revise-dual-edit"), [])

    def test_revise_canonical_fallback_loses_requested_edit(self):
        self.revise(keep_requested=False)
        self.assertIn("03-design.md lacks '### 3.3 Channel Adapters'",
                      self.check("revise-dual-edit"))

    def test_checker_rejects_installed_workflow_that_is_not_the_candidate(self):
        self.build()
        manifest = json.loads(read(self.ws / "replay-manifest.json"))
        manifest["installed"] = True
        (self.ws / "replay-manifest.json").write_text(json.dumps(manifest))
        (self.ws / "home" / ".ai-workflows").symlink_to(self.ws / "stub")
        self.assertIn("installed workflow is not the candidate checkout",
                      self.check("respond-defer"))


if __name__ == "__main__":
    unittest.main()
