"""A small demo workspace for the tests, made with the skill's real commands.

Clips are plain colours that change at known times, so a test can tell from a
picture which moment it was taken at.
"""
import json, re, struct, subprocess, sys, tempfile, urllib.request, wave
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
COLOURS = {"red": (255, 0, 0), "green": (0, 128, 0), "blue": (0, 0, 255), "white": (255, 255, 255)}


class Demo:
    def __init__(self, test):
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name)
        for d in ("build", "out/shots", "out/voice"):
            (self.ws / d).mkdir(parents=True)
        self.config(source="user")
        self.shots, self.films, self.pictures = {}, {}, {}

    def config(self, source):
        (self.ws / "demo.config.json").write_text(json.dumps({"wordsPerMinute": 120, "voice": {"source": source}}))

    def shot(self, sid, narration, film, voice=None, marker="sys=1"):
        """film: [(colour, seconds), ...]; voice: length of the voice clip in seconds."""
        self.shots[sid] = (narration, marker)
        self.film(sid, film)
        text = "".join(f"### {i} Shot {i}\n- **Wait for:** none <!--{m}-->\n" + (f"- **Narration:**\n  > {n}\n" if n else "") + "\n"
                       for i, (n, m) in self.shots.items())
        (self.ws / "script.md").write_text(f"# Demo\n\n## Scene 1. Test\n\n{text}")
        self.run("build_script.py")
        if voice:
            self.voice(sid, voice)

    def film(self, sid, film):
        src = "".join(f"color={c}:s=320x180:r=30:d={s}[c{i}];" for i, (c, s) in enumerate(film))
        src += "".join(f"[c{i}]" for i in range(len(film))) + f"concat=n={len(film)}"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-filter_complex", src, "-c:v", "mpeg4", "-q:v", "2",
                        str(self.ws / f"out/shots/{sid}.mp4")], check=True)
        length = sum(s for _, s in film)
        self.films[sid] = {"duration": length, "actionEnd": length, "run": str(len(self.films)) + str(film)}
        (self.ws / "out/shots/manifest.json").write_text(json.dumps(self.films))

    def voice(self, sid, seconds):
        with wave.open(str(self.ws / f"out/voice/{sid}.wav"), "wb") as w:
            w.setparams((1, 2, 24000, 0, "NONE", ""))
            w.writeframes(struct.pack("<2h", 9000, -9000) * int(seconds * 12000))
        self.run("voice.py", "adopt", sid)

    def edits(self, edits):
        (self.ws / "edits.json").write_text(json.dumps(edits))

    def run(self, script, *args, ok=True):
        p = subprocess.run([sys.executable, "-B", str(SCRIPTS / script), str(self.ws), *args], capture_output=True, text=True)
        assert (p.returncode == 0) == ok, p.stdout + p.stderr
        return p.stdout + p.stderr

    def check(self):
        """Run check.py. Returns {shot: [(colour in the picture, words), ...]}."""
        out, found, sid = self.run("check.py"), {}, None
        for line in out.splitlines():
            if m := re.match(r"(\S+)\s.*?(\S+\.png)$", line):
                sid, sheet = m[1], self.ws / m[2]
                found[sid] = []
            elif sid and (m := re.match(r"  picture (\d+)  (\d+\.\d) s  (.*)$", line)):
                found[sid].append((self.colour(sheet, int(m[1])), m[3]))
                self.pictures[sid] = int(m[1])
        return found

    def review_page(self, stage):
        """The shots as the review page receives them, by id."""
        p = subprocess.Popen([sys.executable, "-B", str(SCRIPTS / "review.py"), str(self.ws), "--stage", stage], stdout=subprocess.PIPE, text=True)
        try:
            url = next(m[0] for line in p.stdout if (m := re.search(r"http://\S+", line)))
            with urllib.request.urlopen(url + "data") as r:
                return {s["id"]: s for s in json.load(r)["shots"]}
        finally:
            p.terminate()
            p.wait()
            p.stdout.close()

    def feedback(self, *items):
        """A saved review round, as review.py writes it."""
        (self.ws / "feedback").mkdir(exist_ok=True)
        (self.ws / "feedback/round-001.json").write_text(json.dumps({"stage": "shots", "items": [
            {"n": n, "status": "open", "note": "", **i} for n, i in enumerate(items, 1)]}))

    def colour(self, sheet, n):
        """The colour of picture n on a sheet: two per row, left to right, all 16:9."""
        size = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(sheet)], text=True)
        width = int(size.split(",")[0]) // 2
        x, y = (n - 1) % 2 * width + width // 2, (n - 1) // 2 * (width * 9 // 16) + width // 4
        rgb = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(sheet), "-vf", f"crop=2:2:{x}:{y},scale=1:1,format=rgb24", "-f", "rawvideo", "-"])
        return min(COLOURS, key=lambda c: sum((a - b) ** 2 for a, b in zip(COLOURS[c], rgb)))
