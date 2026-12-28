---
name: publish
description: Post the draft that the user has seen.
---

# Publish

Post at most one new issue or one comment for this report. If `{ws}/03-published.md`
exists, one was already posted: give the user what it says, and stop.

Starting this phase is the user's approval to post the draft that `/draft` or `/revise`
showed them. Do not ask for it again.

## Step 1: Pick the draft

With one `{ws}/02-issue-<n>.md`, use it. With several, use the one that the user named, or
ask which one. Do not post the others: offer their text for the user to keep. Without a
draft, recommend `/draft` and stop.

Read the file again and check it against "Every draft" in `../guidelines.md`, since the user
can edit it directly. The sentence about the private log belongs in it only if
`{ws}/01-chat.md` says that the zip was saved. If anything has to change, post nothing:
say what is wrong, recommend `/revise`, and stop.

## Step 2: Post it

Post once, to the place in the first two lines of the draft, from a file with exactly the
text below them:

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

Give the user the link, and say whether it is a new issue or a comment. Then return to the
controller for the next step.
