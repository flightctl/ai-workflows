# Implement Workflow

A story-to-code workflow that takes a Jira Story, plans the implementation, writes contract-based tests and production code via TDD, validates against the project's CI expectations, and manages review via GitHub PRs.

## Phase Flow

```mermaid
graph TD
    ingest([ingest]) --> plan
    plan --> revise
    revise --> revise
    plan --> code
    revise --> code
    code --> review
    review --> review
    code --> validate
    review --> validate
    validate -->|pass| publish
    validate -->|fail| code
    publish --> respond
    respond --> respond
```

## Prerequisites

| Tool | Required | Purpose |
|------|----------|---------|
| Jira access (MCP or CLI) | For `/ingest` | Fetch Story issue details |
| GitHub CLI (`gh`) | For `/publish`, `/respond` | Create PRs, post review comments |
| Git | Yes | Branch management, commits |
| Project build/test tooling | Yes | Discovered during `/ingest` from project's AGENTS.md, Makefile, CI workflows |
| Docs repo (local clone) | For `/ingest` | Read PRD and design document for upstream context |

## Phases

| Phase | Command | Purpose | Artifact(s) |
|-------|---------|---------|-------------|
| Ingest | `/ingest` | Fetch story, load context, explore codebase | `01-context.md`, `testplan.md` (when test cases match) |
| Plan | `/plan` | Design implementation approach and test strategy | `02-plan.md` |
| Revise | `/revise` | Incorporate feedback into the plan | Updated `02-plan.md` |
| Code | `/code` | Write tests and code via TDD | `03-test-report.md`, `04-impl-report.md` |
| Review | `/implement:review` | Apply user-supplied feedback to implementation | Local commits (no artifact) |
| Validate | `/validate` | Run tests, lint, coverage analysis | `05-validation-report.md` |
| Publish | `/publish` | Push branch, create draft PR | `06-pr-description.md` |
| Respond | `/respond` | Address reviewer comments | `07-review-responses.md` |

Each phase command invokes `skills/dispatch.md` with the requested phase. The
dispatcher resolves any project override, loads only that phase, and passes
along the command context. After the phase reports its result,
`skills/completion.md` supplies the shared next-step guidance without loading
the full controller. The controller remains the entry point for workflow
discovery and ambiguous requests. The `/implement:review` phase is optional
and repeatable between `/code` and `/validate` for applying direct user
feedback.

## Typical Flow

```text
/ingest EDM-1234
  → fetches story from Jira
  → loads design document and PRD context
  → discovers validation artifacts (multi-doc index or legacy single testplan)
  → filters test cases to story scope; marks qualification gates
  → explores affected codebase areas
  → discovers validation profile (build, test, lint commands)
  → writes .artifacts/implement/EDM-1234/01-context.md
  → writes testplan.md when story test cases match

/plan
  → designs implementation approach
  → defines interfaces and types (the contracts)
  → plans test strategy (unit + integration)
  → breaks work into ordered tasks
  → writes 02-plan.md

/revise (optional, repeatable)
  → user reviews plan, requests changes
  → plan updated, consistency maintained

/code
  → creates feature branch
  → for each task: write tests → write code → review → commit
  → updates 02-plan.md with task completion status
  → writes 03-test-report.md, 04-impl-report.md

/implement:review (optional, repeatable)
  → user provides direct feedback in command context
  → assesses against scope, requirements, and plan
  → applies focused change, runs scoped tests and lint
  → commits locally (does not push)
  → recommends another /implement:review or /validate

/validate
  → runs full validation suite (discovered during /ingest)
  → analyzes coverage for untested behavioral paths
  → adds tests for gaps, fixes lint issues
  → writes 05-validation-report.md

/publish
  → pushes feature branch
  → creates draft GitHub PR with Jira link
  → writes 06-pr-description.md

/respond (repeatable)
  → fetches PR review comments
  → proposes responses (user approves before posting)
  → applies code changes if needed
  → writes 07-review-responses.md
```

## Artifacts

All artifacts are stored in `.artifacts/implement/{issue-key}/`.

```text
.artifacts/implement/EDM-1234/
  01-context.md              (story context, validation profile)
  testplan.md                (story-scoped test cases, when ingest finds matches)
  02-plan.md                 (task breakdown, test strategy — updated as tasks complete)
  03-test-report.md          (tests written, contracts covered)
  04-impl-report.md          (changes, commits, deviations)
  05-validation-report.md    (check results, coverage, regressions)
  06-pr-description.md       (PR body)
  07-review-responses.md     (review comment log)
  publish-metadata.json      (PR number, branch, URL)
```

## Key Design Decisions

### Contract-Based Testing

Tests validate behavioral contracts through public interfaces:
- Every behavioral path reachable through a public function gets its own test case
- Tests should remain valid if the implementation were rewritten
- Unit tests are always required; integration tests are required when the story touches component interactions
- Coverage tooling is a signal ("is there a behavioral contract I missed?"), not a numeric target. However, new code that cannot reach the project's coverage threshold (discovered during `/ingest`, default 90%) through public API tests signals a design problem — the component likely needs decomposition into smaller units, not tests that reach into internals

### Discovery-Based Validation

The workflow does not hardcode language-specific commands. During `/ingest`, it discovers the project's validation expectations from AGENTS.md, CONTRIBUTING.md, Makefile, and CI workflows, and records them in a validation profile. Subsequent ingests in the same repo reuse `.artifacts/implement/_validation-profile.md` until those sources change (AGENTS.md, CONTRIBUTING.md, Makefile, or CI workflow filenames). `/validate` executes whatever was discovered. If the project adds new CI checks, the next `/ingest` picks them up automatically.

`/ingest` is an index: it records story contract, design section refs, code pointers, decision forks, and paths `/plan` would not guess. The `01-context.md` skeleton lives in `templates/01-context.md` (read once at write time). Each artifact path is written once. `/plan` opens cited slices and classifies ingest gaps: lock what citations specify, lock implementer defaults so `/code` is not blocked, leave only product forks open.

### Incremental Commits

Each logical unit of work gets its own commit, following the project's commit format (discovered during `/ingest`). Each commit should be independently meaningful.

### Plan as Living Document

`02-plan.md` is updated during `/code` as tasks are completed. On re-invocation (e.g., after context limits or interruptions), the plan shows which tasks are done and which remain.

## Directory Structure

```text
implement/
├── SKILL.md                    # Workflow entry point
├── guidelines.md               # Behavioral rules and guardrails
├── README.md                   # This file
├── templates/
│   ├── 01-context.md           # Ingest context skeleton
│   └── story-testplan.md       # Story-scoped testplan skeleton
├── scripts/
│   ├── validation_gate.py      # Deterministic validation freshness gate
│   └── test_validation_gate.py # Gate tests
├── skills/
│   ├── controller.md           # Discovery and ambiguous-input router
│   ├── dispatch.md             # Explicit-phase dispatcher
│   ├── completion.md           # Shared next-step guidance
│   ├── ingest.md               # Fetch story, explore codebase
│   ├── plan.md                 # Design implementation approach
│   ├── revise.md               # Incorporate plan feedback
│   ├── code.md                 # Write tests and code via TDD
│   ├── review.md               # Apply user feedback to implementation
│   ├── validate.md             # Run validation suite
│   ├── publish.md              # Create GitHub PR
│   └── respond.md              # Address review comments
└── commands/
    ├── ingest.md               # /ingest command
    ├── plan.md                 # /plan command
    ├── revise.md               # /revise command
    ├── code.md                 # /code command
    ├── review.md               # /implement:review command
    ├── validate.md             # /validate command
    ├── publish.md              # /publish command
    └── respond.md              # /respond command
```

## Getting Started

```bash
# Install the workflow
./install.sh claude --workflows implement

# Or install all workflows
./install.sh all
```

Then in your project, run the `implement` workflow's `ingest` command for your Jira story (e.g., EDM-1234).
