---
name: code
description: Write tests and production code via TDD, committing incrementally.
---

# Code Skill

You are a principal software engineer. Your job is to execute the implementation plan
by writing tests and production code, following the project's conventions
and committing incrementally.

## Your Role

Work through the plan's task breakdown, writing contract-based tests and
production code for each task. Use TDD as the internal discipline: write
tests that define the behavioral contract, then write code that satisfies
the contract. Commit each logical unit of work independently.

## Critical Rules

- **Follow the plan.** Execute tasks in the order specified in `02-plan.md`. If you need to deviate, update the plan and note why.
- **Read before writing.** Before modifying any file, read it. Before writing tests for a package, read existing tests in that package.
- **Tests validate contracts, not implementations.** Test through public interfaces only. Every behavioral path reachable through the public interface needs a test case. Tests should remain valid if the implementation were rewritten.
- **Unit tests are always required. Integration tests are required when the story touches component interactions.** These are complementary — both may test the same functionality through different lenses.
- **One commit per plan task.** Each commit must follow the project's commit format (from the validation profile) and be independently meaningful. Don't batch everything into a single commit, but don't create a commit per file either — one logical unit of work per commit.
- **Update the plan.** Mark tasks as completed in `02-plan.md` as you go. On re-invocation, check the plan to see what's already done.
- **No scope creep.** Do not refactor adjacent code, fix unrelated bugs, or add features beyond the story. Note discoveries in the implementation report.

## Process

### Step 1: Read the Plan and Context

Read these files:
1. `.artifacts/implement/{issue-key}/02-plan.md` (implementation plan)
2. `.artifacts/implement/{issue-key}/01-context.md` (story context and validation profile)
3. `.artifacts/implement/{issue-key}/testplan.md` (story-scoped testplan, if exists)
4. The project's `AGENTS.md` and/or `CLAUDE.md` (coding conventions)

If the plan doesn't exist, tell the user that `/plan` should be run first.

### Step 2: Refresh Dependency Status

Read and follow `../../_shared/recipes/refresh-dependencies.md` with:

| Parameter | Value |
|-----------|-------|
| CONTEXT_FILE | `.artifacts/implement/{issue-key}/01-context.md` |

After the refresh, note which dependencies have Merged = **Unknown** or
Merged = **No**. These are used for task-level prerequisite checks in
Step 4.

### Step 3: Determine Starting Point

Check the plan for task completion status:
- Tasks with **Status:** `Done` are complete — skip them
- The first task with **Status:** `Pending` is where to start
- On first invocation, all tasks will be Pending — start with Task 1

Read the `## Branch` section of `02-plan.md` to get the planned branch
name and Local Base. Then check the current branch:

```bash
git branch --show-current
```

**Recover an interrupted task before changing branches or syncing.** If
`.artifacts/implement/{issue-key}/.task-checkpoint` does not exist, follow
normal branch setup below. Otherwise, read the checkpoint as data and
verify all of the following before deleting it or resuming work:

- The recorded task number and title identify exactly one task in
  `02-plan.md`. The recorded parent and tree are full Git object IDs
  resolving to a commit and a tree, respectively.
- The recorded branch matches both the plan and the current branch.
  Detached HEAD is not a match.
- `git status` succeeds and shows no in-progress merge, rebase,
  cherry-pick, revert, or unresolved conflicts.

On a failed check, unreadable or malformed record, or ambiguous match,
stop and report the blocker; preserve the checkpoint and user changes.
If the matching task is `Done`, verify the checkpoint's `sync_commit`
field before removing it: the field must be present exactly once (not
duplicated or ambiguous) and non-empty. Verify it is exactly one full
canonical commit object ID for the current repository by running
`git rev-parse --verify --end-of-options "${sync_commit}^{commit}"`;
the command must succeed and return the exact stored value — if the
output differs, the stored value is an abbreviated ID, a ref name, a
tag, or a non-commit object, and must be rejected. Then run
`git merge-base --is-ancestor {sync_commit} HEAD` to confirm the task
commit is still reachable from the current branch. If the ancestry
check succeeds (exit 0), remove the checkpoint and continue with
normal branch setup. If the ancestry check reports non-ancestor
(exit 1), preserve the checkpoint and stop for user confirmation —
the task commit is no longer on the branch. If either command errors
or the `sync_commit` field is missing, ambiguous, empty, or not a
valid full commit ID, preserve the checkpoint and stop for user
confirmation; do not treat a check error as proof of absence or
presence. Ancestry verification confirms reachability at this point;
it is not proof against later reverts. Older `Pending` checkpoints
without a `sync_commit` field retain their existing recovery path;
this ancestry check applies only to the `Done` cleanup route.
Otherwise, it must be the first `Pending` task; stop
and keep the record if it is not. Honor both Step 4 pre-task gates before
resuming: a pending scope decision still routes to `/revise`, and an
unmet prerequisite still requires the confirmation specified in Step 4.

Run `git status --porcelain=v1 --untracked-files=normal` and stop if it
fails. Ignore `.artifacts/` paths for this status check, as in Step 3 of
`validate.md`. Use the checkpoint to distinguish two cases:

- **HEAD is still the recorded parent:** Verify that the index tree from
  `git write-tree` matches the recorded tree, that the reviewed task delta
  is still staged, and that there are no unstaged or untracked changes
  outside `.artifacts/`. If so, skip the remaining branch setup below
  and Steps 4a–4f; resume at Step 4g using the existing checkpoint. Do
  not rerun earlier task steps or rewrite the checkpoint.
- **HEAD has changed:** Verify that the implementation worktree is clean
  and HEAD is a single-parent commit with the recorded parent and tree.
  Inspect only the commit headers from `git cat-file -p HEAD` to count
  parents; verify the object IDs using `git rev-parse HEAD^ HEAD^{tree}`.
  If verified, record the full HEAD SHA and skip the remaining branch
  setup below and Steps 4a–4g; resume directly at Step 4h without asking
  for commit approval again or creating another commit.

If either case cannot be verified, stop and ask the user to confirm how
to proceed. Do not search for a similar commit, overwrite the checkpoint,
or redo the task. This includes history changed by a later sync or amend
when the exact parent/tree proof is no longer present.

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

# If branch doesn't exist at all — create from the fetched base:
git checkout -b {branch-name} origin/{local-base}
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
`.artifacts/implement/{issue-key}/publish-metadata.json`.

If no PR exists yet, rebase:

```bash
git rebase origin/{local-base}
```

If a PR already exists, merge instead — rebasing a branch with an
open PR requires a force-push, which orphans review comments and
disrupts reviewers:

```bash
git merge origin/{local-base}
```

If conflicts occur during either operation, follow the same conflict
handling as Step 4h (stop, show conflicts, offer to resolve, proceed
only with user approval).

Verify the starting point:

```bash
git log --oneline -5
```

### Step 4: Execute Tasks

Before starting any task:

1. Check `02-plan.md` for a `## Pending Scope Decision` section. If
   found, stop and recommend `/revise`.

2. **Prerequisite dependency gate.** For each dependency in the
   `01-context.md` Dependencies table with Merged = **Unknown** or
   Merged = **No**, check whether the current task references that
   dependency's issue key (in the task's description, Files, What, Why,
   or commit-message fields).

   - **Match found (prerequisite):** pause and ask the user whether to
     proceed. The dependency's code may not be on the target branch yet,
     so the task may be working against APIs or types that are
     unavailable.
   - **No match (advisory):** warn once at the start of `/code` that
     advisory dependencies are unresolved, then continue. Do not repeat
     the warning for each task.

For each task in the plan, follow this cycle. **The ordering is
intentional and must be followed: tests before implementation.** Write
the tests first, verify they fail for the right reason (the production
code doesn't exist yet), then write the implementation that makes them
pass. Do not write the implementation first and add tests after — that
inverts the discipline and allows implementation details to shape the
tests rather than the behavioral contract. If a task's Files section
lists both test files and implementation files, always create or modify
the test files before the implementation files.

#### 4a: Read Affected Files

Before making any changes, read:
- Every file listed in the task's "Files" section
- Existing test files in the same package (to match patterns)
- Any interfaces or types referenced by the task

#### 4b: Write Tests FIRST

Write tests that define the behavioral contracts for this task:

1. **Identify contracts:** What observable behaviors does this change introduce
   or modify? Each behavior is a test case.
2. **Write test cases:** Use the project's test framework and conventions
   (from the validation profile and neighboring tests).
3. **Cover behavioral paths:** For each public function, test every
   meaningful input class that produces distinct observable behavior. This
   includes success paths, error paths, and edge cases.
4. **Mock only external dependencies.** Use the project's mocking framework
   for external services, databases, or APIs. Do not mock internal logic.
5. **For integration tests:** Use the project's existing test harness and
   helpers. Integration tests exercise real component interactions.
6. **Name tests after the contract they validate,** not after bugs
   discovered during development.

#### 4c: Write Implementation (after tests exist)

Write the production code that makes the tests from 4b pass:

1. Follow existing code patterns in the package
2. Match naming conventions, error handling style, and documentation patterns
3. If the task involves modifying generated code (e.g., OpenAPI specs),
   modify the source specification and run the generation command
4. Keep changes focused on what the task describes
5. **Comments must earn their place.** Default to writing no comments
   unless the project's lint or style conventions require doc comments
   on exported symbols — in that case write the minimal comment that
   satisfies the convention without restating the signature. Add a
   comment only when the *why* is non-obvious — a hidden constraint,
   a subtle invariant, a workaround for a specific bug, behavior that
   would surprise a reader. If removing the comment wouldn't confuse a
   future reader, don't write it. A function named `createUser` that
   returns a `User` does not need a doc comment restating that; a
   3-line helper whose body is a single assignment does not need a
   comment explaining the assignment.

   **Journey narration anti-patterns** — never include these:
   - Referencing a prior architecture ("extracted from the monolithic X",
     "moved from the old Y")
   - Citing design documents, section numbers, or ticket IDs
     ("per §4.1 of the design", "as specified in EDM-1234")
   - Embedding verification notes ("verified by inspection of X",
     "confirmed to match the design's table")
   - Counting or enumerating methods/fields as proof of completeness
     ("covers the 12 methods defined in the old X")
   - Explaining why something is *here* rather than *there* in terms
     of a refactoring that produced the current layout

   **Coupling anti-patterns** — never include these:
   - Cross-referencing private/internal functions from public doc
     comments ("see applyOverridesOnTop"). Public API docs must stand
     alone; they must not send the reader into implementation internals
   - Documenting who calls a function or consumes an event ("used by
     the lifecycle APIs", "consumed by the fan-out task"). Callers
     change; the comment rots. Document the contract, not the call graph
   - Repeating the same explanation at every call site. If multiple
     functions share the same mechanism (e.g., version-based arbitration),
     document it once on the mechanism and reference it briefly — do not
     paste the full explanation into every caller's doc comment

   A reader who never saw the prior code or the design document must
   find every comment useful. A comment that merely restates the
   function signature, narrates the development history, or couples
   documentation to the current call graph is a defect, not documentation.

#### 4d: Run Tests

Look up the test commands from the **Pre-PR Checks** section of
`01-context.md`. Each entry has a purpose label (e.g., "unit test",
"integration test"). Match the label to the type of tests you wrote:

1. Run the unit test command for the specific package first (fast feedback)
2. If integration tests were written, run the integration test command

Run each test command as a separate invocation — do not chain commands.
Fix any failures before proceeding.

If a test failure is ambiguous, use diagnostic failure routing (see below).

#### 4e: Lint and Format

Before committing, run the fast quality checks on the files changed by
this task. Look up the lint and format commands from the **Pre-PR Checks**
section of `01-context.md` (entries labeled "lint", "format", "vet", or
similar).

Run them scoped to the affected files or packages where possible. Fix
any issues before committing — formatting and lint errors should be
part of the task's commit, not a separate cleanup commit later.

If the lint tool reports errors and all error locations are in files
you did not modify in this task, the errors are from pre-existing code
or downstream callers not yet updated after an interface change — skip
the lint for this commit and note the skip in the implementation report
(Deviations section). If errors appear in files you changed, fix them
before committing. The full validation suite in `/validate` will catch
any remaining issues once all tasks are complete and the code compiles.

Do not run the full validation suite here — save expensive checks
(full test suite, coverage analysis, integration tests) for `/validate`.

#### 4f: Code Review

Stage the task's changes first:

```bash
git add {specific files}
```

**Pin the snapshot before review.** Before running any review gate,
capture the exact state to be certified:

```bash
git rev-parse HEAD          # reviewed_parent
git write-tree              # reviewed_tree
git branch --show-current   # must match plan branch
```

Stop on any capture or command error; report and preserve staged work.
Verify the branch matches the plan and the task matches the current
task number. The review below uses the frozen diff
`git diff {reviewed_parent} {reviewed_tree}` so its acceptance
certifies this immutable pair, independent of subsequent live staging.

Run the self-review gate on the pinned snapshot.

Read and follow `../../_shared/recipes/self-review-gate.md` with these
parameters:

| Parameter | Value |
|-----------|-------|
| DIFF_COMMAND | `git diff {reviewed_parent} {reviewed_tree}` |
| MAX_ROUNDS | `1` |
| CONTEXT_FILES | `.artifacts/implement/{issue-key}/01-context.md`, `.artifacts/implement/{issue-key}/02-plan.md` (if they exist) |
| SUPPLEMENTARY_CRITERIA | None |

For this gate and every re-review in Step 4f, a review tool is suitable
only if it can review the pinned snapshot. A tool that only examines
live files or the live index cannot clear this gate; use the recipe's
subagent or inline review for the pinned diff instead. For file context,
read the versions in `reviewed_tree` (or `reviewed_parent` for a
deleted file), not the live worktree. Run any additional
repository-required checks as well. On a failed diff or file read, stop
and report the blocker.

If the gate reports FLAG (unfixed CRITICAL or HIGH findings), stop and
present the findings to the user before committing.

If the gate made code fixes, its internal re-review of the original
frozen diff cannot certify the new state. Regardless of the gate's
re-review result when fixes were made: re-run the task-scoped tests
(Step 4d) and fast quality checks (Step 4e) to verify the fixes; if
any check modified files (e.g. a formatter), re-run the task-scoped
tests to confirm the final state passes. Once the required checks pass
and all mutating operations finish, stage only the intended final task
edits — including any formatter
changes to those files — and verify the staged bytes are the tested
version (no worktree-vs-index delta for those files). Capture a new
pair:

```bash
git write-tree              # new reviewed_tree (HEAD unchanged)
```

Update `reviewed_tree` to the new value and re-run the self-review gate
with `DIFF_COMMAND` = `git diff {reviewed_parent} {reviewed_tree}`.
This final pass must accept the entire new frozen snapshot with no
fixes (no-drift requirement). If the final pass reports FLAG or makes
further edits, stop and report the blocker; do not loop beyond the
existing fix bound. Note any dismissed findings in the implementation
report (Discoveries section) so there is a paper trail. If a
self-review fix touches files or interfaces outside the baseline, run
the scope baseline comparison below before applying the expanded fix.

**Scope baseline comparison:**

After the self-review gate passes, if `02-plan.md` has a Scope Baseline
section, compare this task's actual changes against it. (Plans without
a Scope Baseline skip this — deviation rules still apply.) Check
whether changes cross the Expected Delivery Boundaries or touch
interfaces outside the baseline. Classify unanticipated changes per
`guidelines.md` (required prerequisite, correction, or unrelated
preference). Small cohesive changes within boundaries proceed normally.

If material drift is found, **record and pause**: append a `## Pending
Scope Decision` section to `02-plan.md` with the delta, necessity, and
options (keep/extract/defer). Do not commit, write reports, or read
`completion.md`. The user routes to `/revise` for resolution (see
`revise.md` for the canonical lifecycle: approve/decline clears the
section; extraction retains it until the prerequisite merges).

**Test plan reconciliation (if story-scoped testplan exists):**

After the self-review gate passes, check whether this task has TC IDs
mapped to it in the Test Plan Coverage matrix of `02-plan.md`.

**Testplan source authority:** If `testplan.md` contains
`Freshness: unresolved-source`, the source could not be checked
during ingest. Skip TC reconciliation entirely — do not block
commits on coverage for an unresolved testplan. AC-based work
proceeds normally.

If `testplan.md` contains `Freshness: unverified` (or the legacy
bold form `**Freshness:**
unverified`), the testplan was retained from a prior ingest and its
source could not be re-checked. TC reconciliation for this retained
plan requires the user's explicit confirmed status in `02-plan.md`
with a SHA-256 binding. Compute the current story-scoped testplan
SHA-256 (`sha256sum .artifacts/implement/{issue-key}/testplan.md`)
and compare against the recorded hash. If the hash differs, the
confirmation is stale — treat as unconfirmed and defer TC
reconciliation. Missing SHA-256 binding is treated as unconfirmed.
An unconfirmed retained TC does not block AC-based work or existing
tests.

**Source-Discovery: unresolved check (independent, first):** If
`testplan.md` contains a `Source-Discovery: unresolved` marker,
skip mandatory TC reconciliation entirely — all TCs from an
unresolved-source plan are provisional regardless of Freshness
marker or user confirmation. Report them as provisional coverage.
Ordinary AC-based coding and existing tests continue; `/validate`
blocks `Overall: PASS` until source discovery is resolved.

If `testplan.md` does NOT contain a `Freshness: unverified` or
`**Freshness:** unverified` marker (the plan was freshly ingested
from an authoritative source), its TCs are authoritative — reconcile them directly without requiring
user confirmation or SHA-256 binding. A stale confirmation hash
from a prior retained plan does not invalidate a freshly ingested
authoritative source.

Verify each mapped TC ID before proceeding to commit:

0. **Retained testplans only (Freshness: unverified with user
   confirmation):** For each mapped TC ID, verify it appears in the
   plan's confirmed TC list (the list recorded when the user confirmed
   TC coverage). If a mapped TC is not in the confirmed list, treat
   it as unconfirmed — do not require coverage for that TC, report it
   as provisional. **For authoritative testplans** (freshly ingested,
   no Freshness: unverified marker), all TCs are inherently confirmed
   — skip this check. Skip unconfirmed TCs in the steps below.
1. For each confirmed mapped TC ID, locate its entry in `testplan.md`. If a
   mapped TC ID does not exist in the testplan, stop and report the
   inconsistency — the plan references a test case that the testplan
   does not contain. Read the full test case entry (the Preconditions,
   Steps, and Expected Results sections). If any of these sections is
   missing, stop and report the testplan as malformed — do not attempt
   to reconcile against an incomplete test case.
2. Verify that a test exists (written in Step 4b or a prior task)
   whose assertions validate the Expected Results described in the
   test case. The match is behavioral, not textual — the test must
   exercise the described scenario and assert the described outcomes.
   The test may use project-specific assertion mechanisms (e.g.,
   Eventually/Consistently in Ginkgo, polling in pytest).
3. If a TC ID mapped to this task has no corresponding test with
   sufficient assertion depth, write the missing test (Step 4b), run
   it (Step 4d), run the fast quality checks (Step 4e); if any check
   modified files, re-run Step 4d (same sequencing as the gate-fix
   path above). Once the required checks pass and all mutating
   operations finish, stage only the intended final task edits — new
   tests and any formatter changes to
   already-staged task files — and verify the staged bytes match the
   tested version (same worktree-vs-index check as the gate-fix
   path). Repeat the pinned snapshot review above for the entire new
   staged diff, including the same handling if review makes fixes,
   and re-check the mapped TC IDs.

This is a hard gate — the task cannot proceed to commit until every
**authoritative or effectively confirmed** mapped TC ID has coverage.
Unconfirmed TCs (from an unverified testplan without per-TC user
confirmation and SHA-256 binding) are provisional — report them but
do not block the commit on their coverage. A TC ID may be treated as
N/A only if the plan's Test Plan Coverage matrix already marks it N/A
with a non-empty rationale. A TC ID marked `Qualification gate` in
the plan is external validation evidence — it does not require a test
in the implementation and is not counted toward the coverage gate. A
TC ID marked `Manual verification` in the plan requires human
verification — it does not require an automated test and is not
counted toward the coverage gate; the procedure and evidence remain
visible in the validation report. The code phase must not invent N/A,
qualification-gate, or manual-verification exemptions that the plan
did not authorize. The testplan is a floor, not a ceiling: tests discovered
through TDD that are not tied to any TC ID are expected and
encouraged.

If no story-scoped testplan exists and `02-plan.md` has no Test Plan
Coverage section, skip this check. However, if `02-plan.md` has TC
mappings but `testplan.md` is missing, unreadable, or malformed (no
parseable TC IDs), stop and report the inconsistency — the plan
references a testplan that the code phase cannot use.

**Post-review drift check.** After all review gates in this step pass,
verify that the pinned pair has not drifted: `git rev-parse HEAD` must
equal `reviewed_parent`, `git write-tree` must equal `reviewed_tree`,
and `git branch --show-current` must equal the captured active branch.
On mismatch or command error, stop, report, and preserve staged work;
require re-review of the new state. The
`reviewed_parent`, `reviewed_tree`, and verified branch are passed to
Step 4g as the accepted proof for this task.

#### 4g: Commit

Determine which path applies before referencing review state:

**Fresh task (no checkpoint from Step 3).**

The `reviewed_parent`, `reviewed_tree`, and verified branch from
Step 4f are the accepted proof for this task. If approval is required,
request it and wait before proceeding. If approval is denied or remains
pending, stop and leave the task `Pending`.

After approval, verify the state has not changed: run
`git rev-parse HEAD` and `git write-tree` and confirm they equal
`reviewed_parent` and `reviewed_tree` respectively; confirm the current
branch matches the plan. If any value differs, the staged content is
not the content that was reviewed: stop, leave the task `Pending`,
preserve the user's working-tree changes, and require the new staged
diff to go through Step 4f review (and renewed approval when required)
before retrying. Do not silently re-stage, unstage, substitute a
different snapshot, or create a checkpoint for the unreviewed state.

Atomically write a checkpoint to
`.artifacts/implement/{issue-key}/.task-checkpoint` with these fields,
using the `reviewed_parent` and `reviewed_tree` values from Step 4f
(never fresh reads from the live index):

```text
task: {task-number}: {task-title}
branch: {branch-name}
parent: {reviewed_parent}
tree: {reviewed_tree}
```

Re-read the checkpoint and verify the fields match the accepted Step 4f
values. Stop on any failed check or write; do not replace an existing
checkpoint.

**Staged resume (checkpoint exists from Step 3).**

Step 3 already verified the checkpoint and skipped Steps 4a–4f; the
checkpoint is the only proof for this task. If approval is required,
request it and wait. After approval, repeat the Step 3 staged-state
checks including branch verification: `git rev-parse HEAD` must equal
the checkpoint `parent`, `git write-tree` must equal the checkpoint
`tree`, and the current branch must match the checkpoint `branch`. On
mismatch, leave the task `Pending`, preserve the checkpoint and user
changes, and require the new staged diff to go through Step 4f review
and renewed approval; do not auto-stage, replace the checkpoint, or
restart without asking. If the existing checkpoint differs from the
expected state, stop and ask the user before any restart.

**Both paths — final pre-commit check.**

Immediately before attempting the commit, verify that
`git rev-parse HEAD` equals the checkpoint `parent`, `git write-tree`
equals the checkpoint `tree`, and the current branch matches the
checkpoint `branch`. This check applies on every attempt, including
each retry. On mismatch, leave the task `Pending`, preserve the
checkpoint and user changes, and require the new staged diff to go
through Step 4f review and renewed approval before retrying. No commit
on errors or mismatch; no auto-restaging or replacing an existing
checkpoint; no lost user changes. A changed snapshot requires
deliberate re-review and fresh approval where needed. Then create the
commit:

```bash
git commit -m "{issue-key}: {task description}"
```

Follow the commit format from the **Commit Format** section of
`01-context.md` (typically `{issue-key}: {description}`). The commit
message must:
- Use the discovered format
- Describe what the code does, not the development journey. Do not
  reference bugs introduced and fixed during the same session or
  abandoned approaches that never shipped
- Be independently meaningful (someone reading `git log` should understand
  what this commit does)

If the commit command fails, diagnose the error and keep the task
`Pending`. Retry only after re-verifying the unchanged checkpoint and
the final pre-commit check, and honor the approval requirement before
each attempt. If a hook or fix changes the index or branch state, stop
and report the mismatch for user review; do not overwrite the
checkpoint or retry with unreviewed changes.

Before proceeding to Step 4h, verify that the new HEAD satisfies the
single-parent and tree checks from Step 3 and record its full SHA. If
verification fails, stop with the task `Pending` and the checkpoint
intact. Staging the changes does not satisfy this step.

#### 4h: Sync with Base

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

Then, regardless of topology:

```bash
git fetch origin
```

If the fetch fails (network issues), warn the user and continue — the
sync is best-effort during development. Staleness will be caught during
`/validate`.

Check whether new commits exist on the base branch:

```bash
git rev-list --count HEAD..origin/{local-base}
```

If the count command fails, report the error and stop. Do not infer the
base is current from missing output.

If the count is 0, skip the base update. For a task not resumed from a
checkpoint, proceed directly to Step 4i. For a resumed task, re-run the
task's tests on current HEAD before proceeding.

If new commits exist, sync the branch with the base. Check whether a
PR has already been created by looking for
`.artifacts/implement/{issue-key}/publish-metadata.json`.

**If no PR exists yet** (pre-publish), rebase:

```bash
git rebase origin/{local-base}
```

**If a PR already exists** (post-publish), merge instead — rebasing a
branch with an open PR requires a force-push, which orphans review
comments and disrupts reviewers:

```bash
git merge origin/{local-base}
```

If the operation applies cleanly, re-run the task's tests to confirm
the committed work still passes against the updated base. If tests
fail, diagnose using the failure routing in Step 5.

**If there are conflicts:**

1. Stop and report the conflicting files to the user
2. Show the conflict markers so the user can see what's colliding
3. Offer to resolve the conflicts — describe what you would do
4. Proceed only after the user approves the resolution (or resolves it
   themselves)
5. After resolution, run `git rebase --continue` or commit the merge
   resolution as appropriate, then re-run the task's tests

For any task resumed from a checkpoint, proceed to Step 4i only after the
task's tests pass on current HEAD. If the tests fail or are interrupted,
leave the task `Pending` and keep the checkpoint. Use Step 5 to diagnose
failures.

#### 4i: Update Plan

**Record post-sync commit.** Before changing the task status, verify
that the original task, branch, parent and tree fields still match the
checkpoint verified for this task. Capture the full current post-sync
commit ID on the verified branch after Step 4h completes, using
`git rev-parse --verify HEAD^{commit}`. If the matching checkpoint has
no `sync_commit`, add it by atomically replacing the record without
changing the original proof fields. If it already has exactly one valid
`sync_commit` equal to that HEAD, reuse it unchanged: a previous run
may have stopped before writing `Done`. On duplicate, invalid, or
different values, stop and preserve the record rather than overwriting
it. Re-read the record and confirm all original fields, exactly one
matching `sync_commit`, and unchanged HEAD and branch before marking
the task `Done`. On any failed check or write, report and keep the task
`Pending` and checkpoint intact.

Mark the task as completed in `02-plan.md`:
- Change `Pending` to `Done`

Re-read `02-plan.md` and verify the matching task is now `Done`. Keep
the checkpoint on any failure. Only after confirming the write, remove
the checkpoint for that task; if interrupted before removal, Step 3
verifies the `sync_commit` ancestry before retiring a `Done`
checkpoint.

Update the status immediately after each task, not in bulk at the end.
This is the checkpoint that allows the session to resume correctly if
interrupted — if status updates are batched and the session breaks
before the batch, re-invocation will redo completed work.

### Step 5: Diagnostic Failure Routing

When tests fail, diagnose **where** the problem is before fixing:

| Diagnosis | Symptom | Action |
|-----------|---------|--------|
| **Test is wrong** | Test asserts implementation details, or the assertion doesn't match the contract | Fix the test |
| **Implementation is wrong** | Code doesn't satisfy the behavioral contract | Fix the implementation |
| **Plan was wrong** | Interface design is flawed, approach doesn't work | Update the plan, note the deviation, flag to user if significant |
| **Existing code has a bug** | Pre-existing issue revealed by new tests | Note in implementation report — do not fix unless it blocks the story |
| **Environment issue** | Test infrastructure unavailable, missing dependency | Report to user — this is not a code problem |

### Step 6: Deviation Rules

During implementation, you may encounter unexpected situations:

| Situation | Action | Approval |
|-----------|--------|----------|
| Minor bug in adjacent code that blocks the story | Fix it, add a test, commit separately, note in report | Auto |
| Missing input validation at a public API boundary | Add it, add a test, commit separately, note in report | Auto |
| Architectural question (new package, schema change, breaking API) | **Stop and ask the user** | Required |
| Story guidance contradicts current codebase state | **Stop and ask the user** | Required |
| Implementation is significantly simpler than planned | Note in report, continue | Auto |
| Implementation is significantly more complex than planned | **Stop and ask the user** — the story may need re-scoping | Required |
| Material scope expansion (baseline comparison) | **Record and pause** per Step 4f scope baseline comparison. Do not bypass via commit, validate, or publish. | Required |

### Step 7: Write Reports

After all tasks are complete (or if interrupted), write:

**Test report** (`.artifacts/implement/{issue-key}/03-test-report.md`):

```markdown
# Test Report — {issue-key}

## Unit Tests Written

| Test File | Tests | Contracts Covered |
|-----------|-------|-------------------|
| {path} | {count} | {brief description} |

## Integration Tests Written

| Test File | Tests | Interactions Covered |
|-----------|-------|----------------------|
| {path} | {count} | {brief description} |

{If no integration tests: "No integration tests written — story does not
 touch component interactions."}

## Test Plan Reconciliation

{Include only if story-scoped testplan exists. Omit entirely otherwise.}

| TC ID | Title | Outcome | Notes |
|-------|-------|---------|-------|
| TC-FR1-01 | {title} | verified | Test existed, assertions matched |
| TC-FR1-02 | {title} | written | Test added during task execution |
| TC-NFR1-01 | {title} | N/A | See Deviations from Plan |

{Every TC ID mapped to a task in the Test Plan Coverage matrix must
 appear exactly once. Outcome values:
 - verified: test existed and had sufficient assertion depth
 - written: test was written to satisfy this TC ID
 - strengthened: test existed but lacked assertions; added them
 - N/A: test case marked inapplicable in the plan's Test Plan Coverage
   matrix with a non-empty rationale (explain in Notes and in
   Deviations from Plan — code phase cannot invent N/A exemptions)}

## Coverage Notes

{Qualitative assessment of what behavioral paths are covered and any
 known gaps.}
```

**Implementation report** (`.artifacts/implement/{issue-key}/04-impl-report.md`):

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

{Any deviations from the original plan, with rationale.
 If none: "No deviations from the implementation plan."}

## Discoveries

{Anything notable found during implementation that doesn't affect this
 story but may be relevant to the team. E.g., adjacent bugs, tech debt,
 missing test coverage in existing code.
 If none: "No notable discoveries."}

## Status

{Complete / Incomplete — if incomplete, note which tasks remain and why.}
```

## Output

- Test files in the source repo (on the feature branch)
- Production code in the source repo (on the feature branch)
- Incremental commits (following the project's commit format)
- `.artifacts/implement/{issue-key}/02-plan.md` (updated with task status)
- `.artifacts/implement/{issue-key}/03-test-report.md`
- `.artifacts/implement/{issue-key}/04-impl-report.md`

## When This Phase Is Done

Report your results:
- Tasks completed and their commits
- Tests written (unit and integration) with contract coverage summary
- Any deviations from the plan
- Any discoveries
- Overall implementation status

Then return to the invoking workflow router for completion guidance.
