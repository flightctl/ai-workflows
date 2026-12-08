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

If `.artifacts/prd/{issue-key}/publish-pending.json` exists, an earlier
`/revise` saved the PRD but did not finish publishing it: complete
"Unfinished publication" in Step 5 first, before any new revision.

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
draft is the returned content; keep it, and the recipe's applied-edit
record, in `03-prd-selected.md` and `03-prd-edits.json`, never over
`03-prd-staged.md`, which stays unchanged as the reviewed base. If the recipe returns the candidate
unchanged (no findings, all skipped, incomplete, or failed
validation), the selected draft is the working copy. If the recipe
file is unavailable, the selected draft is also the working copy. In all cases the full revised
PRD — with or without approved editorial changes — is the selected
draft; the pre-revision content on disk is never substituted.
Include the resolution summary in Step 6's presentation, separately
from the revision summary. If the phase stops before the Step 5 save,
keep `03-prd-staged.md`, `03-prd-pre-edit.md`, and any
`03-prd-selected.md` and `03-prd-edits.json`, and report them; Step 5
deletes them once the canonical PRD is saved.

Run the checks below on the selected draft (the Step 3 revision when
the recipe was not invoked), after any editorial edits, so a contradiction resolution cannot bypass them. If an
approved editorial edit causes a failed check, rebuild the draft by
replaying the recipe's applied-edit record, in its recorded order and
without the edits that cause the failure, onto `03-prd-staged.md` (the
Step 3 revision, which is the reviewed base the recipe read). Each
replayed `before` must match exactly once, at its recorded location, no
two replayed edits may
overlap, and an edit whose `before` depends on a dropped edit's output
cannot be replayed. If the record is missing or any replay fails or is
ambiguous, stop and ask the author; never guess which edits to keep.
Re-run all checks on the rebuilt draft and report the dropped edits.
If a contradiction or locked-decision conflict remains in the
final draft, stop and ask the user for explicit guidance; do not
save. Preserve requirement IDs, tombstones, and other valid edits.

After applying changes, verify:
- Check every internal reference in the selected draft (section
  numbers, requirement IDs, "see Section X") against its target. A
  retired ID inside a tombstone or removal history is history, not a
  broken reference. A break introduced by an approved editorial edit:
  present a fix for approval or roll that edit back with the rebuild
  rule above. A break caused by the approved Step 3 revision: present a
  fix for approval; never revert the requested change. If a break
  remains unresolved, stop before saving.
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

Once that overwrite succeeded, delete `03-prd-staged.md`,
`03-prd-pre-edit.md`, `03-prd-selected.md`, and `03-prd-edits.json`
(when present): the canonical PRD now holds the selected draft,
and nothing later in this step reapplies the revision. If the overwrite
failed, keep them and stop.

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
published yet, so the artifact update is sufficient (local-only).

Resolve the canonical repository and the feature-branch push
destination with the same shared resolver `/publish` uses
(`../../_shared/recipes/resolve-docs-publish-remotes.md`), before any
docs-repo checkout or write:

```bash
PUBLISH_SCRIPT="${HOME}/.ai-workflows/_shared/scripts/publish.py"
```

```bash
(cd "{docs_repo_path}" && python3 "$PUBLISH_SCRIPT" resolve-remotes --configured-remote "{docs_repo_remote}")
```

If it exits nonzero or is ambiguous, stop: the PRD is saved locally but
not published. Otherwise use its `upstream_repo`, `push_repo`,
`push_remote`, and redacted `push_url`. Read the existing docs PR — the
`pr_number` from `publish-metadata.json` — from the canonical repository
(read-only), and verify its head before touching the docs repo.
Resolve `RESUME_SCRIPT` to the absolute path of
`../scripts/publish_resume.py`, from the directory of this skill file as
loaded:

```bash
gh pr view {pr_number} --repo {upstream_repo} --json number,state,headRefName,headRepository,headRepositoryOwner > .artifacts/prd/{issue-key}/pr-head.json
```

```bash
python3 "$RESUME_SCRIPT" check-pr --artifact-dir .artifacts/prd/{issue-key} --pr-json .artifacts/prd/{issue-key}/pr-head.json --upstream-repo {upstream_repo} --push-repo {push_repo}
```

It accepts only an open PR with that number whose head is exactly
`{push_repo}` and `{branch-name}`. If `pr_number` is missing, the read
fails, or the check fails, stop without any docs-repo change: report
that the PRD is saved locally but not published. Never fall back to
another branch or fork with the same name. Confirm `push_remote` and
`push_url` with the user as that PR's branch destination.

Update the docs repo copy. All git operations use the docs repo path
from the config. Verify the working tree is clean:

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

Before copying, record the saved revision against that destination so
an interrupted publication can be finished exactly later:

```bash
python3 "$RESUME_SCRIPT" record --artifact-dir .artifacts/prd/{issue-key} --docs-repo "{docs_repo_path}" --push-remote {push_remote} --push-url "{push_url}" --pr-json .artifacts/prd/{issue-key}/pr-head.json --upstream-repo {upstream_repo} --push-repo {push_repo}
```

It re-checks the PR head, requires the docs repo to be clean and on
`{branch-name}`, checks that `{push_remote}` still has exactly the
confirmed push URL, reads the branch from that destination (never from
another remote's tracking ref), and fast-forwards a branch that is only
behind. It records the PR number, canonical and head repository, and
destination. If the resolver, PR check, or `record` fails, or the run
stopped earlier in this step, report that the PRD is saved locally but
not published, and offer to publish it by running this docs-repo update
again after the user confirms; never reapply the revision.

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
python3 "$RESUME_SCRIPT" push --artifact-dir .artifacts/prd/{issue-key} --docs-repo "{docs_repo_path}" --pr-json .artifacts/prd/{issue-key}/pr-head.json
```

```bash
python3 "$RESUME_SCRIPT" clear --artifact-dir .artifacts/prd/{issue-key} --docs-repo "{docs_repo_path}"
```

`push` re-checks the recorded PR head, sends only the one exact commit
of the saved PRD to `{branch-name}` at the recorded push destination,
and verifies it there. Delete `pr-head.json` after `clear`. If the commit or push
fails, report that the PRD is saved locally but not published; the
record lets the next run finish it.

**Unfinished publication.** When `publish-pending.json` exists, finish
that saved revision without re-running the revision, provenance
capture, or its approval. Resolve the config, metadata, and
`RESUME_SCRIPT` as above; do not re-resolve the destination — the
record pins the PR number, canonical and head repository, push remote,
and redacted push URL confirmed when it was created, and `status`,
`push`, and `clear` refuse if that remote now points elsewhere. Before
`push`, read the same PR again from the recorded canonical repository
into `pr-head.json` with the `gh pr view` command above; `push` refuses
unless it is still open with the recorded head repository and branch,
and then the user must reconcile. Then:

```bash
python3 "$RESUME_SCRIPT" status --artifact-dir .artifacts/prd/{issue-key} --docs-repo "{docs_repo_path}"
```

Act on its `status` once; any nonzero exit stops, keeping the record:

- `published`: run only `clear`.
- `pending-push` (one exact commit of the saved PRD): run `push`, then
  `clear`.
- `pending-commit` (only the exact saved PRD copy is changed): run the
  `git add` above and commit with the message `PRD {issue-key}: publish
  saved revision`, then `push` and `clear`.
- `pending-copy` (clean, nothing done yet): run the copy, footer render,
  and `git add` above, commit with that message, then `push` and
  `clear`.
- `blocked` (exit 3): report the listed reasons — for example a changed
  canonical PRD, another branch, a moved remote, a changed or missing
  push destination (including an older record without one), or other
  local changes — report that the PRD is saved locally but not
  published, and ask the author; change nothing.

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
