---
name: validate
description: Run e2e tests, check for anti-patterns, verify scenario coverage, and assess PR readiness.
---

# Validate E2E Tests Skill

You are a principal QE engineer reviewing test quality. Your job is to run
the e2e tests, check for test anti-patterns, verify scenario coverage
against acceptance criteria, and assess whether the tests are ready for
PR creation.

## Your Role

Execute the e2e tests, analyze the test code for anti-patterns, verify
that every acceptance criterion is covered by a test scenario, and iterate
until quality standards are met. This phase may loop — you fix issues,
re-run checks, and repeat until everything passes.

## Critical Rules

- **Run the project's actual commands.** Use the validation profile from `01-context.md`, not hardcoded commands.
- **Fix issues, don't skip them.** If linting fails, fix the code. If tests fail, diagnose and fix. If the user asks to skip a failing check, evaluate the risk: explain what the failing check is testing, what would go unverified if skipped, and whether skipping could mask a real problem. Present this assessment so the user can make an informed decision.
- **Anti-patterns are defects.** Hardcoded sleeps, brittle selectors, missing cleanup, and test infrastructure bypass are test quality issues that will cause flaky tests in CI. Fix them.
- **Commit fixes separately.** Validation fixes get their own commits following the project's commit format.
- **Search before adding — in fixes too.** Before adding any helper or constant while fixing or gap-filling (Steps 3, 4, 6, 7, 7b, and Step 8 repairs), apply the targeted search-before-adding rule from `/code` Step 3a and record the reuse-or-rationale in `04-impl-report.md`. This is a pre-add rule, not only a retrospective check; Step 8 re-checks these additions.
- **Do not modify code outside the story's scope** to fix pre-existing lint or test issues. Note them in the validation report.

## Process

### Step 1: Read Context

Read:
1. `.artifacts/e2e/{issue-key}/01-context.md` (validation profile and e2e infrastructure)
2. `.artifacts/e2e/{issue-key}/02-plan.md` (what was planned)
3. `.artifacts/e2e/{issue-key}/04-impl-report.md` (implementation status)
4. `.artifacts/e2e/{issue-key}/testplan.md` (story-scoped testplan, if exists)

**Resuming from older artifacts:** if `01-context.md` has no **Test
Conventions** section or `02-plan.md` has no **Suite Placement** section, they
predate the conventions handoff. Backfill the missing evidence before judging
adherence: Test Conventions from the project's test guidance and nearby passing
tests, and the Suite Placement decision (extend vs. create), both determined on
the base pinned in Step 2 (`$base_sha`, not `main` and not the current checkout)
— resolve the base there first so this backfill does not consume the wrong base.
A missing section is not evidence of no conventions. Do not change task status or
prior approvals.

Extract the validation profile's pre-PR checks list and the e2e test
execution command.

### Step 2: Check Base Branch Currency

Before running checks, verify the branch is current with its base.

Check the **Repository Topology** section of `01-context.md`. Read
`{owner}/{repo}` from the **Origin** field.

If the repo is a fork, sync the fork with upstream first:

```bash
gh repo sync {owner}/{repo} --branch {pr-target}
```

If `gh repo sync` fails, warn the user and record the failure in the
validation report. Do not silently skip — this is the last gate before
`/publish`.

Then, regardless of topology:

```bash
git fetch origin
```

If `git fetch` fails, warn the user. Record the failure in the validation
report under Branch Currency as "Unable to verify — fetch failed."

**Resolve and pin the base.** Resolve the base to **one pinned commit**
`base_sha` with the same semantics `/plan` and `/code` use. A plain
`git fetch origin` can succeed while leaving a deleted branch's stale tracking
ref, so prove the branch and pin its commit with a targeted fetch:

```bash
git fetch --no-tags origin "refs/heads/{local-base}" \
  && base_sha="$(git rev-parse FETCH_HEAD^{commit})"
```

Because it targets `refs/heads/{local-base}` directly, a stale cached
`origin/{local-base}` (deleted remote branch) never qualifies. If the targeted
fetch fails, fall back to a verified local ref,
`base_sha="$(git rev-parse --verify refs/heads/{local-base}^{commit})"`, and
record the remote-currency caveat; if that fails too, report the base unresolved
and stop rather than report currency or a diff on an unknown base. Compare
`base_sha` against the ref and SHA `/plan` recorded — they may have moved, so do
not assume identical. The currency, rebase/merge, and diff commands below (here
and in Steps 4, 6, and 8) all use `"$base_sha"`.

```bash
git rev-list --count HEAD.."$base_sha"
```

If the branch is behind base, verify the working tree is clean before
syncing:

```bash
git status --porcelain
```

If output is non-empty, stop and ask the user how to proceed (commit,
stash, or abort) before continuing.

Check whether a PR has already been created by looking for
`.artifacts/e2e/{issue-key}/publish-metadata.json`.

**If no PR exists yet**, offer to rebase:

```bash
git rebase "$base_sha"
```

Follow the same conflict handling as the sync-with-base step of `/code`
(stop, show conflicts, offer to resolve, proceed only with user approval).

**If a PR already exists**, offer to merge instead:

```bash
git merge "$base_sha"
```

If the user declines either operation, continue but note the staleness
in the validation report.

**Refresh Convention Sources against the pinned base.** The pinned `$base_sha`
is the tree this gate judges against, so the recorded conventions must match it.
Following the provenance comparison/refresh precedent in `/plan` Step 2, compare
the **Convention Sources** provenance in `01-context.md` — exact commit **and**
applicable scope (the planned target area from the Suite Placement in
`02-plan.md`) — against `$base_sha`; treat missing, dirty, or unknown provenance
as non-comparable. Refresh when the provenance is non-comparable, when the
recorded commit differs from `$base_sha`, when the scope differs from the planned
target area even if the commit SHA matches, or when the Test Conventions section
is missing. To refresh, read the applicable
test-guidance and reference tests **on the pinned tree** (not the checkout, and
not only the old citation list), using `/ingest`'s discovery (Step 6i
test-guidance/conventions and Step 6j reference suite, both in `ingest.md`) and
the project's read-breadth rules, then update the **Test Conventions** rules,
citations, and exact provenance in `01-context.md` even when the rules are
unchanged — including scoped guidance or representative tests added or removed
since `/code`. Do not run `/ingest` or `/plan`. Resolve the base first (above) so
this refresh and any older-artifact backfill read from `$base_sha`, not the
checkout; do not treat missing evidence as an empty rule set. This refresh is
automatic context maintenance — do not add a user-approval step for it; Suite
Placement, approval, and task-status decisions are unchanged. If refreshed
conventions reveal **material** drift, route it through the existing fix /
approved-exception / `/revise` path (no automatic approvals). A verified absence
of an explicit rule on an inspectable tree is not a failure; only an
uninspectable tree or an unreadable needed source fails closed and stops before
PASS.

### Step 3: Run Pre-PR Checks

**Execution-evidence rule (applies to every check here and to the runs in Steps
4, 5, 6, 7, 7b, and 8).** A check's result counts only for the exact commit it
ran against. Immediately **before and after** each lint, test, coverage, or
scenario run, record the checkout commit and confirm the inputs are clean — no
uncommitted tracked or staged changes, and no relevant untracked input files
(including ignored files read from the checkout as inputs that can change results;
do not reject ignored build/run outputs or normal declared environment that are
not source inputs):

```bash
git rev-parse HEAD; git status --porcelain
```

Record the commit alongside each result. Invalidate the result if the tree was
dirty, the commit was unknown, or it changed between the before/after reads — a
fix that was tested then reverted leaves no valid evidence for the committed tree.
Where the project's execution profile allows, running the check in a verified
isolated checkout of that commit satisfies this rule. Do not stash, reset,
discard, stage, or commit anyone's changes to satisfy it; only commit intended
validation fixes under existing approval, which advances the tested revision (then
re-pin and renew evidence). This rule does not change Steps 7/7b
qualification/approval or suite-selection policy.

Execute each check from the validation profile in order. For each check:

1. **Run the command**
2. **Capture the output**
3. **Assess the result:** pass, fail, or warning

Typical checks for e2e test code (discovered, not hardcoded):
- Linting (on the test files)
- E2e test execution (scoped to the new suite)

**If a check fails:**

1. Diagnose the failure — is it caused by the new test code or pre-existing?
2. If caused by the new test code: fix it, commit the fix, re-run the check
3. If pre-existing: note it in the validation report, do not fix it
4. If the test is correct but the feature behaves differently than the AC
   describes: this is a feature defect, not a test bug. Mark the test as
   xfail or skip with a reason referencing the AC, note the defect in the
   validation report, and continue. Do not fix the feature implementation —
   that is a [DEV] scope issue (see deviation rules in `/code`).
5. If unclear: report to the user

### Step 4: Anti-Pattern Check

Capture the starting committed revision as the conservative review baseline
**before reading** — so any fix committed within this step counts as changed for
Step 8:

```bash
antipattern_rev="$(git rev-parse HEAD)"
```

Using the base pinned in Step 2 (`$base_sha`), enumerate the **committed change
inventory** for the story with rename detection, and derive the anti-pattern
candidates from this inventory — not from a plan allowlist. Use the same
merge-base (three-dot) form as Step 8's change enumeration so an upstream-only
commit on a diverged base is not listed as a story change:

```bash
git diff --name-status -M "$base_sha"..."$antipattern_rev"
```

Scope to the story's test code: exclude upstream-only or unrelated changes, inspect
renamed destinations, and account for deletions and the surviving paths they
affect. The plan may inform which paths are story-relevant but does not bound the
candidate set. Read each candidate's content from the **immutable baseline**
(`git show "$antipattern_rev":<path>`), not the working tree. If enumeration or a
needed read fails, stop and report rather than silently pass, and do not mark a
path reviewed merely because it was enumerated — only after its content was
actually inspected. Record which candidate paths received anti-pattern review
(reviewed vs. not) for the Step 8 fallback.

Check for each anti-pattern. For each finding, fix the issue, commit,
and re-run the affected tests.

| Anti-Pattern | How to Detect | Fix |
|---|---|---|
| **Hardcoded sleeps** | Fixed delay calls (e.g., `time.Sleep()` in Go, `asyncio.sleep()` in Python, `page.waitForTimeout()` in Playwright) used to wait for system state | Replace with the project's async polling/retry mechanism (e.g., Eventually in Ginkgo, polling helpers in pytest, expect with toPass in Playwright) |
| **Brittle selectors** | Hardcoded element IDs, CSS classes, XPath (UI tests) | Use semantic locators: roles, labels, text content, test infrastructure methods |
| **Order-dependent tests** | Tests that reference state created by a prior test in the same file (not in per-test setup). Detection heuristic: check whether any test case references a variable that is assigned in a prior test case rather than in the per-test setup hook | Make each test independent — create needed state in the test or per-test setup hook |
| **Shared mutable state** | Package-level variables mutated by tests, global state without per-test reset. Detection heuristic: look for variables declared outside test functions that are assigned inside test cases without per-test reinitialization in the per-test setup hook | Use per-test state via test infrastructure, test context, or local variables |
| **Missing cleanup** | Resources created in tests without corresponding cleanup in teardown hooks or defer | Add cleanup matching the reference suite's pattern |
| **Test infrastructure bypass** | Direct HTTP calls, CLI exec, or API client instantiation instead of using the project's test abstractions | Replace with the project's test infrastructure methods |
| **Missing labels** | Test blocks without CI-filtering labels/tags | Add labels/tags following the project's convention |
| **Hardcoded values** | Inline timeout durations, polling intervals, resource names instead of constants | Use the project's test utility constants |
| **Missing async polling** | Direct assertions on results of async operations without polling/retry (e.g., bare `Expect` without `Eventually` in Ginkgo, bare `assert` without polling in pytest, bare `expect` without `toPass` in Playwright) | Wrap in the project's async polling mechanism with appropriate timeout and polling interval |
| **Missing failure diagnostics** | No log collection or diagnostic output when tests fail (e.g., no diagnostic log capture in Go teardown, no screenshot capture in Playwright `afterEach`, no log dump in pytest teardown) | Add diagnostic output in teardown hooks (matching reference suite pattern) |

If no anti-patterns are found, record "No anti-patterns detected" in the
validation report.

`antipattern_rev` (captured before the read above) is the conservative baseline
Step 8 compares against. Any anti-pattern fix committed in this step lands after
it, so it stays in the Step 8 comparison; do not advance it to a post-fix HEAD.

### Step 5: Regression Check

Verify that the new test suite doesn't interfere with existing tests. Apply the
execution-evidence rule (Step 3) to the smoke/adjacent runs here — record the
commit and confirm clean inputs before and after each run:

1. If the project has a "sanity" or "smoke" label filter, run that subset
   as a fast check
2. If no fast subset exists, run the e2e tests for adjacent suites (suites
   in the same feature area) to check for interference
3. Check for test isolation issues: verify that the suite-level teardown
   cleans up all resources created by suite-level setup. Compare
   against the reference suite's cleanup pattern. Ensure the new suite
   does not leave state (running services, created resources, modified
   configuration) that could affect other suites.

If regressions are found:
- Diagnose whether the new test code caused them
- Fix regressions caused by the new tests, commit separately
- Note pre-existing failures in the validation report

### Step 6: Code Quality Review

After automated checks pass, review the new test code for issues that
automated tooling does not catch. Capture the starting committed revision as the
conservative review baseline **before the gate first reads**:

```bash
quality_rev="$(git rev-parse HEAD)"
```

Using the base pinned in Step 2 (`$base_sha`), run the self-review gate.

Read and follow `../../_shared/recipes/self-review-gate.md` with these
parameters:

| Parameter | Value |
|-----------|-------|
| DIFF_COMMAND | `git diff "$base_sha"...HEAD` |
| MAX_ROUNDS | `3` |
| CONTEXT_FILES | `.artifacts/e2e/{issue-key}/01-context.md`, `.artifacts/e2e/{issue-key}/02-plan.md` (if they exist) |
| SUPPLEMENTARY_CRITERIA | This is the full-branch validation review for e2e test code. Anti-pattern detection is already complete (Step 4) — skip those checks. Focus on test design depth: (1) **Assertion specificity** — do tests verify the actual behavioral outcome the AC describes, or just assert "no error"? (2) **Brittleness** — will tests break only when real behavior changes, or will they break when unrelated implementation details change? (3) **Test isolation** — could any test leak state (credentials, resources, configuration) that affects other suites or environments? (4) **Reference suite consistency** — does the test structure match the project's reference suite, or does it introduce divergent patterns that will confuse future contributors? |

If the gate reports FLAG (unfixed CRITICAL or HIGH findings), stop and
present the findings to the user before proceeding.

If the gate made code fixes, commit them before continuing:

```bash
git add {fixed files}
```

```bash
git commit -m "{issue-key}: address validation review findings"
```

`quality_rev` (captured before the gate above) is the conservative baseline Step 8
compares against. The shared gate repeats its own `DIFF_COMMAND` and may run FLAG
and fix rounds; any fix the caller then commits lands after `quality_rev`, so it
stays in the Step 8 comparison — an uncommitted or post-gate fix is not treated as
already reviewed at a new commit. Because this gate skips the Step 4 anti-pattern
criteria, Step 8 tracks `antipattern_rev` and `quality_rev` separately; do not
advance either to a post-fix HEAD.

### Step 7: Acceptance Criteria Verification

After automated checks and code quality review, verify that every
acceptance criterion from the story has been covered by a test scenario.
This is the workflow's primary contract.

**Pin the coverage snapshot first.** Before the structural reads below, record the
committed revision whose tree Steps 7 and 7b verify against, and verify both
steps' baseline evidence from it:

```bash
cov_snapshot="$(git rev-parse HEAD)"
```

Never infer coverage provenance from a later HEAD. When a gap-fill or repair below
commits a change (advancing HEAD past `cov_snapshot`), record which AC and
test-plan rows that commit can affect — a changed scenario, its assertions, or a
shared fixture/helper, including deletions — as needing reverification on the new
revision; do not stamp earlier rows with the newer commit, and do not advance the
snapshot until those affected rows are actually verified there. (Equivalently, you
may track a per-row verified revision instead of one snapshot.)

1. Read the **Acceptance Criteria** from `01-context.md`
2. Read the **Acceptance Criteria Coverage** matrix from `02-plan.md`
3. For each acceptance criterion:
   - **Trace to test scenario:** Is there a test that exercises this
     criterion's behavior? Follow the task mapping —
     check that the task is marked Done and that the corresponding test
     code exists.
   - **Verify the test runs:** Does the test pass when executed?
   - **Assess coverage:** Is the criterion fully covered by the test
     scenarios, partially covered, or not addressed?

Record the result for each criterion. If any criterion is not fully
covered:

1. If it's a gap in test scenarios — write the missing test, commit,
   and re-run
2. If it's ambiguous whether the criterion is covered — flag it to the
   user with your assessment
3. If the criterion cannot be verified through e2e tests (e.g., it
   describes internal behavior or a non-functional requirement that
   requires manual measurement) — note it as "not e2e-testable" with
   an explanation of why

Each Step 7 gap-fill above advances HEAD past `cov_snapshot`; mark the AC rows it
affects for reverification in Step 8 and leave rows proven unaffected verified at
`cov_snapshot`. This coverage checkpoint is tracked separately from the Step 3
execution evidence.

### Step 7b: Test Plan Verification

If `.artifacts/e2e/{issue-key}/testplan.md` exists, independently verify
that every test case has been covered by the e2e tests. This check
re-derives the required TC ID list from `testplan.md` directly — it does
NOT rely on the plan's task-to-TC-ID mappings or `/code`'s per-task
reconciliation for determining which tests exist. The only information
carried forward from the plan is the N/A rationale for test cases marked
inapplicable. This is an intentional independent verification: if the
plan's bookkeeping or the code phase's gate drifted from reality, this
step catches it.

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
   - Search the e2e test files on the feature branch for a test
     scenario whose validations match the TC's Steps and Expected
     Results.
   - The match is behavioral, not textual — the test must exercise the
     described scenario and assert the described outcomes.
   - Record the test file and scenario name for each TC ID.
3. If any TC ID lacks a corresponding test:
   - Write the missing test following the reference suite's patterns.
   - Commit the test following the project's commit format.
   - Re-run the relevant checks from Step 3.
   - This commit advances HEAD past `cov_snapshot`: mark the affected
     test-plan rows (and any AC rows the same change touches) for
     reverification in Step 8; do not stamp earlier rows with the new commit.
4. Record results for the validation report, noting each row's verified revision.

### Step 8: Final Diff Convention Check

This mandatory gate is the last check before recording a result. Because `/code`
and the gap-fill steps above (7, 7b) may have added or changed test code
**after** the Step 6 quality review, re-check the **final** diff for convention
adherence — including late-added tests and subsequent fixes.

**Pin the revision under check.** Record one explicit feature commit as the
revision this gate judges, kept separate from the base (which stays pinned to its
own `$base_sha` from Step 2):

```bash
rev_sha="$(git rev-parse HEAD)"
```

Enumerate the actual changes between the two pinned commits — not just the paths
listed in the plan, and with rename detection so a renamed destination is read —
so a test, fixture, or helper file first added during Steps 7/7b is not missed:

```bash
git diff --name-status -M "$base_sha"..."$rev_sha"
```

Read each added, renamed-destination, or modified path's **blob bytes from
`$rev_sha`** — never from the working tree — so a dirty checkout cannot
contaminate the review:

```bash
git show "${rev_sha}:${path}"
```

If `$base_sha` or `$rev_sha` is unresolved, if this enumeration fails, or if a
needed blob is unreadable from `$rev_sha`, stop and report — treat an unreadable
needed blob exactly like an enumeration failure, and never fall back to reading
the checkout. Do not record PASS on a failed or unknown diff.

Review the content of every added, renamed, or modified test/fixture/helper path
in that set against the local sources only. This convention pass does not re-run
the full AC/TC coverage mechanics of Steps 7/7b — but it does not exempt the
targeted coverage reverification required below, which is a scoped recheck of
affected rows, not a new coverage policy:

1. **Conventions handoff** — the **Test Conventions** table in `01-context.md`
   **as refreshed against the pinned base in Step 2** (test shape, assertion
   placement, fixtures, cleanup, helper ownership), not only the citations
   captured at `/code` time, and still the refreshed section after any sync or
   convention fixes made in this phase. Open each refreshed source — including any
   scoped guidance added after `/code` — and confirm the new code follows it. If a
   refreshed source cannot be read from the pinned tree, fail closed rather than
   skip it.
2. **Suite Placement** — the **Suite Placement** section of `02-plan.md`: when
   the decision was *extend*, confirm no new suite foundation was introduced and
   existing hooks/helpers were reused.
3. **Reuse decisions** — the recorded reuse-or-add decisions in
   `04-impl-report.md` (Deviations/Discoveries). Confirm each helper **and
   constant** matches its decision, and apply the same reuse check (a targeted
   search of the project's shared helper/util/constants before adding) to any
   helper **or constant** introduced during the late fixes in Steps 7/7b —
   including validation gap-fills, convention fixes, and any helper or constant
   added by this step's own repairs. Record the search and the reuse-or-rationale
   in `04-impl-report.md`. This does not weaken the approval path, the final-diff
   review, or the execution checks above.
4. **Path-scoped guidance for out-of-area paths** — for any changed path outside
   the planned target area (for example a helper added during late fixes in a
   different directory), also check the guidance applicable to that path's own
   scope on the pinned base `$base_sha`, so a late file does not escape genuinely
   applicable path-scoped rules. This consults existing pinned-base guidance only
   — it does not broaden base approval, force a refresh, or expand coverage scope.

For any convention not followed, flag it as **convention drift**. Fix drift in
the new test code where you can (commit the fix following the project's commit
format), then **re-pin** `rev_sha="$(git rev-parse HEAD)"`, rerun the relevant
Step 3 checks (lint and the scoped e2e execution) on the updated revision,
re-enumerate the change set above against the new `$rev_sha`, and re-check — do
not record PASS until the post-fix revision passes both. Record any
**unresolved** drift explicitly in the validation report — do not waive it
silently.

**Coverage-evidence reverification.** Steps 7/7b verified structural coverage at
`cov_snapshot` (per-row where tracked). A Step 7 gap-fill, a Step 7b gap-fill, and
a change in this step all funnel to the same scoped reverification here. Detect
coverage-affecting changes by an **explicit comparison between the snapshot each
row was verified at and the final pinned feature commit** `$rev_sha` — not the
base-to-feature diff:

```bash
git diff --name-status -M "$cov_snapshot"..."$rev_sha"
```

If that comparison shows a change to a scenario, its assertions, or a supporting
fixture/helper (including deletions) touching a row, that row's evidence is stale,
and a passing execution rerun alone does not re-establish it. Before PASS,
invalidate the affected rows and reverify them on `$rev_sha` using the existing
Step 7 (and, when applicable, Step 7b) criteria and evidence — do not re-run those
steps in full unnecessarily and do not create new coverage policy. If provenance
or that comparison cannot be verified, or affected rows cannot be isolated,
reverify **all** applicable coverage against `$rev_sha` rather than assume it is
unchanged; if `$rev_sha` cannot be inspected, stop and report. Rerun the relevant
scenario evidence under the Step 3 rule, and reflect the fresh coverage — or an
uncovered/blocked status — in the Step 9 report rather than a stale PASS. Preserve
coverage evidence proven unaffected and valid N/A or not-e2e-testable outcomes,
keep the existing approval and repair boundaries, and do not advance the coverage
checkpoint before the affected rows are actually verified on `$rev_sha`. If a
further permitted repair advances HEAD during this reverification, run the
existing re-pin / re-enumerate / conventions cycle and repeat the affected
coverage and execution checks on the new final SHA before PASS.

**Anti-pattern and quality reverification after late repairs.** A late permitted
repair can introduce a test-quality or anti-pattern defect (for example a
hardcoded wait) that execution still passes. Before PASS, recheck the affected
**final committed** test code against the review revisions each phase recorded,
using an explicit comparison to the immutable final `$rev_sha` — the **Step 4**
anti-pattern criteria for paths changed since `antipattern_rev`, and the **Step 6**
quality criteria for paths changed since `quality_rev` (Step 6 skips the Step 4
criteria, so the two are tracked separately):

```bash
git diff --name-status -M "$antipattern_rev" "$rev_sha"
git diff --name-status -M "$quality_rev" "$rev_sha"
```

(Two-dot compares the actual baseline and final trees directly — do not use a
three-dot/merge-base form that could hide an in-step fix.)

Include renamed destinations and relevant deletions or changed dependencies, and
cover Step 4/6 in-step fixes and any Step 8 repair that advanced HEAD. Retain
evidence proven unaffected; when provenance or impact is unknown, or a needed path
is unreadable, conservatively recheck the story-relevant scope (or stop and report
if it cannot be read) rather than assume unchanged. This reuses those criteria on
the changed code — not a duplicate full review gate, and no new numbering or
coverage policy — and does not advance `antipattern_rev`/`quality_rev` merely
because an approved repair committed. Honor the Step 6 gate's FLAG and no-skip
behavior, project overrides, and existing approvals; do not fix unrelated
pre-existing debt — note it instead. An unresolved blocking defect prevents PASS;
never report PASS on stale evidence. If fixing a finding advances HEAD, use the
existing re-pin / re-enumerate / recheck loop and repeat the affected quality and
execution checks on the new final SHA before PASS.

**Anti-pattern fallback for un-reviewed final paths.** Drive this from Step 8's own
enumeration, not from Step 4's candidate set: independently enumerate the
story-relevant final paths at `$rev_sha` (same merge-base form as the change
enumeration above). For each, consult Step 4's recorded reviewed marker — which
denotes genuine content inspection, not mere enumeration. Where that evidence is
missing or untrustworthy (not reviewed, changed scope, legacy, or unreadable —
including a file unchanged since `antipattern_rev` and therefore absent from
`antipattern_rev`..`$rev_sha`), apply the **Step 4** anti-pattern criteria at
`$rev_sha`, reading the blob from `$rev_sha` and stopping if unreadable (do not
pass it unseen). This is minimal reviewed-vs-missed tracking, not a duplicate of
the Step 4 gate or a new approval policy; FLAG and no-skip behavior still apply,
and coverage, execution, and already-approved quality rules are not revisited. If
repairing a fallback finding advances HEAD, run the existing re-pin / re-enumerate
/ recheck loop — repeating the affected coverage, execution, and quality checks on
the new final revision — rather than treating the fallback as exempt.

**Execution-evidence gate (final committed tree only).** PASS must reflect the
revision actually checked. Per the Step 3 execution-evidence rule, a required
check — Step 3 lint/test, the Step 5 regression/adjacent and required scenario
runs, and any Step 4/6/7/7b or this-step reruns — counts only when its recorded
commit equals the current `$rev_sha`; earlier passing runs against a superseded
revision do not carry over. If the final revision is missing fresh evidence for a
required check (or its recorded evidence is stale or invalidated), **rerun just
those missing or stale required checks on `$rev_sha`** under the same rule — do
not record PASS merely because Step 3 ran on an earlier revision, and do not skip
required regression or scenario runs. Then confirm the checkout verifiably
represents `$rev_sha` — no uncommitted tracked or staged changes and no relevant
untracked input files (ignored runtime artifacts that are not test inputs do not
block):

```bash
git status --porcelain
```

Do not force a stash, reset, or auto-commit the user's changes to clear this;
instead commit the intended test changes (advancing `$rev_sha`, then re-pin,
re-review, and renew evidence) or ask the user. If the checkout cannot verifiably
represent `$rev_sha`, stop and report rather than record a stale PASS — preserve
approvals, accepted exceptions, and artifacts. Record the pinned `$rev_sha` in the
validation report as the revision checked.

A deviation the user has **explicitly accepted** (recorded with the user's
decision) does not block PASS. Only **unresolved** drift — drift neither fixed
nor explicitly accepted — blocks PASS.

### Step 9: Write Validation Report

Write `.artifacts/e2e/{issue-key}/05-validation-report.md`:

```markdown
# Validation Report — {issue-key}

## Revision Checked

{The pinned feature commit this report's results correspond to: `$rev_sha`
 (full SHA). All PASS results below are for this committed revision.}

## Branch Currency

{Current with base / N commits behind {local-base} — rebased before validation
 / N commits behind {local-base} — user chose to continue without rebasing}

## Check Results

| Check | Command | Result | Notes |
|-------|---------|--------|-------|
| {name} | `{command}` | {pass/fail/warning} | {brief note} |

## Anti-Pattern Check

| Anti-Pattern | Found | Fixed | Notes |
|---|---|---|---|
| Hardcoded sleeps | {yes/no} | {yes/n/a} | {details} |
| Brittle selectors | {yes/no} | {yes/n/a} | {details} |
| Order-dependent tests | {yes/no} | {yes/n/a} | {details} |
| Shared mutable state | {yes/no} | {yes/n/a} | {details} |
| Missing cleanup | {yes/no} | {yes/n/a} | {details} |
| Test infrastructure bypass | {yes/no} | {yes/n/a} | {details} |
| Missing labels | {yes/no} | {yes/n/a} | {details} |
| Hardcoded values | {yes/no} | {yes/n/a} | {details} |
| Missing async polling | {yes/no} | {yes/n/a} | {details} |
| Missing failure diagnostics | {yes/no} | {yes/n/a} | {details} |

{If no anti-patterns found: "No anti-patterns detected."}

## Regressions

{Any test failures in existing tests. Distinguish between:
 - Caused by the new test code (should be fixed)
 - Pre-existing (noted but not fixed)
 If none: "No regressions detected."}

## Acceptance Criteria Verification

| AC | Description | Test Scenario | Test File | Status |
|----|-------------|--------------|-----------|--------|
| AC-1 | {brief} | {scenario name} | {file:line} | {covered/partial/not addressed/not e2e-testable} |

{If all covered: "All acceptance criteria verified."
 If any gaps: describe what's missing and what was done about it.
 If any not e2e-testable: list them with rationale.}

## Test Plan Verification

{Include only if testplan.md exists. Omit entirely otherwise.}

| TC ID | Title | Test File | Scenario | Status |
|-------|-------|-----------|----------|--------|
| TC-FR1-01 | {title} | {file} | {scenario name} | covered |
| TC-FR1-02 | {title} | {file} | {scenario name} | gap-filled |
| TC-NFR1-01 | {title} | — | — | N/A |

{Status values:
 - covered: test scenario existed and had sufficient assertion depth
 - gap-filled: test scenario was written during validation
 - N/A: test case legitimately not applicable (rationale required)

 If all covered: "All test plan cases verified."
 If gaps were filled: "{N} test cases required additional tests during
 validation."
 If any N/A: list rationale for each.}

## Quality Review Findings

{Findings from the code quality review gate (protocol criteria plus
 e2e-specific supplementary criteria). Distinguish between:
 - Issues fixed during validation (with commit hashes)
 - Pre-existing issues noted but not fixed
 If none: "No quality review findings."}

## Convention Adherence

{Result of the final-diff convention check (Step 8) against the Test
 Conventions in `01-context.md`, the Suite Placement in `02-plan.md`, and the
 reuse decisions in `04-impl-report.md`. Distinguish:
 - Drift found and fixed (with commit hashes)
 - Deviations the user explicitly accepted (record the source not followed and
   the user's decision — these do not block PASS)
 - Unresolved drift (neither fixed nor accepted — blocks PASS)
 If none: "No convention drift — final diff matches the captured conventions
 and plan decisions."}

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

{PASS — all checks pass, no anti-patterns, all acceptance criteria
 covered, no regressions, and no unresolved convention drift.
 OR
 FAIL — with explanation of what still needs fixing.}
```

### Step 10: Present Results

Summarize for the user:
- Which checks passed and which failed
- Anti-pattern check results (clean or what was fixed)
- Acceptance criteria coverage (all covered, or which ones have gaps)
- Test plan verification status (all covered / gaps filled / not applicable), if testplan exists
- Any regressions found (and whether they were fixed)
- Convention adherence (final diff vs. captured conventions and plan decisions; any unresolved drift)
- Overall verdict: ready for `/publish` or not

## Output

- `.artifacts/e2e/{issue-key}/05-validation-report.md`
- Additional test fixes (if anti-patterns or gaps were found)
- Fix commits (if issues were found and fixed)

## When This Phase Is Done

Report your results:
- Validation check results (all pass / some fail)
- Anti-pattern check results
- Acceptance criteria coverage
- Regression status
- Overall verdict

Then return to the invoking workflow router for completion guidance.
