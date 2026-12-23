#!/usr/bin/env python3
"""Serve the review page and save what the user approves and flags.

Usage: review.py <workspace> --stage rehearsal|shots|video [--host ADDR] [--port N]
Prints the page's link and exits once the user sends, after writing
feedback/round-NNN.json and one frame per flag in feedback/round-NNN/.

rehearsal  the dry run's screenshots, before anything is filmed
shots      each filmed shot on its own, with its voice; updates the previews first
video      the whole video, out/final.mp4
Approved shots are kept in feedback/approved.json, each with a fingerprint of
what was seen, so an approval lapses when the shot changes.
The link holds a random key. --host is needed only to open it from another machine.
Exit code: 0 = the review was saved, with or without flags, or the page was stopped
without one (the last line says which); anything else = the page could not be
opened, with the reason.
"""
import argparse, json, mimetypes, re, secrets, shutil, subprocess, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from build_script import load_plan
from mix import layout

HERE = Path(__file__).resolve().parent
PAGE = HERE.parent / "templates/review.html"


def load(p, default=None):
    return json.loads(p.read_text()) if p.exists() else default


class Review:
    def __init__(self, ws, stage):
        self.ws, self.stage, self.dir = ws, stage, ws / "feedback"
        plan = load_plan(ws)
        self.dir.mkdir(exist_ok=True)
        self.draft = self.dir / f"draft-{stage}.json"
        self.approved = load(self.dir / "approved.json", {})
        if stage == "rehearsal":
            shots = [{"id": s, "media": f"{s}.png"} for s in plan if (ws / f"shots/run-{s}.png").exists()]
            if not shots:
                sys.exit("nothing to review: no shots/run-*.png, do a dry run first")
            self.media = {s["media"]: ws / f"shots/run-{s['id']}.png" for s in shots}
        elif stage == "shots":
            subprocess.run([sys.executable, str(HERE / "mix.py"), str(ws), "shots"], check=True)
            shots = [{**e, "media": f"{e['id']}.mp4"} for e in load(ws / "out/preview/timeline.json")]
            self.media = {s["media"]: ws / "out/preview" / s["media"] for s in shots}
        else:
            final = ws / "out/final.mp4"
            shots = [{**e, "media": "final.mp4"} for e in load(ws / "out/final-timeline.json", [])]
            if not final.exists() or [s["key"] for s in shots] != [s["key"] for s in layout(ws)[0]]:
                sys.exit("out/final.mp4 is missing or older than its shots: run mix.py first")
            self.media = {"final.mp4": final}
        checked = load(self.dir / "checked.json", {})
        for s in shots:
            check = checked.get(s["id"], {})
            s["doubt"] = check.get("note", "") if "key" in s and check.get("key") == s["key"] else ""
            s.update({k: plan.get(s["id"], {}).get(k, "") for k in ("title", "screen", "action", "text", "tts")})
            s["approved"] = "key" in s and self.approved.get(s["id"]) == s["key"]
        self.shots = {s["id"]: s for s in shots}
        rounds = [(p, load(p)) for p in sorted(self.dir.glob("round-*.json"))]
        muted = (load(ws / "demo.config.json") or {}).get("voice", {}).get("source") == "none"
        self.state = {
            "demo": ws.name, "stage": stage, "shots": shots,
            "voiced": not muted and any(s.get("narrationEnd", 0) > s.get("narrationStart", 0) and not s["note"] for s in shots if stage != "rehearsal"),
            "earlier": [{**i, "round": p.stem} for p, r in rounds for i in r["items"] if i["shot"] in self.shots]}

    def page_data(self):
        draft = load(self.draft, {"items": [], "approved": {}})
        # A shot remade since the draft needs a fresh look.
        good = {i: k for i, k in draft["approved"].items() if self.shots.get(i, {}).get("key") == k}
        # The times of a cut are those of the clip it was chosen on.
        stale = lambda i: i["tag"] == "cut" and i.get("film") != self.shots[i["shot"]].get("film")
        items = [i for i in draft["items"] if i["shot"] in self.shots]
        return {**self.state, "dropped": [i for i in items if stale(i)], "draft": {"items": [i for i in items if not stale(i)], "approved": good}}

    def send(self, body):
        nums = [int(p.stem.split("-")[1]) for p in self.dir.glob("round-*.json")]
        name = f"round-{max(nums, default=0) + 1:03d}"
        frames, items = self.dir / name, body["items"]
        for n, item in enumerate(items, 1):
            item.update(n=n, status="open")
            frames.mkdir(exist_ok=True)
            pic, src = frames / f"{n:02d}.png", self.media[self.shots[item["shot"]]["media"]]
            if self.stage == "rehearsal":
                shutil.copy(src, pic)
            else:
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{item['time']:.3f}", "-i", str(src), "-frames:v", "1", str(pic)])
            if pic.exists():
                item["frame"] = str(pic.relative_to(self.ws))
        result = {"stage": self.stage, "items": items}
        if self.stage == "rehearsal":
            result["approved"] = not items
        else:
            flagged = {i["shot"] for i in items}
            # Approving the whole video approves every shot in it.
            good = set(self.shots) if self.stage == "video" and not items else set(body["approved"])
            for i, s in self.shots.items():
                if i in flagged:
                    self.approved.pop(i, None)
                elif i in good:
                    self.approved[i] = s["key"]
            (self.dir / "approved.json").write_text(json.dumps(self.approved, indent=1))
            result["notReviewed"] = [i for i, s in self.shots.items() if i not in flagged and self.approved.get(i) != s["key"]]
            result["approved"] = not items and not result["notReviewed"]
        path = self.dir / f"{name}.json"
        path.write_text(json.dumps(result, indent=1))
        self.draft.unlink(missing_ok=True)
        return path


def handler(review, key, finish):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def reply(self, code, body=b"", ctype="text/plain", **headers):
            self.send_response(code)
            for k, v in {"Content-Type": ctype, "Content-Length": str(len(body)), "Cache-Control": "no-store",
                         "Referrer-Policy": "no-referrer", **headers}.items():
                self.send_header(k.replace("_", "-"), v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def route(self):
            parts = self.path.split("?")[0].split("/", 2)
            return parts[2] if len(parts) == 3 and secrets.compare_digest(parts[1].encode(), key.encode()) else None

        def do_GET(self):
            r = self.route()
            if r == "":
                return self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            if r == "data":
                return self.reply(200, json.dumps(review.page_data()).encode(), "application/json")
            if r in review.media:
                return self.file(review.media[r])
            self.reply(404)

        def file(self, path):  # with Range, which browsers need to seek
            size, ctype = path.stat().st_size, mimetypes.guess_type(path.name)[0]
            m = re.match(r"bytes=(\d+)-(\d*)$", self.headers.get("Range", ""))
            a = int(m[1]) if m else 0
            b = min(int(m[2]) if m and m[2] else size - 1, size - 1)
            if a > b:
                return self.reply(416, Content_Range=f"bytes */{size}")
            self.send_response(206 if m else 200)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(b - a + 1))
            if m:
                self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
            self.end_headers()
            try:
                with path.open("rb") as f:
                    f.seek(a)
                    left = b - a + 1
                    while left > 0 and (chunk := f.read(min(left, 1 << 20))):
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True  # the browser seeked elsewhere

        def do_POST(self):
            r = self.route()
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if r == "draft":
                review.draft.write_text(json.dumps(json.loads(body)))
                return self.reply(200)
            if r == "send":
                path = review.send(json.loads(body))
                self.reply(200, path.name.encode())
                return finish(path)
            self.reply(404)
    return H


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workspace", type=Path)
    ap.add_argument("--stage", choices=["rehearsal", "shots", "video"], required=True)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=0)
    a = ap.parse_args()
    review, key, saved = Review(a.workspace.resolve(), a.stage), secrets.token_urlsafe(12), []

    def finish(path):
        saved.append(path)
        threading.Thread(target=server.shutdown).start()

    server = ThreadingHTTPServer((a.host, a.port), handler(review, key, finish))
    print(f"REVIEW PAGE: http://{a.host}:{server.server_port}/{key}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    if saved:
        r = load(saved[0])
        left = r.get("notReviewed", []) if a.stage == "shots" else []
        print(f"FEEDBACK SAVED: {saved[0]} ({'all approved' if r['approved'] else str(len(r['items'])) + ' flagged'}{', not reviewed yet: ' + ' '.join(left) if left else ''})")
    else:
        print("stopped without feedback; what was marked so far is kept as a draft")


if __name__ == "__main__":
    main()
