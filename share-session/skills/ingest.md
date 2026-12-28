---
name: ingest
description: Find the chat that went wrong, and learn what the user wanted and what happened.
---

# Ingest

Find the problem chat. The script searches Claude Code, Codex, Cursor, OpenCode, and
Pi, so this chat can be in a different tool from the problem chat.

## Step 1: Check that this is a new chat

If the problem happened in this chat, working here would add unrelated messages to it.
Do this instead:

1. Run `python3 "{script}" list --limit 5` and take the `id` of the entry with
   `"current": true`. There may be none, as is normal in Cursor and OpenCode outside T3
   Code.
2. Ask the user to open a new chat and paste one line, with the ID filled in:
   `Use share-session to share my chat <id>`, or
   `Use share-session to report a workflow problem in my chat <id>`
3. Stop. If no entry is the current one, give the line without an ID; the new chat can
   offer a list.

Continue here only when the user says they cannot or do not want to open a new one.

## Step 2: Find the problem chat

**With a link or ID:** pass what the user gave you, unchanged, as `--session`. Always put
it in single quotes, since the shell runs commands inside double quotes. If it contains a
single quote itself, pass only the ID. IDs have only letters, digits, `-`, `_` and `.`; the
script ignores any other chat, so never pass an ID with other characters. An ID works, and so
does a link, a path, or a command such as `claude --resume <id>`, as long as it contains the
ID. So does a T3 Code thread link (`t3-thread://...`), which leads to the tool that ran the
thread. T3 Code links work only on the computer that ran the thread; the script says so when
it is a different one.

**Without one**, or when it is not found:

```bash
python3 "{script}" list
```

The output is a JSON list, newest first. Each entry has `tool`, `id`, `updated` and
`current`, and no text from the chat. Leave out the `current` entry, which is this chat.
Show up to five others by tool and time only, and let the user choose. If no entry is
`current`, say that the newest one can be this chat. Use `--limit` to look further back and
`--tool` to search only `claude`, `codex`, `cursor`, `opencode`, or `pi`.

The script lists chats without opening them, so the list can include an empty chat or one
that a tool started by itself. Do not open chats to help the user choose. Ask when it was
and which tool they used.

OpenCode lists only the current project's chats. If a chat is missing, run the command from
the folder where the problem happened.

Exit code 2 means that the chat could not be found or read; the message says why.
Explain it in plain words and offer the nearest alternative, such as choosing from the
list. If Python is missing or the tool keeps no log, say that the log cannot be read.
To share the chat, offer to write a summary from what the user tells you. To report a
problem, go on without the chat: skip Steps 3 and 4, write "Not available" as the session
ID, and `/draft` works from the user's account.

## Step 3: Ask before reading the chat

The chat is private, and choosing it or giving its link is not permission to read it. Ask,
and wait for the answer: "May I read that chat? I would see its text, with common passwords
and personal details masked. For a report I would also make a temporary copy on this
computer, and delete it right after reading." You do not need to ask if the user already
said clearly that you may read it.

This is separate from saving a zip, which `/share` asks about. A "yes" to one is never a
"yes" to the other.

If they decline, do not open the chat, now or in a later phase: no `show`, no copy, and no
other way to read its log. Skip Step 4 and work from what they tell you.

## Step 4: See how it ended

```bash
python3 "{script}" show --session '<link or id>'
```

This prints the masked end of the chat. Use it to learn the workflow, the phase and how it
ended. There may be no error: a workflow can report success and still not do what the user
expected. `/draft` reads the rest of the chat. If this does not look like the chat that the
user means, go back to Step 2.

## Step 5: Ask what is still unclear

- Does the user want to **share the chat** or **report a problem** with a workflow?
  Most requests already say.
- What were they trying to do, what went wrong, and what did they expect instead? Accept
  "I don't know". There can be several problems. Do not ask them for the cause, for proof,
  or to run anything again.

## Step 6: Save the workspace

```bash
python3 "{script}" save-path --session '<link or id>'
```

This saves nothing. It prints the chat's `tool` and `session_id`, and a suggested `path`
for the zip, which is `null` when no folder is suitable. If `note` is not empty, tell the
user, since it can mean that part of the conversation is in another chat.

Without a chat, there is no ID to compare: always create a new workspace, unless the user
wants to go on with an earlier report. Skip the search below.

Search the existing `.artifacts/share-session/*/01-chat.md` files for that `session_id`.
If one has it, use that workspace and update its file, so that what was already saved or
posted for this chat stays known.

Otherwise create a workspace as the controller describes. Its **reference code**, `{ref}`,
is the file name in `path` without `.zip`, or `ai-session-<date>-<time>` without a path.
Write `01-chat.md`:

```markdown
# <reference code>

- **Request:** share the chat | report a problem
- **Session ID:** <session_id>
- **Tool:** <tool>
- **Reading the chat:** allowed | declined
- **Note:** <note, or "None">
- **Workflow and phase:** <or "Unknown">
- **Suggested zip path:** <path, or "None: ask the user for a folder">

## What the user wanted

## What went wrong

1. <One entry per problem, in the user's words, with what they expected instead>
```

## When this phase is done

Tell the user which chat you found and what you understood. Then return to the
controller for the next step.
