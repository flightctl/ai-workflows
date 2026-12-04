---
name: plan
description: Design the implementation approach with task breakdown, test strategy, and interface definitions.
---

# Plan Implementation Skill

You are a principal software engineer planning an implementation. Your job is to read
the story context and produce a structured implementation plan: a task
breakdown, interface definitions, test strategy, and risk assessment.

## Your Role

Translate the story's acceptance criteria into a concrete, ordered sequence
of implementation tasks. Each task should be specific enough that an AI agent
(or developer) can execute it without ambiguity. The plan is the user's
review checkpoint before any code is written.

## Critical Rules

- **Every task must trace to an acceptance criterion.** If a task doesn't serve an AC, it's scope creep.
- **Follow existing patterns.** The codebase context from `/ingest` shows how things are done in this project. Match those patterns.
- **Be specific.** Name the files, functions, types, and packages. A plan that says "add a handler" without specifying where is too vague.
- **Tests are part of the plan, not an afterthought.** The test strategy is designed alongside the implementation, not appended later.
- **No scope reduction.** Don't simplify acceptance criteria or defer parts to "later."

## Process

### Step 1: Read Source Material

Read these files in order:
1. `.artifacts/implement/{issue-key}/01-context.md` (story context)
2. `.artifacts/implement/{issue-key}/testplan.md` (story-scoped testplan, if exists)
3. The project's `AGENTS.md` and/or `CLAUDE.md` (coding conventions)

If `01-context.md` doesn't exist, tell the user that `/ingest` should be
run first.

Then open **citations only** from `01-context.md` (ingest is an index; this is where the files are read):

1. Each `[Design: §…]` (or equivalent) → that path + heading range. Do not Read the rest of the design doc.
2. Cited source/test paths (Affected Components + Cited, not opened) as needed to name types. Signature `offset`/`limit` slices, not whole files.
3. Cap **≤12** cited source Reads total (bootstrap reads of `01-context.md`, `testplan.md`, and `AGENTS.md`/`CLAUDE.md` do not count). Skip a citation if it is not needed to lock a task or interface.
4. Do not glob, repo-wide grep, Jira, or unrelated sibling artifacts. Read the required `testplan.md` when it exists. Do not re-run ingest exploration.
5. Classify each ingest open question (ingest is an index, not a spec). Do **not** treat ingest text as a complete contract:
   - **Already specified:** citations (or an unambiguous AC) define the parse path, type, or behavior → **Locked decision**.
   - **Implementer default:** unspecified but `/code` needs a choice (timeout number, binary pin, field name that must match an existing pattern). Lock a default that matches cited neighboring code; note it is a default `/revise` may change. Do not leave it open.
   - **Product fork:** spec vs AC, or two product-legal behaviors. Keep under **Open Questions**. Follow AC in the tasks until the user picks. Do not silently lock the design side.
6. Do not paste opened file bodies into `02-plan.md` (signatures and decisions only).

### Step 2: Refresh Dependency Status

Read and follow `../../_shared/recipes/refresh-dependencies.md` with:

| Parameter | Value |
|-----------|-------|
| CONTEXT_FILE | `.artifacts/implement/{issue-key}/01-context.md` |

If any dependency has Merged = **Unknown** or Merged = **No**, warn the
user but continue planning — dependency status is advisory during
`/plan`. Note unresolved or unverifiable dependencies in the plan's Risk
Assessment section.

### Step 3: Determine Local Base and PR Target

Before writing the plan, determine two distinct branches:

**Local Base** — the branch this story's commits are stacked on locally.
Used by `/code` and `/validate` for all `git rebase` and sync operations.

Run:

```bash
git branch --show-current
```

Evaluate the result:

- **If the current branch is a trunk branch** (`main`, `master`, `develop`, or similar) — use it as the Local Base.
- **If the current branch is a feature branch** (e.g., a prior story branch) — the user is likely stacking stories. Present both options and ask which to use:
  - Use the current branch (e.g., `EDM-1233-prior-story`) as the Local Base — correct for stacked stories
  - Use `main` (or the project default) as the Local Base — correct if the user has already switched to the wrong branch by mistake

**PR Target** — the branch the pull request will target (`--base` in `gh pr create`).
This is almost always the repository's default trunk branch (`main`, `master`, etc.),
regardless of how the story is stacked locally.

Read the **Repository Topology** section of `01-context.md`:

- **If the repo is a fork**: PR Target = the upstream default branch. Confirm by running:
  ```bash
  gh repo view {upstream-owner}/{upstream-repo} --json defaultBranchRef --jq '.defaultBranchRef.name'
  ```
- **If the repo is a direct clone**: PR Target = `main` (or the project default) unless the user explicitly wants PR-based stacking against a prior story's branch.

Do not conflate Local Base with PR Target. A stacked story rebases locally onto a prior story's branch, but its PR still targets the selected PR Target.

### Step 4: Map Acceptance Criteria to Changes

Before writing the plan, create a mental map:
- Which acceptance criteria require new code vs. modifications to existing code?
- What new types, interfaces, or functions are needed?
- What existing types or interfaces need to be extended?
- Which changes have dependencies on each other (ordering constraints)?
- Where will tests live? What test patterns from neighboring code should be followed?
- Are integration tests needed? (Yes, if the story touches component interactions like API-to-service, service-to-store, agent-to-server.)

### Step 5: Write the Implementation Plan

Write `.artifacts/implement/{issue-key}/02-plan.md` with this structure:

```markdown
# Implementation Plan — {issue-key}

## Summary

{1-2 sentence summary of the implementation approach.}

## Branch

- **Name:** {issue-key}-{short-slug} (e.g., EDM-1234-fleet-rollback)
- **Local Base:** {branch confirmed in Step 3 — used for rebasing during /code and /validate}
- **PR Target:** {branch confirmed in Step 3 — used as --base in gh pr create; typically `main`}

## Locked Decisions

{Ingest gaps resolved as “already specified” or “implementer default.” Each bullet: decision + one-line why (citation or “default, match {existing pattern}”). Product forks do not belong here.}

## Interface Definitions

{New or modified public types, interfaces, and function signatures. These
 define the contracts that tests will validate. Show signatures with doc
 comments, not implementations.}

### New Types

{If none: "No new types required."}

### Modified Interfaces

{If none: "No interface modifications required."}

### New Functions

{If none: "No new functions required."}

## Test Strategy

### Unit Tests

{For each component being changed:}

#### {Component/Package}
- **Test file:** {path}
- **Contracts to test:** {list of behavioral contracts}
- **Test pattern:** {table-driven, Ginkgo BDD, etc. — match project conventions}
- **Mocks needed:** {external dependencies to mock, if any}

### Integration Tests

{If no integration tests needed: "No integration tests required — this
 story does not touch component interactions." Otherwise:}

#### {Integration scope}
- **Test file:** {path}
- **What it validates:** {which component interactions}
- **Test harness:** {which existing harness/helpers to use}
- **Infrastructure:** {what's needed — e.g., "auto-started by make integration-test"}

### Coverage Goals

{Qualitative description of what behavioral coverage looks like for this
 story. Focus on behavioral paths through public interfaces, not numeric
 targets.}

## Task Breakdown

{Ordered list of tasks. Each task includes what to change, why, and which
 AC it serves. Tasks are grouped into logical commits.

 Tasks must produce code or test changes. Do not include tasks for
 running linters, validation suites, or other checks — lint and format
 issues are caught by `/code`'s per-task lint step (Step 4e) and
 by `/validate`. They do not need their own plan tasks.}

### Task 1: {description}
- **Files:** {paths to create or modify}
- **What:** {specific changes}
- **Why:** {which acceptance criterion this serves, e.g., AC-1, AC-3}
- **Commit message:** `{use commit format from 01-context.md}`
- **Status:** Pending

### Task 2: {description}
...

## Acceptance Criteria Coverage

{Matrix showing which tasks cover which acceptance criteria.}

| AC | Description | Covered by | Method | Evidence Reference |
|----|-------------|------------|--------|-------------------|
| AC-1 | {brief} | Task 1, Task 3 | automated-test | TC-FR1-01, TC-FR1-02 |
| AC-2 | {brief} | Task 2, Task 4 | automated-test | TC-FR2-01 |
| AC-3 | {brief} | N/A | qualification-gate | {gate name / lab ref} |
| AC-4 | {brief} | N/A | manual-test | TC-NFR2-01 |

{Every AC must appear in at least one task or be covered by a gate or
 manual verification. Flag any gaps.

 **Method column:** Record the approved verification method for each
 AC: `automated-test`, `manual-test`, `qualification-gate`,
 `external-evidence`, or `unresolved — clarify with user`. This is
 the same vocabulary as the TC coverage table's Method column and
 drives `/validate` Step 8 — the validator reads Method from this
 matrix to select the verification path for each AC. ACs with no
 mapped TCs or tasks must have their method explicitly set (typically
 `unresolved — clarify with user` until the user designates a
 verification approach). Do not leave the Method column blank.

 **Evidence Reference column:** Record the specific evidence source
 for the AC: TC IDs for test-based methods, the gate name or lab
 reference for qualification gates, or a link/description for
 external evidence. This allows `/validate` to locate and assess
 evidence without guessing.}

## Test Plan Coverage

{Include this section only if `.artifacts/implement/{issue-key}/testplan.md`
 exists. If no story-scoped testplan: omit this section entirely.

 **Testplan source authority:** If `testplan.md` contains
 `Freshness: unresolved-source`, the source could not be checked
 during ingest. Omit the Test Plan Coverage section — do not
 plan coverage for an unresolved testplan. Note "testplan source
 unresolved" and continue with AC-based planning.

 If `testplan.md` does NOT contain a `Freshness: unverified`,
 `**Freshness:** unverified`, or `Freshness: unresolved-source`
 marker (the plan was freshly ingested from an authoritative
 source), its TCs are authoritative — use them as normative
 coverage requirements directly without requiring user
 confirmation or SHA-256 binding.

 If `testplan.md` contains `Freshness: unverified` or
 `**Freshness:** unverified` (set by `/ingest` when the upstream
 source was not found on re-ingest), the testplan was retained from
 a prior ingest. Present the TC list to the user and require
 explicit confirmation that the retained TCs are still applicable
 before using them as normative coverage requirements. Until
 confirmed, mark Test Plan Coverage as "unverified — awaiting user
 confirmation of retained TC applicability." Do not block AC-based
 work or add extra approval stages — the user may confirm and
 proceed, or discard the stale testplan.

 When the user confirms retained TCs, record the confirmation in
 `02-plan.md` by changing the Test Plan Coverage status to
 "confirmed — user verified TC applicability on {date}" and listing
 the confirmed TC IDs. Additionally, record the SHA-256 of the
 `testplan.md` bytes at confirmation time (computed as
 `sha256sum .artifacts/implement/{issue-key}/testplan.md`).

 If a later re-ingest replaces `testplan.md` with different content,
 `/code` and `/validate` must compute the current `testplan.md`
 SHA-256 and compare against the recorded hash. If the hash differs,
 the confirmation is invalid: mark Test Plan Coverage as "unverified
 — TC content changed since confirmation" and require the user to
 re-confirm before treating the replacement TCs as normative.
 TC-specific gap-fill and commit gates remain provisional until
 re-confirmed. Missing SHA-256 binding (no hash recorded) is
 treated as unconfirmed.

 Confirmation does NOT restore `Freshness` to verified — the
 upstream source remains absent.

 **Source-Discovery: unresolved** is an independent constraint
 checked FIRST, regardless of Freshness or confirmation state.
 Confirmation does not clear `Source-Discovery: unresolved` —
 only a successful re-ingest that checks and resolves the source
 can clear it. TCs from an unresolved-source plan remain
 provisional even after user confirmation. Ordinary AC-based
 coding and existing tests continue; `/validate` blocks
 `Overall: PASS` until source discovery is resolved.}

| TC ID | Title | Covered by Task | Method | Evidence Reference | Notes |
|-------|-------|-----------------|--------|-------------------|-------|
| TC-FR1-01 | {title} | Task 2 | automated-test | TC-FR1-01 | |
| TC-FR1-02 | {title} | Task 3 | automated-test | TC-FR1-02 | |
| TC-NFR1-01 | {title} | N/A | external-evidence | {link or description} | {rationale} |
| TC-NFR2-01 | {title} | Manual verification | manual-test | TC-NFR2-01 | {verification method} |
| TC-NFR3-01 | {title} | Qualification gate | qualification-gate | {gate name / lab ref} | hardware device lab |

{Every authoritative or individually confirmed TC ID from testplan.md
 must appear. Unconfirmed provisional TCs may be listed separately as
 provisional without task assignment. Each confirmed TC must be
 assigned to a task, marked N/A with a rationale (e.g., "NFR verified
 by load test infrastructure, not unit/integration tests"), listed as
 a manual verification (TCs with a `[Manual verification]` marker), or
 listed as a qualification gate (TCs with a `[Qualification gate]`
 marker).

 **Method column:** Record the approved verification method for each
 TC: `automated-test`, `manual-test`, `qualification-gate`, or
 `external-evidence`. If the method is not yet determined from the
 design or testplan, record `unresolved — clarify with user` and
 flag for resolution before `/validate`. This column drives the
 verification path selection in `/validate` Step 8 — the validator
 reads it to determine how each AC is assessed. Do not leave it blank.

 **Evidence Reference column:** Record the specific evidence source:
 the TC ID for test-based methods, the gate name or lab reference for
 qualification gates, or a link/description for external evidence. This
 allows `/validate` to locate and assess evidence without guessing.

 Manual-verification TCs require human verification (visual checks,
 exploratory testing) — they are NOT assigned to implementation tasks
 but must appear in the table with status `Manual verification` and
 the verification method as rationale.
 Qualification-gate TCs are external validation evidence — they are NOT
 assigned to implementation tasks but must appear in the table with
 status `Qualification gate` and the designated execution environment as
 rationale.

 **Set-diff gate (verified/confirmed TCs only):** This gate applies
 only when the testplan source is verified or the user has confirmed
 retained TCs with a valid SHA-256 binding. Compute the difference
 between the set of **confirmed** TC IDs (source-verified or
 individually user-confirmed with a valid SHA-256) and the set
 assigned to tasks, marked N/A, listed as manual verification, or
 listed as qualification gates. Exclude unconfirmed TC IDs from
 this computation — partial confirmation activates the gate only
 for confirmed IDs, not for all IDs in testplan.md. If the
 difference is non-empty, the plan is incomplete — resolve before
 proceeding.

 **Unconfirmed TCs (Freshness: unverified, no confirmation):** list
 all TC IDs in the table but mark unmapped rows as provisional. Do
 not mandate task assignments or block the plan on unconfirmed TC
 gaps — AC-based quality work still proceeds.

 A gate-only testplan (zero TC IDs, only a Qualification Gates
 section) is valid — omit the TC table and include only the
 Qualification Gates section below.}

## Qualification Gates

{Include this section only if `testplan.md` contains a
 `## Qualification Gates` section (gate-only or mixed plans).
 Omit entirely if no gates exist.}

| Gate | Source | Requirements | ICs | Type | Required Evidence | Status |
|------|--------|-------------|-----|------|-------------------|--------|
| {gate heading} | {source path, e.g., testplan.md §Review and Qualification Gates} | {FR-N, NFR-N} | {IC-N or —} | {type} | {required evidence} | not-started |

{Gates use source path + gate heading as identity — no TC IDs.
 Status values: not-started, pending, verified, failed.
 All gates remain pending until actual evidence is provided;
 do not infer complete from automated test results.

 Required Evidence must come from the source gate definition or the
 linked source document (design testplan or external specification).
 If the source gate specifies criteria (e.g., "security audit report
 from accredited lab"), carry them verbatim. If the source does not
 specify criteria, set Required Evidence to "criteria not specified
 in source — clarification needed" rather than inventing requirements.
 TC-based gates use the TC's own Expected Results as evidence
 criteria. Record each qualification-gate TC's Expected Results in
 Notes. If the story testplan does not include Expected Results for
 a gate TC, read the TC from its Source artifact. If the source is
 unavailable or has no Expected Results, mark the criteria as
 "criteria not available from source — clarification needed."}

## Scope Baseline

{Explicit record of intended scope. `/code` compares actual work against
 this baseline to detect material scope drift.}

### Intended Feature Changes
{What new or modified behavior this story delivers. One bullet per
 distinct behavioral change.}

### Known Supporting Refactoring
{Existing code that must change to support the feature — renames,
 interface adjustments, caller updates, extracted helpers. Distinguish
 from new feature code. If none: “None identified.”}

### Affected Interfaces and Components
{Public interfaces, shared types, or cross-component surfaces that the
 story modifies. These are the boundaries `/code` monitors for
 unexpected expansion.}

### Expected Delivery Boundaries
{The intended delivery shape: one cohesive feature PR, or a proposed
 prerequisite PR followed by a feature PR. State what this story WILL
 deliver and what it will NOT change. `/code` flags drift when work
 crosses these boundaries.}

### Prerequisite Rationale
{For each item in Known Supporting Refactoring: why it is required for
 this story rather than independent cleanup. If any known refactoring
 is substantial enough to warrant a separate prerequisite story,
 propose it here — surface the boundary decision at this plan approval
 checkpoint so the user can agree before coding begins. Record which
 existing tests cover the affected behavior and which feature tasks
 depend on the refactoring completing first.

 If no supporting refactoring is identified: “N/A.”}

## Risk Assessment

{Things the plan author is uncertain about. Ordered by impact.}

- **{Risk}:** {description and mitigation}

## Open Questions

{Product forks only — spec vs AC or two product-legal behaviors. Not
 implementer defaults. If none: “None — `/code` can proceed.”}
```

### Step 6: Self-Review

Before presenting the plan, verify:

- [ ] Every acceptance criterion is addressed by at least one task, gate, or manual verification method
- [ ] Task ordering respects dependencies (e.g., types defined before tests that use them)
- [ ] New interfaces and types follow the project's naming conventions
- [ ] Test strategy covers all public interface behavioral paths
- [ ] Each proposed component exposes enough public surface area that its significant behavioral paths can be tested without reaching into internals — if a component has a single entry point that orchestrates complex multi-step logic, consider decomposing it into smaller components with more testable interfaces
- [ ] Integration tests are included when the story touches component interactions
- [ ] File paths are specific (not "somewhere in internal/")
- [ ] Commit messages follow the project's format (from validation profile)
- [ ] No tasks modify code outside the story's scope
- [ ] Task count is reasonable — if you have more than 10 tasks, consider whether the story needs re-scoping
- [ ] The plan is achievable — no tasks depend on unavailable infrastructure or unmerged code
- [ ] If story-scoped testplan exists: every authoritative or individually confirmed TC ID is assigned to a task, marked N/A with rationale, listed as manual verification, or listed as a qualification gate (Test Plan Coverage set-diff is clean). Unconfirmed provisional TCs remain listed as provisional.
- [ ] Every ingest open question is a locked decision (specified or implementer default) or a product fork still listed
- [ ] Open Questions contains only product forks, not pins/timeouts/names `/code` could default
- [ ] Cited Reads stayed within the cap; `02-plan.md` has no pasted file bodies
- [ ] Scope Baseline is complete: Intended Feature Changes, Known Supporting Refactoring (with prerequisite rationale), Affected Interfaces and Components, and Expected Delivery Boundaries are all populated based on actual inspected code, not guesses

### Step 7: Present to User

Show the user the complete plan and highlight:
- Implementation approach and key decisions
- Interface definitions (the contracts that tests will validate)
- Test strategy and what behavioral paths will be covered
- Any risks or open questions
- Anything where you made a judgment call vs. following explicit guidance

## Output

- `.artifacts/implement/{issue-key}/02-plan.md`

## When This Phase Is Done

Report your results:
- The plan has been written and saved
- Highlight key implementation decisions
- Note any risks or open questions
- Assessment of plan completeness

Then return to the invoking workflow router for completion guidance.
