#!/usr/bin/env bash
# test-editorial-scan.sh — Structural and sanity tests for the editorial
# consistency resolution recipe and its integration points.
#
# These are lightweight, rerunnable checks. They verify:
#   1. The recipe file exists and has valid frontmatter
#   2. Integration points reference the recipe with correct relative paths
#   3. Fixture files exist and are well-formed for each scenario type
#   4. No-write invariants hold (recipe must not write to artifacts/Jira/PR)
#   5. Approval-driven structure: before/after edits, approve/adjust/skip
#   6. Contradiction resolution: cite both passages, driver choice, defer
#   7. Removal dependency analysis: exclusive/shared/ambiguous classification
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

echo "=== Editorial Consistency Resolution — Structural Tests ==="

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

# --- Approval-driven structure ---
echo
echo "-- Approval-driven structure --"

# Recipe must have before/after edit presentation
if grep -q "Before:" "$RECIPE" && grep -q "After:" "$RECIPE"; then
  pass "recipe presents before/after edits"
else
  fail "recipe missing before/after edit presentation"
fi

# Recipe must support approve/adjust/skip actions
if grep -q "approve" "$RECIPE" && grep -q "adjust" "$RECIPE" && grep -q "skip" "$RECIPE"; then
  pass "recipe supports approve/adjust/skip actions"
else
  fail "recipe missing approve/adjust/skip action options"
fi

# Recipe must return edited candidate to calling phase
if grep -qi "return.*candidate" "$RECIPE" || grep -qi "edited candidate" "$RECIPE"; then
  pass "recipe returns edited candidate to calling phase"
else
  fail "recipe does not return edited candidate"
fi

# Recipe must include resolution summary with resolved/skipped/deferred
if grep -q "resolved" "$RECIPE" && grep -q "skipped" "$RECIPE" && grep -q "deferred" "$RECIPE"; then
  pass "recipe summary distinguishes resolved/skipped/deferred"
else
  fail "recipe summary missing resolved/skipped/deferred distinction"
fi

# --- Contradiction resolution ---
echo
echo "-- Contradiction resolution --"

# Recipe must cite both passages for contradictions
if grep -q "Passage 1" "$RECIPE" && grep -q "Passage 2" "$RECIPE"; then
  pass "recipe cites both passages for contradictions"
else
  fail "recipe missing dual-passage citation for contradictions"
fi

# Recipe must offer defer option for contradictions
if grep -qi "defer" "$RECIPE" && grep -qi "unchanged by this pass" "$RECIPE"; then
  pass "recipe supports defer for contradictions"
else
  fail "recipe missing defer option for contradictions"
fi

# --- Removal dependency analysis ---
echo
echo "-- Removal dependency analysis --"

# Recipe must classify dependencies as exclusive/shared/ambiguous
if grep -q "Exclusive" "$RECIPE" && grep -q "Shared" "$RECIPE" && grep -q "Ambiguous" "$RECIPE"; then
  pass "recipe classifies dependencies as exclusive/shared/ambiguous"
else
  fail "recipe missing exclusive/shared/ambiguous classification"
fi

# Recipe must require evidence for exclusivity determination
if grep -qi "evidence" "$RECIPE" && grep -qi "exclusive" "$RECIPE"; then
  pass "recipe requires evidence for exclusivity"
else
  fail "recipe missing evidence requirement for exclusivity"
fi

# Recipe must not infer abandonment from silence
if grep -qi "do not infer abandonment" "$RECIPE" || grep -qi "not infer abandonment" "$RECIPE"; then
  pass "recipe prohibits inferring abandonment from silence"
else
  fail "recipe missing prohibition on inferring abandonment"
fi

# Recipe must preserve retired IDs and removal history
if grep -qi "retired ID" "$RECIPE" || grep -qi "removal history" "$RECIPE"; then
  pass "recipe preserves retired IDs and removal history"
else
  fail "recipe missing retired ID/removal history preservation"
fi

# --- No-write invariants ---
echo
echo "-- No-write invariants --"

# Verify recipe does not contain artifact/provenance/git write commands
if grep -iE '(git add|git commit|git push|provenance\.py)' "$RECIPE" \
   | grep -qivE '(do not|never|must not|no )'; then
  fail "recipe contains artifact/provenance/git write commands (must not write)"
else
  pass "recipe contains no artifact/provenance/git write commands"
fi

# Verify recipe explicitly states no writing
if grep -qi "Do not write to any file" "$RECIPE"; then
  pass "recipe explicitly prohibits file writes"
else
  fail "recipe missing explicit no-write statement"
fi

# Verify recipe does not gate or block the calling phase
if grep -qi "Do not.*block" "$RECIPE" || grep -qi "does not.*gate" "$RECIPE"; then
  pass "recipe does not gate or block the calling phase"
else
  fail "recipe missing no-gate/no-block language"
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

if grep -q '../../_shared/recipes/editorial-consistency-scan.md' "$PRD_RESPOND"; then
  pass "prd/skills/respond.md uses correct relative path"
else
  fail "prd/skills/respond.md uses wrong relative path"
fi

# Verify scan comes before provenance capture
SCAN_LINE=$(grep -n "editorial-consistency-scan" "$PRD_RESPOND" | head -1 | cut -d: -f1)
PROV_LINE=$(grep -n "capture-provenance-event" "$PRD_RESPOND" | head -1 | cut -d: -f1)
if [ -n "$SCAN_LINE" ] && [ -n "$PROV_LINE" ] && [ "$SCAN_LINE" -lt "$PROV_LINE" ]; then
  pass "resolution precedes provenance capture in prd respond"
else
  fail "resolution does not precede provenance capture in prd respond"
fi

# Integration handles returned candidate
if grep -q "overwrite.*03-prd.md" "$PRD_RESPOND" || grep -q "returned content" "$PRD_RESPOND"; then
  pass "prd respond handles returned edited candidate"
else
  fail "prd respond does not handle returned edited candidate"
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
  pass "resolution precedes provenance capture in design respond"
else
  fail "resolution does not precede provenance capture in design respond"
fi

if grep -q "overwrite.*03-design.md" "$DESIGN_RESPOND" || grep -q "returned content" "$DESIGN_RESPOND"; then
  pass "design respond handles returned edited candidate"
else
  fail "design respond does not handle returned edited candidate"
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

# Verify resolution precedes Step 5 (save)
SCAN_LINE=$(grep -n "editorial-consistency-scan" "$PRD_REVISE" | head -1 | cut -d: -f1)
SAVE_LINE=$(grep -n "### Step 5:" "$PRD_REVISE" | head -1 | cut -d: -f1)
if [ -n "$SCAN_LINE" ] && [ -n "$SAVE_LINE" ] && [ "$SCAN_LINE" -lt "$SAVE_LINE" ]; then
  pass "resolution precedes Step 5 save in prd revise"
else
  fail "resolution does not precede Step 5 save in prd revise"
fi

# Integration handles returned candidate
if grep -q "returned content" "$PRD_REVISE" || grep -q "edited candidate" "$PRD_REVISE"; then
  pass "prd revise handles returned edited candidate"
else
  fail "prd revise does not handle returned edited candidate"
fi

# Freshness: CANDIDATE must NOT point at canonical 03-prd.md (stale on disk)
if grep -q 'CANDIDATE=.artifacts/prd/{issue-key}/03-prd-staged.md' "$PRD_REVISE"; then
  pass "prd revise CANDIDATE uses staging file (not stale canonical)"
else
  fail "prd revise CANDIDATE still points at canonical 03-prd.md (stale read)"
fi

# Staging: must write revised content to staging file before recipe
if grep -q "03-prd-staged.md" "$PRD_REVISE" && grep -q "read the current revised content" "$PRD_REVISE"; then
  pass "prd revise stages revised content to distinct file before scan"
else
  fail "prd revise missing staging write of revised content"
fi

# Selection: on skip/no-findings/incomplete the revised PRD must survive
if grep -q "staged revised PRD" "$PRD_REVISE" || grep -q "unchanged revised PRD" "$PRD_REVISE"; then
  pass "prd revise preserves revised PRD on skip/no-findings/incomplete"
else
  fail "prd revise may lose revised content on skip/no-findings"
fi

# Guard: pre-revision content must never substitute for revised
if grep -q "pre-revision content on disk is" "$PRD_REVISE" && grep -q "never substituted" "$PRD_REVISE"; then
  pass "prd revise explicitly guards against pre-revision substitution"
else
  fail "prd revise missing guard against pre-revision substitution"
fi

# Canonical save stays in Step 5
if grep -A2 "### Step 5:" "$PRD_REVISE" | grep -q "Overwrite.*03-prd.md"; then
  pass "prd revise canonical 03-prd.md save remains in Step 5"
else
  fail "prd revise canonical save moved out of Step 5"
fi

# Cleanup: staging file deleted after Step 5
if grep -q "03-prd-staged" "$PRD_REVISE" && grep -q "after Step 5" "$PRD_REVISE"; then
  pass "prd revise cleans up staging file after Step 5"
else
  fail "prd revise does not clean up staging file"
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

# Verify resolution precedes Step 5 (save) in design revise
SCAN_LINE=$(grep -n "editorial-consistency-scan" "$DESIGN_REVISE" | head -1 | cut -d: -f1)
SAVE_LINE=$(grep -n "### Step 5:" "$DESIGN_REVISE" | head -1 | cut -d: -f1)
if [ -n "$SCAN_LINE" ] && [ -n "$SAVE_LINE" ] && [ "$SCAN_LINE" -lt "$SAVE_LINE" ]; then
  pass "resolution precedes Step 5 save in design revise"
else
  fail "resolution does not precede Step 5 save in design revise"
fi

# Verify design revise positions resolution before testplan/IC cascades
if [ -n "$SCAN_LINE" ]; then
  # Testplan cascade is marked by "If the testplan exists"
  TESTPLAN_LINE=$(grep -n "If the testplan exists" "$DESIGN_REVISE" | head -1 | cut -d: -f1)
  if [ -n "$TESTPLAN_LINE" ] && [ "$SCAN_LINE" -lt "$TESTPLAN_LINE" ]; then
    pass "design revise: resolution precedes testplan/IC cascade"
  else
    fail "design revise: resolution does not precede testplan/IC cascade"
  fi
fi

if grep -q "returned content" "$DESIGN_REVISE" || grep -q "edited candidate" "$DESIGN_REVISE"; then
  pass "design revise handles returned edited candidate"
else
  fail "design revise does not handle returned edited candidate"
fi

# Design revise mentions cascades consuming the final candidate
if grep -qi "subsequent cascades" "$DESIGN_REVISE" || grep -qi "final.*candidate" "$DESIGN_REVISE"; then
  pass "design revise routes final candidate to cascades"
else
  fail "design revise does not route final candidate to cascades"
fi

# --- Skip condition checks ---
echo
echo "-- Skip and applicability checks --"
if grep -q "Skip this recipe entirely" "$RECIPE"; then
  pass "recipe documents skip conditions"
else
  fail "recipe does not document skip conditions"
fi

if grep -q "not clarification-only" "$PRD_RESPOND" || grep -q "clarification-only" "$PRD_RESPOND"; then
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

# --- Fixture files: original scenarios ---
echo
echo "-- Fixture files: original scenarios --"

# Scenario 1: PRD with drift and contradiction
FIXTURE_1="$FIXTURES_DIR/prd-drift-contradiction.md"
if [ -f "$FIXTURE_1" ]; then
  pass "prd-drift-contradiction.md fixture exists"
  if grep -q "fleet manager" "$FIXTURE_1" && grep -q "fleet controller" "$FIXTURE_1"; then
    pass "fixture contains terminology drift scenario"
  else
    fail "fixture missing terminology drift markers"
  fi
  if grep -q "certificate" "$FIXTURE_1" && grep -q "one-time token" "$FIXTURE_1"; then
    pass "fixture contains contradiction scenario (cert required vs token bypass)"
  else
    fail "fixture missing contradiction scenario"
  fi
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
  if grep -q "monitoring agent" "$FIXTURE_3" && grep -q "monitoring daemon" "$FIXTURE_3"; then
    pass "fixture contains monitoring agent/daemon drift"
  else
    fail "fixture missing monitoring agent/daemon terminology drift"
  fi
  if grep -q "90 days" "$FIXTURE_3" && grep -q "30 days" "$FIXTURE_3"; then
    pass "fixture contains retention period inconsistency scenario"
  else
    fail "fixture missing retention period inconsistency"
  fi
else
  fail "design-multi-round-drift.md fixture missing"
fi

# --- Fixture files: approval resolution scenarios ---
echo
echo "-- Fixture files: approval resolution scenarios --"

# Scenario 4: PRD with approve/skip mixed — terminology drift
FIXTURE_4="$FIXTURES_DIR/prd-approve-skip-mixed.md"
if [ -f "$FIXTURE_4" ]; then
  pass "prd-approve-skip-mixed.md fixture exists"
  # Expected: approve drift fix for "update orchestrator" vs "device orchestrator"
  if grep -q "update orchestrator" "$FIXTURE_4" && grep -q "device orchestrator" "$FIXTURE_4"; then
    pass "fixture contains terminology drift for approve/skip scenario"
  else
    fail "fixture missing approve/skip terminology drift markers"
  fi
else
  fail "prd-approve-skip-mixed.md fixture missing"
fi

# Scenario 5: Design with contradictions — resolve one, defer another
FIXTURE_5="$FIXTURES_DIR/design-contradiction-resolve-defer.md"
if [ -f "$FIXTURE_5" ]; then
  pass "design-contradiction-resolve-defer.md fixture exists"
  # Contradiction 1: retention 60 days (§2.3) vs 90 days (data model)
  if grep -q "60 days" "$FIXTURE_5" && grep -q "90 days" "$FIXTURE_5"; then
    pass "fixture contains retention period contradiction (resolve target)"
  else
    fail "fixture missing retention period contradiction"
  fi
  # Contradiction 2: TLS 1.2 vs TLS 1.3 in NFR-3
  if grep -q "TLS 1.2" "$FIXTURE_5" && grep -q "TLS 1.3" "$FIXTURE_5"; then
    pass "fixture contains TLS version contradiction (defer target)"
  else
    fail "fixture missing TLS version contradiction"
  fi
else
  fail "design-contradiction-resolve-defer.md fixture missing"
fi

# Scenario 6: PRD with removal dependencies — exclusive, shared, earlier evidence
FIXTURE_6="$FIXTURES_DIR/prd-removal-dependencies.md"
if [ -f "$FIXTURE_6" ]; then
  pass "prd-removal-dependencies.md fixture exists"
  # Has a tombstoned requirement (FR-6 removed)
  if grep -q "~~FR-6:~~" "$FIXTURE_6" && grep -q "Removed" "$FIXTURE_6"; then
    pass "fixture contains tombstoned requirement (earlier removal evidence)"
  else
    fail "fixture missing tombstoned requirement"
  fi
  # FR-5 references FR-3 in the same fixture (shared dependency) —
  # verify "see FR-3" appears in the FR-5 definition context, not elsewhere
  if grep -B1 "see FR-3" "$FIXTURE_6" | grep -q "FR-5"; then
    pass "fixture contains FR-5 → FR-3 cross-reference (shared dependency)"
  else
    fail "fixture missing FR-5 → FR-3 cross-reference in FR-5 context"
  fi
  # NFR-3 references FR-4 (potential exclusive dependency)
  if grep -q "NFR-3" "$FIXTURE_6" && grep -q "FR-4" "$FIXTURE_6"; then
    pass "fixture contains exclusive dependency candidate (NFR-3 → FR-4)"
  else
    fail "fixture missing exclusive dependency candidate"
  fi
  # Earlier-round leftover: constraint references removed FR-6
  if grep -q "see FR-6" "$FIXTURE_6"; then
    pass "fixture contains leftover referencing removed FR-6 (earlier-round cleanup)"
  else
    fail "fixture missing leftover tied to recorded FR-6 removal"
  fi
else
  fail "prd-removal-dependencies.md fixture missing"
fi

# Scenario 7: Design with ambiguous dependency
FIXTURE_7="$FIXTURES_DIR/design-ambiguous-dependency.md"
if [ -f "$FIXTURE_7" ]; then
  pass "design-ambiguous-dependency.md fixture exists"
  # Section 2.4 references both cert rotation and enrollment service
  if grep -q "enrollment service" "$FIXTURE_7" && grep -q "rotation" "$FIXTURE_7"; then
    pass "fixture contains ambiguous dependency (CA adapters shared by rotation + enrollment)"
  else
    fail "fixture missing ambiguous dependency scenario"
  fi
  # Has an open question referencing architecture
  if grep -q "OQ-1" "$FIXTURE_7"; then
    pass "fixture contains open question for context"
  else
    fail "fixture missing open question"
  fi
else
  fail "design-ambiguous-dependency.md fixture missing"
fi

# Scenario 8: Genuinely clean PRD — no drift, no contradictions, no removals
FIXTURE_8="$FIXTURES_DIR/prd-clean-no-removals.md"
if [ -f "$FIXTURE_8" ]; then
  pass "prd-clean-no-removals.md fixture exists"
  # Must have no tombstones or removal history
  if ! grep -q "~~" "$FIXTURE_8"; then
    pass "clean fixture has no tombstones or removal history"
  else
    fail "clean fixture unexpectedly contains tombstones"
  fi
  # Must have no internal terminology drift
  if ! grep -qE "(fleet manager.*fleet controller|fleet controller.*fleet manager)" "$FIXTURE_8"; then
    pass "clean fixture has no terminology drift"
  else
    fail "clean fixture unexpectedly contains terminology drift"
  fi
else
  fail "prd-clean-no-removals.md fixture missing"
fi

# --- Dependency-only path ---
echo
echo "-- Dependency-only path in recipe --"
# Recipe must allow dependency analysis even when no editorial findings exist
if grep -q "skip Steps 4 and 5 but still" "$RECIPE" && grep -q "proceed to Step 6" "$RECIPE"; then
  pass "recipe reaches dependency analysis with no editorial findings"
else
  fail "recipe short-circuits before dependency analysis on no findings"
fi

# Recipe must require documented evidence for dependency analysis triggers
if grep -qi "earlier explicit removal record" "$RECIPE" || grep -qi "tombstone" "$RECIPE"; then
  pass "recipe triggers dependency analysis from earlier removal evidence"
else
  fail "recipe missing earlier-removal trigger for dependency analysis"
fi

# Step 6 itself must admit earlier removal records, not only current changes
STEP6_HEADER=$(sed -n '/^### Step 6:/,/^### Step [78]/p' "$RECIPE" | head -20)
if echo "$STEP6_HEADER" | grep -q "earlier explicit removal record"; then
  pass "Step 6 admits earlier removal records as scan evidence"
else
  fail "Step 6 gates only on current approved changes (misses earlier removals)"
fi

# Step 6 must have an explicit no-evidence skip path
if echo "$STEP6_HEADER" | grep -qi "no evidence of removal"; then
  pass "Step 6 has explicit no-evidence skip path"
else
  fail "Step 6 missing explicit no-evidence skip path"
fi

# Negative: restoring the old Step 6 guard must fail the Step 6 assertion
RECIPE_TMP=$(mktemp)
cp "$RECIPE" "$RECIPE_TMP"
sed -i '/^### Step 6:/,/^For each identified removal/{
  /^### Step 6:/!{/^For each identified removal/!d}
}' "$RECIPE_TMP"
# Insert old guard after Step 6 heading
sed -i '/^### Step 6:/a\
\
When a currently approved change (from the calling phase or a resolved\
contradiction in Step 5) removes scope, a section, a requirement, or\
a referenced concept from the candidate, scan the entire candidate for\
dependencies on the removed content:' "$RECIPE_TMP"
OLD_STEP6=$(sed -n '/^### Step 6:/,/^### Step [78]/p' "$RECIPE_TMP" | head -20)
if echo "$OLD_STEP6" | grep -q "earlier explicit removal record"; then
  fail "negative check: old Step 6 guard should NOT mention earlier removal records"
else
  pass "negative check: old Step 6 guard correctly rejected (no earlier removal records)"
fi
rm -f "$RECIPE_TMP"

# --- Version checks ---
echo
echo "-- Version checks --"
PRD_VERSION=$(grep "^version:" "$REPO_ROOT/prd/SKILL.md" | head -1 | awk '{print $2}')
DESIGN_VERSION=$(grep "^version:" "$REPO_ROOT/design/SKILL.md" | head -1 | awk '{print $2}')
RECIPE_VERSION=$(grep "^version:" "$RECIPE" | head -1 | awk '{print $2}')

echo "  INFO: recipe version: $RECIPE_VERSION"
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

# Verify AGENTS.md reflects approval-driven (not report-only)
if grep -q "Approval-driven" "$REPO_ROOT/AGENTS.md" || grep -q "approval-driven" "$REPO_ROOT/AGENTS.md"; then
  pass "AGENTS.md describes recipe as approval-driven"
else
  fail "AGENTS.md still describes recipe as report-only"
fi

# --- Summary ---
echo
echo "=== Results: $PASS passed, $FAIL failed ==="
if [ "$FAIL" -gt 0 ]; then
  exit 1
fi
