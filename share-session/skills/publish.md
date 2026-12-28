---
name: publish
description: Post the draft that the user has seen.
---

# Publish

Post at most one new issue or one comment for this report.

Starting this phase is the user's approval to post the draft that `/draft` or `/revise`
showed them. Do not ask for it again.

## Step 1: Check for an earlier attempt

If `{ws}/03-published.md` exists, go by its first line only. A pending comment also has a
link, to the issue it was meant for.

- **`Status: Posted`:** the report was already posted. Give the user the link, and stop.
- **`Status: Pending`:** an earlier attempt did not finish, so its result is unknown.
  Look for it as Step 4 explains. Go on only when it is confirmed that nothing was posted.

## Step 2: Pick the draft

With one `{ws}/02-issue-<n>.md`, use it. With several, use the one that the user named, or
ask which one. Do not post the others: offer their text for the user to keep. Without a
draft, recommend `/draft` and stop.

Read the file again and check it against "Every draft" in `../guidelines.md`, since the user
can edit it directly. Check the title and the text separately for private details. The
sentence about the private log belongs in it only if `{ws}/01-chat.md` says that the zip was
saved. If anything has to change, post nothing:
say what is wrong, recommend `/revise`, and stop.

Then prepare exactly what the user last saw:

```bash
rm -f "{ws}/payload.json"
python3 "{script}" payload --draft "{ws}/02-issue-<n>.md" \
  --shown "{ws}/shown/02-issue-<n>.md" --out "{ws}/payload.json"
```

It writes the title and the text to `payload.json`, and prints the `endpoint` to post to.
With exit code 2, post nothing. If the first two lines are not in the form that
`../templates/issue.md` gives, recommend `/revise` and stop. If the draft differs from the
copy, or there is no copy, show the draft as `/revise` does, with its place and full
text, update the copy, and stop. The user can then start `/publish` again.

## Step 3: Post it

If you have no GitHub access, do not try. Say that nothing was posted, and give the user
the text.

First write `{ws}/03-published.md` with `Status: Pending` as its first line, then the time,
where it goes, the title, and the full text that you are about to post.

Then post `payload.json` once, with the `endpoint` that the script printed:

```bash
gh api --hostname github.com --method POST "<endpoint>" \
  --input "{ws}/payload.json" --jq .html_url
```

Never put the title or the text into a command, since the shell can change them or run
parts of them. With another GitHub integration, pass the `title` and `body` from
`payload.json` unchanged.

Replace the content of `03-published.md` with `Status: Posted` and the link. If GitHub
clearly refused the post, delete the file and tell the user why.

## Step 4: If the result is unclear

After a timeout or an interrupted attempt, it may still have been posted. Look on GitHub
for an issue by the user with the title and text in `03-published.md`, or for a comment by
the user with that text on that issue.

- **Found:** replace the content of `03-published.md` with `Status: Posted` and its link, and
  give the user the link.
- **Confirmed that it is not there:** delete `03-published.md`. You can try again.
- **Cannot check:** leave the file as it is. Tell the user that you do not know whether it
  was posted, and where to look. The next `/publish` checks again.

## When this phase is done

Give the user the link, and say whether it is a new issue or a comment. Then return to the
controller for the next step.
