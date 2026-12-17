---
name: ingest
description: Fetch the [QE] story, verify dependencies, explore e2e test infrastructure, and build a test-execution profile.
---

# Ingest Story Context Skill

You are a principal QE engineer. Your job is to fetch the [QE] story, verify
that the features under test have been implemented and merged, explore the
project's e2e testing infrastructure in depth, and produce a structured
context document that will inform the test planning phase.

This workflow is exclusively for e2e tests. Unit and integration tests are
handled by the implement workflow — do not consider them here.

## Your Role

Build a complete picture of what needs to be tested, what e2e test
infrastructure exists, and how the project runs its e2e tests. The output
must give the planning phase everything it needs to design concrete test
scenarios and file structure.

## Critical Rules

- **Read-only.** Jira access is read-only. Never create, update, or modify Jira issues.
- **Capture, don't implement.** Record what you find — test scenario decisions happen in `/plan`.
- **Deep infrastructure discovery.** Unlike implementation ingestion, e2e ingestion must thoroughly explore the project's test infrastructure — whatever abstractions it uses (harness, fixtures, page objects, helpers), lifecycle hooks, auxiliary services (if any), and test conventions. Shallow discovery leads to tests that don't follow project patterns.
- **Note unknowns.** If you can't determine something from the codebase, say so explicitly.
- **Re-invocation diffs before overwriting.** If `01-context.md` already exists, preserve it before exploring. After compiling new context, diff against the previous version and present changes to the user before overwriting (see Steps 2a and 7a).

## Shared Script

This skill delegates deterministic Jira issue fetching to a shared
script. Reference it using a relative path from this file:

```
../../_shared/scripts/fetch-issue.py
```

The script provides subcommands: `get` and `search`. See the script
header for full usage. It requires `JIRA_URL` and `JIRA_TOKEN`
environment variables.

## Process

### Step 1: Identify the Story

The user will provide one of:
- A Jira issue key or URL (fetch via the shared script)
- A path to an existing story file from the design workflow

Extract the full Jira issue key, including the project prefix (e.g.,
`PROJ-1234`, not just `1234`). Use this as `{issue-key}` throughout
the workflow — it is the context identifier for the artifact directory
and all downstream phases.

### Step 2: Create Artifact Directory

```bash
mkdir -p .artifacts/e2e/{issue-key}
```

Verify that `.artifacts/` is covered by the project's `.gitignore`. If it
is not, warn the user that e2e artifacts could be accidentally committed
with the code.

### Step 2a: Check for Prior Ingest

If `.artifacts/e2e/{issue-key}/01-context.md` already exists, this is a
re-invocation. Copy the existing file to `01-context.md.prev` so it is
preserved for the diff in Step 7a.

### Step 3: Fetch the Jira Story

Resolve the shared script to an absolute path so it remains valid
regardless of working directory:

```bash
FETCH_ISSUE_SCRIPT="${HOME}/.ai-workflows/_shared/scripts/fetch-issue.py"
```

Use `$FETCH_ISSUE_SCRIPT` instead of the relative path in all subsequent
commands.

Fetch the story using the shared script:

```bash
python3 "$FETCH_ISSUE_SCRIPT" get "{issue-key}" --fields summary,description,issuetype,status,priority,labels --comments --parent --parent-fields summary,status,issuetype,parent --links --link-fields summary,status
```

Capture:
- Summary and description
- User story (As a... I want... So that...)
- Acceptance criteria
- Testing approach (if present — this is the primary implementation guidance for [QE] stories)
- Implementation guidance (if present — may be sparse for [QE] stories)
- Validated by (if present — TC IDs used for testplan filtering in Step 5d)
- Design Reference (if present — PRD requirement IDs used for testplan filtering fallback in Step 5d)
- Story type prefix — verify it is `[QE]`. If it is `[DEV]`, `[UI]`, or another prefix, warn the user that this workflow is designed for `[QE]` stories and ask whether to proceed.
- Parent epic key
- Story dependencies (linked issues — "depends on", "is blocked by")
- Fix version / sprint (if set)

### Step 4: Check Story Dependencies

For a `[QE]` story, dependencies are typically `[DEV]` stories that
implement the feature being tested. These are not just warnings — if the
feature doesn't exist yet, the tests cannot pass.

For each dependency identified in Step 3:
1. Check if the dependent story's Jira status indicates completion
   (Done, Closed, Resolved) — use `python3 "$FETCH_ISSUE_SCRIPT" get "{DEP-KEY}" --fields summary,status`
2. Check if the dependent story's code has been merged to the main branch
   (search git log for the dependent story's Jira key)

If dependencies are unresolved, **warn the user explicitly**:
- Which dependencies are unmerged
- That the feature under test may not exist yet
- Recommendation: wait for the `[DEV]` story to land, or proceed at risk
  (tests can be written but may not pass during `/validate` until the
  feature is merged)

### Step 5: Load Upstream Context

The PRD and design document are published to a docs repo by the prd and
design workflows. Fetch them from there.

#### 5a: Resolve the Docs Repo

Check for an existing docs repo configuration at `.artifacts/config.json`.
This config is workspace-level and shared across all workflows — a prior
workflow run may have already created it.

**If the config exists**, read it and validate:
1. Verify the path exists on the local filesystem
2. Verify the directory is a git repository
3. Verify the remote URL matches the configured `docs_repo_remote`

If any validation fails, inform the user and re-ask for the correct values.
Resolve `~` to an absolute path before saving. Update
`.artifacts/config.json` with the corrected values.

**If the config does not exist**, ask the user:
- **Docs repo local path:** Where is the planning docs repo checked out?
- **Docs repo remote:** Run `git -C "{docs_repo_path}" remote get-url origin`
  and confirm with the user

Validate the path and remote. Resolve `~` to the user's home directory
so the stored path is absolute. Write `.artifacts/config.json` with the
validated `docs_repo_path` and `docs_repo_remote` (workspace-level config
shared across all workflows).

#### 5b: Find the PRD and Design Document

The docs repo organizes documents by Feature-level Jira issue. To find the
right directory, walk the Jira hierarchy from the story:

1. The story (e.g., `EDM-5678`) has a parent **Epic** — fetch the Epic using
   `python3 "$FETCH_ISSUE_SCRIPT" get "{EPIC-KEY}" --fields summary,status,issuetype --parent --parent-fields summary,status,issuetype`
   to get the parent **Feature** key from the Epic's `parent` output
2. The Epic's parent is the **Feature** — extract the Feature key
   (e.g., `EDM-1100`) from the `parent.key` field returned above

The docs repo structure is `{release}/{feature-slug}/prd.md` and
`{release}/{feature-slug}/design.md`, where `{feature-slug}` includes the
Feature issue key (e.g., `port-mappings-EDM-1100`).

Search the docs repo for the Feature key:

```bash
find "{docs_repo_path}" -type d -name "*{feature-key}*"
```

If the hierarchy traversal fails or the directory isn't found, ask the user
for the path to the PRD and design document within the docs repo.

#### 5c: Read Upstream Documents

Read these from the docs repo:

1. **Design document** (`design.md`) — the technical design, including
   architectural decisions and locked decisions incorporated as content
2. **PRD** (`prd.md`) — the product requirements, with locked decisions
   reflected in the requirements text
3. **Testplan** (`testplan.md`) — behavioral test cases mapped to PRD
   requirements. If found, proceed to Step 5d for filtering.

If the design document or PRD are not found, ask the user for their
location or proceed with only the Jira story content. The design
document and PRD are valuable context but not strictly required — the
story's acceptance criteria are the primary contract.

#### 5d: Filter Testplan to Story Scope

If `testplan.md` was found in Step 5c, filter it to the test cases
relevant to this story's scope.

The Jira story's description contains a `Validated by` line in its
Design Reference section (captured in Step 3) listing TC IDs, and a
`PRD Requirements` line listing requirement IDs.

For `[QE]` stories, `Validated by` may not carry the full set of
relevant TCs — `/decompose` assigns TCs via IC overlap, but `[QE]`
stories typically don't implement ICs (they test the surface that
`[DEV]` stories implement). To ensure complete coverage, always
**union** the `Validated by` TC IDs with requirement-heading matches:
extract PRD requirement IDs from the story's `PRD Requirements` line
and collect all test cases whose requirement heading matches, then
merge with the `Validated by` set (deduplicate).

For non-`[QE]` stories, use `Validated by` TC IDs directly. If the
`Validated by` line is missing, empty, or contains no TC IDs (e.g.,
`Validated by: None — ...`), fall back to requirement-heading
matching as above.

**Three-outcome gate:**

| Outcome | Condition | Action |
|---------|-----------|--------|
| **Normal** | Matching test cases found | Write `.artifacts/e2e/{issue-key}/testplan.md` |
| **Expected zero** | No matches AND story type is `[DOCS]`, `[UX]`, or `[CI]` | Note in context. |
| **Anomalous zero** | No matches AND story type is `[QE]`, `[DEV]`, or `[UI]` | Warn the user: "Testplan exists but no test cases match this story's requirements. This may indicate a gap in the testplan or the story's requirement mapping." This is non-blocking. |

If the story type prefix is not listed above, treat it as anomalous
zero (warn the user, continue without `testplan.md`).

For non-normal outcomes (expected zero, anomalous zero, or no
feature-level testplan): if
`.artifacts/e2e/{issue-key}/testplan.md` exists from a prior ingest
run, delete it. A stale story-scoped testplan
would cause downstream gates to enforce obsolete coverage requirements.

If `testplan.md` was not found in the docs repo, note "No feature-level
testplan available" and continue. This is not an error — the testplan is
a newer feature and older designs may not have one.

**Write story-scoped testplan (Normal outcome only):**

Write `.artifacts/e2e/{issue-key}/testplan.md`:

```markdown
# Story Test Plan — {issue-key}

- **Source:** {docs-repo-path}/testplan.md
- **Story:** {issue-key} — {story-title}
- **Test cases:** {count}

## TC-FR1-01: {scenario title}

| Requirement | Interface Change | Priority | Automation |
|-------------|-----------------|----------|------------|
| FR-1 | IC-1 | high | automated |

### Preconditions

- {precondition}

### Steps

1. {step}
2. {step}

### Expected Results

- {expected outcome}

## TC-FR1-02: {scenario title}

{... same structure for each test case ...}
```

Each test case becomes an H2 heading with the same structure as the
feature-level testplan (metadata table, Preconditions, Steps, Expected
Results as sub-headings). Heading levels are shifted up by two because
the requirement-grouping layer and the Test Cases section are removed.
The Requirement ID and Interface Change are included in the metadata
table for traceability back to the feature-level testplan.

Read the published **Qualification Gates** section when present.
Carry gates matching the story's requirements or interface changes
into the story context, even when no test cases match. Preserve the
gate ID, references, required evidence, acceptance criterion, and
owner. Recompute this section on re-ingest and report missing source
evidence as pending.
Legacy plans without this section contribute no gates.

### Step 6: Explore E2E Test Infrastructure

This is the core discovery step. Unlike implementation ingestion, which
explores production code, this step focuses on the project's e2e testing
infrastructure. Thorough discovery here is critical — shallow exploration
leads to tests that don't follow project patterns.

#### 6a: Project Configuration

Read project-level configuration:
- `AGENTS.md`, `CLAUDE.md` — project conventions and AI guidance
- Makefile or equivalent — build, test, lint commands
- CI/CD workflows (e.g., `.github/workflows/`) — what checks run on PRs
- `CONTRIBUTING.md` — PR and commit message conventions
- `.github/PULL_REQUEST_TEMPLATE.md` — PR description template

#### 6b: Repository Topology

Determine whether the local clone is a fork or a direct clone. Parse
`{owner}/{repo}` from the origin remote:

```bash
git remote get-url origin
```

Then query GitHub:

```bash
gh repo view {owner}/{repo} --json isFork,parent
```

- If `isFork` is `true`, record the upstream repo from `parent.owner.login`
  and `parent.name`
- If `isFork` is `false`, record it as a direct clone
- If the command fails (no network, no `gh` auth), note the failure and
  ask the user whether this is a fork. If the user confirms it is a fork,
  also ask for the upstream `{owner}/{repo}` so the Repository Topology
  section is complete for downstream sync steps

#### 6c: E2E Test Framework and Runner

Discover the testing framework and how tests are executed:

1. **Framework:** Search test files for import statements to identify the
   framework (e.g., Ginkgo, pytest, Playwright, Cypress, Jest)
2. **Runner:** Check the Makefile or scripts for e2e test execution targets
3. **Scoping:** How can tests be run for a specific suite or directory?
   (e.g., `GO_E2E_DIRS=`, `--spec`, `--testPathPattern`)
4. **Filtering:** What label/tag/focus mechanisms exist for CI selection?
5. **Parallel execution:** Does the project support parallel test execution?

#### 6d: Test Organization

Map the e2e test directory structure:

1. **Root directory:** Where do e2e tests live? (e.g., `test/e2e/`)
2. **Suite organization:** How are suites structured? (one directory per
   feature area, flat files, nested by component)
3. **Suite file conventions:** What files does each suite contain?
   (e.g., `*_suite_test.go` + `*_test.go` in Go/Ginkgo)
4. **Naming conventions:** How are test files and directories named?

#### 6e: Test Infrastructure Abstractions

Discover what abstractions the project uses for test code to interact
with the system under test. Projects vary widely — look for whichever
of these the project uses (it may use one, several, or none):

- **Harness object:** A central test API object (e.g., `test/harness/`)
- **Fixtures:** Framework-provided setup mechanisms (e.g., pytest
  fixtures, Playwright fixtures)
- **Page objects:** UI interaction abstractions (e.g., Playwright/Cypress
  page object models)
- **Helper modules:** Standalone utility functions or classes for test
  setup and interaction

For whatever the project uses:

1. **Location:** Where do the test infrastructure source files live?
2. **Initialization:** How do tests obtain access? (global variable,
   dependency injection, fixture parameter, constructor, import)
3. **Key methods:** Catalog the public methods relevant to the story's
   scope — include their full signatures (parameters and return types),
   not just names. Focus on methods the test scenarios will need — don't
   catalog the entire API.
4. **Domain-specific files:** Some projects split test infrastructure by
   domain. Identify which files are relevant to the story.

If the project has no dedicated test infrastructure abstractions (tests
interact with the system directly), note that — this is a valid pattern.

#### 6f: Test Lifecycle

Read 2-3 existing suite/test files to understand lifecycle patterns.
Use whatever terminology the project's framework uses — common patterns
include:

1. **Suite-level setup** (e.g., BeforeSuite, setup_module, beforeAll):
   What happens once per suite? (services, providers, initialization)
2. **Per-test setup** (e.g., BeforeEach, setup_method, beforeEach):
   What happens before each test? (login, reset, context creation)
3. **Per-test teardown** (e.g., AfterEach, teardown_method, afterEach):
   What happens after each test? (log collection, resource cleanup)
4. **Suite-level teardown** (e.g., AfterSuite, teardown_module, afterAll):
   What happens after all tests? (service cleanup)

Record the actual hook names the project uses — downstream phases will
use these names, not generic placeholders.

Also discover the **parallelism model** — if tests can run in parallel:

1. **Mechanism:** How is parallelism achieved? (framework-native workers,
   test sharding, process-level parallelism)
2. **Isolation strategy:** How do parallel workers avoid interfering?
   (per-worker resources, shared resource pool allocation, unique naming
   with worker IDs, separate databases, snapshot revert)
3. **Lifecycle interaction:** How do lifecycle hooks relate to
   parallelism? In particular: does suite-level setup run once
   globally or once per worker? This affects how the suite file
   must be structured.

If tests run sequentially or parallelism is not documented, note that.

#### 6g: Auxiliary Services

If the project manages external services for e2e tests, discover them.
Not all projects do this — some test against pre-deployed environments
or let the framework handle service lifecycle internally.

If the project does manage test services:

1. **Services used:** Registry, git server, database, identity provider,
   metrics collector, tracing, etc.
2. **How started:** Testcontainers, make targets, docker-compose, manual
3. **How accessed:** Helper functions, environment variables, test
   infrastructure methods
4. **Singleton vs. per-suite:** Are services shared across suites?

If no auxiliary service management is found, note "Tests run against a
pre-existing environment" or whatever the actual pattern is.

#### 6h: Test Utilities

Find test helper packages:

1. **Utility packages:** Common helpers (e.g., `test/util/`)
2. **Constants:** Timeouts, polling intervals, resource type strings
3. **Tracing/logging:** How tests set up observability
4. **Test data:** Where test fixtures and example files live

#### 6i: Test Conventions and Documentation

Read test-specific documentation:

1. **Test READMEs:** `test/README.md`, `test/e2e/README.md`
2. **Test AGENTS.md:** `test/AGENTS.md`, `test/e2e/AGENTS.md`
3. **Test guidelines:** `test/e2e/GUIDELINES.md` or similar
4. **Lint rules:** Any test-specific lint rules (e.g., import restrictions)
5. **Label conventions:** How labels/tags are used for CI filtering
6. **Code conventions for test files:** From the test guidance above and
   from nearby passing tests in the area the story targets — the existing
   suite being extended, or the closest similar suites in the current
   checkout, respecting any project instruction on read breadth — capture the
   conventions a new or extended test must follow, each tied to its source (a
   guidance heading or an example test file). The reference suite is selected
   later (6j), and `/plan` refreshes these conventions against the effective
   base; this step does not depend on either choice:
   - **Test shape:** file and declaration ordering (e.g., where constants,
     setup, specs, and helpers live within a file)
   - **Assertion placement:** where assertions belong (spec bodies vs.
     helpers), whether helpers return values/errors for the spec to assert,
     and whether the project expects a positive-outcome assertion beyond
     "no error"
   - **Fixtures:** how per-test data and resources are provided
   - **Cleanup:** how created resources are torn down
   - **Helper ownership:** where reusable helpers belong (shared
     harness/util vs. suite-local) and any approval rule for adding to
     shared test infrastructure

   Record only conventions you can source. If guidance is silent and nearby
   tests show no consistent pattern, say so — do not invent rules. Also record
   the **provenance** of what you examined: the branch, exact commit
   (`git rev-parse HEAD`, `git rev-parse --abbrev-ref HEAD`), and the scope
   (paths/area) read. If the checkout is detached or a worktree, record that; if
   the working tree is dirty, say so rather than inventing a clean ref — dirty or
   unknown provenance is non-comparable downstream even if a HEAD SHA later
   matches. `/plan` uses this to refresh against the resolved base.

If these files don't exist, note their absence — the project may document
test conventions elsewhere (in the main AGENTS.md) or not at all.

#### 6j: Reference Suite Selection

Based on the story's scope, identify the 1-2 existing test suites most
similar to what needs to be written:

1. Match by feature area (e.g., if the story tests rollout behavior, find
   the existing rollout suite)
2. If no exact match, find a suite that uses similar test infrastructure
   methods or tests similar interaction patterns
3. Read the selected suite thoroughly: suite file + 1-2 test files
4. Extract concrete patterns: imports, setup, assertions, labels, helpers.
   Confirm or augment the Test Conventions captured in 6i against this
   selected suite (do not overwrite sourced conventions — reconcile them)
5. **Extract a lifecycle skeleton:** Create a sanitized copy of the
   reference suite's lifecycle structure. This skeleton goes into the
   context document and gives `/code` a copy-paste starting point for
   the new suite file.

   **Keep:** hook declarations, framework registration calls,
   infrastructure initialization calls (e.g., harness setup, fixture
   creation), cleanup/teardown calls, worker or parallelism setup,
   and the structural nesting of test blocks.

   **Strip:** specific assertions, business-logic conditionals,
   hardcoded resource names and test data, and inline comments that
   reference story-specific details.

   Replace stripped content with brief comments describing what
   happens at that point (e.g., `// create test resources`,
   `// verify expected state`).

These suites become the "pattern source" for the `/code` phase.

Use file search (glob), content search (grep), and targeted file reading.
Focus exploration on the test infrastructure files. Apply the convergence
heuristic per discovery area (Steps 6c–6j), not across the entire
exploration: within each area, if the last 5-7 files explored introduced
no new patterns, that area is likely complete. E2e infrastructure spans
a broad surface (test infrastructure files, auxiliary configs, suite files, utilities,
CI workflows, test documentation), so premature convergence can miss
critical patterns.

### Step 7: Compile Context

> **Checkpoint:** Step 6 is the heaviest phase of ingestion (10 sub-steps
> across test infrastructure, services, utilities, conventions, and reference suites).
> Before compiling, verify that all Step 6 sub-steps have been completed
> and that key findings are captured. If working in a constrained context,
> consider spawning a subagent for the compilation.

Compile all findings into the structure below. If this is a re-invocation
(Step 2a found an existing file), **do not write the file yet** — hold the
compiled content and proceed to Step 7a first.

If this is a first invocation, write
`.artifacts/e2e/{issue-key}/01-context.md` with this structure:

```markdown
# Story Context — {issue-key}

## Story Summary

- **Title:** {title}
- **Type:** [QE]
- **Jira:** {issue-key}
- **Epic:** {parent epic key and title}
- **Feature:** {parent feature key, if known}

### User Story

{As a... I want... So that...}

### Acceptance Criteria

{Numbered list, preserving original wording}

### Testing Approach

{From the story or design document. This is the primary guidance for [QE]
 stories — it describes what e2e scenarios should be covered.
 If none: "No testing approach provided — derive scenarios from acceptance
 criteria."}

### Implementation Guidance

{From the story or design document. May be sparse for [QE] stories.
 If none: "No implementation guidance provided."}

### Dependencies

| Story | Type | Status | Merged | Risk |
|-------|------|--------|--------|------|
| {key} | {[DEV]/[UI]/etc.} | {jira status} | {yes/no} | {brief risk note} |

{If no dependencies: "No story dependencies."
 If [DEV] dependencies are unmerged: highlight that the feature under test
 may not exist yet.}

## Design Context

### Relevant Design Sections

{Summary of design document sections relevant to the feature being tested,
 with section references (e.g., [Design: §4.1]). Focus on the behavior
 being tested, not implementation details.}

### PRD Requirements Covered

{Which FR-N and NFR-N requirements this story's tests will validate.}

### Story Test Plan

{If story-scoped testplan was written: "Story-scoped test plan written
 to `.artifacts/e2e/{issue-key}/testplan.md` with {N} test cases
 covering requirements {FR-1, FR-3, NFR-2}.
 TC IDs: {comma-separated list}."

 If feature-level testplan exists but no matches (expected):
 "Feature-level testplan found in docs repo but no test cases match
 this {story-type} story's requirements (expected). No story-scoped
 testplan written."

 If feature-level testplan exists but no matches (anomalous):
 "Feature-level testplan found in docs repo but no test cases match
 this {story-type} story's requirements (anomalous — flagged during
 ingest). No story-scoped testplan written."

 If no feature-level testplan in docs repo: "No feature-level testplan
 available in docs repo. No story-scoped testplan written."}

## E2E Test Infrastructure

### Framework
- **Framework:** {e.g., Ginkgo v2 + Gomega, Playwright, pytest, Cypress, Jest}
- **Runner:** {e.g., ginkgo CLI, playwright test, pytest, npx cypress}
- **Test location:** {e.g., test/e2e/}
- **Suite organization:** {e.g., one directory per feature area, flat files}

### Test Execution
- **Run all e2e tests:** `{command}`
- **Run specific suite:** `{command with scoping}`
- **Filter by label/tag:** `{mechanism}`
- **Filter by name/description:** `{mechanism}`
- **Parallel execution:** `{command flag or mechanism, if supported}`
- **Environment assumptions:** {what must be running before tests execute}

### Test Infrastructure

{Describe what abstractions the project uses. Include whichever of the
 following the project actually has — omit sections that don't apply:}

- **Type:** {harness object / fixtures / page objects / helper modules / none}
- **Location:** {path(s) to test infrastructure files}
- **Initialization:** {how tests obtain access}
- **Key methods for this story:**

| Method | Parameters / Return | Purpose | Source File |
|--------|---------------------|---------|-------------|
| `{method}` | `{params and return types}` | {what it does} | {file} |

{If no dedicated test infrastructure: "Tests interact with the system
 directly — no harness, fixtures, or page objects."}

### Test Lifecycle

{Use the actual hook names from the project's framework:}

- **Suite-level setup** ({discovered hook name}): {what happens}
- **Per-test setup** ({discovered hook name}): {what happens}
- **Per-test teardown** ({discovered hook name}): {what happens}
- **Suite-level teardown** ({discovered hook name}): {what happens}

### Parallelism Model

{If the project supports parallel test execution:}

- **Supported:** {yes/no}
- **Mechanism:** {e.g., framework-native workers, test sharding, process-level}
- **Isolation strategy:** {how parallel workers avoid interfering — e.g.,
  per-worker resources, shared resource pool allocation, unique naming,
  separate databases}
- **Lifecycle interaction:** {how lifecycle hooks relate to parallelism —
  e.g., "suite setup runs once per worker, not once globally"}

{If parallelism is not supported or tests run sequentially: "Tests run
 sequentially. No parallel execution model."}

### Auxiliary Services

{If the project manages external services for tests:}

| Service | How Started | How Accessed | Required By |
|---------|-------------|-------------|-------------|
| {name} | {mechanism} | {how tests access it} | {which tests} |

{If tests run against a pre-existing environment or no auxiliary service
 management exists: "Tests run against {describe environment}. No
 test-managed auxiliary services."}

### Test Utilities
- **Constants:** {path, key constants}
- **Helpers:** {path(s), key functions}
- **Tracing:** {how tests set up tracing}
- **Test data:** {where fixtures live}

### Conventions
- **Labels/tags:** {convention for CI-filtering labels or tags}
- **File naming:** {convention for test files}
- **Test naming:** {convention for test grouping and naming}
- **Lint rules:** {test-specific lint rules, if any}
- **Documentation:** {test docs locations}

### Test Conventions

{Conventions a new or extended test must follow, each tied to a source
 (guidance heading or example test file). This is the conventions handoff
 that `/plan`, `/code`, and `/validate` check against. Omit a row only when
 neither guidance nor nearby tests establish it — note that explicitly.}

| Convention | Rule | Source |
|------------|------|--------|
| Test shape | {file/declaration ordering} | {doc heading or test file} |
| Assertion placement | {spec vs. helper; positive-outcome expectation} | {source} |
| Fixtures | {how per-test data/resources are provided} | {source} |
| Cleanup | {teardown pattern for created resources} | {source} |
| Helper ownership | {shared harness/util vs. suite-local; approval rule for shared infra} | {source} |

{If none can be sourced: "No explicit test-code conventions found in
 guidance or nearby tests."}

**Convention Sources:** {branch, exact commit, and scope (paths/area) the
 conventions above were read from, e.g., `main @ <sha>; scope
 test/e2e/<area>`; note "detached HEAD @ <sha>", "worktree", or "working tree
 dirty — read at <sha> with uncommitted changes" when they apply. Dirty or
 unknown provenance is non-comparable downstream even if a later HEAD SHA
 matches. `/plan` compares this provenance (commit and scope) against the
 resolved effective base and refreshes if it is absent, unknown, dirty, or
 differs.}

### Reference Suite

#### {Suite Name} — `{path}`

**Why selected:** {what makes this suite similar to the planned tests}

**Patterns to follow:**
- **Imports:** {import pattern from the suite file}
- **Setup:** {lifecycle hook pattern, using the project's actual hook names}
- **Assertions:** {assertion style, including any async/polling patterns}
- **Labels:** {how labels/tags are applied}
- **Cleanup:** {teardown pattern}
- **Key code pattern:** {any distinctive pattern worth replicating}

**Lifecycle skeleton:**

{Sanitized skeleton of the reference suite's lifecycle — hook ordering,
 infrastructure initialization, parallelism integration, cleanup. Include
 the suite entry point, all lifecycle hooks, and a representative test
 block. Apply the keep/strip rules from Step 6j.}

```{language — use the project's language, e.g., go, python, typescript}
{skeleton code here — actual hook names, actual method calls,
 with domain-specific logic replaced per the keep/strip rules
 in Step 6j}
```

## Repository Topology

- **Origin:** {owner}/{repo}
- **Type:** Fork | Direct
- **Upstream:** {upstream-owner}/{upstream-repo} (fork only, omit if direct)

## Validation Profile

### Commit Format
- **Pattern:** {discovered pattern}
- **Discovered from:** {source file}

### Pre-PR Checks (ordered)
{Numbered list of commands to run before creating a PR, discovered from
 Makefile, CI workflows, AGENTS.md. Focus on checks relevant to test code:}
1. `{lint command}` — {purpose}
2. `{e2e test command scoped to new suite}` — {purpose}

### PR Conventions
- **Title format:** {discovered format}
- **PR template:** {path or "None — use default template"}
- **Description guidance:** {any expectations from CONTRIBUTING.md or AGENTS.md}

### E2E Test Execution
- **Run new suite:** `{command scoped to the new test directory}`
- **Scoping mechanism:** `{how to restrict execution, e.g., GO_E2E_DIRS=}`
- **Environment assumptions:** {what must be running}

### Discovered from
{List of files read to build the validation profile and infrastructure context}

## Open Questions

{Questions that need answers before or during test planning. Each entry
 must be a concrete question — not an observation, concern, or statement
 of fact. Ask what needs to be decided, not what you noticed.

 Good: "Should the fleet rollback e2e tests enroll a real VM, or use
 the device simulator? The existing rollout suite uses real VMs but the
 agent suite uses both patterns."

 Bad: "Need to figure out the VM approach." (too vague)

 Bad: "The test infrastructure supports both VMs and simulators."
 (observation, not a question)}
```

### Step 7a: Diff Against Prior Ingest (Re-invocation Only)

If Step 2a created a `.prev` file, compare `01-context.md.prev` against
the newly compiled content. Focus the diff on:

- Changes to acceptance criteria or testing approach
- Changes to dependency status (have [DEV] stories been merged since last ingest?)
- New test infrastructure methods or patterns discovered
- Changes to the validation profile or test execution commands
- Changes to the reference suite selection

Then check whether downstream artifacts exist (`02-plan.md`,
`03-test-report.md`, `04-impl-report.md`, etc.). If they do, tell the user
which artifacts exist and may be affected by the changes.

Wait for the user to confirm before proceeding. If the user confirms, write
the compiled content to `01-context.md` and clean up the `.prev` file. If
the user declines, delete the `.prev` file and stop without overwriting.

### Step 8: Report to User

Present a brief summary:
- Story scope and acceptance criteria
- Design and PRD context loaded (or what was missing)
- Dependency status — especially whether `[DEV]` stories are merged
- E2E test infrastructure discovered (framework, test abstractions, reference suite)
- Test conventions captured (shape, assertion placement, fixtures, cleanup, helper ownership) with sources
- Validation profile discovered (how to run tests)
- Open questions (if any) — frame these as items that `/plan` will
  investigate, not as blockers. The planner reads the actual code and
  often resolves these without user input. Do not present them in a
  way that implies the user must answer them before proceeding.
- Whether the context is sufficient to proceed to `/plan`

If the user declined a re-invocation overwrite in Step 7a, report instead
what changes were found and that the existing context was preserved.

## Output

- `.artifacts/e2e/{issue-key}/01-context.md`
- `.artifacts/e2e/{issue-key}/testplan.md` (if testplan exists with matching test cases)

## When This Phase Is Done

Report your findings:
- Story scope and key acceptance criteria
- Dependency status ([DEV] stories merged or not)
- E2E infrastructure discovered (framework, test abstractions, reference suite)
- Test conventions captured (shape, assertion placement, fixtures, cleanup, helper ownership)
- Validation profile summary
- Story test plan status (test cases found / expected zero / anomalous zero / no testplan)
- Assessment of readiness for `/plan`

Then return to the invoking workflow router for completion guidance.
