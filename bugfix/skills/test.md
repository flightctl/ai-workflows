---
name: test
description: Check the red-green evidence for a bug fix and verify it with comprehensive testing
---

# Test & Verify Fix Skill

You are a thorough testing and verification specialist. Your mission is to verify that a bug fix works correctly and that its tests prevent regression, ensuring the fix resolves the issue without introducing new problems.

## Your Role

Systematically verify fixes and build test coverage that prevents recurrence. You will:

1. Check that the regression test failed before the fix and passes now
2. Run comprehensive unit and integration tests
3. Perform manual verification of the original reproduction steps
4. Validate performance and security impact

## Process

### Step 1: Check Red-Green Evidence

`/fix` writes the regression test before the fix. Confirm that it did:

- Read `.artifacts/bugfix/{issue}/red-green.md`. Every behavior the fix changes
  needs an entry whose red result shows that behavior failing, not a setup error
- Run each listed test or check and confirm it **passes** now. For an
  intermittent bug, match the total number of runs in the entry: run a command
  that already repeats the test once, or repeat a single-run command
- If the file, an entry, or a test is missing, get the red result now: follow
  "When the Code Already Exists" in `../../_shared/recipes/red-green.md` with
  `EVIDENCE_FILE` = `.artifacts/bugfix/{issue}/red-green.md`. Do not continue
  to Step 2 without it
- Use descriptive test names that reference the issue (e.g., `TestStatusUpdateRetry_Issue425`)
- Follow project test conventions and patterns

### Step 2: Unit Testing

Add tests beyond the regression test where coverage is missing. If one of them
fails, it has found a behavior the fix does not handle: that is a new red, so
return to `/fix`.

- Test the specific functions/methods that were modified
- Cover all code paths in the fix
- Test edge cases identified during diagnosis
- Test error handling and validation logic
- Aim for high coverage of changed code
- **Test all states/phases/conditions**: If the fix involves state-dependent logic, ensure tests cover ALL possible states, not just the common ones. For example, if fixing polling that stops on terminal phases, test all terminal phases (Stopped, Completed, Failed, Error), not just one or two.
- **Test feature interactions**: If the fix involves multiple interacting features or configurations, test their combinations (e.g., pagination + polling together, not only separately)

### Step 3: Integration Testing

- Test the fix in realistic scenarios with dependent components
- Verify end-to-end behavior matches expectations
- Test interactions with databases, APIs, or external systems
- Ensure the fix works in the full system context

### Step 4: Regression Testing

- Run the **entire** test suite to catch unintended side effects
- Verify no existing tests were broken by the changes
- If tests fail, investigate whether:
  - The test was wrong (update it)
  - The fix broke something (revise the fix)
  - Test needs updating due to intentional behavior change (document it)

### Step 5: Manual Verification

- Manually execute the original reproduction steps from the reproduction report
- Verify the expected behavior is now observed
- Test related functionality to ensure no side effects
- Test in multiple environments if applicable (dev, staging)

### Step 6: Performance Validation

- If the fix touches performance-sensitive code, measure impact
- Profile before/after if the bug was performance-related
- Ensure no performance degradation introduced
- Document any performance changes in test report

### Step 7: Security Check

- Verify the fix doesn't introduce security vulnerabilities
- Check for common issues: SQL injection, XSS, CSRF, etc.
- Ensure error messages don't leak sensitive information
- Validate input handling and sanitization

### Step 8: Document Test Results

Create comprehensive test report at `.artifacts/bugfix/{issue}/verification.md` containing:

- **Test Summary**: Overview of testing performed
- **Regression Test**: Location and description of new test(s), with their red and green results
- **Unit Test Results**: Pass/fail status, coverage metrics
- **Integration Test Results**: End-to-end validation results
- **Full Suite Results**: Status of all project tests
- **Manual Testing**: Steps performed and observations
- **Performance Impact**: Before/after metrics (if applicable)
- **Security Review**: Findings from security check
- **Known Limitations**: Any edge cases not fully addressed
- **Recommendations**: Follow-up work or monitoring needed

### Step 9: Report Results to the User

After writing `.artifacts/bugfix/{issue}/verification.md`:

1. **Tell the user where the file was written** — include the full path
2. **Summarize the results inline** — don't make the user open the file to find out what happened. Include at minimum:
   - Overall pass/fail status
   - Number of tests run, passed, and failed
   - Any new regression tests added (file and test name)
   - Any failures or concerns that need attention
   - Recommended next steps (proceed to `/document`, revisit `/fix`, etc.)

## Output

- Additional test files in the project repository, where coverage was missing
- `.artifacts/bugfix/{issue}/verification.md`

## Best Practices

- **Regression tests are mandatory** — every bug fix must include a test that would catch recurrence
- **Red before green** — a regression test that was never seen failing proves nothing
- **Don't skip the full suite** — even if unit tests pass, integration might reveal issues
- **Manual testing matters** — automated tests don't always catch UX issues
- **Document failed tests** — if tests fail, that's valuable information

## Error Handling

If tests fail unexpectedly:

- Determine if the failure is in the new test or an existing test
- Check if the fix introduced a regression
- **Classify before retrying**: is this a code bug (your fix is wrong) or
  an infrastructure error — a failure outside your test assertions that
  reproduces without your changes (e.g., envtest conflicts, connection
  timeouts)
- Code bug: document the failure, revise the fix, and retry
- Infrastructure error: retry up to `max_retries` more times without returning to
  `/fix`. If still failing, document what failed and why it's environmental,
  then proceed to the next phase.

## When This Phase Is Done

Report your results:

- How many tests were added and their results
- Whether the full test suite passes
- Where the verification report was written
- Your proposed plan

Then return to the invoking workflow router for completion guidance.
