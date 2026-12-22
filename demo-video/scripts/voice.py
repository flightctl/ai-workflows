#!/usr/bin/env python3
"""One narration clip per shot, in out/voice/<shot>.wav.

Usage: voice.py <workspace> preflight           is the chosen voice usable?
       voice.py <workspace> generate [--force] [shot ...]
       voice.py <workspace> adopt    [shot ...]   use clips the user recorded
       voice.py <workspace> check    [shot ...]   transcribe and compare words

generate talks to a local Voicebox server ("voice" in demo.config.json). Clips
whose text is unchanged are skipped, so an interrupted run resumes. A replaced
clip is kept as <shot>.prev.wav. [pause N] markers become exact silence: the
text is split there, and the parts are generated separately and joined. Silence
the engine adds at the edges of a part is trimmed.
"""
import array, difflib, io, json, os, re, sys, time, urllib.error, urllib.request, uuid, wave
from pathlib import Path

from progress import Progress


def trim(frames, rate):
    """Drop near-silence at both ends of 16-bit mono audio, keeping a little room."""
    a = array.array("h", frames)
    if sys.byteorder == "big":
        a.byteswap()
    n = len(a)
    first = next((i for i in range(n) if abs(a[i]) > 400), None)
    if first is None:
        return frames
    last = next(i for i in range(n - 1, -1, -1) if abs(a[i]) > 400)
    return frames[2 * max(0, first - rate // 25):2 * min(n, last + rate // 8)]


PAUSE = re.compile(r"\[pause(?:\s+([\d.]+))?\]")


class Voice:
    def __init__(self, ws):
        self.cfg = json.loads((ws / "demo.config.json").read_text()).get("voice", {})
        holds = ws / "build/shots.json"
        self.holds = json.loads(holds.read_text()) if holds.exists() else {}
        self.out = ws / "out/voice"
        self.out.mkdir(parents=True, exist_ok=True)
        self.man_path = self.out / "manifest.json"
        self.manifest = json.loads(self.man_path.read_text()) if self.man_path.exists() else {}
        self.api = self.cfg.get("api", "http://127.0.0.1:17493").rstrip("/")

    def save(self, sid, **entry):
        self.manifest[sid] = entry
        self.man_path.write_text(json.dumps(self.manifest, indent=1))

    def wav(self, sid):
        return self.out / f"{sid}.wav"

    def current(self, sid):
        return self.wav(sid).exists() and self.manifest.get(sid, {}).get("tts") == self.holds[sid]["tts"]

    def spoken(self, text):
        for pat, rep in self.cfg.get("spoken", {}).items():
            text = re.sub(pat, rep, text)
        return text

    def call(self, method, path, body=None, raw=False, timeout=60, ctype="application/json"):
        data = json.dumps(body).encode() if isinstance(body, dict) else body
        req = urllib.request.Request(self.api + path, method=method, data=data, headers={"Content-Type": ctype})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read()
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{path}: HTTP {e.code} {e.read()[:300].decode(errors='replace')}")
        except OSError as e:
            sys.exit(f"VOICE NOT READY: no Voicebox at {self.api} ({getattr(e, 'reason', e)}). Is the app running, or a tunnel to its machine?")
        return data if raw else json.loads(data)

    def resolve(self):
        """Profile, engine and model size to use; exits with the reason if unusable."""
        profiles = self.call("GET", "/profiles")
        names = ", ".join(f"{p['name']} ({p.get('voice_type', '?')})" for p in profiles) or "none"
        want = self.cfg.get("profile")
        if not want:
            sys.exit(f"VOICE NOT READY: voice.profile is not set. Available: {names}")
        p = next((p for p in profiles if p["name"].lower() == want.lower()), None)
        if not p:
            sys.exit(f"VOICE NOT READY: no profile {want!r}. Available: {names}")
        if p.get("voice_type") == "cloned" and not p.get("sample_count"):
            sys.exit(f"VOICE NOT READY: cloned profile {p['name']!r} has no voice sample")
        engine = self.cfg.get("engine") or p.get("preset_engine") or p.get("default_engine") or "qwen"
        size = self.cfg.get("modelSize") or ""
        models = [m for m in self.call("GET", "/models/status")["models"]
                  if m["engine"] == engine and m["model_name"].lower().endswith(size.lower())]
        ready = [m for m in models if m["downloaded"]]
        if not ready:
            sys.exit(f"VOICE NOT READY: no downloaded model for engine {engine!r} {size}. "
                     f"Download one in Voicebox: {', '.join(m['display_name'] for m in models) or 'no match'}")
        found = re.search(r"-([\d.]+B)$", ready[0]["model_name"], re.I)
        return p, engine, size or (found[1] if found else None)

    def synth(self, voice, text):
        profile, engine, size = voice
        g = self.call("POST", "/generate", {
            "profile_id": profile["id"], "text": self.spoken(text), "language": self.cfg.get("language", "en"),
            "seed": self.cfg.get("seed", 42), "engine": engine,
            **({"model_size": size} if size else {}), "require_downloaded": True}, timeout=1800)
        while g.get("status") not in ("completed", "failed"):
            time.sleep(self.cfg.get("pollSeconds", 3))
            g = self.call("GET", f"/history/{g['id']}")
        if g["status"] == "failed":
            raise RuntimeError(g.get("error") or "generation failed")
        return self.call("GET", f"/history/{g['id']}/export-audio", raw=True, timeout=300)

    def clip(self, voice, tts):
        parts = PAUSE.split(tts)  # text, seconds, text, seconds, ..., text
        chunks, params = [], None
        for i, part in enumerate(parts):
            if i % 2:
                chunks.append(float(part or 0.5))
            elif part.strip():
                with wave.open(io.BytesIO(self.synth(voice, part.strip()))) as w:
                    params = params or w.getparams()
                    if w.getparams()[:3] != params[:3]:
                        raise RuntimeError("parts have different audio formats")
                    data = w.readframes(w.getnframes())
                    chunks.append(trim(data, params.framerate) if params[:2] == (1, 2) else data)
        frame = params.sampwidth * params.nchannels
        audio = b"".join(c if isinstance(c, bytes) else b"\0" * (int(c * params.framerate) * frame) for c in chunks)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setparams(params)
            w.writeframes(audio)
        return buf.getvalue(), len(audio) / frame / params.framerate


def preflight(v):
    source = v.cfg.get("source")
    if source in ("user", "none"):
        print("VOICE READY: " + ("the user records the clips" if source == "user" else "silent video, no narration audio"))
        return
    if source != "voicebox":
        sys.exit('VOICE NOT READY: set voice.source to "voicebox", "user" or "none"')
    health = v.call("GET", "/health")
    p, engine, size = v.resolve()
    device = health.get("gpu_type") or health.get("backend_variant") or "?"
    print(f"VOICE READY: {v.api}, profile {p['name']} ({p.get('voice_type')}), engine {engine} {size or ''}, on {device}")
    fix = (health.get("accelerator") or {}).get("suggested_fix")
    if not health.get("gpu_available"):
        print("no GPU in use, so generation is several times slower than real time" + (f". {fix}" if fix else ""))


def generate(v, shots, force, p):
    voice, failed = v.resolve(), []
    todo = [s for s in shots if force or not v.current(s)]
    # Seconds of work per planned second of speech, from the clips made before.
    made = [m for m in v.manifest.values() if m.get("took")]
    rate = sum(m["took"] for m in made) / sum(m["planned"] for m in made) if made else 0
    p.plan({s: v.holds[s]["speak"] * (rate or 1) for s in todo}, measured=bool(rate))
    for sid in todo:
        t0 = time.time()
        p.start(sid)
        try:
            data, dur = v.clip(voice, v.holds[sid]["tts"])
        except RuntimeError as e:
            failed.append(sid)
            p.finish(sid, error=e)
            print(f"{sid} FAILED: {e}", flush=True)
            continue
        p.finish(sid)
        if v.wav(sid).exists():
            os.replace(v.wav(sid), v.out / f"{sid}.prev.wav")
        v.wav(sid).write_bytes(data)
        v.save(sid, duration=round(dur, 3), tts=v.holds[sid]["tts"], source="voicebox",
               planned=v.holds[sid]["speak"], took=round(time.time() - t0, 1))
        print(f"{sid} {dur:.1f} s (planned {v.holds[sid]['speak']} s), took {time.time() - t0:.0f} s", flush=True)
    if failed:
        sys.exit(f"failed: {' '.join(failed)}")


def adopt(v, shots):
    missing = []
    for sid in shots:
        if not v.wav(sid).exists():
            missing.append(sid)
            continue
        with wave.open(str(v.wav(sid))) as w:
            dur = w.getnframes() / w.getframerate()
        v.save(sid, duration=round(dur, 3), tts=v.holds[sid]["tts"], source="user")
        print(f"{sid} {dur:.1f} s (planned {v.holds[sid]['speak']} s)")
    if missing:
        sys.exit(f"no clip for: {' '.join(missing)}")


def negations(text):
    return len(re.findall(r"\b(?:not|no|never|none|nothing|without|cannot)\b|n't\b", text.lower().replace("\u2019", "'")))


def check(v, shots, p):
    norm = lambda s: re.findall(r"[a-z0-9]+", s.lower())
    p.plan({s: v.manifest.get(s, {}).get("duration", 0) for s in shots if v.wav(s).exists()})
    for sid in shots:
        if not v.wav(sid).exists():
            print(f"{sid} no clip")
            continue
        p.start(sid)
        b = uuid.uuid4().hex
        body = (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{sid}.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode()
                + v.wav(sid).read_bytes() + f"\r\n--{b}--\r\n".encode())
        heard = v.call("POST", "/transcribe", body, timeout=1800, ctype=f"multipart/form-data; boundary={b}")["text"]
        p.finish(sid)
        want = PAUSE.sub(" ", v.holds[sid]["tts"])
        # Compare with both forms: the transcriber may write "API" or "A P I".
        score = max(difflib.SequenceMatcher(None, norm(t), norm(heard)).ratio() for t in (want, v.spoken(want)))
        v.save(sid, **{**v.manifest.get(sid, {}), "heard": heard, "match": round(score, 2)})
        # One lost "n't" barely lowers the score but reverses the sentence.
        flag = "NEGATION DIFFERS" if negations(want) != negations(heard) else "LISTEN" if score < 0.9 else ""
        print(f"{sid} match {score:.0%}" + (f"  {flag}\n   text:  {want}\n   heard: {heard}" if flag else ""), flush=True)


def main():
    args = [a for a in sys.argv[1:] if a != "--force"]
    if len(args) < 2 or args[1] not in ("preflight", "generate", "adopt", "check"):
        sys.exit(__doc__)
    v = Voice(Path(args[0]))
    if args[1] == "preflight":
        return preflight(v)
    if not v.holds:
        sys.exit("run build_script.py first")
    shots = args[2:] or [k for k, h in v.holds.items() if h["text"]]
    unknown = [s for s in shots if s not in v.holds]
    if unknown:
        sys.exit(f"no such shot: {' '.join(unknown)}")
    if args[1] == "adopt":
        return adopt(v, shots)
    with Progress(args[0], "voice" if args[1] == "generate" else "voice-check") as p:
        if args[1] == "generate":
            generate(v, shots, "--force" in sys.argv, p)
        else:
            check(v, shots, p)


if __name__ == "__main__":
    main()
