#!/usr/bin/env bash
# test-editorial-scan.sh — Structural and sanity tests for the editorial
# consistency scan recipe and its integration points.
#
# These are lightweight, rerunnable manual checks. They verify:
#   1. The recipe file exists and has valid frontmatter
#   2. Integration points reference the recipe with correct relative paths
#   3. Fixture files exist and are well-formed
#   4. Skip/read-only invariants hold (no artifact writes from recipe)
#
# Usage:  bash .github/scripts/test-editorial-scan.sh
# Exit:   0 = all checks pass, 1 = failure

set -e

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
RECIPE="$REPO_ROOT/_shared/recipes/editorial-consistency-scan.md"
FIXTURES_DIR="$REPO_ROOT/.github/scripts/editorial-scan-fixtures"
PASS=0
FAIL=0

pass() { PASS=$((PASS + 1)); echo "  PASS: $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  FAIL: $1" >&2; }

echo "=== Editorial Consistency Scan — Structural Tests ==="

# --- Recipe file ---
echo
echo "-- Recipe file --"
if [ -f "$RECIPE" ]; then
  pass "recipe file exists"
else
  fail "recipe file missing at _shared/recipes/editorial-consistency-scan.md"
fi

# Check YAML frontmatter has name and version
if head -5 "$RECIPE" | grep -q "^name:"; then
  pass "recipe has name field"
else
  fail "recipe missing name field in frontmatter"
fi

if head -5 "$RECIPE" | grep -q "^version:"; then
  pass "recipe has version field"
else
  fail "recipe missing version field in frontmatter"
fi

# Verify recipe is report-only: must not contain actual artifact write
# commands (negations like "Do not write" are allowed)
if grep -iE '(git add|git commit|git push|provenance\.py)' "$RECIPE" \
   | grep -qivE '(do not|never|must not|no )'; then
  fail "recipe contains artifact/provenance/git write commands (must be report-only)"
else
  pass "recipe contains no artifact/provenance/git write commands"
fi

# Verify recipe explicitly states it does not gate or block
if grep -qi "does not gate" "$RECIPE" && grep -qi "Do not block" "$RECIPE"; then
  pass "recipe explicitly states no gating or blocking"
else
  fail "recipe missing explicit no-gate/no-block language"
fi

# --- Integration in prd/skills/respond.md ---
echo
echo "-- PRD respond.md integration --"
PRD_RESPOND="$REPO_ROOT/prd/skills/respond.md"
if grep -q "editorial-consistency-scan.md" "$PRD_RESPOND"; then
  pass "prd/skills/respond.md references the recipe"
else
  fail "prd/skills/respond.md does not reference the recipe"
fi

# Verify correct relative path
if grep -q '../../_shared/recipes/editorial-consistency-scan.md' "$PRD_RESPOND"; then
  pass "prd/skills/respond.md uses correct relative path"
else
  fail "prd/skills/respond.md uses wrong relative path"
fi

# Verify scan comes before provenance capture
SCAN_LINE=$(grep -n "editorial-consistency-scan" "$PRD_RESPOND" | head -1 | cut -d: -f1)
PROV_LINE=$(grep -n "capture-provenance-event" "$PRD_RESPOND" | head -1 | cut -d: -f1)
if [ -n "$SCAN_LINE" ] && [ -n "$PROV_LINE" ] && [ "$SCAN_LINE" -lt "$PROV_LINE" ]; then
  pass "scan precedes provenance capture in prd respond"
else
  fail "scan does not precede provenance capture in prd respond"
fi

# --- Integration in design/skills/respond.md ---
echo
echo "-- Design respond.md integration --"
DESIGN_RESPOND="$REPO_ROOT/design/skills/respond.md"
if grep -q "editorial-consistency-scan.md" "$DESIGN_RESPOND"; then
  pass "design/skills/respond.md references the recipe"
else
  fail "design/skills/respond.md does not reference the recipe"
fi

if grep -q '../../_shared/recipes/editorial-consistency-scan.md' "$DESIGN_RESPOND"; then
  pass "design/skills/respond.md uses correct relative path"
else
  fail "design/skills/respond.md uses wrong relative path"
fi

SCAN_LINE=$(grep -n "editorial-consistency-scan" "$DESIGN_RESPOND" | head -1 | cut -d: -f1)
PROV_LINE=$(grep -n "capture-provenance-event" "$DESIGN_RESPOND" | head -1 | cut -d: -f1)
if [ -n "$SCAN_LINE" ] && [ -n "$PROV_LINE" ] && [ "$SCAN_LINE" -lt "$PROV_LINE" ]; then
  pass "scan precedes provenance capture in design respond"
else
  fail "scan does not precede provenance capture in design respond"
fi

# --- Integration in prd/skills/revise.md ---
echo
echo "-- PRD revise.md integration --"
PRD_REVISE="$REPO_ROOT/prd/skills/revise.md"
if grep -q "editorial-consistency-scan.md" "$PRD_REVISE"; then
  pass "prd/skills/revise.md references the recipe"
else
  fail "prd/skills/revise.md does not reference the recipe"
fi

if grep -q '../../_shared/recipes/editorial-consistency-scan.md' "$PRD_REVISE"; then
  pass "prd/skills/revise.md uses correct relative path"
else
  fail "prd/skills/revise.md uses wrong relative path"
fi

# Verify scan comes before Step 5 (save)
SCAN_LINE=$(grep -n "editorial-consistency-scan" "$PRD_REVISE" | head -1 | cut -d: -f1)
SAVE_LINE=$(grep -n "### Step 5:" "$PRD_REVISE" | head -1 | cut -d: -f1)
if [ -n "$SCAN_LINE" ] && [ -n "$SAVE_LINE" ] && [ "$SCAN_LINE" -lt "$SAVE_LINE" ]; then
  pass "scan precedes Step 5 save in prd revise"
else
  fail "scan does not precede Step 5 save in prd revise"
fi

# --- Integration in design/skills/revise.md ---
echo
echo "-- Design revise.md integration --"
DESIGN_REVISE="$REPO_ROOT/design/skills/revise.md"
if grep -q "editorial-consistency-scan.md" "$DESIGN_REVISE"; then
  pass "design/skills/revise.md references the recipe"
else
  fail "design/skills/revise.md does not reference the recipe"
fi

if grep -q '../../_shared/recipes/editorial-consistency-scan.md' "$DESIGN_REVISE"; then
  pass "design/skills/revise.md uses correct relative path"
else
  fail "design/skills/revise.md uses wrong relative path"
fi

SCAN_LINE=$(grep -n "editorial-consistency-scan" "$DESIGN_REVISE" | head -1 | cut -d: -f1)
SAVE_LINE=$(grep -n "### Step 5:" "$DESIGN_REVISE" | head -1 | cut -d: -f1)
if [ -n "$SCAN_LINE" ] && [ -n "$SAVE_LINE" ] && [ "$SCAN_LINE" -lt "$SAVE_LINE" ]; then
  pass "scan precedes Step 5 save in design revise"
else
  fail "scan does not precede Step 5 save in design revise"
fi

# --- Skip/read-only invariants ---
echo
echo "-- Skip and read-only checks --"
# Verify recipe mentions skip conditions
if grep -q "Skip this recipe entirely" "$RECIPE"; then
  pass "recipe documents skip conditions"
else
  fail "recipe does not document skip conditions"
fi

# Verify integration points mention skip on no document-body changes
if grep -q "not clarification-only" "$PRD_RESPOND"; then
  pass "prd respond skip condition for clarification-only replies"
else
  fail "prd respond missing skip condition for clarification-only replies"
fi

if grep -q "clarification-only" "$DESIGN_RESPOND"; then
  pass "design respond skip condition for clarification-only replies"
else
  fail "design respond missing skip condition for clarification-only replies"
fi

if grep -q "testplan/task" "$DESIGN_RESPOND" || grep -q "breakdown-only" "$DESIGN_RESPOND"; then
  pass "design respond skip condition for testplan/breakdown-only"
else
  fail "design respond missing skip condition for testplan/breakdown-only"
fi

# --- Fixture files ---
echo
echo "-- Fixture files --"

# Scenario 1: PRD with drift and contradiction
FIXTURE_1="$FIXTURES_DIR/prd-drift-contradiction.md"
if [ -f "$FIXTURE_1" ]; then
  pass "prd-drift-contradiction.md fixture exists"
  # Check it has terminology drift (fleet manager vs fleet controller)
  if grep -q "fleet manager" "$FIXTURE_1" && grep -q "fleet controller" "$FIXTURE_1"; then
    pass "fixture contains terminology drift scenario"
  else
    fail "fixture missing terminology drift markers"
  fi
  # Check it has a contradiction (FR-2 requires cert, constraint allows token bypass)
  if grep -q "certificate" "$FIXTURE_1" && grep -q "one-time token" "$FIXTURE_1"; then
    pass "fixture contains contradiction scenario (cert required vs token bypass)"
  else
    fail "fixture missing contradiction scenario"
  fi
  # Check AC-2 returns 401 but FR-4 says 403
  if grep -q "HTTP 403" "$FIXTURE_1" && grep -q "HTTP 401" "$FIXTURE_1"; then
    pass "fixture contains protected contradiction (403 vs 401)"
  else
    fail "fixture missing protected contradiction (status code mismatch)"
  fi
else
  fail "prd-drift-contradiction.md fixture missing"
fi

# Scenario 2: Clean design with custom template
FIXTURE_2="$FIXTURES_DIR/design-clean-custom-template.md"
if [ -f "$FIXTURE_2" ]; then
  pass "design-clean-custom-template.md fixture exists"
  # Verify it uses non-standard headings (no "## 1. Overview" numbered pattern)
  if ! grep -q "## 1\." "$FIXTURE_2"; then
    pass "fixture uses custom (non-numbered) template headings"
  else
    fail "fixture uses standard numbered headings (should be custom)"
  fi
else
  fail "design-clean-custom-template.md fixture missing"
fi

# Scenario 3: Design with multi-round drift
FIXTURE_3="$FIXTURES_DIR/design-multi-round-drift.md"
if [ -f "$FIXTURE_3" ]; then
  pass "design-multi-round-drift.md fixture exists"
  # Check it has terminology drift (monitoring agent vs monitoring daemon)
  if grep -q "monitoring agent" "$FIXTURE_3" && grep -q "monitoring daemon" "$FIXTURE_3"; then
    pass "fixture contains monitoring agent/daemon drift"
  else
    fail "fixture missing monitoring agent/daemon terminology drift"
  fi
  # Check it has cross-reference integrity scenario (retention 90 days vs 30 days)
  if grep -q "90 days" "$FIXTURE_3" && grep -q "30 days" "$FIXTURE_3"; then
    pass "fixture contains retention period inconsistency scenario"
  else
    fail "fixture missing retention period inconsistency"
  fi
else
  fail "design-multi-round-drift.md fixture missing"
fi

# --- Version bumps ---
echo
echo "-- Version bumps --"
PRD_VERSION=$(grep "^version:" "$REPO_ROOT/prd/SKILL.md" | head -1 | awk '{print $2}')
DESIGN_VERSION=$(grep "^version:" "$REPO_ROOT/design/SKILL.md" | head -1 | awk '{print $2}')
RECIPE_VERSION=$(grep "^version:" "$RECIPE" | head -1 | awk '{print $2}')

if [ "$RECIPE_VERSION" = "0.1.0" ]; then
  pass "recipe version is 0.1.0 (initial)"
else
  fail "recipe version expected 0.1.0, got $RECIPE_VERSION"
fi

echo "  INFO: prd SKILL.md version: $PRD_VERSION"
echo "  INFO: design SKILL.md version: $DESIGN_VERSION"

# --- AGENTS.md references ---
echo
echo "-- AGENTS.md references --"
if grep -q "editorial-consistency-scan" "$REPO_ROOT/AGENTS.md"; then
  pass "AGENTS.md lists the recipe"
else
  fail "AGENTS.md does not list the recipe"
fi

# --- Summary ---
echo
echo "=== Results: $PASS passed, $FAIL failed ==="
if [ "$FAIL" -gt 0 ]; then
  exit 1
fi
