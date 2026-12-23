# Installing Voicebox

Free, open source, runs locally: https://github.com/jamiepine/voicebox. Facts
below are from its docs at version 0.7.3. If something doesn't match, read the
[installation page](https://github.com/jamiepine/voicebox/blob/main/docs/content/docs/overview/installation.mdx).

Give the user only the part for their machine. Offer to do the download and
launch yourself where you can, and wait for a yes: it is a large download and a
new app on their machine.

## Is it worth it here?

Say this before they decide:

- **Disk and memory:** the app is 0.5 to 0.8 GB, plus a voice model (about 2.4 GB
  for Qwen 0.6B, 3.5 GB for 1.7B). GPU support on Linux adds several more GB. 8 GB RAM is the
  minimum, 16 GB recommended.
- **Speed:** without a GPU expect roughly an hour of generation for a 15-minute
  demo. A GPU or Apple Silicon is much faster.
- **Their time:** cloning their voice needs a 10 to 30 second recording.

## Install

| Platform | How |
|----------|-----|
| macOS, Apple Silicon | [DMG](https://voicebox.sh/download/mac-arm) |
| macOS, Intel | [DMG](https://voicebox.sh/download/mac-intel). 0.7 is the last release that supports it |
| Windows | [MSI](https://voicebox.sh/download/windows) |
| Debian, Ubuntu | `Voicebox_<version>_amd64.deb` from the [latest release](https://github.com/jamiepine/voicebox/releases/latest), then `sudo apt install ./Voicebox_*_amd64.deb` |
| Other Linux, x86_64, glibc 2.35+ | `Voicebox_<version>_amd64.AppImage` from the same page, then `chmod +x` and run it |

With the GitHub CLI, the AppImage is:

```bash
gh release download -R jamiepine/voicebox -p '*_amd64.AppImage' -D ~/Applications
chmod +x ~/Applications/Voicebox_*_amd64.AppImage
```

If the AppImage can't mount because FUSE is missing, start it with
`APPIMAGE_EXTRACT_AND_RUN=1`.

There is no prebuilt package for Linux on ARM.

## First run, done by the user in the app

1. Start Voicebox and wait for the green server status.
2. With an NVIDIA GPU, or an AMD GPU on Linux, install its backend in
   **Settings → GPU**.
3. **Profiles → New Profile**. Either clone a voice from 10 to 30 seconds of
   clear speech in a quiet room, in the tone wanted for the demo, or pick a
   preset voice, which needs no recording.
4. Generate one short sentence with that profile. This downloads the model; the
   skill never downloads one silently.

The app must stay running while clips are generated.

Then run `voice.py "{ws}" preflight` again. It should print `VOICE READY`.
