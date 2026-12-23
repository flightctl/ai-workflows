#!/usr/bin/env python3
"""Pictures of each shot next to the words spoken over them.

Usage: check.py <workspace>                       the shots not checked yet
       check.py <workspace> done <shot> [note]   a shot was checked; the note is
                                                 shown to the user in the review
Updates the previews, then writes one sheet per shot to out/check/<shot>.png: a
picture as each sentence starts and ends and one at the shot's end (more if the
screen moves), two per row, left to right.
A picture that hasn't changed is on the sheet once. Prints which picture is on
screen at each time, and the words that start there.
Exit code: 0 = sheets written or the check noted, whatever the pictures show; 1 = it
could not be done, with the reason.
"""
import json, math, re, subprocess, sys
from pathlib import Path

from build_script import load_plan
from progress import Progress
from voice import PAUSE

HERE = Path(__file__).resolve().parent
WIDTH = 960
EVERY = 4  # seconds between pictures of a moving screen
HEIGHT = WIDTH * 9 // 16
EARLY = 0.7  # seconds a page may leave before its sentence ends


def moments(shot, tts, live):
    """[(seconds, words)]: sentence times are estimated from the word count."""
    if not tts:
        return [(0.0, "(no narration)"), (shot["end"] - 0.05, "(end)")]
    bits = PAUSE.split(tts)  # text, pause, text, pause, text ...
    pauses = [0.0] + [float(p or 0.5) for p in bits[1::2]]
    sentences = [(pause if i == 0 else 0.0, s) for pause, text in zip(pauses, bits[::2])
                 for i, s in enumerate(re.split(r"(?<=[.!?])\s+", text.strip()))]
    words = sum(len(s.split()) for _, s in sentences)
    speech = shot["narrationEnd"] - shot["narrationStart"] - sum(pauses)
    at, out = shot["narrationStart"], []
    for pause, s in sentences:
        at += pause
        out.append((at, s))
        length = speech * len(s.split()) / words
        if live:  # a still picture stays true for the whole sentence, a moving one may not
            out += [(at + t, "(still speaking)") for t in range(EVERY, math.ceil(length), EVERY)]
        # Shows a page that left too early, by more than viewers would notice.
        out.append((at + max(length / 2, length - EARLY), "(sentence ends)"))
        at += length
    return out + [(shot["end"] - 0.05, "(end)")]


def grab(video, times, tail, *output):
    cmd = ["ffmpeg", "-v", "error", "-y"]
    for t in times:
        cmd += ["-ss", f"{t:.3f}", "-i", str(video)]
    graph = "".join(f"[{i}:v]trim=end_frame=1,setpts=0,scale={WIDTH}:{HEIGHT}[p{i}];" for i in range(len(times)))
    graph += "".join(f"[p{i}]" for i in range(len(times))) + tail
    return subprocess.run(cmd + ["-filter_complex", graph, *output], check=True, stdout=subprocess.PIPE).stdout


def same(a, b):
    """No visible difference: compression noise passes, a changed digit or a moved cursor doesn't."""
    return a == b or sum(abs(x - y) > 40 for x, y in zip(a, b)) < 4


def sheet(video, times, out):
    """Write the distinct pictures to one sheet. Returns the picture number for each time."""
    raw = grab(video, times, f"concat=n={len(times)},format=rgb24", "-fps_mode", "passthrough", "-f", "rawvideo", "-")
    size = WIDTH * HEIGHT * 3  # in colour: red and green can be equally bright
    if len(raw) != size * len(times):
        sys.exit(f"could not read every picture from {video}")
    frames, keep, numbers = [raw[i * size:(i + 1) * size] for i in range(len(times))], [], []
    for i, g in enumerate(frames):
        if not keep or not same(frames[keep[-1]], g):
            keep.append(i)
        numbers.append(len(keep))
    n = len(keep)
    layout = "|".join(f"{i % 2 * WIDTH}_{i // 2 * HEIGHT}" for i in range(n))
    tail = f"xstack=inputs={n}:layout={layout}:fill=gray" if n > 1 else f"pad={2 * WIDTH}:{HEIGHT}:color=gray"
    grab(video, [times[i] for i in keep], tail, "-frames:v", "1", str(out))
    return numbers


def main():
    if len(sys.argv) != 2 and (len(sys.argv) not in (4, 5) or sys.argv[2] != "done"):
        sys.exit(__doc__)
    ws = Path(sys.argv[1]).resolve()
    subprocess.run([sys.executable, str(HERE / "mix.py"), str(ws), "shots"], check=True, stdout=subprocess.DEVNULL)
    shots = json.loads((ws / "out/preview/timeline.json").read_text())
    store = ws / "feedback/checked.json"
    checked = json.loads(store.read_text()) if store.exists() else {}
    shown_file = ws / "out/check/shown.json"
    shown = json.loads(shown_file.read_text()) if shown_file.exists() else {}
    if len(sys.argv) > 2:
        key = {s["id"]: s["key"] for s in shots}.get(sys.argv[3])
        if not key:
            sys.exit(f"no such shot: {sys.argv[3]}")
        if shown.get(sys.argv[3]) != key:
            sys.exit(f"{sys.argv[3]} changed since it was shown, or never was: run check.py and look at it first")
        checked[sys.argv[3]] = {"key": key, "note": sys.argv[4] if len(sys.argv) > 4 else ""}
        store.parent.mkdir(exist_ok=True)
        store.write_text(json.dumps(checked, indent=1))
        return
    plan = load_plan(ws)
    shown_file.parent.mkdir(exist_ok=True)
    todo = [s for s in shots if checked.get(s["id"], {}).get("key") != s["key"]]
    with Progress(ws, "pictures") as p:
        p.plan({s["id"]: s["end"] for s in todo})
        for s in todo:
            p.start(s["id"])
            found = moments(s, plan[s["id"]]["tts"], plan[s["id"]]["live"])
            out = ws / f"out/check/{s['id']}.png"
            numbers = sheet(ws / f"out/preview/{s['id']}.mp4", [t for t, _ in found], out)
            p.finish(s["id"])
            shown[s["id"]] = s["key"]
            print(f"{s['id']}  {out.relative_to(ws)}")
            for n, (t, words) in zip(numbers, found):
                print(f"  picture {n}  {t:.1f} s  {words}")
    shown_file.write_text(json.dumps(shown, indent=1))


if __name__ == "__main__":
    main()
