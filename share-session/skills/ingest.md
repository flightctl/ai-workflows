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
   `"current": true`. If there is none, as is normal in Cursor and OpenCode outside T3
   Code, take the one whose `first_message` matches how this chat began.
2. Ask the user to open a new chat and paste one line, with the ID filled in:
   `Use share-session to share my chat <id>`, or
   `Use share-session to report a workflow problem in my chat <id>`
3. Stop. If no entry matches, give the line without an ID; the new chat can offer a
   list.

Continue here only when the user says they cannot or do not want to open a new one.

## Step 2: Find the problem chat

**With a link or ID:** pass what the user gave you, unchanged, as `--session`. Always put
it in single quotes, since the shell runs commands inside double quotes. If it contains a
single quote itself, pass only the ID. IDs have only letters, digits, `-`, `_` and `.`; the
script ignores any other chat, so never pass an ID with other characters. An ID works, and so does a link, a path, or a command such as
`claude --resume <id>`, as long as it contains the ID. So does a T3 Code thread link
(`t3-thread://...`), which leads to the tool that ran the thread. T3 Code links
work only on the computer that ran the thread; the script says so when it is a
different one.

**Without one**, or when it is not found:

```bash
python3 "{script}" list
```

The output is a JSON list, newest first. Each entry has `tool`, `id`, `updated`,
`folder`, `same_folder`, `first_message`, and `current`. Leave out this chat,
which is the `current` entry or the one that began with the user's request to you.
Show up to five others as "when, which tool, and what you first asked", without
IDs, and let the user choose. Use `--limit` to look further back and `--tool` to
search only `claude`, `codex`, `cursor`, `opencode`, or `pi`.

OpenCode lists only the current project's chats and shows its own title as
`first_message`. If a chat is missing, run the command from the folder where the
problem happened.

Exit code 2 means that the chat could not be found or read; the message says why.
Explain it in plain words and offer the nearest alternative, such as choosing from the
list. If Python is missing or the tool keeps no log, say that the log cannot be read.
To share the chat, offer to write a summary from what the user tells you. To report a
problem, go on without the chat: skip the steps that need it, write "Not available" as the
session ID, and `/draft` works from the user's account.

## Step 3: See how it ended

```bash
python3 "{script}" show --session '<link or id>'
```

This prints the masked end of the chat. Use it to learn the workflow, the phase and how it
ended. There may be no error: a workflow can report success and still not do what the user
expected. `/draft` reads the rest of the chat.

## Step 4: Ask what is still unclear

- Does the user want to **share the chat** or **report a problem** with a workflow?
  Most requests already say.
- What were they trying to do, what went wrong, and what did they expect instead? Accept
  "I don't know". There can be several problems. Do not ask them for the cause, for proof,
  or to run anything again.

## Step 5: Save the workspace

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
