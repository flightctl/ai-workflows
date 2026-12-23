---
name: rehearse
description: Turn the script into working browser shots and prove them from a clean reset.
---

# Rehearse

## 1. Write `reset.sh`

It returns the environment to the state the first shot expects, and clears old
downloads. Verify each deletion inside the script and exit non-zero if anything
survived.

Announce every step and every wait with the template's `say`, so the user can tell a
slow reset from a stuck one.

Traps that have cost recordings:

- wiping a database but leaving one-shot init units "active", so they never
  re-run against the new one
- hiding a cleanup command's output, so its failure went unnoticed
- reusing a VM or client that still believes it is registered

**Done when** it succeeds on an environment the story has already run in,
`out/progress.log` shows its steps and a last `done`, and the first shot's page then
looks as the script expects.

## 2. Find the real selectors

```bash
node "{skill}/scripts/probe.js" "{ws}" /some/path shot-name
node "{skill}/scripts/probe.js" "{ws}" /some/path shot-name --eval "await page.getByRole('button',{name:'Create'}).click()"
```

It prints the visible controls and saves a screenshot. Look at the screenshot.
Walk the script in order, since each screen needs the state before it. Prefer
role and name selectors. Watch for:

- a button that stays disabled until some other action
- defaults that are already on
- confirmation dialogs that want text typed
- wording that differs from the narration

**Done when** every element the script clicks, fills or points at has a selector you
have seen match on the real page.

## 3. Write `steps.js`

One function per shot id; the toolkit is documented at the top of the template.
Everything goes through `d.click`, `d.type` and `d.point`, which move the
visible cursor. Navigate by clicking, so the viewer sees the route, and take the shortest one: when
already inside a section, click its tab directly instead of the main menu again; keep
`d.goto` for the first shot. Use `d.type`, not `fill()`: controlled inputs often
ignore `fill()`, and number fields may need `{commit: 'Tab'}`. Use
`d.waitFor(..., {reload: true})` when the page doesn't refresh itself.

The clip starts where the previous shot ended. Decide what the viewer sees:

- `d.waitFor` and the run time of a terminal command are off camera already. Use
  `d.waitOnCamera` when the change itself is worth watching.
- `d.offCamera(async () => ...)` hides anything else that takes time or isn't
  part of the story.
- `d.roll()` starts the clip at that point, after preparation in the same shot.

The last frame of a shot is the one that holds while the voice finishes, so end
on a loaded page and a complete field, with the cursor resting on what the
narration names. **Clicks that leave the page (Next, Save, a menu) open the next
shot; they never close this one.** Otherwise the voice explains a page that is
already gone.

End each shot with `d.check(l)` on something that exists only if the shot worked:
the heading of the page it opened, the new row, the new status. Without it, a click
that hit nothing still logs "ok", and the failure surfaces shots later, after more
waiting.

Stay in one tab. Only that page is filmed.

**Done when** every shot id in `script.md` has a function, and every one that acts on
the page ends with a `d.check`.

## 4. Debug scene by scene

Find selector mistakes one scene at a time:

```bash
node "{skill}/scripts/run.js" "{ws}" --dry --from <id> --to <id>
```

`--from` reopens the page the shot before it ended on, with its `d.vars`. It can't
restore an open menu, a half-filled form or the product's data, so start at a shot
that begins on a settled page. While debugging, you may create data that a slow
earlier scene would have made, with the commands kept from planning.

Start with the scenes that don't wait on the backend. Give each `d.waitFor` a
`timeout` a little above the measured wait, so a real failure shows quickly.

**Done when** every shot has passed this way.

## 5. Correct the script

Fix every action, label and claim in `script.md` that the UI contradicted, and
rebuild.

**Done when** the build passes and `script.md` describes what each shot really does.

## 6. Full dry run

Run `reset.sh`, then:

```bash
node "{skill}/scripts/run.js" "{ws}" --dry
```

Only a complete run from a clean reset counts: it is what exposes leftover state,
retry limits that expire while a scene waits, and ordering mistakes. Filming is
slower than rehearsing, so also check that anything left waiting on screen
(sessions, tokens, client retries) lasts long enough.

Each shot prints its action time and its waiting time, and the run ends with the
longest waits. If waiting dominates, go back to "Shorten the waits" in `plan.md`
before running again: filming will wait just as long. Rehearsed actions are faster
than filmed ones, so use the action time only to spot a `sys` that is far too low.

**Done when** one run from a clean reset passes every shot with no point misses,
and you have looked at every `shots/run-*.png` against its shot's narration.
Show the user a few of them, and offer `/review` for the rest.
