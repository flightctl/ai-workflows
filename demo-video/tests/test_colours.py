"""Light greys must survive filming and mixing; they used to play as white."""
import subprocess, unittest

from demo import SCRIPTS, Demo

GREY = 242
FILM = """
const { startCamera } = require(process.argv[1]);
const data = require('fs').readFileSync(process.argv[2]).toString('base64');
const sleep = ms => new Promise(r => setTimeout(r, ms));
let frame;
const cdp = { on: (_, f) => { frame = f; }, send: async m => { if (m === 'Page.startScreencast') frame({ data, metadata: { timestamp: 0 } }); } };
const page = { context: () => ({ newCDPSession: async () => cdp }), mouse: { move: async () => {} }, waitForTimeout: sleep };
(async () => {
  const camera = await startCamera(page, process.argv[3], { width: 320, height: 180 });
  camera.roll('1.0'); await sleep(500);
  camera.encode(camera.cut(), process.argv[4]);
})().catch(e => { console.error(e); process.exit(1); });
"""


def ffmpeg(*args):
    return subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True, capture_output=True).stdout


def grey(video):
    """The colour a player shows, read as BT.709 limited range."""
    return ffmpeg("-i", video, "-frames:v", 1, "-vf", "scale=1:1:in_range=limited:in_color_matrix=bt709,format=rgb24", "-f", "rawvideo", "-")


def tags(video):
    return subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=color_range,color_space",
                                    "-of", "csv=p=0", str(video)], text=True).strip()


class Colours(unittest.TestCase):
    def right(self, video):
        self.assertEqual(tags(video), "tv,bt709")
        for c in grey(video):
            self.assertAlmostEqual(c, GREY, delta=3)

    def frame(self, d):
        ffmpeg("-f", "lavfi", "-i", f"color=0x{GREY:02x}{GREY:02x}{GREY:02x}:s=320x180", "-frames:v", 1, d / "frame.jpg")
        return d / "frame.jpg"

    def mixed(self, d, clip):
        d.film("1.0", [("white", 1)])
        clip(d.ws / "out/shots/1.0.mp4")
        d.run("mix.py", "shots")
        self.right(d.ws / "out/preview/1.0.mp4")

    def demo(self):
        d = Demo(self)
        d.config(source="none")
        d.shot("1.0", "Hello there.", [("white", 1)])
        return d

    def test_filmed_clip_and_its_preview(self):
        d = self.demo()
        def film(out):
            subprocess.run(["node", "-e", FILM, str(SCRIPTS / "lib/recorder.js"), str(self.frame(d.ws)), str(d.ws / "capture"), str(out)], check=True)
            self.right(out)
        self.mixed(d, film)

    def test_older_untagged_clip(self):
        d = self.demo()
        # What the recorder used to write: full-range values with no tag.
        self.mixed(d, lambda out: ffmpeg("-f", "lavfi", "-i", "color=s=320x180:r=30:d=1,format=yuv420p,geq=lum=242:cb=128:cr=128", "-c:v", "mpeg4", "-q:v", 2, out))


if __name__ == "__main__":
    unittest.main()
