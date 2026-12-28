# Issue Format

The first two lines are for the workflow only. Post what is below them, with the title
passed separately. A comment needs only what is new, the version and the closing lines.

The title names the workflow and the problem, such as `demo-video: <what went wrong>`.

```markdown
Title: <title, or "none" for a comment>
Goes to: <new issue in flightctl/ai-workflows, or the number, title and link of an issue>

## What I was trying to do

<The goal, in general words, with the workflow and phase.>

## What happened

<What the user saw, step by step, including any error in your own words.>

## What I expected

<What should have happened instead, or "Unknown".>

## Already tried

<Retries and workarounds, with their results. Leave out if there were none.>

## Version

- <workflow> <version>, ai-workflows commit <short hash>, as installed when reporting
- <AI tool>

Drafted by an AI assistant with share-session <version>, and approved
by the reporter. A private log is available from the reporter, reference
`<reference code>`.
```

Take the version from the `SKILL.md` of the workflow in `~/.ai-workflows/`, and the
commit from `git -C ~/.ai-workflows rev-parse --short HEAD`. Write "unknown" when you
cannot tell.

Include the sentence about the private log only when `01-chat.md` says that the zip was
saved.
