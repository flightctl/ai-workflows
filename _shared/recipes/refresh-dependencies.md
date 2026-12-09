---
name: refresh-dependencies
version: 0.1.0
---
# Recipe: Refresh Dependencies

Re-verify the dependency table in a story's context file against current
remote state and Jira. Used by `/plan` and `/code` to detect status
changes since `/ingest` wrote the initial snapshot.

## Parameters

| Parameter | Required | Description | Default |
|-----------|----------|-------------|---------|
| CONTEXT_FILE | Yes | Path to `01-context.md` containing the Dependencies table and Repository Topology | — |

## Procedure

### Step 1: Read Dependencies

Read the **Dependencies** table from `{CONTEXT_FILE}`.

If the table contains no dependency rows (or reads "No story
dependencies."), return immediately — there is nothing to refresh.

### Step 2: Determine Merge-Check Target

Read the **Repository Topology** section of `{CONTEXT_FILE}` to
determine whether the repository is a fork or a direct clone. The merge
target differs:

- **Direct clone:** dependencies merge to `origin/{default-branch}`
- **Fork:** the PR targets upstream, so dependencies merge to
  `upstream/{default-branch}` — checking `origin` would miss them

#### Direct clone

Fetch the latest remote state. Use `-c remote.origin.followRemoteHEAD=always`
to update `origin/HEAD` if the remote's default branch has changed
(per-invocation override, does not modify user config):

```bash
git -c remote.origin.followRemoteHEAD=always fetch origin --quiet
```

Determine the default branch:

```bash
DEFAULT_BRANCH="$(git symbolic-ref refs/remotes/origin/HEAD 2>/dev/null | sed 's|refs/remotes/origin/||')"
DEFAULT_BRANCH="${DEFAULT_BRANCH:-main}"
```

Set `MERGE_CHECK_REF="origin/$DEFAULT_BRANCH"`.

#### Fork

Read the **Upstream** field from Repository Topology to get
`{upstream-owner}/{upstream-repo}`.

Check whether an `upstream` remote already exists:

```bash
git remote get-url upstream 2>/dev/null
```

If the remote does not exist, add it using the upstream coordinates from
the topology:

```bash
git remote add upstream "https://github.com/{upstream-owner}/{upstream-repo}.git"
```

Fetch from upstream with `followRemoteHEAD`:

```bash
git -c remote.upstream.followRemoteHEAD=always fetch upstream --quiet
```

Determine the upstream's default branch:

```bash
DEFAULT_BRANCH="$(git symbolic-ref refs/remotes/upstream/HEAD 2>/dev/null | sed 's|refs/remotes/upstream/||')"
DEFAULT_BRANCH="${DEFAULT_BRANCH:-main}"
```

Set `MERGE_CHECK_REF="upstream/$DEFAULT_BRANCH"`.

Also fetch origin (needed for other workflow operations):

```bash
git -c remote.origin.followRemoteHEAD=always fetch origin --quiet
```

#### Fetch failure

If the merge-check fetch fails (network error, authentication), set
`MERGE_CHECK_REF` to empty and report all dependencies' merge status as
**Unknown** in Step 3. Do not check against a potentially stale ref.

### Step 3: Refresh Each Dependency

Resolve the shared fetch-issue script to an absolute path:

```bash
FETCH_ISSUE_SCRIPT="${HOME}/.ai-workflows/_shared/scripts/fetch-issue.py"
```

For each dependency row in the table:

1. **Jira status:** `python3 "$FETCH_ISSUE_SCRIPT" get {KEY} --fields summary,status`
2. **Merge status:**
   - If `MERGE_CHECK_REF` is empty (fetch failed): report **Unknown**
   - Otherwise: `git log "$MERGE_CHECK_REF" -E --oneline --grep="(^|[^A-Za-z0-9]){KEY}([^0-9]|$)" -5`
   - If `git log` fails for a specific dependency, report that
     dependency's merge status as **Unknown**

### Step 4: Update and Report

Compare the results against the values currently in the table (Status
and Merged columns). If any dependency's status or merge state has
changed:

1. Update the dependency row in `{CONTEXT_FILE}` with the current values
2. Report each change to the user (e.g., "PROJ-999: status changed from
   In Progress → Done, now merged to $DEFAULT_BRANCH")
3. If a previously-blocking dependency is now resolved, note that the
   risk has been retired

If no dependencies changed, proceed silently.
