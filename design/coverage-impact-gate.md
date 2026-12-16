# Coverage Impact Gate and Respond Handoff

This file holds the single semantic coverage gate for design-body changes
and the durable handoff contract between `/respond` (producer) and
`/revise` (consumer). `respond.md` and `revise.md` reference it; it does
not replace their testplan, Interface Change (IC), story, or `[DOCS]` rule
bodies — it decides when those bodies must run and what must agree before
anything is saved or published.

The deterministic parts use `scripts/respond_handoff.py`, relative to
this file's directory. The calling skills resolve it from their own
loaded location (`../scripts/respond_handoff.py` from `skills/`) into
`HANDOFF_SCRIPT`.
The script never writes canonical artifacts, provenance, the docs repo,
Jira, or GitHub.

## Inputs

| Input | Description |
|-------|-------------|
| BASELINE | Read-only snapshot of the canonical bundle taken before any edit in this round: `03-design.md`, `04-testplan.md` (or recorded absent), and `06-stories/**` |
| CANDIDATE | The full final design candidate: every approved reviewer or requested edit plus the selected editorial-scan result |
| CONTEXT | `respond` or `revise` |
| TESTPLAN_BASELINE | Optional. The recovered published testplan, used as the `04-testplan.md` comparison when the local copy is missing (in `/respond` the snapshot already puts it in `BASELINE`) |

**Published testplan state.** Every caller uses one state, fixed at the
start of the round: `local` (the canonical file exists), `absent` (no
local file and never published), `recovered` (published, missing
locally, and the current published file was just read successfully —
comparison only), or `unavailable` (published, missing locally, and not
read). The bundle changes the published testplan only when this round
approved and applied a testplan change (copy) or an explicit deletion
(guarded removal). A `recovered` or `unavailable` testplan with no such
change stays remote-only: no copy, no removal, and no late stop.

## The Gate

Run the gate whenever the CANDIDATE design body differs from the BASELINE
design body, whatever produced the difference (reviewer edit, requested
revision, editorial wording edit, contradiction resolution, or removal
dependency) and whatever the template layout. The gate is not skipped
because there is no testplan feedback, because the Interface Changes
section is unchanged, or because every identifier still exists.

1. **Readability.** The result is `blocked` if the BASELINE design
   cannot be read, if a testplan or story file that exists cannot be
   read, or if the snapshot recorded the testplan as `unavailable`
   (publication metadata names a published testplan that is missing
   locally) while the round has a `semantic` change. (Testplan feedback
   with no design change never reaches the gate; `/respond` checks it
   in its "Testplan prerequisite".) Recovering a read-only authoritative copy with `snapshot
   --recovered-testplan` clears it. Never treat an unavailable testplan
   as deleted or as empty coverage. An unpublished, intentionally absent
   testplan is not a blocker, and a wording-only round leaves an
   unavailable published testplan untouched.
2. **Changed passages.** List every passage that differs between the
   BASELINE and CANDIDATE design bodies, by meaning-bearing unit
   (requirement, criterion, constraint, IC entry, behavior statement),
   regardless of the section it sits in.
3. **Classify each change** by what it does to intended behavior, not by
   whether tokens or IDs survive:
   - `wording` — same behavior, constraints, criteria, and requirement/IC
     coverage (terminology, phrasing, a fixed cross-reference).
   - `semantic` — changes a behavior, constraint, threshold, acceptance
     criterion, requirement mapping, or adds/removes/renames/re-scopes an
     IC.
   - `uncertain` — you cannot tell. Treat as unresolved; never as `wording`.
4. **Find dependents of each `semantic` change** in the BASELINE testplan
   and stories using the existing mapping rules: test cases (TCs) mapped
   by IC, cross-cutting TCs (`Interface Change: —`) mapped by requirement,
   any TC whose steps or expected results assert the changed behavior or
   criterion, qualification gate rows (`QG-NN`) that reference the
   changed requirement or IC or whose required evidence or acceptance
   criterion depends on the changed behavior, constraint, or threshold,
   stories by IC overlap or requirement fallback
   (`Interface Changes`, `Validated by`), and affected `[DOCS]` stories by
   the `decompose.md` criteria. A TC that still names the requirement or
   IC but asserts the old behavior is a stale dependent, not coverage.
5. **Result:**
   - `no-impact` — every change is `wording`, or every `semantic` change
     leaves every TC, qualification gate row, story `Interface Changes`
     and `Validated by` line,
     `[DOCS]` story, and requirement/IC coverage summary unchanged.
   - `reconcile` — every change is classified and at least one dependent
     edit is needed: a TC or qualification gate update, addition, or
     removal; a story
     `Interface Changes` or `Validated by` change; a `[DOCS]` update; or
     a coverage summary or Gaps change with no mapped dependent (for
     example, a new IC that no TC covers yet). When neither a testplan
     nor stories exist (and none is `unavailable`), the rendered set is
     empty: record "no testplan or stories to update" and continue.
   - `defer` — any `uncertain` change, a `blocked` read, or a dependent
     you cannot render exactly.

## Reconcile (same round)

For `reconcile`, render the exact dependent edits before any save by
running the existing rule bodies once against staging copies (in
`/respond`, the `proposed/` copies, adopted into `candidate/` once on
approval) — in `/respond`,
Step 4 "Applying testplan changes" items 1–4 (item 2 applies the story
`Interface Changes` rules of `revise.md` Step 4); in `/revise`, the Step 4
testplan, IC, story, and `[DOCS]` cascades. For affected qualification
gates, reconcile the rows in the staged testplan against the proposed
requirements and interfaces. Update references and any evidence or
acceptance criteria affected by the change. Keep the ID for a continuing
obligation, and remove a row only when its obligation is retired. Update
the Validation Index if the Qualification Gates section is added or
removed. Defer when the correct gate edit is unclear. Present the rendered
testplan and story edits next to the design edits that caused them and
ask for one approval of that bundle. Approval covers only the exact
rendered text shown. If the driver declines or edits any part, re-render
and re-present; if the driver declines the dependent edits, the result
becomes `defer`.

## Coherence Check

Before the commit boundary, confirm the staged design, testplan, and
stories agree:

- Every IC referenced by a TC or a story exists in the staged design;
  a removed IC has no remaining TC or story mapping unless explicitly
  reassigned.
- Every TC that asserts a changed behavior or criterion asserts the new
  one; Overview counts, Summary, Test Case Index, and Gaps are recomputed.
- Affected qualification gate rows reflect the staged requirements and
  interfaces, and the Validation Index links to the section when present.
- Each affected story's `Validated by` equals the recomputed TC set;
  `[DOCS]` stories keep their own fields and criteria.
- Shared dependents, unrelated cases, retired IDs, reserved TC
  high-water marks, `status: removed` markers, and the published
  testplan deletion intent are preserved.

A failed check makes the result `defer`.

## Defer: Exact-Edit Handoff

On `defer` in `/respond`, keep every approved edit instead of losing it:

1. Leave approved content in the staging `candidate/` copies. Put any
   rendered but unapproved dependent edits in a sibling `proposed/`
   directory as full files.
2. Run `python3 "$HANDOFF_SCRIPT" write --artifact-dir
   .artifacts/design/{issue-key} --staging {staging} --reason
   {declined|uncertain|blocked|incoherent}`, adding `--comment-id` for
   each comment in the deferred bundle and `--delete 04-testplan.md` only
   for an approved testplan deletion. The script records the BASELINE
   hashes and the exact before/after of every approved edit
   (`approved_edits`) and every proposal (`proposals`) in
   `.artifacts/design/{issue-key}/respond-handoff.json`. It refuses to
   overwrite a pending handoff without `--supersede` and fails if a
   canonical file changed after the snapshot.
3. For the deferred bundle, make no canonical design, testplan, story,
   or provenance write, no docs-repo copy, commit, or push, no
   `responses.jsonl` entry, and no success reply. Recommend `/revise`.
4. Remove the staging directory only after the handoff write succeeded.

## Consume: `/revise`

`/revise` loads the handoff from the destination file — never from a
prose summary or a staging directory:

1. `python3 "$HANDOFF_SCRIPT" check --artifact-dir
   .artifacts/design/{issue-key}`. Exit 2 means there is no handoff. Exit
   1 means it is unreadable: stop and report; do not delete it.
2. Show the approved edits and, separately, the proposals marked
   **unapproved**. Approved edits were already approved; carrying them
   forward needs no new consent, but the driver may decline them.
   Proposals and any further edit need fresh approval. To drop an
   approved edit, pass `--decline {id}` to `apply`; the receipt then
   records the staged result without it, and `close --reason consumed`
   checks that result.
3. Fresh (exit 0): `python3 "$HANDOFF_SCRIPT" apply --artifact-dir
   .artifacts/design/{issue-key} --out-dir {revise-staging}` with
   `--accept-proposal {id}` only for proposals the driver approved now.
   If the handoff lists a `recovered` testplan, pass the freshly
   recovered published copy with `--published-testplan {file}` to
   `check` and `apply`; a missing or changed published copy is stale.
   Stale (exit 3): show the stale files and the exact edits against the
   current text; only after the driver re-confirms each edit, re-run
   `apply` with `--reconfirmed-stale`. An edit whose exact text no
   longer matches fails; never re-derive it.
4. After the final validation of the selected staged result in `/revise`
   Step 4, and before the Step 5 save, run `python3 "$HANDOFF_SCRIPT"
   receipt --artifact-dir .artifacts/design/{issue-key} --staging
   {revise-staging}`. It records in the handoff, for this run, the exact
   staged result (including accepted proposals, declined edits, later
   approved revisions, `05-epics.md`, `07-coverage.md`, and an approved
   testplan deletion as an intended absence) and prints a `run_id`.
   After Step 5 saved the bundle (and pushed, if published), run `close
   --reason consumed --run-id {run_id}`; it fails, keeping the handoff,
   unless the canonical files match that receipt. A testplan deletion
   that `apply` reports under `deleted` is the only file removal it
   carries. Use `close --reason superseded` or
   `close --reason abandoned` only on the driver's explicit choice.
   A missing handoff file is never evidence of consumption or removal.
5. In `/respond`, a handoff the driver explicitly supersedes without
   writing a replacement is retired by `commit --supersedes-handoff
   {created_at}` only after the verified save (or, when published, by
   `publication ... clear`), and only while it is still that handoff.
