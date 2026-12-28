# Share Session

For when a chat with an AI assistant went wrong. It does one of two things:

- **Share the chat:** saves it as one private, masked zip that you can send to whoever
  is helping you.
- **Report a problem:** describes a problem with one of these workflows as a GitHub
  issue, and saves the chat for the maintainers if you allow it. You only say what you
  expected and what you got; finding the cause is their job. It doesn't need an error: a
  workflow can report success and still not do what you expected.

You don't need to be technical, and you don't need to type commands: answer in your own
words and the assistant runs the steps.

## How to start

Open a **new** chat, so that the problem chat stays as it was, and say one of these:

- "share my previous chat"
- "use share-session to share my chat `<link or ID>`"
- "use share-session to report a workflow problem in my chat `<link or ID>`"

It finds chats from Claude Code, Codex, Cursor, OpenCode and Pi, and the new chat can be
in a different tool. T3 Code thread links work too, on the computer that ran the thread.

## Phase Flow

```mermaid
graph TD
    ingest([ingest]) --> share
    ingest --> draft
    share -->|to report a problem| draft
    draft --> revise
    revise --> revise
    draft --> publish
    revise --> publish
```

## Phases

| Phase | Command | Purpose | Artifact(s) |
|-------|---------|---------|-------------|
| Ingest | `/ingest` | Find the chat, and learn what you were trying to do and what went wrong | `01-chat.md` |
| Share | `/share` | Save the chat as a private zip at a path you agree to | The zip, `summary.md` |
| Draft | `/draft` | Check whether the problem was already reported, then write the bug report | `02-issue-{n}.md` |
| Revise | `/revise` | Change the draft as you ask, and keep it in the template | Updated `02-issue-{n}.md` |
| Publish | `/publish` | Post the draft you have seen as a GitHub issue or comment | `03-published.md` |

The assistant stops after each phase and asks before the next one, so you can also just
answer "yes". To type the commands, use their installed names, such as
`/share-session:ingest` in Claude Code or `/share-session-ingest` in Cursor.

## Typical Flow

**To share a chat:**

```text
/ingest <link or ID of the chat>
  → finds the chat, or lists recent ones by tool and time to choose from
  → asks whether it may read the chat
  → asks what you were trying to do and what went wrong, if that isn't clear
  → writes .artifacts/share-session/{reference}/01-chat.md

/share
  → shows what the zip will contain and the exact path
  → saves {reference}.zip there once you agree
  → you send the zip privately to whoever is helping
```

**To report a problem with a workflow:**

```text
/ingest <link or ID of the chat>
  → finds the chat, and asks whether it may read it
  → asks what went wrong and what you expected
  → writes .artifacts/share-session/{reference}/01-chat.md

/share (optional)
  → asks whether you allow saving the chat for the maintainers
  → if you do, saves {reference}.zip for you to send privately

/draft
  → checks whether the problem was already reported
  → reads the relevant parts of the chat if you allowed it, and asks only about what is missing
  → writes the bug report using templates/issue.md: description of the problem,
    actual results, expected results
  → shows the exact text and where it would go
  → writes 02-issue-1.md

/revise (as needed)
  → changes the draft as you ask, and keeps the three parts
  → shows the new version
  → repeatable

/publish
  → posts the draft you have seen, without asking again
  → gives you the link
  → writes 03-published.md
```

Sharing a chat never leads to an issue. If the problem was already reported and your chat
adds nothing new, you get the link instead of a draft. One report posts one issue or
comment at most.

## Bug Report Template

Every report has the same three parts, also after your edits. The actual results keep
apart what you saw, what the agent said, and what the recorded tool results show:

```text
Description of the problem:

Actual results:

Expected results:
```

For bugs in your own product, use `report-bug` instead.

## Privacy

- The assistant asks before it reads the chat, and separately before it saves a zip. If you
  don't want it read, it works from what you tell it.
- The zip stays on your computer, and you send it yourself. The skill never uploads it.
  It avoids folders it knows are synced to the cloud, such as OneDrive, but cannot
  recognize every sync service.
- Common passwords, keys, email addresses and your user name are masked, and images are
  removed. Names, customer details and file contents can remain, so treat the zip as
  confidential and keep it out of public issues.
- GitHub issues are public, so they describe the problem without quoting your chat.

## Artifacts

Notes and drafts are kept in `.artifacts/share-session/{reference}/`. For a report, the
masked conversation is also there while `/draft` reads it, and is deleted right after.

## Prerequisites

- Python 3.10 or later
- For OpenCode chats: the `opencode` command, which the script uses to read them
- For searching and posting issues: `gh`, or another GitHub integration that you are
  signed in to
