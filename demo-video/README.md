# Demo Video

Plans, rehearses, records and narrates a demo video of a product's web UI. The
agent drives a headless Chrome with a visible cursor, so filming is repeatable
and needs nobody at the screen. Each shot is its own clip: you approve or flag
them one by one, and only the changed ones come back. The voice can be yours, recorded or cloned.

It works for any product with a web UI. Nothing in it is tied to one product: what
is specific (URL, login, clicks, reset, story) lives in the demo's workspace.

## Step by step

You run one command per step, and the agent stops after each one for you to look.
The pictures show the review page, on a real demo of resource sync in
[Flight Control](https://github.com/flightctl/flightctl), made with this skill.

```mermaid
flowchart LR
  setup --> plan --> rehearse --> narrate & record --> shots[review shots] --> mix --> video[review video]
  shots -. fix flagged shots .-> rehearse
  video -. fix flagged shots .-> rehearse
```

### 1. `/setup`: get in

You agree on the UI, the login and the voice. The agent then logs in from scratch
to prove that it can, and checks that the voice is available. Setup is done when
both are ready, for example:

```text
UI READY: https://flightctl.example.com, logged in
VOICE READY: http://127.0.0.1:17493, profile Narrator (cloned), engine qwen 0.6B, on cpu
```

### 2. `/plan`: write the script

The agent learns the feature and tries the whole story, through the CLI or API
first if there is one, then in the UI. The result is `script.md`: one section per
shot, with every claim verified. This is one shot, slightly shortened:

```markdown
### 2.2 Add the resource sync
- **Screen:** Wizard step Add resource sync.
- **Action:** Click Next. Type the name store-fleets, the target revision main and the path /fleets.
- **Narration:**
  > Next is the resource sync itself. It needs a name, the branch to follow, and
  > the folder to read. We follow main, so a change can be reviewed in a pull
  > request before it reaches any device.
```

### 3. `/rehearse`: click through it

The agent turns the script into browser steps (`steps.js`) and a reset
(`reset.sh`), then does a full dry run from a clean reset. You get one screenshot
per shot. The yellow rings mark what the narration points at; they aren't filmed.

### 4. `/narrate`: add the voice

One voice clip per shot, generated or recorded by you. You hear one sample first.
You judge the rest together with the picture, on the review page: say what is wrong
with the voice, or edit the words.

![The review page on a filmed shot, with its narration open for editing and an example flag: "Too fast"](images/narrate.jpg)

### 5. `/record`: film it

Only when you ask. One clip per shot, in `out/shots/`. The agent compares pictures
from each clip with the narration, fixes mismatches and leaves you a note where it
is unsure. You then watch each shot with its voice, and approve it or flag it.

![The review page going through the filmed shots: nine approved, and the agent's note on shot 4.1](images/record.jpg)

### 6. `/review`: approve or flag

A local page with the picture on the left and the script on the right. Pick a tag
where something is off, or edit the narration in place; each flag gets its
cheapest fix. It works on the rehearsal (below), on each filmed shot with its
voice, and on the whole video. When reviewing shots, **Approve all** approves
everything you haven't flagged; press it again to undo, or send to finish.

![The review page on a rehearsal, with an example flag on shot 2.1: "Cursor unclear" and a note](images/review.jpg)

### 7. `/mix`: the finished video

All shots become `out/final.mp4`, with subtitles. A last `/review` covers the whole
video.

![The review page on the finished video, with an example flag on shot 5.2: "Pause too long" and a note](images/mix.jpg)

Generating the voice, rehearsing and filming can take many minutes. To follow them, run
`tail -f out/progress.log` in the demo's folder:

```text
17:22:40  voice       [7/23] 2.4, about 14 min left
17:41:06  reset       [2/4] deleting the test orders
17:43:21  film        [12/24] 4.4, waiting for getByText('Approved'), 30 s of at most 120 s
17:49:02  film        done in 7 min
```

Files live in `.artifacts/demo-video/{demo}/` in the product's repo. Nothing is
recorded until you ask.

## Prerequisites

`scripts/init.sh`, which the agent runs first, checks the tools under "On this
machine", including that the browser starts, and names whatever is missing. It
doesn't check disk space.

### On this machine

| Tool | Version | Used for |
|------|---------|----------|
| Linux, or macOS 12.3+ | | Only Linux has been tested. On Windows, use WSL |
| Node.js with npm | 20+ | Driving the browser. `playwright-core` is installed into the workspace, so the first run needs the npm registry |
| Google Chrome | current | Filming, headless. For another Chromium set `browserPath` in `demo.config.json` |
| `ffmpeg` with `ffprobe` | 5.1+, built with `libx264` or `libopenh264` | Encoding, mixing, picture checks |
| Python (`python3`) | 3.8+ | Timing, voice, mixing, review page. No packages needed |
| Free disk space | about 2 GB for a 15-minute demo | Raw frames, deleted once encoded |

### From the product

- **A running UI** this machine can reach, with the feature already in it.
- **A username and password** that can do everything in the demo. SSO and MFA
  can't be scripted. Not needed if the UI has no login.
- **An environment you may wipe.** It is reset before every recording, so don't
  use a shared or production one.

### From the agent

It must be able to run shell commands, including long ones in the background, and
to **look at images**: rehearsal and the picture check depend on it.

### For a voice (optional)

One of these. With neither, you get a silent video with subtitles, and can add a
voice later.

- **[Voicebox](https://github.com/jamiepine/voicebox)**, running, with a voice
  profile and a downloaded model. It needs 8 GB of RAM (16 recommended) and
  several GB of disk. Without a GPU, expect about an hour of generation for a
  15-minute demo. See the [install help](references/install-voicebox.md).
- **Your own recordings**, one PCM WAV per shot.

Clone only your own voice, or one whose owner agreed.

## What it asks you for

- **UI:** its URL, how this machine reaches it, and a login. Put `DEMO_USER=`
  and `DEMO_PASSWORD=` in a mode-600 file outside the repo and name it in
  `credentialsFile`, or export them.
- **Voice:** Voicebox, your own recordings, or none. For Voicebox: where it runs
  and which profile to use. It can run on another machine through a tunnel.

## Limits

- Web UIs only, one browser tab, plus a terminal window for short commands. No
  desktop or mobile apps.
- Built around English narration. Lengths are estimated by counting words, so
  languages written without spaces need work, and the check for a lost "not" is
  English only.
- Reshooting one shot still needs a reset: the shots before it are replayed
  quickly, without filming, to get back to the right state.
- Relative times on screen ("2 minutes ago") can differ between a reshot shot and
  its neighbours.
- The agent checks still pictures, not motion or sound, so those are yours to judge.

## Tests

`python3 -m unittest discover demo-video/tests` from the repo root. Needs `ffmpeg`
and Node.js, and takes about two minutes.
