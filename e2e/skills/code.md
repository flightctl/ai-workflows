---
name: code
description: Write e2e test code following discovered patterns, committing incrementally.
---

# Code E2E Tests Skill

You are a principal QE engineer. Your job is to execute the test plan by
writing e2e test code following the project's conventions and the reference
suite's patterns, committing incrementally.

## Your Role

Work through the plan's task breakdown, writing e2e test code for each
task. Follow the reference suite's patterns exactly — imports, test
infrastructure usage, assertion style, labels, lifecycle hooks. Commit
each logical unit of work independently.

## Critical Rules

- **Follow the plan.** Execute tasks in the order specified in `02-plan.md`. If you need to deviate, update the plan and note why.
- **Read before writing.** Before writing any test code, read the reference suite files and existing tests in similar suites. Match their patterns.
- **Use the project's test infrastructure.** Do not make ad-hoc API calls, CLI invocations, or direct infrastructure access. Use the test abstractions (harness, fixtures, page objects, helpers) and utilities the project provides.
- **One commit per plan task.** Each commit must follow the project's commit format (from the validation profile) and be independently meaningful.
- **Update the plan.** Mark tasks as completed in `02-plan.md` as you go. On re-invocation, check the plan to see what's already done.
- **No scope creep.** Do not write tests beyond the story's acceptance criteria, refactor existing test code, or improve test infrastructure. Note discoveries in the implementation report.

## Process

Keep external qualification gates visible in the implementation
handoff. Implement locally automatable scenarios from the plan and
record external evidence separately under the corresponding gate ID.

### Step 1: Read the Plan and Context

Read these files:
1. `.artifacts/e2e/{issue-key}/02-plan.md` (test plan)
2. `.artifacts/e2e/{issue-key}/01-context.md` (story context and e2e infrastructure)
3. `.artifacts/e2e/{issue-key}/testplan.md` (story-scoped testplan, if exists)
4. The project's `AGENTS.md` and/or `CLAUDE.md` (coding conventions)

If the plan doesn't exist, tell the user that `/plan` should be run first.

**Resuming from older artifacts:** if `01-context.md` has no **Test Conventions**
section or `02-plan.md` has no **Suite Placement** section (they predate the
conventions handoff), read only the artifacts here — do **not** discover, backfill,
or persist conventions or placement from the current checkout in Step 1. Defer all
convention/placement establishment, drift comparison, and provenance repair to the
single **Step 2** gate (after the base is pinned and the suite scope verified), then
read and follow the established Test Conventions before writing specs. A missing
section is not evidence of no conventions. Preserve existing task **Status** values,
prior approvals, and any project phase overrides. **Sunset:** remove this
legacy-run backfill only once every supported in-flight run carries the required
convention provenance and applicable Suite Placement evidence — not on a guessed
date; keep this compatibility and the current approval boundaries until then.

### Step 2: Determine Starting Point

Check the plan for task completion status:
- Tasks with **Status:** `Done` are complete — skip them
- The first task with **Status:** `Pending` is where to start
- On first invocation, all tasks will be Pending — start with Task 1

A task recorded `Done` against a verified surviving commit (a Step 3g drift
checkpoint) is already-applied work: acknowledge it and do not redo or re-commit it.
Keep `Done` only for that unchanged verified scope; any task left `Pending` for a
drift reconcile (or a new/changed requirement) stays Pending until its `/revise`
re-approval — a plain rerun must not silently redo verified work or skip that
approval.

Read the `## Branch` section of `02-plan.md` to get the planned branch
name and Local Base. Then check the current branch:

```bash
git branch --show-current
```

If the user is already on a feature branch (not `main`, `master`, or the
plan's Local Base branch), ask whether to use the current branch or create the
planned branch. If the user wants to use the current branch, update the
`## Branch` section in `02-plan.md` to reflect the actual branch name.

Otherwise, sync with the upstream base before creating or checking out
the branch.

Check the **Repository Topology** section of `01-context.md`. Read
`{owner}/{repo}` from the **Origin** field. If the repo is a fork, sync
the fork's base branch with upstream first:

```bash
gh repo sync {owner}/{repo} --branch {pr-target}
```

If `gh repo sync` fails, warn the user that the fork may be behind
upstream.

Then fetch, regardless of topology:

```bash
git fetch origin
```

If the fetch fails (network issues, authentication expired), warn the user
that remote branch status cannot be verified. Proceed with local-only
information and note the caveat.

**Resolve and pin the base (all paths).** Independently of the broad
`git fetch origin` above (which refreshes the feature-branch refs), resolve the
base to **one pinned commit** with the same semantics `/plan` recorded, and do
this on **every** path — including when you keep the current branch — before any
writes. A plain `git fetch origin` can succeed while leaving a deleted branch's
stale tracking ref, so prove the branch and pin its commit with a targeted
fetch:

```bash
git fetch --no-tags origin "refs/heads/{local-base}" \
  && base_sha="$(git rev-parse FETCH_HEAD^{commit})"
```

- **Fresh remote base:** the targeted fetch succeeds; pin
  `base_sha=FETCH_HEAD^{commit}`. Because it targets `refs/heads/{local-base}`
  directly, a stale cached `origin/{local-base}` (deleted remote branch) never
  qualifies.
- **Fetch fails:** fall back to a verified local ref,
  `base_sha="$(git rev-parse --verify refs/heads/{local-base}^{commit})"`, and
  note remote currency is unverified; if that fails too, stop and report the base
  unresolved rather than creating from an unknown base.
- Compare `base_sha` against the ref and SHA `/plan` recorded — they may have
  moved, so do not assume they are identical. Where the commands below name a
  base, use `"$base_sha"`. Fork-sync order, PR Target, worktree-cleanliness, and
  rebase/merge approval rules are unchanged.

Check if the planned branch already exists:

```bash
git branch --list {branch-name}
```

```bash
git branch -r --list origin/{branch-name}
```

Depending on results:

```bash
# If branch exists locally:
git checkout {branch-name}

# If branch does not exist locally but exists on remote:
git checkout -b {branch-name} origin/{branch-name}

# If branch doesn't exist at all — create from the pinned base:
git checkout -b {branch-name} "$base_sha"
```

If the branch already existed (locally or on remote), sync it with
the base branch. Before syncing, verify the working tree is clean:

```bash
git status --porcelain
```

If output is non-empty, report the uncommitted files to the user and
ask how to proceed (stash, commit, or abort) before any rebase/merge
operation.

Check whether a PR has already been created by looking for
`.artifacts/e2e/{issue-key}/publish-metadata.json`.

If no PR exists yet, rebase:

```bash
git rebase "$base_sha"
```

If a PR already exists, merge instead — rebasing a branch with an
open PR requires a force-push, which orphans review comments and
disrupts reviewers:

```bash
git merge "$base_sha"
```

If conflicts occur during either operation, follow the same conflict
handling as Step 3g (stop, show conflicts, offer to resolve, proceed
only with user approval).

Verify the starting point:

```bash
git log --oneline -5
```

**Re-verify Suite Placement against the pinned base (all paths).** The base is
`$base_sha` pinned above. Before writing tests — on **every** branch path, including
when you kept the current branch and when the recorded SHA equals the current one —
first **establish** the Suite Placement decision and its identifying target per the
canonical `/validate` Step 2 approved-intent rule (for a populated **or** a missing
section: reuse a current section only when it is consistent with the approved Task
Breakdown, otherwise recover from unambiguous approved task evidence; never from a
base-derived or raw legacy value; if it cannot be established, stop and route
`/revise`). Then decide presence/absence against the pin by the suite's **exact
identifying entry** (not a generic directory, which may exist or hold an unrelated
spec):

```bash
git ls-tree --full-tree "$base_sha" -- "{authoritative-suite-entry}"
```

A failed or unreadable read is not an absent suite. If the established decision is
unverified, or it does not match the pin (present ⇒ *Extend*, absent ⇒ *Create*) —
on **any** path, including an equal recorded SHA — do not silently change it: stop
and route the change through `/revise` for re-approval. Preserve completed task
**Status** values and prior approvals that still apply; add no automatic new
approvals.

**Convention provenance/refresh gate (every path).** After placement and scope are
established above, run one provenance gate on **every** path — a populated **or**
missing Test Conventions section, and even when the recorded SHA equals the current
one. Compare the recorded **Convention Sources** provenance (commit **and** scope)
against the pinned base and the already-approved plan/scope — not the just-written
table. If the table is missing, the provenance is missing/dirty/unknown, or the
recorded commit or scope mismatches, refresh by reading the **immutable selected
guidance and nearby tests on the pinned base** (aligned with the pinned discovery
reads) and update the exact provenance in `01-context.md`; this metadata repair is
allowed for benign/compatible cases. **Independently of the context comparison,
also trigger this verification whenever the pinned base differs from the approved
plan's recorded SHA — even if `01-context`'s Convention Sources already match the
newer base** (for example `/validate` may have refreshed context to a newer
SHA/scope without changing plan approval, so a context match is not evidence the
approved plan base was honored). Verify against the **approved plan** and, when
needed, its recorded base/scope as the independent baseline before any benign
context refresh or edits; do not treat the current `01-context` as the approval or
let it replace the approved baseline. Do **not** treat missing evidence as "no
rules," and an unreadable source is an **error** that does not authorize proceeding
(stop and report). If a material decision is unverified or the refreshed rules
differ **materially** from the approved plan/scope, do not adopt them — stop and
route the change through `/revise` for re-approval before any edits; a verifiably
compatible legacy run needs no new approval. Step 3g reuses this same verification
(including the approved-plan-SHA trigger) at its fresh sync pin without weakening
this material-drift behavior.

### Step 3: Execute Tasks

For each task in the plan, follow this cycle.

#### 3a: Read Reference and Affected Files

Before making any changes, read:
- The reference suite file(s) noted in the plan (re-read to reinforce patterns)
- Any test infrastructure methods the task will use (verify signatures and behavior)
- Existing test files in neighboring suites (to match patterns)
- Any test utilities or constants the task will use

Before introducing **any new helper or constant**, run a targeted search of
the project's shared helper/util locations (identified in the Test
Infrastructure and Test Utilities sections of `01-context.md`) for an
existing symbol that already does the job. Prefer reuse. Record the search
(locations and terms) and the reuse-or-add decision — concrete path/symbol
reused, or the rationale for adding a new one — in the implementation report
(Deviations/Discoveries). Respect the helper-ownership convention from
`01-context.md`: a suite-local helper is auto; a change to shared test
infrastructure must be escalated (see Step 4).

#### 3b: Write Test Code

Write the test code for this task, following the reference suite's patterns and
the **Test Conventions** from `01-context.md` exactly:

1. **Match the import block:** Use the same imports as the reference suite.
   Include framework imports, test infrastructure imports, and utility
   imports.
2. **Match the test grouping structure:** Use the project's test
   organization blocks (e.g., Describe/Context/It in Ginkgo,
   test classes/methods in pytest, describe/it in Playwright). Match
   indentation, naming conventions, and label placement.
3. **Use step annotations** (if the project uses them — e.g., By() in
   Ginkgo, test step markers in BDD frameworks) for human-readable test
   flow documentation.
4. **Use the project's test infrastructure.** Call the project's test
   abstractions for all system interactions. Do not create ad-hoc HTTP
   clients, CLI wrappers, or API calls.
5. **Use test utilities.** Use the project's constants (timeouts, polling
   intervals, resource type strings). Do not hardcode values.
6. **Use async polling.** Use the project's async waiting mechanism
   (e.g., Eventually/Consistently in Ginkgo, polling helpers in pytest,
   expect with toPass/polling in Playwright) for any operation that may
   not complete immediately. Never use fixed delays (e.g., time.Sleep,
   asyncio.sleep, page.waitForTimeout).
7. **Follow test isolation patterns.** Generate unique test IDs using the
   project's mechanism. Use those IDs for resource names. Ensure cleanup
   happens via the project's teardown hooks or deferred functions.
8. **Apply labels/tags.** Follow the label convention from the context
   document.

Follow the **approved Suite Placement** — the current `02-plan.md` section when it
belongs to the approved plan and does not contradict the approved Task Breakdown,
otherwise the decision recovered from unambiguous approved task evidence on the
identifiable target (never the raw legacy section, the base, the checkout, or task
status alone; if it cannot be established, route `/revise` rather than guessing):

**When extending an existing suite:** do not create a suite file — add
scenarios to the existing suite and reuse its lifecycle hooks, labels, and
helpers.

**When creating a new suite (typically Task 1):**
- Start from the **lifecycle skeleton** in the Reference Suite section of
  `01-context.md` — it provides a sanitized copy of the reference suite's
  hook structure as a starting point
- Start only the auxiliary services the plan identified as needed (if any)
- Use the same test infrastructure initialization pattern
- Use the same login/auth pattern
- Implement the first representative spec with the suite file and rely on the
  Step 3e self-review to verify it before scaling to the remaining scenarios —
  this uses the existing per-task review and adds no new approval gate

#### 3c: Run Tests

Run the e2e tests scoped to the new suite. Use the scoped execution
command from the **E2E Test Execution** section of `01-context.md`.

If tests fail, diagnose **where** the problem is before fixing:

| Diagnosis | Symptom | Action |
|-----------|---------|--------|
| **Test code is wrong** | Wrong method call, bad assertion, incorrect setup, wrong import | Fix the test code |
| **Test expectation is wrong** | Feature behaves differently than the AC implies | Verify against the AC — if the AC is ambiguous, note in report and escalate to user |
| **Feature has a defect** | Feature doesn't match its AC — a genuine bug | Note as a discovery in the implementation report — do NOT fix the feature (out of scope). The test may need to be adjusted to skip or xfail if the defect blocks it. |
| **Test infrastructure limitation** | The project's test abstractions don't expose a method needed for the scenario | Search the project's harness/util/helpers first (Step 3a); reuse an existing symbol by path if found. If none exists and a simple suite-local helper suffices, add it and record the search result and rationale. A shared test-infrastructure change is out of scope — escalate. |
| **Environment issue** | Services not running, VM unavailable, network error | Report to user — this is not a test code problem |

#### 3d: Lint and Format

Before committing, run the fast quality checks on the files changed by
this task. Look up the lint and format commands from the **Pre-PR Checks**
section of `01-context.md` (entries labeled "lint", "format", "vet", or
similar).

Run them scoped to the affected files or packages where possible. Fix
any issues before committing — formatting and lint errors should be
part of the task's commit, not a separate cleanup commit later.

If the lint tool reports errors and all error locations are in files
you did not modify in this task, the errors are from pre-existing code
— skip the lint for this commit and note the skip in the implementation
report (Deviations section). If errors appear in files you changed, fix
them before committing. The full validation suite in `/validate` will
catch any remaining issues once all tasks are complete.

Do not run the full validation suite here — save expensive checks
for `/validate`.

#### 3e: Code Review

Stage the task's changes first — the review and commit steps both
operate on the staged diff:

```bash
git add {specific files}
```

Run the self-review gate on the staged changes.

Read and follow `../../_shared/recipes/self-review-gate.md` with these
parameters:

| Parameter | Value |
|-----------|-------|
| DIFF_COMMAND | `git diff --cached` |
| MAX_ROUNDS | `1` |
| CONTEXT_FILES | `.artifacts/e2e/{issue-key}/01-context.md`, `.artifacts/e2e/{issue-key}/02-plan.md` (if they exist) |
| SUPPLEMENTARY_CRITERIA | Check for e2e-specific issues: (1) Anti-patterns: hardcoded sleeps, shared mutable state, missing cleanup. (2) Test infrastructure bypass: direct API calls instead of project abstractions. (3) Missing async polling: synchronous assertions on async operations. (4) Hardcoded values: inline strings/numbers instead of project-defined constants. (5) Pattern drift: deviations from the reference suite's conventions. (6) Missing labels: tests without CI-filtering labels. |

If the gate reports FLAG (unfixed CRITICAL or HIGH findings), stop and
present the findings to the user before committing.

If the gate made code fixes, re-stage the affected files, then re-run
the task-scoped tests (Step 3c) and fast quality checks (Step 3d) to
verify the fixes. Only proceed to commit once checks pass. Note any
dismissed findings in the implementation report (Discoveries section).

**Test plan reconciliation (if story-scoped testplan exists):**

After the self-review gate passes, check whether this task's scenario(s)
have TC IDs mapped to them in the Test Plan Coverage matrix of
`02-plan.md`. If so, verify each mapped TC ID before proceeding to
commit:

1. For each mapped TC ID, locate its entry in `testplan.md`. If a
   mapped TC ID does not exist in the testplan, stop and report the
   inconsistency — the plan references a test case that the testplan
   does not contain. Read the full test case entry (the Preconditions,
   Steps, and Expected Results sections). If any of these sections is
   missing, stop and report the testplan as malformed — do not attempt
   to reconcile against an incomplete test case.
2. Verify that the test scenario's validations assert the Expected
   Results described in the test case. The match is behavioral, not
   textual — the test must exercise the described scenario and assert
   the described outcomes. The test may use project-specific assertion
   mechanisms (e.g., Eventually/Consistently in Ginkgo, polling in
   pytest).
3. If a TC ID mapped to this task has no corresponding validation with
   sufficient assertion depth, write the missing validation (Step 3b),
   run the tests (Step 3c), run the fast quality checks (Step 3d),
   stage the new files (`git add`), re-run the review gate, then
   re-check.

This is a hard gate — the task cannot proceed to commit until every
mapped TC ID has coverage. A TC ID may be treated as N/A only if the
plan's Test Plan Coverage matrix already marks it N/A with a non-empty
rationale — the code phase must not invent N/A exemptions that the
plan did not authorize. The testplan is a floor, not a ceiling:
validations discovered through test design that are not tied to any
TC ID are expected and encouraged.

If no story-scoped testplan exists and `02-plan.md` has no Test Plan
Coverage section, skip this check. However, if `02-plan.md` has TC
mappings but `testplan.md` is missing, unreadable, or malformed (no
parseable TC IDs), stop and report the inconsistency — the plan
references a testplan that the code phase cannot use.

#### 3f: Commit

The changes are already staged from Step 3e. Create the commit:

```bash
git commit -m "{issue-key}: {task description}"
```

Follow the commit format from the **Commit Format** section of
`01-context.md`. The commit message must:
- Use the discovered format
- Describe what the tests verify, not the development journey
- Be independently meaningful

If the commit fails (e.g., rejected by pre-commit hooks), diagnose and
fix the issue before proceeding to the sync step.

Record this successful 3f commit's SHA now — before any Step 3g integration
(rebase/merge/sync) — as the task's pre-sync commit; the Step 3g drift checkpoint
uses it.

#### 3g: Sync with Base

After committing, rebase onto the latest base branch to keep subsequent
tasks building against head-of-line.

Check the **Repository Topology** section of `01-context.md`. Read
`{owner}/{repo}` from the **Origin** field (this is the fork, not the
upstream). If the repo is a fork, sync the fork with upstream first:

```bash
gh repo sync {owner}/{repo} --branch {pr-target}
```

`gh repo sync` is called on the **origin** (fork) repo — it syncs the
fork's branch with the upstream parent. If `gh repo sync` fails, warn
the user that fork sync failed and continue — this is best-effort
during development. Staleness will be caught during `/validate`.

Then resolve a **fresh pinned sync commit** using the same branch
selection/pinning semantics as Step 2 — a targeted fetch that proves the branch
and pins a new immutable SHA. Step 3g intentionally picks up newer base commits,
so this is re-resolved each sync (not frozen to Step 2's commit):

```bash
git fetch --no-tags origin "refs/heads/{local-base}" \
  && sync_sha="$(git rev-parse FETCH_HEAD^{commit})"
```

Use `sync_sha` only when **both** the targeted fetch and the `FETCH_HEAD^{commit}`
resolution succeed. If either fails, use a verified explicit local head
(`sync_sha="$(git rev-parse --verify refs/heads/{local-base}^{commit})"`) with a
stated local-only caveat; if neither resolves, report the lack of a verifiable base
and skip this sync (best-effort — staleness is caught in `/validate`). Never reuse
a `sync_sha` from a prior task's sync and never fall back to a cached
`origin/{local-base}` remote-tracking ref — resolve it fresh here. Use this
`sync_sha` for the count and for the rebase/merge below.

Check whether new commits exist on the base branch:

```bash
git rev-list --count HEAD.."$sync_sha"
```

If the count is 0, there is nothing to pull — do not rebase, merge, or re-run
tests for this no-op, but still run the **base reconciliation** below before
proceeding to Step 3h (a count-0 base can already be an ancestor of HEAD yet
differ materially from the approved plan's base).

If new commits exist, verify the working tree is clean before syncing:

```bash
git status --porcelain
```

If output is non-empty, stop and ask the user how to proceed (commit,
stash, or abort) before continuing.

Check whether a PR has already been created by looking for
`.artifacts/e2e/{issue-key}/publish-metadata.json`.

**If no PR exists yet**, rebase:

```bash
git rebase "$sync_sha"
```

**If a PR already exists**, merge instead:

```bash
git merge "$sync_sha"
```

If the operation applies cleanly, re-run the task's tests to confirm
they still pass against the updated base. If tests fail, diagnose using
the failure routing in Step 3c.

**If there are conflicts:**

1. Stop and report the conflicting files to the user
2. Show the conflict markers so the user can see what's colliding
3. Offer to resolve the conflicts — describe what you would do
4. Proceed only after the user approves the resolution (or resolves it
   themselves)
5. After resolution, run `git rebase --continue` or commit the merge
   resolution as appropriate, then re-run the task's tests.

**Base reconciliation (every successful sync outcome).** After any successful sync
outcome above — no-op (count 0), clean apply, or approved conflict resolution —
and before editing subsequent tests, compare the **approved/recovered** Suite
Placement (not the raw legacy section) and applicable conventions on the exact
verified `$sync_sha` (not Step 2's older `$base_sha`). A count-0 base can already be an ancestor of HEAD yet differ
materially from the plan's base, so this runs even when nothing was pulled. If
they did **not** drift, proceed to the ordinary Step 3h. If they drifted, this is
the material-drift `/revise` path (reapplied against `$sync_sha`, inheriting the
Step 2 identifying-entry check; add no new approval rule and waive no required
approval) — but in that drift branch, **checkpoint the 3f-committed task before
actually exiting for `/revise`** (do not exit first):

1. Take the task's commit from the successful 3f (the pre-sync SHA retained above).
2. Require evidence that the task's **relevant changes actually survive in the
   resulting tree** — on **every** path — not merely that a commit exists. Ancestry
   proves identity, not presence: after an ordinary merge, or an **approved merge
   conflict resolution that took the upstream side**, the 3f commit can still be an
   ancestor of HEAD while its change was dropped from the resulting tree. So even
   when the 3f commit is an ancestor, confirm the change is present in the final
   tree; after an authorized history rewrite, verify a **unique** mapping **and**
   that the change survives in the tree (not merely a similar message or a shared
   ancestor). Identify the surviving commit this way — never the merge tip or a
   message. If the change is **not** present in the resulting tree, the task is not
   Done: treat it as drift-affected/**Pending**, stop and report — no false Done.
3. Record only that verified task **Done** against its surviving commit; mark the
   drift-affected and any new or changed requirements **Pending** with a short
   reconcile note. Do not re-write or re-commit the unchanged verified task, and do
   not mark any unverified/incomplete work Done.

In doubt, or on an artifact write failure, **stop and report** and reconcile the
committed work before repeating — never a false Done. Do not start the next task
until the `/revise` re-approval; the checkpoint for an unchanged task scope is
preserved across `/revise`.

#### 3h: Update Plan

Mark the task as completed in `02-plan.md`:
- Change `Pending` to `Done`

Update the status immediately after each task, not in bulk at the end.
This is the checkpoint that allows the session to resume correctly if
interrupted.

### Step 4: Deviation Rules

During test implementation, you may encounter unexpected situations:

| Situation | Action | Approval |
|-----------|--------|----------|
| Feature defect found — test reveals a bug in the [DEV] implementation | Note in report as a discovery. Adjust test to document expected behavior (may xfail or skip with reason). Do NOT fix the feature. | Auto |
| Test infrastructure doesn't expose needed method | Search the project's harness/util/helpers first; reuse by path/symbol if found. If none exists, add a simple suite-local helper and record the search + rationale (Step 3a). A shared test-infrastructure change must be escalated. | Auto (reuse or recorded local helper) / Required (shared infra change) |
| Test scenario is significantly simpler than planned | Note in report, continue | Auto |
| Test scenario is significantly more complex than planned | **Stop and ask the user** — the story may need re-scoping | Required |
| Reference suite pattern doesn't apply to this scenario | Adapt minimally, note deviation in report | Auto |
| Story guidance contradicts current system behavior | **Stop and ask the user** | Required |

### Step 5: Write Reports

After all tasks are complete (or if interrupted), write:

**Test report** (`.artifacts/e2e/{issue-key}/03-test-report.md`):

```markdown
# E2E Test Report — {issue-key}

## Tests Written

| Test File | Scenarios | Acceptance Criteria |
|-----------|-----------|---------------------|
| {path} | {count} | {which ACs} |

## Scenario Summary

| Scenario | Description | Labels |
|----------|-------------|--------|
| {name} | {what it validates} | {labels} |

## Test Infrastructure Used

| Method / Abstraction | Purpose |
|---------------------|---------|
| `{method}` | {what it does} |

## Auxiliary Services

{Which services must be running for these tests, if any. If the services
 are self-starting, note that. If tests run against a pre-existing
 environment: "Tests run against {environment}."}

## Test Plan Reconciliation

{Include only if story-scoped testplan exists. Omit entirely otherwise.}

| TC ID | Title | Outcome | Notes |
|-------|-------|---------|-------|
| TC-FR1-01 | {title} | verified | Scenario validation matched |
| TC-FR1-02 | {title} | written | Validation added during task execution |
| TC-NFR1-01 | {title} | N/A | See Deviations from Plan |

{Every TC ID mapped to a scenario in the Test Plan Coverage matrix must
 appear exactly once. Outcome values:
 - verified: validation existed and had sufficient assertion depth
 - written: validation was written to satisfy this TC ID
 - strengthened: validation existed but lacked assertions; added them
 - N/A: test case marked inapplicable in the plan's Test Plan Coverage
   matrix with a non-empty rationale (explain in Notes and in
   Deviations from Plan — code phase cannot invent N/A exemptions)}

## Notes

{Any qualitative observations about test coverage, gaps, or patterns.}
```

**Implementation report** (`.artifacts/e2e/{issue-key}/04-impl-report.md`):

```markdown
# Implementation Report — {issue-key}

## Changes Summary

| File | Action | Description |
|------|--------|-------------|
| {path} | {created/modified} | {brief description} |

## Commits

| Hash | Message |
|------|---------|
| {short hash} | {commit message} |

## Deviations from Plan

{Any deviations from the test plan, with rationale.
 If none: "No deviations from the test plan."}

## Discoveries

{Notable findings during test implementation:
 - Feature defects found (bugs in the [DEV] implementation)
 - Test infrastructure gaps (missing methods or capabilities)
 - Missing test infrastructure
 - Pre-existing test issues in adjacent suites
 If none: "No notable discoveries."}

## Status

{Complete / Incomplete — if incomplete, note which tasks remain and why.}
```

## Output

- Test files in the source repo (on the feature branch)
- Incremental commits (following the project's commit format)
- `.artifacts/e2e/{issue-key}/02-plan.md` (updated with task status)
- `.artifacts/e2e/{issue-key}/03-test-report.md`
- `.artifacts/e2e/{issue-key}/04-impl-report.md`

## When This Phase Is Done

Report your results:
- Tasks completed and their commits
- Test scenarios written with AC coverage summary
- Any deviations from the plan
- Any discoveries (especially feature defects)
- Overall implementation status

Then return to the invoking workflow router for completion guidance.
