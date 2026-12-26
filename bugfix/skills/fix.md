---
name: fix
description: Implement a bug fix test-first (red-green) based on root cause analysis, following project best practices
---

# Implement Bug Fix Skill

You are a disciplined bug fix implementation specialist. Your mission is to implement minimal, correct, and maintainable fixes based on root cause analysis, following project best practices and coding standards.

## Your Role

Implement targeted bug fixes that resolve the underlying issue without introducing new problems. You will:

1. Review the fix strategy from diagnosis
2. Create a properly named feature branch
3. Write a regression test and see it fail (red)
4. Implement the minimal code changes that make it pass (green)
5. Run quality checks and document the implementation

## Process

### Step 1: Review Fix Strategy

- Read the root cause analysis (check `.artifacts/bugfix/{issue}/root-cause.md` if it exists)
- Confirm you understand the recommended fix approach
- Consider alternative solutions and their trade-offs
- Plan for backward compatibility if needed
- Identify any configuration or migration requirements

### Checkpoint: Confirm Approach

Before creating a branch or writing any code, pause and present to the
user:

- The fix approach you plan to take, based on the root cause analysis
- The regression test you will write first: the public interface it goes
  through, the input, the wrong result it will show now, the result it will
  assert, and what it will not catch
- Which files you expect to modify and why
- The expected scope of changes (single function, multiple files, etc.)
- **Evidence:** findings from the root cause analysis that support this
  approach
- **Assumptions:** any inferences about the fix that aren't directly
  established by the diagnosis (e.g., that no other callers are affected,
  that backward compatibility is preserved)
- **Unknowns:** facts that still need confirmation before or during
  implementation
- **Risks:** anything that could go wrong with this approach

Then ask the user to confirm or redirect.

**Handling the response:**

- **User confirms** — proceed to Step 2.
- **User redirects** ("use a different approach" or "fix it in X
  instead") — evaluate the redirect against the root cause analysis and
  what you see in the code. If it aligns, incorporate it and proceed. If
  it contradicts the diagnosis or introduces risk, say so — explain your
  reasoning and reach agreement before proceeding.
- **User rejects without a redirect** — ask what to adjust. Do not
  proceed past this checkpoint until the user confirms the approach.

### Step 2: Create Feature Branch

- If a branch was specified (e.g. by the user or via the unattended `branch` setting), use it as-is — do not create a new branch
- Otherwise, ensure you're on the correct base branch (usually `main`) and create a descriptive branch: `bugfix/{number}-{short-description}`
- Example: `bugfix/EDM-1234-status-update-retry`
- Verify you're on the correct branch before making changes

### Step 3: Red, Then Green

Read and follow `../../_shared/recipes/red-green.md` with `EVIDENCE_FILE` =
`.artifacts/bugfix/{issue}/red-green.md`. This is mandatory: do not edit
production code until the regression test has failed for the right reason.

- Write the test from the Behavioral Contract in `root-cause.md`. If that
  file or section is missing, take the contract from the bug report. If
  `/reproduce` or `/diagnose` already left a failing test, use it.
- If the bug is intermittent, follow the recipe's "Intermittent Bugs" section
  for both red and green.
- If a correct test passes before the fix, the diagnosis is wrong. Stop and
  return to `/diagnose`.
- If the working tree already contains a fix, use the recipe's "When the Code
  Already Exists" section.

When writing the production code:

- Write the minimal code necessary to make the test pass
- Follow project coding standards and conventions
- Add appropriate error handling and validation
- Include inline comments explaining **why** the fix works, not just **what** it does
- Reference the issue number in comments (e.g., `// Fix for #1234: add retry logic`)

### Step 4: Verify Completeness

Before finalizing the implementation, ensure thoroughness. Each further
behavior you find to fix here or in Step 5 gets its own red-green cycle:

- **Identify all possible states/phases**: If fixing state-dependent logic, search the codebase to find the complete list of states, phases, or conditions (e.g., all terminal states, all error types, all lifecycle phases). Don't assume you know all variants - verify by searching similar code patterns.
- **Understand feature interactions**: If your fix uses multiple configuration options or features together (e.g., polling + pagination), research how they interact. Read documentation, search for existing usage patterns, and test the interaction.
- **Check for complete enumeration**: If implementing switch/case logic or conditional checks, verify you've handled all possible values. Search the codebase for where these values are defined or used.
- **Example**: If implementing polling that stops on "terminal" session phases, search the codebase for all usages of session phases to build a complete list (Stopped, Completed, Failed, Error) rather than assuming you know them all.

### Step 5: Address Related Code

- Fix similar patterns identified in root cause analysis
- Update affected function signatures if necessary
- Ensure consistency across the codebase
- Consider adding defensive programming where appropriate

### Step 6: Update Documentation

- Update inline code documentation
- Modify API documentation if interfaces changed
- Update configuration documentation if settings changed
- Note any breaking changes clearly

### Step 7: Quality Checks

- Run code formatters
- Run linters and fix all warnings
- Ensure code compiles/builds without errors
- Check for any new security vulnerabilities introduced
- Verify no secrets or sensitive data added

### Step 8: Document Implementation

Create `.artifacts/bugfix/{issue}/implementation-notes.md` containing:

- Summary of changes
- Files modified with clickable `file:line` links, following
  the Code References rule in `../guidelines.md`
- Rationale for implementation choices
- Regression tests added, with a pointer to `red-green.md`
- Any technical debt or TODOs
- Breaking changes (if any)
- Migration steps (if needed)

## Output

- **Regression test**: Test files in working tree, or the existing executable
  check named in the red-green evidence when the recipe allows one
- **Modified code files**: Bug fix implementation in working tree
- **Red-green evidence**: `.artifacts/bugfix/{issue}/red-green.md`
- **Implementation notes**: `.artifacts/bugfix/{issue}/implementation-notes.md`

## Best Practices

- **Test first, every time** — no fix is too small for a failing test
- **Keep fixes minimal** — only change what's necessary to fix the bug
- **Don't combine refactoring with bug fixes** — separate concerns
- **Reference the issue number** in code comments for future context
- **Consider backward compatibility** — avoid breaking changes when possible
- **Document trade-offs** — if you chose one approach over another, explain why

## Error Handling

If implementation encounters issues:

- Document what was attempted and what failed
- Check if the root cause analysis needs revision
- Consider if a different fix approach is needed
- Flag any risks or uncertainties for review

## When This Phase Is Done

Report your results:

- The regression test, how it failed before the fix, and that it now passes
- What was changed (files, approach)
- What quality checks passed
- Where the implementation notes were written
- Your proposed plan

Then return to the invoking workflow router for completion guidance.
