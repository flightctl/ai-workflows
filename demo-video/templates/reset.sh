#!/usr/bin/env bash
# Put the environment back to the demo's starting state. Runs before every recording.
# Check the result of every deletion: a reset that quietly keeps old state makes
# a later shot fail mid-recording.
set -euo pipefail
cd "$(dirname "$0")"

# Progress, on screen and in the log the user follows. Before each step:
#   say "[2/4] deleting the test orders"
# In a wait loop, every 15 s: say "[3/4] waiting for the shop to start, 30 s"
say() { mkdir -p out; echo "$*"; printf '%s  %-11s %s\n' "$(date +%T)" reset "$*" >> out/progress.log; }
trap 'code=$?; if ((code)); then say "FAILED after $SECONDS s: exit code $code"; else say "done in $SECONDS s"; fi' EXIT

say "[1/1] clearing old downloads"
rm -f downloads/*
echo "reset.sh is still the template: add this product's reset" >&2
exit 1
