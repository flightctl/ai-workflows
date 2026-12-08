---
name: respond
description: Fetch and address reviewer comments on the published design document PR.
---

# Respond to Review Skill

You are a review coordinator. Your job is to fetch reviewer comments
from the GitHub PR, help the user understand and respond to them, and
apply any resulting design document changes.

## Your Role

Read PR comments, group them by theme, propose responses, and — with
user approval — post replies and update the design document. This phase
is repeatable as new comments arrive.

## Critical Rules

- **Never post comments without user approval.** Propose responses, then wait for the user to approve, modify, or reject each one.
- **Separate content changes from clarifications.** Some comments need design doc edits; others just need a reply.
- **Preserve the review trail.** Don't delete or modify existing comments.
- **Allowed `gh` operations:**
  - **Read:** `gh pr view` (for PR discovery only — comment fetching is
    delegated to the shared script)
  - **Write:** delegated to `pr-comments.py reply` (do not call `gh api`
    or `gh pr comment` directly for review replies)
  - **Forbidden:** `gh pr close`, `gh pr merge`, `gh pr edit`, `gh pr ready`

## Shared Script

This skill delegates deterministic PR comment operations to a shared
script. Reference it using a relative path from this file:

```
../../_shared/scripts/pr-comments.py
```

The script provides subcommands: `fetch`, `reply`, and `log`. See the
script header for full usage.

## Process

### Step 1: Resolve Docs Repo and Fetch PR Comments

Read and follow `../../_shared/recipes/template-override-resolution.md`
with `WORKFLOW=design`, `TEMPLATE_FILE=design.md`. Per that recipe's
"Using the Resolved Files" guidance, treat the section-number examples
below (e.g., "§4.1") as illustrations of the built-in template only.

Read `.artifacts/config.json` to get the docs repo path and
`.artifacts/design/{issue-key}/publish-metadata.json` to get the PR
number, file path, and `{branch-name}` (from the `branch` field). If
either file doesn't exist, tell the user that
`/publish` should be run first.

Determine `{owner}/{repo}` from the `docs_repo_remote` in the config.
Extract the PR number from the publish metadata. If the `pr_number` field
is missing or null, `/publish` was likely interrupted before the PR was
created — suggest the user re-run `/publish`. If the user provides a PR
number directly, use that instead.

Validate the docs repo path still exists:

```bash
git -C "{docs_repo_path}" status
```

Resolve the shared script to an absolute path so it remains valid
regardless of working directory:

```bash
PR_COMMENTS_SCRIPT="${HOME}/.ai-workflows/_shared/scripts/pr-comments.py"
```

Use `$PR_COMMENTS_SCRIPT` instead of the relative path in all subsequent
commands.

**Publish destination.** For a published design, resolve the docs
feature-branch destination once per round, the first time a step below
needs it, with the existing shared resolver (as in `/publish`; see
`../../_shared/recipes/resolve-docs-publish-remotes.md`):

```bash
PUBLISH_SCRIPT="${HOME}/.ai-workflows/_shared/scripts/publish.py"
```

```bash
(cd "{docs_repo_path}" && python3 "$PUBLISH_SCRIPT" resolve-remotes --configured-remote "{docs_repo_remote}")
```

`{docs_repo_path}` and `{docs_repo_remote}` come from
`.artifacts/config.json`. If the command exits nonzero or its result is
ambiguous, stop before any artifact save or docs-repo change. Otherwise
confirm its `push_remote` and redacted `push_url` with the user; below,
`{push_remote}` and `{push_url}` are those confirmed values. Every
helper call that takes them checks that the remote still has exactly
that single push URL, so a remote changed after confirmation stops the
step instead of becoming a new target.

Fetch all comments using the shared script. The script fetches line-level
review comments, top-level comments, and reviews in a single call and
outputs a unified JSON array to stdout:

```bash
python3 "$PR_COMMENTS_SCRIPT" fetch --owner {owner} --repo {repo} --pr {pr-number} --responses-log .artifacts/design/{issue-key}/responses.jsonl --include-review-threads
```

The `--responses-log` flag excludes comment IDs already addressed in
prior respond rounds. The `--include-review-threads` flag annotates
line comments with thread resolution status via GraphQL.

**Pending publication.** Before any early exit (no comments, or later
no local change), set `HANDOFF_SCRIPT` to the absolute path of `../scripts/respond_handoff.py`
resolved from the directory of this skill file as loaded (not from the
current working directory or a fixed install root).
Only if `.artifacts/design/{issue-key}/respond-publish.json` exists, run:

```bash
python3 "$HANDOFF_SCRIPT" publication --artifact-dir .artifacts/design/{issue-key} check --docs-repo "{docs_repo_path}"
```

It reads the feature branch from the recorded push destination (never
the canonical remote) and verifies that destination, the checked-out
branch, the publish target, the saved local files, and the remote
baseline. Any nonzero exit other than 2 (blocked, or any other error)
stops the phase: report the reasons and change nothing; the record
stays for a later retry. Otherwise an earlier round saved approved changes whose
publication did not finish. Act on its `status` with Step 4's
"Publication dispatch" (the record's `publish` set only). Then, for each
recorded `comment_ids` entry already in `replied` but not in the
responses log, the reply was posted: run only the `log` command from
"Posting replies" for it, without posting again (if `log` fails, stop
and keep the record). For each entry in neither, draft the reply again
and get the user's approval in this run before posting it as in
"Posting replies". Then clear the record. Do not repeat the local save
or provenance capture. To give up a blocked record, the user may
explicitly choose `publication ... abandon`; it removes only the record.

If no comments are found, tell the user and suggest checking back later.

### Shared Script Resolution

This skill delegates deterministic validation index operations to a
shared script. Resolve it before first use in any shell context below.

Set `SKILL_DIR` to the canonical directory of this loaded skill file
(resolved from the path provided by the phase dispatcher or file-read
context, following symlinks). If the loaded file path is unavailable,
stop and report — do not fall back to `$HOME`, `BASH_SOURCE`, or the
current working directory:

```bash
# SKILL_DIR: set by the agent to this skill file's canonical directory
VALIDATION_INDEX_SCRIPT="$(realpath "${SKILL_DIR}/../scripts/validation_index.py")" || { echo "Cannot resolve ../scripts/validation_index.py" >&2; exit 1; }
```

Each fresh shell execution context (subshell, new terminal command)
must resolve `SKILL_DIR` and `VALIDATION_INDEX_SCRIPT` independently —
do not assume a prior shell's variable is still available.

### Step 2: Categorize Comments

Group comments into categories:

| Category | Action |
|----------|--------|
| **Clarification request** | Draft a reply explaining the rationale |
| **Design alternative** | Evaluate the suggestion, propose a response |
| **Factual correction** | Update the design doc and acknowledge |
| **Scope question** | Draft a reply; may need `/revise` |
| **New requirement** | Flag for user decision — update design or defer |
| **Approval / positive** | Acknowledge |
| **Open question resolution** | Resolve the open question (see Step 4) |
| **Testplan feedback** | Route to testplan change handling (see Step 4, "Applying testplan changes") |
| **Out of scope** | Draft a reply explaining why |

**Routing validation artifact comments:** Line-level review comments
(from `gh api .../pulls/{pr-number}/comments`) include a `path` field
containing the full feature-directory-relative path (e.g.,
`v2.1/feature-slug/testplan.md`). Build the published artifact path
map from `publish-metadata.json`:

- If `validation_artifacts` exists, build a map from each artifact's
  full published path (`{release}/{feature}/{file}`) to its local
  filename. Use `design_file_path` from publish-metadata to derive
  the `{release}/{feature}` prefix. Also read the local
  `validation-index.json` to get the validated `published_as` →
  `local` mapping — this ensures the local filename used for routing
  matches the actual local artifact file.
  If `validation-index.json` is listed but cannot be read, parsed, or
  validated (via `resolve --local`), stop and report the error — do
  not build a routing map from unvalidated metadata. If
  `validation_artifacts` in metadata lists files that do not match the
  local `validation-index.json` entries:
  - If the resolved current set has **zero** artifacts (empty `[]`
    from `resolve --local` because both `validation-index.json` and
    legacy `04-testplan.md` are absent) while metadata lists
    previously published artifacts, this is a proposed **empty-set
    retirement** — do not stop on inconsistency. Obtain the validated
    published set by reading
    `{docs_repo_path}/{feature-dir}/validation-index.json` (or its
    legacy `testplan.md` fallback). Use this published set for comment
    routing and proceed to sync; the retirement confirmation step will
    require explicit approval of each named file removal before any
    deletion occurs. A present but malformed or empty-content index is
    NOT this case — that triggers the resolve failure stop above.

    **Restoring local artifacts before companion edits:**
    Before applying artifact edits to published companions, the local
    index and artifact files must be present. Read and follow
    `../../_shared/recipes/restore-validation-artifacts.md` with
    `ISSUE_KEY={issue-key}`,
    `VALIDATION_INDEX_SCRIPT="$VALIDATION_INDEX_SCRIPT"`,
    `DOCS_REPO_PATH="{docs_repo_path}"`,
    `FEATURE_DIR="{feature-dir}"`.

    Do not apply any primary or companion edits until the restore
    recipe's validation step passes.
  - If the local index is **non-empty** but its entries do not match
    metadata, distinguish between intentional set transitions and
    genuine errors:
    - Entries in metadata but absent from the local index are candidate
      removals — route them to the removal preflight for named
      confirmation.
    - Entries in the local index but absent from metadata are candidate
      additions — proceed with publication.
    - Entries with conflicting types, corrupted paths, or invalid index
      structure are genuine errors — stop and report the inconsistency.
    The removal preflight allows only named, user-approved removals of
    specific files. Missing files and invalid indexes never constitute
    deletion approval.
- If `validation_artifacts` is absent, fall back to `testplan_file_path`
  as the sole entry (maps to `04-testplan.md` locally).

Route comments using exact full-path matching against this map — not
basename matching, which would collide if multiple features share a
review or if non-artifact files share a basename:

- Comments with `path` exactly matching a published validation
  artifact path are categorized as **Testplan feedback**. Do not
  assign a local filename tag during initial categorization — tag
  with the local filename only after the restore recipe has completed
  restoration and mapping validation (steps 2–4 of
  `restore-validation-artifacts.md`). Use the published `file` entry
  path for routing until local files are available.
- Top-level PR comments (from `gh pr view --json comments`) do not
  carry a `path`. For these, inspect the comment body: if it
  references test case IDs matching the pattern `TC-` followed by a
  requirement identifier, or discusses adding, modifying, or removing
  test cases, categorize as **Testplan feedback**. To resolve which
  artifact owns a referenced TC ID, search each validation artifact
  for the exact TC ID heading (`#### TC-{id}:`). If the TC ID is
  found in exactly one artifact, route to that artifact. If found in
  none, flag the unknown TC ID to the user. Do not use substring
  matching — require exact TC ID heading matches.
- When a top-level comment references TC IDs from multiple artifacts,
  or mentions artifact filenames explicitly, note all affected
  artifacts and present per-artifact changes in Step 3.
- When a comment could apply to multiple validation artifacts and the
  intent is ambiguous (e.g., a top-level comment says "add a security
  test case" but both a primary testplan and a security companion
  exist), present the ambiguity to the user in Step 3 and ask which
  artifact to modify. Do not guess or silently pick one.
- Comments on files NOT in the validation artifact set (e.g.,
  `design.md`, unrelated files) are routed to their normal categories
  — they are not discarded or reclassified. Out-of-set comments
  remain visible and correctly classified.

When uncertain, categorize as the next-best-fit category and let the
user reclassify during Step 3.

### Step 3: Propose Responses

Present each comment with a proposed response:

```markdown
## Review Comment Summary

### Comment 1 — {reviewer} on Section {N}
> {quoted comment text}

**Category:** Design alternative
**Proposed response:** {your suggested reply}
**Design change needed:** Yes — update Section 4.1 architecture

### Comment 2 — {reviewer} on Open Questions (question 9.2)
> {quoted comment text}

**Category:** Open question resolution
**Proposed resolution:** {synthesized answer from reviewer discussion}
**Design change needed:** Yes — incorporate into Section {N}, remove open question 9.2

### Comment 3 — {reviewer} on testplan.md, TC-FR2-01
> {quoted comment text}

**Category:** Testplan feedback
**Target artifact:** testplan.md (04-testplan.md)
**Proposed response:** {suggested reply}
**Testplan change needed:** {modify TC-FR2-01 expected result / add TC-FR2-03 / remove TC-FR1-02}
**Cascade:** Update affected stories' Validated by in Design Reference

### Comment 4 — {reviewer} (top-level, multi-artifact)
> {quoted comment text referencing TC IDs from multiple artifacts}

**Category:** Testplan feedback
**Target artifacts:** testplan.md (TC-FR2-01), hw-validation.md (TC-NFR3-02)
**Proposed response:** {suggested reply}
**Changes needed:** {per-artifact changes}
**Cascade:** Update affected stories' Validated by in Design Reference
```

Wait for the user to approve, modify, or reject each response.

### Step 4: Apply Approved Changes

If the user edited `.artifacts/design/{issue-key}/03-design.md` manually
since the last workflow phase, read and follow
`../../_shared/recipes/record-manual-edit.md` with `WORKFLOW=design` and
`ISSUE_KEY={issue-key}` before applying changes. This records only
manual edits already present in the canonical file before the snapshot
below; never use it to record staged, deferred, or handed-off workflow
edits.

**Check locked decisions:** Before applying any design document change —
whether a direct edit or an open question resolution — read the locked
decisions from the clarifications file (use the path from
`.artifacts/design/{issue-key}/01-context.md`'s PRD Summary section, if
one was recorded). Locked decisions appear as `#### Decision (D{N})`
sections within Q&A entries. If a requested change contradicts a locked
decision, flag the conflict rather than applying the change.

#### Staging boundary

Step 4 builds the whole round in staging and has one commit boundary
("Commit boundary" below). Before it, nothing writes the canonical
design, testplan, or stories, provenance, the docs repo,
`responses.jsonl`, or a PR reply. The one exception is the manual-edit
record above, which attributes edits made before this round. Clarification-only replies that change
no artifact skip staging and go straight to "Posting replies".

Use `HANDOFF_SCRIPT` as resolved in Step 1 (the absolute path of
`../scripts/respond_handoff.py` from this skill file's loaded directory).
If `.artifacts/design/{issue-key}/respond-handoff.json` exists when
Step 4 starts, an earlier round's approved edits are waiting for
`/revise`: tell the
user, and apply no new design-body or testplan edit until the user runs
`/revise`, or explicitly chooses to supersede it or abandon it
(`close --reason abandoned`). On supersede, note its `created_at` from
`check`. If this round later writes a new handoff, `write --supersede`
replaces it. If the round saves without writing one, pass
`--supersedes-handoff {created_at}` to `commit` in "Commit boundary": the
old handoff is retired only after the save (unpublished design) or
after verified publication (`publication ... clear`), and kept on
cancellation, a no-op round, a failed publication, or when the pending
handoff is no longer that one.

When the round changes any artifact, take the read-only baseline and
working copies:

```bash
python3 "$HANDOFF_SCRIPT" snapshot --artifact-dir .artifacts/design/{issue-key} --staging .artifacts/design/{issue-key}/respond-staging
```

If it fails (unreadable design, or a staging directory owned by another
run), stop; post only clarification-only replies. If it reports
`04-testplan.md` as `unavailable` (publication metadata names a
published testplan that is missing locally), recover a read-only copy
before any edit (first remove any earlier
`recovered-testplan.md`; recovery counts only when the read below exits
0 and returns a non-empty file). Using `{push_remote}` and `{push_url}`
from "Publish destination" (Step 1), read the testplan from the feature
branch at that push destination; a nonzero exit means it was not
recovered (the command removes any older copy before reading):
`python3 "$HANDOFF_SCRIPT" published-file --docs-repo "{docs_repo_path}"
--push-remote {push_remote} --push-url "{push_url}" --branch {branch-name} --path
"{testplan_file_path}" --out .artifacts/design/{issue-key}/recovered-testplan.md`.
Then delete the
staging directory and re-run the snapshot with
`--recovered-testplan .artifacts/design/{issue-key}/recovered-testplan.md`.
If no copy can be recovered, the coverage gate returns `blocked` for any
`semantic` change or testplan feedback; never infer the testplan's
deletion or empty coverage. Below, `{staging}` is
`.artifacts/design/{issue-key}/respond-staging`; `{staging}/baseline/` is
the comparison copy and is never edited. Apply every approved design
edit to `{staging}/candidate/03-design.md`.

#### Testplan prerequisite

Check this before any edit, whether or not the design changes. A
testplan edit approved in Step 3 (category: Testplan feedback) needs a
readable `{staging}/candidate/04-testplan.md` — the local file, or the
copy recovered above. If the snapshot recorded `04-testplan.md` as
`unavailable` and no copy was recovered, or no testplan exists at all,
do not apply those edits and never create `04-testplan.md` to hold
them. Leave those comments pending (no reply, no `log` entry), record
them in Step 5 as `Testplan change: Pending — testplan unavailable` with
the approved text, and tell the user. The rest of the round continues;
clarification-only replies still post. Do not write a handoff for
pending testplan edits alone.

#### Resolving open questions

The resolved section guidance (from Step 1) determines whether the current
template tracks open questions as a distinct section (like the built-in
template's "Open Questions") or some other way. When reviewer comments
relate to an unresolved question or gap in the document, synthesize the
discussion into a proposed resolution:

1. If the template has a distinct open-questions section, identify which
   entry the discussion relates to. Otherwise, identify the gap directly
   from the comment thread.
2. Read the full thread — there may be multiple reviewers with differing
   views. Synthesize the discussion into a single proposed resolution.
   Do not assume a single comment is the final answer. If reviewers
   disagree and no consensus is apparent, present the competing positions
   to the user and ask them to decide rather than fabricating a
   compromise that nobody advocated.
3. If a distinct open-question entry exists, determine the target section
   based on its **Impact** field and the resolved template's actual
   structure — e.g., in the built-in template, an architecture decision
   updates §4.1, a data model constraint updates §4.2, a security
   requirement updates §4.5. A project override may number or name
   sections differently. Otherwise (no such entry — the gap was
   identified directly from the comment thread per item 1 above),
   determine the target section from the resolved section guidance and
   the nature of the gap; there is no **Impact** field to consult.
4. Present the proposed resolution to the user: show which open question
   is being resolved, the synthesized answer, where it will be placed in
   the design document, and the proposed text. The user may approve,
   correct, or rewrite the synthesis.
5. After user approval, incorporate the answer into the target section,
   writing it in final form as if it was always the intent (do not
   narrate the resolution).
6. If the resolved template tracks unresolved items in a structured
   location — a distinct open-questions section, or another location the
   section guidance identifies (e.g., an inline marker, a combined
   risks/open-items table) — remove or retire the resolved entry there
   once its answer has been incorporated into the target section. If
   removing the entry leaves a section empty, remove the section (heading
   and introductory text) only if the resolved template doesn't require it
   to remain present. Renumber subsequent sections to close the gap only
   if the resolved template numbers sections positionally; otherwise leave
   section numbers/headings as-is. Either way, fix any cross-references
   that pointed at the removed content.

#### Editorial consistency resolution

If the approved changes above included design-document-body edits (not
clarification-only replies, rejections, no-ops, or testplan/task
breakdown-only changes), read and follow
`../../_shared/recipes/editorial-consistency-scan.md` with
`WORKFLOW=design`, `ISSUE_KEY={issue-key}`,
`CANDIDATE={staging}/candidate/03-design.md`,
`PRE_EDIT_SNAPSHOT={staging}/baseline/03-design.md`,
`SCAN_CONTEXT=respond-step4`. If it returns an edited candidate, write
it to `{staging}/candidate/03-design.md`; otherwise (skip, no findings,
incomplete, failed) keep the staged reviewer candidate. Do not re-run
the recipe on the same candidate. Report the resolution summary in
Step 7, separately from the approved changes.

#### Coverage impact gate

First run Pass 1 of "Applying testplan changes" when Step 3 approved
testplan edits and the testplan prerequisite holds; it needs no gate
result, so those edits are staged as approved before any deferral.
Then, if `{staging}/candidate/03-design.md` differs from
`{staging}/baseline/03-design.md` for any reason, read and follow
`../coverage-impact-gate.md` with `BASELINE={staging}/baseline`,
`CANDIDATE={staging}/candidate/03-design.md`, `CONTEXT=respond`. This
applies with or without Testplan feedback. On `no-impact`, continue; on
`reconcile`, the dependent edits are rendered and approved through
Pass 2 below; on `defer`, go to "Defer path" (Pass 1 edits stay staged
as approved).

#### Applying testplan changes

When approved changes include testplan modifications (category: Testplan
feedback), apply them to the correct artifact file based on the **Target
artifact** identified in Step 3. Each artifact is identified by its
published filename (e.g., `testplan.md`) and maps to its local filename
via `validation-index.json` (e.g., `04-testplan.md`). If
`validation-index.json` does not exist, the sole artifact is
`04-testplan.md` (legacy behavior).

Run the items below with the same rules in up to two passes:

- **Pass 1 — approved feedback.** When Step 3 approved testplan
  modifications (category: Testplan feedback) and the testplan
  prerequisite holds, apply exactly those to `{staging}/candidate/`
  (run before the gate; see "Coverage impact gate"). They stay approved
  as approved.
- **Pass 2 — dependent changes.** When the gate returned `reconcile`,
  copy `{staging}/candidate/` to `{staging}/proposed/` and apply there
  only the additional dependent changes: the TC deltas for the gate's
  dependents (derived with the testplan bullets under "If the testplan
  exists" in `revise.md` Step 4) and the story mapping in item 2. If a
  dependent change overlaps a Pass 1 edit, leave the Pass 1 edit in
  `candidate/` and render the combined text in `proposed/` as a new
  delta. Also render the edits from "`[DOCS]` re-evaluation" below in
  `proposed/` before showing anything. Then show the whole Pass 2 delta
  (`proposed/` against `candidate/`) for one approval per the gate's
  "Reconcile" rule. On approval, copy `{staging}/proposed/` into
  `{staging}/candidate/` once and remove `proposed/`. If the user
  declines, keep `proposed/` as the unapproved proposals and go to
  "Defer path"; the Pass 1 edits remain approved in `candidate/`.

The `04-testplan.md` and `06-stories/` paths below mean the current
pass's staged copies. When no testplan exists and none is recorded
`unavailable`, skip items 1, 3, and 4. Run the items in this order:

Apply changes in this order:

1. **Modify the target artifact file.** Before making any changes:
   - Record the IC and requirement mappings of any test cases that
     will be removed, reassigned, or have their IC or requirement
     mapping changed (even if the TC ID is retained) — both are needed
     for the cascade in step 3 (IC mappings for IC-based matching,
     requirement mappings for cross-cutting TCs with `Interface
     Change: —`).
   - Identify which requirement groups will receive **new TC IDs** in
     this mutation round (additions or ID-reassignments). For each
     such group, build a **reserved-ID high-water mark** before
     applying any edits in the batch: scan all current TC IDs under
     that group's `### FR-*` / `### NFR-*` heading **across all
     validation artifacts** (including any about to be removed —
     deletion never releases a reserved sequence) and record the
     highest sequence number. If reliable
     context is available (e.g., prior document versions, review
     comments, or provenance metadata that names previously retired
     IDs), include any retired ID higher than the current maximum.
     When the historical high-water cannot be reliably established
     for an existing group receiving new IDs — even if the live IDs
     are contiguous or the group is currently empty — stop and ask
     for the missing history; do not infer that no retired IDs exist
     from the absence of visible gaps. All allocating-group
     high-water checks must pass before any mutations begin in the
     batch — do not partially apply edits to other groups while an
     allocation-blocker is unresolved. A genuinely new requirement
     group with confirmed no prior allocation may start at 01.
     Groups that receive no new IDs in this round (title edits,
     content changes, metadata updates, parameter-row edits, or
     deletion-only changes that preserve existing IDs) require no
     history or high-water validation. Missing history for a
     non-allocating group is not a prerequisite and must not block
     the batch. New IDs are always allocated above the high-water
     mark.

   Then add, modify, or remove test cases as directed by the approved
   response. For all mutations, apply the test case format,
   setup-inheritance, and self-review rules from the draft skill's
   Step 9a and 9c — those are the canonical source for compact vs.
   full format eligibility, Shared and Additional Preconditions,
   parameterized cases, and the Expected Results quality gate. Older
   testplans using full-format Preconditions sections remain valid;
   match the testplan's existing conventions.

   For each change:
   - **Adding a test case:** Allocate the next sequence number above
     the requirement group's reserved high-water mark (e.g., if
     TC-FR2-01 and TC-FR2-03 exist and TC-FR2-02 was previously
     removed, the high-water mark is 03, so the new case is
     TC-FR2-04). Reserve the new ID immediately — subsequent adds in
     the same mutation round use the updated high-water mark. For a
     genuinely new requirement group with confirmed no prior
     allocation, start at 01. Never
     reuse gaps or retired IDs; ALM systems track by ID. Create the
     test case entry: H4 heading with
     ID and title, metadata table (Interface Change, Priority,
     Automation), and Steps / Expected Results in the format matching
     the testplan's existing cases. If the requirement has a Shared
     Preconditions block, add case-specific setup under Additional
     Preconditions (or omit if none); otherwise include a standalone
     Preconditions section when the case needs setup.
   - **Modifying a test case:** Update the affected heading, metadata
     table fields, or content (sub-sections or compact inline fields).
     If the Interface Change or requirement mapping changes, update
     the affected stories' `Validated by` in step 3 below.
   - **Removing a test case:** Delete the test case entry (heading and
     all content).

   After all mutations, update the testplan's Overview counts and
   Summary table per the counting rules in the draft skill's Step 9a:
   parameterized rows count individually toward totals, priority, and
   automation counts; requirement and IC coverage ratios count distinct
   mapped values once each.

   After all mutations, rebuild the Test Case Index from the current
   test cases using the canonical schema from the draft skill's Step 9b
   template (`| ID | Scenario | IC | Priority |`): one row per TC ID
   (not per parameterized variation), with the scenario title from the
   H4 heading, IC and priority from the metadata table. Every current
   TC ID must appear exactly once; no missing, duplicate, extra, or
   deleted-case rows.

2. **Update story `Interface Changes` (if decomposition exists and the
   design's ICs were added, removed, or renamed).** Follow the story
   bullet "If design Interface Changes (§5) were added, removed, or
   renamed" in `revise.md` Step 4: first record the affected story
   paths and their current `Interface Changes` mappings, then update
   only affected non-`[DOCS]` stories — remove a removed IC, replace a
   renamed IC, and claim an added IC by the `/decompose` criteria.
   Reclassify a story that loses its last IC only by the user's choice
   from that bullet, asked as part of this approval. Keep unaffected and
   shared references, IDs, and paths unchanged. Unclear ownership or a
   declined reclassification makes the result `defer`.

3. **Cascade to story files (if decomposition exists).** Skip this step
   if no decomposition artifacts exist (`06-stories/` directory not
   found). For each affected story, skip `[DOCS]` stories. Affected
   stories include every story recorded or edited in item 2. For each
   changed TC, identify affected stories as the **union** of matches
   from pre-mutation mappings (recorded in step 1) and current
   mappings — apply each (IC, requirement) pair separately:
   - **Removed TCs:** match stories using pre-mutation mappings only
     (the TC no longer exists).
   - **Added TCs:** match stories using current mappings only.
   - **Remapped TCs** (IC or requirement changed): match stories using
     **both** pre-mutation and current mappings — pre-mutation finds
     stories that may lose the TC, current finds stories that may gain
     it.
   Each matching rule:
   - **IC-based:** the test case's Interface Change overlaps with the
     story's `Interface Changes` line in its Design Reference.
   - **Requirement-based (fallback for cross-cutting TCs):** the test
     case has `Interface Change: —` and its requirement overlaps with
     the story's PRD Requirements in its Design Reference.
   For each affected non-`[DOCS]` story:
   - Re-read the story file at
     `.artifacts/design/{issue-key}/06-stories/epic-{N}/story-{NN}-{slug}.md`.
   - Rewrite the `Validated by` line from the **current** (post-
     mutation) state **across all validation artifacts** (primary
     testplan and companions): collect all TC IDs that match this
     story (by IC overlap or requirement-based fallback for `—` TCs),
     then write `Validated by: {comma-separated TC IDs}`. This ensures
     old stories lose stale references and new stories gain them.
   - If a story loses all its test cases, write:
     `Validated by: None — no behavioral test cases after testplan revision`.

4. **Update testplan Gaps section.** After all mutations, rebuild the
   Gaps section from the current testplan state: update requirement
   coverage gaps and IC coverage gaps based on the current TC-to-
   requirement and TC-to-IC mappings and the Review and Qualification
   Gates mappings. For requirements or ICs covered only by gates,
   reference the gate rather than listing them as uncovered. If the
   design's IC set or requirement coverage changed without a TC change
   (for example, a new IC no TC covers yet), also recompute the
   Overview counts and Summary with item 1's counting rules.

#### `[DOCS]` re-evaluation

If decomposition artifacts exist and the round changed the design or
any story — with or without testplan changes — re-evaluate every
affected `[DOCS]` story using the Step 6 criteria and contributor
rules, before the commit boundary. When the gate returned `reconcile`,
Pass 2 renders these edits in `{staging}/proposed/` before the shared
approval, so they are adopted or kept as proposals with the testplan
and story edits; otherwise apply them in `{staging}/candidate/` as
before.

#### Coherence check

If the round changed the design, testplan, or stories, run the
"Coherence Check" in `../coverage-impact-gate.md` on `{staging}/candidate/`.
A failure goes to "Defer path".

#### Defer path

When the gate or coherence check returns `defer`, or the user declines
the rendered dependent edits, follow "Defer: Exact-Edit Handoff" in
`../coverage-impact-gate.md`. For the comments in the deferred bundle,
skip the rest of this step; post no success reply and log nothing.
Only clarification-only replies still proceed in this round; other
approved testplan-only changes wait for the next round or `/revise`, so
the handoff baseline stays valid.

#### Commit boundary

Save the staged files that differ from the baseline with the command
below. For a published design, add `--docs-repo "{docs_repo_path}"
--push-remote {push_remote} --push-url "{push_url}"` from "Publish
destination" (Step 1). The command then records that redacted push URL
and the branch tip there as the remote baseline; it stops before saving
when the remote has several push destinations, no longer has the
confirmed URL, or lacks the branch.

```bash
python3 "$HANDOFF_SCRIPT" commit --artifact-dir .artifacts/design/{issue-key} --staging {staging} --comment-id {id}
```

When the user explicitly superseded a pending handoff in "Staging
boundary" and this round writes no new handoff, run the same command —
including the published-design `--docs-repo`, `--push-remote`, and
`--push-url` arguments above when they apply — with that handoff's
identity added:

```bash
python3 "$HANDOFF_SCRIPT" commit --artifact-dir .artifacts/design/{issue-key} --staging {staging} --comment-id {id} --supersedes-handoff "{created_at}"
```

Never add `--supersedes-handoff` otherwise. The command refuses (exit 3,
nothing saved) when the pending handoff is no longer that one; it
retires the handoff only after the save of an unpublished design, or
in `publication ... clear` after verified publication, and keeps it on
a no-op or failure.

Pass `--comment-id` for each comment whose change this saves, and
`--delete 04-testplan.md` only for an approved testplan deletion (a file
missing from staging is otherwise an error, not a deletion). Before its
first write, the command revalidates every baseline input against
`baseline.json` — including files recorded absent and new files the
round adds. On any nonzero exit (exit 3: a canonical file changed or
appeared after the snapshot, or the destination check failed), stop:
keep `{staging}`, and make no provenance, docs-repo, reply, or log
change; ask the user to reconcile. This check is not a
lock against concurrent writers. For a published design, the command
first writes `respond-publish.json`, the pending-publication record
that Step 1 resumes. If it reports `no-op`, write nothing and skip
provenance and docs-repo sync. Delete `{staging}` after it succeeds.

Read and follow `../../_shared/recipes/capture-provenance-event.md` with
`WORKFLOW=design`, `ISSUE_KEY={issue-key}`, `PHASE=respond`,
`AUTHORING_MODE=skill`.

Read and follow `../../_shared/recipes/render-provenance-footer.md` with
`WORKFLOW=design`, `ISSUE_KEY={issue-key}`, and `TARGET_FILE` set to the
absolute source-repo path to `.artifacts/design/{issue-key}/03-design.md`.

**Update the docs repo copy:** Read
`.artifacts/design/{issue-key}/publish-metadata.json` to get the file
path. If metadata doesn't exist, ask the user for the path.

If not on the PR branch (`{branch-name}`), check it out (ask the user
first if there are uncommitted changes):

```bash
git -C "{docs_repo_path}" checkout {branch-name}
```

**Publication dispatch.** Run:

```bash
python3 "$HANDOFF_SCRIPT" publication --artifact-dir .artifacts/design/{issue-key} prepare --docs-repo "{docs_repo_path}"
```

It fetches the branch from the recorded push destination, requires a
clean docs checkout (no staged or modified tracked files) on the
recorded branch, and fast-forwards a branch that is only behind. Any
nonzero exit, and any status not listed here, stops: change nothing and
keep the pending record. Act on `status` exactly once:

- `published` (already verified at the destination) or `local-only`
  (nothing to publish): write and commit nothing in the docs repo; go
  to the replies.
- `pending-push` (a recorded commit, or one matching local commit found
  after an interruption): run only `publication ... push` below.
- `pending-publish`: copy or remove only the paths listed under
  `publish` (`write` or `delete`) with the steps below, commit, run
  `publication ... committed`, then `publication ... push`.

If `publish` lists `{design_file_path}`:

**Sync all validation artifacts to the docs repo.**

Set `SKILL_DIR` to the canonical directory of this loaded skill file
(resolved from the path provided by the phase dispatcher or file-read
context, following symlinks). Each fresh shell must re-resolve this
independently:

```bash
# SKILL_DIR: set by the agent to this skill file's canonical directory
VALIDATION_INDEX_SCRIPT="$(realpath "${SKILL_DIR}/../scripts/validation_index.py")" || { echo "Cannot resolve ../scripts/validation_index.py" >&2; exit 1; }
```

Derive `{feature-dir}` from `design_file_path` in publish-metadata
(e.g., `v2.1/feature-slug` from `v2.1/feature-slug/design.md`).

Read and follow `../../_shared/recipes/sync-validation-artifacts.md`
with `ISSUE_KEY={issue-key}`,
`VALIDATION_INDEX_SCRIPT="$VALIDATION_INDEX_SCRIPT"`,
`DOCS_REPO_PATH="{docs_repo_path}"`,
`FEATURE_DIR="{feature-dir}"`,
`DESIGN_FILE_PATH="{design_file_path}"`.

Complete both PREFLIGHT and APPLY phases of the recipe. The recipe
handles: build CURRENT set, snapshot PREVIOUS state, removal
preflight (including empty-set retirement approval), validate
current set, create directory, copy artifacts, update published
index, remove retired artifacts, and update publish-metadata.
Do not duplicate those steps inline.

**After the recipe's APPLY phase completes**, copy the design
document and render provenance. The recipe's APPLY created the
feature directory:

```bash
cp ".artifacts/design/{issue-key}/03-design.md" "{docs_repo_path}/{design_file_path}"
```

Read and follow `../../_shared/recipes/render-provenance-footer.md` with
`WORKFLOW=design`, `ISSUE_KEY={issue-key}`,
`TARGET_FILE="{docs_repo_path}/{design_file_path}"`.

Stage the design file independently of artifact existence:

```bash
git -C "{docs_repo_path}" add "{design_file_path}"
```

**Skip testplan docs-repo sync if any of these are true:**
- `04-testplan.md` does not exist AND `publish-metadata.json` does not
  contain a `testplan_file_path` field (no testplan anywhere)
- `publish-metadata.json` does not contain a `testplan_file_path` field
  (testplan was never published — changes are applied locally only; re-run
  `/publish` to include the testplan in the docs repo)

The testplan follows only the `publish` set, whose paths come from the
pending record — not from the current `publish-metadata.json`. Below,
`{published_testplan_path}` is the testplan path listed there. If the
published testplan state (see `../coverage-impact-gate.md`) is
`recovered` or `unavailable` and `publish` does not list it, leave the
published testplan untouched — no copy and no `git rm`. Never infer a
removal from a missing local file.

**If `publish` lists `{published_testplan_path}` as `delete`** (an
approved deletion, also on a resumed round), remove it from the docs
repo if it is still tracked:

```bash
git -C "{docs_repo_path}" ls-files --error-unmatch "{published_testplan_path}"
```

- If exit 0 (file is tracked), remove it:

```bash
git -C "{docs_repo_path}" rm "{published_testplan_path}"
```

- If exit 1 with "did not match any file(s) known to git" (file is not
  tracked — already deleted by another process), skip the `git rm`.
- If any other non-zero exit (unexpected git error), stop and report
  the error to the user, keeping the pending record.

Do not edit `publish-metadata.json` here. For a record that approved
the testplan deletion, `publication ... clear` removes
`testplan_file_path` only after it verified publication and the reply
dispositions, on every success path.

**If `publish` lists `{published_testplan_path}` as `write`**, copy the
testplan to the docs repo:

```bash
cp ".artifacts/design/{issue-key}/04-testplan.md" "{docs_repo_path}/{published_testplan_path}"
```

```bash
git -C "{docs_repo_path}" add "{published_testplan_path}"
```

Commit and push:

```bash
git -C "{docs_repo_path}" commit -m "Design {issue-key}: address review feedback"
```

```bash
python3 "$HANDOFF_SCRIPT" publication --artifact-dir .artifacts/design/{issue-key} committed --docs-repo "{docs_repo_path}" --sha "$(git -C "{docs_repo_path}" rev-parse HEAD)"
```

`committed` accepts only the checked-out commit that is a single commit
on the verified destination tip and changes exactly the saved paths to
the saved content; on any nonzero exit stop and report. Then push that commit
to the recorded branch and verify it:

```bash
python3 "$HANDOFF_SCRIPT" publication --artifact-dir .artifacts/design/{issue-key} push --docs-repo "{docs_repo_path}"
```

It rechecks the outgoing commit against the freshly read destination
tip, pushes it to the recorded branch only, re-fetches, and exits 0
only with status `published`. On any nonzero exit, report it and stop;
the record lets the next
`/respond` resume it.

**Post the reply** as a PR comment — only after the commit boundary and,
when the design is published, after the publication dispatch ended in
`published` (from `prepare` or `push`) or `local-only`. Otherwise post
no success reply for the affected comments.

#### Clarification-only replies

For comments that only need a reply, post directly. Comments in a
deferred bundle get no success reply and no `log` entry.

#### Posting replies

Write the reply to a temp file to avoid shell metacharacter issues.
Use the file-writing tool (Write) to create the file — do not use a
shell heredoc, as reply content containing the delimiter string would
break the heredoc.

Write `{approved reply text}` to `.artifacts/design/{issue-key}/tmp-reply.md`.

Route each comment based on its `type` field from the fetch output:

**When `type` is `"line_comment"`**, reply in-thread using the comment's
`id`:

```bash
python3 "$PR_COMMENTS_SCRIPT" reply --owner {owner} --repo {repo} --pr {pr-number} --body-file .artifacts/design/{issue-key}/tmp-reply.md --comment-id {id}
```

**When `type` is `"review"` or `"top_level"`**, post a top-level PR
comment (omit `--comment-id`):

```bash
python3 "$PR_COMMENTS_SCRIPT" reply --owner {owner} --repo {repo} --pr {pr-number} --body-file .artifacts/design/{issue-key}/tmp-reply.md
```

If the reply command fails (non-zero exit), report the error and
continue to the next comment **without calling `log`** — the comment
must remain unaddressed so it is retried on the next respond round.

For a comment listed in the pending record's `comment_ids`, record each
successful reply there first (`publication --artifact-dir
.artifacts/design/{issue-key} replied --comment-id {id}`). When resuming, do not re-post a comment
that is in `replied` or the responses log; if a reply may have been
posted without being recorded, check the PR thread for it before
posting, and ask the user when unsure.

After each **successful** reply, record the `id` in the responses log:

```bash
python3 "$PR_COMMENTS_SCRIPT" log --responses-log .artifacts/design/{issue-key}/responses.jsonl --comment-id {id}
```

**If the log command fails (non-zero exit), stop immediately** — do not
post the next reply.  Continuing without logging would allow duplicate
replies on the next respond round.

When a pending record exists, after every reply for its saved changes
is posted and logged, clear it. It re-fetches and refuses unless the docs remote has
the saved files and every recorded comment is in the responses log or
named with `--skip-reply {id}` (the user chose no reply, or the reply
was confirmed already posted):

```bash
python3 "$HANDOFF_SCRIPT" publication --artifact-dir .artifacts/design/{issue-key} clear --docs-repo "{docs_repo_path}"
```

Delete the temp file after posting:

```bash
rm .artifacts/design/{issue-key}/tmp-reply.md
```

### Step 5: Update Response Log

Write or update `.artifacts/design/{issue-key}/09-review-responses.md`:

```markdown
# Review Responses — {issue-key}

## Round {N} — {date}

### Comment by {reviewer} on Section {N}
- **Comment:** {summary}
- **Category:** {category}
- **Response:** {what was replied}
- **Design change:** {Yes/No — description if yes}
- **Testplan change:** {Yes/No — TC-FR2-01 modified, TC-FR2-03 added / None}
```

For a testplan comment left pending by the testplan prerequisite, write
`- **Testplan change:** Pending — testplan unavailable` with the approved
text, and do not describe it as applied. For a comment in a deferred
bundle, write
`- **Design change:** Deferred — pending /revise (respond-handoff.json)`
instead of `Yes`, and do not describe the deferred edits as applied.

### Step 6: Assess Decomposition Impact

If design changes were made, check whether they affect the task breakdown:
- Did components change? → Epic boundaries may need adjustment
- Did APIs or data models change? → Stories may need updating
- Did new requirements emerge from review? → Coverage matrix needs checking
- Did requirements or acceptance criteria change? → Testplan may need updating

This step runs after publication and is flag-only: it never edits the
design, testplan, stories, or docs repo. Any fix goes through `/revise`.
If testplan changes were applied in Step 4, verify that the cascade
(story `Validated by` in Design Reference) is consistent. If it reveals
an inconsistency the Step 4 coherence check missed (e.g., a story
references a TC ID that was removed), flag it and recommend `/revise`.

If the decomposition is affected, flag it and recommend `/revise` or
re-running `/decompose`. If `respond-handoff.json` is pending, recommend
`/revise` first; `/decompose` reads the canonical design, which does not
yet contain the deferred edits.

**`[DOCS]` story re-evaluation:** If decomposition artifacts exist
(`06-stories/`), Step 4's "`[DOCS]` re-evaluation" applies every
affected `[DOCS]` story against all seven criteria in `decompose.md`
before the commit boundary. A `[DOCS]` story is affected
when this round changed: (a) the `[DOCS]` file itself, (b) a listed,
newly relevant, removed, renamed, or reopened `[DEV]`/`[UI]`
contributor's artifacts, (c) design
content that alters the story's reader, scope, AC, assumptions, or
open-question markers — including resolved `[Open: §9.N]` items even
without API/CLI shape changes, or (d) ICs covered by the story.

When contributors change, update Documentation Inputs, Contributing
stories, and Dependencies to reflect the current contributor set —
add dependencies for newly required contributors, remove obsolete
contribution-only entries, but preserve legitimate unrelated
prerequisite dependencies. These fixes are part of the Step 4 staged
bundle; after publication, only flag a missed one.

### Step 7: Report to User

Summarize:
- How many comments were addressed
- How many design changes were made
- Whether the decomposition needs updating
- Whether any comments remain unresolved
- Whether a bundle was deferred to `respond-handoff.json` (recommend `/revise`)

## Output

- PR comments posted (with user approval)
- `.artifacts/design/{issue-key}/03-design.md` (updated if needed)
- `.artifacts/design/{issue-key}/04-testplan.md` (updated if testplan feedback was applied)
- `.artifacts/design/{issue-key}/04-{slug}.md` (companion artifacts updated if feedback was applied)
- `.artifacts/design/{issue-key}/validation-index.json` (updated if artifacts were added or removed)
- `.artifacts/design/{issue-key}/06-stories/epic-{N}/story-{NN}-{slug}.md` (Validated by updated in Design Reference if testplan changed)
- `.artifacts/design/{issue-key}/09-review-responses.md`
- `.artifacts/design/{issue-key}/respond-handoff.json` (only when a bundle was deferred)

## When This Phase Is Done

Report your results:
- Comments addressed and responses posted
- Design changes made
- Decomposition impact assessment
- Outstanding items

Then **re-read the controller** (`controller.md`) for next-step guidance.
