# Code Review -- Round {round}

## Summary
{2-3 sentence overall assessment}

## Criteria Coverage

| Criterion | Status | Scope / Evidence |
|-----------|--------|------------------|
| Correctness | {evaluated &#124; not applicable &#124; incomplete} | {brief note} |
| Error handling | {evaluated &#124; not applicable &#124; incomplete} | {brief note} |
| Security | {evaluated &#124; not applicable &#124; incomplete} | {brief note} |
| Design | {evaluated &#124; not applicable &#124; incomplete} | {brief note} |
| Performance | {evaluated &#124; not applicable &#124; incomplete} | {brief note} |
| Naming and clarity | {evaluated &#124; not applicable &#124; incomplete} | {brief note} |
| Test coverage | {evaluated &#124; not applicable &#124; incomplete} | {brief note} |
| Project conventions | {evaluated &#124; not applicable &#124; incomplete} | {brief note} |

## Findings

Repeat the following block for each finding, incrementing
`{finding_number}` only. Do not change `{round}`.

### Finding {finding_number}: {short title}
- **File:** [{file path}]({artifact-relative file path})
- **Location:** [{line}, {start}-{end}, or function name]({artifact-relative file path}#L{start}-L{end})
- **Severity:** {CRITICAL | HIGH | MEDIUM | LOW}
- **Category:** {Correctness | Error handling | Security | Design |
  Performance | Naming and clarity | Test coverage | Project conventions}
- **Issue:** {what the problem is}
- **Evidence:** {what in the code, tests, or requirements substantiates
  the claim — for blockers: the concrete problem scenario or violated
  requirement, accounting for existing safeguards, and why it must be
  fixed before commit rather than as a follow-up; for suggestions: why
  the change is valuable but not required before commit}
- **Suggestion:** {concrete, actionable fix}
- **Commit-readiness impact:** {blocking | nonblocking}
  (CRITICAL/HIGH with substantiated evidence and demonstrated
  before-commit necessity → blocking; MEDIUM/LOW → nonblocking.
  A CRITICAL/HIGH lacking substantiation is discarded if unsupported
  or already handled; downgraded to nonblocking only if a validated,
  clearly useful concern remains.)

## Questions

Repeat the following block for each question. If there are no
questions, omit this section.

- **File:** [{file path}]({artifact-relative file path})
- **Location:** [{line}, {start}-{end}, or function name]({artifact-relative file path}#L{start}-L{end})
- **Question:** {what the reviewer wants to understand}

## Verdict
{APPROVED | CHANGES_REQUESTED}

{If APPROVED: brief statement of why the changes are ready.}
{If CHANGES_REQUESTED: summary of what needs attention.}
