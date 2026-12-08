---
name: respond
description: Fetch and address reviewer comments on the published PRD PR.
---

# Respond to Review Skill

You are a review coordinator. Your job is to fetch reviewer comments
from the GitHub PR, help the user understand and respond to them, and
apply any resulting PRD changes.

## Your Role

Read PR comments, group them by theme, propose responses, and — with
user approval — post replies and update the PRD. This phase is
repeatable as new comments arrive.

## Critical Rules

- **Never post comments without user approval.** Propose responses, then wait for the user to approve, modify, or reject each one.
- **Separate content changes from clarifications.** Some comments need PRD edits; others just need a reply.
- **Preserve the review trail.** Don't delete or modify existing comments.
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

### Step 1: Resolve Docs Repo and Fetch PR Comments

Read and follow `../../_shared/recipes/template-override-resolution.md`
with `WORKFLOW=prd`, `TEMPLATE_FILE=prd.md`. Per that recipe's "Using the
Resolved Files" guidance, treat the examples below (e.g., "NFR-3",
"non-goal") as illustrations of the built-in template only.

Read `.artifacts/config.json` to get the docs repo path and
`.artifacts/prd/{issue-key}/publish-metadata.json` to get the PR
number, file path, and `{branch-name}` (from the `branch` field). If
either file doesn't exist, tell the user that
`/publish` should be run first.

Determine `{owner}/{repo}` from the `docs_repo_remote` in the config.
Extract the PR number from the publish metadata. If the `pr_number` field
is missing or null, `/publish` was likely interrupted before the PR was
created — suggest the user re-run `/publish`. If the user provides a PR
number directly, use that instead.

Validate the docs repo path still exists:

```bash
git -C "{docs_repo_path}" status
```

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
python3 "$PR_COMMENTS_SCRIPT" fetch --owner {owner} --repo {repo} --pr {pr-number} --responses-log .artifacts/prd/{issue-key}/responses.jsonl --include-review-threads
```

If fetch returns non-zero, report the error to the user and stop — do
not proceed with an empty or partial comment list.

The `--responses-log` flag excludes comment IDs already addressed in
prior respond rounds. The `--include-review-threads` flag annotates
line comments with thread resolution status via GraphQL.

If no comments are found, tell the user there are no review comments yet
and suggest checking back later. Do not proceed with an empty comment
list.

### Step 2: Categorize Comments

Group comments into categories:

| Category | Action |
|----------|--------|
| **Clarification request** | Draft a reply explaining the rationale |
| **Factual correction** | Update the PRD and acknowledge |
| **Scope question** | Draft a reply; may need `/revise` |
| **New requirement** | Flag for user decision — add to PRD or defer |
| **Open question resolution** | Resolve the open question (see Step 4) |
| **Approval / positive** | Acknowledge |
| **Out of scope** | Draft a reply explaining why |

### Step 3: Propose Responses

Present each comment with a proposed response:

```markdown
## Review Comment Summary

### Comment 1 — {reviewer} on Section {N}
> {quoted comment text}

**Category:** Clarification request
**Proposed response:** {your suggested reply}
**PRD change needed:** No

### Comment 2 — {reviewer} on Section {N}
> {quoted comment text}

**Category:** Factual correction
**Proposed response:** {your suggested reply}
**PRD change needed:** Yes — update Section 3.1, requirement 3

### Comment 3 — {reviewer} on Open Questions (question 8.2)
> {quoted comment text, possibly spanning multiple replies in a thread}

**Category:** Open question resolution
**Proposed resolution:** {synthesized answer from the discussion}
**PRD change needed:** Yes — incorporate into Section {N}, remove open question 8.2

...
```

Wait for the user to approve, modify, or reject each response.

### Step 4: Apply Approved Changes

If the user edited `.artifacts/prd/{issue-key}/03-prd.md` manually since the
last workflow phase, read and follow
`../../_shared/recipes/record-manual-edit.md` with `WORKFLOW=prd` and
`ISSUE_KEY={issue-key}` before applying changes.

**Check locked decisions:** Before applying any PRD change — whether a
direct edit or an open question resolution — read the locked decisions
from `.artifacts/prd/{issue-key}/02-clarifications.md` (if it exists).
Locked decisions appear as `#### Decision (D{N})` sections within Q&A
entries. If a requested change contradicts a locked decision, flag the
conflict to the user rather than applying the change — locked decisions
are binding and cannot be overridden without explicit user approval.

**Check for design details:** If a reviewer comment or proposed change
introduces design details (specific API fields, internal architecture,
code-level mechanisms, or non-user-observable behavior), flag them and
elevate to user-facing capabilities per the "No design details" hard
limit in `../guidelines.md`. Do not incorporate design details into the PRD.

#### Resolving open questions

The resolved section guidance (from Step 1) determines whether the current
template tracks open questions as a distinct section (like the built-in
template's "Open Questions") or some other way (or not at all). When
reviewer comments relate to an unresolved question or gap in the document,
synthesize the discussion into a proposed resolution:

1. If the template has a distinct open-questions section, identify which
   entry the discussion relates to. Otherwise, identify the gap the
   discussion is resolving directly from the comment thread.
2. Read the full thread — there may be multiple reviewers with differing
   views. Synthesize the discussion into a single proposed resolution.
   Do not assume a single comment is the final answer. If reviewers
   disagree and no consensus is apparent, present the competing positions
   to the user and ask them to decide rather than fabricating a
   compromise that nobody advocated.
3. If a distinct open-question entry exists, determine the target section
   based on its **Impact** field and the resolved template's actual
   structure — e.g., in the built-in template, a scope decision becomes a
   non-goal, a constraint goes into NFRs, and a requirement clarification
   updates the relevant FR. A project override may map these differently
   (or have no numbered requirement IDs at all — see the section
   guidance). Otherwise (no such entry — the gap was identified directly
   from the comment thread per item 1 above), determine the target
   section from the resolved section guidance and the nature of the gap;
   there is no **Impact** field to consult.
4. Present the proposed resolution to the user: show what is being
   resolved, the synthesized answer, where it will be placed in the PRD,
   and the proposed text. The user may approve, correct, or rewrite the
   synthesis.
5. After user approval, incorporate the answer into the target section,
   writing it in final form as if it was always the intent (do not
   narrate the resolution).
6. If the resolved template tracks unresolved items in a structured
   location — a distinct open-questions section, or another location the
   section guidance identifies (e.g., an inline marker, a combined
   risks/open-items table) — remove or retire the resolved entry there
   once its answer has been incorporated into the target section. If
   removing the entry leaves a section empty, remove the section (heading
   and introductory text) only if the resolved template doesn't require it
   to remain present. Renumber subsequent sections to close the gap only
   if the resolved template numbers sections positionally; otherwise leave
   section numbers/headings as-is. Either way, fix any cross-references
   that pointed at the removed content.

**Update the local artifact:** Update `.artifacts/prd/{issue-key}/03-prd.md`
in the source repo.

**Editorial consistency resolution:** If the approved changes above
included document-body edits (not clarification-only replies,
rejections, or no-ops), read and follow
`../../_shared/recipes/editorial-consistency-scan.md` with
`WORKFLOW=prd`, `ISSUE_KEY={issue-key}`,
`CANDIDATE=.artifacts/prd/{issue-key}/03-prd.md`,
`SCAN_CONTEXT=respond-step4`. If the recipe returns an edited
candidate, overwrite `.artifacts/prd/{issue-key}/03-prd.md` with
the returned content before proceeding to provenance capture.
Include the resolution summary in Step 6's report to the user,
separately from the list of approved changes. If the recipe file is
unavailable or the resolution is incomplete, continue normally with
the unchanged candidate and note the status in the summary.

Read and follow `../../_shared/recipes/capture-provenance-event.md` with
`WORKFLOW=prd`, `ISSUE_KEY={issue-key}`, `PHASE=respond`,
`AUTHORING_MODE=skill`.

Read and follow `../../_shared/recipes/render-provenance-footer.md` with
`WORKFLOW=prd`, `ISSUE_KEY={issue-key}`, and `TARGET_FILE` set to the
absolute source-repo path to `.artifacts/prd/{issue-key}/03-prd.md`.

**Update the docs repo copy:** Read `.artifacts/prd/{issue-key}/publish-metadata.json`
to get `{prd-file-path}` (the PRD's location within the docs repo). If the
metadata file doesn't exist, ask the user for the file path within the docs
repo. If they provide it, write it to `publish-metadata.json` so subsequent
runs don't re-ask, then proceed with the docs repo update. If they cannot
provide it, skip the docs repo update.

Copy the updated artifact to the docs repo and commit. All git operations use
the docs repo path from `.artifacts/config.json`.

Fetch the latest state from the remote and verify the working tree is clean:

```bash
git -C "{docs_repo_path}" fetch origin
```

```bash
git -C "{docs_repo_path}" status
```

If there are uncommitted changes, ask the user before continuing.

Ensure the correct branch is checked out:

```bash
git -C "{docs_repo_path}" branch --show-current
```

If not on `{branch-name}`, check it out:

```bash
git -C "{docs_repo_path}" checkout {branch-name}
```

Fast-forward the local branch if the remote is ahead:

```bash
git -C "{docs_repo_path}" pull --ff-only
```

Ensure the target directory exists, copy the updated artifact, and commit.

Note: substitute `{prd-file-path}` into the command before running — do not
pass the placeholder literally.

```bash
mkdir -p "{docs_repo_path}/$(dirname "{prd-file-path}")"
```

```bash
cp ".artifacts/prd/{issue-key}/03-prd.md" "{docs_repo_path}/{prd-file-path}"
```

Read and follow `../../_shared/recipes/render-provenance-footer.md` with
`WORKFLOW=prd`, `ISSUE_KEY={issue-key}`,
`TARGET_FILE="{docs_repo_path}/{prd-file-path}"`.

```bash
git -C "{docs_repo_path}" add "{prd-file-path}"
```

```bash
git -C "{docs_repo_path}" commit -m "PRD {issue-key}: address review feedback"
```

```bash
git -C "{docs_repo_path}" push
```

**Post the reply** as a PR comment (see "Posting replies" below).

#### Clarification-only replies

For comments that only need a reply (no PRD changes), post the reply directly.

#### Posting replies

Write the reply to a temp file to avoid shell metacharacter issues.
Use the file-writing tool (Write) to create the file — do not use a
shell heredoc, as reply content containing the delimiter string would
break the heredoc.

Write `{approved reply text}` to `.artifacts/prd/{issue-key}/tmp-reply.md`.

Route each comment based on its `type` field from the fetch output:

**When `type` is `"line_comment"`**, reply in-thread using the comment's
`id`:

```bash
python3 "$PR_COMMENTS_SCRIPT" reply --owner {owner} --repo {repo} --pr {pr-number} --body-file .artifacts/prd/{issue-key}/tmp-reply.md --comment-id {id}
```

**When `type` is `"review"` or `"top_level"`**, post a top-level PR
comment (omit `--comment-id`):

```bash
python3 "$PR_COMMENTS_SCRIPT" reply --owner {owner} --repo {repo} --pr {pr-number} --body-file .artifacts/prd/{issue-key}/tmp-reply.md
```

After each successful reply, record the `id` in the responses log:

```bash
python3 "$PR_COMMENTS_SCRIPT" log --responses-log .artifacts/prd/{issue-key}/responses.jsonl --comment-id {id}
```

**If the log command fails (non-zero exit), stop immediately** — do not
post the next reply.  Continuing without logging would allow duplicate
replies on the next respond round.

Delete the temp file after posting:

```bash
rm .artifacts/prd/{issue-key}/tmp-reply.md
```

### Step 5: Update Response Log

Write or update `.artifacts/prd/{issue-key}/05-review-responses.md`:

```markdown
# Review Responses — {issue-key}

## Round {N} — {date}

### Comment by {reviewer} on Section {N}
- **Comment:** {summary}
- **Category:** {category}
- **Response:** {what was replied}
- **PRD change:** {Yes/No — description if yes}

### Open question 8.2 resolved — {reviewer} thread on Open Questions
- **Comment:** {summary of discussion thread}
- **Category:** Open question resolution
- **Response:** {what was replied}
- **PRD change:** Yes — resolved open question 8.2, incorporated into Section 3.2 as NFR-3
```

### Step 6: Report to User

Summarize:
- How many comments were addressed
- How many PRD changes were made
- Whether any comments remain unresolved
- Whether there are outstanding review requests

## Output

- PR comments posted (with user approval)
- `.artifacts/prd/{issue-key}/03-prd.md` (updated if needed)
- `.artifacts/prd/{issue-key}/05-review-responses.md`

## When This Phase Is Done

Report your results:
- Comments addressed and responses posted
- PRD changes made
- Outstanding items

Then **re-read the controller** (`controller.md`) for next-step guidance.
