---
name: review
description: Let the user approve or flag on a page, then apply the cheapest fix for each flag.
---

# Review

The user points at problems instead of describing them. Three stages:

- **`rehearsal`**: the dry run's screenshots beside the script. Offer it before
  filming, when changing a screen is still cheap.
- **`shots`**: each filmed shot on its own, with its voice. The user approves it or
  flags moments in it. This is the main review. It works before the voice exists,
  but an approval given then lapses when the voice arrives. **Approve all** approves
  every shot not flagged, watched or not; they still have to send.
- **`video`**: the whole video, last. Here the user looks for what single shots
  can't show: order, pace, repetition, and how shots join.

An approval holds until that shot's clip, voice or edits change. After a fix, the
page shows only the shots that need another look.

## 1. Open the page

Use the stage the user asked for: `rehearsal` for the dry run, `shots` for single
shots, `video` for the whole video. If they named none, use `rehearsal` when nothing is
filmed yet, `video` when a mix was just made, and otherwise `shots`. Then, in the
background:

```bash
python3 "{skill}/scripts/review.py" "{ws}" --stage <stage>
```

Give the user the link it prints. It exits when they send, with the path of the
saved round. They can send before finishing all shots. If you aren't told when a
background command ends, ask the user to say when they've sent. If it stops
early, their marks are kept as a draft.

The link works on this machine only. From another one, prefer a tunnel
(`ssh -L <port>:127.0.0.1:<port> <host>`). `--host` with this machine's LAN
address also works, unencrypted, so only with the user's agreement.

**Done when** the page has exited with `FEEDBACK SAVED`.

## 2. Read the round

`python3 "{skill}/scripts/feedback.py" "{ws}"` lists the open flags of the latest
`feedback/round-NNN.json`. If `approved` is true in that file, say so and recommend the next
step: mix after `shots`, nothing after `video`. `notReviewed` lists shots still
waiting. Otherwise look at every item's `frame`. Each item has `shot`, `tag`,
`note` and `cost`. Filmed ones also have `time` in the reviewed video,
`clipOffset` in seconds of the shot's own clip (the unit `edits.json` uses), and
`where` that falls.

| Tag | Fix |
|-----|-----|
| `narration` | `feedback.py "{ws}" apply <n>`, after verifying any new product claim |
| `mispronounced` | `voice.spoken` entry, or reword; regenerate the clip |
| `too-fast`, `too-slow` | Punctuation and `[pause]`, or another seed; regenerate the clip |
| `pause-too-long`, `after-narration` | Lower `gap`. If the action is still running then, use `speed` or `cut` |
| `pause-too-long`, `before-narration` | Lower `lead`, or `speed` or `cut` the action before the voice |
| `pause-too-short` | Raise `gap` after the narration, or `lead` before it |
| any pause, `during-narration` | Change `[pause]` in the script; regenerate the clip |
| `cut` | `feedback.py "{ws}" apply <n>` |
| `out-of-sync` | `lead` or `;after` if the voice is early, `cut` or `speed` if it is late. If it covers two things, split the shot |
| `wrong-screen`, `cursor-unclear` | Fix `steps.js`, then reshoot that shot |
| `private-data` | `cut` if the stretch can go, else reshoot. Don't share the current video |
| `other` | Read the note and the frame |
| rehearsal tags | Fix `script.md` and `steps.js`, then a new dry run |

`edits.json` is described at the top of `mix.py`. A cut must not remove a click
the viewer needs to see. With no voice, `narration` changes need no new clip.

**Done when** every open flag has a fix chosen from its frame and note, or a question
for the user.

## 3. Agree on the work

`cost` is the page's estimate; correct it where the frame shows otherwise. Tell
the user, grouped by cost, what you'll change, naming each shot. Ask only about
items you can't interpret. Say if anything needs a reshoot, since that means a
reset, and collect all reshoots into one run.

**Done when** the user gives the go-ahead. It covers the reset, the reshoots and the
voice clips it names.

## 4. Apply and hand back

Reshoot first, then make the edits, because a reshoot removes the shot's cuts.
`apply` refuses a cut that was chosen on the clip before a reshoot. Look for the same
part in the new clip: if it's still there, add its new times to `edits.json`; then
close the flag either way.
Do "Check picture against voice" in
`record.md` for the changed shots. Close every other flag
with `feedback.py "{ws}" close <n> "<one short sentence>"`, adding `--not-fixed` if
it isn't. The scripts keep the round's file, so don't edit it by hand. The next page lists
them with links.

**Done when** `feedback.py` lists no open flags. Open the page again for the
changed shots. If the flags came from `video`, mix again after that.
