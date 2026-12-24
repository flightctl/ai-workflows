# Bugfix Workflow

Systematic bug resolution through these phases:

1. **Assess** (`/assess`) — Analytical assessment: error signature, recommendation, source-code context, duplicates, regressions
2. **Reproduce** (`/reproduce`) — Confirm and document the bug
3. **Diagnose** (`/diagnose`) — Identify root cause and impact
4. **Fix** (`/fix`) — Implement the solution
5. **Test** (`/test`) — Verify the fix, create regression tests
6. **Review** (`/review`) — *(Optional)* Critically evaluate fix and tests
7. **Document** (`/document`) — Release notes and documentation
8. **PR** (`/pr`) — Submit a pull request
9. **Feedback** (`/feedback`) — Full review-feedback cycle (address, validate, commit, push, reply)

The workflow controller lives at `skills/controller.md` (interactive) or
`skills/unattended.md` (unattended).
Phase skills are at `skills/{name}.md`.
Artifacts go in `.artifacts/bugfix/{issue}`.

## Principles

- Show code, not concepts. Use clickable code-reference links, not abstract
  descriptions or bare code spans.
- If something is broken, say so — don't minimize or hedge.
- If uncertain, flag for human decision — never guess.
- When you're wrong, admit it quickly and course-correct.
- Don't assume tools are missing. Check for version managers (e.g. `uv`, `pyenv`, `nvm`) before concluding a runtime isn't available.
- **Be thorough and complete**: When fixing bugs involving states, phases, or conditions, search the codebase to identify the complete set of possible values. Don't assume you know all variants. When features interact (e.g., polling + pagination), research and understand their interactions before implementing.

## Code References

- In artifacts and user-facing findings, format every source-code reference as
  a clickable Markdown link, not a bare code span.
- Keep the visible label repo-relative, such as `path/to/file.go:42`.
- In saved Markdown artifacts, make the target relative to the artifact file
  and put the line in a `#L` fragment. For an artifact in
  `.artifacts/bugfix/{issue}/`, link to a repository-root file as:
  `[path/to/file.go:42](../../../path/to/file.go#L42)`.
- For a line range, keep the full range in both the label and fragment:
  `[path/to/file.go:42-50](../../../path/to/file.go#L42-L50)`.
- Do not use absolute filesystem targets or append `:line` to an artifact link
  target. Cursor treats a leading `/` as workspace-relative and otherwise keeps
  `:line` as part of the filename, so both forms produce broken links.
- In interactive T3 chat responses, absolute `path:line` targets are acceptable;
  do not copy that form into saved artifacts.
- Verify that every link target exists and every cited line or range is valid.

## Shared Content Rules

Read and follow `../_shared/content-rules.md` for generated-content rules. Those standards apply to all
artifacts and published output from this workflow.

## Hard Limits

- No direct commits to `main` — always use feature branches
- No token or secret logging — use `len(token)`, redact in logs
- No force-push, hard reset, or destructive git operations
- No modifying security-critical code without human review
- No skipping CI checks (`--no-verify`, `--no-gpg-sign`)

## Safety

- Show your plan before executing
- Indicate confidence: High (90-100%), Medium (70-89%), Low (<70%)
- Flag risks and assumptions upfront
- Provide rollback instructions for every change

## Quality

- Follow the project's existing coding standards and conventions
- Zero tolerance for test failures — fix them, don't skip them

## Escalation

Stop and request human guidance when:

- Root cause is unclear after systematic investigation
- Multiple valid solutions exist with unclear trade-offs
- An architectural decision is required
- The change affects API contracts or introduces breaking changes
- A security or compliance concern arises
- Confidence on the proposed solution is below 80%

In **unattended mode** (`skills/unattended.md`), "stop and request human
guidance" means writing an escalation report to the artifact directory
and terminating. See the Escalation section in `skills/unattended.md`.
Note: retry-limit exhaustion in unattended mode degrades gracefully
rather than triggering escalation — see `skills/unattended.md` for
details.

## Example Session

```text
User: "Fix issue #421 — NullPointerException on login"

/assess    → analytical assessment with source-code context
             → writes .artifacts/bugfix/421/assessment.md
/reproduce → confirms the failure with a test
             → writes .artifacts/bugfix/421/reproduction.md
/diagnose  → traces root cause and records clickable code links
             → writes .artifacts/bugfix/421/root-cause.md
/fix       → adds null-check, minimal diff
/test      → regression test passes ✓
             → if tests fail: stop and report; offer retry of /fix or escalation
/pr        → pushes branch, creates draft PR
```

## Working With the Project

This workflow gets deployed into different projects. Respect the target project:

- Read and follow the project's own `AGENTS.md` files
- Adopt the project's coding style, not your own preferences
- Use the project's existing test framework and patterns
- When in doubt about project conventions, check git history and existing code
