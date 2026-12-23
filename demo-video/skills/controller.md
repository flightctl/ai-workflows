---
name: controller
description: Dispatches the demo-video phases and recommends the next one.
---

# Demo Video Controller

## Phases

1. **Setup** (`/setup`), `setup.md`: agree on and check access to the UI and the
   voice.
2. **Plan** (`/plan`), `plan.md`: learn the feature, verify it, write the scenes
   and narration. To revise an existing script at any later point, follow
   `../references/script-format.md` instead.
3. **Rehearse** (`/rehearse`), `rehearse.md`: find the real selectors, build the
   shots and the reset, pass one full dry run from a clean reset.
4. **Narrate** (`/narrate`), `narrate.md`: one voice clip per shot.
5. **Record** (`/record`), `record.md`: one filmed clip per shot, or a
   reshoot of single shots.
6. **Mix** (`/mix`), `mix.md`: all shots become the final video.
7. **Review** (`/review`), `review.md`: the user approves or flags on a page,
   and each flag gets its cheapest fix. Works on the rehearsal, on single shots,
   and on the whole video.

## Workspace

`.artifacts/demo-video/{demo}/` in the product's repo, where `{demo}` is a short
slug. In every phase `{ws}` is its absolute path and `{skill}` is this skill's
directory (the parent of this file's). Create or complete it with
`"{skill}/scripts/init.sh" "{ws}"`, which never overwrites. If git doesn't ignore
`.artifacts/`, add it to `.git/info/exclude`.

| File | Written by | Purpose |
|------|------------|---------|
| `script.md` | plan | Scenes, actions and narration: the single source |
| `demo.config.json` | setup | URL, credentials location, viewport, pace, voice |
| `NOTES.md` | every phase | User decisions, environment facts, UI lessons, status |
| `steps.js` | setup, rehearse | Login, then one function per shot |
| `reset.sh` | rehearse | Return to a clean start |
| `build/` | `build_script.py` | Shot timings and the readable script; generated |
| `shots/` | probe, rehearse | One screenshot per shot; both sides of each join after a reshoot; `state.json`, where each shot left the browser |
| `out/voice/` | narrate | Voice clips and `manifest.json` |
| `out/shots/` | record | Filmed clips (`<shot>.prev.mp4` is the previous one) and `manifest.json` |
| `out/preview/`, `out/check/` | review, record | Each shot with its voice, and picture sheets of it |
| `out/final.mp4`, `.srt`, `final-timeline.json` | mix | The deliverable |
| `out/progress.log` | `reset.sh`, scripts | Progress of every long step, in one place |
| `out/shot-times.json` | rehearse, record | How long each shot last took, for the time left |
| `edits.json` | review | Pause, speed and cut adjustments per shot |
| `feedback/` | review, record | One file per round of flags, with frames; `approved.json`; `checked.json` from the picture check |

After any edit to `script.md`, run
`python3 "{skill}/scripts/build_script.py" "{ws}"`. If it fails, fix the script and
build again before any later step: the other scripts refuse timings that weren't
built from the current `script.md`.

## Executing a phase

1. Read `../guidelines.md` if you haven't in this session: its hard limits apply to
   every phase. Then read `{ws}/NOTES.md` if the workspace exists. It carries decisions from
   earlier sessions; follow them without re-asking.
2. Locate the phase file: read and follow
   `../../_shared/recipes/phase-override-resolution.md` with
   WORKFLOW=`demo-video`, PHASE_FILE=`{phase}.md`. Then read the resolved file and
   follow it. Before rehearse and record, run
   `node "{skill}/scripts/check-ui.js" "{ws}"`; before narrate, run
   `python3 "{skill}/scripts/voice.py" "{ws}" preflight`. If one fails, fix it
   through `setup.md` first.
3. Update `NOTES.md`: new decisions, lessons, and the status line.
4. Report the result, recommend a next phase, and **stop for the user**.

Run anything longer than a couple of minutes (reset, rehearsal, filming, voice
generation) in the background, and give the user:

- roughly how long it will take, and which step comes last
- `tail -f "{ws}/out/progress.log"`, with the real path: every step reports there, also
  when you chain them

Leave following the log to the user. Read its last lines when they ask how it's going,
or when the job runs well past the estimate. A running step writes about every 15
seconds, except while encoding one clip, so silence for two minutes means it died.

## What to recommend

```text
setup -> plan -> rehearse -> narrate + record -> review shots -> mix -> review video
                    ^______________________________|____________________|
```

- Narrate and record don't depend on each other, so either can go first or both
  can run at once. Two exceptions want the voice first: `;live` shots are filmed
  for as long as their voice clip lasts, and a slow computer shouldn't generate
  voice while filming.
- `voice.source` is `none`: skip narrate. Everything else is the same, and the
  result is silent with subtitles, timed from the word count. The script keeps
  its narration, so a voice can still be added later without filming again.
- After a passed rehearsal, offer `/review` on its screenshots.
- After record, recommend `/review` on the shots. Recommend mix once they are
  approved, but mix earlier if the user would rather judge the whole video.
- Feedback given in chat is a round too: same fixes, same cost grouping.
- Script text changed: `/narrate` redoes only the changed clips. An action or
  screen changed: `/rehearse`, then `/record` for only those shots.
- Started without a command: no workspace means `/setup`; otherwise continue from
  the status in `NOTES.md`.
