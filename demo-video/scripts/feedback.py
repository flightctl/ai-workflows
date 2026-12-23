#!/usr/bin/env python3
"""Work through the latest review round.

Usage: feedback.py <workspace>                 list the open flags
       feedback.py <workspace> apply <n> ...   apply narration edits and cuts, and
                                               close them
       feedback.py <workspace> close <n> "<reply>" [--not-fixed]
apply takes only flags that need no decision, and changes nothing if one does. A
cut chosen on a clip that was filmed again since needs one: its times are off.
Exit code: 0 = listed, applied or closed; 1 = refused with a one-line
reason, nothing was changed. A traceback also gives 1. If it is about
writing a file, that file is still the old one, but files before it may be new while
the flags are open: run the same command again once the cause is fixed. Nothing is
applied twice. If it is about reading a file, restore that file first.
"""
import json, re, sys
from pathlib import Path

from build_script import build, replace, write


def set_narration(script, sid, words):
    """Replace the narration in the shot's section: all its blockquotes, which are read as one."""
    m = re.search(rf"^### {re.escape(sid)} .*?(?=^##|\Z)", script, re.M | re.S)
    if not m:
        sys.exit(f"script.md has no shot {sid}")
    lines = m[0].splitlines(keepends=True)
    quoted = [i for i, l in enumerate(lines) if l.strip().startswith(">")]
    if quoted:
        lines[quoted[0]] = f"  > {words}\n"
        new = "".join(l for i, l in enumerate(lines) if i not in quoted[1:])
    else:
        new = f"{m[0].rstrip()}\n- **Narration:**\n  > {words}\n\n"
    return script[:m.start()] + new + script[m.end():]


def main():
    args = [a for a in sys.argv[1:] if a != "--not-fixed"]
    if not args or args[1:2] not in ([], ["apply"], ["close"]) or args[1:2] == ["apply"] and len(args) < 3 or args[1:2] == ["close"] and len(args) != 4:
        sys.exit(__doc__)
    ws = Path(args[0]).resolve()
    rounds = sorted(ws.glob("feedback/round-*.json"))
    if not rounds:
        sys.exit("no feedback yet")
    data = json.loads(rounds[-1].read_text())
    items = {str(i["n"]): i for i in data["items"]}
    if len(args) == 1:
        left = [i for i in items.values() if i["status"] == "open"]
        print(f"{rounds[-1].name}, {data['stage']}: " + (f"{len(left)} open" if left else "no open flags"))
        for i in left:
            print(f"{i['n']}  " + "  ".join(f"{k}={json.dumps(v)}" for k, v in i.items() if k not in ("n", "status") and v != ""))
        return
    chosen = args[2:] if args[1] == "apply" else [args[2]]
    for n in chosen:
        if n not in items or items[n]["status"] != "open":
            sys.exit(f"no open flag {n}")
        if args[1] == "apply" and items[n]["tag"] not in ("narration", "cut"):
            sys.exit(f"{n} ({items[n]['tag']}) needs a decision, nothing was applied")
    if args[1] == "apply":
        manifest = ws / "out/shots/manifest.json"
        films = json.loads(manifest.read_text()) if manifest.exists() else {}
        for n in chosen:
            i = items[n]
            if i["tag"] == "cut" and i.get("film") != films.get(i["shot"], {}).get("run"):
                sys.exit(f"{n}: shot {i['shot']} was filmed again after this cut was chosen, nothing was applied. "
                         "Find the part in the new clip, add it to edits.json if it is still there, and close the flag")
    if args[1] == "close":
        items[chosen[0]].update(status="not fixed" if "--not-fixed" in sys.argv else "fixed", reply=args[3])
    else:
        script, edits_file = (ws / "script.md").read_text(), ws / "edits.json"
        edits = json.loads(edits_file.read_text()) if edits_file.exists() else {}
        for n in chosen:
            i = items[n]
            if i["tag"] == "narration":
                script = set_narration(script, i["shot"], i["to"])
            else:
                cuts, cut = edits.setdefault(i["shot"], {}).setdefault("cut", []), [i["clipOffset"], i["clipEnd"]]
                if cut not in cuts:  # already there if an earlier try was interrupted
                    cuts.append(cut)
            i.update(status="fixed", reply="Text replaced." if i["tag"] == "narration" else "Cut.")
        reworded = any(items[n]["tag"] == "narration" for n in chosen)
        if reworded:
            files, summary = build(ws, script)  # exits on a bad script, with nothing changed yet
        if any(items[n]["tag"] == "cut" for n in chosen):
            replace(edits_file, json.dumps(edits, indent=1))
        if reworded:
            replace(ws / "script.md", script)
            write(ws, files)
            print(summary)
    replace(rounds[-1], json.dumps(data, indent=1))


if __name__ == "__main__":
    main()
