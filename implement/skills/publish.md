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
   For stale/missing/failed reports, recommend `/validate`. A legacy
   report without a `## Validated Commit` section also fails the
   gate. If exit code is 2 or other (script crash), report the raw
   stderr. Do not auto-launch `/validate`, auto-stage, commit, or
   stash. If dirty paths are workflow outputs under `.artifacts/`,
   the project's artifact exclusion is misconfigured — see
   `../guidelines.md` Safety for the required setup before retrying.

   After the gate passes, verify the validation report's identity
   binding in the `## Validated Identity` section: the report must
   record the candidate Branch HEAD, context SHA-256, plan SHA-256,
   and testplan SHA-256 that were validated. Compare each against:
   - Current branch HEAD (`git rev-parse HEAD`)
   - Current context SHA-256 (`sha256sum
     .artifacts/implement/{issue-key}/01-context.md`, or "absent")
   - Current plan SHA-256 (`sha256sum
     .artifacts/implement/{issue-key}/02-plan.md`, or "absent")
   - Current testplan SHA-256 (`sha256sum
     .artifacts/implement/{issue-key}/testplan.md`, or "absent")

   If any identity field does not match the current inputs (stale
   report from before a re-ingest, branch change, AC change, or
   gate addition), tell the user that `/validate` should be re-run.
   Legacy reports without identity binding also require
   re-validation.

   Additionally, check for unresolved gate applicability that may
   have been introduced by a re-ingest after the validation report
   was written. Check for
   `.artifacts/implement/{issue-key}/gate-applicability.pending`. As
   a fallback, read the Story Test Plan section of
   `.artifacts/implement/{issue-key}/01-context.md` for
   `Gate-Applicability: unresolved`. If either source indicates
   unresolved applicability, stop — tell the user that gate
   applicability must be resolved before publication. Recommend
   re-running `/ingest` to clarify the unresolved gates, then
   `/validate` to produce a fresh report. A cached `Overall: PASS`
   from a prior validation does not authorize publication when
   current gate applicability is unresolved, because the unresolved
   gates may require evidence that the prior validation did not
   assess.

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

#### Resolve the publication destination

Run the following sequence to identify and verify the push endpoint.
This block is also re-run inside Approved-State Verification to
detect destination drift.

1. Resolve the publishing repository and push remote. Use the
   implement-specific resolver, which handles single-fork-only
   origin topology in addition to the shared resolver's normal
   direct/split/named-fork paths:

   ```bash
   python3 "{resolve-publish-path}" --expected-upstream {expected-upstream-from-context}
   ```

   Where `{resolve-publish-path}` is the absolute path to
   `../scripts/resolve_publish.py` resolved from this skill file's
   location, following symlinks. If `01-context.md` records an
   expected base repository, pass it as `--expected-upstream`.

   Parse the JSON output. Record `{push-remote}`, `{push-repo}`,
   `{upstream-repo}`, `{fork-owner}`, and `{cross-repository}`.
   `{upstream-remote}` may be empty when only the contributor's fork
   is configured locally — the upstream repository identity is still
   verified from fork metadata. Verify `{upstream-repo}` matches
   the expected base repository from `01-context.md`. If the
   resolver fails or topology is ambiguous, stop.

2. Resolve all effective push URLs for the selected remote:

   ```bash
   git remote get-url --push --all -- "{push-remote}"
   ```

   Require exactly one URL. Reject a URL that embeds credentials
   (userinfo before `@` in an HTTPS URL) or uses an unsupported
   transport (anything other than HTTPS or SSH) — do not paste,
   redact, or switch credentials. Verify the credential-free URL
   resolves to the same GitHub repository as `{push-repo}` (compare
   normalized owner/repo identity, not raw URL). Record this
   verified URL as `{push-endpoint}`.

3. Fetch-direction rewrite check (`url.*.insteadOf`):

   ```bash
   git ls-remote --get-url -- "{push-endpoint}"
   ```

   The resolved URL must be a single credential-free supported
   GitHub endpoint identifying the same repository as
   `{push-repo}`. If rewritten elsewhere, stop.

4. Push-direction rewrite check (`url.*.pushInsteadOf`):

   ```bash
   git config --get-regexp 'url\..*\.pushInsteadOf'
   ```

   If exit code 1, no push rewrites exist and the push transport
   equals the fetch transport — no further check needed. If exit 0,
   find any rule whose value is a prefix of `{push-endpoint}`.
   Among matching rules, the longest prefix wins (Git's algorithm).
   Apply the replacement: substitute the matching prefix portion
   with the `url.<new-prefix>` key portion. The resulting URL must
   still be a single credential-free supported GitHub endpoint
   identifying `{push-repo}`. If it does not, or if the match is
   ambiguous (multiple rules with equal-length prefixes), stop.
   Do not expose raw resolved URLs or stderr in user-facing output.

   > Note: `git remote get-url --push` applies pushInsteadOf
   > through Git's transport layer, but requires a persistently
   > configured remote. The `-c` transient-remote form does not
   > work with `git remote get-url`. The enumeration approach above
   > is read-only and applies the same longest-prefix-match rule.

5. **Same-owner cross-repository check.** If `{cross-repository}`
   is true and `{push-owner}` (the part of `{push-repo}` before
   `/`) equals the upstream owner, the owner-qualified head cannot
   safely disambiguate the PR source because the existing creation
   helper cannot express an explicit `head_repo`. Stop before
   confirmation or push — this topology is not supported for
   automatic publication.

Use `{push-endpoint}` for the actual push (Step 5) and the pre-PR
gate `--remote` (Step 7). Do not substitute the remote alias name,
which resolves to the fetch URL on split remotes.

#### Approved-State Verification

The following read-only check is used at multiple points (Steps 5,
7, 8) to confirm the approved immutable values have not drifted.
Each invocation reads fresh values and compares field-by-field
against the approved tuple — it never overwrites approved values.

1. `git branch --show-current` must equal `{branch-name}`.
2. `git rev-parse HEAD` must equal `{confirmed-sha}`.
3. Read the `## Branch` section of `02-plan.md`: the `- **Name:**`
   field must equal `{branch-name}`, Local Base must equal
   `{local-base}`, PR Target must equal `{pr-target}`.
4. The pushed-SHA record (when present) must equal `{confirmed-sha}`.
5. Re-run **Resolve the publication destination** (above) into fresh
   fields. Compare the fresh `upstream-repo`, `push-repo`,
   `push-remote`, `push-endpoint`, and both fully qualified refs
   (`refs/heads/{branch-name}` and `refs/heads/{pr-target}`)
   against the approved values. Stop on any discrepancy — do not
   reassign the approved fields.

Stop on any mismatch, missing value, or read failure.

#### Pin the candidate

Run the validation freshness gate:

```bash
python3 "{gate-script-path}" --report .artifacts/implement/{issue-key}/05-validation-report.md
```

Require exit 0 and `gate: "pass"`. The returned `head` and
`validated_commit` must be equal, a full lowercase 40-hex SHA. Record
this as `{confirmed-sha}`. All subsequent steps bind to this exact
SHA — do not re-read HEAD to replace it.

Present the PR details to the user for confirmation:

- **Candidate SHA:** `{confirmed-sha}` (from gate)
- **Branch:** `{branch-name}` → `refs/heads/{branch-name}`
- **Local Base:** `{local-base}`
- **Upstream base:** `{upstream-repo}` `refs/heads/{pr-target}`
- **Publishing repo:** `{push-repo}` `refs/heads/{branch-name}` via `{push-remote}`
- **Commits:**

```bash
git log --oneline {local-base}..{confirmed-sha}
```

- **PR title:** Use the title format from the **PR Conventions** section of
  `01-context.md` (typically `{issue-key}: {story title}`)

Confirm with the user before proceeding.

### Step 4: Pre-Push Checkpoint

Immediately before pushing, re-run the validation freshness gate
to re-verify identity and freshness:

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

Additionally, repeat the applicable Step 1 checks on the current
worktree:

1. Re-check for `gate-applicability.pending` and the
   `Gate-Applicability: unresolved` context fallback.
   A cached `Overall: PASS` does not authorize publication when
   current gate applicability is unresolved.
2. Re-verify the validation report's identity binding: current
   branch HEAD, context SHA-256, plan SHA-256, and testplan
   SHA-256 must still match the `## Validated Identity` section.
3. Re-read the current validation report's `## Result` section and
   require an unqualified `Overall: PASS`. If the report now shows
   `Overall: FAIL`, `Overall: PENDING`, a qualified PASS, or a
   missing result verdict, stop — a concurrent validation run may
   have replaced the report after Step 1. Do not rely on the
   Step 1 verdict alone.
4. Reassess referenced mandatory evidence from the current
approved plan and validation inventory. For gates with an
Evidence Reference in the plan, check that each mandatory
reference still has a verified status using the original
criteria and current candidate basis. For non-TC gates
(no Evidence Reference in the plan), the plan's Qualification Gates
table has no Evidence Reference column; instead match each
mandatory non-TC gate by its source path and gate heading to
the corresponding entry in the validation report's External
Validation Evidence section and reassess that entry's
evidence link using the original source criteria and current
candidate basis. If any mandatory evidence has changed to
failed, pending, not-started, unknown, or its candidate
applicability cannot be established, or a mandatory non-TC
gate has no matching External Validation Evidence entry or
its evidence link is missing or unusable, stop — require the
user to re-run `/validate` or restart the validation cycle.
Do not rely on a cached `Overall: PASS` when the underlying
evidence it assessed is no longer verified. Stable evidence
(content unchanged, no external dependency) and entries where
no external evidence is required remain valid without
re-collection.

If any check detects a change (new blocker, identity mismatch,
dirty worktree, branch switch, non-PASS report verdict, or
evidence status change), stop — do not rebind the old PASS to the
changed state. Require the user to re-run `/ingest`, `/validate`,
or restart `/publish` as appropriate.

### Step 5: Push Branch

Run the **Approved-State Verification** (Step 3b) immediately before
push. Any mismatch stops and restarts approval. If any agent-call
boundary or user interaction occurred between Step 4's gate and this
push, re-run the validation freshness gate and require `head` and
`validated_commit` both equal `{confirmed-sha}`.

Push the exact confirmed SHA to one fully qualified ref at the
verified endpoint. Use `{push-endpoint}` (the credential-free URL
verified in Step 3b), not a named remote alias. Quote the endpoint
and refspec to prevent option injection:

```bash
git push --no-follow-tags --recurse-submodules=no \
  -- "{push-endpoint}" "{confirmed-sha}:refs/heads/{branch-name}"
```

Normal fast-forward only — if rejected, stop. Record the pushed
SHA only on actual push success (exit 0); it must equal
`{confirmed-sha}`. Do not re-derive it from HEAD or the remote.
On failure, report the error without printing the endpoint URL or
raw stderr in user-facing output; recommend checking remote access
and re-running `/publish`.

### Step 6: Create PR Description

Base the description on the approved `{confirmed-sha}` and the
matching validation report — not on a fresh HEAD read.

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

Run the **Approved-State Verification** (Step 3b). The pushed-SHA
record must equal `{confirmed-sha}`; if missing, malformed, or
inconsistent, stop and restart `/publish` from Step 1 — do not
reconstruct the record.

Run the pre-PR gate using `{push-endpoint}` as `--remote` (the
same credential-free URL used for the push in Step 5):

```bash
python3 "{gate-script-path}" \
  --report .artifacts/implement/{issue-key}/05-validation-report.md \
  --expected-sha "{confirmed-sha}" \
  --remote "{push-endpoint}" \
  --branch "{branch-name}"
```

Require exit 0 and all of:
- `gate` equals `"pass"`
- `head` equals `{confirmed-sha}`
- `validated_commit` equals `{confirmed-sha}`

Any failure blocks PR creation. If exit code is 1, report the JSON
reason without exposing raw URLs or credentials. If exit code is 2
or other (script crash), report that the gate script failed. If the
gate script is missing, stop.

### Step 8: Create Draft PR

Use the resolved topology from Step 3b (`{upstream-repo}`,
`{push-repo}`, `{fork-owner}`, `{cross-repository}`).

Derive `{push-owner}` from `{push-repo}` (the part before `/`).
For cross-repository pushes, `{push-owner}` equals `{fork-owner}`;
for direct clones, it equals the upstream owner.

Run the **Approved-State Verification** (Step 3b). If any value
drifted since Step 7, stop.

**Check for an existing open PR** using a scoped structured query:

```bash
gh api --hostname github.com --method GET --paginate --slurp \
  "repos/{upstream-repo}/pulls" \
  -f state=open \
  -f "head={push-owner}:{branch-name}" \
  -f "base={pr-target}"
```

Require exit 0 and valid JSON. Validate the response shape: the
top-level value must be an array (pages); every element must itself
be an array (page items); every item must be an object. If any page
is not an array or any item is not an object, stop — a malformed
page is not evidence of an empty query. Flatten the validated pages
into a single list of PR objects.

For each candidate in the flattened list, verify all of:
- `.state` equals `"open"`
- `.head.repo.full_name` equals `{push-repo}` (case-insensitive)
- `.head.ref` equals `{branch-name}` (exact)
- `.head.sha` equals `{confirmed-sha}` (exact)
- `.base.repo.full_name` equals `{upstream-repo}` (case-insensitive)
- `.base.ref` equals `{pr-target}` (exact)
- `.number` is a positive integer
- `.html_url` is a canonical `https://github.com/{upstream-repo}/pull/{number}` URL

Accept only two outcomes:
- **Exactly one verified match** — reuse it; record its `.number`
  and `.html_url`.
- **Definitively empty** — the flattened list has zero items after
  successful, complete, correctly shaped pagination. Proceed to
  create.

All other cases stop: multiple matches, any candidate with
mismatching fields, command failure, malformed shape, or missing
`.number`/`.html_url`.

**Re-run Step 7** (pre-PR freshness gate) after the lookup, before
reuse OR creation. If the gate fails or any approved value drifted
during the lookup, stop.

**Create the PR** when no existing match was found and Step 7
re-passed.

For cross-repository (`{cross-repository}` is true):

```bash
python3 "$PUBLISH_SCRIPT" create-pr \
  --repo {upstream-repo} \
  --base {pr-target} \
  --head {fork-owner}:{branch-name} \
  --title "{issue-key}: {story title}" \
  --body-file .artifacts/implement/{issue-key}/06-pr-description.md \
  --draft
```

For direct clone (`{cross-repository}` is false):

```bash
python3 "$PUBLISH_SCRIPT" create-pr \
  --repo {upstream-repo} \
  --base {pr-target} \
  --head {branch-name} \
  --title "{issue-key}: {story title}" \
  --body-file .artifacts/implement/{issue-key}/06-pr-description.md \
  --draft
```

Require exit 0. Parse the PR number from the URL in stdout.

**After creation**, read the new PR via an explicit GET:

```bash
gh api "repos/{upstream-repo}/pulls/{pr-number}"
```

Require exit 0 and a valid JSON object. Verify the same six field
checks plus `.number` and `.html_url` as above. The `.html_url`
(not `.url`, which is the API URL) is the value used in metadata.
If any field does not match, stop — do not save metadata for an
unverified PR.

**Fallback** (script exits code 4, expected creation failure with
the pushed record and tuple still proven): present a compare URL
using confirmed approved variables with URL-encoded ref parts:

- Fork-based: `https://github.com/{upstream-repo}/compare/{pr-target-encoded}...{push-owner}:{branch-name-encoded}?expand=1`
- Direct clone: `https://github.com/{upstream-repo}/compare/{pr-target-encoded}...{branch-name-encoded}?expand=1`

### Step 9: Save Publish Metadata

Requires that Step 8 completed with a verified PR tuple — either a
reused existing PR or a newly created PR whose full open head/base
tuple and exact head SHA were confirmed. Do not save metadata for
an unverified or failed PR.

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
