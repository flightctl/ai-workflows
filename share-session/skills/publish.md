---
name: publish
description: Post the draft the user chose, after they approve its exact text and place.
---

# Publish

Post at most one new issue or one comment for this report. If `{ws}/03-published.md`
exists, one was already posted: give the user what it says, and stop.

## Step 1: Choose the draft

If there is more than one `{ws}/02-issue-<n>.md`, list them, each with where it would
go. Let the user choose one, or none. Do not post the others: offer their text for the
user to keep.

Read the file again and check it against "Every draft" in `../guidelines.md`, since the user
can edit it directly. The sentence about the private log belongs in it only if
`{ws}/01-chat.md` says that the zip was saved. If anything has to change, recommend
`/revise` and stop.

## Step 2: Preview, and ask

Show all of this together, then ask whether you may post it:

- **What it is:** a new issue, or a comment on an existing one.
- **Where it goes:** the repository `flightctl/ai-workflows` for a new issue, or
  the number, title and link of the exact issue for a comment.
- **The full text**, with the title for a new issue.
- That it will be public under their GitHub account.

If the user wants a change, use `/revise`, then come back to this step.

Approval covers only what was shown. If the kind, the destination or the text
changes, show all of it again and ask again. Silence, choosing a draft, starting this
phase, or approval of the zip is not approval to post.

## Step 3: Post it

Post once, to the approved place, from a file with exactly the approved text:

```bash
gh issue create --repo flightctl/ai-workflows --title "<title>" --body-file <file>
gh issue comment <number> --repo flightctl/ai-workflows --body-file <file>
```

If you have no GitHub access, do not try. Say that nothing was posted, and give the user
the text.

If the result is unclear, for example after a timeout, it may still have been posted.
Look for a new issue by the user with the same title, or for a comment by the user with
the same text on that issue. Try again only when you have confirmed that it is not there.
If you cannot check, tell the user that you do not know whether it was posted, and where
to look.

Write the link to `{ws}/03-published.md`, or "Unknown" and the place to look when you
could not check.

## When this phase is done

Give the user the link. Then return to the controller for the next step.
