# Bug Fix Workflow

A systematic workflow for analyzing, fixing, and verifying software bugs. Guides developers through the complete bug resolution lifecycle from reproduction to release.

## Overview

This workflow provides a structured approach to fixing software bugs:

- **Systematic Process**: Structured methodology from reproduction to PR submission
- **Root Cause Focus**: Emphasizes understanding *why* bugs occur, not just *what* happens
- **Comprehensive Testing**: Ensures fixes work and prevents regression
- **Complete Documentation**: Creates all artifacts needed for release and future reference

## Phase Flow

```mermaid
graph TD
    start([start]) --> assess
    assess --> reproduce
    reproduce --> diagnose
    diagnose --> fix
    fix --> test
    test --> review
    review -->|fix inadequate| fix
    review -->|tests incomplete| test
    review -->|solid| document
    document --> pr
    pr --> feedback
    feedback --> feedback
```

## Directory Structure

```text
bugfix/
├── commands/             # Slash commands (thin wrappers → skills)
│   ├── start.md
│   ├── assess.md
│   ├── diagnose.md
│   ├── document.md
│   ├── fix.md
│   ├── pr.md
│   ├── reproduce.md
│   ├── review.md
│   ├── test.md
│   ├── feedback.md
│   └── unattended.md
├── skills/               # Detailed process definitions
│   ├── start.md
│   ├── assess.md
│   ├── completion.md
│   ├── controller.md
│   ├── diagnose.md
│   ├── dispatch.md
│   ├── document.md
│   ├── feedback.md
│   ├── fix.md
│   ├── pr.md
│   ├── reproduce.md
│   ├── review.md
│   ├── test.md
│   └── unattended.md
├── guidelines.md         # Principles, hard limits, safety, and quality rules
├── SKILL.md              # Entry point for the workflow
└── README.md             # This file
```

### How Commands and Skills Work Together

Each attended phase **command** is a thin wrapper that invokes
`skills/dispatch.md` with the requested phase. The dispatcher resolves a
project override, loads only that phase, and passes along the command arguments
and session context. It does not load the full controller for an explicit
command. `/unattended` continues to use its dedicated unattended flow.

`SKILL.md` routes to commands first: if the user invoked a specific command (e.g. `/unattended`, `/diagnose`), it reads the matching `commands/{command}.md`. Otherwise it falls through to the interactive controller flow.

The controller remains available for unqualified requests and legacy project
overrides whose exit guidance explicitly re-reads it. Explicit commands use
`skills/completion.md` as the authoritative next-step model without reloading
the controller after a built-in phase.

Routing `/feedback` through the dispatcher also gives it the same project-level
phase override support as the other attended commands.

Bugfix is the first workflow to use this demand-loaded dispatch pattern. Other
workflows continue to use controller-based command routing and can be migrated
in follow-up changes that account for their individual routing contracts.

## Workflow Phases

The Bug Fix Workflow follows this approach:

### Phase 0: Start (`/start`)

**Purpose**: Present the available workflow phases and help the user choose the right starting point.

- Show all available phases with descriptions and guidance on when to use each
- Ask the user what context they have (issue URL, error message, known root cause, etc.)
- Recommend the best starting phase based on their situation
- Wait for the user to select a phase before proceeding

**Output**: Phase overview and recommendation presented to the user (no files created).

**When to use**: When you want to see all options before diving in, or when you're unsure which phase to start with.

### Phase 1: Assess (`/assess`)

**Purpose**: Analytical bug assessment combining error signature extraction, recommendation taxonomy, source-code exploration, and duplicate/regression search.

- Gather the bug report (Jira URL, GitHub URL, or free text)
- Extract error signature (error type, code, message, component, symptoms, environment)
- Explore source code: trace error paths, identify affected files, check recent changes
- Assign recommendation (CLOSE, FIX_NOW, AUTO_FIX, BACKLOG, NEEDS_INFO, DUPLICATE, ESCALATE, WONT_FIX)
- Search for duplicates and regressions
- Identify gaps and open questions

**Output**: `.artifacts/bugfix/{issue}/assessment.md` + inline presentation.

**When to use**: When you have a bug report or issue URL and want a structured assessment before diving in.

### Phase 2: Reproduce (`/reproduce`)

**Purpose**: Systematically reproduce the bug and document observable behavior.

- Parse bug reports and extract key information
- Set up environment matching bug conditions
- Attempt reproduction with variations to understand boundaries
- Document minimal reproduction steps
- Create reproduction report with severity assessment

**Output**: `.artifacts/bugfix/{issue}/reproduction.md`

**When to use**: Start here if you have a bug report, an issue URL, or a symptom description.

### Phase 3: Diagnose (`/diagnose`)

**Purpose**: Perform root cause analysis and assess impact.

- Review reproduction report and understand failure conditions
- Analyze code paths and trace execution flow
- Examine git history and recent changes
- Form and test hypotheses about root cause
- Assess impact across the codebase
- Recommend fix approach

**Output**: `.artifacts/bugfix/{issue}/root-cause.md`

**When to use**: After successful reproduction, or skip here if you know the symptoms.

### Phase 4: Fix (`/fix`)

**Purpose**: Implement the bug fix following best practices.

- Review fix strategy from diagnosis phase
- Create feature branch (or use one if specified)
- Implement minimal code changes to fix the bug
- Address similar patterns identified in analysis
- Run linters and formatters
- Document implementation choices

**Output**: Modified code files + `.artifacts/bugfix/{issue}/implementation-notes.md`

**When to use**: After diagnosis phase, or jump here if you already know the root cause.

### Phase 5: Test (`/test`)

**Purpose**: Verify the fix with change-proportionate checks and meaningful regression coverage.

- Inspect the diff and select the smallest useful existing checks
- Add or extend regression tests when warranted and existing coverage is insufficient
- For docs/configuration or no testable code path, use applicable content, schema, lint, render, or consumer checks
- Run wider suites, integration, manual, or performance checks when risk, repository requirements, or an explicit request justify them; preserve required security and generation checks
- Reuse results while tested inputs and environment are unchanged; rerun only checks affected by edits
- Record results, justified skips, and relevant unavailable checks honestly

**Output**: New or extended tests when needed + `.artifacts/bugfix/{issue}/verification.md`

**When to use**: After implementing the fix.

### Phase 6: Review (`/review`) — Optional

**Purpose**: Critically evaluate the fix and its tests before proceeding.

- Re-read all evidence (reproduction report, root cause analysis, code changes, test results)
- Critique the fix: Does it address the root cause or just suppress the symptom?
- Critique the tests: Do they prove the bug is fixed, or do mocks hide real problems?
- Classify into a verdict and recommend next steps

**Verdicts**:

- **Fix is inadequate** → Recommend going back to `/fix` with specific guidance
- **Fix is adequate, tests are incomplete** → Provide instructions for what additional testing is needed (including manual steps for the user)
- **Fix and tests are solid** → Recommend proceeding to `/document` and `/pr`

**Output**: `.artifacts/bugfix/{issue}/review.md` + findings presented inline to the user.

**When to use**: After `/test`, especially for complex or high-risk fixes.

### Phase 7: Document (`/document`)

**Purpose**: Create complete documentation for the fix.

- Update issue/ticket with root cause and fix summary
- Create release notes entry
- Write CHANGELOG addition
- Update code comments with issue references
- Draft PR description

**Output**: `.artifacts/bugfix/{issue}/` containing issue updates, release notes, changelog entries, and PR description.

**When to use**: After testing is complete.

### Phase 8: PR (`/pr`)

**Purpose**: Create a pull request to submit the bug fix.

- Run pre-flight checks (authentication, remotes, git config)
- Ensure a fork exists and is configured as a remote
- Create a branch, stage changes, and commit with conventional format
- Push to fork and create a draft PR targeting upstream
- Handle common failures (no push access, no fork permission) with clear fallbacks

**Output**: A draft pull request URL (or manual creation instructions if automation fails).

**When to use**: After all prior phases are complete, or whenever you're ready to submit.

### Phase 9: Feedback (`/feedback`)

**Purpose**: Full review-feedback cycle on an existing PR.

- Gather review comments from the PR (both line-level and review-level)
- Recover context from prior session artifacts and read project conventions (AGENTS.md)
- Categorize feedback, propose responses, and obtain user approval
- Implement approved changes
- Run the shared validation gate (build, test, lint/format)
- Submit: self-review gate, commit, push, and post review replies (when code changes are approved; clarification-only rounds skip to reply posting)
- Repeatable: run again when new comments arrive

**Output**: Review replies posted on the PR + updated `.artifacts/bugfix/{issue}/session-context.md`. When code changes are approved: modified code files + pushed commit(s).

**When to use**: After a PR has been submitted and reviewers have left comments. Run again for each review round.

### Unattended (`/unattended`)

**Purpose**: Run the workflow autonomously from `/diagnose` through `/document` without human interaction.

- Designed for bots and CI pipelines
- Auto-advances between phases; skips `/assess` and `/reproduce`
- Supports optional `branch` and `max_retries` inputs
- Includes feedback loops: `/test` failures retry `/fix`, `/review` inadequacy retries `/fix`

**Output**: All phase artifacts in `.artifacts/bugfix/{issue}/` + code changes in the working tree.

**When to use**: When a bot or CI pipeline needs to diagnose and fix a bug end-to-end without interactive feedback.

## Getting Started

### Quick Start

1. **Run `/start`** to see all available phases and get a recommendation
2. **Or provide context directly**: Bug report URL, issue number, or symptom description
3. **Follow the phases** sequentially or jump to any phase based on your context

### Example Usage

#### Scenario 1: You have a bug report

```text
User: "Fix bug https://github.com/org/repo/issues/425 - session status updates failing"

Workflow: Starts with /assess for analytical assessment
→ /reproduce to confirm the bug
→ /diagnose to find root cause
→ /fix to implement solution
→ /test to verify fix
→ /document to create release notes
→ /pr to submit the fix
```

#### Scenario 2: You know the symptoms

```text
User: "Sessions are failing to update status in the operator"

Workflow: Jumps to /diagnose for root cause analysis
→ /fix to implement
→ /test to verify
→ /document
→ /pr
```

#### Scenario 3: You already know the fix

```text
User: "Missing retry logic in UpdateStatus call at operator/handlers/sessions.go:334"

Workflow: Jumps to /fix to implement
→ /test to verify
→ /document
→ /pr
```

### Prerequisites

- Access to the codebase where the bug exists
- Ability to run and test code locally or in an appropriate environment
- Git access for creating branches and reviewing history

## Artifacts Generated

All workflow artifacts are organized in the `.artifacts/bugfix/{issue}/` directory:

```text
.artifacts/bugfix/{issue}/
├── assessment.md             # Analytical bug assessment
├── reproduction.md           # Bug reproduction report
├── root-cause.md             # Root cause analysis
├── implementation-notes.md   # Implementation notes
├── verification.md           # Test results and verification
├── review.md                 # Review findings and verdict
├── issue-update.md           # Text for issue/ticket comment
├── release-notes.md          # Release notes entry
├── changelog-entry.md        # CHANGELOG addition
├── team-announcement.md      # Internal team communication
├── user-announcement.md      # Customer communication (optional)
├── pr-description.md         # Pull request description
└── session-context.md        # Cross-session context manifest (unattended + feedback)
```

## Best Practices

### Reproduction

- Take time to reproduce reliably — flaky reproduction leads to incomplete diagnosis
- Document even failed attempts — inability to reproduce is valuable information
- Create minimal reproduction steps that others can follow

### Diagnosis

- Understand the *why*, not just the *what*
- Document your reasoning process for future developers
- Use clickable `file:line` links when referencing code (e.g.,
  `[path/to/file.go:245](../../../path/to/file.go#L245)` in an artifact under
  `.artifacts/bugfix/{issue}/`)
- Consider similar patterns elsewhere in the codebase

### Implementation

- Keep fixes minimal — only change what's necessary
- Don't combine refactoring with bug fixes
- Avoid referencing issue numbers in code comments
- Consider backward compatibility

### Testing

- Add meaningful regression coverage when needed, not merely to change a test file
- Test new regression tests — verify they fail without the fix and pass with it
- Select checks proportionate to changed behavior and risk, honoring repository requirements
- Document skipped or unavailable checks without claiming they passed

### Documentation

- Be clear and specific for future developers
- Link issues, PRs, and commits for easy navigation
- Consider your audience (technical vs. user-facing)
- Don't skip this step — documentation is as important as code

## Behavioral Guidelines

The `guidelines.md` file defines engineering discipline, safety, and quality standards for bug fix sessions. Key points:

- **Confidence levels**: Every action is tagged High/Medium/Low confidence
- **Safety guardrails**: No direct commits to main, no force-push, no secret logging
- **Escalation criteria**: When to stop and request human guidance
- **Project respect**: The workflow adapts to the target project's conventions

See `guidelines.md` for full details.

### Environment-Specific Adjustments

- **Microservices**: Add service dependency analysis to Diagnose
- **Frontend**: Include browser testing in Test
- **Backend**: Add database migration checks to Fix
- **Infrastructure**: Include deployment validation in Test

## Troubleshooting

### "I can't reproduce the bug"

- Document what you tried and what was different
- Check environment differences (versions, config, data)
- Ask the reporter for more details
- Consider it may be fixed or non-reproducible

### "Multiple potential root causes"

- Document all hypotheses in `/diagnose`
- Test each systematically
- May need multiple fixes if multiple issues

### "Tests are failing after fix"

- Check if tests were wrong or your fix broke something
- Review test assumptions
- Consider if behavior change was intentional

### "Fix is too complex"

- Consider breaking into smaller fixes
- May indicate an underlying architectural issue
