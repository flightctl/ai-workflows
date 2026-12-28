# Issue Format

The first two lines are for the workflow only. Post what is below them, with the title
passed separately. Leave out optional sections that do not apply.

The title names the workflow and the failure, such as `demo-video: <what fails>`.

```markdown
Title: <title, or "none" for a comment>
Goes to: <new issue in flightctl/ai-workflows, or the number, title and link of an issue>

## What happened

<What the user saw, in one or two sentences.>

## What was expected

<The result, and the instruction that promises it, if there is one.>

## Evidence

- <Link to file and lines, at a commit>: <what it says or does>
- <What happened in the session, step by step, in your own words>

## Why this is general

<Why others would hit it: the instruction or script that leads to it.>

## Suspected cause

<Your explanation, marked as unconfirmed. Leave out if there is none.>

## Suggested fix

<Only when the evidence points to one. Leave out otherwise.>

## Version

- <package> <version>, commit <short hash, or "unknown">
- Still present on `main` at <short hash>: yes
- <AI tool and version>, <model>

Drafted by an AI assistant with share-session <version>, and approved
by the reporter. A private log is available from the reporter, reference
`<reference code>`.
```

Include the sentence about the private log only when `01-chat.md` says that the zip was
saved.
