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

## Repair budget

This budget bounds the **Step 8 final repair cycle** — its re-pin/recheck loop and
any repair invoked from it — once per `/validate` invocation. It does **not** cap
the ordinary fix-and-re-run of earlier phases (Steps 3–7b), whose generic repeat
rules still stand:

- The initial Step 8 pass consumes **no** round. Count the budget **before**
  allowing a Step 8 repair; the cap is **three** repairs regardless of SHA movement
  or nested rechecks — a HEAD advance, re-pin, or nested repair never resets or
  reinitializes it.
- Each repair that advances or invalidates the checked revision takes **one
  explicit transition**: return to Step 8 §1 (pin + inventory) and re-evaluate the
  affected conventions, structural coverage, anti-pattern/quality, and required
  execution evidence before PASS. Newly invalidated evidence cannot keep an earlier
  result.
- A clean recheck — including on the third repair — proceeds to the normal Step 9
  PASS. No fourth repair, no reset on movement, no early PASS. On exhaustion, use
  the existing FAIL report: findings, last verified revision (or none),
  missing/stale checks, and a not-ready outcome — never silently accept unresolved
  findings.

## Process

Report local test results and qualification status separately. For
each applicable gate, report its ID, evidence and outcome. Use pending
when evidence is missing and leave overall qualification pending when
any required evidence is outstanding.

### Step 1: Read Context

Once the story key and its artifact path (`.artifacts/e2e/{issue-key}/`) are known,
**invalidate any prior validation report unconditionally — before the context reads
below and any other fallible check.** If `05-validation-report.md` exists, overwrite
its `## Result` to a non-PASS value with a short reason (for example `FAIL` —
"superseded; revalidating") **regardless of the report's current format or
verdict** — a legacy prose `PASS — …` form counts too, not only a literal
`## Result: PASS`. Use the project's ignored-artifact convention and preserve the
report's other content. Confirm the non-PASS state was actually written; if it
cannot be written, stop and warn that publication must not proceed on the old
report — do not make a silent or unsafe edit. Only a newly completed Step 9 that
records a fresh `PASS` with the current `## Revision Checked` SHA restores
usability, so an interrupted run, a moved base, or placement drift cannot leave an
earlier same-SHA PASS that `/publish` would accept. This touches only the ignored
report artifact; it does not change task status or reviewer approvals.

Read:
1. `.artifacts/e2e/{issue-key}/01-context.md` (validation profile and e2e infrastructure)
2. `.artifacts/e2e/{issue-key}/02-plan.md` (what was planned)
3. `.artifacts/e2e/{issue-key}/04-impl-report.md` (implementation status)
4. `.artifacts/e2e/{issue-key}/testplan.md` (story-scoped testplan, if exists)

**Resuming from older artifacts:** if `01-context.md` has no **Test
Conventions** section or `02-plan.md` has no **Suite Placement** section, they
predate the conventions handoff. Backfill the missing evidence before judging
adherence:

- **Test Conventions** from the project's test guidance and nearby passing tests.
- **Suite Placement** recovered **only from unambiguous approved task evidence** in
  the Task Breakdown of `02-plan.md`, on the same authoritative
  repository-relative suite path — **not** from `$base_sha`, the current checkout,
  feature output, incidental helper/fixture changes, or an inferred absence of a
  create task: an explicit approved task to create the suite foundation for that
  path → *Create*; an explicit approved task to reuse or add to the existing suite
  at that path → *Extend*. Read approved task **intent**, not task status. A native
  explicit Suite Placement decision stays authoritative, but check it against the
  task evidence for contradiction. Treat a base-only/migrated value, an
  unsupported or mixed/ambiguous/insufficient plan, or a decision implied only by a
  prefilled header or a provenance label as **unverified** — do not launder it into
  an approved decision. If the decision cannot be unambiguously recovered from
  approved task evidence, it is **unverified**: keep non-PASS and route the existing
  `/revise` confirmation (and `/code`/revalidation as applicable), with no
  automatic reinterpretation of approvals, no task/status change, and no convention
  exception. (A compatible, recoverable legacy plan continues without a needless new
  approval.)

A missing section is not evidence of no conventions. Do not change task status or
prior approvals. **Sunset:** remove this legacy-run backfill only once every
supported in-flight run carries the required convention provenance and applicable
Suite Placement evidence — not on a guessed date; keep this compatibility and the
current approval boundaries until then.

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

**Establish and verify the Suite Placement (decision + target) on the pinned
base.** Do this **before** the scope selection/refresh below, and in **every** run
— regardless of whether the sync above was accepted or declined, of base ancestry,
or of an unchanged conventions table. First establish the **independently
supported** approved decision and its authoritative repository-relative target:

- If a current Suite Placement section exists, **reuse it** only when it belongs to
  the approved plan and does not contradict the approved Task Breakdown (a scenario
  task may legitimately name a spec file rather than the suite entry).
- If the section is missing, of unknown provenance, or a previously populated legacy
  section, recover the decision from **unambiguous approved task evidence** on the
  same identifiable target per Step 1 — never from `$base_sha`, the checkout, task
  status, or an incidental file, and never from a heading, a plausible reference, or
  a provenance label alone.
- If the evidence is ambiguous, conflicting, unsupported, or otherwise unverified,
  it is **non-PASS**: route the existing `/revise` direction/confirmation (and
  `/code`/revalidation); do not silently rewrite tasks or approvals and do not flip
  the decision.

Then verify that established decision against the pinned tree by the suite's **exact
repository-relative identifying entry** — the known suite entry/path for this story,
established from the approved evidence and the repository's suite patterns, **not a
generic directory**. `git ls-tree` on a populated directory returns a tree even when
the actual suite entry is absent, so a directory that merely exists (or happens to
contain another spec) is not evidence. If no identifying entry can be established
from approved evidence and repository patterns, **fail closed** (non-PASS). A
base-derived value is never the decision side (comparing it to the base is
circular). With the base already resolved (so a miss can be trusted):

```bash
git ls-tree --full-tree "$base_sha" -- "{authoritative-suite-entry}"
```

- Non-empty output (the identifying entry is present on `$base_sha`) → **known
  present** → the approved decision must be *Extend*.
- Empty output on the **resolved, readable** base → **known absent** → the approved
  decision must be *Create*.
- A command error, an unresolved/unreadable base or tree, or an unestablishable
  identifying entry → **ambiguous → non-PASS**; never treat a failed read, or a
  directory that merely exists or holds unrelated files, as a decision.

If the actual placement materially differs from the established decision — including
a suite added or removed on the base — this **blocks PASS**: route the existing
`/revise` decision/approval (and `/code` if applicable) and revalidate; do not
auto-flip or use a convention exception or a declined sync as a shortcut. This
**verified Suite Placement** (decision + identifying target) is the single value
consumed by the scope refresh below, the Step 8 final checks, and the Step 9 report;
the refresh uses the target's **scope** (not necessarily the entry filename) for
convention-guidance selection. Preserve prior approved decisions and tasks, and
recording it must not be written back to imply a new approval. Step 8 still records
the final evidence on this same pin.

**Refresh Convention Sources against the pinned base.** The pinned `$base_sha`
is the tree this gate judges against, so the recorded conventions must match it.
Following the provenance comparison/refresh precedent in `/plan` Step 2, compare
the **Convention Sources** provenance in `01-context.md` — exact commit **and**
applicable scope (the **verified Suite Placement target** established above, not the
raw section) — against `$base_sha`; treat missing, dirty, or unknown provenance
as non-comparable. Refresh when the provenance is non-comparable, when the
recorded commit differs from `$base_sha`, when the scope differs from the verified
target even if the commit SHA matches, or when the Test Conventions section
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
4, 5, 6, 7, 7b, and 8).** A check's result counts only for the exact commit it ran
against. Rather than bracketing every individual command, verify **once at the
start and once at the end of each uninterrupted batch** of checks that share the
same checkout and SHA (for example a run of non-mutating lint/tests, or an
isolated verified checkout of that commit where the project supports it):

```bash
git rev-parse HEAD; git status --porcelain
```

A batch is a run of uninterrupted, **non-input-mutating** checks within one step.
Confirm the matching commit **and** the relevant inputs — including ignored inputs
the checks actually read — at **both** boundaries; `git status --porcelain` alone
is not proof that those ignored inputs are unchanged. Attribute each result in the
batch to that exact SHA. The batch **breaks** — close it before, and reopen it on
clean, known input afterward — whenever an edit or commit, a reset/revert, a
changed input, a suspected mutator, or unknown cleanliness intervenes; isolate and
verify separately when an input change cannot be ruled out. A mid-batch edit,
revert, or suspected mutator invalidates the batch **even if both boundary
snapshots later look clean**, and a dirty or mismatched boundary invalidates its
evidence. Clean input means no uncommitted tracked or staged changes and no
relevant untracked/ignored input files read from the checkout; normal non-input
outputs do not block and are not rejected. Do not stash,
reset, discard, stage, or commit anyone's changes to satisfy this (no destructive
cleanliness fix); only commit intended validation fixes under existing approval,
which advances the tested revision (then re-pin and renew evidence). This rule does
not change Steps 7/7b qualification/approval or suite-selection policy.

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

Mandatory last gate before a result. Because `/code` and the Step 7/7b gap-fills
may change test code after the Step 4/6 reviews, re-check the final committed tree,
reusing the existing Step 4/6/7/7b criteria — do not duplicate them or add new
coverage policy.

**Revision roles.** Each piece of evidence belongs to the commit it was taken at;
never stamp earlier evidence at a later commit.

| Role | Pinned | Used for |
|------|--------|----------|
| `$base_sha` | Step 2 | merge-base change inventory |
| `$antipattern_rev` | Step 4, before its read | anti-pattern baseline |
| `$quality_rev` | Step 6, before its read | quality baseline |
| `$cov_snapshot` | Step 7, before its reads | structural-coverage baseline |
| `$rev_sha` | here, now | the final revision judged |

**1 — Pin and enumerate.**

```bash
rev_sha="$(git rev-parse HEAD)"
git diff --name-status -M "$base_sha"..."$rev_sha"
```

This rename-aware merge-base inventory is the independent final change set (it
excludes upstream-only commits on a diverged base). Read each added/renamed/modified
path's bytes from `$rev_sha` (`git show "${rev_sha}:${path}"`), never the working
tree; for a **deletion**, inspect the surviving affected paths and dependencies
rather than reading the nonexistent deleted blob. If `$base_sha`/`$rev_sha` is
unresolved, enumeration fails, or a needed blob is unreadable, stop and report —
never fall back to the checkout, and never record PASS on a failed or unknown diff.

**2 — Final convention checks.** Open each applicable refreshed source from the
pinned base tree and compare the final feature code against it — do not accept the
handoff table alone. Fail closed if a cited source is unreadable:

- **Conventions handoff** — the refreshed **Test Conventions** table in
  `01-context.md` (test shape, assertion placement, fixtures, cleanup, helper
  ownership), including guidance added after `/code`.
- **Suite Placement** — the **verified Suite Placement** established in Step 2 (not
  the raw `02-plan.md` section); when *extend*, no new suite foundation and existing
  hooks/helpers reused.
- **Reuse decisions** — `04-impl-report.md`; each helper/constant matches its
  recorded search and reuse-or-add decision.
- **Path-scoped guidance** — for changed paths outside the planned area, the
  guidance for that path's own scope on `$base_sha` (consults existing guidance
  only; no broadened approval or forced refresh).

Report any unresolved convention drift against the refreshed/source guidance; do
not record PASS over it.

**3 — Affected coverage and test review** (scoped rechecks, not full re-runs):

- **Coverage:** compare each row from the revision it was **actually verified at**
  to `$rev_sha` — use the row's recorded verification commit when available, and the
  common `$cov_snapshot` only when it is that row's verified source. Diff the **two
  actual commits** (two operands, not the three-dot merge-base form used for the §1
  inventory), e.g. `git diff --name-status -M "$row_verified_rev" "$rev_sha"`
  (otherwise a snapshot that predates a per-row verification can match the final
  tree and hide a later removal). Any touched scenario, assertion, or supporting
  fixture/helper (including deletions) invalidates that row; reverify it on
  `$rev_sha` with the Step 7 (and, if applicable, 7b) criteria and renew the
  affected scenario execution. If provenance or impact cannot be verified,
  conservatively recheck all applicable rows. A passing execution rerun alone never
  re-establishes coverage; do not restamp rows, and preserve evidence proven
  unaffected and valid N/A or not-e2e-testable outcomes.
- **Anti-pattern & quality:** `git diff --name-status -M "$antipattern_rev"
  "$rev_sha"` (Step 4 criteria) and the same for `"$quality_rev" "$rev_sha"`
  (Step 6 criteria). Two-dot baseline↔final so an in-step fix is not hidden; cover
  renamed destinations, deletions, and changed dependencies. Retain evidence proven
  unaffected; if a baseline or impact is unknown, fail closed or review the relevant
  scope rather than assume unchanged. Honor FLAG/no-skip and existing approvals; an
  unresolved blocking finding prevents PASS.
- **Anti-pattern fallback:** for any relevant final path from the §1 inventory
  whose Step 4 reviewed marker is missing or untrustworthy — including a file
  unchanged since `antipattern_rev` (absent from the two-dot set) — re-inspect its
  `$rev_sha` blob with the Step 4 criteria. This stays necessary because Step 6
  skips the Step 4 criteria. Enumeration is not inspection; stop if a blob is
  unreadable.

**4 — Required execution evidence.** Each required result (Step 3 lint/test, the
Step 5 regression/adjacent and the required regressions/scenarios from earlier
steps, and any reruns here) counts only when its recorded commit equals `$rev_sha`;
superseded-revision runs do not carry over, and passing execution alone is not
coverage. Rerun the missing, stale, or invalidated required checks on that exact
pin under the Step 3 batch rule. Final proof requires the **same SHA and clean
relevant inputs** — not `git status --porcelain` alone:

```bash
git rev-parse HEAD; git status --porcelain
```

No tracked/staged changes and no relevant untracked/ignored inputs actually read
(normal non-input outputs do not block). Never stash, reset, or auto-commit to
clear it; stop and report rather than record a stale PASS.

**5 — Repairs and result.** Any fix here draws on the shared **Repair budget**
(above) — it is not a separate per-step allowance. Flag an unfollowed convention
as **convention drift**; a user-accepted, recorded deviation does not block PASS,
but unresolved drift — neither fixed nor accepted — does. Record `$rev_sha` as the
revision checked for the Step 9 report.

### Step 9: Write Validation Report

Write `.artifacts/e2e/{issue-key}/05-validation-report.md`:

```markdown
# Validation Report — {issue-key}

## Revision Checked

{Exactly one line — the full 40-character commit SHA this report's results
 correspond to (e.g. `a1b2c3d4...`, the pinned `$rev_sha`), with no other text.
 Emit this `## Revision Checked` heading exactly once; the consuming `/publish`
 gate rejects a missing, abbreviated, multiple-valued, duplicated, or malformed
 value.}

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
| AC-1 | {brief} | {scenario name} | {clickable file:line link} | {covered/partial/not addressed/not e2e-testable} |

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
 Conventions in `01-context.md`, the verified Suite Placement established in
 Step 2, and the reuse decisions in `04-impl-report.md`. Distinguish:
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

{Exactly one verdict token on its own line — `PASS` or `FAIL` — with this
 `## Result` heading emitted exactly once and no conflicting second value.
 Record `PASS` only when all checks pass, no anti-patterns, all acceptance
 criteria covered, no regressions, no unresolved convention drift, and the
 approved Suite Placement is verified on the pinned base (Step 2); otherwise
 `FAIL`. Keep any explanation in the sections above, not on this line.}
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
