#!/usr/bin/env bash
# Create a demo workspace. Never overwrites existing files.
#   init.sh <workspace-dir>
set -euo pipefail
[[ $# -eq 1 ]] || { echo "usage: init.sh <workspace-dir>" >&2; exit 2; }
here="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
ws="$1"

# Name everything that is missing at once, before creating anything.
missing=()
need() { local what="$1"; shift; "$@" >/dev/null 2>&1 || missing+=("$what"); }
need "Node.js 20 or newer" node -e 'process.exit(parseInt(process.versions.node) < 20 ? 1 : 0)'
need "npm" command -v npm
need "Python 3.8 or newer (python3)" python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))'
need "ffprobe (comes with ffmpeg)" command -v ffprobe
need "ffmpeg 5.1 or newer" ffmpeg -v error -f lavfi -i color=d=0.1 -fps_mode cfr -f null -
encoders="$(ffmpeg -hide_banner -encoders 2>/dev/null || true)"
need "an ffmpeg build with libx264 or libopenh264" grep -qE ' (libx264|libopenh264) ' <<<"$encoders"
if ((${#missing[@]})); then
  echo "missing prerequisites:" >&2
  printf '  - %s\n' "${missing[@]}" >&2
  exit 1
fi

mkdir -p "$ws"/{shots,out/voice,out/shots,downloads}
for f in demo.config.json script.md steps.js reset.sh NOTES.md; do
  [[ -e "$ws/$f" ]] || cp "$here/../templates/$f" "$ws/$f"
done
chmod +x "$ws/reset.sh"
# The workspace holds a login session, screenshots and large captures.
[[ -e "$ws/.gitignore" ]] || printf '%s\n' auth.json node_modules/ shots/ out/ downloads/ build/ feedback/ > "$ws/.gitignore"
if [[ ! -d "$ws/node_modules/playwright-core" ]]; then
  [[ -e "$ws/package.json" ]] || echo '{"private":true}' > "$ws/package.json"
  npm install --prefix "$ws" --no-fund --no-audit --silent playwright-core
fi
# Starting it is the only sure test that the browser is there and works.
(cd "$ws" && node -e '
const c = JSON.parse(require("fs").readFileSync("demo.config.json", "utf8"));
require("./node_modules/playwright-core").chromium.launch(c.browserPath ? { executablePath: c.browserPath } : { channel: "chrome" })
  .then(b => b.close()).catch(e => { console.error(e.message.split("\n")[0]); process.exit(1); });') || {
  echo "missing prerequisite: a browser. Install Google Chrome, or set browserPath in $ws/demo.config.json to another Chromium, then run this again" >&2; exit 1; }
echo "workspace ready: $ws"
