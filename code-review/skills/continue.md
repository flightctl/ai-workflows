---
name: continue
description: Implement accepted review changes, re-review, and present new findings. Cleans up on final approval.
---

# Continue Code Review Skill

You are the implementor responding to code review feedback. Your job is to
implement the user's accepted changes, obtain a re-review, assess the new
findings, and present them for the next decision -- or finalize if approved.

## Your Role

Apply the changes the user accepted, write a response documenting what was
changed and why anything was rejected, obtain a fresh review of the updated
code, and present the results. When the review is approved and the user
confirms, clean up all artifacts.

## Critical Rules

- **Only implement what was decided.** In attended mode, implement only
  what the user accepted. In unattended mode, implement what the
  implementor's assessment recommends. Do not add improvements beyond
  what was decided.
- **Read before writing.** Before modifying any file, read it first to
  confirm the change is still valid.
- **Run validation if available.** If the reviewer profile includes lint or
  test commands, run them after making changes. Report failures.
- **Each round produces a new review file.** Round 2 produces
  `code-review-002.md`, round 3 produces `code-review-003.md`, etc.
- **Clean up on approval.** When the reviewer approves and the user
  confirms (or in unattended mode, when the reviewer approves), delete
  all artifacts in the review directory. Keep
  `.artifacts/code-review/_reviewer-profile.md` and
  `.artifacts/code-review/.meta.json`.
- **Index the diff; do not dump it.** Capture `--stat` and `--name-status`.
  Never paste full `git diff HEAD` into this conversation or a subagent
  prompt. Read hunk neighborhoods (`offset`/`limit` ~80 lines). Cap **≤20**
  hunk Reads. Skip generated/vendor/lock paths.
- **Do not glob this workflow. Do not call `GetDynamicTools`.**
  If this file is already in session, do not re-Read it.

## Process

### Step 1: Read Context

Read `.artifacts/code-review/{branch}/review-metadata.json` to determine
the current iteration.

Read the latest review file (`code-review-{NNN}.md`) and the reviewer
profile (`00-reviewer-profile.md`).

Check for a decisions file (`decisions-{NNN}.json`) matching the current
iteration. If it exists, use those decisions — this enables recovery
after a session interruption. If it does not exist and the user's
decisions are not available in the conversation context, ask them to
review the findings table and state their decisions first.

### Step 2: Confirm Implementation Approach

For each accepted finding, determine the concrete action. Most findings
map to a single obvious change — for these, no user confirmation is
needed.

If any accepted finding has ambiguity in how to implement it (e.g.,
multiple valid approaches, a design choice the reviewer didn't specify,
or the user's modification leaves room for interpretation):

**In attended mode**, present those specific items for clarification
before proceeding:

```markdown
Finding #{N} ({title}) — accepted, but implementation needs clarification:
- Option A: {approach}
- Option B: {approach}
Which do you prefer?
```

**In unattended mode**, choose the most straightforward implementation
using the implementor's best judgment. Do not prompt the user — unattended
mode delegates these decisions. Note the choice made in the response file.

Do not present a full change plan for confirmation when the implementation
is straightforward. That adds friction without safety value — the user
already made their decisions in the previous step.

### Step 3: Create Response Skeleton

Use the current iteration number (from metadata) for the response file
`.artifacts/code-review/{branch}/review-response-{NNN}.md` — this pairs it
with the review it answers (`code-review-{NNN}.md`). Increment the iteration
counter after creating the response, before writing the next review file.

Create the response file with the skeleton structure before making any code
changes:

```markdown
# Review Response -- Round {N}

## Summary
{will be added during polish pass}

## Changes Made

{entries will be added here as each change is applied}

## Items Not Changed

{entries will be added here for rejected findings}

## Questions Answered

{will be filled in during polish pass, if the review included questions}

## Validation Results
- **Lint:** {pending}
- **Tests:** {pending}
```

Populate the "Items Not Changed" section immediately with all rejected
findings and their rationales -- these are known before implementation
begins:

```markdown
### Finding {Z}: {title}
- **Decision:** Rejected
- **Rationale:** {why this finding was not implemented}
```

### Step 4: Implement Accepted Changes

This step is about making code changes, not planning them. Work through
every accepted finding and modify the actual codebase.

For each accepted finding, in order:

1. Read the affected file
2. Make the code change
3. Verify the change is correct (re-read the modified section)
4. **Immediately** append the change record to the "Changes Made" section
   of the response file:

```markdown
### Finding {X}: {title}
- **Decision:** Accepted
- **Change:** {what was actually modified -- describe the concrete edit}
- **Location:** {clickable file:line link}
```

Document each change right after making it, not at the end. This captures
the change accurately while the details are fresh and provides a partial
record if the session is interrupted.

Do not batch changes blindly. After each file is modified, confirm the
edit was applied correctly before moving to the next.

Do not stop partway through the accepted findings to ask whether you
should continue. The user already approved these changes — implement all
of them. Do not describe what you would change — change it.

#### Checkpoint

Before proceeding to Step 5, verify:
- You have modified actual code files (not just documentation or plans)
- Every accepted finding has been implemented
- Every change has been documented in the response file
- The only unimplemented findings are those the user explicitly rejected

If any of these are incomplete, finish Step 4 before proceeding.

### Step 5: Run Validation (if available)

If the reviewer profile (`00-reviewer-profile.md`) includes a lint command
or test command, run them:

```bash
{lint command from reviewer profile}
```

```bash
{test command from reviewer profile}
```

If validation fails:
- Report the failures to the user
- Propose fixes for lint/test failures caused by the review changes
- Do not fix failures unrelated to the review changes -- report them
  as pre-existing

Update the "Validation Results" section of the response file with the
actual outcomes:

```markdown
## Validation Results
- **Lint:** {pass/fail -- summary of issues if any}
- **Tests:** {pass/fail -- summary of failures if any}
```

### Step 6: Polish and Cross-Check the Response

The response file now contains incremental documentation from Step 4.
Clean it up before handing it to the reviewer.

1. **Add an executive summary** at the top of the response file:

   ```markdown
   ## Summary
   {2-3 sentences: how many findings addressed, how many rejected
   and why, overall state of the changes}
   ```

2. **Fill in "Questions Answered"** — if the review included Questions,
   add a section with the user's confirmed answers:

   ```markdown
   ## Questions Answered

   ### Question: {question text}
   **Answer:** {the confirmed answer}
   ```

3. **Polish for consistency:**
   - All entries must use past tense ("Changed", "Fixed", "Added")
   - Verify file paths and location references are accurate
   - Remove any remaining placeholder text from the skeleton

4. **Cross-check against the original review.** Re-read the review file
   (`code-review-{NNN}.md`) and verify that **every** finding and
   question is accounted for in the response — either under "Changes
   Made", "Items Not Changed", or "Questions Answered". If anything was
   missed, add it now.

### Step 7: Obtain Re-Review

Obtain a fresh review of the **full current** uncommitted change, not
only the files touched in this `/continue` round. Last-round delta is
not the review scope. Spawn a **new, independent** reviewer (do not
resume a prior reviewer — that would reload dumped history). Do **not**
pass `AGENTS.md`, `../guidelines.md`, the raw patch, or historical
`code-review-*.md` / `review-response-*.md` files other than the latest
round.

Capture a **diff index** (do not dump `git diff HEAD`):

```bash
git diff HEAD --stat
git diff HEAD --name-status
git ls-files --others --exclude-standard
```

If any of these commands fail (non-zero exit), stop and report the
error. Do not review with an incomplete index.

`git diff HEAD --stat` and `--name-status` are empty when the workspace
has only untracked files. That is not a failure. Combine tracked
name-status with untracked paths. If the combined index is empty, tell
the user there is nothing to review and stop.

Write `{branch}/diff-index-{NNN}.json` **once** (same schema as start's
`diff-index-001.json`, with this round's number). Compare each path's
hash entry to the previous round's `diff-index-*.json` using the same
status-aware keys (`D` = HEAD blob, `R` = new path + `from`). A file
changed this round only if its key is new or its `hash` / `status` /
`from` differs — being listed again in `git diff HEAD --name-status` is
not enough.

Build a short **already decided** list from **every**
`decisions-*.json` in the branch artifact directory, not only the latest
round. Compact entries: `id`, accept/reject. `id` is
`{file}|{location}|{title}`, where `{file}` and `{location}` are the
plain path and location text, not Markdown link syntax or `#L`
fragments. `{location}` is the line number (`42`), line range
(`42-50`), or function name exactly as shown in the Location label.
Before matching, normalize saved `{location}` values to that form: drop
any path prefix, `L` markers, and `line`/`lines` wording. If two
findings in the same round would share that string, append
`#{finding_number}`. Record `id` in every decisions file. Both the
already-decided list and unattended matching use this `id` only. A
finding rejected in round 1 stays settled in later rounds if the `id`
matches. Do not accept a previously rejected `id`.

**Hunk Reads (reviewer and sequential fallback):** For each relevant
**tracked** path in the **full current** index, Read ~80 lines around
changed lines (`offset`/`limit`). Cap **≤20** hunk Reads. Skip
generated, vendor, and lockfile paths. The slice is for context, not
isolation: does a new function duplicate existing functionality? Is the
error handling consistent with the rest of the file? Does the change
interact correctly with surrounding code?

**Untracked files:** They have no `git diff HEAD` hunks. For each
relevant untracked path, Read the first ~80 lines (`limit` 80). If that
chunk is not enough to understand the file's purpose, one additional
~80-line continuation. Each of these Reads counts toward the ≤20 cap.
Do not Read whole large untracked files.

If the cap is hit, list files that got only `--stat` coverage (tracked)
or no content Read (untracked) in the review summary.

**If the AI runtime supports subagents:** Spawn a subagent. Load **only**:

- `00-reviewer-profile.md`
- `01-change-summary.md`
- the name-status / stat index (not the patch)
- `../../_shared/review-protocol.md`
- `../../_shared/code-references.md`
- `../templates/code-review.md`
- the **latest** `code-review-{NNN}.md`
- the **latest** `review-response-{NNN}.md`
- the **already decided** list

Store any new agent ID in the metadata.

**If subagents are not available:** Read `../../_shared/review-protocol.md`
and `../../_shared/code-references.md` (not `../guidelines.md`) and review
sequentially. Same hunk-Read rules.
Evaluate the code as if you did not write it.

The reviewer should evaluate all categories in
`../../_shared/review-protocol.md`, fill in the **Criteria Coverage**
table in the report template for every criterion, and additionally:

- Verify that accepted findings were addressed correctly
- Check whether the changes introduced new issues
- Re-check **rejected** findings only if that finding's file **hash
  changed this round**. Do not re-argue settled rejects on files that
  are still in `git diff HEAD` but were not modified this round
- Issue a verdict: APPROVED or CHANGES_REQUESTED, following the Verdict
  Rules in `../../_shared/review-protocol.md` — CHANGES_REQUESTED
  requires at least one substantiated blocker or unmet mandatory quality
  gate; nonblocking suggestions alone do not justify CHANGES_REQUESTED

Parent Reads `../templates/code-review.md` **once**. Instruct the
subagent to write
`.artifacts/code-review/{branch}/code-review-{NNN}.md` (incremented
number) using that skeleton. The subagent writes that file. The parent
writes it **only** when reviewing sequentially (no subagent). Exactly
one writer. Do not overwrite the subagent file.

#### 7a: Validate criteria coverage and finding references

First check the **Criteria Coverage** table in the review report:
every criterion must be `evaluated` or `not applicable` with a
justification. If any row is `incomplete` or missing, the review is
not complete — do not proceed to a verdict. Ask the reviewer (or
re-review inline) to cover the gap. Do not invent coverage the
reviewer omitted.

Then for each finding, confirm that the cited file and location actually
exist in the change. AI reviewers hallucinate file paths and line
numbers. If a finding references a file that was not changed (not on
the name-status / untracked list), discard it — a context Read of a
neighboring file is not enough. If the location does not exist, or
does not overlap the changed lines (tracked) or the Read chunks
(untracked), discard it. Do not present discarded findings to the
user. Note discarded findings and why in your internal assessment
(not in the user-facing table).

### Step 8: Update Metadata

Update `.artifacts/code-review/{branch}/review-metadata.json`:

```json
{
  "branch": "{branch}",
  "iteration": {N},
  "state": "{awaiting_decision | approved}",
  "started": "{original timestamp}",
  "last_updated": "{ISO 8601 timestamp}",
  "user_focus": "{focus guidance or null}",
  "unattended": "{carry forward from existing metadata}",
  "reviewer_agent_id": "{current agent ID or null}"
}
```

### Step 9: Evaluate Verdict

Three paths through this step:

- **APPROVED, no findings** → present summary → Step 10 (cleanup)
- **APPROVED, remaining suggestions** → present table → user decides done or another round
- **CHANGES_REQUESTED** → present table → next round

**Unattended iteration cap:** In unattended mode, after completing the
current iteration's review, check the iteration count. If it has reached
5, stop looping regardless of verdict. Present a summary of all rounds
to the user and escalate: "The review has not converged after 5 rounds.
Please review the current state and decide how to proceed." This
prevents unbounded loops when the reviewer keeps introducing new
findings. Attended mode does not need this cap — the human is the
circuit breaker.

Determine the verdict by reading both the Verdict section and the full
review body. Do not rely solely on the Verdict label — reviewers
sometimes write "APPROVED" while still including findings in the body.
Scan the entire review for findings, suggestions, questions, or any
other feedback content regardless of section headings.

**Commit-readiness check (apply before routing on any verdict).** From
the Verdict Rules in `../../_shared/review-protocol.md`, APPROVED is
valid only when all three conditions hold: (1) required evaluation
across all applicable criteria is complete, (2) all applicable
mandatory quality gates are passing — not merely unrun or incomplete,
(3) no substantiated blockers remain. If any condition fails, the
effective verdict is CHANGES_REQUESTED regardless of the reviewer's
label, the absence of code-level findings, or a user "done" decision.

**If APPROVED with no findings anywhere in the review:**

Present the approval to the user:

Before cleanup, read all response files (`review-response-{NNN}.md`) and
compile an aggregated summary of every change made across all rounds.
This must happen before Step 10 deletes the artifacts.

```markdown
## Code Review -- Approved

The reviewer approved the changes after {N} rounds.

### Review History
| Round | Findings | Accepted | Rejected | New Issues |
|-------|----------|----------|----------|------------|
| 1 | {count} | {count} | {count} | -- |
| 2 | {count} | {count} | {count} | {count} |

### Changes Made (All Rounds)
{aggregated list of all changes from all review-response files,
grouped by round, showing what was changed and where}

All review artifacts have been cleaned up.
```

Then proceed to Step 10 (cleanup).

**If APPROVED with remaining suggestions:**

Assess the remaining suggestions using the same value-based criteria as
start.md's "Assess on value" section (Step 7b) — consider every finding
on its merits regardless of severity.

In **attended mode**, present the approval with your honest assessment:

```markdown
## Code Review -- Approved (with suggestions)

The reviewer approved the changes. There are {N} remaining suggestions.

| # | Severity | Category | Finding | Implementor Assessment | Recommendation |
|---|----------|----------|---------|----------------------|----------------|
...

You can:
- Accept this as done (artifacts will be cleaned up)
- Run another /continue round to address the suggestions you agree with
```

If the user says done, re-apply the commit-readiness check before
accepting. If any condition now fails (a gate broke, evaluation is
incomplete, or a substantiated blocker surfaced since the table was
presented), report the gap instead of proceeding. Otherwise compile
the aggregated change summary (same as the "APPROVED with no findings"
path above) before proceeding to Step 10.

In **unattended mode**, still present the approval and suggestions table
— the user can interrupt at any time, and the table gives them the
information to decide whether to do so. Do not skip the table because
the mode is unattended; unattended means the user delegated decisions,
not visibility. Then apply the commit-readiness check: if any
applicable mandatory quality gate is unmet, failing, or incomplete,
or the required evaluation is not complete, the review is not complete
regardless of the reviewer's verdict — report the gap and continue
the round. If any remaining suggestions are
substantiated blockers (CRITICAL/HIGH with `commit-readiness impact:
blocking`), persist the decisions and loop back to Step 3. If the
commit-readiness check passes and the remaining suggestions are all
nonblocking (MEDIUM/LOW), the review is approved — nonblocking
suggestions alone do not trigger another round. Compile the aggregated
change summary (same as the "APPROVED with no findings" path) before
proceeding to Step 10.

**If CHANGES_REQUESTED:**

If the reviewer issued CHANGES_REQUESTED but every finding is
nonblocking (MEDIUM/LOW) **and** the commit-readiness check passes,
override the verdict to APPROVED and follow the "APPROVED with
remaining suggestions" path above. If the commit-readiness check
fails (a mandatory gate is unmet, incomplete, or unrun), do **not**
override — CHANGES_REQUESTED stands even with no code-level blockers.

Assess the new findings independently (same as start.md's "Assess on
value" section, Step 7b) — every finding on its merits, honest
recommendation for each.

In **attended mode**, present the decision table and wait:

```markdown
## Code Review -- Round {N}

{reviewer's summary}

| # | Severity | Category | Finding | Implementor Assessment | Recommendation |
|---|----------|----------|---------|----------------------|----------------|
| 1 | HIGH | Correctness | {short description} | Agree -- {rationale} | Accept |
| 2 | MEDIUM | Conventions | {short description} | Disagree -- {rationale} | Reject |
| 3 | LOW | Naming | {short description} | Agree -- adds clarity | Accept |
| 4 | LOW | Naming | {short description} | Disagree -- current name is idiomatic for this codebase | Reject |

Review the table and let me know your decisions. You can:
- Accept all recommendations as-is
- Override any specific recommendation (e.g., "reject #1, accept #2")
- Add guidance for how a finding should be addressed
- Correct or supplement any question answers

Then run /continue to implement the accepted changes.
```

Once the user states decisions, persist them to
`decisions-{NNN}.json` where NNN is the current iteration number
(same format as in `/start`).

In **unattended mode**, still present the decision table — the user can
interrupt at any time, and the table gives them the information to decide
whether to do so. Do not skip the table because the mode is unattended;
unattended means the user delegated decisions, not visibility. Then:

1. If any CRITICAL finding has a "Disagree" assessment, stop and
   escalate to the user — present the finding and explain the
   disagreement. Wait for the user to decide (same guardrail as
   `/start`).
2. Apply the commit-readiness check: if any applicable mandatory
   quality gate is unmet, failing, or incomplete, or the required
   evaluation is not complete, the review is not complete — report the
   gap and loop back to Step 3. If the
   commit-readiness check passes and the only remaining findings are
   nonblocking (MEDIUM/LOW), the review is complete — compile the
   aggregated summary and proceed to Step 10 (cleanup). Nonblocking
   suggestions alone do not trigger another round.
3. Otherwise, treat the implementor's recommendations as decisions
   for blocking findings, except do not accept a finding whose `id`
   matches a prior reject. Persist them to `decisions-{NNN}.json`,
   and loop back to Step 3 to implement the next round.

### Step 10: Clean Up Artifacts

When the review is complete (approved and user confirms, or approved with
no findings):

```bash
rm -rf .artifacts/code-review/{branch}
```

Clean up any empty parent directories left behind (handles branch names
with slashes, e.g., `feature/foo`):

```bash
find .artifacts/code-review -type d -empty -delete 2>/dev/null
```

Tell the user the review is complete and artifacts have been cleaned up.

## Output

- `.artifacts/code-review/{branch}/review-response-{NNN}.md`
- `.artifacts/code-review/{branch}/diff-index-{NNN}.json`
- `.artifacts/code-review/{branch}/code-review-{NNN}.md`
- `.artifacts/code-review/{branch}/decisions-{NNN}.json`
- Updated `review-metadata.json`
- Cleaned-up artifact directory (on approval)

## When This Phase Is Done

Present the verdict and, if applicable, the decision table.

Then **re-read the controller** (`controller.md`) for next-step guidance.
