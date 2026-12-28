---
name: draft
description: Describe the problem as a GitHub issue, or as a comment on an issue that already covers it.
---

# Draft

Describe what the user saw, so that a maintainer can take it from there. Do not look for
the cause, read the workflow's instructions to explain it, or suggest a fix. Nothing is
posted in this phase.

To change an existing draft, use `/revise` instead.

The repository is `flightctl/ai-workflows` on GitHub. It is public. Use `gh` or
another GitHub integration that the user has already signed in to.

## Step 1: Check whether it was already reported

A search sends its words to GitHub before the user has approved anything. Use only
the public names of workflows and phases in ai-workflows, and a generic description of
the problem. Never use error text, or any other text from the chat. If the problem
cannot be described that way, skip the search and say so.

Use one or two words at a time, because every word must match:

```bash
gh search issues --repo flightctl/ai-workflows --state open "<words>" \
  --limit 100 --json number,title,url
```

Without `gh`, the same search works without signing in:
`https://api.github.com/search/issues?per_page=100&q=repo:flightctl/ai-workflows+is:issue+is:open+<words>`.
If a search returns 100 results, there may be more: narrow it with another word. If you
cannot, tell the user that a report of the same problem may have been missed.

Read the likely matches. If one describes the same problem, show it to the user and ask
whether it is theirs. If so, draft a comment only when this case adds something new, and
otherwise give them the link. If the search fails, tell the user instead of saying that
nothing was found.

## Step 2: Write the draft

Use `01-chat.md`, what the user says, and the end of the chat, as printed by
`python3 "{script}" show --session '<session id>'`. Ask the user when something is
missing instead of guessing.

Write `{ws}/02-issue-<n>.md` with `../templates/issue.md`, one file for each separate
problem. Only one can be posted, as `/publish` explains. Delete earlier drafts that no
longer apply, so that they cannot be posted.

## Step 3: Check the draft

Check it against "Every draft" in `../guidelines.md`.

## When this phase is done

For each draft:

Show it in full, as the user decides from this whether to publish:

- **What it is:** a new issue, or a comment on an existing one.
- **Where it goes:** the repository `flightctl/ai-workflows` for a new issue, or the
  number, title and link of the exact issue for a comment.
- **The full text**, with the title for a new issue.
- That publishing makes it public under their GitHub account, without another question.

Right after showing it, copy the file to `{ws}/shown/` under the same name. `/publish` posts
only a draft that is the same as that copy.

Then return to the controller for the next step.
