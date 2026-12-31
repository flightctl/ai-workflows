# Sync Helper Usage Reference

This reference documents the deterministic Python helper used by the
`/sync` phase.  Read this file in full **before** the first helper
operation in any sync run.

## Helper Discovery

The helper script lives at `scripts/sync_helper.py` under the design
package root.  From the built-in phase file `skills/sync.md`, it is at
`../scripts/sync_helper.py` — two directories up, then into `scripts/`.
It imports `value_contract.py` from the same directory; keep both files
together.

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
`status: removed`, and requires a `## Epic Value Contract` section
containing exactly one fenced JSON block and no other content:

```json
{
  "user_outcome": "Operators can list device inventory (FR-1).",
  "user_facing_surface": "GET /api/v1/inventory, `app inventory list`, Inventory page.",
  "standalone_validation": [
    {"step": "Apply the schema.", "surface": "other"},
    {"step": "Call the API with curl and verify devices are returned.", "surface": "api"},
    {"step": "Run `app inventory list` and verify the same devices.", "surface": "cli"},
    {"step": "Open the Inventory page and verify the same devices.", "surface": "ui"}
  ],
  "dependencies": []
}
```

Schema:

- `user_outcome` — non-empty string.
- `user_facing_surface` — non-empty string.
- `standalone_validation` — non-empty array of step objects. Each
  object has exactly `step` (non-empty string) and `surface` (one of
  `api`, `cli`, `ui`, `e2e`, `manual`, `unit`, `integration`,
  `database`, `other`). At least one step must declare a user-facing
  surface (`api`, `cli`, `ui`, `e2e`, or `manual`); `unit`,
  `integration`, `database`, and `other` steps may accompany it but
  cannot replace it. The gate reads the declared `surface`; it does not
  interpret the step prose.
- `dependencies` — array of positive epic indices (integers). `[]` means
  none. Each must be an active earlier epic; later, self, missing, and
  removed targets are rejected. "Earlier" is the `05-epics.md` Epics
  table row order (implementation order). Epic-number order is the
  fallback only when the table is absent or empty; an active epic
  missing from a non-empty table is rejected, and its dependencies
  cannot be ordered. An unreadable or unparseable `05-epics.md` —
  including table-like content outside a parseable Epics table — fails
  the gate closed.

The parser is strict: unknown fields (including unknown step fields),
invalid surfaces, duplicate keys, malformed JSON, multiple JSON blocks,
non-whitespace content outside the JSON block, and files with more than
one `## Epic Value Contract` section are rejected. Dependencies are
declared explicitly: any `Epic N` reference in a step's `step` text
must appear in `dependencies`. This is a literal reference check, not
natural-language inference — avoid mentioning epics in validation steps
unless they are declared.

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
