---
name: narrate
description: Produce one voice clip per shot.
---

# Narrate

The voice was chosen in setup (`voice.source` in `demo.config.json`):

- **`voicebox`**: start at step 1.
- **`user`**: the user, or another engine, saves `{ws}/out/voice/<shot>.wav`
  (PCM WAV) with the text from `build/demo-script.md`. Run
  `voice.py "{ws}" adopt`, then go to step 3.
- **`none`**: skip this phase and recommend `/record`. If the user now wants a
  voice, go to `setup.md`, step 2.

`voice.py` is `python3 "{skill}/scripts/voice.py"`.

## 1. One sample first

Generate only the first shot in `{ws}/build/shots.json` whose `tts` isn't empty:
`voice.py "{ws}" generate <shot>`. Give the user the
clip and wait for their verdict on voice, pace and pauses.

- Product terms misread: add a regex and its spoken form to `voice.spoken`, such
  as `{"\\b1\\.5\\b": "one point five"}`. Write
  numbers as words ("AMD sixty-four"). Spacing letters out helps some terms
  ("T P M") and leaves gaps in others ("A M D"), so try each one.
  Then use `--force`, because the script text didn't change.
- Sentences run together: fix punctuation or add `[pause]` in `script.md`.
- Tags such as `[laugh]` and delivery instructions work only on some engines.
  The Qwen voice-cloning model reads tags aloud. Check before relying on one.

**Done when** the user has heard the sample and approved it.

## 2. Generate the rest

`voice.py "{ws}" generate`, in the background. On a CPU expect several times
real time, and leave the machine otherwise idle. Interrupted runs resume.
After a change of voice (profile, engine, model size or language) it redoes every
clip made with another one, and `mix.py` stops until that is done.

**Done when** `generate` exits without naming a failed shot.

## 3. Check

`voice.py "{ws}" check` transcribes each clip and flags mismatches. You can't
hear the clips, so say that. A flag can be the transcriber's error, except that
`NEGATION DIFFERS` always gets reworded: if software misheard it, a viewer may
too. For adopted
clips without Voicebox, skip the check. Redo a clip that is really wrong: change
the text or the spoken form, or change `voice.seed` and use `--force <shot>`. The
previous one stays as `<shot>.prev.wav`. To go back to it, copy it over
`<shot>.wav` and run `voice.py "{ws}" adopt <shot>`, but only if it says the
current text in the current voice: adopting records it as such. To get old words
back, restore them in `script.md` and run `build_script.py` first. Without adopting, `mix.py` stops at the
replaced file and `generate` redoes it.

If shots are filmed already, run `python3 "{skill}/scripts/mix.py" "{ws}" shots` once
the clips are final, generated or adopted: it names `;live` shots whose footage is
now shorter than the voice. Those need a reshoot, so tell the user.

The user judges the voice together with the picture, in `/review`, so don't ask
for a separate approval here.

**Done when** every shot with narration has a clip and each flag is fixed or
explained, and the user knows which filmed shots need a reshoot. Recommend `/record`. If the shots are filmed already, do "Check picture
against voice" in `record.md` for the changed ones, then recommend `/review`.
