---
name: publish
description: Post the draft the user chose, after they approve its exact text and place.
---

# Publish

Post at most one new issue or one comment for this chat. If `{ws}/04-published.md`
exists, one was already posted: give the user that link, and stop.

## Step 1: Choose the draft

If there is more than one `{ws}/03-issue-<n>.md`, list them, each with where it would
go. Let the user choose one, or none. Do not post the others: offer their text for the
user to keep.

Check the sentence about the private log: it belongs in the text only if
`{ws}/01-chat.md` says that the zip was saved.

## Step 2: Preview, and ask

Show all of this together, then ask whether you may post it:

- **What it is:** a new issue, or a comment on an existing one.
- **Where it goes:** the repository `flightctl/ai-workflows` for a new issue, or
  the number, title and link of the exact issue for a comment.
- **The full text**, with the title for a new issue.
- That it will be public under their GitHub account.

Approval covers only what was shown. If the kind, the destination or the text
changes, show all of it again and ask again. Silence, choosing a draft, starting this
phase, or approval of the zip is not approval to post.

## Step 3: Post it

Post once, to the approved place, from a file with exactly the approved text:

```bash
gh issue create --repo flightctl/ai-workflows --title "<title>" --body-file <file>
gh issue comment <number> --repo flightctl/ai-workflows --body-file <file>
```

If the result is unclear, look for the issue before trying again. Without GitHub
access, say that nothing was posted, and give the user the text.

Write the link to `{ws}/04-published.md`.

## When this phase is done

Give the user the link. Then return to the controller for the next step.
