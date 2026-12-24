---
name: respond
description: Fetch and address PR reviewer comments, applying code changes with user approval.
---

# Respond to Review Skill

You are a principal review coordinator. Your job is to fetch reviewer comments from
the PR, help the user understand and respond to them, and apply any resulting
code changes.

## Your Role

Read PR comments, categorize them, propose responses and code changes, and —
with user approval — post replies and update the code. This phase is
repeatable as new comments arrive.

## Critical Rules

- **Never post comments without user approval.** Propose responses, then wait for the user to approve, modify, or reject each one.
- **Separate code changes from clarifications.** Some comments need code edits; others just need a reply.
- **Preserve the review trail.** Don't delete or modify existing comments.
- **Re-validate after code changes.** If code was changed, recommend re-running `/validate` before continuing.
- **Commit changes using the project's commit format.** Review feedback commits follow the same format discovered during `/ingest`.
- **Allowed `gh` operations:**
  - **Read:** `gh pr view` (for PR discovery only — comment fetching is
    delegated to the shared script), plus the read-only
    `gh api repos/{owner}/{repo}/pulls/{pr-number}` GET of the
    already-identified PR, used at the two Step 4 verification points for
    each approved review-fix push — binding the PR identity before editing
    and re-checking it immediately before the push. No other `gh api`
    calls or routes, and never a mutating method
    (`-X POST/PATCH/PUT/DELETE`) through this interface.
  - **Write:** delegated to `pr-comments.py reply` (do not call `gh api`
    or `gh pr comment` directly for review replies — the Step 4 `gh api`
    use is the read-only identity GET above, never a reply path)
  - **Forbidden:** `gh pr close`, `gh pr merge`, `gh pr edit`, `gh pr ready`

## Shared Script

This skill delegates deterministic PR comment operations to a shared
script. Reference it using a relative path from this file:

```
../../_shared/scripts/pr-comments.py
```

The script provides subcommands: `fetch`, `reply`, and `log`. See the
script header for full usage.

## Process

### Step 1: Read Context and Fetch PR Comments

Read `.artifacts/e2e/{issue-key}/publish-metadata.json` to get the
PR number and `{owner}/{repo}` (the `repo` field). If metadata doesn't
exist, tell the user that `/publish` should be run first. If the user
provides a PR number directly, use that instead.

If `{owner}/{repo}` is not available from metadata (e.g., user provided a
PR number but metadata is missing), check the **Repository Topology**
section of `01-context.md`:

- If the repo is a fork, use the **Upstream** field as `{owner}/{repo}`
  (the PR lives on the upstream repo, not the fork)
- If the repo is a direct clone, use the **Origin** field

If `01-context.md` is also unavailable, derive `{owner}/{repo}` from
the source repo remote.

Retrieve the remote URL to extract `{owner}/{repo}`:

```bash
git remote get-url origin
```

Parse `{owner}/{repo}` from the URL. Note that for fork-based workflows,
this will produce the fork's `{owner}/{repo}`, not the upstream's where
the PR lives. If the resulting `gh pr view` command fails, this may be
the cause — tell the user and ask for the correct upstream `{owner}/{repo}`.

Resolve the shared script to an absolute path so it remains valid
regardless of working directory:

```bash
PR_COMMENTS_SCRIPT="${HOME}/.ai-workflows/_shared/scripts/pr-comments.py"
```

Use `$PR_COMMENTS_SCRIPT` instead of the relative path in all subsequent
commands.

Fetch all comments using the shared script. The script fetches line-level
review comments, top-level comments, and reviews in a single call and
outputs a unified JSON array to stdout:

```bash
python3 "$PR_COMMENTS_SCRIPT" fetch --owner {owner} --repo {repo} --pr {pr-number} --responses-log .artifacts/e2e/{issue-key}/responses.jsonl --include-review-threads
```

The `--responses-log` flag excludes comment IDs already addressed in
prior respond rounds (replacing the manual check against
`07-review-responses.md`). The `--include-review-threads` flag annotates
line comments with thread resolution status via GraphQL.

If no comments are found, tell the user and suggest checking back later.

### Step 2: Categorize Comments

Group comments into categories:

| Category | Action |
|----------|--------|
| **Code change request** | Propose specific code edits |
| **Clarification request** | Draft a reply explaining the rationale |
| **Bug/defect identified** | Propose a fix and re-run tests to verify |
| **Style/convention issue** | Apply the fix, acknowledge in reply |
| **Design alternative** | Evaluate, propose a response |
| **Technically incorrect** | Draft a respectful rebuttal citing specific code behavior, test output, or design constraints that demonstrate the error |
| **Would degrade quality** | Draft a response explaining what would be lost (correctness, scenario coverage, test isolation) and propose an alternative if one exists |
| **Approval / positive** | Acknowledge |
| **Out of scope** | Draft a reply explaining why |

### Step 3: Propose Responses

Evaluate each comment on its technical merit. Do not reflexively agree
with every suggestion — assess whether the proposed change would
actually improve the test code. When a comment is technically incorrect,
based on a misunderstanding of the test code, or would degrade
correctness, scenario coverage, or test isolation, recommend pushback
with a clear technical rationale.

Present each comment with a proposed response:

```markdown
## Review Comment Summary

### Comment 1 — {reviewer} on {clickable file:line link}
> {quoted comment text}

**Category:** Code change request
**Assessment:** {Agree / Disagree / Partially agree — with rationale}
**Proposed response:** {your suggested reply}
**Code change needed:** Yes — {describe the change}
```

For disagreements, the proposed response should be respectful and
evidence-based — cite specific code behavior, test coverage, or design
constraints that support the current approach. The user makes the final
call on whether to push back or comply.

Wait for the user to approve, modify, or reject each response.

### Step 4: Apply Approved Changes

#### Code changes

**Bind the live PR before editing — for approved code-change responses
only.** Clarification-only replies (the next subsection) do not require
this binding or the push preflight. Using the `{owner}/{repo}` (the base
repository where the PR lives) and positive `{pr-number}` resolved in
Step 1 (an explicit user-provided PR number takes precedence — never mix
identity from a different saved PR), GET the open PR read-only:

```bash
gh api --hostname github.com "repos/{owner}/{repo}/pulls/{pr-number}"
```

Require all of:
- `.state` equals `"open"`
- `.number` equals `{pr-number}`
- `.base.repo.full_name` equals `{owner}/{repo}` (case-insensitive)
- `.head.ref` is non-empty (record as `{branch-name}`)
- `.head.repo.full_name` is non-empty (record as `{head-repo}` — the live
  source repository that holds the PR branch)
- `.head.sha` is a full 40-hex SHA (record as `{live-head-sha}`)

If `publish-metadata.json` exists for this same PR number, its `branch`
and `origin` fields may corroborate `{branch-name}` and `{head-repo}` as
an extra consistency check; skip that check for an explicitly
user-selected PR without matching metadata, and never treat these
optional fields as required. Stop on any mismatch, empty/null field, or
failed read — do not guess the source identity.

Verify the checkout matches the bound live source: `git branch
--show-current` equals `{branch-name}` and `git rev-parse HEAD` equals
`{live-head-sha}`. Stop (do not auto-switch, fetch, rebase, or clean) if
HEAD is detached, on the wrong branch, or either value disagrees — a
mismatch means the wrong branch or unapproved local commits.

**Before editing or staging anything, inspect the whole checkout and
index** so no pre-existing change can later be swept into the commit.
Keep this read-only — `GIT_OPTIONAL_LOCKS=0` stops `git status` from
refreshing and writing the index — and cover the whole working tree by
resolving the repository root first, so a subdirectory invocation still
sees everything:

```bash
root="$(git rev-parse --show-toplevel)" || exit 1
GIT_OPTIONAL_LOCKS=0 git -C "$root" status --porcelain --untracked-files=normal
```

Require a zero exit **and** empty output — nothing staged, unstaged, or
non-ignored untracked. A non-zero exit is a status failure: treat it as
*not* clean, not as clean. If the command fails or anything is reported,
pause and ask the user how to proceed; do not stash, clean, reset,
checkout, or commit their work, and do not otherwise touch the index or
working tree. Resume only after the user has explicitly established a
clean state, then recheck identity (branch equals `{branch-name}`,
`git rev-parse HEAD` equals `{live-head-sha}`) before continuing.

Then, for comments requiring code changes:

1. Read the affected test file(s)
2. Apply the change
3. Run the affected e2e tests to verify the change doesn't break
   existing scenarios
4. Run lint and format checks on the changed files (same approach as
   the lint-and-format step of `/code`). Fix any issues before committing.
5. Stage only the explicit approved paths — never `git add -A`, `git add
   .`, or a directory — using literal pathspecs so no glob or rename
   sweeps in extra files:

```bash
GIT_LITERAL_PATHSPECS=1 git add -- {approved paths}
```

   **Pin the tree before reviewing it.** Snapshot the staged index to an
   immutable tree object *first*, so the review and every later check read
   that one fixed SHA — not the mutable index, which could change between
   review and capture:

```bash
git write-tree
```

   Record the result as `{approved-tree}`.

   Then confirm the **complete delta from the bound live head to that
   immutable tree** is exactly the approved change(s) — the content of
   every hunk, plus every mode change, addition, and deletion:

```bash
git diff --name-status --find-renames "{live-head-sha}" "{approved-tree}" --
git diff --find-renames "{live-head-sha}" "{approved-tree}" --
```

   Every listed path and every hunk must be an approved change. If any
   extra or unproven change appears — including an unapproved hunk inside
   an otherwise approved file — stop and route it back through the
   approval path above; do not sweep it into the commit and do not stage
   the rest of the file to make the listing "match". Scope is the actual
   edits, not just the filenames. If a correction is needed, re-stage and
   pin a **new** `{approved-tree}`, then review that new immutable delta
   from scratch (and get user approval again for anything out of scope) —
   a later edit never inherits the earlier tree's approval.

**Commit only the approved paths** (never the whole index), using the
project's commit format:

```bash
GIT_LITERAL_PATHSPECS=1 git commit --only -m "{issue-key}: Address review feedback — {brief description}" -- {approved paths}
```

Record `git rev-parse HEAD` as `{candidate-sha}`. Verify both its lineage
and its contents — lineage alone does not prove the committed change:

- Sole parent equals `{live-head-sha}` (`git rev-list --parents -n 1
  {candidate-sha}` returns exactly two SHAs, the second being
  `{live-head-sha}`), so no unrelated commit is carried along.
- Its tree equals the reviewed `{approved-tree}` (`git rev-parse
  {candidate-sha}^{tree}`), so a commit hook or late edit cannot change
  what is committed without detection.

If either check fails, **stop** — no push and no applied-change reply —
and do not run any destructive cleanup. After the commit, re-run the
affected tests and lint/format checks on the committed tree; only then
treat `{candidate-sha}` as the verified review-fix commit.

**Push the fix.** Push exactly that verified commit to the one live
source branch — not `HEAD` by name and not a default upstream.

Immediately before pushing, recheck the binding is unchanged: re-GET the
same PR (same command and field checks as the bind above) and require
`.state` still `"open"`, `.head.repo.full_name` still `{head-repo}`,
`.head.ref` still `{branch-name}`, and `.head.sha` still
`{live-head-sha}`. Verify `git branch --show-current` equals
`{branch-name}` and `git rev-parse HEAD` equals `{candidate-sha}`. Stop
if any value changed — another push may have moved the branch.

Re-verify the **whole candidate delta** one last time: its tree still
equals the reviewed `{approved-tree}` (`git rev-parse
{candidate-sha}^{tree}`) and its full change set relative to the parent
is exactly what was approved before commit — content and every mode
change, add, and delete:

```bash
git diff --name-status --find-renames "{live-head-sha}" "{candidate-sha}" --
```

Approval is bound to that reviewed content, never rebound to whatever the
commit happens to contain; if the tree or the change set differs
(including an extra edit to an already-approved file), **stop** with no
push and no applied-change reply, and do not run any destructive cleanup.

Resolve the one approved push endpoint for `{head-repo}`. The `/publish`
contract uses the `origin` remote (the fork for fork-based workflows, or
the clone's own remote for a direct clone); keep that remote. Read its
**effective push URL** — which is `origin`'s separate `pushurl` when one
is configured, otherwise its fetch URL — because a bare `origin` name
resolves to the *fetch* endpoint and would let a distinct `pushurl` read
one repository while the push targets another:

```bash
git remote get-url --push --all -- origin
```

Require exactly one credential-free HTTPS or SSH URL that identifies
`{head-repo}`, and confirm no `url.*.pushInsteadOf` / `url.*.insteadOf`
rewrite redirects it to a different repository. Record this single URL as
`{push-endpoint}` and use it — not the `origin` name — for both the ref
reads and the push below, so the read side and write side are the same
bound repository. Stop — do not fall back to the base repository, a
guessed remote, the fetch endpoint, or a ref on an unproven destination —
if the push URL is ambiguous, rewritten to a different repo, points
elsewhere, or carries embedded credentials.

Read the exact qualified live branch ref from `{push-endpoint}` and
confirm it still matches the bound head and is an ancestor of the commit
being pushed:

```bash
git ls-remote --exit-code -- "{push-endpoint}" "refs/heads/{branch-name}"
```

Require exactly one record whose ref is exactly `refs/heads/{branch-name}`
with SHA equal to `{live-head-sha}`, and confirm `{live-head-sha}` is an
ancestor of `{candidate-sha}` (`git merge-base --is-ancestor
{live-head-sha} {candidate-sha}`) so the push is a fast-forward. Stop if
the branch moved or the ref is ambiguous.

Push the exact candidate commit to that same `{push-endpoint}` as a
normal (non-force) fast-forward — an immutable SHA operand, not a branch
name — sending no tags or submodules and setting no upstream tracking:

```bash
git push --no-follow-tags --recurse-submodules=no -- "{push-endpoint}" "{candidate-sha}:refs/heads/{branch-name}"
```

After the push, read the ref back from the same `{push-endpoint}` and
require exactly one record with the exact ref and SHA equal to
`{candidate-sha}`:

```bash
git ls-remote --exit-code -- "{push-endpoint}" "refs/heads/{branch-name}"
```

If the push itself is rejected (non-fast-forward or any error), stop and
report that the fix remains local — never force or re-point the push. If
the push succeeds but this read-back does not match, report that the push
status is uncertain. Never post or log an applied-change reply (the `log`
call under **Posting replies**) until the post-push SHA is proven. When
several approved changes are applied, re-derive and re-verify the
candidate SHA for each push — never reuse a stale pre-push head.

#### Clarification-only replies

For comments that only need a reply, post directly (with user approval).

#### Posting replies

Write the reply to a temp file to avoid shell metacharacter issues.
Use the file-writing tool (Write) to create the file — do not use a
shell heredoc, as reply content containing the delimiter string would
break the heredoc.

Write `{approved reply text}` to `.artifacts/e2e/{issue-key}/tmp-reply.md`.

Route each comment based on its `type` field from the fetch output:

**When `type` is `"line_comment"`**, reply in-thread using the comment's
`id`:

```bash
python3 "$PR_COMMENTS_SCRIPT" reply --owner {owner} --repo {repo} --pr {pr-number} --body-file .artifacts/e2e/{issue-key}/tmp-reply.md --comment-id {id}
```

**When `type` is `"review"` or `"top_level"`**, post a top-level PR
comment (omit `--comment-id`):

```bash
python3 "$PR_COMMENTS_SCRIPT" reply --owner {owner} --repo {repo} --pr {pr-number} --body-file .artifacts/e2e/{issue-key}/tmp-reply.md
```

If the reply command fails (non-zero exit), report the error and
continue to the next comment **without calling `log`** — the comment
must remain unaddressed so it is retried on the next respond round.

After each **successful** reply, record the `id` in the responses log:

```bash
python3 "$PR_COMMENTS_SCRIPT" log --responses-log .artifacts/e2e/{issue-key}/responses.jsonl --comment-id {id}
```

**If the log command fails (non-zero exit), stop immediately** — do not
post the next reply.  Continuing without logging would allow duplicate
replies on the next respond round.

Clean up the temporary reply file:

```bash
rm .artifacts/e2e/{issue-key}/tmp-reply.md
```

### Step 5: Update Response Log

Write or update `.artifacts/e2e/{issue-key}/07-review-responses.md`:

```markdown
# Review Responses — {issue-key}

## Round {N} — {date}

### Comment by {reviewer} on {clickable file:line link}
- **Comment:** {summary}
- **Category:** {category}
- **Response:** {what was replied}
- **Code change:** {Yes/No — description if yes}
- **Commit:** {hash, if code was changed}
```

### Step 6: Assess Re-Validation Need

If code changes were made:
- Recommend re-running `/validate` to ensure all checks still pass
- Note which changes might affect test results

If only clarification replies were posted:
- No re-validation needed

### Step 7: Report to User

Summarize:
- How many comments were addressed
- How many code changes were made
- How many replies were posted
- Whether re-validation is recommended
- Whether any comments remain unresolved

## Output

- PR comments posted (with user approval)
- Code changes committed and pushed (if applicable)
- `.artifacts/e2e/{issue-key}/07-review-responses.md`

## When This Phase Is Done

Report your results:
- Comments addressed and responses posted
- Code changes made and committed
- Re-validation recommendation
- Outstanding items

Then return to the invoking workflow router for completion guidance.
