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

Keep external qualification gates visible in the implementation
handoff. Implement locally automatable scenarios from the plan and
record external evidence separately under the corresponding gate ID.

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

- The task, branch, parent and tree fields each occur exactly once and
  are non-empty. The recorded task number and title identify exactly one
  task in `02-plan.md`. The recorded parent and tree are full Git object
  IDs resolving to a commit and a tree, respectively.
- The recorded branch matches both the plan and the current branch.
  Detached HEAD is not a match.
- `git status` succeeds and shows no in-progress merge, rebase,
  cherry-pick, revert, or unresolved conflicts.

On a failed check, unreadable or malformed record, or ambiguous match,
stop and report the blocker; preserve the checkpoint and user changes.
If `test_selection` is present, it must occur once and satisfy the JSON
schema in Step 4h. Its absence is allowed for older checkpoints, including
`Done` cleanup. Do not apply the `Pending` test gate to a `Done` task.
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
it is not proof against later reverts. This ancestry check applies only
to the `Done` cleanup route; `Pending` recovery requires exact HEAD below.
Otherwise, it must be the first `Pending` task; stop
and keep the record if it is not. Honor both Step 4 pre-task gates before
resuming: a pending scope decision still routes to `/revise`, and an
unmet prerequisite still requires the confirmation specified in Step 4.

Run `git status --porcelain=v1 --untracked-files=normal
--ignore-submodules=none` and stop if it fails. Ignore `.artifacts/` paths
for this status check, as in Step 3 of `validate.md`.

**Pending post-sync recovery:** If `sync_commit` is present, it must occur
exactly once, be non-empty, and resolve to exactly the stored full canonical
commit ID using the same `rev-parse` check as the `Done` route. Require a
clean implementation worktree, the matching task still `Pending`, the same
planned and checkpoint branch, and current HEAD exactly equal to that ID.
If `test_selection` is present, require exactly one valid selection under
Step 4h. If it is absent, recover only if HEAD is the exact original task
commit: inspect its headers to require exactly one parent, then verify
`git rev-parse HEAD^ HEAD^{tree}` equals the recorded parent and tree. On
any command error or mismatch, stop and preserve the checkpoint; matching
`sync_commit` alone does not prove a post-update legacy record.

For that exact original commit, establish the Step 4h pre-sync selection
from the verified task delta and original guidance without running tests.
If the selection or its scope cannot be proven, stop. Re-read the checkpoint
and confirm the record is unchanged, the task is still `Pending`, and the
branch, clean worktree and HEAD still match. Only then atomically add
`test_selection`, using a same-directory temporary file and rename without
changing any existing field; re-read and verify the complete record and
state before proceeding. On any failed check or write, preserve the
original proof and stop.

Duplicates, malformed fields, command errors, or any mismatch also stop.
Do not use the `Done` ancestry rule here. Skip branch setup, Steps 4a–4g
and the sync operation: resume at Step 4h's **Post-sync test gate** without
committing or syncing again. If interrupted before `sync_commit` was safely
recorded, do not infer it from a similar commit.

For a `Pending` checkpoint without `sync_commit`, retain the pre-sync
recovery below. A saved selection without `sync_commit` is incomplete proof:
stop and preserve it. Use the checkpoint to distinguish two cases:

- **HEAD is still the recorded parent:** Verify that the index tree from
  `git write-tree` matches the recorded tree, that the reviewed task delta
  is still staged, and that there are no unstaged or untracked changes
  outside `.artifacts/`. If so, skip the remaining branch setup below
  and Steps 4a–4f; resume at Step 4g using the existing checkpoint. Do
  not redo implementation or rewrite the checkpoint. Step 4g may re-run
  selected tests solely to recover missing test evidence.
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

**Select tests:** Use the task's added or modified tests and affected
packages, the task plan, the **Pre-PR Checks** in `01-context.md`, and
applicable project test instructions and declared targets. Match each
command's purpose label (e.g., "unit test", "integration test") to the
tests written for the task. Use this same selection rule on resume:

1. Run the unit test command for the specific package first (fast feedback)
2. If integration tests were written and the project already declares a
   focused integration target covering the task's tests, run that target
   for feedback. Consult existing project instructions or build targets if
   needed; do not invent a target. Otherwise leave integration execution to
   `/validate`.

If the test scope or a command cannot be established, or it is unclear
whether an applicable focused target exists, stop and report the uncertainty;
do not treat it as an empty selection or silently omit a target. A known
absence of an applicable target defers integration to `/validate` as above.
Run each selected command as a separate invocation — do not chain commands.
On failure or interruption, leave the task `Pending` and preserve user
changes; fix failures before proceeding.

**Test outputs and tested inputs.** For a test here or in Step 4h that emits
reports, use a repository-declared, supported report-output option to direct
them to a newly allocated private scratch directory outside the worktree only
when test selection, inputs and working directory remain equivalent. Do not
invent flags or environment settings. If no such option is available, run
normally.
Compare the worktree before and after each command, including untracked and
pre-existing dirty paths. In Step 4d, an attributable, in-scope change to
an intended task input is handled by the retest rule below; any other
unexpected write or uncertain origin stops the task `Pending` and is
reported. In Step 4h and staged checkpoint recovery, any change to the
verified snapshot or unexpected dirty state stops with the checkpoint intact.
Do not use ignore rules to hide output, change those rules, or delete or move
user files. Inspect known output paths even if ignored; the `.artifacts/`
exception is for workflow state, not arbitrary test reports. Absence from
Git status alone does not prove that a command wrote nothing there.

For each passing selected test, retain evidence of the task inputs and
selection actually tested, including file presence, bytes and modes for
relevant source, tests and configuration. Include staged, unstaged and
untracked task inputs; HEAD or the index alone is not sufficient. Compare
before and after the command. If a test changes its inputs, re-run affected
selected tests on the final inputs; stop if a stable tested state cannot be
established. Keep secret values out of the evidence.

If a test failure is ambiguous, use diagnostic failure routing (see below).

#### 4e: Lint and Format

Before committing, run the fast quality checks on the files changed by
this task. Look up the lint and format commands from the **Pre-PR Checks**
section of `01-context.md` (entries labeled "lint", "format", "vet", or
similar).

Run them scoped to the affected files or packages where possible. Fix
any issues before committing — formatting and lint errors should be
part of the task's commit, not a separate cleanup commit later.

After these checks, compare the actual task inputs with the last passing
Step 4d evidence. If inputs changed, re-run the affected selected tests on
the final inputs before review; apply the same selection rule and do not
silently narrow it, including when test configuration changes. If no
selected tests are affected and that can be established, do not invent
tests or run deferred integration. An empty overall selection cannot satisfy
the required unit test; stop `Pending` if that selection is missing or
uncertain. If inputs are unchanged, including a no-op formatter, do not add
a test run. Apply this comparison after any later check that changes task
inputs too; stop `Pending` if the tested state or selection cannot be
established.

If the lint tool reports errors and all error locations are in files
you did not modify in this task, the errors are from pre-existing code
or downstream callers not yet updated after an interface change — skip
the lint for this commit and note the skip in the implementation report
(Deviations section). If errors appear in files you changed, fix them
before committing. The full validation suite in `/validate` will catch
any remaining issues once all tasks are complete and the code compiles.

Do not run the full validation suite here — save full test suites,
coverage analysis, and full integration tests for `/validate`.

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
Before review, verify the intended staged task bytes and other relevant
task inputs match the passing Step 4d evidence. If they changed, re-run
affected selected tests, stage the intended final inputs, and pin the new
snapshot before review, provided HEAD and branch remain unchanged. If
equivalence cannot be established or either changes, stop with the task
`Pending`; do not review or commit an untested snapshot.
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
any check actually changed task inputs since the last passing evidence,
re-run the affected selected tests. Once the required checks pass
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
mapped to it in the Test Plan Coverage matrix of `02-plan.md`. If it
does, verify each mapped TC ID before proceeding to commit:

1. For each mapped TC ID, locate its entry in `testplan.md`. If a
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
   it (Step 4d), run the fast quality checks (Step 4e); if a check
   actually changed task inputs since the last passing evidence, re-run
   the affected selected tests. Once the required checks pass and all mutating
   operations finish, stage only the intended final task edits — new
   tests and any formatter changes to
   already-staged task files — and verify the staged bytes match the
   tested version (same worktree-vs-index check as the gate-fix
   path). Repeat the pinned snapshot review above for the entire new
   staged diff, including the same handling if review makes fixes,
   and re-check the mapped TC IDs.

This is a hard gate — the task cannot proceed to commit until every
mapped TC ID has coverage. A TC ID may be treated as N/A only if the
plan's Test Plan Coverage matrix already marks it N/A with a non-empty
rationale — the code phase must not invent N/A exemptions that the
plan did not authorize. The testplan is a floor, not a ceiling: tests
discovered through TDD that are not tied to any TC ID are expected
and encouraged.

If no story-scoped testplan exists and `02-plan.md` has no Test Plan
Coverage section, skip this check. However, if `02-plan.md` has TC
mappings but `testplan.md` is missing, unreadable, or malformed (no
parseable TC IDs), stop and report the inconsistency — the plan
references a testplan that the code phase cannot use.

**Post-review drift check.** After all review gates in this step pass,
verify that the pinned pair has not drifted: `git rev-parse HEAD` must
equal `reviewed_parent`, `git write-tree` must equal `reviewed_tree`,
and `git branch --show-current` must equal the captured active branch.
Also verify the reviewed task inputs still match the passing test evidence.
On mismatch or command error, stop, report, and preserve staged work;
require any affected Step 4d tests on the final inputs and re-review of the
new state before committing. The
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
branch matches the plan and the task inputs still match the passing test
evidence. If any value differs, the reviewed or tested state no longer
matches: stop, leave the task `Pending`, preserve the user's work, and
require the needed Step 4d reruns and Step 4f review (and renewed approval
when required) before retrying. Do not silently re-stage, unstage, substitute
a different snapshot, or create a checkpoint for the unreviewed state.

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
If passing tests for the checkpoint's exact task inputs cannot be
established, re-derive the Step 4d selection from the verified checkpoint
parent/tree task delta and applicable project guidance. Run those selected
tests on the staged worktree to re-establish evidence, using Step 4d's
output rule. Before and after each test, require the checkpoint fields,
branch, HEAD and index tree to remain unchanged, with no unstaged or
untracked changes outside `.artifacts/`. If selection, test results or the
unchanged state cannot be established, stop `Pending` and keep the original
checkpoint; do not infer coverage from the recorded tree, auto-stage, or
replace the checkpoint. The existing review still applies only to that
unchanged tree; any change requires re-review and renewed approval as above.

**Both paths — final pre-commit check.**

Immediately before attempting the commit, verify that
`git rev-parse HEAD` equals the checkpoint `parent`, `git write-tree`
equals the checkpoint `tree`, and the current branch matches the
checkpoint `branch`; also verify the task inputs match passing test
evidence. This check applies on every attempt, including each retry. On
mismatch or unavailable test evidence, leave the task `Pending`, preserve
the checkpoint and user changes, and require the new staged diff to go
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

If the count command fails, report the error and stop with the task
`Pending` and checkpoint intact. Do not infer the base is current from
missing output. If updates are needed, run `git rev-parse --verify
origin/{local-base}^{commit}` to capture a full `sync_base` SHA and stop on
error; verify that SHA is an ancestor after the update.

If the count is 0, skip the base update. A task not resumed from a
checkpoint proceeds directly to Step 4i's **No-retest completion proof**;
do not collect a new test inventory or run another test here. For a resumed
task, establish the selection below, then proceed to **Record post-sync
proof** and the test gate without updating the base.

**Establish pre-sync selection.** When a retest is required, including
either Step 4g or Step 4h resume, inspect the verified checkpoint `parent`
and `tree` task delta (`git diff {parent} {tree}`), relevant snapshot
files, task plan, validation profile, and applicable project guidance and
targets. Use the Step 4d selection rule; do not use the aggregate base-sync
diff. Retain each selected command, working directory and its non-empty
test scope with evidence from the original snapshots sufficient to identify
the selected tests. Record exact test identities or repository-declared
selectors with evidence establishing the non-empty set they select. Also
retain whether integration was selected, deferred, or not applicable. This
selection step does not execute tests. If selection, scope or applicability
cannot be established, stop with the task `Pending` and the checkpoint
intact. Do not invent an empty selection or silently drop a target.
Integration genuinely deferred under Step 4d remains pending `/validate`,
not passed.

If new commits exist, establish that selection before updating the base,
then sync the branch with the base. Check whether a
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

If the operation applies cleanly, proceed to **Record post-sync proof**.
On interruption or an error other than conflicts, stop, report the error,
and leave the task `Pending` with the checkpoint intact.

**If there are conflicts:**

1. Stop and report the conflicting files to the user
2. Show the conflict markers so the user can see what's colliding
3. Offer to resolve the conflicts — describe what you would do
4. Proceed only after the user approves the resolution (or resolves it
   themselves)
5. After resolution, run `git rebase --continue` or commit the merge
   resolution as appropriate. Once the operation completes, proceed to
   **Record post-sync proof**.

**Record post-sync proof.** Before running any post-sync test or test
discovery command, verify the checkpoint still has exactly the original
task, branch, parent and tree fields, the task is still `Pending`, the
current branch matches, no Git operation is in progress, and the
implementation worktree is clean (Step 3 rules). If the base was updated,
run `git merge-base --is-ancestor {sync_base} HEAD` and require exit 0; also
verify the completed sync retained the reviewed task changes or the
user-approved conflict resolution. If either cannot be established, stop.
If no update was needed, HEAD must still be the verified task commit from
Step 4g or Step 3. Capture the full canonical current commit with
`git rev-parse --verify HEAD^{commit}`. With neither new field already
present, atomically add both `sync_commit` and
`test_selection` to the checkpoint without changing the original fields:
write a temporary file in the same directory and rename it over the record.
Store `test_selection` as one JSON object on one line:

```text
test_selection: {"integration":"selected|deferred|not-applicable","checks":[{"kind":"unit|integration","command":"...","cwd":"...","scope":["..."],"evidence":["..."]}]}
sync_commit: {full-commit-id}
```

Use the actual integration state, commands, repository-root-relative working
directories, non-empty test scopes and original snapshot evidence established
above, not the placeholders. Evidence must identify the original snapshot
paths and definitions that establish each scope; verify it against the
checkpoint snapshots on recovery. Parse JSON as data with duplicate-key and type
checks; reject missing, invalid or ambiguous fields. Checks must include the
required unit tests and, when selected, focused integration tests; the
integration state must agree with the checks. Verify commands against the
project guidance before running them; never source the checkpoint as shell
code or store secret values. If the selection cannot be safely recorded,
stop. Re-read the record and verify every field, selection, branch,
clean worktree and unchanged HEAD before any post-sync test. A duplicate,
invalid, different or failed write/read stops with the task `Pending` and
the original proof retained. If interrupted before this proof is safely
written, Step 3 must not infer a post-sync commit.

**Post-sync test gate.** On a fresh or recovered path, validate the unique
canonical `sync_commit`, original proof fields and saved `test_selection`;
verify the task is still `Pending`, branch and clean worktree match, and HEAD
is exactly `sync_commit`. Missing, malformed or duplicate selection stops
at this gate; only Step 3's exact-original-commit path may reconstruct a
missing selection before reaching it.

Run every selected test on that current HEAD, never against the historical
snapshot. Prove each command still selects the saved scope. If a command is
unavailable or its scope changed, use a replacement only when the current
repository declares it and evidence proves it selects the same non-empty
tests as the saved original scope. Compare exact test identities or use
authoritative repository selector definitions proving the same test set; a
similar name, an assumption, or an empty run is not evidence. If equivalence
or execution cannot be established, stop with the task `Pending` and
checkpoint intact. For each command, verify branch, clean worktree and exact
HEAD before and after execution; require success and evidence that the
intended non-empty test scope actually ran. If any check fails, is
interrupted, runs no tests, or cannot prove its scope, stop and keep the
checkpoint; diagnose failures using Step 5. Apply Step 4d's test-output
isolation rule; an unexpected dirty worktree remains `Pending` and is
reported, even after a passing command. Do not repeat sync or commit on
recovery. Only after all selected tests pass on the verified HEAD proceed to
Step 4i.

#### 4i: Update Plan

Follow exactly one completion-proof branch: use **No-retest completion
proof** only when routed there from Step 4h; otherwise use **Retest
completion proof**. After that branch succeeds, mark the task `Done` below.

**No-retest completion proof.** Only a fresh task routed directly here by
Step 4h's zero-count path may use this branch. Verify the original task,
branch, parent and tree fields, `Pending` status, clean worktree, planned
branch and HEAD equal to the task commit verified in Step 4g. Verify the
task inputs and test selection still match the passing Step 4d evidence;
if they changed or cannot be verified, stop `Pending` and require affected
tests on the final inputs before completion. Capture the full canonical
HEAD as `sync_commit`. If `test_selection` is present, stop and preserve
the checkpoint. If `sync_commit` is absent, add it by
atomically replacing the checkpoint without changing the original fields;
if it occurs exactly once and equals HEAD, reuse it. Stop on invalid,
duplicate or different values. Re-read and verify the fields, exact HEAD
and branch before marking `Done`. No `test_selection` is required here.
An interrupted `Pending` checkpoint with only `sync_commit` follows Step
3's exact-original-commit check; if verified, it retests rather than using
this in-memory route. Otherwise it stops with the checkpoint intact.

**Retest completion proof.** After the Step 4h test gate, re-read the
checkpoint and verify the original task, branch, parent and tree fields,
exactly one valid `sync_commit` and `test_selection`, the unchanged branch
and clean HEAD equal to `sync_commit`, and successful Step 4h test results
for that selection and commit. On any failed check in either branch, report
and keep the task `Pending` and checkpoint intact.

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
