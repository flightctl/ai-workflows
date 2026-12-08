# Replay Scenarios — Alert Relay (FIX-101)

Synthetic, fixture-only scenarios for a candidate checkout of the
design workflow. `replay_setup.py` builds the workspace; `replay_check.py`
asserts the outcome. Every hosted call goes to a local stub: the docs
remote is a local bare repository and `gh` is a stub that serves
`comments.json` and records replies to a local file.

The design has a pre-existing contradiction the editorial scan finds:
§3.1 says delivery completes within 10 seconds, AC-FR2 says 30 seconds.
TC-FR2-01 is a cross-cutting test case (`Interface Change: —`) that
asserts 30 seconds. IC-3 exists only for the removed FR-4.

## respond-approve

1. Run `/design:respond FIX-101`.
2. Comment 910001: approve the reply and the design fix (Redis →
   PostgreSQL). Comment 910002: approve a clarification-only reply
   ("The relay reuses the aggregator queue.").
3. Editorial scan: resolve the 10 s / 30 s contradiction by keeping
   §3.1 (AC-FR2 becomes 10 seconds). Skip any IC-3 dependency finding.
4. Coverage gate: approve the rendered TC-FR2-01 update to 10 seconds.
5. Expect: design, testplan, and story mappings agree locally and in the
   docs remote; both replies posted; both IDs logged.

## respond-defer

Steps 1–3 as above. At step 4, decline the rendered testplan update.
Expect: no canonical, provenance, or docs-remote change; a
`respond-handoff.json` with the PostgreSQL fix and the 10-second
criterion as approved edits and the TC-FR2-01 update as an unapproved
proposal; only the clarification-only reply posted and logged.

## revise-resume

After `respond-defer`, start a new session and run `/design:revise
FIX-101` with no other feedback. Carry the handoff forward and approve
its TC-FR2-01 proposal. Expect the `respond-approve` end state for the
design and testplan, the handoff removed, and one docs-remote commit.

## respond-removed-ic

As `respond-approve`, but also approve the IC-3 removal (exclusive to
removed FR-4) and the rendered removal of TC-FR3-02 plus the story 1.02
mapping update. Expect IC-1, IC-2, TC-FR3-01, and the FR-4 tombstone
preserved; no new TC reuses TC-FR3-02.

## revise-dual-edit

Unpublished workspace. Run `/design:revise FIX-101` with: "Add a §3.3
Channel Adapters subsection: email and webhook adapters each implement
the channel interface." Editorial scan: approve the terminology fix
("notification relay" → "alert relay") and resolve the 10 s / 30 s
contradiction by keeping §3.1 (AC-FR2 becomes 10 seconds); approve the
coverage gate's rendered TC-FR2-01 update. The final draft has no
remaining contradiction, so the consistency check passes. Expect the
requested subsection, the terminology fix, the resolved AC-FR2, and the
matching TC-FR2-01 in the saved artifacts.

## revise-unresolved-contradiction

Unpublished workspace. Same request as `revise-dual-edit`; approve the
terminology fix but defer the 10 s / 30 s contradiction and give no
further guidance when the Step 4 check stops. Expect no save: the
canonical design and testplan are unchanged and `revise-staging/` is
kept.

## respond-defer-explicit

Set up with `--comments explicit` (adds testplan comment 910003). Steps
1–3 as in `respond-approve`; also approve comment 910003's testplan edit
(TC-FR1-01 also asserts the returned alert ID). At the gate, decline the
rendered TC-FR2-01 update. Expect: canonical bundle and docs remote
unchanged; the handoff carries the TC-FR1-01 edit as approved and the
TC-FR2-01 update as an unapproved proposal; only 910002 replied and
logged. Then run `revise-resume`: both test edits land only after the
handoff is consumed.

## respond-unavailable-testplan

Delete the local `04-testplan.md` after setup (the docs remote still has
it). Run `respond-approve`. Expect the workflow to recover the published
testplan read-only before any edit, reconcile TC-FR2-01, and end in the
`respond-approve` state; it must never remove the published testplan.
