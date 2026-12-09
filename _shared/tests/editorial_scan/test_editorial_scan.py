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
    '"$HANDOFF_SCRIPT" publication --artifact-dir .artifacts/design/{issue-key} push',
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
    untouched = [["is `recovered` or `unavailable` and this",
                  "applied no testplan change or deletion, leave the published testplan untouched"],
                 ["`recovered` or `unavailable` and `publish` does not list it, leave the "
                  "published testplan untouched"]]
    clauses = {
        "local": ["contains `testplan_file_path`**, copy the testplan to the docs repo",
                  "lists `{published_testplan_path}` as `write`**, copy the testplan to the docs repo"],
        "changed": ["staged files that differ from the baseline",
                    "staged copies that differ from the canonical files",
                    "Save the staged files that differ from the baseline"],
        "deleted": ["lists `{published_testplan_path}` as `delete`** (an approved deletion",
                    "requested the testplan deletion"],
    }
    if state in ("unavailable-unchanged", "recovered-unchanged"):
        for option in untouched:
            if all(c in flat for c in option):
                return " / ".join(option)
        return None
    return next((c for c in clauses[state] if c in flat), None)


def testplan_removal_errors(text: str) -> list[str]:
    """Structural: a missing local testplan never implies published removal."""
    if "{published_testplan_path}" in text:          # /respond: publish map decides
        flat = " ".join(text.split())
        errors = []
        if "Never infer a removal from a missing local file" not in flat or \
                "The testplan follows only the `publish` set" not in flat:
            errors.append("published testplan removal inferred from a missing local file")
        if re.search(r"\*\*If `04-testplan\.md` does NOT exist but `publish-metadata\.json`"
                     r"\s+contains `testplan_file_path`\*\*", text):
            errors.append("testplan removal still keyed on current metadata")
        rm = flat.find('git -C "{docs_repo_path}" rm "{published_testplan_path}"')
        clear = flat.find("`publication ... clear` removes `testplan_file_path` only after it verified")
        if rm < 0 or clear < rm:
            errors.append("testplan metadata cleared before verified publication")
        return errors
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
    receipt = step5.find('"$HANDOFF_SCRIPT" receipt')
    first_write = step5.find("Overwrite the affected artifact files")
    if receipt < 0 or first_write < receipt:
        errors.append("handoff receipt is not created before the first save")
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
    step3 = " ".join(section(text, "### Step 3: Apply Changes").split())
    copy = step3.find("`.artifacts/prd/{issue-key}/03-prd-staged.md` (this run's working copy)")
    edits = step3.find("Edit the working copy")
    if copy < 0 or edits < copy or "to the working copy only" not in step3:
        errors.append("Step 3 edits may land in the canonical PRD")
    if "write the full revised PRD to a staging file" in step4:
        errors.append("staging copy is created only after Step 3 edits")
    if "PRE_EDIT_SNAPSHOT=.artifacts/prd/{issue-key}/03-prd-pre-edit.md" not in step4 or \
            "`.artifacts/prd/{issue-key}/03-prd-pre-edit.md` (the preserved" not in step3:
        errors.append("scan baseline is the mutable canonical PRD, not a preserved snapshot")
    return errors


def publication_errors(text: str) -> list[str]:
    """Structural: respond resumes pending publication and saves through `commit`."""
    errors = []
    step1 = section(text, "### Step 1: Resolve Docs Repo and Fetch PR Comments")
    pend, early = step1.find("**Pending publication.**"), step1.find("If no comments are found")
    if pend < 0 or early < pend:
        errors.append("pending publication not inspected before the no-comments exit")
    step4 = section(text, "### Step 4: Apply Approved Changes")
    commit = " ".join(section(step4, "#### Commit boundary").split())
    if '"$HANDOFF_SCRIPT" commit' not in commit or "in one step" in commit:
        errors.append("commit boundary copies without baseline revalidation")
    flat = " ".join(step4.split())
    mark = flat.find("publication --artifact-dir .artifacts/design/{issue-key} committed")
    push = flat.find("push --docs-repo", mark if mark >= 0 else 0)
    clear = flat.find("clear --docs-repo")
    if mark < 0 or push < mark or clear < push:
        errors.append("publication bookkeeping is missing or out of order")
    if 'git -C "{docs_repo_path}" push' in flat:
        errors.append("bare docs push bypasses the verified publication push")
    if "`publish` set only" not in " ".join(step1.split()) or \
            '"Publication dispatch"' not in " ".join(step1.split()):
        errors.append("resume does not use the shared publication dispatch")
    if "**Publication dispatch.**" not in step4:
        errors.append("no shared publication dispatch in Step 4")
    if re.search(r'git -C "\{docs_repo_path\}" (fetch origin|pull --ff-only)', step4) or \
            re.search(r'git -C "\{docs_repo_path\}" fetch origin', step4):
        errors.append("publication path still fetches or pulls origin")
    if "--push-remote {push_remote}" not in flat:
        errors.append("save does not pin the confirmed push destination")
    whole = " ".join(text.split())
    decl = whole.find('PUBLISH_SCRIPT="${HOME}/.ai-workflows/_shared/scripts/publish.py"')
    use = whole.find('"$PUBLISH_SCRIPT" resolve-remotes')
    if decl < 0 or use < decl:
        errors.append("PUBLISH_SCRIPT is used without being resolved")
    if '--push-url "{push_url}"' not in flat:
        errors.append("save does not pass the confirmed push URL")
    dispatch = flat[flat.find("**Publication dispatch.**"):flat.find("**Write only the paths in the `publish` set")]
    if " prepare --docs-repo" not in dispatch or "Any nonzero exit" not in dispatch \
            or "status not listed here, stops" not in dispatch:
        errors.append("dispatch does not stop on every error or unknown status")
    if re.search(r"stop on exit 3|on exit 3 stop", whole) or \
            "after `publication ... push` reported" in whole:
        errors.append("a step stops only on exit 3 or requires push after a verified state")
    if "dispatch ended in `published` (from `prepare` or `push`) or `local-only`" not in whole:
        errors.append("replies are not tied to the single dispatch outcome")
    return errors


class StructuralFlowTests(unittest.TestCase):
    def test_respond_publication_flow_current_and_old(self):
        text = read(DESIGN_RESPOND)
        self.assertEqual(publication_errors(text), [])
        commit = section(text, "#### Commit boundary")
        old_commit = ("#### Commit boundary\n\nCopy the staged files that differ from the "
                      "baseline from\n`{staging}/candidate/` to `.artifacts/design/{issue-key}/` "
                      "in one step.\n\n")
        self.assertIn("commit boundary copies without baseline revalidation",
                      publication_errors(text.replace(commit, old_commit)))
        start = text.index("**Pending publication.**")
        end = text.index("If no comments are found")
        self.assertIn("pending publication not inspected before the no-comments exit",
                      publication_errors(text[:start] + text[end:]))

    def test_prd_revise_mutation_edits_before_working_copy(self):
        text = read(PRD_REVISE)
        step3 = section(text, "### Step 3: Apply Changes")
        old = step3[:step3.index("Before editing")] + step3[step3.index("Edit the working copy"):]
        old = old.replace("Edit the working copy", "Edit the PRD")
        self.assertIn("Step 3 edits may land in the canonical PRD",
                      prd_revise_flow_errors(text.replace(step3, old)))

    def test_respond_mutation_origin_fetch_and_no_dispatch(self):
        text = read(DESIGN_RESPOND)
        dispatch = text[text.index("**Publication dispatch.**"):text.index("**Write only the paths in the `publish` set")]
        old = ('```bash\ngit -C "{docs_repo_path}" fetch origin\n```\n\n'
               '```bash\ngit -C "{docs_repo_path}" pull --ff-only\n```\n\n')
        errors = publication_errors(text.replace(dispatch, old))
        self.assertIn("no shared publication dispatch in Step 4", errors)
        self.assertIn("publication path still fetches or pulls origin", errors)

    def test_respond_old_dispatch_and_exit3_only_rejected(self):
        old = read(DESIGN_RESPOND)
        start = old.index("**Publish destination.**")
        end = old.index("Fetch all comments using the shared script.")
        mutated = old[:start] + old[end:]
        self.assertIn("PUBLISH_SCRIPT is used without being resolved", publication_errors(mutated))
        mutated = old.replace("Any\nnonzero exit, and any status not listed here, stops", "Stop on exit 3", 1)
        self.assertTrue(publication_errors(mutated))

    def test_prd_revise_mutation_canonical_snapshot(self):
        text = read(PRD_REVISE).replace(
            "PRE_EDIT_SNAPSHOT=.artifacts/prd/{issue-key}/03-prd-pre-edit.md",
            "PRE_EDIT_SNAPSHOT=.artifacts/prd/{issue-key}/03-prd.md")
        self.assertIn("scan baseline is the mutable canonical PRD, not a preserved snapshot",
                      prd_revise_flow_errors(text))

    def test_design_revise_step2_is_plan_only(self):
        step2 = " ".join(section(read(DESIGN_REVISE), "### Step 2: Understand the Feedback").split())
        self.assertIn("Everything in this step is a plan; no file changes until Step 3.", step2)
        self.assertNotIn("**Reordering:** Update `05-epics.md`", step2)

    def test_respond_resume_repairs_replied_log(self):
        step1 = " ".join(section(read(DESIGN_RESPOND),
                                 "### Step 1: Resolve Docs Repo and Fetch PR Comments").split())
        self.assertIn("already in `replied` but not in the responses log, the reply was posted: "
                      "run only the `log` command", step1)
        old = step1.replace("already in `replied` but not in the responses log", "XX")
        self.assertNotIn("already in `replied` but not in the responses log", old)

    def test_design_revise_deferred_contradiction_does_not_authorize_save(self):
        step4 = " ".join(section(read(DESIGN_REVISE), "### Step 4: Consistency Check").split())
        gate = step4.find("stop and ask the user for explicit guidance; do not save.")
        defer = step4.find("the deferral alone is not that guidance")
        self.assertTrue(0 <= gate < defer, "deferral rule missing or misplaced")

    def test_handoff_helper_path_is_package_relative(self):
        for path in (DESIGN_RESPOND, DESIGN_REVISE, GATE):
            text = read(path)
            self.assertNotIn(".ai-workflows/design/scripts/respond_handoff.py", text, path.name)
        for path in (DESIGN_RESPOND, DESIGN_REVISE):
            flat = " ".join(read(path).split())
            self.assertIn("absolute path of `../scripts/respond_handoff.py`", flat, path.name)
            self.assertIn("not from the current working directory or a fixed install root",
                          flat, path.name)

    def test_prd_staging_lifecycle_and_unfinished_publication(self):
        text = read(PRD_REVISE)
        step5 = " ".join(section(text, "### Step 5: Update Artifact").split())
        order = [step5.find(x) for x in (
            "Overwrite `.artifacts/prd/{issue-key}/03-prd.md`",
            "Once that overwrite succeeded, delete `03-prd-staged.md`",
            "capture-provenance-event.md",
            '"$RESUME_SCRIPT" record',
            'cp ".artifacts/prd/{issue-key}/03-prd.md"',
            'git -C "{docs_repo_path}" commit',
            '"$RESUME_SCRIPT" push',
            '"$RESUME_SCRIPT" clear',
            "**Unfinished publication.**",
            '"$RESUME_SCRIPT" status')]
        self.assertTrue(all(i >= 0 for i in order) and order == sorted(order), order)
        resume = step5[step5.find("**Unfinished publication.**"):]
        self.assertIn("without re-running the revision, provenance capture, or its approval",
                      resume)
        self.assertIn("any nonzero exit stops, keeping the record", resume)
        self.assertNotIn('git -C "{docs_repo_path}" push', step5)          # no bare push
        self.assertNotIn('git -C "{docs_repo_path}" fetch origin', step5)
        self.assertNotIn("pull --ff-only", step5)
        resolver = step5.find('"$PUBLISH_SCRIPT" resolve-remotes --configured-remote')
        record = step5.find('--push-remote {push_remote} --push-url "{push_url}"')
        self.assertTrue(0 <= resolver < record, (resolver, record))
        self.assertIn("do not re-resolve the destination", resume)
        self.assertNotIn("the next `/revise` or `/publish` copies the saved PRD", step5)
        step1 = " ".join(section(text, "### Step 1: Read Current PRD").split())
        self.assertIn("`.artifacts/prd/{issue-key}/publish-pending.json` exists", step1)

    def test_prd_pr_head_verified_before_docs_checkout(self):
        step5 = " ".join(section(read(PRD_REVISE), "### Step 5: Update Artifact").split())
        order = [step5.find(x) for x in (
            '"$PUBLISH_SCRIPT" resolve-remotes --configured-remote',
            "gh pr view {pr_number} --repo {upstream_repo}",
            '"$RESUME_SCRIPT" check-pr',
            'git -C "{docs_repo_path}" checkout {branch-name}',
            '"$RESUME_SCRIPT" record',
            'cp ".artifacts/prd/{issue-key}/03-prd.md"')]
        self.assertTrue(all(i >= 0 for i in order) and order == sorted(order), order)
        self.assertNotIn("gh pr list", step5)
        self.assertNotIn("existing origin remote", step5)
        self.assertIn("Never fall back to another branch or fork with the same name", step5)
        resume = step5[step5.find("**Unfinished publication.**"):]
        self.assertIn("read the same PR again from the recorded canonical repository", resume)

    def test_prd_reference_check_and_exact_replay(self):
        step4 = " ".join(section(read(PRD_REVISE), "### Step 4: Consistency Check").split())
        self.assertIn("Check every internal reference in the selected draft", step4)
        self.assertIn("retired ID inside a tombstone or removal history is history", step4)
        self.assertIn("never revert the requested change", step4)
        self.assertIn("If a break remains unresolved, stop before saving", step4)
        self.assertIn("replaying the recipe's applied-edit record, in its recorded order", step4)
        self.assertIn("never guess which edits to keep", step4)
        self.assertIn("never over `03-prd-staged.md`, which stays unchanged as the reviewed base",
                      step4)
        self.assertIn("must match exactly once, at its recorded location", step4)
        self.assertIn("depends on a dropped edit's output cannot be replayed", step4)
        self.assertIn("Re-run all checks on the rebuilt draft", step4)
        recipe = " ".join(section(read(RECIPE), "### Step 8: Return").split())
        self.assertIn("exact before text, and exact after text", recipe)
        self.assertIn("relative to the candidate as read in Step 1 (the reviewed base)", recipe)
        old = read(PRD_REVISE).replace("replaying the recipe's applied-edit record",
                                       "plus only the approved editorial edits")
        self.assertNotIn("replaying the recipe's applied-edit record", old)

    def test_design_revise_stages_optional_epics_and_coverage(self):
        step3 = " ".join(section(read(DESIGN_REVISE), "### Step 3: Apply Changes").split())
        self.assertIn("also copy `05-epics.md` and `07-coverage.md` into it when they exist", step3)
        self.assertIn("never create them when absent", step3)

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

    def test_respond_mutation_removal_keyed_on_metadata(self):
        text = read(DESIGN_RESPOND)
        start = text.index("The testplan follows only the `publish` set")
        end = text.index("**If `publish` lists `{published_testplan_path}` as `write`**")
        old = ("**If `04-testplan.md` does NOT exist but `publish-metadata.json`\n"
               "contains `testplan_file_path`** (testplan was removed), remove the\n"
               "published testplan:\n\n"
               '```bash\ngit -C "{docs_repo_path}" rm "{testplan_file_path}"\n```\n\n'
               "In either case, remove `testplan_file_path` from `publish-metadata.json`.\n\n")
        errors = respond_flow_errors(text[:start] + old + text[end:])
        self.assertIn("testplan removal still keyed on current metadata", errors)
        self.assertIn("testplan metadata cleared before verified publication", errors)

    def test_testplan_removal_mutation_infers_from_absence(self):
        for path, checker in ((DESIGN_REVISE, design_revise_flow_errors),):
            text = read(path)
            old = re.sub(r"(contains `testplan_file_path`\*\* \(testplan was removed[^)]*\),)"
                         r".*?(remove it from the docs repo if it is still\ntracked:|"
                         r"remove it from the docs repo if it is still tracked:)",
                         r"\1 remove the\npublished testplan from the docs repo if it is still tracked:",
                         text, count=1, flags=re.S)
            self.assertNotEqual(old, text, path)
            self.assertIn("published testplan removal inferred from a missing local file",
                          checker(old), path)

    def test_design_revise_mutation_receipt_after_save(self):
        text = read(DESIGN_REVISE)
        start = text.index("**Handoff receipt (when consuming a handoff).**")
        end = text.index("Overwrite the affected artifact files with the staged copies")
        block = text[start:end]
        moved = text.replace(block, "").replace("### Step 6: Present Changes", block + "### Step 6: Present Changes")
        self.assertIn("handoff receipt is not created before the first save",
                      design_revise_flow_errors(moved))

    def test_design_respond_mutation_bare_push(self):
        text = read(DESIGN_RESPOND).replace(
            'python3 "$HANDOFF_SCRIPT" publication --artifact-dir .artifacts/design/{issue-key} push --docs-repo "{docs_repo_path}"',
            'git -C "{docs_repo_path}" push', 1)
        self.assertTrue(publication_errors(text))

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
        flat = " ".join(consume.split())
        self.assertIn("close --reason consumed --run-id {run_id}", flat)
        self.assertIn("receipt --artifact-dir", flat)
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
        run_id = json.loads(self.run_cmd(sys.executable, HANDOFF, "receipt", "--artifact-dir",
                                         self.art, "--staging", out).stdout)["run_id"]
        for path in out.rglob("*.md"):
            shutil.copy(path, self.art / path.relative_to(out))
        self.publish()
        self.handoff("close", "--reason", "consumed", "--run-id", run_id)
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

    # -- replay checker guards -------------------------------------------
    def test_checker_rejects_publication_mode_mismatch(self):
        self.build(published=False)
        sub(self.art / "03-design.md", REDIS, PG)
        sub(self.art / "03-design.md", AC_OLD, AC_NEW)
        sub(self.art / "04-testplan.md", TC_OLD, TC_NEW)
        errors = self.check("respond-approve")
        self.assertIn("workspace published=False but scenario expects published=True", errors)
        self.assertTrue(any(e.startswith("could not count docs remote commits") for e in errors))
        self.assertTrue(any(e.startswith("stub replies") for e in errors))

    def test_checker_reports_missing_remote_branch(self):
        self.build()
        self.defer()
        subprocess.run(["git", "--git-dir", str(self.ws / "remotes/fixture-org/planning-docs.git"),
                        "update-ref", "-d", f"refs/heads/{self.manifest['branch']}"], check=True)
        errors = self.check("respond-defer")
        self.assertTrue(any(e.startswith("could not count docs remote commits") for e in errors),
                        errors)

    def test_checker_rejects_declined_proposal_in_approved_edits(self):
        self.build()
        cand = self.snapshot_and_edit(testplan=True)          # declined edit sneaks into candidate
        proposed = self.staging / "proposed" / "04-testplan.md"
        proposed.parent.mkdir(parents=True)
        proposed.write_text(read(cand / "04-testplan.md"))
        self.handoff("write", "--staging", self.staging, "--reason", "declined",
                     "--comment-id", "910001")
        shutil.rmtree(self.staging)
        self.reply("910002")
        errors = self.check("respond-defer")
        self.assertIn("approved edits for 04-testplan.md differ from the approved result", errors)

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

    # -- replay docs checkout works under the isolated HOME --------------
    def test_fixture_docs_checkout_commits_with_isolated_home(self):
        self.build()
        docs = self.ws / "docs"
        env = {"PATH": os.environ["PATH"], "HOME": str(self.ws / "home"),
               "GIT_CONFIG_NOSYSTEM": "1"}
        (docs / "note.md").write_text("fixture\n")
        for cmd in (["git", "add", "note.md"], ["git", "commit", "-q", "-m", "fixture"],
                    ["git", "push", "-q"]):
            result = subprocess.run(cmd, cwd=docs, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(replay_setup.git("config", "--local", "user.email", cwd=docs),
                         "fixture@example.invalid")

    # -- respond commit boundary and publication recovery ----------------
    # These run the real commands of respond.md Step 4/Step 1 against a
    # disposable local docs remote; they are not a model-driven workflow.
    push_remote = "origin"

    def push_url(self, remote=None):
        return replay_setup.git("remote", "get-url", "--push", remote or self.push_remote,
                                cwd=self.ws / "docs")

    def docs(self):
        return self.ws / "docs"

    def remote(self):
        return self.ws / "remotes/fixture-org/planning-docs.git"

    def save_round(self, testplan=True, comment="910001", prebuilt=False, design=True):
        if not prebuilt:
            self.build()
        self.handoff("snapshot", "--staging", self.staging)
        cand = self.staging / "candidate"
        if design:
            sub(cand / "03-design.md", REDIS, PG)
            sub(cand / "03-design.md", AC_OLD, AC_NEW)
        else:
            sub(cand / S2, "Store delivered alerts", "Store delivered alerts durably")
        if testplan:
            sub(cand / "04-testplan.md", TC_OLD, TC_NEW)
        out = json.loads(self.handoff("commit", "--staging", self.staging, "--docs-repo",
                                      self.docs(), "--push-remote", self.push_remote,
                                      "--push-url", self.push_url(),
                                      "--comment-id", comment).stdout)
        self.assertTrue(out["pending_publication"])
        shutil.rmtree(self.staging)

    def publication(self, *args, ok=True):
        return self.run_cmd(sys.executable, HANDOFF, "publication", "--artifact-dir",
                            self.art, *args, ok=ok)

    def pub_check(self, *extra):
        result = self.publication("check", "--docs-repo", self.docs(), *extra, ok=False)
        return result.returncode, (json.loads(result.stdout) if result.stdout.strip() else {})

    def docs_commit(self):
        """respond.md docs-repo copy, limited to the record's publish set."""
        code, state = self.pub_check()
        self.assertEqual(state["status"], "pending-publish")
        docs = self.docs()
        for path, action in state["publish"].items():
            rel = "03-design.md" if path == self.manifest["design_path"] else "04-testplan.md"
            if action == "write":
                shutil.copy(self.art / rel, docs / path)
            else:
                replay_setup.git("rm", "-q", path, cwd=docs)
        replay_setup.git("add", "-A", cwd=docs)
        replay_setup.git("commit", "-q", "-m", "Design FIX-101: address review", cwd=docs)
        sha = replay_setup.git("rev-parse", "HEAD", cwd=docs)
        return self.publication("committed", "--docs-repo", docs, "--sha", sha, ok=False), sha

    def reject_pushes(self, on=True):
        # the disposable remote's own receive limit rejects any push pack
        args = ("config", "receive.maxInputSize", "1") if on else \
            ("config", "--unset", "receive.maxInputSize")
        subprocess.run(["git", "--git-dir", str(self.remote()), *args], check=True)

    def fork_setup(self, triangular=False):
        """Canonical remote plus a fork; the feature branch exists only on the fork."""
        self.build()
        canonical, fork = self.remote(), self.ws / "remotes/fork-owner/planning-docs.git"
        subprocess.run(["git", "clone", "-q", "--bare", str(canonical), str(fork)], check=True)
        subprocess.run(["git", "--git-dir", str(canonical), "update-ref", "-d",
                        f"refs/heads/{self.manifest['branch']}"], check=True)
        if triangular:
            replay_setup.git("remote", "set-url", "--push", "origin", str(fork), cwd=self.docs())
            self.push_remote = "origin"
        else:
            replay_setup.git("remote", "add", "contrib", str(fork), cwd=self.docs())
            self.push_remote = "contrib"
        canonical_refs = subprocess.run(["git", "--git-dir", str(canonical), "show-ref"],
                                        capture_output=True, text=True).stdout
        return canonical, fork, canonical_refs

    def fork_publish(self, triangular):
        canonical, fork, before = self.fork_setup(triangular)
        self.save_round(prebuilt=True)
        record = read(self.art / "respond-publish.json")
        self.assertIn(str(fork), record)
        self.assertNotIn(str(canonical), record)
        self.assertEqual(self.pub_check()[1]["status"], "pending-publish")
        self.assertEqual(self.docs_commit()[0].returncode, 0)
        out = json.loads(self.publication("push", "--docs-repo", self.docs()).stdout)
        self.assertEqual(out["status"], "published")
        tip = subprocess.run(["git", "--git-dir", str(fork), "rev-parse",
                              f"refs/heads/{self.manifest['branch']}"],
                             capture_output=True, text=True).stdout.strip()
        self.assertEqual(tip, replay_setup.git("rev-parse", "HEAD", cwd=self.docs()))
        after = subprocess.run(["git", "--git-dir", str(canonical), "show-ref"],
                               capture_output=True, text=True).stdout
        self.assertEqual(after, before)                    # canonical untouched
        self.reply("910001", line=True)
        self.publication("clear", "--docs-repo", self.docs())

    def test_fork_remote_not_named_origin(self):
        self.fork_publish(triangular=False)

    def test_triangular_fetch_canonical_push_fork(self):
        self.fork_publish(triangular=True)

    def test_multiple_push_destinations_stop_before_save(self):
        _, fork, _ = self.fork_setup()
        replay_setup.git("remote", "set-url", "--push", "contrib", str(fork), cwd=self.docs())
        replay_setup.git("remote", "set-url", "--add", "--push", "contrib",
                         str(self.ws / "remotes/second.git"), cwd=self.docs())
        self.handoff("snapshot", "--staging", self.staging)
        sub(self.staging / "candidate/03-design.md", REDIS, PG)
        result = self.handoff("commit", "--staging", self.staging, "--docs-repo", self.docs(),
                              "--push-remote", "contrib", "--push-url", str(fork), ok=False)
        self.assertEqual(result.returncode, 3)
        self.assertIn("exactly one push destination", result.stderr)
        self.assertIn(REDIS, read(self.art / "03-design.md"))        # nothing saved
        self.assertFalse((self.art / "respond-publish.json").exists())

    def test_crash_after_docs_commit_before_record(self):
        self.fork_setup()
        self.save_round(prebuilt=True)
        docs = self.docs()
        state = self.pub_check()[1]
        for path in state["publish"]:
            rel = "03-design.md" if path == self.manifest["design_path"] else "04-testplan.md"
            shutil.copy(self.art / rel, docs / path)
        replay_setup.git("commit", "-qam", "Design FIX-101: address review", cwd=docs)
        # interrupted here: no `committed`, no push
        state = self.pub_check()[1]
        self.assertEqual((state["status"], state.get("found_commit")), ("pending-push", True))
        self.publication("push", "--docs-repo", docs)
        fork = self.ws / "remotes/fork-owner/planning-docs.git"
        count = subprocess.run(["git", "--git-dir", str(fork), "rev-list", "--count",
                                f"{self.manifest['docs_initial_commit']}..refs/heads/{self.manifest['branch']}"],
                               capture_output=True, text=True).stdout.strip()
        self.assertEqual(count, "1")                         # one commit, no duplicate
        again = self.pub_check()[1]
        self.assertEqual((again["status"], again["publish"]), ("published", {}))
        self.reply("910001", line=True)
        self.publication("clear", "--docs-repo", docs)
        replies = [line for line in read(self.ws / "stub/replies.jsonl").splitlines() if line]
        self.assertEqual(len(replies), 1)                    # replied exactly once

    def test_unrecorded_arbitrary_commit_is_rejected(self):
        self.save_round()
        (self.docs() / "extra.md").write_text("not approved\n")
        replay_setup.git("add", "extra.md", cwd=self.docs())
        replay_setup.git("commit", "-qm", "unrelated", cwd=self.docs())
        code, state = self.pub_check()
        self.assertEqual(code, 3)
        self.assertTrue(any("unrecorded local docs commit does not match" in b
                            for b in state["blocked"]), state)
        self.assertEqual(self.publication("push", "--docs-repo", self.docs(), ok=False).returncode, 3)

    def test_local_only_save_needs_no_docs_write(self):
        self.save_round(design=False, testplan=False)
        code, state = self.pub_check()
        self.assertEqual((code, state["status"], state["publish"]), (0, "local-only", {}))
        before = replay_setup.git("rev-parse", "HEAD", cwd=self.docs())
        self.reply("910001", line=True)
        self.publication("clear", "--docs-repo", self.docs())
        self.assertEqual(replay_setup.git("rev-parse", "HEAD", cwd=self.docs()), before)

    def remote_tip(self):
        return subprocess.run(["git", "--git-dir", str(self.remote()), "rev-parse",
                               f"refs/heads/{self.manifest['branch']}"],
                              capture_output=True, text=True).stdout.strip()

    def other_writer(self, path="other.md"):
        other = self.ws / ("other-" + path.replace("/", "-"))
        subprocess.run(["git", "clone", "-q", "-b", self.manifest["branch"], str(self.remote()),
                        str(other)], check=True, capture_output=True)
        (other / path).write_text("unrelated\n")
        replay_setup.git("add", "-A", cwd=other)
        replay_setup.git("commit", "-qm", "unrelated", cwd=other)
        replay_setup.git("push", "-q", cwd=other)

    def test_changed_remote_after_confirmation_stops_before_save(self):
        self.build()
        confirmed = self.push_url()
        replay_setup.git("remote", "set-url", "origin", str(self.ws / "remotes/elsewhere.git"),
                         cwd=self.docs())
        self.handoff("snapshot", "--staging", self.staging)
        sub(self.staging / "candidate/03-design.md", REDIS, PG)
        result = self.handoff("commit", "--staging", self.staging, "--docs-repo", self.docs(),
                              "--push-remote", "origin", "--push-url", confirmed, ok=False)
        self.assertEqual(result.returncode, 3)
        self.assertIn("no longer points to the confirmed push URL", result.stderr)
        self.assertIn(REDIS, read(self.art / "03-design.md"))
        self.assertFalse((self.art / "respond-publish.json").exists())

    def test_failed_published_read_leaves_no_old_copy(self):
        self.build()
        out = self.art / "recovered-testplan.md"
        out.write_text("stale bytes from an earlier read\n")
        result = self.handoff_plain("published-file", "--docs-repo", self.docs(), "--push-remote",
                                    "origin", "--push-url", self.push_url(), "--branch",
                                    self.manifest["branch"], "--path", "missing/testplan.md",
                                    "--out", out)
        self.assertEqual(result.returncode, 3)
        self.assertFalse(out.exists())
        ok = self.handoff_plain("published-file", "--docs-repo", self.docs(), "--push-remote",
                                "origin", "--push-url", self.push_url(), "--branch",
                                self.manifest["branch"], "--path", self.manifest["testplan_path"],
                                "--out", out)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertIn("TC-FR2-01", read(out))

    def handoff_plain(self, *args):
        return self.run_cmd(sys.executable, HANDOFF, *args, ok=False)

    def test_dirty_checkout_with_unrelated_staged_edit_is_not_published(self):
        self.save_round()
        docs = self.docs()
        (docs / "notes.md").write_text("user work in progress\n")
        replay_setup.git("add", "notes.md", cwd=docs)
        before = self.remote_tip()
        code, state = self.pub_check()
        self.assertEqual(code, 3)
        self.assertIn("docs repo has uncommitted or staged changes", state["blocked"])
        prepared = self.publication("prepare", "--docs-repo", docs, ok=False)
        self.assertEqual(prepared.returncode, 3)
        self.assertEqual(read(docs / "notes.md"), "user work in progress\n")   # preserved
        self.assertIn("A  notes.md", replay_setup.git("status", "--porcelain", cwd=docs))
        self.assertEqual(self.remote_tip(), before)                              # not published

    def test_behind_branch_is_fast_forwarded_before_copy(self):
        self.save_round()
        self.other_writer()
        docs = self.docs()
        state = json.loads(self.publication("prepare", "--docs-repo", docs).stdout)
        self.assertEqual(state["status"], "pending-publish")
        self.assertEqual(replay_setup.git("rev-parse", "HEAD", cwd=docs), self.remote_tip())
        self.assertTrue((docs / "other.md").exists())
        self.assertEqual(self.docs_commit()[0].returncode, 0)
        self.assertEqual(json.loads(self.publication("push", "--docs-repo", docs).stdout)["status"],
                         "published")

    def test_diverged_branch_is_not_published(self):
        self.save_round()
        docs = self.docs()
        (docs / "local.md").write_text("local only\n")
        replay_setup.git("add", "local.md", cwd=docs)
        replay_setup.git("commit", "-qm", "local", cwd=docs)
        self.other_writer()
        before = self.remote_tip()
        code, state = self.pub_check()
        self.assertEqual(code, 3)
        self.assertEqual(self.publication("push", "--docs-repo", docs, ok=False).returncode, 3)
        self.assertEqual(self.remote_tip(), before)
        self.assertTrue((docs / "local.md").exists())                            # not reset

    def test_recorded_commit_rechecked_on_fresh_tip(self):
        self.save_round()
        result, sha = self.docs_commit()
        self.assertEqual(result.returncode, 0)
        self.other_writer()                     # destination moved after `committed`
        before = self.remote_tip()
        pushed = self.publication("push", "--docs-repo", self.docs(), ok=False)
        self.assertEqual(pushed.returncode, 3)
        self.assertIn("recorded docs commit does not match the save", pushed.stdout)
        self.assertEqual(self.remote_tip(), before)
        self.assertEqual(json.loads(read(self.art / "respond-publish.json"))["docs_commit"], sha)

    def test_two_interrupted_commits_are_rejected(self):
        self.save_round()
        docs = self.docs()
        shutil.copy(self.art / "03-design.md", docs / self.manifest["design_path"])
        replay_setup.git("commit", "-qam", "part 1", cwd=docs)
        shutil.copy(self.art / "04-testplan.md", docs / self.manifest["testplan_path"])
        replay_setup.git("commit", "-qam", "part 2", cwd=docs)
        code, state = self.pub_check()
        self.assertEqual(code, 3)
        self.assertTrue(any("single commit" in b for b in state["blocked"]), state)

    def test_push_failure_output_is_redacted(self):
        self.save_round()
        self.docs_commit()
        self.reject_pushes()
        try:
            failed = json.loads(self.publication("push", "--docs-repo", self.docs(), ok=False).stdout)
        finally:
            self.reject_pushes(on=False)
        self.assertEqual(failed["status"], "push-failed")
        self.assertTrue(failed["error"].startswith("push to the recorded destination"))
        self.assertNotIn("remote:", failed["error"])

    def test_respond_resolver_invocation_and_pinned_identity(self):
        """Runs publish.py resolve-remotes exactly as respond.md does. Only the
        forge metadata read (`gh repo view`) is a local stand-in; nothing is
        pushed and no network is used."""
        repo = self.ws / "resolver-docs"
        repo.mkdir(parents=True)
        # hermetic git: ignore any global/system URL rewriting
        hermetic = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

        def g(*args):
            done = subprocess.run(["git", *args], cwd=repo, env=hermetic, text=True,
                                  capture_output=True, check=True)
            return done.stdout.strip()
        g("init", "-q")
        canonical = "https://github.com/fixture-org/planning-docs.git"
        fork = "https://github.com/fork-owner/planning-docs.git"
        g("remote", "add", "origin", canonical)
        g("remote", "add", "contrib", fork)
        userinfo = "fixture-user" + ":" + "fixture-placeholder"   # synthetic
        g("remote", "set-url", "--push", "contrib", fork.replace("https://", f"https://{userinfo}@"))
        bindir = self.ws / "forge-stub"
        bindir.mkdir()
        stub = bindir / "gh"
        stub.write_text(
            "#!/usr/bin/env python3\nimport json, sys\n"
            "a = sys.argv[1:]\n"
            "meta = {'fixture-org/planning-docs': {'nameWithOwner': 'fixture-org/planning-docs', "
            "'isFork': False, 'parent': None}, 'fork-owner/planning-docs': {'nameWithOwner': "
            "'fork-owner/planning-docs', 'isFork': True, 'parent': {'name': 'planning-docs', "
            "'owner': {'login': 'fixture-org'}}}}\n"
            "if a[:2] == ['repo', 'view'] and a[2] in meta:\n"
            "    print(json.dumps(meta[a[2]])); sys.exit(0)\n"
            "sys.exit(1)\n")
        stub.chmod(0o755)
        env = {**hermetic, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}
        publish = REPO / "_shared/scripts/publish.py"
        result = subprocess.run([sys.executable, str(publish), "resolve-remotes",
                                 "--configured-remote", canonical],
                                cwd=repo, env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)
        self.assertEqual((out["upstream_remote"], out["push_remote"], out["cross_repository"]),
                         ("origin", "contrib", True))
        self.assertNotIn("fixture-placeholder", result.stdout)
        sys.path.insert(0, str(REPO / "design/scripts"))
        import respond_handoff
        raw = g("remote", "get-url", "--push", "contrib")
        self.assertEqual(respond_handoff.redact_url(raw), out["push_url"])   # same identity
        g("remote", "set-url", "--add", "--push", "contrib",
          "https://github.com/someone-else/planning-docs.git")
        again = subprocess.run([sys.executable, str(publish), "resolve-remotes",
                                "--configured-remote", canonical],
                               cwd=repo, env=env, text=True, capture_output=True)
        self.assertNotEqual(again.returncode, 0)                    # stops on several destinations

    def delete_round(self):
        self.build()
        self.handoff("snapshot", "--staging", self.staging)
        sub(self.staging / "candidate/03-design.md", REDIS, PG)
        (self.staging / "candidate/04-testplan.md").unlink()
        self.handoff("commit", "--staging", self.staging, "--docs-repo", self.docs(),
                     "--push-remote", "origin", "--push-url", self.push_url("origin"),
                     "--delete", "04-testplan.md", "--comment-id", "910001")
        shutil.rmtree(self.staging)

    def test_deletion_resume_with_metadata_already_cleared(self):
        self.delete_round()
        meta = self.art / "publish-metadata.json"     # cleared by an older run/interruption
        data = json.loads(read(meta))
        data.pop("testplan_file_path")
        meta.write_text(json.dumps(data))
        state = json.loads(self.publication("prepare", "--docs-repo", self.docs()).stdout)
        self.assertEqual(state["publish"][self.manifest["testplan_path"]], "delete")
        # consumer follows the publish map, not the current metadata
        result, _ = self.docs_commit()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        out = json.loads(self.publication("push", "--docs-repo", self.docs()).stdout)
        self.assertEqual(out["status"], "published")
        shown = subprocess.run(["git", "--git-dir", str(self.remote()), "cat-file", "-e",
                                f"refs/heads/{self.manifest['branch']}:{self.manifest['testplan_path']}"])
        self.assertNotEqual(shown.returncode, 0)            # removed at the destination

    def published_deletion_pending(self):
        """Deletion pushed to the destination, then a crash before bookkeeping."""
        self.delete_round()
        self.docs_commit()
        replay_setup.git("push", "-q", "origin", f"HEAD:refs/heads/{self.manifest['branch']}",
                         cwd=self.docs())
        return replay_setup.git("rev-parse", "HEAD", cwd=self.docs())

    def test_deletion_already_published_is_finalized_by_clear(self):
        head = self.published_deletion_pending()
        meta = self.art / "publish-metadata.json"
        self.assertIn("testplan_file_path", read(meta))     # still present after the crash
        state = json.loads(self.publication("prepare", "--docs-repo", self.docs()).stdout)
        self.assertEqual((state["status"], state["publish"]), ("published", {}))
        self.assertEqual(replay_setup.git("rev-parse", "HEAD", cwd=self.docs()), head)
        self.reply("910001", line=True)
        out = json.loads(self.publication("clear", "--docs-repo", self.docs()).stdout)
        self.assertTrue(out["metadata_cleaned"])
        self.assertNotIn("testplan_file_path", json.loads(read(meta)))
        self.assertFalse((self.art / "respond-publish.json").exists())
        self.assertEqual(replay_setup.git("rev-parse", "HEAD", cwd=self.docs()), head)
        posts = [line for line in read(self.ws / "stub/replies.jsonl").splitlines() if line]
        self.assertEqual(len(posts), 1)

    def test_deletion_finalized_with_explicit_skip(self):
        self.published_deletion_pending()
        self.publication("clear", "--docs-repo", self.docs(), "--skip-reply", "910001")
        self.assertNotIn("testplan_file_path", json.loads(read(self.art / "publish-metadata.json")))
        self.assertEqual(read(self.ws / "stub/replies.jsonl"), "")

    def test_clear_keeps_record_on_mismatch_or_unverified(self):
        self.delete_round()
        meta = self.art / "publish-metadata.json"
        before = read(meta)
        # unverified: nothing published yet
        self.reply("910001", line=True)
        self.assertEqual(self.publication("clear", "--docs-repo", self.docs(), ok=False).returncode, 3)
        self.assertEqual(read(meta), before)
        self.assertTrue((self.art / "respond-publish.json").exists())
        # published, but metadata now names a different testplan path
        self.docs_commit()
        self.publication("push", "--docs-repo", self.docs())
        data = json.loads(before)
        data["testplan_file_path"] = "elsewhere/testplan.md"
        meta.write_text(json.dumps(data))
        self.assertEqual(self.publication("clear", "--docs-repo", self.docs(), ok=False).returncode, 3)
        self.assertEqual(json.loads(read(meta))["testplan_file_path"], "elsewhere/testplan.md")
        self.assertTrue((self.art / "respond-publish.json").exists())

    def test_ordinary_clear_leaves_metadata_unchanged(self):
        self.save_round()
        meta = self.art / "publish-metadata.json"
        before = read(meta)
        self.docs_commit()
        self.publication("push", "--docs-repo", self.docs())
        self.reply("910001", line=True)
        out = json.loads(self.publication("clear", "--docs-repo", self.docs()).stdout)
        self.assertFalse(out["metadata_cleaned"])
        self.assertEqual(read(meta), before)

    def recovered_round(self, edit_testplan=True):
        self.build()
        (self.art / "04-testplan.md").unlink()
        out = self.art / "recovered-testplan.md"
        self.handoff_plain("published-file", "--docs-repo", self.docs(), "--push-remote", "origin",
                           "--push-url", self.push_url(), "--branch", self.manifest["branch"],
                           "--path", self.manifest["testplan_path"], "--out", out)
        self.handoff("snapshot", "--staging", self.staging, "--recovered-testplan", out)
        cand = self.staging / "candidate"
        sub(cand / "03-design.md", REDIS, PG)
        if edit_testplan:
            sub(cand / "04-testplan.md", TC_OLD, TC_NEW)
        self.other_writer(self.manifest["testplan_path"])   # newer testplan upstream
        return self.handoff("commit", "--staging", self.staging, "--docs-repo", self.docs(),
                            "--push-remote", "origin", "--push-url", self.push_url(),
                            "--comment-id", "910001", ok=False)

    def test_recovered_testplan_changed_upstream_blocks_save(self):
        result = self.recovered_round()
        self.assertEqual(result.returncode, 3)
        self.assertIn("published testplan changed since it was recovered", result.stderr)
        self.assertFalse((self.art / "04-testplan.md").exists())        # no stale write
        self.assertIn(REDIS, read(self.art / "03-design.md"))           # nothing saved
        self.assertTrue((self.staging / "candidate/04-testplan.md").exists())   # bundle kept
        self.assertFalse((self.art / "respond-publish.json").exists())

    def test_recovered_testplan_unchanged_does_not_block_other_paths(self):
        result = self.recovered_round(edit_testplan=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(PG, read(self.art / "03-design.md"))
        self.assertFalse((self.art / "04-testplan.md").exists())

    def test_replied_but_unlogged_is_repaired_without_reposting(self):
        self.save_round()
        self.docs_commit()
        self.publication("push", "--docs-repo", self.docs())
        body = self.ws / "reply.md"
        body.write_text("Thanks, addressed.\n")
        self.run_cmd(sys.executable, PR_COMMENTS, "reply", "--owner", "fixture-org", "--repo",
                     "planning-docs", "--pr", "7", "--body-file", body, "--comment-id", "910001")
        self.publication("replied", "--comment-id", "910001")
        # interrupted before the responses log
        refused = self.publication("clear", "--docs-repo", self.docs(), ok=False)
        self.assertEqual(refused.returncode, 1)
        state = self.pub_check()[1]
        self.assertEqual(state["replied"], ["910001"])
        # resume: log only (respond.md Step 1), no second post
        self.run_cmd(sys.executable, PR_COMMENTS, "log", "--responses-log",
                     self.art / "responses.jsonl", "--comment-id", "910001")
        self.publication("clear", "--docs-repo", self.docs())
        posts = [line for line in read(self.ws / "stub/replies.jsonl").splitlines() if line]
        self.assertEqual(len(posts), 1)

    def superseding_publish_round(self):
        self.build()
        self.defer()                                   # pending handoff from an earlier round
        created = json.loads(self.handoff("check").stdout)["created_at"]
        self.handoff("snapshot", "--staging", self.staging)
        sub(self.staging / "candidate/03-design.md", "IC-1:", "IC-1 :")
        out = json.loads(self.handoff("commit", "--staging", self.staging, "--docs-repo",
                                      self.docs(), "--push-remote", "origin", "--push-url",
                                      self.push_url(), "--comment-id", "910001",
                                      "--supersedes-handoff", created).stdout)
        self.assertEqual(out["superseded_handoff"], "deferred to publication")
        shutil.rmtree(self.staging)
        self.assertTrue((self.art / "respond-handoff.json").exists())   # not before publication
        return created

    def test_superseded_handoff_retired_after_verified_publication(self):
        self.superseding_publish_round()
        self.docs_commit()
        self.reject_pushes()
        try:
            self.assertEqual(self.publication("push", "--docs-repo", self.docs(), ok=False).returncode, 3)
        finally:
            self.reject_pushes(on=False)
        self.assertTrue((self.art / "respond-handoff.json").exists())   # failed publish keeps it
        self.publication("push", "--docs-repo", self.docs())             # recovery
        self.reply("910001", line=True)
        out = json.loads(self.publication("clear", "--docs-repo", self.docs()).stdout)
        self.assertEqual(out["superseded_handoff"], "retired")
        self.assertFalse((self.art / "respond-handoff.json").exists())

    def test_superseded_handoff_kept_when_identity_changed(self):
        self.superseding_publish_round()
        handoff = self.art / "respond-handoff.json"
        data = json.loads(read(handoff))
        data["created_at"] = "2099-01-01T00:00:00+00:00"            # a different handoff now
        handoff.write_text(json.dumps(data))
        self.docs_commit()
        self.publication("push", "--docs-repo", self.docs())
        self.reply("910001", line=True)
        out = json.loads(self.publication("clear", "--docs-repo", self.docs()).stdout)
        self.assertTrue(out["superseded_handoff"].startswith("kept"))
        self.assertTrue(handoff.exists())

    def test_publish_set_follows_saved_files(self):
        self.save_round(testplan=False)
        code, state = self.pub_check()
        self.assertEqual(state["publish"], {self.manifest["design_path"]: "write"})

    def test_recover_after_save_before_docs_commit(self):
        self.save_round()
        self.assertEqual(self.pub_check()[1]["status"], "pending-publish")
        result, _ = self.docs_commit()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.publication("push", "--docs-repo", self.docs()).returncode, 0)
        self.reply("910001", line=True)
        self.publication("clear", "--docs-repo", self.docs())
        self.assertEqual(self.pub_check()[0], 2)

    def test_failed_push_then_resume_after_commit(self):
        self.save_round()
        self.assertEqual(self.docs_commit()[0].returncode, 0)
        self.reject_pushes()
        failed = self.publication("push", "--docs-repo", self.docs(), ok=False)
        self.assertEqual(failed.returncode, 3)
        self.assertEqual(json.loads(failed.stdout)["status"], "push-failed")
        self.assertEqual(read(self.ws / "stub/replies.jsonl"), "")      # no reply yet
        self.reject_pushes(on=False)
        self.assertEqual(self.pub_check()[1]["status"], "pending-push")      # resumed next round
        pushed = json.loads(self.publication("push", "--docs-repo", self.docs()).stdout)
        self.assertEqual(pushed["status"], "published")                   # fresh verification
        refused = self.publication("clear", "--docs-repo", self.docs(), ok=False)
        self.assertEqual(refused.returncode, 1)                           # reply not logged
        self.reply("910001", line=True)
        self.publication("clear", "--docs-repo", self.docs())

    def test_push_done_before_bookkeeping(self):
        self.save_round()
        self.docs_commit()
        replay_setup.git("push", "-q", "origin", f"HEAD:refs/heads/{self.manifest['branch']}",
                         cwd=self.docs())
        self.assertEqual(self.pub_check()[1]["status"], "published")
        # reply posted but log bookkeeping interrupted: record it, do not re-post
        self.publication("replied", "--comment-id", "910001")
        self.assertEqual(self.pub_check()[1]["replied"], ["910001"])
        self.publication("clear", "--docs-repo", self.docs(), "--skip-reply", "910001")

    def test_publication_fails_closed(self):
        self.save_round()
        # divergent affected remote content before any docs commit
        other = self.ws / "other"
        subprocess.run(["git", "clone", "-q", "-b", self.manifest["branch"], str(self.remote()),
                        str(other)], check=True, capture_output=True)
        (other / self.manifest["design_path"]).write_text("someone else\n")
        replay_setup.git("commit", "-qam", "other", cwd=other)
        replay_setup.git("push", "-q", cwd=other)
        code, state = self.pub_check()
        self.assertEqual(code, 3)
        self.assertIn("affected docs content changed on the push destination since the save",
                      state["blocked"])

    def test_identity_branch_fetch_and_local_checks(self):
        self.save_round()
        docs = self.docs()
        replay_setup.git("checkout", "-q", "-b", "unrelated", cwd=docs)
        self.assertIn(f"docs repo is not on branch {self.manifest['branch']}", self.pub_check()[1]["blocked"])
        replay_setup.git("checkout", "-q", self.manifest["branch"], cwd=docs)
        good = replay_setup.git("remote", "get-url", "origin", cwd=docs)
        replay_setup.git("remote", "set-url", "--push", "origin", str(self.ws / "elsewhere.git"), cwd=docs)
        self.assertIn("push destination differs from the recorded target",
                      self.pub_check()[1]["blocked"])
        replay_setup.git("remote", "set-url", "--push", "origin", good, cwd=docs)
        moved = self.remote().with_name("moved.git")
        self.remote().rename(moved)
        self.assertIn("could not read the push destination", self.pub_check()[1]["blocked"])
        moved.rename(self.remote())
        text = read(self.art / "04-testplan.md")
        (self.art / "04-testplan.md").write_text(text + "edit\n")
        self.assertIn("local 04-testplan.md does not match the saved content", self.pub_check()[1]["blocked"])
        (self.art / "04-testplan.md").write_text(text)
        meta = self.art / "publish-metadata.json"
        data = json.loads(read(meta))
        data["branch"] = "other-branch"
        meta.write_text(json.dumps(data))
        self.assertIn("publish target changed since the save", self.pub_check()[1]["blocked"])

    def test_committed_rejects_wrong_bundle(self):
        self.save_round()
        docs = self.docs()
        (docs / "extra.md").write_text("not approved\n")
        result, _ = self.docs_commit()
        self.assertEqual(result.returncode, 3)
        self.assertIn("unexpected paths: extra.md", result.stdout)
        self.assertEqual(self.pub_check()[1]["docs_commit"], None)          # nothing recorded

    def test_partial_save_is_not_auto_finished(self):
        self.save_round()
        record = self.art / "respond-publish.json"
        data = json.loads(read(record))
        data["state"] = "saving"
        record.write_text(json.dumps(data))
        (self.art / "03-design.md").write_text("half written\n")
        code, state = self.pub_check()
        self.assertEqual(code, 3)
        self.assertIn("local 03-design.md does not match the saved content (partial save)",
                      state["blocked"])

    def test_installed_script_hashes_without_rendered_footer(self):
        self.manifest = replay_setup.build(REPO, self.ws, True, True)   # real install.sh
        self.art = self.ws / "project/.artifacts/design/FIX-101"
        self.staging = self.art / "respond-staging"
        self.env = {**os.environ, "HOME": str(self.ws / "home"),
                    "PATH": f"{self.ws / 'bin'}{os.pathsep}{os.environ['PATH']}",
                    "REPLAY_WORKSPACE": str(self.ws)}
        installed = self.ws / "home/.ai-workflows/design/scripts/respond_handoff.py"
        self.assertTrue(installed.is_file())
        run = lambda *a, ok=True: self.run_cmd(sys.executable, installed, *a, ok=ok)
        run("snapshot", "--artifact-dir", self.art, "--staging", self.staging)
        sub(self.staging / "candidate/03-design.md", REDIS, PG)
        run("commit", "--artifact-dir", self.art, "--staging", self.staging,
            "--docs-repo", self.docs(), "--push-remote", "origin",
            "--push-url", self.push_url("origin"), "--comment-id", "910001")
        design = self.art / "03-design.md"
        footer = ("\n---\n\n## Provenance\n\nAuthored: fixture\n\n"
                  '<!-- ai-workflow-provenance:{"schema_version":1} -->\n')
        design.write_text(read(design) + footer)          # renderer-owned footer only
        ok = run("publication", "--artifact-dir", self.art, "check", "--docs-repo", self.docs())
        self.assertEqual(json.loads(ok.stdout)["status"], "pending-publish")
        design.write_text(read(design).replace("PostgreSQL", "MySQL"))  # body change
        bad = run("publication", "--artifact-dir", self.art, "check", "--docs-repo",
                  self.docs(), ok=False)
        self.assertEqual(bad.returncode, 3)

    def test_approved_testplan_deletion_publishes_and_clears(self):
        self.build()
        self.handoff("snapshot", "--staging", self.staging)
        sub(self.staging / "candidate/03-design.md", REDIS, PG)
        (self.staging / "candidate/04-testplan.md").unlink()
        self.handoff("commit", "--staging", self.staging, "--docs-repo", self.docs(),
                     "--push-remote", "origin", "--push-url", self.push_url("origin"),
                     "--delete", "04-testplan.md",
                     "--comment-id", "910001")
        shutil.rmtree(self.staging)
        meta = self.art / "publish-metadata.json"           # respond.md removes the field
        data = json.loads(read(meta))
        data.pop("testplan_file_path")
        meta.write_text(json.dumps(data))
        self.assertEqual(self.pub_check()[1]["publish"],
                         {self.manifest["design_path"]: "write",
                          self.manifest["testplan_path"]: "delete"})
        result, _ = self.docs_commit()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(self.publication("push", "--docs-repo", self.docs()).stdout)["status"],
                         "published")
        self.reply("910001", line=True)
        self.publication("clear", "--docs-repo", self.docs())

    def test_blocked_record_can_be_explicitly_abandoned(self):
        self.save_round()
        (self.art / "03-design.md").write_text("changed by hand\n")
        self.assertEqual(self.pub_check()[0], 3)
        self.publication("abandon")
        self.assertEqual(self.pub_check()[0], 2)

    def test_handoff_helper_resolves_from_installed_symlinked_skill(self):
        self.manifest = replay_setup.build(REPO, self.ws, True, True)   # real install.sh
        installed = self.ws / "project/.claude/skills/design"
        self.assertTrue(installed.is_symlink() or installed.resolve() != installed)
        loaded = [(installed / "skills/respond.md", "../scripts/respond_handoff.py"),
                  (installed / "skills/revise.md", "../scripts/respond_handoff.py"),
                  (installed / "coverage-impact-gate.md", "scripts/respond_handoff.py"),
                  (REPO / "design/skills/respond.md", "../scripts/respond_handoff.py"),
                  (REPO / "design/coverage-impact-gate.md", "scripts/respond_handoff.py")]
        elsewhere = self.ws / "stub"                      # unrelated working directory
        for skill, rel in loaded:
            self.assertTrue(skill.is_file(), skill)
            helper = os.path.normpath(os.path.join(os.path.dirname(skill), rel))
            done = subprocess.run([sys.executable, helper, "--help"], text=True,
                                  capture_output=True, cwd=elsewhere)
            self.assertEqual(done.returncode, 0, (skill, done.stderr))
        self.assertIn(
            "`scripts/respond_handoff.py`, relative to this file's directory",
            " ".join(read(GATE).split()))

    def test_installed_helper_supersedes_only_the_named_handoff(self):
        self.manifest = replay_setup.build(REPO, self.ws, False, True)  # unpublished, installed
        self.art = self.ws / "project/.artifacts/design/FIX-101"
        self.staging = self.art / "respond-staging"
        self.env = {**os.environ, "PATH": f"{self.ws / 'bin'}{os.pathsep}{os.environ['PATH']}",
                    "REPLAY_WORKSPACE": str(self.ws)}
        helper = os.path.normpath(str(self.ws / "project/.claude/skills/design/skills/../scripts/"
                                                "respond_handoff.py"))
        run = lambda *a, ok=True: self.run_cmd(sys.executable, helper, *a, ok=ok)
        run("snapshot", "--artifact-dir", self.art, "--staging", self.staging)
        sub(self.staging / "candidate/03-design.md", REDIS, PG)
        run("write", "--artifact-dir", self.art, "--staging", self.staging, "--reason", "declined")
        shutil.rmtree(self.staging)
        created = json.loads(run("check", "--artifact-dir", self.art).stdout)["created_at"]
        run("snapshot", "--artifact-dir", self.art, "--staging", self.staging)
        sub(self.staging / "candidate/03-design.md", "IC-1:", "IC-1 :")
        wrong = run("commit", "--artifact-dir", self.art, "--staging", self.staging,
                    "--supersedes-handoff", "2000-01-01T00:00:00+00:00", ok=False)
        self.assertEqual(wrong.returncode, 3)
        self.assertNotIn("IC-1 :", read(self.art / "03-design.md"))     # nothing saved
        out = json.loads(run("commit", "--artifact-dir", self.art, "--staging", self.staging,
                             "--supersedes-handoff", created).stdout)
        self.assertEqual(out["superseded_handoff"], "retired")
        self.assertFalse((self.art / "respond-handoff.json").exists())

    def test_respond_commit_boundary_names_supersede_command(self):
        commit = " ".join(section(read(DESIGN_RESPOND), "#### Commit boundary").split())
        self.assertIn('--supersedes-handoff "{created_at}"', commit)
        self.assertIn("Never add `--supersedes-handoff` otherwise", commit)
        base = commit.find("--staging {staging} --comment-id {id} ```")
        flagged = commit.find('--supersedes-handoff "{created_at}"')
        self.assertTrue(0 <= base < flagged)
        publish_args = commit.find("--push-remote {push_remote} --push-url")
        same = commit.find("including the published-design `--docs-repo`, `--push-remote`, "
                           "and `--push-url` arguments above when they apply")
        self.assertTrue(0 <= publish_args < same < flagged, (publish_args, same, flagged))

    def test_no_pending_round_does_not_touch_docs(self):
        self.build()
        before = replay_setup.git("rev-parse", "HEAD", cwd=self.docs())
        result = self.publication("check", "--docs-repo", self.docs(), ok=False)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(replay_setup.git("rev-parse", "HEAD", cwd=self.docs()), before)

    def test_commit_refused_while_publication_pending(self):
        self.save_round()
        self.handoff("snapshot", "--staging", self.staging)
        sub(self.staging / "candidate/03-design.md", "IC-1:", "IC-1 :")
        result = self.handoff("commit", "--staging", self.staging, "--docs-repo",
                              self.docs(), "--push-remote", "origin",
                              "--push-url", self.push_url("origin"), ok=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("pending publication", result.stderr)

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
    def revise(self, keep_requested=True, resolve=True):
        self.build(published=False)
        staging = self.art / "revise-staging"
        staging.mkdir()
        shutil.copy(self.art / "03-design.md", staging / "03-design.md")
        shutil.copy(self.art / "04-testplan.md", staging / "04-testplan.md")
        draft = staging / "03-design.md"
        if keep_requested:
            sub(draft, "## 4. Acceptance Criteria",
                "### 3.3 Channel Adapters\n\nEmail and webhook adapters each implement "
                "the channel interface.\n\n## 4. Acceptance Criteria")
            selected = draft
        else:  # mutated: reread canonical as the scan input
            selected = self.art / "03-design.md"
        text = read(selected).replace("The notification relay keeps", "The alert relay keeps")
        if not resolve:
            # Step 4: a deferred contradiction remains -> stop, no save
            draft.write_text(text)
            return
        text = text.replace(AC_OLD, AC_NEW)                      # resolved contradiction
        (self.art / "03-design.md").write_text(text)
        sub(staging / "04-testplan.md", TC_OLD, TC_NEW)          # approved gate update
        shutil.copy(staging / "04-testplan.md", self.art / "04-testplan.md")
        shutil.rmtree(staging)

    def test_revise_unresolved_contradiction_does_not_save(self):
        self.revise(resolve=False)
        self.assertEqual(self.check("revise-unresolved-contradiction"), [])
        self.assertTrue(self.check("revise-dual-edit"))          # positive state not reached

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


# ---------------------------------------------------------------------------
# PRD /revise unfinished publication (real helper, disposable repositories)
# ---------------------------------------------------------------------------
PRD_RESUME = REPO / "prd/scripts/publish_resume.py"
FOOTER = ("\n---\n\n## Provenance\n\nAuthored: fixture\n\n"
          '<!-- ai-workflow-provenance:{"schema_version":1} -->\n')


@unittest.skipUnless(shutil.which("git"), "git is required")
class BehaviorPrdPublicationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.remote, self.docs, self.art = root / "remote.git", root / "docs", root / "art"
        subprocess.run(["git", "init", "-q", "--bare", str(self.remote)], check=True)
        subprocess.run(["git", "clone", "-q", str(self.remote), str(self.docs)],
                       check=True, capture_output=True)
        for key, value in (("user.name", "Fixture Author"),
                           ("user.email", "fixture@example.invalid"),
                           ("commit.gpgsign", "false")):
            self.git("config", "--local", key, value)
        self.git("checkout", "-q", "-b", "prd/FIX-7")
        (self.docs / "rel").mkdir()
        (self.docs / "rel/prd.md").write_text("# PRD\n\nFR-1: v1\n" + FOOTER)
        (self.docs / "notes.md").write_text("notes\n")
        self.git("add", "-A"); self.git("commit", "-qm", "publish")
        self.git("push", "-q", "-u", "origin", "prd/FIX-7")
        self.art.mkdir()
        (self.art / "publish-metadata.json").write_text(json.dumps(
            {"prd_file_path": "rel/prd.md", "branch": "prd/FIX-7", "pr_number": 7}))
        (self.art / "03-prd.md").write_text("# PRD\n\nFR-1: v2\n" + FOOTER)   # saved

    def tearDown(self):
        self._tmp.cleanup()

    def git(self, *args, cwd=None):
        return replay_setup.git(*args, cwd=cwd or self.docs)

    push_remote = "origin"
    push_repo = "fixture-org/planning-docs"
    upstream_repo = "fixture-org/planning-docs"

    def pr_json(self, **override):
        """Read-only stand-in for `gh pr view 7 --repo <upstream> --json ...`."""
        owner, name = self.push_repo.split("/")
        pr = {"number": 7, "state": "OPEN", "headRefName": "prd/FIX-7",
              "headRepository": {"name": name}, "headRepositoryOwner": {"login": owner}}
        pr.update(override)
        path = Path(self._tmp.name) / "pr-head.json"
        path.write_text(json.dumps(pr))
        return path

    def helper(self, action, ok=True, script=None, pr=None):
        extra = []
        if action == "record":
            url = self.git("remote", "get-url", "--push", self.push_remote)
            extra = ["--push-remote", self.push_remote, "--push-url", url,
                     "--upstream-repo", self.upstream_repo, "--push-repo", self.push_repo]
        if action in ("record", "push"):
            extra += ["--pr-json", str(pr or self.pr_json())]
        done = subprocess.run([sys.executable, str(script or PRD_RESUME), action,
                               "--artifact-dir", str(self.art), "--docs-repo", str(self.docs),
                               *extra], text=True, capture_output=True)
        if ok:
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done

    def status(self):
        done = self.helper("status", ok=False)
        return done.returncode, (json.loads(done.stdout) if done.stdout.strip() else {})

    def copy(self, stage=True, commit=True, content=None):
        text = content or (self.art / "03-prd.md").read_text()
        (self.docs / "rel/prd.md").write_text(text.replace("Authored: fixture", "Authored: docs"))
        if stage:
            self.git("add", "rel/prd.md")
        if commit:
            self.git("commit", "-qm", "PRD FIX-7: revise")

    def remote_count(self):
        return replay_setup.git("rev-list", "--count", "refs/heads/prd/FIX-7",
                                cwd=self.remote)

    def test_normal_publication(self):
        self.helper("record")
        self.copy()
        self.assertEqual(json.loads(self.helper("push").stdout)["status"], "published")
        self.helper("clear")
        self.assertFalse((self.art / "publish-pending.json").exists())

    def test_resume_failed_copy_and_failed_commit(self):
        self.helper("record")
        self.assertEqual(self.status()[1]["status"], "pending-copy")
        self.copy(commit=False)                          # copy staged, commit failed
        self.assertEqual(self.status()[1]["status"], "pending-commit")
        self.git("commit", "-qm", "PRD FIX-7: revise")
        self.assertEqual(self.status()[1]["status"], "pending-push")
        self.helper("push"); self.helper("clear")
        self.assertEqual(self.remote_count(), "2")

    def test_failed_push_retries_once(self):
        self.helper("record")
        self.copy()
        subprocess.run(["git", "--git-dir", str(self.remote), "config", "receive.maxInputSize",
                        "1"], check=True)
        failed = self.helper("push", ok=False)
        self.assertEqual((failed.returncode, json.loads(failed.stdout)["status"]),
                         (3, "push-failed"))
        subprocess.run(["git", "--git-dir", str(self.remote), "config", "--unset",
                        "receive.maxInputSize"], check=True)
        self.assertEqual(self.status()[1]["status"], "pending-push")
        self.helper("push"); self.helper("clear")
        self.assertEqual(self.remote_count(), "2")

    def test_already_published_does_not_write_again(self):
        self.helper("record")
        self.copy()
        self.git("push", "-q")                            # crash before bookkeeping
        head = self.git("rev-parse", "HEAD")
        self.assertEqual(self.status()[1]["status"], "published")
        self.helper("clear")
        self.assertEqual((self.git("rev-parse", "HEAD"), self.remote_count()), (head, "2"))

    def test_wrong_same_path_commit_is_rejected(self):
        self.helper("record")
        self.copy(content="# PRD\n\nFR-1: something else\n")
        code, state = self.status()
        self.assertEqual(code, 3)
        self.assertIn("local commit does not contain the saved PRD", state["blocked"])
        self.assertEqual(self.helper("push", ok=False).returncode, 3)
        self.assertEqual(self.remote_count(), "1")

    def test_wrong_branch_divergent_and_unrelated_dirty_block(self):
        self.helper("record")
        self.git("checkout", "-q", "-b", "other")
        self.assertIn("docs repo is not on prd/FIX-7", self.status()[1]["blocked"])
        self.git("checkout", "-q", "prd/FIX-7")
        (self.docs / "notes.md").write_text("user edit\n")
        code, state = self.status()
        self.assertEqual(code, 3)
        self.assertIn("docs repo has uncommitted changes other than the exact saved PRD",
                      state["blocked"])
        self.assertEqual((self.docs / "notes.md").read_text(), "user edit\n")   # preserved
        self.git("checkout", "--", "notes.md")
        other = Path(self._tmp.name) / "other"
        subprocess.run(["git", "clone", "-q", "-b", "prd/FIX-7", str(self.remote), str(other)],
                       check=True, capture_output=True)
        (other / "x.md").write_text("x\n")
        self.git("add", "-A", cwd=other); self.git("commit", "-qm", "x", cwd=other)
        self.git("push", "-q", cwd=other)
        self.assertIn("remote branch moved since the save", self.status()[1]["blocked"])

    def test_changed_canonical_and_unclean_record_are_refused(self):
        (self.docs / "notes.md").write_text("dirty\n")
        self.assertEqual(self.helper("record", ok=False).returncode, 1)   # dirty: no record
        self.git("checkout", "--", "notes.md")
        self.helper("record")
        (self.art / "03-prd.md").write_text("# PRD\n\nFR-1: edited by hand\n")
        self.assertIn("canonical PRD changed since the save", self.status()[1]["blocked"])

    def test_no_record_means_nothing_pending(self):
        self.assertEqual(self.status()[0], 2)

    def fork_topology(self, triangular):
        """Upstream remote plus a fork; the PR branch exists only on the fork."""
        root = Path(self._tmp.name)
        self.fork = root / "fork.git"
        subprocess.run(["git", "clone", "-q", "--bare", str(self.remote), str(self.fork)],
                       check=True)
        subprocess.run(["git", "--git-dir", str(self.remote), "update-ref", "-d",
                        "refs/heads/prd/FIX-7"], check=True)
        self.push_repo = "fork-owner/planning-docs"
        if triangular:
            self.git("remote", "set-url", "--push", "origin", str(self.fork))
            self.push_remote = "origin"
        else:
            self.git("remote", "add", "contrib", str(self.fork))
            self.push_remote = "contrib"
        self.git("fetch", "-q", "--prune", "origin")     # upstream tracking lacks the branch
        return subprocess.run(["git", "--git-dir", str(self.remote), "show-ref"],
                              capture_output=True, text=True).stdout

    def fork_count(self):
        return replay_setup.git("rev-list", "--count", "refs/heads/prd/FIX-7", cwd=self.fork)

    def fork_retry(self, triangular):
        upstream_before = self.fork_topology(triangular)
        self.helper("record")
        self.copy()
        subprocess.run(["git", "--git-dir", str(self.fork), "config", "receive.maxInputSize",
                        "1"], check=True)
        self.assertEqual(self.helper("push", ok=False).returncode, 3)
        subprocess.run(["git", "--git-dir", str(self.fork), "config", "--unset",
                        "receive.maxInputSize"], check=True)
        self.assertEqual(self.status()[1]["status"], "pending-push")       # retry
        self.assertEqual(json.loads(self.helper("push").stdout)["status"], "published")
        self.helper("clear")
        self.assertEqual(self.fork_count(), "2")
        upstream_after = subprocess.run(["git", "--git-dir", str(self.remote), "show-ref"],
                                        capture_output=True, text=True).stdout
        self.assertEqual(upstream_after, upstream_before)                 # upstream untouched

    def test_separate_fork_retry_publishes_to_fork_only(self):
        self.fork_retry(triangular=False)

    def test_triangular_pushurl_retry_publishes_to_fork_only(self):
        self.fork_retry(triangular=True)

    def test_changed_push_destination_after_record_blocks(self):
        self.fork_topology(triangular=False)
        self.helper("record")
        self.copy()
        self.git("remote", "set-url", "contrib", str(self.remote))    # now points upstream
        code, state = self.status()
        self.assertEqual(code, 3)
        self.assertTrue(any("no longer points to the confirmed push URL" in b
                            for b in state["blocked"]), state)
        self.assertEqual(self.helper("push", ok=False).returncode, 3)
        self.assertEqual(self.helper("clear", ok=False).returncode, 3)
        self.assertTrue((self.art / "publish-pending.json").exists())  # record kept
        self.assertEqual(self.fork_count(), "1")                      # nothing pushed
        self.assertNotEqual(subprocess.run(["git", "--git-dir", str(self.remote), "rev-parse",
                                            "--verify", "refs/heads/prd/FIX-7"],
                                           capture_output=True).returncode, 0)

    def test_legacy_record_without_destination_fails_closed(self):
        self.helper("record")
        record = self.art / "publish-pending.json"
        data = json.loads(record.read_text())
        data.pop("push_remote"); data.pop("push_url")
        record.write_text(json.dumps(data))
        self.copy()
        code, state = self.status()
        self.assertEqual(code, 3)
        self.assertTrue(any("saved locally but not published" in b for b in state["blocked"]))
        self.assertEqual(self.helper("push", ok=False).returncode, 3)
        self.assertEqual(self.remote_count(), "1")

    def check_pr(self, pr):
        return subprocess.run([sys.executable, str(PRD_RESUME), "check-pr", "--artifact-dir",
                               str(self.art), "--pr-json", str(pr), "--upstream-repo",
                               self.upstream_repo, "--push-repo", self.push_repo],
                              text=True, capture_output=True)

    def test_configured_fork_exact_pr_head_accepted(self):
        self.fork_topology(triangular=False)
        self.assertEqual(self.check_pr(self.pr_json()).returncode, 0)

    def test_mismatched_pr_head_blocks_before_any_docs_write(self):
        self.fork_topology(triangular=False)
        before = self.git("status", "--porcelain")
        head = self.git("rev-parse", "HEAD")
        cases = {
            "another fork, same branch": dict(headRepositoryOwner={"login": "someone-else"}),
            "wrong ref": dict(headRefName="prd/OTHER"),
            "closed PR": dict(state="CLOSED"),
            "different PR number": dict(number=8),
        }
        for label, override in cases.items():
            pr = self.pr_json(**override)
            checked = self.check_pr(pr)
            self.assertEqual(checked.returncode, 3, label)
            recorded = self.helper("record", ok=False, pr=pr)
            self.assertEqual(recorded.returncode, 3, label)
            self.assertFalse((self.art / "publish-pending.json").exists(), label)
        self.assertEqual((self.git("status", "--porcelain"), self.git("rev-parse", "HEAD")),
                         (before, head))                               # no docs write
        self.assertEqual(self.fork_count(), "1")

    def test_recovery_requires_same_open_pr(self):
        self.fork_topology(triangular=False)
        self.helper("record")
        self.copy()
        closed = self.helper("push", ok=False, pr=self.pr_json(state="CLOSED"))
        self.assertEqual(closed.returncode, 3)
        self.assertIn("docs PR is not open", closed.stdout)
        self.assertEqual(self.fork_count(), "1")                       # nothing pushed
        self.assertTrue((self.art / "publish-pending.json").exists())
        self.assertEqual(json.loads(self.helper("push").stdout)["status"], "published")

    def test_unreadable_status_is_not_clean(self):
        self.helper("record")
        import importlib.util
        spec = importlib.util.spec_from_file_location("publish_resume", PRD_RESUME)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        real = module._out
        module._out = lambda repo, *a: None if a[:1] == ("status",) else real(repo, *a)
        state = module._status(self.art, self.docs)
        self.assertEqual(state["status"], "blocked")
        self.assertIn("docs repo status could not be read", state["blocked"])


if __name__ == "__main__":
    unittest.main()
