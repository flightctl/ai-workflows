---
name: investigate
description: Compare the problem chat with the workflow's own instructions, and decide whether others would hit the problem.
---

# Investigate

Run this only when the user wants to report a problem with a workflow or skill, and
only in a new chat.

If `{ws}/01-chat.md` lists several problems, decide on each one separately: they can
have different causes and answers.

## Step 1: Get a readable copy

If `{ws}/chat/` does not exist yet, make a masked copy to read:

```bash
python3 "{script}" bundle --session '<session id>' \
  --summary-file "{ws}/01-chat.md" --out "{ws}/chat.zip"
python3 -m zipfile -e "{ws}/chat.zip" "{ws}/chat"
```

Then delete `chat.zip`. If the script says that the folder is synced, move to a
temporary workspace as the controller describes, and retry there.

- `transcript.md` has the whole conversation, with long tool output shortened.
- `raw/` has the full tool output, and the logs of any subagents.
- `environment.json` has the tool and model. Its `ai_workflows` part describes
  the installation now, not when the problem happened.

## Step 2: Read it

A long chat does not fit in one read. Find your way first, then read closely:

1. List the user's messages: search `transcript.md` for lines that are exactly
   `## User`, and read what follows each. A remark can also be the `comment` of a
   quoted reply.
2. Find the moment the user describes, and search for errors, retries,
   corrections and interruptions.
3. Read everything from the start of that phase to the end of the problem, in
   parts. Read `raw/` where shortened output matters.

Note line numbers in `transcript.md` for each fact, for your own checking. A
message can appear twice when a chat was resumed; count it once. A long chat can
also contain summaries that the agent wrote of its earlier part. Use them to find
the original messages, not as evidence.

Read only this chat. Open another one only if the user names it.

Cursor logs have tool calls but no results. When the evidence depends on a
missing result, the answer is "unsure".

## Step 3: Compare with the instructions

Find the package that ran, such as `demo-video`, and the phase. Read its files
in `~/.ai-workflows/`: `SKILL.md`, then the controller, phase, reference and
script files that apply to that step.

First confirm that the user really ran this copy. Look for:

- **A different source:** a skill with the same name from another repository, or
  a package that ai-workflows does not contain.
- **A project override:** `.workflows/<workflow>/` in the project's folder.
- **Local edits:** `git -C ~/.ai-workflows status --short`, or commits that are
  not in the published repository.

A problem in any of these belongs to its owner, unless the published
ai-workflows package has the same fault. Packages sometimes move here from
another repository. In that case judge the published copy by reading it, and say
in the report that the session ran a different copy.

Then find the version that the chat **loaded**. An agent keeps using the
instructions it read, even if the repository is updated before the problem
happens. So find where the chat read the file, and use the time of that record,
not of the problem. The records in `raw/` have timestamps, except in Cursor:

```bash
git -C ~/.ai-workflows rev-parse "HEAD@{<date and time>}"
git -C ~/.ai-workflows show <commit>:<path of the file>
```

Check it against the text that the chat read, when `raw/` has it: the text decides.
The version is unknown when the chat does not show when or what it read, when the
two do not match any commit, or when Git warns that its history does not go back
that far.

## Step 4: Decide whether it is general

Ask: **can I point to an instruction or script that would fail the same way for
someone else?** Read the lines again and try to prove yourself wrong. Look for a
setting, an instruction elsewhere, or a user choice that explains it better. If
something was unavailable, such as Jira, check whether the workflow would have
used it for this step.

| Answer | When | What to do |
|---|---|---|
| Yes | A line is wrong, missing, unclear or contradicts another, and it leads to what happened without anything special about this user | Write down the cause and the lines. An issue can be drafted |
| No | Local setup, access, the network, the AI tool itself, another repository's skill, or an agent that ignored a clear instruction once | Explain the cause and what the user can do now. Nothing is drafted |
| Unsure | The evidence is incomplete, or fits more than one cause | Say what is missing. Nothing is drafted |

A missing instruction counts only when the workflow promises the result, or when
its absence would cause the same problem for others. A preference about style or
features is a suggestion: say so in the issue, and do not call it a failure.

Judge from this chat and the instructions, without running anything again. If they are
not enough, the answer is "unsure".

## Step 5: Save the findings

Write `{ws}/02-findings.md`, with one section per problem:

```markdown
## Problem <n>: <short name>

- **Verdict:** general | not general | unsure
- **Cause:** <what led to it, or what is missing to tell>
- **Instruction or script:** <package, file and lines, at commit <hash or "unknown">>
- **What happened:** <step by step, in your own words, with transcript.md line numbers>
- **Version the session loaded:** <package version and commit, or "unknown">
- **What the user can do now:** <or "Nothing">
```

If an earlier `03-issue-<n>.md` covers a problem that is no longer "general", delete it.

## When this phase is done

Give the user a verdict on every problem they described, in plain words. Mention other
problems that you noticed. Then return to the controller for the next step.
