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
    delegated to the shared script)
  - **Write:** delegated to `pr-comments.py reply` (do not call `gh api`
    or `gh pr comment` directly for review replies)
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

Read `.artifacts/implement/{issue-key}/02-plan.md` and check whether it
contains a `## Pending Scope Decision` section or records an unmerged
prerequisite dependency. If either condition holds, stop and recommend
`/revise` — do not fetch comments, apply changes, or push.

Read `.artifacts/implement/{issue-key}/publish-metadata.json` to get the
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
python3 "$PR_COMMENTS_SCRIPT" fetch --owner {owner} --repo {repo} --pr {pr-number} --responses-log .artifacts/implement/{issue-key}/responses.jsonl --include-review-threads
```

If fetch returns non-zero, report the error to the user and stop — do
not proceed with an empty or partial comment list.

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
| **Bug/defect identified** | Propose a failing test and the fix |
| **Style/convention issue** | Apply the fix, acknowledge in reply |
| **Design alternative** | Evaluate, propose a response |
| **Technically incorrect** | Draft a respectful rebuttal citing specific code behavior, test output, or design constraints that demonstrate the error |
| **Would degrade quality** | Draft a response explaining what would be lost (correctness, performance, maintainability) and propose an alternative if one exists |
| **Approval / positive** | Acknowledge |
| **Out of scope** | Draft a reply explaining why |

### Step 3: Assess Scope Impact

Before proposing responses, read the Scope Baseline section of
`02-plan.md` (if present). If no Scope Baseline section exists (plans
created before this feature), assess requests against the story's
accepted acceptance criteria and approved plan tasks — do not treat the
absence as unlimited scope. For each review comment that requests code
changes, assess whether the requested work stays within the story's
scope:

- **Within scope** — the request addresses the story's own code,
  fixes a defect introduced by this story, or is a small cohesive
  improvement within the baseline boundaries. Proceed to propose a
  response normally.
- **Necessary correction** — the request identifies a bug or defect
  in code introduced by this story. These must be addressed regardless
  of scope; they are not scope expansion.
- **Material scope expansion** — the request would require substantial
  changes to existing code outside the baseline, modifications to
  shared interfaces not listed in the baseline, or broad caller
  updates. **Record and pause** the affected work:
  1. Append a `## Pending Scope Decision` section to `02-plan.md`
     (or update an existing one) describing the reviewer's request,
     why it exceeds the baseline, which boundaries it crosses, and
     the options: keep in this story, extract prerequisite, or
     decline with rationale. This persists across session restarts.
  2. Present the recorded pending decision to the user. Do not apply
     code changes, push, or post replies for the affected comment
     until the user decides.
  3. The user routes to `/revise` to resolve the decision. On
     approve-expansion or decline, `/revise` clears the section.
     On extraction, `/revise` retains the section as a dependency
     marker until the prerequisite merges — feature work remains
     blocked (see `revise.md` for the canonical lifecycle). Then
     resume `/respond` for remaining comments.

  Do not defer a necessary fix to an introduced defect — that is a
  correction, not expansion.

**Documented-requirement conflict check.** For each code change request,
also check whether it conflicts with documented requirements. Read and
follow the documented-requirement conflict policy in `../guidelines.md`.
Do not apply the code change or post a PR response until the user
resolves any conflict. For `/respond` specifically: if the documented
requirement is kept, prepare an evidence-based response supporting the
requirement for user approval before posting.

Classify each comment's scope impact and requirement-conflict status
before proceeding to Step 4.

### Step 4: Propose Responses

Evaluate each comment on its technical merit. Do not reflexively agree
with every suggestion — assess whether the proposed change would
actually improve the code. When a comment is technically incorrect,
based on a misunderstanding of the code, or would degrade correctness,
performance, or maintainability, recommend pushback with a clear
technical rationale.

Present each comment with a proposed response:

```markdown
## Review Comment Summary

### Comment 1 — {reviewer} on {chat code reference}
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

### Step 5: Apply Approved Changes

#### Clarification-only replies

For comments that only need a reply, post directly (with user approval).
No code changes, branch verification, or push is needed.

#### Code changes

For comments requiring code changes, bind the PR identity first,
then edit, commit, and push.

**Bind PR identity and branch** (before any code edits):

1. Use the `{owner}/{repo}` and positive `{pr-number}` resolved in
   Step 1 (explicit PR number takes precedence; never mix identity
   from a different saved PR). These values are immutable for this
   invocation.

2. Read the unique `## Branch` section of `02-plan.md` and extract
   `- **Name:**` as `{branch-name}` and PR Target as `{pr-target}`.
   If missing or ambiguous, stop.

3. Verify `git branch --show-current` exactly equals `{branch-name}`.
   Stop if HEAD is detached, the branch is wrong, or it is
   `main`/`master`/`{pr-target}`. Do not auto-switch.

4. GET the open PR and verify its full identity:

   ```bash
   gh api --hostname github.com \
     "repos/{owner}/{repo}/pulls/{pr-number}"
   ```

   Require all of:
   - `.state` equals `"open"`
   - `.number` equals `{pr-number}` (positive integer)
   - `.base.repo.full_name` equals `{owner}/{repo}` (case-insensitive)
   - `.base.ref` equals `{pr-target}` (exact)
   - `.head.ref` equals `{branch-name}` (exact)
   - `.head.repo.full_name` is non-empty (record as `{head-repo}`)
   - `.head.sha` is a full 40-hex SHA (record as `{live-head-sha}`)

   If saved metadata exists for this same PR number, the saved
   `origin` field may be checked against `{head-repo}` as an
   additional consistency check. For an explicitly selected PR
   without saved metadata, skip that check. Stop on any mismatch,
   empty/null field, or failed read.

**Before editing**, verify the current HEAD equals the bound live PR
head SHA `{live-head-sha}`:

```bash
git rev-parse HEAD
```

If it does not equal `{live-head-sha}`, stop — do not auto-fetch,
rebase, switch, or clean to make it equal. This ensures no prior
unapproved local commits exist between the PR head and the edits.

Then verify no already-staged changes using the exit-status check
(exit 0 = clean, exit 1 = staged changes, other = failure):

```bash
git diff --cached --quiet --no-ext-diff --ignore-submodules=none HEAD --
```

If exit is not 0, stop and report — do not edit, unstage, stash,
or clear preexisting staged work.

**Apply the change:**

1. Read the affected file(s)
2. If the change affects behavior, read and follow
   `../../_shared/recipes/red-green.md` with `EVIDENCE_FILE` =
   `.artifacts/implement/{issue-key}/red-green.md`. This is mandatory:
   write or update the test (same contract-based standard as `/code`) and
   see it fail before editing production code.
3. Apply the change
4. Run the affected tests to verify
5. Run lint and format checks on the changed files. Fix issues
   before committing. Re-verify `git branch --show-current` equals
   `{branch-name}` and re-read the PR target from the plan.

   Before staging, verify HEAD still equals `{live-head-sha}` and
   the index is still clean:

   ```bash
   git rev-parse HEAD
   git diff --cached --quiet --no-ext-diff --ignore-submodules=none HEAD --
   ```

   Stop if HEAD changed or exit is not 0.

   Stage only individually quoted repo-root literal approved file
   paths (no directories), using `GIT_LITERAL_PATHSPECS=1` and
   `--` option boundary:

   ```bash
   GIT_LITERAL_PATHSPECS=1 git add -- "{path1}" "{path2}" ...
   ```

   Capture the immutable approved tree from the index:

   ```bash
   git write-tree
   ```

   Record this as `{approved-tree}`. From the same immutable
   base/tree pair, derive the full changed-path set and content
   diff for approval:

   ```bash
   git diff --no-ext-diff --no-textconv --ignore-submodules=none \
     --no-renames --name-only -z "{live-head-sha}" "{approved-tree}" --
   ```

   Every NUL-separated path must be in the approved set. Stop on
   any out-of-scope path or failed command.

   Show the full content diff for user approval:

   ```bash
   git diff --no-ext-diff --no-textconv --ignore-submodules=none \
     --no-renames --full-index "{live-head-sha}" "{approved-tree}" --
   ```

   Present any new scope or content not covered by Step 4 for
   explicit user approval. Do not silently recapture `{approved-
   tree}` after the user has approved; if any further edit is
   needed, re-stage and re-approve from the beginning.

   Immediately before the literal `--only` commit, recheck:

   ```bash
   git branch --show-current
   git rev-parse HEAD
   git write-tree
   ```

   Require: branch equals `{branch-name}`, HEAD equals
   `{live-head-sha}`, and current index tree equals
   `{approved-tree}`. Stop if any value changed — staged work
   introduced while waiting must not be silently committed.

   Commit with the project's format using path-limited `--only`:

   ```bash
   GIT_LITERAL_PATHSPECS=1 git commit --only \
     -m "{issue-key}: Address review feedback — {brief description}" \
     -- "{path1}" "{path2}" ...
   ```

   Record `git rev-parse HEAD` as `{candidate-sha}`. Verify the
   candidate has exactly one parent equal to `{live-head-sha}` and
   exactly the approved tree:

   ```bash
   git rev-list --parents -n 1 {candidate-sha}
   git rev-parse {candidate-sha}^{tree}
   ```

   The parent must be `{live-head-sha}` (no extra outgoing
   commits). The tree must equal `{approved-tree}`. If either
   fails, stop — even if the changed-path list looks the same.

   Re-run the affected tests and lint/format checks on the clean
   committed tree. After successful checks, verify `git status
   --porcelain` is empty, `git branch --show-current` equals
   `{branch-name}`, the PR target from the plan is unchanged, and
   `git rev-parse HEAD` still equals `{candidate-sha}`. Only then
   record `{candidate-sha}` as `{tested-sha}`.

**Push the fix:**

Before push, freshly verify the full PR identity and branch:

   Re-read `02-plan.md` branch name and PR target. Verify
   `git branch --show-current` still equals `{branch-name}`.
   Verify `git rev-parse HEAD` equals `{tested-sha}`.

   Re-GET the same PR with explicit host:

   ```bash
   gh api --hostname github.com \
     "repos/{owner}/{repo}/pulls/{pr-number}"
   ```

   Require all the same field checks as the bind step above:
   `.state` open, `.number` equals `{pr-number}`, `.base.repo
   .full_name` equals `{owner}/{repo}`, `.base.ref` equals
   `{pr-target}`, `.head.ref` equals `{branch-name}`,
   `.head.repo.full_name` equals the original `{head-repo}` (not
   empty or null), `.head.sha` equals `{live-head-sha}` (not empty
   or null). If any field changed since the bind, stop — another
   push may have occurred.

   Resolve the sole effective push endpoint for `{head-repo}`:
   find the local remote whose push URL identifies `{head-repo}`,
   run `git remote get-url --push --all -- "{push-remote}"`, require
   exactly one credential-free HTTPS or SSH URL identifying
   `{head-repo}`. Verify the endpoint under Git URL rewrites
   (see `publish.md` Step 3b rewrite verification). Stop if
   ambiguous, if rewrites redirect to a different repo, or if the
   endpoint is not credential-free.

   Read the exact qualified live branch ref:

   ```bash
   git ls-remote --exit-code -- "{push-endpoint}" \
     "refs/heads/{branch-name}"
   ```

   Require exactly one record whose ref is `refs/heads/{branch-name}`
   (exact match, not suffix). The returned SHA must be a full 40-hex
   value equal to `{live-head-sha}` and an ancestor of `{tested-sha}`.
   Stop if the branch moved or the ref is ambiguous.

   Push the exact tested commit:

   ```bash
   git push --no-follow-tags --recurse-submodules=no \
     -- "{push-endpoint}" "{tested-sha}:refs/heads/{branch-name}"
   ```

   Normal fast-forward only — do not set upstream tracking. Verify
   after push:

   ```bash
   git ls-remote --exit-code -- "{push-endpoint}" \
     "refs/heads/{branch-name}"
   ```

   Require exactly one record with the exact ref and SHA equal to
   `{tested-sha}`. If push itself fails, stop and report that the
   fix remains local. If push succeeds but post-push verification
   fails, report that push status is uncertain. Never post or log
   an applied-change reply until the post-push SHA is proven.

#### Posting replies

Write the reply to a temp file to avoid shell metacharacter issues.
Use the file-writing tool (Write) to create the file — do not use a
shell heredoc, as reply content containing the delimiter string would
break the heredoc.

Write `{approved reply text}` to `.artifacts/implement/{issue-key}/tmp-reply.md`.

Route each comment based on its `type` field from the fetch output:

**When `type` is `"line_comment"`**, reply in-thread using the comment's
`id`:

```bash
python3 "$PR_COMMENTS_SCRIPT" reply --owner {owner} --repo {repo} --pr {pr-number} --body-file .artifacts/implement/{issue-key}/tmp-reply.md --comment-id {id}
```

**When `type` is `"review"` or `"top_level"`**, post a top-level PR
comment (omit `--comment-id`):

```bash
python3 "$PR_COMMENTS_SCRIPT" reply --owner {owner} --repo {repo} --pr {pr-number} --body-file .artifacts/implement/{issue-key}/tmp-reply.md
```

If the reply command fails (non-zero exit), report the error and
continue to the next comment **without calling `log`** — the comment
must remain unaddressed so it is retried on the next respond round.

After each **successful** reply, record the `id` in the responses log:

```bash
python3 "$PR_COMMENTS_SCRIPT" log --responses-log .artifacts/implement/{issue-key}/responses.jsonl --comment-id {id}
```

**If the log command fails (non-zero exit), stop immediately** — do not
post the next reply.  Continuing without logging would allow duplicate
replies on the next respond round.

Clean up the temporary reply file:

```bash
rm .artifacts/implement/{issue-key}/tmp-reply.md
```

### Step 6: Update Response Log

Write or update `.artifacts/implement/{issue-key}/07-review-responses.md`:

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

### Step 7: Assess Re-Validation Need

If code changes were made:
- Recommend re-running `/validate` to ensure all checks still pass
- Note which changes might affect test results

If only clarification replies were posted:
- No re-validation needed

### Step 8: Report to User

Summarize:
- How many comments were addressed
- How many code changes were made
- How many replies were posted
- Whether re-validation is recommended
- Whether any comments remain unresolved

## Output

- PR comments posted (with user approval)
- Code changes committed and pushed (if applicable)
- `.artifacts/implement/{issue-key}/07-review-responses.md`

## When This Phase Is Done

Report your results:
- Comments addressed and responses posted
- Code changes made and committed
- Re-validation recommendation
- Outstanding items

Then return to the invoking workflow router for completion guidance.
