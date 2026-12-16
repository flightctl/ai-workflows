---
name: handoff
description: Synthesize research, prototype, and evaluation into an implementation-ready handoff spec.
---

# Design handoff — Implementation Spec

Synthesize all prior artifacts into a spec that a developer can implement
from. This is the contract between the ux-design workflow and `ui-design`.

## Dependencies

This phase requires `uxd-design-handoff` from the `uxd-design` plugin. If the
skill is unavailable, stop and ask the researcher to run `./install.sh` before
proceeding.

## Prerequisites

Read `.artifacts/ux-design/{issue-key}/00-context.md` first. The context must
be marked `enriched` and identify the Jira Feature, a linked `[UX]` story, the
published PRD, and the published design document. A context that started from
the Feature issue or PRD alone remains exploratory and is not ready for handoff
to `ui-design`.

Verify these artifacts exist and apply to the current context before generating:
- `.artifacts/ux-design/{issue-key}/01-discovery.md` — problem context
- `.artifacts/ux-design/{issue-key}/03-prototype/` — design prototype
- `.artifacts/ux-design/{issue-key}/04-evaluation.md` — evaluation results
  (must have `Researcher review: Confirmed` and explicit
  `Authorized fixes: None` with current prototype iteration, discovery
  revision, and context revision bindings; Pending evaluations, reports
  with outstanding authorized repairs, stale Confirmed evaluations, and
  reports missing the review or context-revision field without provable
  assessed-current context and matching explicit confirmation do not
  satisfy this prerequisite; missing or unknown fields are not `None`).
  For adopted prototypes, also check `Verified source revision` against
  the current `Adopted revision` in `prototype-notes.md` — if they
  differ, the evaluation is stale and handoff cannot proceed until
  `/evaluate` reassesses the current revision. Additionally, when the
  adopted prototype has a preview URL, re-verify the live preview's
  served revision before proceeding. If the preview now serves a
  different revision than `Verified source revision` in the evaluation
  report, the evaluation is stale even though the recorded fields
  match — stop and recommend `/evaluate`. This catches redeployments
  that happen after both `prototype-notes.md` and `04-evaluation.md`
  were written

The discovery brief's context revision must match `00-context.md`. The current
prototype must be recorded as reviewed against that revision, and the
evaluation must cover that same revision and active prototype iteration. If
research was run, its findings must also have a context reconciliation for the
current revision.

If any prerequisite is missing or stale, stop before invoking
`uxd-design-handoff` and before writing `05-handoff.md`. Explain which upstream
input or phase is missing, then recommend `/ingest`, `/research`, `/prototype`,
or `/evaluate` as appropriate. Do not offer a partial handoff or allow a
researcher override of the exploratory-context gate. The researcher can
continue the exploratory research and prototyping loop until the context is
enriched.

Read all available artifacts before proceeding. If `02-research.md` exists,
read it — it is required for the Data Annotations and Persona-Specific Views
sections below. If it does not exist (research was skipped), record in the
Research Context section that formal research findings were unavailable and
that `01-discovery.md` supplied the evidence.

Read `01-discovery.md` in full — in particular its **Technical Design
Context** and **Non-Functional Requirements** sections. The ingested design
document grounds the feasibility check; the PRD's NFRs feed the accessibility
requirements and acceptance criteria. If either document is listed as missing
or not ingested, the prerequisite gate fails. If a loaded document does not
specify a particular constraint, record that gap and mark the affected finding
unverified. Do not invent design constraints.

## Process

### Step 1: Run the UXD design-handoff skill

Invoke the `uxd-design-handoff` skill with the prototype files and prior
artifacts as input.

The skill handles:
- Component mapping (UI element → design system component → props/variants)
- State matrix (empty, loading, error, populated, partial, responsive)
- Interaction specs (user flows, keyboard navigation, focus management)
- Acceptance criteria in Given/When/Then format, traced to design decisions
- Accessibility requirements (WCAG, ARIA, keyboard, screen reader)
- Open questions

Pass `--design-system patternfly` if the project uses PatternFly. Check the
top-level `package.json` for `@patternfly/react-core`; for monorepos, also
check workspace package.json files (e.g., `packages/*/package.json` or
`apps/*/package.json`). If PatternFly is found anywhere, pass the flag;
otherwise omit and let the skill auto-detect.

Wait for the skill to complete. Review the output before proceeding.

**Locate and read back the skill's output.** `uxd-design-handoff` writes its
result as `design-handoff-{slug}.md` (or `.json`) into the **current working
directory** — the source-repo root — with no flag to redirect it. It does not
write into our artifact namespace. So:

1. Find the file the skill just wrote (e.g. `ls design-handoff-*.md
   design-handoff-*.json` in the repo root). If more than one matches, use the
   most recently modified. Store the selected file's exact path in
   `handoff_output`. If no file matches after the skill reports success, stop
   and report it — do not fabricate the handoff content from the other
   artifacts alone.
2. Read the file at `$handoff_output` — this is the input for Steps 2-4.
3. After you have assembled `05-handoff.md` (Step 5), **move the skill's raw
   output into our namespace** so it is not left untracked at the repo root.
   Move only the selected file:
   `mv "$handoff_output" ".artifacts/ux-design/{issue-key}/03-prototype/"`
   (the source-repo `.gitignore` covers `.artifacts/` but not the repo root, so
   a stray `design-handoff-*` file there can be committed by accident).

### Step 2: Data Annotations

The skill does not annotate data requirements per UI element. Do this manually
using the research artifacts:

For each UI element in the component map, identify:
- What data does it display?
- Where does that data conceptually come from? Classify each into one of these
  source types — do **not** invent specific API endpoint names, service names,
  or schema fields that you have not confirmed exist in the codebase:
  - **API** — fetched from a backend service
  - **User input** — entered or selected by the user in this flow
  - **Configuration** — settings, feature flags, or environment values
  - **Computed** — derived on the client from other data
  - **Static** — hardcoded labels, copy, or constants
  - **Unknown** — source is unclear and `ui-design` must determine it
- Flag any UI state that likely has no backend support (for `ui-design` to
  investigate at implementation level)

Describe the source conceptually (e.g., "API — the list of active sessions").
Only name a concrete endpoint or field when you have verified it in the
codebase during `/ingest`; otherwise use the conceptual type and leave the
specifics for `ui-design`.

Use `02-research.md` user needs and `01-discovery.md` to inform which data
gaps are most likely to affect the design.

### Step 3: Persona-Specific Views

The skill does not document persona-specific views. Do this manually:

Check `02-research.md` for persona notes (or `01-discovery.md` user groups
if research was skipped). If multiple user groups interact differently:
- Identify which components or flows are shared vs. persona-specific
- Document persona-specific states, actions, or views
- Note permission-gated interactions — but do **not** invent permission systems
  or specific permission names that you have not confirmed exist in the codebase
  or design document. Describe permission requirements conceptually (e.g., "admin-
  only action") unless you have verified the actual permission model.

If all user groups interact identically, state that explicitly.

### Step 4: Feasibility and Phasing Check

A design that the feature's architecture cannot support is not
implementation-ready. Reality-check the proposed design against the
**Technical Design Context** captured in `01-discovery.md` (architecture, API
shapes, data models, cross-component interactions) before finalizing.

Start from the backend gaps already flagged in Step 2 (Data Annotations) — do
not re-derive them independently. Step 2 flags, per UI element, data whose
source is uncertain or likely unsupported; Step 4 reconciles those flags
against the technical design and presents the single, authoritative backend-gap
list. If Step 4 surfaces a gap Step 2 missed, add it back to the Data
Annotations table so the two sections stay consistent.

For each major design element (from the component map, interaction specs, and
the Data Annotations gaps), determine whether the technical design supports it:

- **Supported** — the architecture, an existing API shape, or an existing data
  model backs it. No action.
- **Needs backend support** — the element implies data, an endpoint, or a field
  the design document does not describe (e.g., "the list needs a child-resource
  count, but no aggregation field exists"). Record it as a structural
  observation for `ui-design`/`design` to turn into a `[DEV]` item — do **not**
  invent the endpoint or field here.
- **Requires a design change** — the gap reshapes the UX itself (e.g., a filter
  the API cannot express). Flag it; the researcher decides whether to adjust
  the design or accept it as a backend requirement.

If the collected constraints mean the full design cannot be delivered in one
feature, do **not** silently drop scope. Following the workflow's no-scope-
reduction rule, record a **Final Vision** (the complete intended UX) and a
proposed **MVP / Phase 1** (what is deliverable now given the constraints),
and present the split to the researcher. The researcher owns the phasing
decision.

If an ingested design document contains no relevant architecture, API, or data
model information, perform the check against the available **Current State**
and data-source classifications, and mark affected findings **unverified
against the technical design**. `/handoff` does no codebase exploration of its
own, so do not imply verification the phase cannot perform.

### Step 5: Assemble the handoff artifact

Combine the skill's output with Steps 2, 3, and 4 into the artifact below, and
save it to `.artifacts/ux-design/{issue-key}/05-handoff.md`.
Preserve the skill's Given/When/Then acceptance criteria format — it is
more precise than a flat table and `ui-design` can consume it.

Then move the skill's raw output into the namespace and clean up the repo
root as described in Step 1.

### Step 6: Capture Provenance

`05-handoff.md` is a planning document published to the docs repo (via
`/publish`), so it carries the same provenance contract as `prd`/`design`.
Read and follow `../../_shared/recipes/capture-provenance-event.md` with
`WORKFLOW=ux-design`, `ISSUE_KEY={issue-key}`, `PHASE=handoff`,
`AUTHORING_MODE=skill`.

## Output

- `.artifacts/ux-design/{issue-key}/05-handoff.md`
- `.artifacts/ux-design/{issue-key}/provenance.json` (provenance log)

```markdown
# Implementation Handoff — {issue-key}

**Date:** {date}
**Feature key:** {feature-key}
**UX story key:** {story-key}
**Context revision:** {current enriched revision}
**Prototype iteration:** {iteration evaluated}
**Evaluation cycles:** {number of `/evaluate` runs}
**Design system:** {detected or specified}

## Summary

{One paragraph: what the feature is, who it's for, and the core UX rationale}

## Component Mapping

| # | UI Element | Component | Variants/Props | Notes |
|---|------------|-----------|----------------|-------|
| 1 | {element} | {component name} | {key props} | {customization needed} |

## State Matrix

| Component | Empty | Loading | Error | Populated | Partial | Responsive |
|-----------|-------|---------|-------|-----------|---------|------------|
| {name} | {behavior} | {behavior} | {behavior} | {behavior} | {behavior} | {behavior} |

## Interaction Specs

### User Flows

{Step-by-step flows from skill output}

### Keyboard Navigation

{Tab order, arrow key behavior, shortcuts}

### Focus Management

{Where focus moves after modals close, async operations, etc.}

## Data Annotations

{Written in Step 2 above — not from the skill}

| UI Element | Data Needed | Source Type | Notes / Gaps |
|------------|-------------|-------------|--------------|
| {element} | {what it displays} | {API / User input / Configuration / Computed / Static / Unknown} | {flag if backend support is uncertain} |

## Persona-Specific Views

{Written in Step 3 above — not from the skill.
 If all user groups interact identically, state that here.}

| User Group | Distinct Views or Actions | Permission Notes |
|------------|--------------------------|-----------------|
| {group} | {what's different} | {what's gated} |

## Accessibility Requirements

{From skill output — WCAG, ARIA, keyboard, screen reader notes per component.
 Reconcile against the accessibility, performance, and supported-browser NFRs
 captured in `01-discovery.md`; call out any NFR the design does not yet
 satisfy, preserving its NFR-N ID.}

## Acceptance Criteria

{From skill output — Given/When/Then format, traced to design decisions}

AC-1: {Component} — {State/Behavior}
  Given {precondition}
  When {action}
  Then {expected outcome}
  Trace: {design decision, research finding, or "Design spec"}

## Feasibility and Phasing

{Written in Step 4 above. State whether the design is verified against the
 technical design context. Mark individual findings "unverified against the
 technical design" when an ingested source does not establish the needed
 constraint.}

| Design Element | Support | Notes / Backend Requirement |
|----------------|---------|-----------------------------|
| {element} | {Supported / Needs backend support / Requires design change} | {structural observation for ui-design, or the design change} |

{If constraints force a split, include both:}

**Final Vision:** {the complete intended UX}

**MVP / Phase 1 (proposed):** {what is deliverable now, and why the rest is
deferred — the researcher confirms this split}

{If the full design is deliverable as-is, state: "No phasing required — the
technical design supports the full design."}

## Open Questions

{From skill output — ambiguities or gaps needing clarification}

## Research Context

- **Discovery:** `01-discovery.md` (context revision {revision})
- **Research:** `02-research.md` (if available)
- **Prototype:** `03-prototype/` (iteration {N}{, adopted from {source} at {revision} — when prototype mode is adopted})
- **Evaluation:** `04-evaluation.md` (context revision {revision})
- **UX source evaluated:** {source and pinned revision from the evaluated prototype, or "N/A" — so `ui-design` can identify the exact design that was evaluated}
- **Evidence basis:** {for adopted prototypes: "Evaluation-captured artifacts at verified revision {rev}, stored in `04-eval-raw/`" followed by the specific evidence types the evaluation recorded (e.g., screenshots, heuristic reports, acceptance-criteria results) — the handoff references this captured evidence, not the current live preview, which may have changed since evaluation}
```

## When This Phase Is Done

Present the handoff spec to the researcher:
"Here's the implementation handoff. Does this capture everything a developer
needs to build this feature? Any interaction details, data requirements,
or edge cases missing?"

Wait for confirmation. The researcher may:
- Request additions or corrections → update the spec
- Approve → the workflow is complete

After approval, update `00-context.md` to record that `05-handoff.md` is
approved against the current enriched discovery revision.

When approved, report:
- Summary of the research cycle (phases completed, iterations)
- The handoff artifact location
- Any open questions or risks for implementation

Then **re-read the controller** (`controller.md`) for next-step guidance.
