---
name: share-session
version: 0.1.0
description: >-
  Packages an AI assistant conversation into a zip that a maintainer can debug.
  Use when a user wants to share, export or send a session, chat or thread, or
  says a workflow got stuck or misbehaved and wants to show someone.
---

# Share Session

Give the user one zip to send to whoever helps them. Assume they are not
technical: use plain words, and run every command yourself.

1. Work from a new chat, so the problem chat stays as it was. If this is the
   problem chat, follow "Started in the problem chat" in
   [references/collecting.md](references/collecting.md) and stop there.
2. Find the problem chat from the link or ID the user gave, or let them pick
   from a list, as [references/collecting.md](references/collecting.md) explains.
3. Ask only what is still unclear: what were you trying to do, and what went
   wrong? Accept "I don't know".
4. Show the exact path where the zip will be saved, and get the user's approval.
5. Write the summary from [references/summary.md](references/summary.md) to a
   temporary file and create the zip. Delete the temporary file at the end, also
   when no zip was saved.
6. Tell the user where the zip is, and pass on the privacy note.

**Boundaries:** The zip stays on the user's computer; the user sends it. Package
the problem as it is, and leave fixing it to a separate request.
