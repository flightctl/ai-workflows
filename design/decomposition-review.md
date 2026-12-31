# Decomposition Review Protocol

Evaluation criteria, finding format, and assessment model used by the
decomposition review step in the `/decompose` phase. This protocol is
runtime-agnostic: it defines what to evaluate and how to report findings,
whether the reviewer is a subagent or the decomposer performing inline
self-review.

The reviewer receives the PRD and the decomposition artifacts (epics,
stories, coverage matrix) and the testplan (for cross-reference
checking), but intentionally does **not** receive the design document.
This is the independence property: the reviewer evaluates what the
artifacts actually say, not what the decomposer intended. The testplan
is included for implementation traceability verification — confirming
that stories reference valid test cases and interface changes — not for
testplan content review (content quality was verified during `/draft`).
If a story's acceptance criteria are unclear without cross-referencing
the design document, that is a real finding — the implementor needs
self-contained acceptance criteria. Stories are
designed to be read alongside the design document during implementation
(Implementation Guidance sections may reference design sections by
number), so design-section references in Implementation Guidance are
expected and should not be flagged as a clarity problem.

## Core Principles

- **Challenge the decomposition structure, not just the content.** Don't
  just verify that each story describes work — question whether the epic
  boundaries are right, whether stories are right-sized, and whether the
  dependency order would actually produce a working feature. A review
  that only checks formatting is a linter with extra steps.
- **Evaluate against the PRD, not against assumed design intent.** The
  reviewer intentionally does not receive the design document. Evaluate
  whether the decomposition fully addresses the PRD's requirements. If a
  requirement appears missing, verify against the PRD before flagging —
  the design may have legitimately restructured how a requirement is
  addressed.
- **Findings must be actionable.** Every finding must cite a specific
  artifact file and section, and include a concrete suggestion the
  decomposer can evaluate and apply. Vague observations ("consider
  adding more detail") are not findings.
- **Severity must be honest.** CRITICAL and HIGH indicate problems that
  would cause incorrect implementation or significant rework. MEDIUM and
  LOW are suggestions that improve clarity or structure but are not
  blocking. Inflating severity erodes trust; deflating it hides real
  problems.
- **Assess on value, not severity.** A LOW finding that genuinely
  improves story clarity is worth implementing. A MEDIUM finding that is
  a structural preference without real impact is not. Severity indicates
  potential damage; value determines whether the finding is worth acting
  on.
- **Do not flag design-document cross-references in Implementation
  Guidance.** Stories are designed to be read alongside the design
  document during implementation. References like "See §4.3 of the
  design document" are intentional and expected. Flag instead: acceptance
  criteria that require the design document to understand, or
  Implementation Guidance that lacks enough direction for an implementor
  to start work. Note: `[DOCS]` stories use `Documentation Scope`
  instead of `Implementation Guidance` — evaluate those sections on
  whether they describe what the reader needs to understand, not on
  implementation direction.

## Evaluation Criteria

Evaluate the decomposition against these categories, prioritized by
impact. Coverage and completeness checks (criteria 1–8) apply to
effectively active artifacts only. A story is effectively active
when it has no `status: removed` marker and its parent epic is also
active. An epic is effectively active when it has no `status:
removed` marker. Epic-level checks (criteria 2, 4) evaluate active
epics; story-level checks evaluate effectively active stories.
Retained removed files are available for identity and traceability
audit (criterion 9) but do not satisfy or violate active coverage
requirements.

1. **Requirement Coverage** — Does the coverage matrix (`07-coverage.md`)
   map every FR and NFR from the PRD to effectively active stories? A
   story is effectively active when it has no `status: removed` marker
   and its parent epic is also active; stories with `status: removed`
   and unmarked children of removed epics are retained for identity
   audit but do not satisfy coverage. Do story acceptance criteria
   collectively cover the PRD's acceptance criteria, not just the FR/NFR
   descriptions? Are there stories without PRD traceability — and if so,
   are they justified (e.g., infrastructure prerequisites)? Has any
   requirement been silently dropped, deferred to "v2", or reduced in
   scope?

2. **Epic Structure** — Evaluate active epics only (those with no
   `status: removed` marker). Is each active epic organized around
   user value, not technical layers? Does each active epic deliver
   complete functionality independently? Is the epic dependency order
   documented and logical? Could implementing the epics in the
   documented order actually work, or are there hidden dependencies?

   **Standalone testability proof (mandatory per epic).** For each
   active epic, answer:

   > "What can a user do with this epic alone, and exactly how would
   > they verify it?"

   Base the answer on the epic's `## Epic Value Contract` JSON fields
   (`user_outcome`, `user_facing_surface`, `standalone_validation`,
   `dependencies`). Each `standalone_validation` entry declares a
   `surface`; at least one must be user-facing (`api`, `cli`, `ui`,
   `e2e`, or `manual`). Validation may use the epic itself and the
   predecessor epics declared in its `dependencies` list. If the answer
   requires a later epic, or an undeclared epic's API, CLI, UI, or QE
   work — or no validation step declares a user-facing surface (only
   `unit`, `integration`, `database`, or `other`) — that is a HIGH
   structural finding. Another epic is later when it depends on this one,
   directly or through others. Epic numbers and `05-epics.md` rows do not
   decide it, so a dependency on a higher-numbered epic is fine.
   A schema/store/projection/foundation epic
   separated from the epic that supplies its user-facing surface is the
   canonical failure; flag it HIGH, not as a preference.
   Also ask whether each boundary would still exist if size were
   ignored. A boundary that exists only because another epic was
   considered too large is a HIGH finding.

   **Epic estimates are not review findings.** Epic T-shirt sizes are
   informational output metadata. Do not flag an estimate as too
   large, too small, suspiciously uniform, inconsistent with scope,
   or above the scale. Do not use an estimate to recommend splitting,
   rescoping, or withholding approval. If an epic's scope exceeds XL,
   the decompose skill records it as `T-Shirt Size: XL` with an
   informational note — this is expected, not a finding.

3. **Story Completeness** — Are acceptance criteria behavioral outcomes
   (what the system does, testable from outside), not implementation
   specifications? Does each story have a title prefix assigned (`[DEV]`,
   `[QE]`, `[UI]`, `[CI]`, `[DOCS]`)? Is the story implementation order
   within each epic documented? Are stories right-sized — not so small
   they add process overhead, not so large they resist meaningful review?
   For non-`[DOCS]` stories, does the Implementation Guidance give
   enough direction to start work?
   If a story has more than approximately 8 acceptance criteria, should
   it be split?

4. **Testing Commitment** — Does every `[DEV]` story include both
   functionality AND testing (or, for a justified behavior-preserving
   prerequisite, preserved-behavior tests)? Do `[QE]` stories define concrete e2e test
   scenarios that validate user-facing behavior, not duplicate
   unit/integration tests from `[DEV]` stories? Does each active epic
   with e2e-testable surface include at least one `[QE]` story?
   Does any story fall back to "manual validation" or "document
   procedure for QE" where an automated test could be written?

5. **Implementation Traceability** — Do stories correctly reference the
   interface changes they implement and the test cases that validate
   them? Derive the universe of ICs and TCs from the testplan
   (`04-testplan.md`): collect ICs from test case metadata tables and
   from the IC coverage gaps section. Verify: every story's `Interface
   Changes:` ICs exist in the testplan (as test case IC references or
   IC coverage gap entries). Every story's `Validated by:` TCs exist in
   the testplan. Every IC referenced in the testplan has at least one
   implementing story — an IC with no story is designed but
   unimplemented work. Every TC that references an IC has at least one
   story whose `Interface Changes` include that IC — a test case that
   nothing implements is a gap in the decomposition, not the testplan.
   For cross-cutting test cases with `Interface Change: —`, verify
   that at least one story whose PRD Requirements include the test
   case's requirement has it in its `Validated by` line — these TCs
   use requirement-based matching instead of IC overlap.
   No story claims to implement an IC that doesn't appear in the
   testplan. No story references a TC that doesn't exist in the
   testplan. Infrastructure stories with `Interface Changes: None` and
   `Validated by: None` are acceptable if justified.

6. **Integration Stability** — Would implementing all stories in
   dependency order produce a working feature end-to-end? Does any
   integration work fall between stories — work that is needed but not
   captured in any story? Are story dependencies documented and
   complete? Does each story leave the system in a stable state (all
   tests passing after merge)?

7. **Prerequisite Refactoring** — If the decomposition includes
   prerequisite refactoring stories, does each one explicitly justify why
   it is necessary for the feature? Does it state which feature stories
   depend on it? Does it include tests demonstrating preserved behavior?
   Is the refactoring substantial enough to warrant independent review,
   or should it stay with the feature story? Prerequisite stories trace to
   the feature stories they enable, not directly to PRD functional
   requirements — they should appear in the "Stories Without PRD
   Traceability" section of the coverage matrix with justification, not
   as gaps. Do not reject a legitimate prerequisite for adding no new
   feature behavior — that is its nature.

8. **Documentation** — Do `[DOCS]` stories satisfy the `[DOCS]` story
   quality criteria from the decompose skill that the reviewer can
   evaluate from its available inputs (PRD and decomposition artifacts)?
   Specifically: does the title include searchable product/feature/
   command terms (not just `[DOCS] Feature documentation`)? Does the
   persona/goal/benefit name the actual reader and a concrete task? Are
   acceptance criteria reader-verifiable documentation outcomes (not
   implementation artifacts)? Does the Documentation Scope describe what
   the reader needs to understand without prescribing how to write or
   organize the documentation? Does the Documentation Inputs section
   inventory user-facing artifacts from the contributing `[DEV]`/`[UI]`
   stories? Are `[Assumption]` and `[Open: §9.N]` markers present on
   items that appear speculative or unresolved? Does the Design
   Reference include a `Contributing stories` line consistent with the
   Documentation Inputs headers? Are the contributing story references
   complete? Note: the reviewer cannot verify whether unmarked
   Documentation Inputs items are truly derived from the design
   document or PRD — that provenance check belongs to the decomposer
   (see the provenance verification in `/decompose`). Flag items that
   appear speculative or unresolved from the PRD and artifact context
   alone.

9. **Identity consistency** — Are story and epic IDs, filenames,
   and directory paths self-consistent across the decomposition
   artifacts? Do Dependencies, Contributing stories, Documentation
   Inputs, and the coverage matrix reference story IDs that exist in
   the actual artifact files? Do any instructions or comments
   explicitly propose renaming, renumbering, moving, or reusing a
   story/epic identity? Flag proven inconsistencies (e.g., a
   referenced Story 2.03 with no corresponding file) or explicit
   rename/reuse proposals. Absence of historical baseline does not
   prove identity violation — do not invent allocation history or
   require the sync manifest.

## Finding Format

Each finding must include:

- **File:** artifact file path (e.g.,
  `06-stories/epic-1/story-02-add-validation.md`)
- **Section:** section within the artifact (e.g., "Acceptance Criteria",
  "Dependencies", "Testing Approach", "Design Reference",
  "Documentation Scope")
- **Severity:** CRITICAL | HIGH | MEDIUM | LOW
- **Category:** one of the evaluation criteria above
- **Issue:** what the problem is
- **Suggestion:** concrete, actionable fix

Findings that cannot cite a specific file and section in the actual
artifacts must be discarded — they indicate hallucinated references.
Coverage matrix findings should cite `07-coverage.md` and the specific
row or gap. Testplan cross-reference findings should cite `04-testplan.md`
and the specific test case entry, or the story file and its Design
Reference section.

## Severity Definitions

| Severity | Meaning | Action |
|----------|---------|--------|
| CRITICAL | Would cause incorrect implementation — missing requirements, contradictory acceptance criteria, broken dependency chain, scope reduction, stories referencing non-existent ICs or TCs, ICs with no implementing story, prerequisite story without justification or dependency declaration, `[DOCS]` story missing contributing stories or with Documentation Inputs that omit user-facing artifacts from referenced implementation stories | Must fix before presenting |
| HIGH | Would cause rework — story too large to review in a single PR, missing testing commitment, integration gap between stories, `[QE]` story duplicating `[DEV]` test scope, stories missing Interface Changes or Validated by references, prerequisite story missing preserved-behavior tests, `[DOCS]` story with generic title or unidentified reader/task, active epic without a standalone user-facing surface or whose validation depends on a later or undeclared epic, explicit proposal to rename, renumber, move, or reuse a story/epic identity that would break sync idempotency | Should fix before presenting |
| MEDIUM | Would reduce clarity — vague acceptance criteria, imprecise implementation guidance or documentation scope, story right-sizing concerns (too large to review or too small to justify), minor coverage matrix inconsistencies, minor IC or TC reference inconsistencies, `[DOCS]` story with Documentation Inputs items that appear speculative or unresolved from PRD and artifact context but lack `[Assumption]` or `[Open: §9.N]` markers (items verifiable against the PRD need no marker; the decomposer verifies design-derived provenance separately in the provenance sub-step of Step 9) | Fix if it adds value |
| LOW | Structural improvements — naming consistency, ordering suggestions, documentation clarity | Fix only if clearly valuable |

## Validation Rules

After obtaining a review (whether from a subagent or inline), validate
every finding:

1. **Verify file references.** Confirm the cited artifact file exists in
   the decomposition output (under
   `.artifacts/design/{issue-key}/`).
2. **Verify section references.** Confirm the cited section exists in
   the artifact file (e.g., an "Acceptance Criteria" heading actually
   appears in the story file).
3. **Discard hallucinated findings.** If a finding references an artifact
   file or section that does not exist, discard it silently. Do not
   present it.
4. **Cross-check against the PRD.** For findings that claim a
   requirement is missing or inadequately covered, verify the claim
   against the actual PRD. The PRD is the source of truth — if the
   reviewer misidentified a requirement or the requirement does not
   exist, discard the finding.
