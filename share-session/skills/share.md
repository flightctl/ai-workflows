---
name: share
description: Save the problem chat as a private, masked zip at a path the user approves.
---

# Share

Save one zip with the raw data, which the user can send to whoever helps them. The
workflow never sends it. When reporting a problem this step is optional: if the user does
not want it, continue without it.

## Step 1: Agree on what is saved, and where

Start from the suggested path in `{ws}/01-chat.md`, keeping `{ref}.zip` as the file
name. The user can agree to this also when they declined that you read the chat: the script
makes the zip without showing you its text. Before asking, tell the user:

- **What is in it:** the masked chat with its logs, details of the tool and computer,
  and a short summary. Say in a sentence or two what the summary will say.
- **Where it goes:** the full path of the file on their own computer. The workflow does not
  send it, but a cloud service that syncs that folder would.
- **What it is for:** they can send it privately to the person helping.

Then ask whether to save it there. They can choose another folder, outside any Git
repository. In that case add the file name, show the full path again, and ask for
approval of that.

The script refuses folders it knows are synced, such as OneDrive, but cannot recognize
every service. So ask the user to choose another folder if they sync this one, and say
that iCloud can sync the Desktop and Documents folders if they choose one of those on a
Mac.

## Step 2: Write the summary

Write `{ws}/summary.md` with `../templates/summary.md`. Base it on `01-chat.md` and on
the end of the chat, as printed by `python3 "{script}" show --session '<session id>'`. If
`01-chat.md` says that reading the chat was declined, use only what the user told you.
The maintainer has the log for the rest.

For a report, start with the line `Reference: {ref}`, which the issue mentions too.

## Step 3: Save the zip

```bash
python3 "{script}" bundle --session '<session id>' \
  --summary-file "{ws}/summary.md" --out "<approved path>"
```

Allow the command two minutes, since very long conversations can take about one. If a
sandbox blocks the approved path, request permission to write there.

The zip is saved at that path or not at all, so give the whole path, with the file name. With exit code 2, explain the message in
plain words. If saving failed, show another exact path and ask again before using it.
If the log cannot be read, give the user the summary text to send instead.

Only when the command is killed by force, or the computer stops, can an unfinished file
stay behind. Then the same path is refused as taken. If you know that the file is from
that attempt, ask the user whether to delete it, or suggest another path.

The output is JSON with the zip's `path`, its `files`, the `redactions` by type, and any
`warnings`. For Codex, read each redaction count as "at least": the zip can hold two
copies of the chat, and text that is in both is not counted twice.

| File | Content |
|---|---|
| `summary.md` | The summary you wrote |
| `transcript.md` | Readable conversation, with long tool output shortened |
| `environment.json` | Tool, model, operating system, and the ai-workflows versions installed now, which can differ from the ones that the chat used |
| `raw/` | The masked session log, plus subagent logs, saved tool output, and Codex's own copy of the chat when present |

## Step 4: Tell the user

Add the line `- **Zip saved:** <path>` to `{ws}/01-chat.md`. Then say where the zip is,
and in your own words:

- The script masks common passwords, keys, email addresses, and the computer's
  user name, and removes images. It cannot recognize everything.
- The conversation can still contain people's names, customer details, and file
  contents. They can check before sending: `transcript.md` is the easiest to
  read, but it is shortened. `raw/` holds the full text, and
  `environment.json` describes their computer and tools.
- They should send it privately to the person helping, and keep it off public places
  such as GitHub issues.

Mention every entry in `warnings`, and the note in `01-chat.md`, since they mean that
something is missing.

## When this phase is done

Return to the controller for the next step.
