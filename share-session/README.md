# Share Session

For when a chat with an AI assistant went wrong. It does one of two things:

- **Share the chat:** saves it as one private, masked zip that you can send to whoever
  is helping you.
- **Report a problem:** checks whether one of these workflows caused it, and suggests a
  GitHub issue if others would hit it too.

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
  collect --> share
  collect --> investigate --> draft --> publish
  investigate -.-> share
  draft -.-> share
```

The assistant stops after each step and asks before the next one. If you prefer
commands, use the installed name: `/share-session:collect <link or ID>` in Claude Code,
or `/share-session-collect <link or ID>` in Cursor. The other steps work the same way.

| Step | What happens |
|------|--------------|
| `/collect` | Finds the chat, and asks what you were trying to do and what went wrong if that isn't clear |
| `/share` | Shows what the zip will contain and the exact path, and saves it only there once you agree |
| `/investigate` | Reads the chat and compares it with the workflow's own instructions. It never runs the failed workflow again |
| `/draft` | Searches existing issues and pull requests, then drafts a new issue or a comment |
| `/publish` | Shows the exact text and where it goes, and posts it only after you approve. One post at most for each chat |

To share a chat, only the first two steps run. Sharing never leads to an issue.

When reporting a problem:

- If an open issue already covers it and your chat adds nothing new, or an open pull
  request fixes it, you get the link instead of a draft.
- If it is already fixed, you are told to update.
- If the cause is local or unclear, nothing is drafted, and you can still save the zip
  for a maintainer.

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

Notes, the masked copy that the assistant reads, and drafts are kept in
`.artifacts/share-session/{reference}/`. The masked copy is deleted at the end.

## Prerequisites

- Python 3.10 or later
- For OpenCode chats: the `opencode` command, which the script uses to read them
- For searching and posting issues: `gh`, or another GitHub integration that you are
  signed in to
