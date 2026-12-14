#!/usr/bin/env bash
# Check whether the local ai-workflows clone is behind the configured remote
# If so, write a marker file and send a desktop notification (Fedora/Linux).
#
# Intended to run from a systemd --user timer. Safe to run repeatedly:
# notifies at most once per new SHA in the configured remote.

set -euo pipefail

INSTALL_DIR="${AI_WORKFLOWS_DIR:-${HOME}/.ai-workflows}"
REMOTE_REF="${AI_WORKFLOWS_REMOTE_REF:-origin/main}"
MARKER="${INSTALL_DIR}/.update-available"
STATE_DIR="${XDG_STATE_HOME:-${HOME}/.local/state}/ai-workflows"
LAST_NOTIFIED="${STATE_DIR}/last-notified-sha"
FETCH_ATTEMPTS="${AI_WORKFLOWS_FETCH_ATTEMPTS:-5}"
FETCH_DELAY_SECONDS="${AI_WORKFLOWS_FETCH_DELAY_SECONDS:-5}"

MAX_FETCH_ATTEMPTS=1000
if [[ ! "$FETCH_ATTEMPTS" =~ ^[1-9][0-9]*$ ]] ||
   (( ${#FETCH_ATTEMPTS} > 4 )) ||
   { (( ${#FETCH_ATTEMPTS} == 4 )) && (( FETCH_ATTEMPTS > MAX_FETCH_ATTEMPTS )); }; then
  echo "ai-workflows: AI_WORKFLOWS_FETCH_ATTEMPTS must be an integer from 1 to ${MAX_FETCH_ATTEMPTS} (got: ${FETCH_ATTEMPTS})" >&2
  exit 1
fi

MAX_FETCH_DELAY_SECONDS=300
if [[ ! "$FETCH_DELAY_SECONDS" =~ ^[0-9]+$ ]] ||
   (( ${#FETCH_DELAY_SECONDS} > 3 )) ||
   (( 10#$FETCH_DELAY_SECONDS > MAX_FETCH_DELAY_SECONDS )); then
  echo "ai-workflows: AI_WORKFLOWS_FETCH_DELAY_SECONDS must be an integer from 0 to ${MAX_FETCH_DELAY_SECONDS} (got: ${FETCH_DELAY_SECONDS})" >&2
  exit 1
fi

if [[ ! -d "$INSTALL_DIR" ]]; then
  echo "ai-workflows: install dir not found: $INSTALL_DIR" >&2
  exit 0
fi

# Resolve through symlink so we operate on the real git clone.
REPO_DIR="$(readlink -f "$INSTALL_DIR")"
if [[ ! -d "${REPO_DIR}/.git" ]] && ! git -C "$REPO_DIR" rev-parse --git-dir >/dev/null 2>&1; then
  echo "ai-workflows: not a git repo: $REPO_DIR" >&2
  exit 0
fi

mkdir -p "$STATE_DIR"

# Serialize timer + --once paths so concurrent runs cannot double-notify.
exec 9>"${STATE_DIR}/update-check.lock"
flock 9

cd "$REPO_DIR"

# Fetch the same ref we compare against (default origin/main).
FETCH_REMOTE="${REMOTE_REF%%/*}"
FETCH_BRANCH="${REMOTE_REF#*/}"
if [[ "$FETCH_REMOTE" == "$REMOTE_REF" ]]; then
  FETCH_REMOTE="origin"
  FETCH_BRANCH="$REMOTE_REF"
fi
MERGE_REF="refs/remotes/${FETCH_REMOTE}/${FETCH_BRANCH}"

# Network interfaces may not be ready immediately after login. Retry briefly
# before allowing the daily timer to skip this check.
fetch_failed=false
fetch_error=""
for ((attempt=1; attempt<=FETCH_ATTEMPTS; attempt++)); do
  if fetch_error="$(git fetch --quiet "$FETCH_REMOTE" "$FETCH_BRANCH" 2>&1)"; then
    fetch_failed=false
    break
  fi
  fetch_failed=true
  if [[ -n "$fetch_error" ]]; then
    printf 'ai-workflows: git fetch attempt %d/%d: %s\n' "$attempt" "$FETCH_ATTEMPTS" "$fetch_error" >&2
  fi
  if ((attempt < FETCH_ATTEMPTS)); then
    echo "ai-workflows: fetch attempt ${attempt}/${FETCH_ATTEMPTS} failed; retrying in ${FETCH_DELAY_SECONDS}s"
    sleep "$FETCH_DELAY_SECONDS"
  fi
done

if $fetch_failed; then
  echo "ai-workflows: fetch failed after ${FETCH_ATTEMPTS} attempts (offline?); skipping check" >&2
  if [[ -n "$fetch_error" ]]; then
    printf 'ai-workflows: git fetch: %s\n' "$fetch_error" >&2
  fi
  exit 0
fi

if ! git rev-parse --verify "$MERGE_REF" >/dev/null 2>&1; then
  echo "ai-workflows: missing ref $MERGE_REF" >&2
  exit 0
fi

REMOTE_SHA="$(git rev-parse "$MERGE_REF")"
BEHIND="$(git rev-list --count "HEAD..${MERGE_REF}" 2>/dev/null || echo 0)"
BRANCH="$(git branch --show-current 2>/dev/null || echo detached)"
UPDATE_CMD="aiw-update"
if [[ "$BRANCH" != "main" ]]; then
  UPDATE_CMD="aiw-update --checkout-main"
fi

if [[ "$BEHIND" -eq 0 ]]; then
  rm -f "$MARKER"
  echo "ai-workflows: up to date with ${REMOTE_REF} (branch=${BRANCH})"
  exit 0
fi

SHORT_SHA="$(git rev-parse --short "$REMOTE_SHA")"
SUBJECT="$(git log -1 --format='%s' "$REMOTE_SHA")"

cat > "$MARKER" <<EOF
behind=${BEHIND}
remote_ref=${REMOTE_REF}
remote_sha=${REMOTE_SHA}
branch=${BRANCH}
checked_at=$(date -Iseconds)
latest_subject=${SUBJECT}
update_cmd=${UPDATE_CMD}
EOF

echo "ai-workflows: ${BEHIND} commit(s) behind ${REMOTE_REF} (${SHORT_SHA})"

# Deduplicate notifications for the same remote tip.
if [[ -f "$LAST_NOTIFIED" ]] && [[ "$(cat "$LAST_NOTIFIED")" == "$REMOTE_SHA" ]]; then
  echo "ai-workflows: already notified for ${SHORT_SHA}; skipping toast"
  exit 0
fi

COMMIT_WORD="commits"
[[ "$BEHIND" -eq 1 ]] && COMMIT_WORD="commit"

TITLE="New update for ai-workflows"
BODY="${BEHIND} new ${COMMIT_WORD} on ${REMOTE_REF}

Update with:
  ${UPDATE_CMD}"

if command -v notify-send >/dev/null 2>&1; then
  # --expire-time in ms; keep it visible long enough to notice during testing.
  if notify-send --app-name="ai-workflows" --urgency=normal --expire-time=20000 \
    "$TITLE" "$BODY"; then
    echo "$REMOTE_SHA" > "$LAST_NOTIFIED"
  else
    echo "ai-workflows: notify-send failed; will retry next check" >&2
  fi
else
  # No desktop notifier — keep the marker file and avoid spamming every run.
  echo "ai-workflows: notify-send not found; wrote marker at $MARKER" >&2
  echo "$REMOTE_SHA" > "$LAST_NOTIFIED"
fi
