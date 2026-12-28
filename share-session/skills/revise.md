---
name: revise
description: Change a draft as the user asks, and keep it in the bug report template.
---

# Revise

Apply the user's changes to a draft from `/draft`. This phase can be repeated. Nothing is
posted in it.

## Step 1: Read the current draft

Read `{ws}/02-issue-<n>.md`, or ask which one when there are several. Read it again even
if you wrote it in this chat, since the user can also edit the file directly. Without a
draft, recommend `/draft` and stop.

If the first line of `{ws}/03-published.md` is `Status: Posted`, one was already posted: say
so and give the user the link. A change here does not change what was posted. If it is
`Status: Pending`, change nothing yet: recommend `/publish`, which first finds out whether
that attempt was posted, and stop.

## Step 2: Apply the changes

Change only what the user asked for, and keep it in `../templates/issue.md`:

- **Keep the three headings**, with the same words and in the same order. Do not add,
  rename, merge or remove any, also when the user's own text has other headings or none.
- **Put each statement where it belongs:** what the problem is and how it came up under
  the description, what the user saw under the actual results, and what should have
  happened under the expected results. Split the user's text when it covers more than one.
- **Keep the accounts apart** under the actual results: what the user reports, what the
  agent said, and what the tool results show. If the user's change contradicts the chat,
  record it as what the user reports, and keep the disagreement visible.
- **Keep the user's meaning.** Do not drop part of their text to fit the template. If you
  cannot tell where something belongs, ask.
- **If a section becomes empty**, ask the user what belongs there. Write "Unknown" if they
  do not know.

A change to the title, or to where the draft would go, goes in the first two lines.

## Step 3: Check the draft

Check the whole draft against "Every draft" in `../guidelines.md`, also when the user
wrote the text or edited the file. If something they asked for is private, say what you
left out or made more general, and why.

## When this phase is done

Say what changed. Show it in full, as the user decides from this whether to publish:

- **What it is:** a new issue, or a comment on an existing one.
- **Where it goes:** the repository `flightctl/ai-workflows` for a new issue, or the
  number, title and link of the exact issue for a comment.
- **The full text**, with the title for a new issue.
- That publishing makes it public under their GitHub account, without another question.

Right after showing it, copy the file to `{ws}/shown/` under the same name. `/publish` posts
only a draft that is the same as that copy.

Then return to the controller for the next step.
