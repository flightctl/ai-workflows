---
name: controller
description: Dispatches the share-session phases and recommends the next one.
---

# Share Session Controller

## Phases

1. **Collect** (`/collect`), `collect.md`: find the problem chat, and learn what the
   user wanted and what went wrong.
2. **Share** (`/share`), `share.md`: save the chat as a private, masked zip at a path
   the user approves.
3. **Investigate** (`/investigate`), `investigate.md`: compare the chat with the
   workflow's own instructions, and decide whether others would hit the problem.
4. **Draft** (`/draft`), `draft.md`: search existing issues, and draft a new issue or
   a comment. Also changes a draft after feedback.
5. **Publish** (`/publish`), `publish.md`: post the draft the user chose, after they
   approve its exact text and place.

## Workspace

`.artifacts/share-session/{ref}/` in the current folder. `{ref}` is the reference code
that `/collect` chooses. In every phase `{ws}` is the workspace's absolute path and
`{script}` is `../scripts/share_session.py`, relative to this file. The script needs
Python 3.10 or later.

| File | Written by | Purpose |
|------|------------|---------|
| `01-chat.md` | collect | The chat, the request, and the problems in the user's words |
| `summary.md` | share | The summary that goes into the zip |
| `chat/` | investigate | A masked copy of the chat, for reading |
| `02-findings.md` | investigate | The cause and the verdict for each problem |
| `03-issue-{n}.md` | draft | One draft per cause |
| `04-published.md` | publish | The link to what was posted |

The files are private. Create the workspace with `mkdir -p -m 700`. In a Git
repository, first run `git check-ignore -q .artifacts/share-session/x`. If it fails,
add `.artifacts/` to the file that `git rev-parse --git-path info/exclude` names. Use a
new folder from `mktemp -d` as the workspace instead when the current folder is synced
to a cloud service or cannot be written to. If a workspace already exists, move its files
there first. Tell the user that later phases must then run in this chat.

## Executing a phase

1. Read `../guidelines.md` if you haven't in this session.
2. For any phase after collect, find the workspace: use the one from this chat, or let
   the user choose when there are several. Without one, run collect first.
3. Locate the phase file: read and follow
   `../../_shared/recipes/phase-override-resolution.md` with
   WORKFLOW=`share-session`, PHASE_FILE=`{phase}.md`. Then read the resolved file and
   follow it.
4. Tell the user the result, recommend a next step, and **stop for the user**.

## What to recommend

```text
collect -> share                                          (share a chat)
collect -> investigate -> draft -> publish                (report a problem)
                 |__________|_________|-> share           (the zip is always offered)
```

| After | Recommend |
|-------|-----------|
| Collect, to share a chat | `/share`. Do not suggest investigating |
| Collect, to report a problem | `/investigate` |
| Investigate: general problem | `/draft`. Mention that the private zip is available too |
| Investigate: not general, or unsure | `/share`, so that a maintainer can look at the chat |
| Draft | `/share` first if the user wants the zip, since the issue can then mention it. Then `/publish` |
| Draft: nothing to post | `/share`, if they still want a maintainer to look |
| Publish | `/share` if there is no zip yet and the user wants one. Otherwise done |
| Share, during a report | The next phase of the report that is still open |

Ask in plain words, such as "Shall I look into what went wrong?". A "yes" to that
question starts the phase. It never counts as approval for a path or a public text that
the user has not seen.

## When the user is done

Delete `chat/` from the workspace, also when they stop halfway, since it is a copy of
a private conversation. Tell them where the rest is, and delete that too if they ask.
