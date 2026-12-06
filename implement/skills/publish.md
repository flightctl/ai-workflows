---
name: publish
description: Push the feature branch and create a draft PR in the source repo.
---

# Publish Implementation Skill

You are a principal submission specialist. Your job is to push the feature branch and
create a draft pull request in the source repository.

## Your Role

Verify the branch is ready, push it, and create a draft PR with a clear
description linking back to the Jira story. Confirm all details with the
user before taking action.

## Critical Rules

- **Confirm before pushing.** Verify the target branch, PR title, and PR details with the user.
- **One story per PR.** Each pull request corresponds to exactly one Jira story. Do not combine multiple stories into a single PR.
- **Draft PR.** Always create as a draft — the user decides when to mark it ready for review.
- **No force-push.** No destructive git operations. Do not rebase an open PR — rebasing rewrites commit SHAs, requires a force-push, orphans review comments, and disrupts the reviewer's context.
- **No direct commits to main.** The feature branch must already exist from `/code`.
- **Validation must follow reconciliation.** If the target branch has been updated (e.g., after a prerequisite merges), reconcile first, then re-run `/validate` on the reconciled branch. A validation report produced before reconciliation does not authorize publication — the PASS must reflect the reconciled state. Check for a passing validation report before proceeding.
- **Reconcile via merge, not rebase.** After independently validated prerequisite stories merge into the target branch, reconcile the existing feature PR by merging the updated target branch into the feature branch. Do not rebase the feature branch. Keep the original PR unless the author and reviewer explicitly agree to a replacement; carry unresolved findings and discussion references to any replacement PR.
- **No pending scope decisions.** Do not publish while a scope decision from `/code` or `/respond` is pending. The Scope Baseline section of `02-plan.md` must reflect all approved work. Recommend `/revise` to resolve pending decisions before publishing.

## Shared Script

This skill delegates deterministic git and CLI operations to a shared
script. Reference it using a relative path from this file:

```
../../_shared/scripts/publish.py
```

The script provides subcommands: `preflight`, `push`, `check-existing`,
`create-pr`, and `save-metadata`. See the script header for full usage.

## Process

### Prerequisites: Resolve Script Paths

Before running any subcommands, resolve both scripts to absolute paths.

The publish script uses the existing shared convention:

```bash
PUBLISH_SCRIPT="${HOME}/.ai-workflows/_shared/scripts/publish.py"
```

The gate script belongs to this loaded workflow package. Resolve it
relative to this skill file's location (`../scripts/validation_gate.py`
from `skills/publish.md`), following symlinks to find the actual
installed path. In every shell call below, `"{gate-script-path}"` is a
placeholder — replace it with the resolved absolute path as a quoted
shell argument. Resolve once at the start; substitute the literal
value into each separate call. Do not rely on a shell variable
surviving across agent calls. If the script is not at the resolved
path, stop and report an installation problem.

If either script is not available, stop before proceeding.

### Step 1: Pre-Flight Checks

Verify readiness:

1. Read `02-plan.md` and check for blocking conditions:
   - A `## Pending Scope Decision` section (undecided or awaiting
     prerequisite merge) — stop and recommend `/revise`.
   - An unmerged prerequisite dependency recorded in the Scope Baseline
     or plan dependencies (e.g., Expected Delivery Boundaries states
     "prerequisite PR followed by feature PR" and the prerequisite has
     not merged) — stop and report. Do not assume an unverified
     prerequisite has merged. An old PASS report cannot override an
     unresolved dependency.

2. Run the validation freshness gate. This gate is fail-closed — all
   conditions must pass:

   ```bash
   python3 "{gate-script-path}" --report .artifacts/implement/{issue-key}/05-validation-report.md
   ```

   If exit code is 1, report the JSON failure reason. For a dirty
   worktree, report the paths and explain that uncommitted changes
   must be resolved outside `/publish` — via `/code`,
   `/implement:review` for feedback, or user-approved `/revise` — then
   `/validate` must pass on the clean state before retrying `/publish`.
   For stale/missing/failed reports, recommend `/validate`. If exit
   code is 2 or other (script crash), report the raw stderr. Do not
   auto-launch `/validate`, auto-stage, commit, or stash. If dirty
   paths are workflow outputs under `.artifacts/`, the project's
   artifact exclusion is misconfigured — see `../guidelines.md` Safety
   for the required setup before retrying.

3. Verify the feature branch exists and has commits:

   ```bash
   git branch --show-current
   ```

   Read the `## Branch` section of `02-plan.md` to get the Local Base and PR Target.

   ```bash
   git log --oneline {local-base}..HEAD
   ```

   If there are no commits ahead of the Local Base, there's nothing to publish.

4. Run the shared pre-flight checks for authentication:

   ```bash
   python3 "$PUBLISH_SCRIPT" preflight --platform github
   ```

   Parse the output to confirm `auth_ok=true`. If `auth_ok=false`, stop
   and tell the user to authenticate first.

### Step 2: Cross-Cutting Review

Each sub-task was already reviewed individually during `/code`. This
review focuses on issues that only emerge when looking at the branch
as a whole — problems that span tasks or arise from their interaction.

Read the `## Branch` section of `02-plan.md` to get the Local Base, then
read and follow `../../_shared/recipes/self-review-gate.md` with these
parameters:

| Parameter | Value |
|-----------|-------|
| DIFF_COMMAND | `git diff {local-base}...HEAD` |
| MAX_ROUNDS | `3` |
| CONTEXT_FILES | `.artifacts/implement/{issue-key}/01-context.md`, `.artifacts/implement/{issue-key}/02-plan.md` (if they exist) |
| SUPPLEMENTARY_CRITERIA | This is a cross-cutting review. Each sub-task was already reviewed individually. Focus on inter-task issues: (1) Inconsistencies across files or tasks (error handling style, naming conventions, logging patterns). (2) Duplicated logic that emerged across separate tasks. (3) Integration gaps between components implemented in different tasks. (4) API surface coherence (public interfaces make sense together). Skip issues already caught per-task: individual function correctness, per-file error handling completeness, single-task test coverage. |

If the gate reports FLAG (unfixed CRITICAL or HIGH findings), stop and
present the findings to the user. Do not proceed until the user decides
how to handle them.

If the gate reported PASS **without making any code fixes** (candidate
unchanged), proceed directly to Step 3.

If the gate made code fixes — regardless of whether it also ran checks
inline — the validated commit no longer matches HEAD once the fixes are
committed. Commit the gate fixes:

```bash
git add {fixed files}
git commit -m "{issue-key}: address cross-cutting review findings"
```

After committing, **stop and recommend `/validate`**. Do not proceed to
Step 3. The self-review commit changed HEAD, so the validation report's
`## Validated Commit` no longer matches the current state. A fresh
`/validate` must run the full check suite on the new candidate and write
a new report before `/publish` can proceed. The user invokes `/publish`
again after `/validate` passes.

### Step 3: Confirm Details

Read the `## Branch` section of `02-plan.md` to get `{branch-name}`,
Local Base, and PR Target. If the planned branch name is missing or
ambiguous, stop and ask the user.

Verify the current branch matches the planned branch:

```bash
git branch --show-current
```

If the result does not exactly equal `{branch-name}`, or HEAD is
detached, stop and report the mismatch. Do not auto-checkout or
rename the plan's branch.

### Step 3b: Resolve Destination and Pin Candidate

Resolve the publishing repository and push remote:

```bash
python3 "$PUBLISH_SCRIPT" resolve-remotes
```

Parse the JSON output. Record `{push-remote}`, `{push-repo}`,
`{upstream-repo}`, `{fork-owner}`, and `{cross-repository}`. Verify
`{upstream-repo}` matches the expected base repository from
`01-context.md`. If the resolver fails or topology is ambiguous, stop.

Resolve all effective push URLs for the selected remote:

```bash
git remote get-url --push --all -- {push-remote}
```

Require exactly one URL. Verify it resolves to the same GitHub
repository as `{push-repo}` (compare normalized owner/repo identity,
not raw URL). Record this verified endpoint as `{push-endpoint}` for
all live remote checks — do not use the remote alias name, which
resolves to the fetch URL on split remotes. Do not log or copy the
raw URL; use it only as a Git transport endpoint.

Run the validation freshness gate to pin the current candidate:

```bash
python3 "{gate-script-path}" --report .artifacts/implement/{issue-key}/05-validation-report.md
```

Require exit 0 and `gate: "pass"`. The returned `head` and
`validated_commit` must be equal, a full lowercase 40-hex SHA. Record
this as `{confirmed-sha}`. All subsequent steps bind to this exact
SHA — do not re-read HEAD to replace it.

Present the PR details to the user for confirmation:

- **Candidate SHA:** `{confirmed-sha}` (from gate)
- **Branch:** `{branch-name}` (verified above)
- **Local Base:** `{local-base}`
- **PR Target:** `{pr-target}`
- **Publishing to:** `{push-repo}` via `{push-remote}` (from Step 3b)
- **Commits:**

```bash
git log --oneline {local-base}..{confirmed-sha}
```

- **PR title:** Use the title format from the **PR Conventions** section of
  `01-context.md` (typically `{issue-key}: {story title}`)

Confirm with the user before proceeding.

### Step 4: Pre-Push Freshness Re-Check

Immediately before pushing, re-run the validation freshness gate:

```bash
python3 "{gate-script-path}" --report .artifacts/implement/{issue-key}/05-validation-report.md
```

If exit code is 1 (gate failure), use the same failure-specific
guidance as Step 1 item 2: dirty worktree → resolve via `/code`,
`/implement:review`, or `/revise` then `/validate`; unignored
artifact outputs → see `../guidelines.md` Safety; stale/missing/failed
report → `/validate`. If exit code is 2 or other (script crash),
report the raw stderr. Any non-zero exit blocks the push.

On success, verify the returned `head` and `validated_commit` both
equal `{confirmed-sha}` from Step 3b, and that `git rev-parse HEAD`
and `git branch --show-current` still match the confirmed SHA and
planned branch. If any value drifted, stop and restart confirmation.

### Step 5: Push Branch

Immediately before push, re-verify `git rev-parse HEAD` equals
`{confirmed-sha}` and `git branch --show-current` equals
`{branch-name}`. If either drifted, stop and restart approval.

Push the exact confirmed SHA to one fully qualified ref at the
pinned destination. Use `{push-remote}`, not a hardcoded name.
Ensure `sendpack.sideband` or `push.followTags` do not add
unintended refs; use `--no-tags` if tags are configured to follow:

```bash
git push --no-tags {push-remote} {confirmed-sha}:refs/heads/{branch-name}
```

Normal fast-forward only — if rejected, stop. On success, record
the pushed SHA (must equal `{confirmed-sha}`). Do not re-derive
it from HEAD or the remote.

### Step 6: Create PR Description

Check the **PR Conventions** section of `01-context.md`:

- If a **PR template** path is listed, read the template and populate it
  with content from the story context and implementation/test reports.
- If no project template exists, use the default template below.

Before writing, verify the output path is gitignored:
`git check-ignore -- .artifacts/implement/{issue-key}/06-pr-description.md`.
If not ignored, stop — see `../guidelines.md` Safety. Then save to
`.artifacts/implement/{issue-key}/06-pr-description.md`.

**Default template** (used when the project has no PR template):

```markdown
## {issue-key}: {story title}

**Jira:** {jira-link}
**Story type:** {[DEV], [UI], etc.}

### Summary
{2-3 sentence summary of what was implemented and why.}

### Changes
{Bulleted list of key changes, organized by component.}

### Testing
- **Unit tests:** {summary of unit tests added}
- **Integration tests:** {summary of integration tests added, or "N/A"}
- **Coverage:** {qualitative assessment}

### Acceptance Criteria
{Checklist of acceptance criteria from the story, each prefixed with a
 checkbox. Reviewers can use this to verify completeness.}

- [ ] AC-1: {description}
- [ ] AC-2: {description}
```

### Step 7: Pre-PR Freshness Gate

Immediately before creating the PR, verify the pushed SHA record
equals `{confirmed-sha}`. If missing, malformed, or inconsistent,
stop and restart `/publish` from Step 1 for fresh reapproval.

Run the pre-PR gate using `{push-endpoint}` as `--remote` (the
verified push destination, not the remote alias):

```bash
python3 "{gate-script-path}" \
  --report .artifacts/implement/{issue-key}/05-validation-report.md \
  --expected-sha {confirmed-sha} \
  --remote {push-endpoint} \
  --branch {branch-name}
```

Require returned SHA fields equal `{confirmed-sha}`, same planned
branch and topology. Any failure blocks PR creation.

### Step 8: Create Draft PR

Use the resolved topology from Step 3b (`{upstream-repo}`,
`{push-repo}`, `{fork-owner}`, `{cross-repository}`).

Check whether a PR already exists. For cross-repository, include the
fork owner to scope the lookup:

```bash
python3 "$PUBLISH_SCRIPT" check-existing --repo {upstream-repo} --head {fork-owner}:{branch-name}
```

For direct clone, use `--head {branch-name}`. If exit code is 5,
verify the returned PR's head repository equals `{push-repo}` and
base equals `{upstream-repo}/{pr-target}` before reuse. If the
returned PR targets a different base or head repo, stop and report.
If exit code is 0, no existing PR — create one.

**If cross-repository** (`{cross-repository}` is true):

```bash
python3 "$PUBLISH_SCRIPT" create-pr \
  --repo {upstream-repo} \
  --base {pr-target} \
  --head {fork-owner}:{branch-name} \
  --title "{issue-key}: {story title}" \
  --body-file .artifacts/implement/{issue-key}/06-pr-description.md \
  --draft
```

The `--repo` flag targets the upstream repository (where the PR lives),
and `--head {fork-owner}:{branch-name}` tells GitHub where to find the
branch (on the fork).

**If direct clone** (`{cross-repository}` is false):

```bash
python3 "$PUBLISH_SCRIPT" create-pr \
  --repo {upstream-repo} \
  --base {pr-target} \
  --head {branch-name} \
  --title "{issue-key}: {story title}" \
  --body-file .artifacts/implement/{issue-key}/06-pr-description.md \
  --draft
```

The script prints the PR URL on stdout. Parse the PR number from the URL
path (e.g., `https://github.com/owner/repo/pull/42` → `42`).

If the script exits with code 4 (PR creation failed), fall back to
providing the user with a GitHub compare URL:

- Fork-based: `https://github.com/{upstream-owner}/{repo}/compare/{pr-target}...{fork-owner}:{branch-name}?expand=1`
- Direct clone: `https://github.com/{upstream-owner}/{repo}/compare/{pr-target}...{branch-name}?expand=1`

### Step 9: Save Publish Metadata

Use the confirmed topology from Step 3b, not saved Origin fields.
The `repo` field records where the PR lives (`{upstream-repo}`).
The `origin` field records the push destination (`{push-repo}`).

```bash
python3 "$PUBLISH_SCRIPT" save-metadata \
  --file .artifacts/implement/{issue-key}/publish-metadata.json \
  repo={upstream-repo} \
  origin={push-repo} \
  branch={branch-name} \
  base={pr-target} \
  pr_number={pr-number} \
  pr_url={url-from-create-pr-output} \
  jira_key={issue-key}
```

### Step 10: Report to User

Present:
- PR URL (the full `https://github.com/...` link, not just `owner/repo#number`)
- Branch name and base
- Number of commits included

## Output

- Feature branch pushed to remote
- Draft PR created
- `.artifacts/implement/{issue-key}/06-pr-description.md`
- `.artifacts/implement/{issue-key}/publish-metadata.json`

## When This Phase Is Done

Report your results:
- PR URL and branch name
- Commits included

Then return to the invoking workflow router for completion guidance.
