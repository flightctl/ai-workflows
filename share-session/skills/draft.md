---
name: draft
description: Describe the problem as a GitHub issue, or as a comment on an issue that already covers it.
---

# Draft

Describe what the user saw, so that a maintainer can take it from there. Do not look for
the cause, read the workflow's instructions to explain it, or suggest a fix. Nothing is
posted in this phase.

If the user gave feedback on an existing draft, change that draft, repeat the checks in
Step 3, and go to "When this phase is done".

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
  --limit 30 --json number,title,url
```

Without `gh`, the same search works without signing in:
`https://api.github.com/search/issues?q=repo:flightctl/ai-workflows+is:issue+is:open+<words>`.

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

Describe steps and errors in your own words instead of quoting the chat. Leave out
names, customers, project and product details, internal hosts, links, ticket numbers,
file paths from the user's computer, and the chat's ID or link.

## Step 3: Check the draft

Do this after every change, also when the user asked for the change or wrote the text.

- Everything in it is what the user said or what the chat shows.
- Nothing private from the list in Step 2 is in it.
- A stranger could not tell who the user is, or what they were working on. If they
  could, make it more general. If that is not possible, delete the draft and keep the
  report private.

## When this phase is done

Show each draft and where it would go. Then return to the controller for the next step.
