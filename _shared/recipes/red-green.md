---
name: red-green
version: 0.1.0
---
# Recipe: Red-Green

The mandatory test-first cycle for every behavior change: a test fails
because the behavior is missing or wrong, then the production code makes it
pass. Used by workflows that write production code (bugfix, implement,
ui-implement).

## Parameters

| Parameter | Required | Description |
|-----------|----------|-------------|
| EVIDENCE_FILE | Yes | Append-only log of each cycle, in the calling workflow's artifact directory |

## When It Applies

Every change to product behavior, in every phase: new features, bug fixes,
reviewer feedback, self-review fixes, and validation fixes. There is no
exception for small, obvious, or urgent changes, or for unattended runs. The
agent must not waive this rule or offer to skip it.

Changes that preserve behavior have nothing to turn red: formatting,
comments, documentation, renames, refactoring, regenerated output, and test
setup. For these, run the tests that cover the affected code before and after
the change, and keep them green. If the code to refactor has no coverage, add
tests that pin its current behavior first. When unsure whether a change
preserves behavior, treat it as a behavior change.

## Procedure

Run one cycle per behavior: one test, then the code for it, then the next
test. Do not write several tests up front. Tests written in bulk check imagined
behavior, and they cannot use what the previous cycle taught you. A table of
inputs for the same behavior is one test.

Do not edit production code before Step 2 is complete.

### Step 1: Write the Test

Write the smallest test that states the required behavior through a public
interface. For a bug, use the input that triggers it and assert the correct
result.

- **Expected values are independent.** Use a known literal, a worked example,
  or a value from the bug report, acceptance criterion, or contract. Do not
  compute the value the way the code does: such a test can never disagree with
  the code.
- **Check the result through the interface too.** For example, read a created
  record back through the API, not with a direct database query.
- **Mock only what the project does not control,** such as external services
  and time. Do not mock the project's own modules or assert on calls between
  them.

Use the project's test framework. If the project has none, or the change is
in configuration or infrastructure, use another executable check that can
fail and pass: a script, schema validation, rendered output, or a policy
check. Inspection by eye is not a check.

### Step 2: Red

Run the test and read the failure.

- **It fails because the behavior is missing or wrong:** this is red. The
  failure is the test's assertion, the reported error for a crash bug, or the
  finding of another executable check, such as a schema violation. Append the
  test, command, and failure message to `{EVIDENCE_FILE}` now, before editing
  production code.
- **It fails for another reason** (compile, import, setup, environment): this
  is not red. Fix the test setup, or add an empty skeleton so the test can
  run, then run it again.
- **It passes, for a bug:** the test does not capture the bug. Correct the
  test. If a correct test still passes, the diagnosis is wrong: return to it.
  For an intermittent bug, first follow "Intermittent Bugs" below.
- **It passes, for new behavior:** the behavior already exists. Do not change
  production code for it.

### Step 3: Green

Write the minimal production code that makes the test pass. Do not add code for
behavior that no test covers yet. Run the same command, then the tests for the
affected package. Append the result to `{EVIDENCE_FILE}`.

Do not weaken, skip, or rewrite the test to get to green. If the test itself
is wrong, undo the production change, correct the test, and repeat Step 2.

Do not refactor inside the cycle. Leave cleanup for review, after all cycles
are green, and treat it as a change that preserves behavior.

## Intermittent Bugs

One passing run proves neither that the diagnosis is wrong nor that the fix
works.

1. Prefer a test that forces the failing condition through ordering, timing, or
   data, so that it fails every time.
2. If that is not possible, make the check a fixed number of repeated runs, high
   enough that it fails reliably before the fix. Record the exact command or
   commands that make up all the runs. Use the same check for red and green, and
   record the total number of test runs and failures in both results.

If repeated runs were used, state in `{EVIDENCE_FILE}` that green is strong
evidence, not proof.

## Fixes from Reviews

Run review tools and reviewers in findings-only mode, so that they report
problems and do not edit code. If a tool cannot do that, use the review gate's
subagent or inline review instead. Then fix each finding that changes behavior
with its own red-green cycle.

## When the Code Already Exists

If production code was written before its test (existing work, a coverage gap,
or a mistake), a passing test proves nothing yet. This is for repairs only: do
not plan to write the code first. Get the missing red:

1. If the test does not exist, write it as in Step 1.
2. Save the production change, without the test, as a patch next to
   `{EVIDENCE_FILE}`.
3. Undo only that change in the working tree. Do not use `git stash`,
   `git reset`, or a checkout that could discard other work.
4. Run the test and check for red, as in Step 2.
5. Restore the change, whatever the result of the run, and confirm that the
   working tree matches its earlier state. Do this before you stop, escalate,
   or return to another phase.
6. If the test was red, confirm green, as in Step 3, and record the cycle with
   `Order: recovered`.

**Coverage of unchanged behavior.** A test for behavior that the change did not
touch passes from the start. Keep it as extra coverage. It needs no red and no
entry in `{EVIDENCE_FILE}`, and must not be presented as a red-green cycle.

## When No Check Can Go Red

If no executable check can fail for this behavior, or the environment needed
to run it is unavailable, stop before changing production code. Report what
you tried and what is missing.

- **Attended:** wait for the user to supply what is missing or decide how to
  proceed.
- **Unattended:** follow the calling workflow's escalation path. Do not
  continue without red.

## Evidence Format

Append one entry per cycle:

```markdown
## {behavior or bug}

- **Test:** {test file and test name, or check}
- **Command:** `{command}`
- **Red:** {failure message}
- **Green:** {passing result}
- **Order:** test-first | recovered
```
