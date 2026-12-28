# Share Session

For when a chat with an AI assistant went wrong. It does one of two things:

- **Share the chat:** saves it as one private, masked zip that you can send to whoever
  is helping you.
- **Report a problem:** describes a problem with one of these workflows as a GitHub
  issue, and saves the chat for the maintainers if you allow it. You only say what went
  wrong; finding the cause is their job.

You don't need to be technical, and you don't need to type commands: answer in your own
words and the assistant runs the steps.

## How to start

Open a **new** chat, so that the problem chat stays as it was, and say one of these:

- "share my previous chat"
- "use share-session to share my chat `<link or ID>`"
- "use share-session to report a workflow problem in my chat `<link or ID>`"

It finds chats from Claude Code, Codex, Cursor, OpenCode and Pi, and the new chat can be
in a different tool. T3 Code thread links work too, on the computer that ran the thread.

## Steps

```mermaid
flowchart LR
  ingest --> share
  ingest --> draft --> publish
  draft -. changes .-> revise --> publish
  share -. to report a problem .-> draft
```

The assistant stops after each step and asks before the next one. If you prefer
commands, use the installed name: `/share-session:ingest <link or ID>` in Claude Code,
or `/share-session-ingest <link or ID>` in Cursor. The other steps work the same way.

| Step | What happens |
|------|--------------|
| `/ingest` | Finds the chat, and asks what you were trying to do and what went wrong if that isn't clear |
| `/share` | Shows what the zip will contain and the exact path, and saves it only there once you agree |
| `/draft` | Checks whether the problem was already reported, then describes it as a new issue or a comment, and shows the exact text and where it would go |
| `/revise` | Changes the draft as you ask, as often as you like, and keeps it in the template below |
| `/publish` | Posts the draft that you have seen, without asking again. One post at most for each report |

To share a chat, only the first two steps run. Sharing never leads to an issue. When
reporting a problem, `/share` is optional. If the problem was already reported and your
chat adds nothing new, you get the link instead of a draft.

### The bug report

Every report has the same three parts, also after your edits:

```text
Description of the problem:

Actual results:

Expected results:
```

For bugs in your own product, use `report-bug` instead.

## Privacy

- The zip stays on your computer, and you send it yourself. The skill never uploads it.
  It avoids folders it knows are synced to the cloud, such as OneDrive, but cannot
  recognize every sync service.
- Common passwords, keys, email addresses and your user name are masked, and images are
  removed. Names, customer details and file contents can remain, so treat the zip as
  confidential and keep it out of public issues.
- GitHub issues are public, so they describe the problem without quoting your chat.

## Files

Notes and drafts are kept in `.artifacts/share-session/{reference}/`.

## Prerequisites

- Python 3.10 or later
- For OpenCode chats: the `opencode` command, which the script uses to read them
- For searching and posting issues: `gh`, or another GitHub integration that you are
  signed in to
