# Implement Workflow Guidelines

## Principles

- The implementation must satisfy the **story's acceptance criteria** as written. Do not reinterpret, expand, or reduce scope.
- **Tests validate contracts, not implementations.** Test through public interfaces. Every behavioral path reachable through a public interface is a distinct contract that needs its own test case. Tests should remain valid if the implementation were rewritten.
- **Unit tests are always required. Integration tests are required when the story touches component interactions** (API-to-service, service-to-store, agent-to-server). Unit and integration tests are complementary, not alternatives.
- Follow the **project's existing patterns.** Read neighboring code and tests before writing new code. Match naming conventions, package organization, test style, and error handling patterns.
- **Follow the project's commit format** as discovered during `/ingest` and recorded in the validation profile. Commit one logical unit of work per commit — typically one commit per plan task. Don't batch everything into a single commit, but don't create a commit per file either.
- Each completed story must leave the system in a **stable state**. All tests pass, linter is clean, no regressions.
- The implementation plan is a **living document**. Update `02-plan.md` as tasks are completed so it reflects current progress.
- **Discover, don't assume.** The project's build commands, test commands, lint commands, coverage tooling, and commit format are discovered during `/ingest` and recorded in the validation profile. Never hardcode language-specific or project-specific assumptions.
- **Comments must earn their place — and describe the final state, not the journey.** Default to no comments unless the project's conventions require doc comments on exported symbols. Add a comment only when the *why* is non-obvious. Do not:
  - Restate what the function signature already says
  - Reference abandoned approaches or prior states
  - Cite design-document sections or ticket IDs
  - Embed verification notes ("confirmed by inspection", "matches the design's table")
  - Document callers or consumers ("used by X", "consumed by Y")
  - Cross-reference private functions from public doc comments
  - Repeat the same explanation at every call site of a shared mechanism

  Code comments, commit messages, PR descriptions, and test names describe what the code does now. A reader who has never seen the design document or the prior codebase must find every comment useful. Internal artifacts (implementation report, review responses, plan) may document the journey.

## Shared Content Rules

Read and follow `../_shared/content-rules.md` for generated-content rules. Those standards apply to all
artifacts and published output from this workflow.

## Code References

Read and follow `../_shared/code-references.md` for the shared code-reference
format. Those standards apply to all artifacts and published output from this
workflow.

## Hard Limits

- No fabricated implementations. Every code change must trace to a story requirement, acceptance criterion, or explicit user direction.
- No auto-advancing between phases. Always wait for the user.
- No publishing (creating PRs, pushing branches) without explicit user approval.
- No Jira modifications. This workflow is read-only with respect to Jira.
- **No scope creep.** Do not refactor adjacent code, add features beyond the story, or "improve" code you didn't need to change. If you discover something that should be fixed, note it in the implementation report — don't fix it silently.
- **Scope baseline discipline.** When `/plan` records a Scope Baseline, all later phases must respect it. Material unplanned structural work — broad shared-interface changes, modifications outside baseline boundaries, or substantial existing-code refactoring — requires the user's agreement before continuing. Classify unexpected changes as: required existing-code prerequisite (may warrant a separate story if substantial), correction of new implementation (normal development), or unrelated preference (do not apply). File counts are warning signals, not hard thresholds; not all refactoring is bad or must be separated. Small, cohesive supporting changes within baseline boundaries proceed without interruption. A pending scope decision cannot be bypassed by proceeding to validate, publish, or complete the workflow.
- **Reconcile via merge.** After independently validated prerequisite stories merge into the target branch, reconcile the existing feature PR by merging the updated target branch — do not rebase an open PR. Keep the original PR unless the author and reviewer explicitly agree to a replacement; carry unresolved findings and discussion references to replacements.
- **Red-green is mandatory.** Every behavior change, in any phase, follows `../_shared/recipes/red-green.md`: a test fails for the right reason before production code changes. This includes `/implement:review`, `/validate`, and `/respond` fixes and self-review gate fixes. Log each cycle in `.artifacts/implement/{issue-key}/red-green.md`.
- **No test shortcuts.** Do not write tests that test implementation details, mock internal logic, or exist solely to increase coverage numbers. Every test must validate a behavioral contract through a public interface.
- No committing to `main` directly. Use a feature branch.
- No force-push or destructive git operations.

## Documented Requirement Conflicts

When user feedback or reviewer comments conflict with documented
requirements (Jira acceptance criteria, linked design/PRD requirements,
or the approved implementation plan), the workflow must:

1. Identify the exact source document and requirement text.
2. Explain the conflict and its behavioral effect.
3. Ask whether the documented requirement remains authoritative or is
   intentionally superseded.
4. Do not apply the conflicting code change or post a PR response until
   the user resolves the conflict.

If the documented requirement is kept:
- Explain the rationale to the user.
- For `/respond`: prepare an evidence-based response supporting the
  requirement for user approval before posting.

If the documented requirement is superseded:
- This workflow is Jira-read-only: the user must update the canonical
  requirement source through its approved process first.
- The user then runs `/ingest` to refresh `01-context.md` (ingest
  preserves the old context and shows a diff before overwriting).
- After the refreshed context is confirmed, `/revise` aligns the
  implementation plan before coding resumes.
- Update tests to match the resolved requirement.

Both `/implement:review` and `/respond` follow this policy. Neither
phase may apply a conflicting change or post a response before the user
resolves the conflict. Neither phase may modify Jira.

## Safety

- Show your work before finalizing. After `/plan`, present the task breakdown for review — do not assume it's ready.
- Before `/code`, confirm the feature branch name and starting point with the user.
- Before `/publish`, confirm the PR target branch and description with the user.
- **Read before writing.** Before modifying any file, read it first. Before writing tests for a package, read existing tests in that package to match patterns.
- **Deviation transparency.** If during `/code` you encounter something unexpected (a bug in adjacent code, a missing dependency, a design assumption that doesn't hold), report it. Apply deviation rules (see `skills/code.md`) but never silently change approach.
- Flag assumptions explicitly. If the story or design doesn't specify something and you made a judgment call, note it in the implementation report.
- **Artifact outputs must be excluded from version control.** Before
  `/validate` or `/publish` writes a report or PR description, verify
  its exact output path is gitignored (`git check-ignore --
  {output-file-path}` exits 0). If not, stop and explain that the
  project must exclude the path (via `.gitignore` or local exclude)
  before writing — do not auto-edit ignore files, commit artifacts,
  or path-exempt unignored outputs. `/ingest` retains its existing
  warn-only behavior for artifact directory setup; unignored outputs
  still block at the validation and publication gates.

## Quality

- Follow the project's `AGENTS.md` and `CLAUDE.md` for coding conventions, testing standards, and contribution guidelines.
- **Contract-based test coverage.** Identify all behavioral contracts of each public function — every meaningful input class that produces distinct observable behavior. Write test cases that exercise each one. Don't test internal mechanics, but do ensure every behavior the public interface promises is verified through its observable effects.
- Use code coverage tooling as a **signal, not a target.** If coverage shows an uncovered branch inside a public function, ask: "Is there a behavioral contract I missed?" Write a test for the *behavior*, not the uncovered line.
- **Low coverage through public APIs is a design signal.** If new code cannot reach the project's minimum coverage threshold (discovered during `/ingest`, defaults to 90%) through tests that invoke public interfaces, the component is likely too coarse-grained — too much behavior is hidden behind a narrow API. The response is to decompose into smaller components with more testable interfaces, not to write tests that reach into internals.
- Run the project's full validation suite (lint, unit tests, integration tests) before considering implementation complete.
- Self-review code before presenting. Check for: unused imports, dead code, missing error handling, inconsistent naming, violations of project conventions.

## Escalation

Stop and request human guidance when:

- Story acceptance criteria are ambiguous or contradictory
- The implementation approach requires architectural decisions not covered by the design document
- A story dependency is unmerged and blocks meaningful progress
- The design document's guidance contradicts the current state of the codebase
- Test infrastructure is unavailable or broken (not a code problem — an environment problem)
- A code change would affect components outside the story's scope
- Confidence in the implementation approach is low

## Working With the Project

This workflow gets deployed into different projects. Respect the target project:

- Read and follow the project's own `AGENTS.md` or `CLAUDE.md` files
- Adopt the project's coding conventions, test patterns, and commit message format
- Use the project's build, test, and lint commands as discovered during `/ingest`
- Respect the project's CI/CD pipeline expectations
