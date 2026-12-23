#!/usr/bin/env python3
"""Put each shot's clip and narration together.

Usage: mix.py <workspace> shots   one preview per shot, in out/preview/
       mix.py <workspace>         the whole video: out/final.mp4 and out/final.srt
                                  (the previous one stays as final.prev.mp4)

A clip plays, then its last frame holds until the narration is done, so the
voice never runs onto the next screen. Previews are made from whatever exists: a
shot without a voice clip is silent for its estimated length. The whole video
needs every shot, and every voice clip, all in the configured voice, unless
voice.source is "none".

edits.json adjusts single shots without filming again:
  {"4.6": {"gap": 0.8, "lead": 0.5, "speed": 1.5, "cut": [[6.0, 9.5]]}}
  gap    seconds after the narration (default 0.35, at a scene's end 0.7)
  lead   seconds before the narration starts (default 0.2)
  speed  playback speed of the clip
  cut    parts of the clip to drop, in seconds of out/shots/<shot>.mp4

Exit code: 0 = made; previews also with clips missing or shots to reshoot, which are
listed. 1 = not made, with the reason; the previous video is untouched.
"""
import hashlib, json, subprocess, sys, wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from build_script import load_plan
from progress import Progress
from voice import other_voice, replaced, trim

FPS, RATE = 30, 48000
LEAD, GAP, SCENE_GAP, LAST_GAP, MAX_SPEED = 0.2, 0.35, 0.7, 1.5, 3
FF = ["ffmpeg", "-v", "error", "-y"]
TAGS = ["-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
# Clips filmed before 0.6.0 hold full-range colours without saying so.
UNTAGGED = "scale=in_range=full:in_color_matrix=bt601:out_range=limited:out_color_matrix=bt709,"
SET_TAGS = "setparams=range=limited:colorspace=bt709:color_primaries=bt709:color_trc=bt709"
REPLACED = "voice clip file replaced since it was made (voice.py generate redoes it, adopt keeps it)"


def load(p, default=None):
    return json.loads(p.read_text()) if p.exists() else default


def ts(x):
    ms = round(x * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def kept(length, cuts):
    """The parts of 0..length that remain after the cuts."""
    out, at = [], 0.0
    for a, b in sorted(cuts):
        if a > at:
            out.append((at, min(a, length)))
        at = max(at, b)
    if at < length:
        out.append((at, length))
    return [(a, b) for a, b in out if b - a > 0.02]


def paced(parts, end, speed, tail):
    """Give each part its playback speed: one up to the end of the action, one after it."""
    out = []
    for a, b in parts:
        if speed != tail and a + 0.02 < end < b - 0.02:
            out += [(a, end, speed), (end, b, tail)]
        else:
            out.append((a, b, speed if a + 0.02 < end else tail))
    return out


def read_edits(path, ids):
    edits = load(path, {})
    for sid, e in edits.items():
        ok = sid in ids and not set(e) - {"gap", "lead", "speed", "cut"} and e.get("gap", 0) >= 0 and e.get("lead", 0) >= 0 \
            and 0.25 <= e.get("speed", 1) <= 8 and all(len(c) == 2 and 0 <= c[0] < c[1] for c in e.get("cut", []))
        if not ok:
            sys.exit(f"edits.json: bad entry for shot {sid}: {json.dumps(e)}")
    return edits


def layout(ws):
    """Work out every filmed shot's timing. Returns (shots, problems)."""
    plan, films = load_plan(ws), load(ws / "out/shots/manifest.json", {})
    voice, cfg = load(ws / "out/voice/manifest.json", {}), load(ws / "demo.config.json").get("voice", {})
    muted = cfg.get("source") == "none"
    other = set() if muted else other_voice(cfg, voice, load(ws / "out/voice/chosen.json"))
    edits, ids = read_edits(ws / "edits.json", plan), list(plan)
    shots, problems = [], {"not filmed": [], "no current voice clip": [], "voice clip made with another voice": [],
                           REPLACED: []}
    for i, sid in enumerate(ids):
        p, film, ed = plan[sid], films.get(sid), edits.get(sid, {})
        if not film or not (ws / f"out/shots/{sid}.mp4").exists():
            problems["not filmed"].append(sid)
            continue
        wav, audio, note = ws / f"out/voice/{sid}.wav", b"", ""
        if p["text"] and not muted:
            fresh = wav.exists() and voice.get(sid, {}).get("tts") == p["tts"]
            if fresh and replaced(wav, voice[sid]):
                problems[REPLACED].append(sid)
                note = "voice file replaced, not confirmed yet"
            elif fresh and sid in other:
                problems["voice clip made with another voice"].append(sid)
                note = "not in the chosen voice yet"
            elif fresh:
                raw = subprocess.run(FF + ["-i", str(wav), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"], capture_output=True, check=True).stdout
                audio = trim(raw, RATE)
            else:
                problems["no current voice clip"].append(sid)
                note = "no voice yet"
        said = len(audio) / 2 / RATE if audio else p["speak"] if p["text"] else 0.0
        parts = kept(film["duration"], ed.get("cut", []))
        if not parts:
            sys.exit(f"edits.json: the cuts remove all of shot {sid}")
        action = sum(max(0.0, min(film["actionEnd"], b) - a) for a, b in parts)
        speed = ed.get("speed") or (max(1.0, min(MAX_SPEED, action / (said or action / 2 or 1))) if p["fast"] else 1.0)
        # The rest of a live shot runs under the narration, so only its action is sped up to fit.
        parts = paced(parts, film["actionEnd"], speed, 1.0 if p["live"] and p["fast"] and not ed.get("speed") else speed)
        say = (action / speed if p["after"] else 0) + ed.get("lead", LEAD)
        last, scene_end = i + 1 == len(ids), i + 1 < len(ids) and ids[i + 1].split(".")[0] != sid.split(".")[0]
        gap = ed.get("gap", LAST_GAP if last else SCENE_GAP if scene_end else GAP)
        need = say + said + gap if p["text"] else LAST_GAP if last else 0
        play = sum((b - a) / v for a, b, v in parts)
        if p["live"]:
            play = min(play, max(need, action / speed))
        frames = max(1, round(max(play, need) * FPS))
        stat = wav.stat() if audio else None
        look = json.dumps([film, p["text"], stat and [stat.st_mtime_ns, stat.st_size], ed, p["after"], p["fast"], p["live"],
                           parts, round(say, 3), round(said, 3), frames])
        shots.append({"id": sid, "text": p["text"], "audio": audio, "parts": parts, "speed": speed, "film": film["run"], "frames": frames,
                      "say": say, "said": said, "hold": max(0.0, frames / FPS - play), "note": note, "short": bool(audio) and p["live"] and play < say + said - 0.1,
                      "key": hashlib.sha1(look.encode()).hexdigest()[:12]})
    return shots, problems


def segment(ws, s):
    """The shot's picture as it is in the video, reused if nothing about it changed."""
    return ws / f"out/mix/{s['id']}-{s['key']}-{s['frames']}-bt709.mp4"


def colour_range(clip):
    return subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=color_range",
                           "-of", "csv=p=0", str(clip)], capture_output=True, text=True, check=True).stdout.strip()


def encode(ws, s, vcodec, p):
    seg = segment(ws, s)
    if seg.exists():
        return seg
    p.start(s["id"])
    for old in seg.parent.glob(f"{s['id']}-*.mp4"):
        old.unlink()
    n, clip = len(s["parts"]), ws / f"out/shots/{s['id']}.mp4"
    vf = f"[0:v]{'' if colour_range(clip) == 'tv' else UNTAGGED}split={n}" + "".join(f"[s{k}]" for k in range(n)) + ";"
    vf += "".join(f"[s{k}]trim={a:.3f}:{b:.3f},setpts=(PTS-STARTPTS)/{v:.4f}[p{k}];" for k, (a, b, v) in enumerate(s["parts"]))
    vf += "".join(f"[p{k}]" for k in range(n)) + f"concat=n={n},fps={FPS},"
    vf += f"tpad=stop_mode=clone:stop_duration={s['hold'] + 1:.3f},format=yuv420p,{SET_TAGS}[v]"
    tmp = seg.with_suffix(".part.mp4")
    subprocess.run(FF + ["-i", str(clip), "-filter_complex", vf, "-map", "[v]",
                         "-frames:v", str(s["frames"]), "-c:v", *vcodec, *TAGS, str(tmp)], check=True)
    tmp.rename(seg)
    p.finish(s["id"])
    return seg


def write_wav(path, seconds, placed):
    track = bytearray(2 * round(seconds * RATE))
    for at, audio in placed:
        i = 2 * round(at * RATE)
        track[i:i + len(audio)] = audio[:max(0, len(track) - i)]
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", ""))
        w.writeframes(bytes(track))


def mux(video_args, wav, out):
    subprocess.run(FF + video_args + ["-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
                                      "-b:a", "160k", "-movflags", "+faststart", str(out)], check=True)


def main():
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ["shots"]):
        sys.exit(__doc__)
    with Progress(sys.argv[1], "previews" if len(sys.argv) == 3 else "mix") as p:
        mix(Path(sys.argv[1]).resolve(), len(sys.argv) == 3, p)


def mix(ws, previews, p):
    shots, problems = layout(ws)
    out, work = ws / "out", ws / "out/mix"
    short = [s["id"] for s in shots if s["short"]]
    if short:
        print(f"live shots that stop moving before the voice ends, reshoot them: {' '.join(short)}")
    listed = "\n".join(f"{k}: {' '.join(v)}" for k, v in problems.items() if v)
    if listed and not previews:
        sys.exit(listed)
    if not shots:
        sys.exit("no shots filmed yet")
    work.mkdir(exist_ok=True)
    enc = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    vcodec = ["libx264", "-crf", "18"] if " libx264 " in enc else ["libopenh264", "-b:v", "8M"]
    p.plan({s["id"]: s["frames"] for s in shots if not segment(ws, s).exists()})
    with ThreadPoolExecutor(4) as ex:
        segs = list(ex.map(lambda s: encode(ws, s, vcodec, p), shots))

    def entry(s, start):
        return {"id": s["id"], "start": start, "end": start + s["frames"] / FPS, "narrationStart": start + s["say"],
                "narrationEnd": start + s["say"] + s["said"], "parts": s["parts"], "film": s["film"], "key": s["key"], "note": s["note"]}

    if previews:
        pdir = out / "preview"
        pdir.mkdir(exist_ok=True)
        old = {e["id"]: e for e in load(pdir / "timeline.json", [])}
        done = []
        for s, seg in zip(shots, segs):
            e, target = entry(s, 0.0), pdir / f"{s['id']}.mp4"
            if not target.exists() or target.stat().st_mtime < seg.stat().st_mtime or json.loads(json.dumps(e)) != old.get(s["id"]):
                write_wav(work / "preview.wav", s["frames"] / FPS, [(s["say"], s["audio"])])
                mux(["-i", str(seg)], work / "preview.wav", target)
                print(f"{s['id']}: {s['frames'] / FPS:.1f} s, held {s['hold']:.1f}" + (f", {s['note']}" if s["note"] else ""))
            done.append(e)
        (pdir / "timeline.json").write_text(json.dumps(done, indent=1))
        print(f"{len(done)} previews in out/preview" + (f"\n{listed}" if listed else ""))
        return

    timeline, placed, srt, pos = [], [], [], 0
    for s in shots:
        e = entry(s, pos / FPS)
        timeline.append(e)
        placed.append((e["narrationStart"], s["audio"]))
        if s["text"]:
            srt.append(f"{len(srt) + 1}\n{ts(e['narrationStart'])} --> {ts(e['narrationEnd'])}\n{s['text']}\n")
        pos += s["frames"]
        print(f"{int(e['start'] // 60)}:{e['start'] % 60:04.1f} {s['id']}: {s['frames'] / FPS:.1f} s, voice {s['said']:.1f}, held {s['hold']:.1f}"
              + (f", speed {s['speed']:.1f}x" if s["speed"] != 1 else ""))
    (work / "list.txt").write_text("\n".join(f"file '{seg.name}'" for seg in segs))
    p.stage("joining the shots")
    # One audio track over exact frame counts, so sound and picture can't drift.
    write_wav(work / "voice.wav", pos / FPS, placed)
    mux(["-f", "concat", "-safe", "0", "-i", str(work / "list.txt")], work / "voice.wav", work / "final.mp4")
    if (out / "final.mp4").exists():
        (out / "final.mp4").replace(out / "final.prev.mp4")
    (work / "final.mp4").replace(out / "final.mp4")
    (out / "final.srt").write_text("\n".join(srt))
    (out / "final-timeline.json").write_text(json.dumps(timeline, indent=1))
    approved = load(ws / "feedback/approved.json", {})
    waiting = [s["id"] for s in shots if approved.get(s["id"]) != s["key"]]
    print(f"out/final.mp4: {int(pos / FPS // 60)}:{pos / FPS % 60:04.1f}" + (f"\nnot approved shot by shot: {' '.join(waiting)}" if waiting else ""))


if __name__ == "__main__":
    main()
