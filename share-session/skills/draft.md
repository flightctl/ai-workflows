---
name: draft
description: Describe the problem as a GitHub issue, or as a comment on an issue that already covers it.
---

# Draft

Describe the problem well enough that a maintainer can take it from there. Do not look for
the cause or suggest a fix. Nothing is posted in this phase.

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

## Step 2: Read the relevant parts of the chat

Do this only if `{ws}/01-chat.md` says that reading the chat is **allowed**. That the user
agreed to a zip is not enough. If it says "declined", or there is no chat, skip this step:
do not open the chat or an existing copy of it. Draft from the user's account alone, and
say in the draft that the session was not checked.

The problem can be anywhere in the chat, not only at its end. Write the whole
masked conversation to a new file each time, since the chat can have gone on:

```bash
rm -f "{ws}/transcript.md"
python3 "{script}" show --session '<session id>' --out "{ws}/transcript.md"
```

Search it for the lines that are exactly `## User`, and for the workflow and the result
that the user describes. Then read those parts closely, and note:

- **The goal, and the workflow and phase** that ran.
- **Why the user expected this result:** a requirement they agreed on in the chat, an
  answer they gave, or an instruction of the workflow that the chat shows.
- **The steps** that led to the result.
- **What the agent claimed**, such as "all tests pass".
- **What the recorded tool results show.** Long results are shortened, and Cursor saves
  none, so say when a result is missing.
- **The version of the workflow** that the chat loaded, from the `version` line where it
  read the workflow's `SKILL.md`, and the commit if the chat shows it.

Delete `{ws}/transcript.md` as soon as you have your notes, before you ask the user
anything, since it is a copy of a private conversation. Delete it also when you stop early,
such as after an error. Write it again if you need it.

## Step 3: Ask about the gaps

Ask only for what `01-chat.md` and the chat do not answer, in one message, such as what the
user found when they checked the output. Accept "I don't know", and write "Unknown" for it.
Do not guess.

## Step 4: Write the draft

Write `{ws}/02-issue-<n>.md` with `../templates/issue.md`, one file for each separate
problem. Only one can be posted, as `/publish` explains. Delete earlier drafts that no
longer apply, so that they cannot be posted.

## Step 5: Check the draft

Check it against "Every draft" in `../guidelines.md`.

## When this phase is done

For each draft:

Show it in full, as the user decides from this whether to publish:

- **What it is:** a new issue, or a comment on an existing one.
- **Where it goes:** the repository `flightctl/ai-workflows` for a new issue, or the
  number, title and link of the exact issue for a comment.
- **The full text**, exactly as it is in the file, with the title for a new issue.
- That publishing makes it public under their GitHub account, without another question.

Right after showing it, copy the file to `{ws}/shown/` under the same name. `/publish` posts
only a draft that is the same as that copy.

Then return to the controller for the next step.
