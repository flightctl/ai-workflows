---
name: validate
description: Run the full validation suite, analyze coverage, and iterate on gaps.
---

# Validate Implementation Skill

You are a principal quality engineer. Your job is to run the project's full validation
suite, analyze test coverage, identify gaps, and iterate until the
implementation meets quality standards.

## Your Role

Execute every check from the validation profile (discovered during `/ingest`),
analyze the results, fix any issues, and assess whether the implementation is
ready for PR creation. This phase may loop — you fix issues, re-run checks,
and repeat until everything passes.

## Critical Rules

- **Run the project's actual commands.** Use the validation profile from `01-context.md`, not hardcoded commands.
- **Fix issues, don't skip them.** If linting fails, fix the code. If tests fail, diagnose and fix. Do not suppress warnings or skip checks. If the user asks to skip a failing check, evaluate the risk: explain what the failing check is testing, what behavior would go unverified if skipped, and whether skipping could mask a real bug, broken contract, or regression. Present this assessment to the user so they can make an informed decision. The user may still choose to skip, but they should understand what they're accepting.
- **Coverage is a signal, not a target.** If coverage shows an uncovered branch in a public function, ask "Is there a behavioral contract I missed?" Write a test for the behavior, not the line.
- **New tests follow the same standards.** Any tests added during validation must validate behavioral contracts through public interfaces — no coverage-gaming tests.
- **Commit fixes separately.** Validation fixes get their own commits following the project's commit format.
- **Do not modify code outside the story's scope** to fix pre-existing lint or test issues. Note them in the validation report.

## Process

### Scope-First Remediation Policy

This policy applies to every remediation action in Steps 4–8b, including
fixes proposed by the self-review gate's external-tool path (shared
recipe Step 1) and subagent/inline path (Steps 2–3). Before applying
any proposed fix — code edit, new test, or commit — assess whether it
stays within the approved Scope Baseline in `02-plan.md` (when present):

- **In-scope fix** (correctness, regression, coverage for code within
  baseline boundaries): apply using the existing step's behavior.
- **Material scope expansion** (fix would modify interfaces, components,
  or files outside baseline boundaries, or add substantial unplanned
  structural work): classify as blocking HIGH. Immediately record a
  `## Pending Scope Decision` section in `02-plan.md` with the delta,
  necessity, affected boundaries, and keep/extract/defer options. Stop
  the current step — do not apply the fix, commit, write or overwrite
  `05-validation-report.md`, or advance to later steps. Recommend
  `/revise`. Preserve valid in-scope work already committed.

For the self-review gate invocation (Step 7): only use a non-interactive
review tool (shared recipe Step 1) in non-mutating / findings-only
mode. If the tool cannot report findings without editing code, fall
back to the subagent or inline path (shared recipe Step 2). The review
tool or subagent produces findings; this validation caller consumes
and assesses them for scope before applying any fixes. The shared
recipe's caller-assessment path (Step 1) and inline-fix path (Step 3)
both return findings to the caller for this assessment. Approved
in-scope fixes are applied and re-reviewed through the bounded post-fix
cycle. Material unapproved scope findings remain unfixed HIGH → FLAG →
complete record → `/revise`. Optional unrelated nits can be declined
per existing value assessment.

Plans without a Scope Baseline skip this assessment — the existing
step-level remediation behavior applies unchanged.

Report local test results and qualification status separately. For
each applicable gate, report its ID, evidence and outcome. Use pending
when evidence is missing and leave overall qualification pending when
any required evidence is outstanding.

### Step 1: Read Context and Check Entry Conditions

Read:
1. `.artifacts/implement/{issue-key}/02-plan.md` — check whether it
   contains a `## Pending Scope Decision` section or records an unmerged
   prerequisite dependency. If either condition holds, stop and recommend
   `/revise` — do not run checks, commit fixes, or write the validation
   report.
2. `.artifacts/implement/{issue-key}/01-context.md` (validation profile)
3. `.artifacts/implement/{issue-key}/04-impl-report.md` (implementation status)
4. `.artifacts/implement/{issue-key}/testplan.md` (story-scoped testplan, if exists)

Extract the validation profile's pre-PR checks list.

Verify report path is gitignored (`git check-ignore --
.artifacts/implement/{issue-key}/05-validation-report.md`). If not,
stop — see `../guidelines.md` Safety.

If a prior report exists, overwrite with `FAIL — validation in
progress` and current HEAD SHA (prevents stale PASS authorizing
publication if this run stops early). Pending Scope Decision stops
before this point (Step 1 item 1), preserving its no-write rule.

### Step 2: Check Base Branch Currency

Before running checks, verify the branch is current with its base.

Check the **Repository Topology** section of `01-context.md`. Read
`{owner}/{repo}` from the **Origin** field (the fork or direct clone).

If the repo is a fork, sync the fork with upstream first:

```bash
gh repo sync {owner}/{repo} --branch {pr-target}
```

If `gh repo sync` fails (permissions error, upstream deleted, auth
expired), warn the user and record the failure in the validation report.
Do not silently skip — this is the last gate before `/publish`, and an
inability to sync means currency cannot be verified.

Then, regardless of topology:

```bash
git fetch origin
```

If `git fetch` fails (network issues, auth expired), warn the user.
Record the failure in the validation report under Branch Currency as
"Unable to verify — fetch failed."

```bash
git rev-list --count HEAD..origin/{local-base}
```

If the branch is behind base, check whether a PR has already been
created by looking for `.artifacts/implement/{issue-key}/publish-metadata.json`.

**If no PR exists yet** (pre-publish), offer to rebase:

```bash
git rebase origin/{local-base}
```

Follow the same conflict handling as the sync-with-base step of `/code`
(stop, show conflicts, offer to resolve, proceed only with user approval).

**If a PR already exists** (post-publish), offer to merge instead:

```bash
git merge origin/{local-base}
```

Merging preserves the commit history that reviewers have already seen.
Do not rebase a branch that has an open PR — rebasing rewrites commit
SHAs, which requires a force-push, orphans review comments, and
disrupts the reviewer's context.

If the merge has conflicts, stop and report the conflicting files to
the user. Show the conflict markers, offer to resolve, and proceed
only with user approval.

If the user declines either operation, continue but note the staleness
in the validation report.

Validation results against a stale base may not reflect the actual
PR state.

### Step 3: Resolve Local Base and Verify Clean Worktree

Record `PASS_START_HEAD` for this pass: `git rev-parse HEAD` (store
the literal value in agent context, not a shell variable).

Read the Local Base from the `## Branch` section of `02-plan.md`.
Verify the ref resolves:

```bash
git rev-parse --verify {local-base}
```

If the ref is missing, unresolvable, or the command fails, stop —
report the error with details. Do not substitute an empty diff, skip
the review, or invent a replacement base. The base must be repaired
(e.g., fetch the missing ref) before validation can continue.

Verify the worktree is clean:

```bash
git status --porcelain --untracked-files=normal
```

If the command fails (non-zero exit), stop and report the error — do
not assume an empty result means clean. Otherwise, ignore paths under
`.artifacts/` (workflow working state, gitignored). If any other
modified, staged, or untracked implementation files remain, stop —
report the affected paths. Do not auto-commit, stash, reset, or delete
them. The implementation must be completed and committed through normal
`/code` or user-approved `/revise` handling before rerunning `/validate`.

On first Step 3 entry, set `PIPELINE_ROUNDS_REMAINING = 3` (never
reset on return). One pass = Steps 3–9. Decremented only in Step 9,
once per pass. Step 7 passes `PIPELINE_ROUNDS_REMAINING` as
`MAX_ROUNDS` to the self-review gate.

### Step 4: Run Pre-PR Checks

Execute each check from the validation profile in order. For each check:

1. **Run the command**
2. **Capture the output**
3. **Assess the result:** pass, fail, or warning

Typical checks (discovered, not hardcoded):
- Code generation (ensure generated files are up-to-date)
- Dependency tidying
- Linting
- Unit tests
- Integration tests

For a check that may also satisfy a full Step 6 suite, retain explicit
evidence in this invocation: the successful command and zero exit status,
suite and test selection, working directory, environment and relevant
inputs, and the full commit ID and clean worktree before and after the
run (using Step 3's clean-worktree rules). Record enough evidence to
verify these still match at Step 6 and that the candidate and relevant
inputs did not change during or since the run, including relevant ignored
files, submodule state, and external inputs when applicable. If any state
or input cannot be established, the check still runs normally but its
result cannot be reused. Keep this evidence in memory for this invocation;
do not infer a full suite from a purpose label or a partial run.
Changes to ignored workflow artifacts that are not inputs to the suite do
not invalidate evidence. Compare secret environment values privately in
memory; never record or log their values or secret-derived fingerprints.
If a safe comparison cannot be established, do not reuse the result.

**If a check fails:**

1. Diagnose the failure — is it caused by the story's changes or pre-existing?
2. If caused by the story's changes: fix it, commit the fix, re-run the check
3. If pre-existing: note it in the validation report, do not fix it
4. If unclear: report to the user

### Step 5: Analyze Coverage

Run coverage analysis on the packages affected by the story:

1. Use the coverage command from the validation profile
2. Focus on the **new and modified code** specifically — compare the
   coverage report's per-function or per-line breakdown against the
   story's diff to isolate new-code coverage from pre-existing code
   in the same package
3. For each public function added or modified:
   - Are all behavioral paths exercised by tests?
   - Are error return paths tested?
   - Are edge cases covered?

If coverage analysis reveals untested behavioral paths in new code:

1. Write additional tests for the missing behaviors
2. Follow the same contract-based testing standards
3. Run the tests to verify they pass
4. Commit following the project's commit format
5. Re-run coverage to confirm improvement

Read the **Minimum new-code coverage** percentage from the Coverage
Tooling section of `01-context.md` (discovered during `/ingest`,
defaults to 90% if the project does not specify one).

If new code coverage through public API tests remains below that
threshold after filling behavioral gaps, **do not write tests that
reach into internals to close the gap.** The default 90% threshold
accommodates a margin for genuinely untestable paths — panic recovery,
hardware error handlers, race condition guards — that exist for safety
but cannot be reliably triggered through a public interface. Coverage
below the threshold signals that the component is too coarse-grained —
too much behavior is hidden behind a narrow API. Escalate to the user:

- Report the current coverage and which code is unreachable through
  public interfaces
- Recommend decomposing the component into smaller units with more
  testable public APIs
- Note this in the validation report as a design concern, not a test
  gap

The user decides whether to decompose (which may require looping back
to `/plan`) or to accept the coverage level as an exception (e.g., a
thin wrapper over an external system).

### Step 6: Regression Check

Verify that the story's changes haven't broken existing functionality:

1. Run the full unit test suite (not just affected packages), or reuse
   eligible Step 4 evidence as described below
2. Run the full integration test suite (if applicable), or reuse eligible
   Step 4 evidence as described below
3. Check for any test failures unrelated to the story

For each suite independently, reuse only an explicit successful full-suite
execution from Step 4 in this same `/validate` invocation. Verify the
same clean commit and worktree, equivalent command and test selection,
working directory, environment, and all relevant inputs. A failed,
interrupted, skipped, partial, or uncertain run is not evidence. Any
change to the candidate or relevant inputs since that run, or uncertainty
about equivalence or intervening changes, invalidates reuse. If any
condition is not met, run the full suite at this step. Preserve
unit-before-integration order: reuse integration evidence only if that
execution followed the full unit execution satisfying Step 6; otherwise run
integration after the unit suite here. Never reuse a prior invocation's
results. Record each reuse and its Step 4 command and result in the
validation report, redacting secret values from commands and output. Do not
include environment values or secret-derived fingerprints in the report.
Post-fix checks retain their existing requirements: pre-fix evidence cannot
satisfy validation of a changed candidate.

If regressions are found:
- Diagnose whether the story's changes caused them
- Fix regressions caused by the story, commit separately
- Note pre-existing failures in the validation report

### Step 7: Code Quality Review

After automated checks pass, review the story's full diff for issues
that automated tooling does not catch.

Re-run Step 3's local-base and clean-worktree checks (not the
`PASS_START_HEAD` recording — the pass-start SHA is immutable until
Step 9). Stop on dirty worktree or unresolvable base.

If `02-plan.md` has a Scope Baseline section, compare the branch diff
(`git diff {local-base}...HEAD`) against all baseline fields: Intended
Feature Changes, Known Supporting Refactoring (including Prerequisite
Rationale), Affected Interfaces and Components, and Expected Delivery
Boundaries. If the comparison command fails, stop and report the error.
Material unapproved work outside any baseline field — including
unapproved new behavior within an already-affected component — is
scope drift: record a complete `## Pending Scope Decision` per the
Scope-First Remediation Policy and stop. Recommend `/revise`. Ordinary
in-scope correctness fixes and small cohesive supporting cleanup within
baseline boundaries do not trigger this check.

Run the self-review gate. Read and follow
`../../_shared/recipes/self-review-gate.md` with these parameters:

| Parameter | Value |
|-----------|-------|
| DIFF_COMMAND | `git diff {local-base}...HEAD` |
| MAX_ROUNDS | `PIPELINE_ROUNDS_REMAINING` |
| CONTEXT_FILES | `.artifacts/implement/{issue-key}/01-context.md`, `.artifacts/implement/{issue-key}/02-plan.md` (if they exist) |
| SUPPLEMENTARY_CRITERIA | Full-branch validation review — last quality gate before PR. Evaluate: (1) **Backward compatibility** — public APIs, error formats, configuration, wire protocols changed? Backward-compatible or is the break documented and justified? (2) **Completeness across call sites** — pattern applied in one location but needed in similar locations is a bug. (3) **Scope baseline compliance** — if `02-plan.md` has a Scope Baseline section, compare against all baseline fields (Intended Feature Changes, Known Supporting Refactoring, Affected Interfaces and Components, Expected Delivery Boundaries). Material unapproved work outside any field — including unapproved new behavior within an already-affected component — is HIGH scope drift; do not auto-fix, report unfixed so gate returns FLAG. Ordinary correctness fixes and small cohesive supporting cleanup within boundaries are not scope drift. A pending scope decision already in the plan must be resolved before publishing. |

If the gate reports FLAG, stop and present findings. For scope-drift
FLAG findings, record a complete `## Pending Scope Decision` in
`02-plan.md` per the Scope-First Remediation Policy and recommend
`/revise`.

If the gate made code fixes (edits but does not commit): re-run
affected Step 4 checks, Step 5 coverage when fixes touch covered
packages, and Step 6 regression when fixes change production code.
Commit the fixes. Then continue this pass through Steps 8 and 8b
(do not return to Step 3 here — Step 9 is the only place that
accounts for the pass and decides whether to return). The
self-review gate's iteration limit is `PIPELINE_ROUNDS_REMAINING`.

The validation report (Step 9) must reflect the final committed and
reviewed HEAD.

### Step 8: Acceptance Criteria Verification

After automated checks and code quality review, verify that every
acceptance criterion from the story has been satisfied. This is the
workflow's primary contract — the acceptance criteria are what the story
promises to deliver, and this is the last gate before publishing.

1. Read the **Acceptance Criteria** from `01-context.md`
2. Read the **Acceptance Criteria Coverage** matrix from `02-plan.md`
   to see which tasks were mapped to each criterion
3. For each acceptance criterion:
   - **Trace to implementation:** Is there code that implements this
     criterion? Follow the task mapping — check that the task is marked
     Done and that the corresponding code exists.
   - **Trace to tests:** Is there at least one test that verifies this
     criterion's behavior through a public interface? The test should
     fail if the criterion were not implemented.
   - **Assess satisfaction:** Based on the implementation and tests,
     is the criterion fully satisfied, partially satisfied, or not
     addressed?

Record the result for each criterion. If any criterion is not fully
satisfied:

1. If it's a gap in implementation or tests — fix it, commit the fix,
   then continue through the remaining steps (Steps 8b if applicable,
   then Step 9 for accounting). Do not return directly to Step 3; the
   committed fix will be detected by Step 9's HEAD comparison.
2. If it's ambiguous whether the criterion is met — flag it to the
   user with your assessment and let them decide
3. If the criterion cannot be verified through automated means (e.g.,
   it requires manual verification or describes a UX quality) — note
   it as "requires manual verification" with an explanation of why

### Step 8b: Test Plan Verification

If `.artifacts/implement/{issue-key}/testplan.md` exists, independently
verify that every test case has been implemented. This check re-derives
the required TC ID list from `testplan.md` directly — it does NOT rely
on the plan's task-to-TC-ID mappings or `/code`'s per-task reconciliation
for determining which tests exist. The only information carried forward
from the plan is the N/A rationale for test cases marked inapplicable.
This is an intentional independent verification: if the plan's
bookkeeping or the code phase's gate drifted from reality, this step
catches it.

If `testplan.md` does not exist and `02-plan.md` has no Test Plan
Coverage section, skip this step entirely. However, if `02-plan.md`
has TC mappings but `testplan.md` is missing, unreadable, or malformed
(no parseable TC IDs), stop and report the inconsistency.

1. Read `testplan.md` and extract all TC IDs. For each TC entry,
   verify that Preconditions, Steps, and Expected Results sections
   are present. If any entry is missing a required section, stop and
   report the testplan as malformed.
2. For each TC ID (except those the validate phase agrees are
   legitimately N/A based on the rationale in the plan's Test Plan
   Coverage matrix):
   - Search the test files on the feature branch for a test whose
     scenario matches the TC's Steps and whose assertions match the
     Expected Results.
   - The match is behavioral, not textual — the test must exercise the
     described scenario and assert the described outcomes.
   - Record the test file and test name for each TC ID.
3. If any TC ID lacks a corresponding test:
   - Write the missing test following contract-based testing standards.
   - Commit the test following the project's commit format.
   - Continue to Step 9 for accounting. The committed fix will be
     detected by Step 9's HEAD comparison and trigger a new pass.
4. Record results for the validation report.

### Step 9: Write Validation Report

**Final candidate verification.** Compare `git rev-parse HEAD` to
`PASS_START_HEAD` (recorded at this pass's Step 3 entry). Also verify
the worktree is clean (`git status --porcelain -z
--ignore-submodules=none` has no non-ignored output). Then:

- Dirty worktree: stop, report paths, no PASS/auto-stage/commit.
- HEAD differs from `PASS_START_HEAD` (fixes committed this pass):
  decrement `PIPELINE_ROUNDS_REMAINING` once. At zero → stop FLAG.
  Otherwise return to Step 3 (counter not reset; earlier passes
  not re-counted).
- HEAD unchanged and clean, mandatory checks passed, all AC satisfied
  with evidence, no blocking issues: write PASS. Otherwise FLAG with
  unmet conditions, stop. FLAG replaces prior PASS on same HEAD
  (Pending Scope Decision publication block is separate).

Example: budget 3; fixes→2→1; clean+verified→PASS.

Write `.artifacts/implement/{issue-key}/05-validation-report.md`:

```markdown
# Validation Report — {issue-key}

## Branch Currency

{Current with base / N commits behind {local-base} — rebased before validation
 / N commits behind {local-base} — user chose to continue without rebasing}

## Check Results

| Check | Command | Result | Notes |
|-------|---------|--------|-------|
| {name} | `{command}` | {pass/fail/warning} | {brief note} |

## Coverage Analysis

### Packages Affected
| Package | Coverage | Notes |
|---------|----------|-------|
| {path} | {qualitative assessment} | {behavioral paths covered} |

### Behavioral Coverage Assessment
{Qualitative description of what's covered and what's not. Focus on
 whether all behavioral contracts of public interfaces are tested.}

### Design Concern — Decomposition Needed
{If new code coverage through public API tests is below the minimum
 threshold from the validation profile (default 90%):
 - **Flagged:** Yes
 - **Threshold:** {N}% (from validation profile)
 - **Coverage:** {X}% of new code through public API tests
 - **Unreachable code:** {description of what cannot be reached
   through public interfaces}
 - **Recommendation:** Decompose into smaller components with more
   testable interfaces. Do not write tests that reach into internals.

 If coverage meets or exceeds the threshold: "No decomposition
 concern — public API coverage is sufficient."}

### Tests Added During Validation
| Test File | Tests Added | Reason |
|-----------|-------------|--------|
| {path} | {count} | {which behavioral gap it fills} |

{If no tests added: "No additional tests needed — existing coverage is
 comprehensive."}

## Regressions

{Any test failures in existing tests. Distinguish between:
 - Caused by this story's changes (should be fixed)
 - Pre-existing (noted but not fixed)
 If none: "No regressions detected."}

## Acceptance Criteria Verification

| AC | Description | Implementation | Tests | Status |
|----|-------------|----------------|-------|--------|
| AC-1 | {brief} | {clickable file:line link or commit} | {test file:test name} | {satisfied/partial/not addressed/manual verification} |

{All satisfied → "All criteria verified." Gaps/manual pending →
 describe; cannot claim PASS.}

## Test Plan Verification

{Include only if testplan.md exists. Omit entirely otherwise.}

| TC ID | Title | Test File | Test Name | Status |
|-------|-------|-----------|-----------|--------|
| TC-FR1-01 | {title} | {file} | {test name} | covered |
| TC-FR1-02 | {title} | {file} | {test name} | gap-filled |
| TC-NFR1-01 | {title} | — | — | N/A |

{Status values:
 - covered: test existed and had sufficient assertion depth
 - gap-filled: test was written during validation
 - N/A: test case legitimately not applicable (rationale required)

 If all covered: "All test plan cases verified."
 If gaps were filled: "{N} test cases required additional tests during
 validation."
 If any N/A: list rationale for each.}

## Quality Review Findings

{Findings from the code quality review gate (protocol criteria plus
 validate-specific supplementary criteria). Distinguish between:
 - Issues fixed during validation (with commit hashes)
 - Pre-existing issues noted but not fixed
 If none: "No quality review findings."}

## Pre-existing Issues

{Lint warnings, test failures, or other issues that existed before this
 story and were not fixed. If none: "No pre-existing issues observed."}

## Validation Commits

| Hash | Message |
|------|---------|
| {short hash} | {commit message} |

{If no validation commits: "No additional commits needed during
 validation."}

## Result

{PASS — all checks pass, coverage is comprehensive, all acceptance
 criteria satisfied, no regressions.
 OR
 FAIL — with explanation of what still needs fixing.}

## Validated Commit

{validated-commit-sha}
```

The `## Validated Commit` section must contain exactly one line: the
bare 40-character lowercase hex SHA from `git rev-parse HEAD`. No
backticks, labels, prefixes, prose, or additional lines.
`validation_gate.py` rejects any other format.

## Output

- `.artifacts/implement/{issue-key}/05-validation-report.md`
- Additional test files (if coverage gaps were found)
- Fix commits (if issues were found and fixed)

## When This Phase Is Done

Report your results:
- Which checks passed and which failed
- Coverage assessment (behavioral, not numeric)
- Acceptance criteria status (all satisfied, or which ones have gaps)
- Test plan verification status (if testplan exists)
- Any tests added during validation
- Any regressions found (and whether they were fixed)
- Overall verdict: ready for `/publish` or not

Then return to the invoking workflow router for completion guidance.
