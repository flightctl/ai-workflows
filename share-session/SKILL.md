---
name: share-session
version: 0.1.0
description: >-
  Saves a chat that went wrong as a private zip for a maintainer, and can describe a
  problem in an ai-workflows workflow as a GitHub issue. Use when a user wants to
  share, export or send a chat, or to report a problem with a workflow.
  Activated by commands: /ingest, /share, /draft, /revise, /publish.
---
# Share Session Workflow

1. If the user invoked a specific command (e.g. `/share`), read
   `commands/{command}.md` and follow it.
2. Otherwise, read `skills/controller.md` and follow it. Start with `/ingest`,
   whether the user wants to share a chat or to report a problem.

If a step fails, stop, explain it in plain words, and offer to retry. Do not go on to
the next phase.

Principles and hard limits for every phase are in `guidelines.md`. Read it before
acting.
