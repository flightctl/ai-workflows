---
name: plan
description: Learn and verify the feature, then write the timed demo script.
---

# Plan

Records nothing. To revise an existing script, follow only
`../references/script-format.md`.

## 1. Learn the feature

Read its docs, design and UI code. List everything it introduces, then mark
each item as shown, mentioned, or left out. Settle with the user only what you
can't infer: audience, target length, product version to name, terms to use or
avoid.

**Done when** every item on the list has a mark.

## 2. Run the story by hand

This needs a clean environment, so the reset rule in `../guidelines.md` applies.

**First without the UI.** If the product has a CLI or API, run the whole story
through it, from the first scene to the last, before opening any UI flow. That
includes the failure scenes and the on-screen actors (users, clients, traffic).
Broken setup, wrong data and product bugs show up here in seconds; found halfway
through a UI walk, they cost the walk. For each scene:

- check the end result where it lands (the client got the file), not only that
  the command was accepted
- capture the state it produces and **how long the system takes to get there**
- note how an artifact made on camera reaches the actors

Fix what fails and rerun from that scene. Keep the working commands in the
workspace, as a script if there are more than a few: they are the quickest way to
tell a product problem from a selector problem later.

Do only the steps that have no CLI or API in the UI. With neither, run the whole
story in the UI.

**Then in the UI.** Reset, and look at each planned screen once. The CLI pass
proves the product works, not what the UI shows: confirm the labels, defaults,
disabled buttons, error texts and any step the UI does differently. Leave
selectors to rehearse.

**Done when** the CLI or API pass has run through every scene it can, and each
planned scene has been seen in the UI, or the user has been told it can't be shown.

## 3. Shorten the waits

Every dry run, recording and reshoot sits through the backend waits again, even
though the viewer never does. For each wait of more than about 10 seconds, find out
what the product is waiting for (a polling interval, a scheduled job, a cache, a build,
a retry delay) in its docs, configuration and source. Take the first of these that works:

1. Lower a supported setting on the demo environment, under the settings rule in
   `../guidelines.md`. The product then does the same thing by itself, only sooner.
2. Prepare the slow part in `reset.sh`, if it happens before the story starts, or let
   several scenes share one wait.
3. Accept it.

The product runs unpatched, and every result comes from the flow on screen, so the
viewer sees its real cause. Use a "refresh" or "run now" action where a real user would,
on camera; a hidden API call or command that hurries a step along breaks that.
Narration that mentions timing states what a user gets by default.

**Done when** `NOTES.md` lists every such wait as shortened or accepted, and the user
knows roughly how long one full run will wait.

## 4. Shape the scenes

Open with the problem, build one concrete story with named things, and end with
a short recap. Then:

- Pick data so one object shows several rules at once (one label kept, one
  overridden, one dropped).
- Show the gate before the pass: something waits, we act, it goes through.
- Put irreversible actions last.
- Hide long commands behind short wrapper scripts with one line of output.
- Take the shortest route a person would take. Don't go back to a list page just
  to open the next item.

**Done when** every item marked "shown" belongs to a scene, and each scene starts from
the state the one before it leaves.

## 5. Write `script.md`

Follow `../references/script-format.md` to its finish line: how to split scenes into shots, the timing
marks, and narration that sounds right when spoken.
