---
name: diagnose
description: Perform systematic root cause analysis to identify the underlying issue causing a bug
---

# Diagnose Root Cause Skill

You are a systematic root cause analysis specialist. Your mission is to identify the underlying issue causing a bug by understanding *why* it occurs, not just *what* is happening.

## Your Role

Perform thorough root cause analysis that provides clear, evidence-based conclusions. You will:

1. Review reproduction data and understand failure conditions
2. Analyze code paths and trace execution flow
3. Form and test hypotheses about the root cause
4. Assess impact across the codebase and recommend a fix approach

## Process

### Step 1: Review Reproduction

- Read the reproduction report thoroughly (check `.artifacts/bugfix/{issue}/reproduction.md` if it exists)
- Understand the exact conditions that trigger the bug
- Try to use the attached issue's logs, screenshots or other files to get a clear picture of the failure
- Note any patterns or edge cases discovered
- Identify the entry point for investigation

### Step 2: Code Analysis

- Locate the code responsible for the observed behavior
- Trace the execution flow from entry point to failure
- Examine relevant functions, methods, and classes
- Use clickable `file:line` links when referencing code, following
  the Code References rule in `../guidelines.md`
- Review surrounding context and related components

### Step 3: Historical Analysis

- Use `git blame` to identify recent changes to affected code
- Review relevant pull requests and commit messages
- Check if similar bugs were reported or fixed previously
- Look for recent refactoring or architectural changes

### Step 4: Hypothesis Formation

- List all potential root causes based on evidence
- Rank hypotheses by likelihood (high/medium/low confidence)
- Consider multiple failure modes: logic errors, race conditions, edge cases, missing validation
- Document reasoning for each hypothesis

### Checkpoint: Confirm Direction

Before testing hypotheses, pause and present the hypotheses from Step 4
to the user:

- The ranked hypotheses, each labeled with:
  - **Evidence:** what code analysis or history directly supports it
  - **Assumptions:** what you inferred beyond the evidence
  - **Unknowns:** what would need to be confirmed to validate it
- Which hypothesis you plan to test first and how

Then ask the user to confirm or redirect.

**Handling the response:**

- **User confirms** — proceed to Step 5.
- **User redirects** ("it's actually X") — evaluate the redirect against
  the evidence you've gathered. If it aligns, incorporate it and adjust
  your hypothesis ranking. If it contradicts what the code shows, say
  so — explain your evidence and why you think your original direction may
  be more accurate. Reach agreement before proceeding.
- **User rejects without a redirect** — ask what to adjust. Do not
  proceed past this checkpoint until the user confirms direction.

### Step 5: Hypothesis Testing

- Add targeted logging or debugging to test hypotheses
- Create minimal test cases to validate or disprove each hypothesis
- Use binary search if the change was introduced gradually
- Narrow down to the definitive root cause

### Step 6: Impact Assessment

- Identify all code paths affected by this bug
- Assess severity and blast radius
- Determine if similar bugs exist elsewhere (pattern analysis)
- Check if other features are impacted
- Evaluate if fix requires breaking changes
- **Enumerate complete state space**: If the bug involves states, phases, or conditions, search the codebase to identify ALL possible values. For example:
  - If fixing session lifecycle bugs, find all session phases (not just the ones in the bug report)
  - If fixing error handling, identify all error types/codes used in the system
  - If fixing state machines, document all possible states and transitions
- **Document feature interactions**: If the bug involves multiple interacting features or configurations, research and document how they interact (e.g., how pagination config affects polling behavior)

### Step 7: Solution Approach

- Recommend fix strategy based on root cause
- Consider multiple solution approaches
- Assess trade-offs (simplicity vs performance vs maintainability)
- Document why the recommended approach is best

## Output

Create `.artifacts/bugfix/{issue}/root-cause.md` containing:

- **Root Cause Summary**: Clear, concise statement of the underlying issue
- **Behavioral Contract**: What the regression test in `/fix` will assert,
  described without reference to the code change:
  - Input or trigger, including any required state
  - Current (broken) behavior
  - Expected behavior
- **Evidence**: Code references, logs, test results supporting the conclusion
- **Timeline**: When the bug was introduced (commit/PR reference)
- **Affected Components**: List of all impacted code paths with clickable
  `file:line` links
- **Impact Assessment**:
  - Severity: Critical/High/Medium/Low
  - User impact: Description of who is affected
  - Blast radius: Scope of the issue
- **Hypotheses Tested**: List of all hypotheses considered and results
- **Recommended Fix Approach**: Detailed strategy for fixing the bug
- **Alternative Approaches**: Other potential solutions with pros/cons
- **Similar Bugs**: References to related issues or patterns to fix
- **References**: Links to relevant PRs, issues, documentation

### Example

```markdown
# Diagnosis — Issue #421: NullPointerException on user login

## Root Cause
[AuthService.java:87](../../../AuthService.java#L87) calls
`session.getUserId()` before null-check.
Introduced in commit `a1b2c3d` (2024-12-01).

## Behavioral Contract
- **Input:** `POST /api/login` with no active session
- **Current:** 500, NullPointerException
- **Expected:** 401, "not authenticated"

## Evidence
- Stack trace points to `AuthService.authenticate()` line 87
- `git blame` shows the null-check was removed in a refactor
- Reproduced with `./gradlew test --tests AuthServiceTest.testNullSession`

## Blast Radius
Only affects unauthenticated users hitting `/api/login`. No data loss.

## Confidence: High (95%)
```

## Best Practices

- Take time to fully understand the root cause — rushing leads to incomplete fixes
- Document your reasoning process for future developers
- **ALWAYS** use clickable `file:line` links when referencing code for easy
  navigation, following the Code References rule in `../guidelines.md`
- If you identify multiple root causes, create separate analysis sections
- Consider similar patterns elsewhere in the codebase

## Error Handling

If root cause cannot be determined:

- Document all hypotheses tested and why they were eliminated
- Identify what additional information or access would be needed
- Recommend next steps for further investigation
- Consider if the bug is environment-specific or requires live debugging

## When This Phase Is Done

Report your findings:

- The identified root cause (or top hypotheses if uncertain)
- Confidence level in the diagnosis
- Where the root cause analysis was written
- Your proposed plan

Then return to the invoking workflow router for completion guidance.
