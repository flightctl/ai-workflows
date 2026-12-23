# Writing `script.md`

## Shots

Split each scene into **shots**: one thing on screen, plus the sentences about
it. Start a new shot whenever the narration moves on to something else on the
screen, and give a result its own shot. A shot can then be filmed, voiced,
approved and redone without touching the others. Most have one to three
sentences.

```markdown
### 4.2 The pending order
- **Screen:** Orders list.
- **Action:** Point at the new order, then at its status.
- **Wait for:** Order listed <!--sys=4;after-->
- **Narration:**
  > The order has arrived. [pause 0.4] But nobody has approved it yet, so it waits.
```

`sys` is the seconds of filmed action, without waits, which are off camera. After
the number, add what applies:

- `;after`: the narration describes the result, so it starts once the action is
  done
- `;fast`: speed the action up to fit the narration, for long typing or form
  filling
- `;live`: the screen keeps moving (a chart, a spinner, a log), so it is filmed
  for the length of the narration instead of frozen

## Narration

- Write for the ear: short sentences, one idea each, full stops instead of
  colons, no lists longer than three, commas around spoken name and value pairs
  ("region, europe").
- `[pause 0.3]` to `[pause 0.6]` between ideas. Subtitles never show it. Put it
  only between full sentences, and keep a lead-in ("Now, the bad day.") in the
  same shot as what it introduces: a gap there sounds like a mistake.
- Tell things in the order the screen shows them. Don't mention the final state
  ("we leave it disabled") while its settings are still being explained.
- Avoid sentences that turn into their opposite if one sound is lost: "that
  choice is permanent", not "this can't be changed later".
- The first shot greets the viewer and names the feature and version.
- Say names in full; use an abbreviation only if the audience does. Voices
  stumble on plural abbreviations: "has no API key", not "doesn't have APIs".

## Build and read

Build it, then read `build/demo-script.md` through once as the viewer. Split the
shots the build reports as long, unless they really stay on one thing.

**Done when** the build passes, every feature item marked "shown" maps to a shot,
and every claim is verified. Give the user the scene table, the length and a
link to the script.
