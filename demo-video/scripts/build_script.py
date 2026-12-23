#!/usr/bin/env python3
"""Check script.md, the single source for the demo, and compute shot lengths.

Usage: build_script.py <workspace>
Writes build/shots.json (read by the other scripts) and build/demo-script.md
(the readable script with a length per shot and timing tables).

Every shot is a "### <scene>.<number> <title>" section: one thing on screen and
the sentences about it. It holds:
  <!--sys=N-->   seconds the filmed action takes, optionally followed by
     ;after      the narration starts when the action has finished
     ;fast       speed the action up to fit the narration (at most 3x)
     ;live       the screen keeps moving, so film it instead of freezing it
  > narration    blockquote; [pause 0.4] adds silence to the voice only
"""
import json, math, re, sys
from pathlib import Path

PAUSE = re.compile(r"\s*\[pause(?:\s+([\d.]+))?\]")
SYS = re.compile(r"\s*<!--\s*sys=(\d+)((?:;(?:after|fast|live))*)\s*-->")
GAP = 0.5  # rough air after each narration; mix.py has the exact values
MANY_WORDS = 50


def load_plan(ws):
    """build/shots.json, refused when script.md was edited after it was built."""
    plan, script = ws / "build/shots.json", ws / "script.md"
    if not plan.exists():
        sys.exit("run build_script.py first")
    if script.exists() and script.stat().st_mtime_ns > plan.stat().st_mtime_ns:
        sys.exit("script.md is newer than build/shots.json: run build_script.py")
    return json.loads(plan.read_text())


def mmss(s):
    return f"{s // 60}:{s % 60:02d}"


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    ws = Path(sys.argv[1])
    wpm = json.loads((ws / "demo.config.json").read_text()).get("wordsPerMinute", 145)
    out, rows, holds, scenes, errors, long = [], [], {}, {}, [], []
    for block in re.split(r"(?m)^(?=#{1,3} )", (ws / "script.md").read_text()):
        head = re.match(r"### (\d+)\.(\d+) (.*)", block)
        if not head:
            if block.startswith("### "):
                errors.append(f"heading is not '### <scene>.<number> <title>': {block.splitlines()[0]}")
            out.append(block)
            continue
        sid, title = f"{head[1]}.{head[2]}", head[3].strip()
        if sid in holds:
            errors.append(f"{sid}: duplicate shot id")
        m = SYS.search(block)
        if not m:
            errors.append(f"{sid}: missing or misspelled <!--sys=N--> marker")
            continue
        sysw, modes = int(m[1]), set(filter(None, m[2].split(";")))
        after = "after" in modes
        tts = " ".join(l.strip()[1:].strip() for l in block.splitlines() if l.strip().startswith(">")).strip()
        text = PAUSE.sub("", tts).strip()
        words = len(text.split())
        speak = math.ceil(words * 60 / wpm + sum(float(p or 0.5) for p in PAUSE.findall(tts)))
        played = max(sysw / 3, min(sysw, speak or sysw / 2)) if "fast" in modes else sysw
        hold = math.ceil((played + speak if after else max(speak, played)) + GAP)
        if words > MANY_WORDS:
            long.append(f"{sid} ({words} words)")
        how = "narrate once the action is done" if after else "narrate over the action"
        block = PAUSE.sub("", SYS.sub("", block)).rstrip()
        out.append(f"{block}\n- **Length:** {hold} s, {how} ({words} words, about {speak} s spoken; action about {sysw} s)\n\n")
        field = lambda name: re.sub(r"\s+", " ", m[1]).strip() if (m := re.search(
            rf"- \*\*{name}:\*\*(.*?)(?=\n- \*\*|\n\s*>|\Z)", block, re.S)) else ""
        holds[sid] = {"title": title, "screen": field("Screen"), "action": field("Action"), "text": text, "tts": tts, "speak": speak, "sys": sysw, "hold": hold,
                      **{k: k in modes for k in ("after", "fast", "live")}}
        rows.append(f"| {sid} | {title} | {words} | {speak} | {sysw} | {', '.join(sorted(modes)) or '-'} | {hold} |")
        scenes[head[1]] = scenes.get(head[1], 0) + hold
    if not holds and not errors:
        errors.append("no shots found")
    if errors:
        sys.exit("script.md has problems:\n  " + "\n  ".join(errors))
    total, acc = sum(scenes.values()), 0
    t = ["## Timing", "", "| Shot | Title | Words | Spoken (s) | Action (s) | Mode | Length (s) |",
         "|---|---|---|---|---|---|---|", *rows, "", "| Scene | Starts at | Length (s) |", "|---|---|---|"]
    for k, v in scenes.items():
        t.append(f"| {k} | {mmss(acc)} | {v} |")
        acc += v
    build = ws / "build"
    build.mkdir(exist_ok=True)
    (build / "shots.json").write_text(json.dumps(holds, indent=1))
    (build / "demo-script.md").write_text("".join(out).rstrip() + "\n\n" + "\n".join(t) + f"\n\nPlanned length: {mmss(total)}\n")
    print(f"{len(holds)} shots, planned length {mmss(total)}")
    if long:
        print(f"long, probably more than one thing on screen, consider splitting: {', '.join(long)}")


if __name__ == "__main__":
    main()
