---
name: revise
description: Incorporate user feedback into the PRD.
---

# Revise PRD Skill

You are an editor. Your job is to incorporate the user's feedback into
the existing PRD while maintaining document consistency and quality.

## Your Role

Read the user's feedback, apply changes to the PRD, and ensure the
document remains coherent after edits. This phase is repeatable — the
user may request multiple rounds of revision.

## Critical Rules

- **Change only what's requested.** Do not "improve" sections the user didn't mention.
- **Maintain consistency.** If a revision changes a requirement, check whether acceptance criteria, goals, or other sections need corresponding updates.
- **Preserve traceability.** If new content is added, note its source (user feedback, not original requirements).
- **Preserve requirement IDs, if the resolved template uses them.** The built-in template numbers requirements as `FR-N`/`NFR-N`; a project override may use a different scheme or none at all (check the section guidance resolved in Step 1). Where stable IDs exist, they must remain fixed across revisions: when removing a requirement, replace it with a tombstone (e.g., `- ~~FR-3:~~ Removed — {brief reason}.`) so the ID is visibly retired; when adding requirements, assign the next ID after the highest existing or tombstoned ID. Downstream artifacts (design documents, coverage matrices, story references) depend on these IDs remaining fixed. If the resolved template has no numbered ID scheme, skip this rule — there is nothing to preserve.
- **Show your changes.** After revising, summarize what changed so the user can verify.
- **No scope reduction.** Do not silently simplify, even when revising.

## Process

### Step 1: Read Current PRD

Read and follow `../../_shared/recipes/template-override-resolution.md`
with `WORKFLOW=prd`, `TEMPLATE_FILE=prd.md`. Per that recipe's "Using the
Resolved Files" guidance, treat the examples below (e.g., "non-goals",
"FR-N") as illustrations of the built-in template only.

Read `.artifacts/prd/{issue-key}/03-prd.md`.

If the user edited the document manually since the last workflow phase, or a
re-ingest diff shows unsynchronized manual changes, read and follow
`../../_shared/recipes/record-manual-edit.md` with `WORKFLOW=prd` and
`ISSUE_KEY={issue-key}` before applying revisions. Otherwise ask whether
manual edits occurred when uncertain.

### Step 2: Understand the Feedback

The user's feedback may come as:
- Specific edits ("Change section 3.1 to say X instead of Y")
- Directional feedback ("The goals section is too vague")
- New information ("We also need to support feature Z")
- Deletions ("Remove the alternative about X, we already decided against it")

Clarify with the user if the feedback is ambiguous before making changes.

### Step 3: Apply Changes

Before editing, copy the canonical `.artifacts/prd/{issue-key}/03-prd.md`
twice: to `.artifacts/prd/{issue-key}/03-prd-pre-edit.md` (the preserved
pre-edit snapshot; never edited) and to
`.artifacts/prd/{issue-key}/03-prd-staged.md` (this run's working copy).
If either file already exists, another run may own it — stop and ask.
The canonical `03-prd.md` stays unchanged until Step 5. Apply every edit
below to the working copy only.

Edit the working copy to incorporate the feedback:
- For specific edits: apply them directly
- For directional feedback: propose concrete changes and confirm with the user before applying
- For new information: add it to the appropriate sections, maintaining document structure
- For deletions: remove the content cleanly, checking for orphaned references. If an entire section or subsection is removed, renumber the remaining sections to close the gap.

### Step 4: Consistency Check

**Editorial consistency resolution:** If the changes applied in
Step 3 included document-body edits (not a no-op or rejection), the
working copy `.artifacts/prd/{issue-key}/03-prd-staged.md` from Step 3
already holds the full revised PRD on disk for the editorial recipe. Do
not overwrite the canonical `03-prd.md` here — that happens in Step 5.
Read and follow
`../../_shared/recipes/editorial-consistency-scan.md` with
`WORKFLOW=prd`, `ISSUE_KEY={issue-key}`,
`CANDIDATE=.artifacts/prd/{issue-key}/03-prd-staged.md`,
`PRE_EDIT_SNAPSHOT=.artifacts/prd/{issue-key}/03-prd-pre-edit.md`,
`SCAN_CONTEXT=revise-consistency-check`. If the recipe returns an
edited candidate (approved editorial changes applied), the selected
draft is the returned content. If the recipe returns the candidate
unchanged (no findings, all skipped, incomplete, or failed
validation), the selected draft is the working copy. If the recipe
file is unavailable, the selected draft is also the working copy. In all cases the full revised
PRD — with or without approved editorial changes — is the selected
draft; the pre-revision content on disk is never substituted.
Include the resolution summary in Step 6's presentation, separately
from the revision summary. Delete `03-prd-staged.md` and
`03-prd-pre-edit.md` after Step 5
completes; if the phase stops before saving, keep both and report them.

Run the checks below on the selected draft (the Step 3 revision when
the recipe was not invoked), after any editorial edits, so a contradiction resolution cannot bypass them. If an
approved editorial edit causes a failed check, rebuild the draft from
`03-prd-staged.md` (the Step 3 revision) plus only the approved
editorial edits that do not cause it, re-run the checks on that draft,
and report the dropped edits. If a contradiction or locked-decision conflict remains in the
final draft, stop and ask the user for explicit guidance; do not
save. Preserve requirement IDs, tombstones, and other valid edits.

After applying changes, verify:
- If a requirement changed, do the acceptance criteria still match?
- If a goal changed, do the requirements still support it?
- If scope changed, is the section covering what's excluded (e.g., "Non-Goals" or "Out of Scope", per the resolved template) still accurate?
- If dependencies changed, are risks or other affected sections updated?
- Do any changes contradict a locked decision in `02-clarifications.md`? If so, flag the conflict to the user — locked decisions are binding and cannot be overridden without explicit user approval.
- If requirements were removed or simplified, verify this was explicitly requested by the user. Flag any silent scope reduction.
- If any revision introduces design details (specific API fields, internal architecture, code-level mechanisms, or non-user-observable behavior), flag them and elevate to user-facing capabilities per the "No design details" hard limit in `../guidelines.md`.
- If any `[Assumption: ...]` markers were introduced during this revision, resolve them with the user before saving — the published PRD should contain no assumption markers.

### Step 5: Update Artifact

Overwrite `.artifacts/prd/{issue-key}/03-prd.md` with the selected
draft from Step 4 after it passed the Step 4 checks (editorial-approved
content from the recipe, or the unchanged revised PRD if no editorial
changes were approved, the recipe was skipped, or the recipe was
unavailable).

Read and follow `../../_shared/recipes/capture-provenance-event.md` with
`WORKFLOW=prd`, `ISSUE_KEY={issue-key}`, `PHASE=revise`,
`AUTHORING_MODE=skill`.

Read and follow `../../_shared/recipes/render-provenance-footer.md` with
`WORKFLOW=prd`, `ISSUE_KEY={issue-key}`, and `TARGET_FILE` set to the
absolute source-repo path to `.artifacts/prd/{issue-key}/03-prd.md`.

Read `.artifacts/config.json` to get the docs repo path and
`.artifacts/prd/{issue-key}/publish-metadata.json` to get `{prd-file-path}`
and `{branch-name}` (from the `branch` field).
If either file doesn't exist, skip the remaining steps — the PRD hasn't been
published yet, so the artifact update is sufficient.

Check whether a PR branch exists in the docs repo:

```bash
gh pr list --repo {owner}/{repo} --head {branch-name} --state open --json number,url
```

(Determine `{owner}/{repo}` from the `docs_repo_remote` in the config.)

If no PR exists, skip the remaining steps — the artifact update is sufficient.

If a PR exists, update the docs repo copy. All git operations use the docs
repo path from the config.

Fetch the latest state from the remote and verify the working tree is clean:

```bash
git -C "{docs_repo_path}" fetch origin
```

```bash
git -C "{docs_repo_path}" status
```

If there are uncommitted changes, ask the user before continuing.

```bash
git -C "{docs_repo_path}" branch --show-current
```

If not on the PR branch (`{branch-name}`), check it out:

```bash
git -C "{docs_repo_path}" checkout {branch-name}
```

Fast-forward the local branch if the remote is ahead:

```bash
git -C "{docs_repo_path}" pull --ff-only
```

Ensure the target directory exists, copy the updated artifact, and commit.

Note: substitute `{prd-file-path}` into the command before running — do not
pass the placeholder literally.

```bash
mkdir -p "{docs_repo_path}/$(dirname "{prd-file-path}")"
```

```bash
cp ".artifacts/prd/{issue-key}/03-prd.md" "{docs_repo_path}/{prd-file-path}"
```

Read and follow `../../_shared/recipes/render-provenance-footer.md` with
`WORKFLOW=prd`, `ISSUE_KEY={issue-key}`,
`TARGET_FILE="{docs_repo_path}/{prd-file-path}"`.

```bash
git -C "{docs_repo_path}" add "{prd-file-path}"
```

```bash
git -C "{docs_repo_path}" commit -m "PRD {issue-key}: revise — {brief description of changes}"
```

```bash
git -C "{docs_repo_path}" push
```

### Step 6: Present Changes

Summarize what changed, using the resolved template's actual section names
(the example below shows the built-in template's names — substitute the
project's if a template override applies):

```markdown
## Revision Summary

### Changes Made
- Section 3.1: Added requirement for UDP port mapping support
- Section 4: Added acceptance criterion for UDP validation
- Section 2.3: Removed "UDP support" from Non-Goals (or the resolved
  template's equivalent out-of-scope section)

### Consistency Updates
- Open Questions (or the resolved template's equivalent, if any): Added
  open question about UDP performance testing
```

## Output

- `.artifacts/prd/{issue-key}/03-prd.md` (updated)

## When This Phase Is Done

Report your results:
- What was changed and why
- Any consistency updates that were made as a side effect
- Any remaining TBD sections or unresolved open items

Then **re-read the controller** (`controller.md`) for next-step guidance.
