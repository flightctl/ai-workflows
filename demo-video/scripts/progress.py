"""Progress of the long steps, in out/progress.log: one log for every script, so a
chain of steps can be followed with a single `tail -f`.

Every step ends with a "done", "FAILED" or "stopped" line, and a running one writes
about every 15 seconds. lib/progress.js writes the same lines for the scripts in
Node, and templates/reset.sh for the reset.
"""
import os, signal, threading, time
from pathlib import Path

BEAT = float(os.environ.get("DEMO_PROGRESS_SECONDS", 15))


def span(s):
    return f"{s:.0f} s" if s < 90 else f"{s / 60:.0f} min"


class Progress:
    """Use as a context manager. Writes nothing until there is something to do."""

    def __init__(self, ws, name):
        self.name, self.log = name, Path(ws) / "out/progress.log"
        self.lock, self.over = threading.RLock(), threading.Event()
        self.t0 = self.last = time.time()
        self.begun, self.now = False, ""
        self.sizes, self.finished, self.started, self.measured = {}, 0.0, 0, False

    def write(self, text):
        with self.lock:
            self.begun, self.last = True, time.time()
            self.log.parent.mkdir(parents=True, exist_ok=True)
            with self.log.open("a") as f:
                f.write(f"{time.strftime('%H:%M:%S')}  {self.name:<11} {text}\n")

    def stage(self, text):
        """Work that isn't one of the counted items."""
        self.now = text
        self.write(text)

    def plan(self, sizes, measured=False):
        """{item: expected seconds}, or with measured=False any size that grows with the time it takes."""
        self.sizes, self.measured, self.t0 = sizes, measured, time.time()

    def left(self):
        total, spent = sum(self.sizes.values()), time.time() - self.t0
        if not total or not (self.measured or self.finished):
            return ""
        # Correct the expectation by how the finished items went. Against measured
        # times, one odd item at the start shouldn't swing it.
        prior = total / 10 if self.measured else 0
        s = (total - self.finished) * (spent + prior) / (self.finished + prior)
        return ", under a minute left" if s < 60 else f", about {s / 60:.0f} min left"

    def start(self, item):
        with self.lock:
            self.started += 1
            self.now = f"[{self.started}/{len(self.sizes)}] {item}"
            self.write(self.now + self.left())

    def finish(self, item, error=None):
        with self.lock:
            self.finished += self.sizes[item]
            if error:
                self.write(f"{item} FAILED: {' '.join(str(error).split())[:300]}")

    def beat(self):
        while not self.over.wait(BEAT / 5):
            with self.lock:
                if self.begun and not self.over.is_set() and time.time() - self.last >= BEAT:
                    self.write(f"{self.now}, still working".lstrip(", "))

    def __enter__(self):
        self.t_all = time.time()
        signal.signal(signal.SIGTERM, self.stopped)
        threading.Thread(target=self.beat, daemon=True).start()
        return self

    def stopped(self, number, _):
        self.over.set()
        self.write(f"stopped after {span(time.time() - self.t_all)}")
        signal.signal(number, signal.SIG_DFL)
        os.kill(os.getpid(), number)

    def __exit__(self, kind, e, _):
        self.over.set()
        code = getattr(e, "code", None)
        took = span(time.time() - self.t_all)
        if kind is KeyboardInterrupt:
            self.write(f"stopped after {took}")
        elif e is not None and not (kind is SystemExit and code in (None, 0)):
            why = f"exit code {code}" if isinstance(code, int) else " ".join(str(e).split())[:300] or kind.__name__
            self.write(f"FAILED after {took}: {why}")
        elif self.begun:
            self.write(f"done in {took}")

