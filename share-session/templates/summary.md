# Summary Format

## Sources

The summary lets a maintainer understand the problem before opening the log.
Follow [the shared content rules](../../_shared/content-rules.md), and leave
out credentials.

Base it on what the user tells you and, only if they allowed reading the chat, on its end,
as printed by the `show` command. The maintainer has the log for the rest.

## Template

```markdown
# <One line: what failed>

## What the user wanted

<Their goal, in their words where possible.>

## What went wrong

<What they saw, and what they expected instead.>

## Where it happened

<Workflow and phase, such as ux-design /prototype, and the step reached.>

## Errors

<Exact messages from the conversation, or "None shown".>

## Already tried

<Retries and workarounds, with their results, or "Nothing yet".>
```

## Gaps and guesses

Write `Unknown` where neither the user nor the conversation has the answer.
Keep any guess about the cause out of the summary, or label it as a guess.
