# Sync Helper Usage Reference

This reference documents the deterministic Python helper used by the
`/sync` phase.  Read this file in full **before** the first helper
operation in any sync run.

## Helper Discovery

The helper script lives at `scripts/sync_helper.py` under the design
package root.  From the built-in phase file `skills/sync.md`, it is at
`../scripts/sync_helper.py` — two directories up, then into `scripts/`.

To resolve the helper, record the absolute path of the **built-in**
`design/skills/sync.md` that you are reading — not `design/SKILL.md`
(which has a different directory depth) and not a project-level phase
override — and derive the helper from it:

```bash
BUILTIN_SYNC='<absolute path of the loaded built-in design/skills/sync.md>'
SYNC_HELPER="$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve().parents[1] / "scripts" / "sync_helper.py")' "$BUILTIN_SYNC")"
```

`Path.resolve()` follows symlinks, so this works for both the default
`~/.ai-workflows` install and a direct symlink from
`.claude/skills/design` to an arbitrary clone location (even without
`~/.ai-workflows`).  If a project-level phase override provides a
replacement `skills/sync.md`, the helper still comes from the built-in
package — always use the built-in source path, not the override path.

The helper **never contacts Jira** and **never mutates external state**.
It reads and writes only local artifact files and the sync manifest.
All Jira API calls, user approvals, and error-handling decisions remain
your responsibility.

## Subcommands

| Subcommand | Purpose |
|------------|---------|
| `detect-changes <artifacts-dir>` | Compare files against manifest; output JSON change plan |
| `prepare <file> <manifest> --type epic\|story [options]` | Read file once; return hash + rendered description (snapshot-consistent) |
| `resolve-refs <manifest-path> <text>` | Replace local refs (Story 1.01, Epic 1) with Jira keys |
| `render-description <file> <manifest> --type epic\|story [options]` | Render Jira-ready description with resolved refs |
| `update-manifest <manifest> --operation create\|update\|close --file <f> --jira-key <K> --content-hash <H> [--item-type epic\|story] [--epic-file <E>] [options]` | Record one successful Jira operation (`--epic-file` required for stories) |
| `compute-hash <file>` | Print SHA-256 of file content |
| `plan-creation-order <artifacts-dir>` | Plan dependency-first creation order for new stories; output JSON with `ordered`, `blocked`, `errors`, `satisfied_keys`. Exit 0 if plan is valid; exit 1 if `errors` is non-empty (JSON is still printed). Fatal I/O or manifest errors also exit 1 but print only to stderr with no JSON. |
| `check-ref-availability <artifacts-dir> <story-qid>...` | Check whether stories' referenced stories/epics have Jira keys; output JSON with `ready` and `blocked` lists. Exit 0 if all stories are ready; exit 1 if any story is blocked (JSON is still printed). Fatal manifest/I/O errors also exit 1 with stderr only and no JSON. |
| `compute-cascade-closures <artifacts-dir> [--close-orphans]` | Compute cascade child closures for parent epic closures (Step 3 preview). Output JSON with `cascades` list: manifest-active children under closing parents not already individually categorized as removed. Add `--close-orphans` when user selected option (a) for orphans in Step 1. |
| `validate-value-contracts <artifacts-dir>` | Check every active epic for a complete Epic Value Contract with standalone user-facing validation. Output JSON with `valid` and per-epic `violations`. Exit 0 if valid; exit 1 if any active epic is invalid (JSON is still printed). Retired epics are skipped. |
| `migrate-manifest <manifest>` | Upgrade v1 manifest to v2 in place |

The `prepare` subcommand is preferred over separate `compute-hash` +
`render-description` calls.  It reads the file once and guarantees the
hash corresponds to exactly the content used in the description.  Pass
the returned `content_hash` to `update-manifest` after a successful
Jira write.

## Reference Resolution

The helper's `resolve-refs` subcommand replaces local identifiers with
Jira keys from the manifest:

- `Story 1.01` → look up `story-01-*.md` under `epic-1/` in the manifest → `EDM-XXXX`
- `Epic 1` → look up `epic-1-*.md` in the manifest → `EDM-YYYY`
- `Stories 1.01, 2.01, 3.01` → resolve each → `EDM-XXXX, EDM-AAAA, EDM-BBBB`

The manifest is built incrementally: each issue's key is recorded
immediately after creation.  Epics are created first (Step 5), then
all new stories are created in a feature-wide dependency-first order
planned by `plan-creation-order` (Step 6a) — each story's required
keys are available from the manifest by the time it is created. The
local numeric identifiers (Epic 1, Story 1.01) are
stable artifact identities, not creation readiness indicators.

If a reference cannot be resolved (the referenced item hasn't been
created yet or failed to create), the helper leaves the local
identifier, annotates it with `[unresolved]`, and you must flag it to
the user.

## Prepare — Snapshot-Consistent Hash + Description

For each new or changed epic:

```bash
PREP=$(python3 "$SYNC_HELPER" prepare \
  .artifacts/design/{issue-key}/06-stories/{epic-file} \
  .artifacts/design/{issue-key}/sync-manifest.json \
  --type epic \
  --design-doc-link "{link}" \
  --feature-key "{feature-key}")
```

`PREP` is JSON with `content_hash`, `description`, `summary`
(Jira-ready title without numbering), `size` (T-shirt size), and
`title` (raw).

For each new or changed story:

```bash
PREP=$(python3 "$SYNC_HELPER" prepare \
  .artifacts/design/{issue-key}/06-stories/{epic-dir}/{story-file} \
  .artifacts/design/{issue-key}/sync-manifest.json \
  --type story \
  --design-doc-link "{link}" \
  --epic-jira-key "{epic-jira-key}" \
  --story-type "{prefix}")
```

`PREP` is JSON with `content_hash`, `description`, `summary`
(`[PREFIX] title` without numbering), `story_type`, `dependencies`
(resolved text), and `title` (raw).

## Checkpoint — update-manifest

Record each successful Jira operation immediately after it succeeds.
Pass the `content_hash` from the `PREP` call that produced the content
actually submitted to Jira.

Epic create:

```bash
python3 "$SYNC_HELPER" update-manifest \
  .artifacts/design/{issue-key}/sync-manifest.json \
  --operation create \
  --file "{epic-file}" \
  --jira-key "{jira-key}" \
  --content-hash "{content_hash from PREP}" \
  --item-type epic \
  --title "{title}" \
  --size "{size}" \
  --feature-key "{feature-key}"
```

Epic update (same args, `--operation update`; `--feature-key` optional
after first call):

```bash
python3 "$SYNC_HELPER" update-manifest \
  .artifacts/design/{issue-key}/sync-manifest.json \
  --operation update \
  --file "{epic-file}" \
  --jira-key "{jira-key}" \
  --content-hash "{content_hash from PREP}" \
  --item-type epic
```

Story create:

```bash
python3 "$SYNC_HELPER" update-manifest \
  .artifacts/design/{issue-key}/sync-manifest.json \
  --operation create \
  --file "{story-file}" \
  --jira-key "{jira-key}" \
  --content-hash "{content_hash from PREP}" \
  --item-type story \
  --title "{summary from PREP}" \
  --epic-file "{epic-file}"
```

Story update (same args, `--operation update`):

```bash
python3 "$SYNC_HELPER" update-manifest \
  .artifacts/design/{issue-key}/sync-manifest.json \
  --operation update \
  --file "{story-file}" \
  --jira-key "{jira-key}" \
  --content-hash "{content_hash from PREP}" \
  --item-type story \
  --epic-file "{epic-file}"
```

Child story close (within parent cascade):

```bash
python3 "$SYNC_HELPER" update-manifest \
  .artifacts/design/{issue-key}/sync-manifest.json \
  --operation close \
  --file "{child-story-file}" \
  --jira-key "{child-story-jira-key}" \
  --content-hash "{child hash from step (a)}" \
  --item-type story \
  --epic-file "{parent-epic-file}"
```

Epic close:

```bash
python3 "$SYNC_HELPER" update-manifest \
  .artifacts/design/{issue-key}/sync-manifest.json \
  --operation close \
  --file "{epic-file}" \
  --jira-key "{jira-key}" \
  --content-hash "{hash from step 2, or empty for orphans}" \
  --item-type epic
```

Standalone story close:

```bash
python3 "$SYNC_HELPER" update-manifest \
  .artifacts/design/{issue-key}/sync-manifest.json \
  --operation close \
  --file "{story-file}" \
  --jira-key "{jira-key}" \
  --content-hash "{hash from step 1, or empty for orphans}" \
  --item-type story \
  --epic-file "{epic-file}"
```

Retain the exact parameter bundle (file, key, hash, type, parent) for
checkpoint-only retry per the close-checkpoint recovery rule in the
sync phase.

## Selecting the Close Transition

Use the Jira API to query available transitions for the issue and
select the terminal/done-category transition.  If multiple terminal
transitions are available, prefer "Done" over "Closed."  If no terminal
transition is available from the current status, report the error and
let the user handle it in Jira.

## Reference-Availability Guard

Before calling `prepare` for a story in Steps 6a or 6b, verify that
every required reference has a Jira key.  Run `check-ref-availability`
with the story's qualified ID:

```bash
REF_ERR=$(mktemp) || { echo "FATAL: cannot create temp file" >&2; exit 1; }
REF_EXIT=0
REF_CHECK=$(python3 "$SYNC_HELPER" check-ref-availability \
  .artifacts/design/{issue-key}/ \
  "story-{N}.{NN}" 2>"$REF_ERR") || REF_EXIT=$?
REF_ERR_TEXT=$(cat "$REF_ERR")
rm -f "$REF_ERR"
```

The `|| REF_EXIT=$?` idiom captures a nonzero exit without aborting
under `set -e`.  The two lines after the helper call read stderr text
and remove the temp file immediately — before branch interpretation
— so cleanup cannot be forgotten on any exit path.  Apply the
three-branch interpretation from `../skills/sync.md` Step 6a (ready → proceed;
blocked → skip; catch-all → stop and report `REF_ERR_TEXT`).

The subcommand accepts one or more qualified IDs.  For each story it:

1. Reloads the manifest fresh from `sync-manifest.json`
2. Reads the story's artifact file and extracts Dependencies (Story and
   Epic refs) and Contributing stories (for `[DOCS]` stories only)
3. Checks that native Jira keys are treated as available (external)
4. Verifies the owning epic (`epic-{N}`) has a Jira key in the manifest
5. Returns JSON with `ready` and `blocked` lists

**Exit code:** 0 when all stories are ready; 1 when any story is
blocked.

**JSON output:**

```json
{
  "ready": [
    {"qid": "story-1.01", "refs": {"story-2.01": "EDM-201"}}
  ],
  "blocked": [
    {"qid": "story-1.02", "missing": ["epic-3"], "reason": "..."}
  ]
}
```

**Invariants:**

- Never mutates the manifest or source files
- Contributing stories affect creation ORDER but do NOT add native Jira
  blocking relationships
- Keys recorded by `update-manifest` earlier in this run are immediately
  visible (manifest is reloaded from disk on each call)

## Epic Value Contract Gate

Run `validate-value-contracts` before any Jira write (sync Step 4). It
reads every `06-stories/epic-{N}-{slug}.md`, skips files with
`status: removed`, and requires a `## Epic Value Contract` section with:

- `User outcome` — non-empty and not `None`.
- `User-facing surface` — non-empty and not `None`. Path parameters
  such as `GET /devices/{device_id}` are valid.
- `Standalone validation` — non-empty, and not `None`,
  `unit/integration tests only`, or `direct database inspection`.
  Test-only validation is rejected regardless of whether `only` is
  present or where it appears (`Run unit tests`, `Run only unit tests`,
  `Only run unit tests`), including with trailing qualifiers like
  `for now`. Multi-line and numbered test-only steps are evaluated
  together; newline-separated actions are separate steps, while
  wrapped lines that continue a sentence stay with their step. Any
  step that exercises the API, CLI, or UI keeps the validation valid.
  Field values may span blank lines; the next field bullet ends the
  value.
- `Dependencies` — present. `None` is valid; any other declaration must
  contain epic references. Unresolved markers such as `TBD`, `TODO`,
  `N/A`, `None yet`, and empty/placeholder text are rejected. Any
  referenced epic must be an active earlier epic; later, self, missing,
  and removed targets are rejected. Any predecessor referenced anywhere
  in standalone validation (not only after `requires`) must also be
  declared here. Later epics referenced anywhere in standalone
  validation are also rejected. Lists may be comma- or
  conjunction-separated,
  including Oxford-comma forms (`Epics 1 and 3`, `Epic 1, Epic 3`,
  `Epics 1, 2, and 4`, `Epics 1 AND 3`); conjunctions are
  case-insensitive. The same list grammar is used when resolving
  references in rendered Jira descriptions.

The validator also rejects standalone-validation text that says it
requires, depends on, needs, or is not possible without a later epic,
including when words intervene between the verb and the epic reference
(e.g., `Requires the API from Epic 2`). Negated independence statements
(e.g., `This does not require Epic 2`) are not treated as dependencies,
and a directly negated reference (e.g., `Requires the API, not Epic 3`)
is not a dependency. Negated requirements in a later clause (e.g.,
`Requires Epic 1 and does not require Epic 3`) are also ignored.
Negation words elsewhere in the sentence do not hide a real
requirement, and a negated reference does not hide a later reference in
the same clause (`Requires not Epic 2 but Epic 3` still flags Epic 3).
Negation also stops at a new positive requirement (`Requires Epic 1
and does not require Epic 3, and uses the CLI from Epic 4` still flags
Epic 4). Negation applies per occurrence, so a later positive mention
of the same epic is still checked (`Call the API from Epic 1, not Epic
1's CLI` still requires Epic 1), and negation covers every member of a
list (`without Epics 1 and 2`). Placeholder values such as `None — schema
only`, `None yet`, and `None for now` are rejected, while meaningful
prose beginning with "None" (e.g., `None of the enrolled devices
require manual intervention`) is accepted.
Values containing unreplaced `{...}` segments (including partial or
multi-line template placeholders) are rejected in all four fields.
Single-token path parameters after `/` (e.g.,
`/devices/{device_id}`) and brace-delimited segments that are valid JSON
objects, including braces inside JSON strings, are allowed as examples.

**Exit code:** 0 when every active epic is valid; 1 when any active epic
is invalid. JSON is printed in both cases.

**JSON output:**

```json
{
  "valid": false,
  "epics": [
    {
      "file": "epic-1-foundation.md",
      "epic_index": 1,
      "title": "Epic 1: Foundation",
      "size": "M",
      "active": true,
      "valid": false,
      "violations": [
        {"code": "missing_user_facing_surface", "message": "..."},
        {"code": "forward_dependency", "message": "..."}
      ]
    }
  ],
  "errors": []
}
```

Retired epics appear with `"active": false` and `"skipped": true` and do
not affect `valid`.
