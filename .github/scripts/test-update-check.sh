#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TEST_ROOT="$(mktemp -d)"
ORIGIN_REPO="${TEST_ROOT}/origin.git"
REPO="${TEST_ROOT}/repo"
STATE_HOME="${TEST_ROOT}/state"
TEST_BIN="${TEST_ROOT}/bin"
FETCH_CALLS="${TEST_ROOT}/fetch-calls"
SLEEP_CALLS="${TEST_ROOT}/sleep-calls"
LAST_OUTPUT="${TEST_ROOT}/last-output"
LAST_STATUS="${TEST_ROOT}/last-status"
REAL_GIT="$(command -v git)"
export FETCH_CALLS SLEEP_CALLS
trap 'rm -rf "$TEST_ROOT"' EXIT

mkdir -p "$STATE_HOME" "$TEST_BIN"

git init --bare -q "$ORIGIN_REPO"
git init -q -b main "$REPO"
git -C "$REPO" remote add origin "$ORIGIN_REPO"
git -C "$REPO" -c user.name='Test User' -c user.email='test@example.com' commit \
  --allow-empty -q -m 'update-check fixture'
git -C "$REPO" push -q origin main
git -C "$REPO" fetch -q origin main

cat > "${TEST_BIN}/git" <<EOF
#!/usr/bin/env bash
set -u
if [[ "\${1:-}" == "fetch" ]]; then
  attempts=\$(<"\$FETCH_CALLS")
  attempts=\$((attempts + 1))
  printf '%s\n' "\$attempts" > "\$FETCH_CALLS"
  if [[ "\$FETCH_RESULT_MODE" == "fail-first" && "\$attempts" -eq 1 ]] ||
     [[ "\$FETCH_RESULT_MODE" == "fail-all" ]]; then
    echo 'stub fetch failed' >&2
    exit 1
  fi
fi
exec "$REAL_GIT" "\$@"
EOF
chmod +x "${TEST_BIN}/git"

cat > "${TEST_BIN}/sleep" <<'EOF'
#!/usr/bin/env bash
set -u
printf '%s\n' "$*" >> "$SLEEP_CALLS"
EOF
chmod +x "${TEST_BIN}/sleep"

run_check() {
  local mode="$1"
  local delay_seconds="${2:-0}"
  local attempts="${3:-3}"
  local output status
  rm -f "${REPO}/.update-available"
  : > "$FETCH_CALLS"
  : > "$SLEEP_CALLS"

  set +e
  output="$(
    FETCH_RESULT_MODE="$mode" \
    AI_WORKFLOWS_DIR="$REPO" \
    XDG_STATE_HOME="$STATE_HOME" \
    AI_WORKFLOWS_FETCH_ATTEMPTS="$attempts" \
    AI_WORKFLOWS_FETCH_DELAY_SECONDS="$delay_seconds" \
    PATH="${TEST_BIN}:/usr/local/bin:/usr/bin:/bin" \
      "${REPO_ROOT}/hack/update-check.sh" 2>&1
  )"
  status=$?
  set -e

  printf '%s\n' "$output"
  printf '%s\n' "$output" > "$LAST_OUTPUT"
  printf '%s\n' "$status" > "$LAST_STATUS"
}

printf '%s\n' '--- retry succeeds after one failed fetch ---'
run_check fail-first
[[ "$(cat "$LAST_STATUS")" -eq 0 ]]
[[ "$(cat "$FETCH_CALLS")" -eq 2 ]]
[[ "$(wc -l < "$SLEEP_CALLS")" -eq 1 ]]
[[ "$(sed -n '1p' "$SLEEP_CALLS")" == "0" ]]
[[ ! -e "${REPO}/.update-available" ]]
cat "$LAST_OUTPUT" | grep -qF 'ai-workflows: git fetch attempt 1/3: stub fetch failed'
cat "$LAST_OUTPUT" | grep -qF 'up to date with origin/main (branch=main)'

printf '%s\n' '--- maximum delay is accepted ---'
run_check fail-first 300 2
[[ "$(cat "$LAST_STATUS")" -eq 0 ]]
[[ "$(cat "$FETCH_CALLS")" -eq 2 ]]
[[ "$(wc -l < "$SLEEP_CALLS")" -eq 1 ]]
[[ "$(sed -n '1p' "$SLEEP_CALLS")" == "300" ]]
cat "$LAST_OUTPUT" | grep -qF 'up to date with origin/main (branch=main)'

printf '%s\n' '--- all retries fail ---'
run_check fail-all
all_output="$(cat "$LAST_OUTPUT")"
printf '%s\n' "$all_output" | grep -qF 'fetch attempt 1/3 failed; retrying in 0s'
printf '%s\n' "$all_output" | grep -qF 'fetch attempt 2/3 failed; retrying in 0s'
printf '%s\n' "$all_output" | grep -qF 'fetch failed after 3 attempts'
[[ "$(grep -cF 'ai-workflows: git fetch attempt ' "$LAST_OUTPUT")" -eq 3 ]]
printf '%s\n' "$all_output" | grep -qF 'stub fetch failed'
[[ "$(cat "$LAST_STATUS")" -eq 0 ]]
[[ "$(cat "$FETCH_CALLS")" -eq 3 ]]
[[ "$(wc -l < "$SLEEP_CALLS")" -eq 2 ]]
[[ ! -e "${REPO}/.update-available" ]]
if grep -qF 'up to date with origin/main' "$LAST_OUTPUT"; then
  echo 'All-failed fetch unexpectedly reached the update comparison' >&2
  exit 1
fi

printf '%s\n' '--- invalid attempt counts are rejected ---'
for attempts_value in 0 -1 2.5 1001 banana 9223372036854775808; do
  : > "$FETCH_CALLS"
  set +e
  output="$(
    FETCH_RESULT_MODE=fail-all \
    AI_WORKFLOWS_DIR="$REPO" \
    XDG_STATE_HOME="$STATE_HOME" \
    AI_WORKFLOWS_FETCH_ATTEMPTS="$attempts_value" \
    AI_WORKFLOWS_FETCH_DELAY_SECONDS=0 \
    PATH="${TEST_BIN}:/usr/local/bin:/usr/bin:/bin" \
      "${REPO_ROOT}/hack/update-check.sh" 2>&1
  )"
  status=$?
  set -e

  printf '%s attempts_value=%s status=%s\n' "$output" "$attempts_value" "$status"
  [[ "$status" -eq 1 ]]
  [[ ! -s "$FETCH_CALLS" ]]
  printf '%s\n' "$output" | grep -qF \
    "AI_WORKFLOWS_FETCH_ATTEMPTS must be an integer from 1 to 1000 (got: ${attempts_value})"
done

printf '%s\n' '--- invalid fetch delays are rejected before fetch ---'
for delay_value in -1 2.5 301 inf banana 9223372036854775808; do
  : > "$FETCH_CALLS"
  : > "$SLEEP_CALLS"
  set +e
  output="$(
    FETCH_RESULT_MODE=fail-all \
    AI_WORKFLOWS_DIR="$REPO" \
    XDG_STATE_HOME="$STATE_HOME" \
    AI_WORKFLOWS_FETCH_ATTEMPTS=3 \
    AI_WORKFLOWS_FETCH_DELAY_SECONDS="$delay_value" \
    PATH="${TEST_BIN}:/usr/local/bin:/usr/bin:/bin" \
      "${REPO_ROOT}/hack/update-check.sh" 2>&1
  )"
  status=$?
  set -e

  printf '%s delay_value=%s status=%s\n' "$output" "$delay_value" "$status"
  [[ "$status" -eq 1 ]]
  [[ ! -s "$FETCH_CALLS" ]]
  [[ ! -s "$SLEEP_CALLS" ]]
  printf '%s\n' "$output" | grep -qF \
    "AI_WORKFLOWS_FETCH_DELAY_SECONDS must be an integer from 0 to 300 (got: ${delay_value})"
done
