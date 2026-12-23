"""Run with: python3 -m unittest discover demo-video/tests"""
import os, shutil, subprocess, tempfile, unittest
from pathlib import Path

INIT = Path(__file__).resolve().parent.parent / "scripts/init.sh"


class PrerequisitesAreCheckedBeforeAnythingIsCreated(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bin, self.ws = Path(tmp.name) / "bin", Path(tmp.name) / "ws"
        self.bin.mkdir()
        for tool in ("bash", "readlink", "dirname", "grep", "mkdir", "cp", "chmod", "cat"):
            (self.bin / tool).symlink_to(shutil.which(tool))

    def fake(self, tool, script):
        (self.bin / tool).write_text(f"#!/bin/bash\n{script}\n")
        (self.bin / tool).chmod(0o755)

    def init(self):
        p = subprocess.run([str(self.bin / "bash"), str(INIT), str(self.ws)], env={**os.environ, "PATH": str(self.bin)}, capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertFalse(self.ws.exists())
        return p.stderr

    def test_every_missing_tool_is_named_at_once(self):
        out = self.init()
        for tool in ("Node.js 20", "npm", "Python 3.8", "ffmpeg", "ffprobe"):
            self.assertIn(tool, out)

    def test_tools_that_are_too_old_are_named_with_what_is_needed(self):
        self.fake("node", "exit 1")  # what the version test returns on an old one
        self.fake("python3", "exit 1")
        for tool in ("npm", "ffprobe"):
            self.fake(tool, "exit 0")
        self.fake("ffmpeg", '[[ "$*" == *fps_mode* ]] && exit 1; echo " V..... mpeg4"')
        out = self.init()
        for need in ("Node.js 20", "Python 3.8", "ffmpeg 5.1", "libx264 or libopenh264"):
            self.assertIn(need, out)
        self.assertNotIn("npm", out)


if __name__ == "__main__":
    unittest.main()
