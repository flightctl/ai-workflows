---
name: record
description: Film one clip per shot, or reshoot single shots.
---

# Record

Only when the user asked for a recording. `run.js` is
`node "{skill}/scripts/run.js"`. It goes through the shots in order in one browser
session, so the cursor and the page carry over from each clip to the next.

## Film everything

1. **Check readiness.** The last dry run passed from a clean reset, and neither
   `steps.js` nor any action has changed since. Otherwise go to `rehearse.md`.
2. **Reset**, with `"{ws}/reset.sh"`.
3. **Film**, in the background: `run.js "{ws}" --record`. It takes about as long as
   the dry run, waits included, plus typing and live shots at real speed, plus encoding.
4. **If a shot fails**, the clips before it are kept. Fix it, reset, and film the
   rest: `--only` with the failed shot and every later one, comma-separated.
5. **Check picture against voice**, below.

## Reshoot single shots

Reset, then `run.js "{ws}" --record --only 3.7,4.2`. It replays the earlier shots
quickly without filming, films the named ones and stops. Their voice clips and
every other shot stay as they are.

Look at each `shots/join-*.png` it prints: the end of one shot beside the start
of the next. The cursor, open menus and data must match. If a relative time or a
status differs visibly, reshoot the neighbour too.

If a shot changes state in a new way (another name, another choice), later shots
that show it need reshooting as well.

## Check picture against voice

After filming, after reshooting, and again whenever voice clips changed:
`python3 "{skill}/scripts/check.py" "{ws}"`. For every shot that is new or changed it
writes a sheet of pictures, and prints which picture is on screen at each time and
the words that start there. Pictures run left to right, two per row. One that
doesn't change is there once.

For each sheet:

1. **Before reading the words**, write one line per picture: page, what the cursor
   is on, the names, numbers and statuses that matter. You planned these shots,
   so you tend to see what should be there.
2. Compare that with the words. Each sentence must fit both its pictures, the one
   where it starts and the one where it ends. Look for: a result
   named before it shows, a page already left, a name, number or label that
   differs, the cursor on something else, a page still loading, a half-typed
   field, an error message, private data, blurry text.
3. Fix what is clearly wrong: reorder or reword the script, use `edits.json` (see
   `mix.py`), or fix `steps.js` and reshoot. Collect the reshoots into one run, and
   ask before the reset if the user's go-ahead didn't cover it.
4. Mark the shot: `check.py "{ws}" done 3.7`, or `done 3.7 "<one sentence>"` when
   you're unsure. The user sees that sentence on the shot. This is never an
   approval; only the user approves.

Sentence times come from word counts and can be off by a second. If a mismatch
could be just that, look at frames around it with `ffmpeg -ss` on
`out/preview/<shot>.mp4`. Pictures don't show movement or sound, so never report
those as checked.

## Details

- The highlight ring is a rehearsal aid; add `--ring` if the user wants it
  filmed.
- A reshoot keeps the previous clip as `<shot>.prev.mp4`, and removes the shot's
  `cut` from `edits.json`, because it was timed on the old clip.

**Done when** every shot has a clip, the joins look right, and `check.py` prints no
more shots. Tell the user what you fixed and which shots carry a note. Tell the
user the environment still holds the demo's end state, and recommend `/review`
of the shots. If settings were changed for the demo (`NOTES.md`), say so, and offer to
undo them once no more reshoots are expected.
