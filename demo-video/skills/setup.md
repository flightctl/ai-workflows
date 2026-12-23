---
name: setup
description: Agree on and check access to the UI and the voice.
---

# Setup

Create the workspace first (see the controller). `init.sh` stops with a list if a
prerequisite is missing: give the user that list with the install command for their
system, and install only what they agree to. `../README.md` has the full list.
You also need to be able to view images; if you can't, say so now.

Look before asking: the repo's docs and running services often reveal the URL and
default login, and the voice preflight lists the available profiles. Then ask for everything still unknown in
one message, offering what you found as the default.

## 1. The UI

Settle these:

- **URL** (`baseUrl`), and the product version running there.
- **Route from this machine:** direct, VPN, hosts entry or tunnel. The browser
  runs here, so it must work from here, including any login redirect to another
  host name.
- **Certificate:** set `ignoreHTTPSErrors` only for a deployment the user
  confirms is self-signed.
- **Login:** which account, and whether its role can do everything in the demo.
  The user puts `DEMO_USER=` and `DEMO_PASSWORD=` in a mode-600 file outside the
  repo, by default `~/.config/demo-video/{demo}.env`; set `credentialsFile` to
  it. Use the host's private secret prompt if it has one. For a documented
  development default you may write the file yourself.
- **SSO or MFA** can't be scripted here. Ask for a local account.
- **CLI or API:** whether the product has one, and that it reaches this same
  deployment with a working login. Plan uses it to test the story before the UI.
  It's optional; note in `NOTES.md` if there is none.
- **May it be wiped?** Whether this environment is disposable, and who else uses
  it.

Write `exports.login` and `exports.loggedIn` in `steps.js` for the real login
page, or delete both if there is no login. Then:

```bash
node "{skill}/scripts/check-ui.js" "{ws}"
```

It logs in from scratch and says what is wrong if it can't. Look at its
screenshot.

## 2. The voice

Voice is optional. Ask whether the user has Voicebox, and set `voice.source`:

- **`voicebox`**: they have it. It generates locally, including in their cloned
  voice.
- **`none`**: they don't, or want no audio. Voice generation is skipped and the
  result is a silent video with subtitles, paced for reading. This is the default without Voicebox.
  Mention once that they can install it (free, local, a few GB) or record the
  clips themselves. If they want to install it, follow
  `../references/install-voicebox.md`.
- **`user`**: they record the clips, or make them with another tool.

It can change later without redoing the script. With `none` or `user`, setup of
the voice ends here. For Voicebox:

```bash
python3 "{skill}/scripts/voice.py" "{ws}" preflight
```

- **Not reachable:** ask where it runs. On this machine, the user starts the
  app. On another machine, use a tunnel
  (`ssh -N -L 17493:127.0.0.1:17493 <host>`) and keep `voice.api` local. If it
  isn't installed, treat it as not having Voicebox, above.
- **Profile:** show the profiles it lists and let the user pick; never choose a
  cloned voice for them. Creating a profile needs a voice sample, so the user
  does that in the app.
- **Engine and model:** leave empty to follow the profile and use a downloaded
  model. If none is downloaded, tell the user, since they are gigabytes.
- **No GPU:** pass on the speed warning and the suggested fix.

**Done when** `check-ui.js` prints `UI READY` (or `UI REACHABLE` for a UI with no
login), and the voice preflight prints `VOICE READY` or the user has postponed
the voice. Record the choices in `NOTES.md`, without credentials.
