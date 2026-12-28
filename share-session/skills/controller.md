---
name: controller
description: Dispatches the share-session phases and recommends the next one.
---

# Share Session Controller

## Phases

1. **Ingest** (`/ingest`), `ingest.md`: find the problem chat, and learn what the
   user wanted and what went wrong.
2. **Share** (`/share`), `share.md`: save the chat as a private, masked zip at a path
   the user approves.
3. **Draft** (`/draft`), `draft.md`: describe the problem as a new issue, or as a
   comment on an issue that already covers it.
4. **Revise** (`/revise`), `revise.md`: change a draft as the user asks, and keep it in
   the bug report template. Repeatable.
5. **Publish** (`/publish`), `publish.md`: post the draft that the user has seen,
   without asking again. Never start it unless the user asks for it.

## Workspace

`.artifacts/share-session/{ref}/` in the current folder. `{ref}` is the reference code
that `/ingest` chooses. In every phase `{ws}` is the workspace's absolute path and
`{script}` is `../scripts/share_session.py`, relative to this file. The script needs
Python 3.10 or later.

| File | Written by | Purpose |
|------|------------|---------|
| `01-chat.md` | ingest | The chat, the request, and the problems in the user's words |
| `summary.md` | share | The summary that goes into the zip |
| `transcript.md` | draft | The whole masked conversation. Deleted as soon as it has been read |
| `02-issue-{n}.md` | draft, revise | One draft for each problem |
| `shown/02-issue-{n}.md` | draft, revise, publish | A copy of the draft as the user last saw it |
| `payload.json` | publish | The title and text of the approved draft, as sent to GitHub |
| `03-published.md` | publish | The attempt to post, then the link to what was posted |

The files are private. Create the workspace with `mkdir -p -m 700`. Before writing
anything else, write `.artifacts/share-session/.gitignore` with the single line `*`, which
keeps Git away from everything in that folder. In a Git repository, confirm it with
`git check-ignore -q` and the path of `01-chat.md` in the workspace.

Use a new folder from `mktemp -d` as the workspace instead when that check fails, or when
the current folder is synced to a cloud service or cannot be written to. If a workspace
already exists, move its files there first. Tell the user that later phases must then run
in this chat.

## Executing a phase

1. Read `../guidelines.md` if you haven't in this session.
2. For any phase after ingest, find the workspace: use the one from this chat, or let
   the user choose when there are several. Without one, run ingest first.
3. Locate the phase file: read and follow
   `../../_shared/recipes/phase-override-resolution.md` with
   WORKFLOW=`share-session`, PHASE_FILE=`{phase}.md`. Then read the resolved file and
   follow it.
4. Tell the user the result, recommend a next step, and **stop for the user**.

## What to recommend

```text
ingest -> share                                          (share a chat)
ingest -> [share] -> draft -> [revise] -> publish        (report a problem)
```

| After | Recommend |
|-------|-----------|
| Ingest, to share a chat | `/share`. Do not suggest an issue |
| Ingest, to report a problem | `/share`: ask whether they allow saving the chat, to send it to the maintainers privately. If not, `/draft` |
| Ingest, to report a problem without a chat | `/draft` |
| Share, to share a chat | Done |
| Share, to report a problem | `/draft` |
| Draft | `/revise` if the user wants to change anything, otherwise `/publish` |
| Revise | Another `/revise` round, or `/publish` |
| Draft: already reported | Done. If the zip was saved, it can help with that issue |
| Publish | Done. If the zip was saved, remind the user to send it privately |

Ask in plain words, such as "May I save a copy of that chat for the maintainers?". A
"yes" starts the phase. It never counts as approval for reading the chat, or for a path or
a public text that the user has not seen.

Any change to a draft goes through `/revise`, also a small one, one given in chat, or one
that comes up while publishing. That keeps the draft in the template and checked.

## When the user is done

Tell them where the workspace is, and delete it if they ask.
