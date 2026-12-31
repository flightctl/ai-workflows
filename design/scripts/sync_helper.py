#!/usr/bin/env python3
"""Deterministic sync operations for the design workflow.

Provides reusable subcommands for the /sync phase of the design
workflow.  Each subcommand handles one discrete, deterministic
operation -- the calling skill file retains ownership of AI-dependent
work (Jira API calls, user approval, error handling/retry decisions).

Subcommands:
  detect-changes   Compare artifact files against sync manifest and
                   produce a compact JSON change plan.
  resolve-refs     Replace local identifiers (Story 1.01, Epic 1) in
                   text with Jira keys from the sync manifest.
  render-description  Render a Jira-ready description from an artifact
                      file with resolved cross-references.
  update-manifest  Record a single successful Jira operation in the
                   manifest (atomic per-item checkpoint).
  compute-hash     Print the SHA-256 hex digest of a file's content.
  migrate-manifest Upgrade a v1 manifest to v2 schema in place.
  prepare          Compute hash and render description in one call,
                   returning both from a single file read.
  plan-creation-order  Plan dependency-first creation order for new
                       stories; output JSON with ``ordered``, ``blocked``,
                       ``errors``, ``satisfied_keys``.
  check-ref-availability  Check whether stories' referenced
                          stories/epics have Jira keys; output JSON
                          with ``ready`` and ``blocked`` lists.
  compute-cascade-closures  Compute cascade child closures that
                            parent epic closures will perform;
                            output JSON with ``cascades`` list.
  validate-value-contracts  Validate that every active epic has a
                            complete Epic Value Contract with standalone
                            user-facing validation; output JSON with
                            ``valid`` and per-epic ``violations``.

Environment variables:
  None required.  All inputs come from command-line arguments and local
  files.  This script never contacts Jira or any external service.

Exit codes:
  0 -- success
  1 -- runtime error (missing file, invalid manifest, I/O failure);
       also used by plan-creation-order, check-ref-availability, and
       validate-value-contracts for structured invalid/blocked results
       (JSON is still printed to stdout in that case).  Callers must
       check whether stdout contains valid JSON to distinguish
       structured errors from fatal failures (which print only to
       stderr).
  2 -- invalid arguments (from argparse)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NoReturn


# ---------------------------------------------------------------------------
# Exit codes
# ---------------------------------------------------------------------------

EXIT_SUCCESS = 0
EXIT_ERROR = 1
# argparse uses exit code 2 for usage errors

# Supported manifest schema versions
_SUPPORTED_SCHEMA_VERSIONS = {1, 2}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def info(msg: str) -> None:
    """Print an informational message to stderr."""
    print(f"INFO: {msg}", file=sys.stderr)


def fail(msg: str, code: int = EXIT_ERROR) -> NoReturn:
    """Print an error message to stderr and exit."""
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def compute_file_hash(filepath: str | Path) -> str:
    """Return the SHA-256 hex digest of a file's raw content."""
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def _hash_bytes(data: bytes) -> str:
    """Return the SHA-256 hex digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def read_frontmatter(filepath: str | Path) -> dict[str, str]:
    """Extract YAML frontmatter key-value pairs from a markdown file.

    Supports only simple ``key: value`` lines (no nested YAML).  Returns
    an empty dict if no frontmatter is found.  Raises ``OSError`` on I/O
    errors -- callers must handle this explicitly.
    """
    result: dict[str, str] = {}
    with open(filepath, "r", encoding="utf-8") as f:
        first_line = f.readline().rstrip("\n")
        if first_line != "---":
            return result
        for line in f:
            line = line.rstrip("\n")
            if line == "---":
                break
            if ":" in line:
                key, _, value = line.partition(":")
                result[key.strip()] = value.strip()
    return result


def has_removed_status(filepath: str | Path) -> bool:
    """Return True if the file's frontmatter has ``status: removed``.

    Returns False (not removed) if the file cannot be read -- the caller
    will encounter the error when reading the file for other purposes.
    """
    try:
        fm = read_frontmatter(filepath)
    except OSError:
        return False
    return fm.get("status", "").lower() == "removed"


def _validate_manifest_shape(manifest: Any, source: str) -> dict[str, Any]:
    """Validate that a parsed manifest has the expected shape.

    Checks: top-level is a dict, has an ``epics`` list, schema version
    is supported, no duplicate epic file entries.  Returns the validated
    manifest dict or calls fail().
    """
    if not isinstance(manifest, dict):
        fail(f"Manifest {source}: expected JSON object, got {type(manifest).__name__}")
    version = manifest.get("schema_version", 1)
    if version not in _SUPPORTED_SCHEMA_VERSIONS:
        fail(f"Manifest {source}: unsupported schema_version {version} "
             f"(supported: {sorted(_SUPPORTED_SCHEMA_VERSIONS)})")
    epics = manifest.get("epics")
    if epics is not None and not isinstance(epics, list):
        fail(f"Manifest {source}: 'epics' must be a list, got {type(epics).__name__}")
    # Validate epic entries and check for duplicates
    if epics is not None:
        seen_files: set[str] = set()
        seen_indices: dict[int, str] = {}
        for i, epic in enumerate(epics):
            if not isinstance(epic, dict):
                fail(f"Manifest {source}: epic entry [{i}] must be a dict")
            ef = epic.get("file")
            if not ef or not isinstance(ef, str):
                fail(f"Manifest {source}: epic entry [{i}] missing "
                     f"required 'file' field")
            if ef in seen_files:
                fail(f"Manifest {source}: duplicate epic file '{ef}'")
            seen_files.add(ef)
            # Check for duplicate numeric indices across different filenames
            idx = _parse_epic_index(ef)
            if idx is not None:
                if idx in seen_indices and seen_indices[idx] != ef:
                    fail(f"Manifest {source}: duplicate epic index {idx} "
                         f"('{seen_indices[idx]}' and '{ef}')")
                seen_indices[idx] = ef
            # Validate stories list within each epic
            stories = epic.get("stories")
            if stories is not None:
                if not isinstance(stories, list):
                    fail(f"Manifest {source}: epic '{ef}' stories must "
                         f"be a list")
                seen_story_files: set[str] = set()
                for j, story in enumerate(stories):
                    if not isinstance(story, dict):
                        fail(f"Manifest {source}: epic '{ef}' "
                             f"story [{j}] must be a dict")
                    sf = story.get("file")
                    if not sf or not isinstance(sf, str):
                        fail(f"Manifest {source}: epic '{ef}' "
                             f"story [{j}] missing required 'file' field")
                    if sf in seen_story_files:
                        fail(f"Manifest {source}: epic '{ef}' has "
                             f"duplicate story file '{sf}'")
                    seen_story_files.add(sf)
                # Check for duplicate numeric story indices within epic
                seen_story_indices: dict[int, str] = {}
                for story in stories:
                    sf = story.get("file", "")
                    sidx = _parse_story_index(sf)
                    if sidx is None:
                        continue
                    if sidx in seen_story_indices:
                        fail(f"Manifest {source}: epic '{ef}' has "
                             f"duplicate story index {sidx}: "
                             f"'{seen_story_indices[sidx]}' and '{sf}'")
                    seen_story_indices[sidx] = sf
    return manifest


def load_manifest(manifest_path: str | Path) -> dict[str, Any] | None:
    """Load and return the sync manifest, or None if it doesn't exist."""
    p = Path(manifest_path)
    if not p.exists():
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        fail(f"Cannot read manifest {p}: {exc}")
    return _validate_manifest_shape(data, str(p))


def save_manifest(manifest: dict[str, Any], manifest_path: str | Path) -> None:
    """Write the manifest atomically (exclusive-tmp-then-rename)."""
    import tempfile as _tmpmod
    p = Path(manifest_path)
    fd = -1
    tmp_path: Path | None = None
    try:
        fd, tmp_name = _tmpmod.mkstemp(
            prefix=".sync-manifest-", suffix=".tmp", dir=str(p.parent),
        )
        tmp_path = Path(tmp_name)
        with open(fd, "w", encoding="utf-8", closefd=True) as f:
            fd = -1  # now owned by the file object
            json.dump(manifest, f, indent=2)
            f.write("\n")
        if p.exists():
            import shutil as _shutilmod
            _shutilmod.copymode(str(p), str(tmp_path))
        tmp_path.replace(p)
        tmp_path = None  # replace succeeded
    except BaseException:
        if fd >= 0:
            import os
            os.close(fd)
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def _parse_epic_index(filename: str) -> int | None:
    """Extract the epic number from a filename like epic-2-foo.md."""
    m = re.match(r"epic-(\d+)", filename)
    return int(m.group(1)) if m else None


def _parse_story_index(filename: str) -> int | None:
    """Extract the story number from a filename like story-03-bar.md."""
    m = re.match(r"story-(\d+)", filename)
    return int(m.group(1)) if m else None


def _extract_title_from_file(filepath: Path) -> str:
    """Extract a display title from an artifact file.

    Looks for the first markdown heading (``# ...``) after any
    frontmatter.  Falls back to the filename stem.
    """
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            in_frontmatter = False
            for line in f:
                stripped = line.strip()
                if stripped == "---":
                    in_frontmatter = not in_frontmatter
                    continue
                if in_frontmatter:
                    continue
                if stripped.startswith("# "):
                    return stripped[2:].strip()
    except OSError:
        pass
    return filepath.stem


def _read_file_content(filepath: Path) -> str:
    """Read full text content of a file."""
    with open(filepath, "r", encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------------------
# Reference resolution
# ---------------------------------------------------------------------------

# Pattern: "Story 1.01", "Story 2.03", "Stories 1.01, 2.03"
_STORY_REF_RE = re.compile(
    r"(?:Stories|Story)\s+"
    r"(\d+\.\d+(?:\s*,\s*\d+\.\d+)*)"
)

# Epic lists may be comma- or conjunction-separated, with an optional
# repeated "Epic" before later numbers ("Epics 1 and 3", "Epic 1, Epic 3").
_EPIC_LIST_PATTERN = (
    r"\d+(?:\s*(?:(?:,\s*)?(?:and|&)|,)\s*(?:Epics?\s+)?\d+)*")

# Pattern: "Epic 1", "Epic 2", "Epics 1, 2", "Epics 1 and 3"
_EPIC_REF_RE = re.compile(
    rf"(?:Epics|Epic)\s+({_EPIC_LIST_PATTERN})", re.IGNORECASE
)

# Epic Value Contract validation
_VALUE_CONTRACT_SECTION = "Epic Value Contract"
_VALUE_FIELD_RE = re.compile(r"^\s*[-*+]\s*\*\*(.+?)\*\*\s*:?\s*(.*)$")
# Placeholder values are complete values (optionally followed by a
# separator and explanation), not prose that merely starts with "None".
_MISSING_VALUE_RE = re.compile(
    r"^(?:none|n/a|na|not\s+applicable|tbd|todo)"
    r"(?:\s+(?:yet|for\s+now|currently|at\s+this\s+time))?"
    r"(?:\s*[—–\-:(,].*)?\.?$"
    r"|^[—–-]+$",
    re.IGNORECASE,
)
_INVALID_VALIDATION_RE = re.compile(
    r"^(?:"
    r"(?:(?:only|just)\s+)?"
    r"(?:(?:run|execute|perform|do|validate|verify|use|using)\b[\s,]*"
    r"(?:(?:by|with|via)\s+)?"
    r"(?:(?:running|executing|performing|using)\s+)?)?"
    r"(?:only\s+|just\s+)?"
    r"(?:the\s+)?"
    r"(?:"
    r"unit\s+tests?\s*(?:/|\+|&|,|and|plus|with)\s*integration\s+"
    r"(?:tests?(?:\s+suite)?|testing)"
    r"|unit(?:\s*(?:/|\+|&|,|and|plus|with)\s*|\s+)integration\s+"
    r"(?:tests?(?:\s+suite)?|testing)"
    r"|unit\s+(?:tests?(?:\s+suite)?|testing)"
    r"|integration\s+(?:tests?(?:\s+suite)?|testing)"
    r"|tests?(?:\s+suite)?"
    r"|automated\s+(?:(?:unit|integration)\s+)?"
    r"(?:tests?(?:\s+suite)?|testing)"
    r"|direct\s+database\s+inspection"
    r"|database\s+inspection"
    r")"
    r"(?:\s+only|\s+alone|\s+by\s+themselves|\s+exclusively)?"
    r"(?:\s+to\s+(?:verify|validate|check|confirm)\b"
    r"(?:(?!\bthen\b)[^.!?;])*)?"
    r"|not\s+possible\b.*"
    r")"
    r"(?:\s+(?:for\s+now|currently|at\s+this\s+time|at\s+this\s+stage|yet))?"
    r"\.?$",
    re.IGNORECASE,
)
_LATER_EPIC_VALIDATION_RE = re.compile(
    r"\b(?:requires?|depends?\s+on|needs?|not\s+possible\s+without|"
    r"only\s+after|blocked\s+by|waiting\s+on)\b"
    rf"[^.!?\n]{{0,80}}?\bEpics?\s+({_EPIC_LIST_PATTERN})",
    re.IGNORECASE,
)
_NEGATION_PREFIX_RE = re.compile(
    r"(?:\bnot|\bn't|\bnever)\s*$", re.IGNORECASE)
_NEGATION_GAP_RE = re.compile(r"\bnothing\s+from\b", re.IGNORECASE)
_NEGATED_EPIC_REF_PREFIX_RE = re.compile(
    r"(?:\bnot|\bwithout|\bexcluding|\binstead\s+of)\s*$",
    re.IGNORECASE,
)
_NEGATED_REQUIREMENT_RE = re.compile(
    r"(?:"
    r"(?:\b(?:do|does|did|will|would|should|can|could|must|need|needs)\s+not"
    r"|\b(?:do|does|did|will|would|should|can|could)n't"
    r"|\bnever|\bnot)\s+"
    r"(?:requires?|needs?|depends?\s+on|uses?|calls?|invokes?|exercises?)\b"
    r"|\bwithout\s+(?:requiring|needing|using|calling|invoking)\b"
    r")"
    r"(?:(?!\bbut\b|\b(?:and|then|also)\s+"
    r"(?:uses?|requires?|needs?|calls?|invokes?|depends?\s+on|"
    r"verifies?|checks?|opens?|runs?|validates?)\b)[^.!?;])*$",
    re.IGNORECASE,
)
_NEGATED_AFTER_REF_RE = re.compile(
    r"^\s*(?:(?:is|are|was|were|be)\s+)?(?:(?:not|never)\s+"
    r"(?:required|needed|used|involved|necessary|relevant|related)"
    r"|unrelated|irrelevant|out\s+of\s+scope)\b",
    re.IGNORECASE,
)
_VALID_NO_DEPENDENCY_RE = re.compile(
    r"^none(?:\s*[—–\-:(,].*)?\.?$", re.IGNORECASE)

_TEMPLATE_PLACEHOLDER_RE = re.compile(r"\{[^{}]*\}")
_VALUE_EPIC_REF_RE = re.compile(
    rf"(?:Epics|Epic)\s+({_EPIC_LIST_PATTERN})", re.IGNORECASE)
_SIZE_RE = re.compile(r"\*\*T-Shirt Size:\*\*[ \t]*(\S+)")


def _build_ref_lookup(manifest: dict[str, Any]) -> dict[str, str]:
    """Build a mapping from local references to Jira keys.

    Keys are normalized forms like ``story-1.01``, ``epic-1``.
    Values are Jira issue keys.
    """
    lookup: dict[str, str] = {}
    for epic in manifest.get("epics", []):
        epic_idx = _parse_epic_index(epic.get("file", ""))
        jira_key = epic.get("jira_key", "")
        if epic_idx is not None and jira_key:
            lookup[f"epic-{epic_idx}"] = jira_key
        for story in epic.get("stories", []):
            story_idx = _parse_story_index(story.get("file", ""))
            story_jira = story.get("jira_key", "")
            if epic_idx is not None and story_idx is not None and story_jira:
                lookup[f"story-{epic_idx}.{story_idx:02d}"] = story_jira
    return lookup


def resolve_refs(text: str, manifest: dict[str, Any]) -> str:
    """Replace local Story/Epic references with Jira keys.

    Unresolvable references are annotated with ``[unresolved]``.
    """
    lookup = _build_ref_lookup(manifest)

    def _replace_story_refs(match: re.Match) -> str:
        refs_str = match.group(1)
        parts = [r.strip() for r in refs_str.split(",")]
        resolved = []
        prefix = "Stories" if len(parts) > 1 else "Story"
        for part in parts:
            key = f"story-{part}"
            jira_key = lookup.get(key)
            if jira_key:
                resolved.append(jira_key)
            else:
                resolved.append(f"{part} [unresolved]")
        return f"{prefix} {', '.join(resolved)}"

    def _replace_epic_refs(match: re.Match) -> str:
        refs_str = match.group(1)
        parts = _split_epic_list(refs_str)
        resolved = []
        prefix = "Epics" if len(parts) > 1 else "Epic"
        for part in parts:
            key = f"epic-{part}"
            jira_key = lookup.get(key)
            if jira_key:
                resolved.append(jira_key)
            else:
                resolved.append(f"{part} [unresolved]")
        return f"{prefix} {', '.join(resolved)}"

    result = _STORY_REF_RE.sub(_replace_story_refs, text)
    result = _EPIC_REF_RE.sub(_replace_epic_refs, result)
    return result


# ---------------------------------------------------------------------------
# Detect changes
# ---------------------------------------------------------------------------

def _discover_artifact_files(artifacts_dir: Path) -> tuple[list[Path], list[Path]]:
    """Discover epic and story files under the artifacts directory.

    Returns (epic_files, story_files) sorted numerically by index.
    Fails if multiple epic files share the same numeric index.
    Epic files:  ``06-stories/epic-{N}-{slug}.md``
    Story files: ``06-stories/epic-{N}/story-{NN}-{slug}.md``
    """
    stories_dir = artifacts_dir / "06-stories"
    if not stories_dir.is_dir():
        return [], []

    epic_files = sorted(
        stories_dir.glob("epic-*.md"),
        key=lambda p: (_parse_epic_index(p.name) or 0, p.name),
    )

    # Fail closed on duplicate numeric epic indices
    seen_indices: dict[int, str] = {}
    for ef in epic_files:
        idx = _parse_epic_index(ef.name)
        if idx is None:
            continue
        if idx in seen_indices:
            fail(f"Duplicate epic index {idx}: '{seen_indices[idx]}' and "
                 f"'{ef.name}' in {stories_dir}. Rename or remove one "
                 f"before syncing.")
        seen_indices[idx] = ef.name

    story_files: list[Path] = []
    epic_dirs = sorted(
        (d for d in stories_dir.iterdir()
         if d.is_dir() and d.name.startswith("epic-")),
        key=lambda d: (_parse_epic_index(d.name) or 0, d.name),
    )
    # Group story-index checks by NUMERIC epic index across all directories.
    # epic-1/ and epic-01/ both map to numeric 1, so duplicate story indices
    # across directory aliases must be rejected.
    seen_story_idx_by_epic: dict[int, dict[int, str]] = {}
    for epic_dir in epic_dirs:
        dir_epic_idx = _parse_epic_index(epic_dir.name)
        dir_stories = sorted(
            epic_dir.glob("story-*.md"),
            key=lambda p: (_parse_story_index(p.name) or 0, p.name),
        )
        for sp in dir_stories:
            sidx = _parse_story_index(sp.name)
            if sidx is None:
                continue
            if dir_epic_idx is not None:
                seen = seen_story_idx_by_epic.setdefault(dir_epic_idx, {})
                rel_path = f"{epic_dir.name}/{sp.name}"
                if sidx in seen:
                    fail(f"Duplicate story index {sidx} for epic "
                         f"index {dir_epic_idx}: '{seen[sidx]}' and "
                         f"'{rel_path}'. "
                         f"Rename or remove one before syncing.")
                seen[sidx] = rel_path
        story_files.extend(dir_stories)
    return epic_files, story_files


def _manifest_epic_lookup(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Build a lookup from epic filename to manifest entry."""
    return {e["file"]: e for e in manifest.get("epics", []) if "file" in e}


def _manifest_story_lookup(manifest: dict[str, Any]) -> dict[str, dict[str, dict[str, Any]]]:
    """Build a nested lookup: epic_file -> story_file -> manifest entry."""
    result: dict[str, dict[str, dict[str, Any]]] = {}
    for epic in manifest.get("epics", []):
        epic_file = epic.get("file", "")
        stories: dict[str, dict[str, Any]] = {}
        for s in epic.get("stories", []):
            if "file" in s:
                stories[s["file"]] = s
        result[epic_file] = stories
    return result


def _check_removed_story_in_epic(
    story_path: Path,
    epic_path: Path,
    epic_index: int | None,
    story_index: int | None,
) -> str | None:
    """Check if a removed story is still listed in its epic file."""
    if epic_index is None or story_index is None:
        return None
    if not epic_path.exists():
        return None
    try:
        epic_content = _read_file_content(epic_path)
    except OSError:
        return None

    story_ref = f"Story {epic_index}.{story_index:02d}"
    story_file_ref = f"story-{story_index:02d}"
    if story_ref in epic_content or story_file_ref in epic_content:
        return (
            f"Story {epic_index}.{story_index:02d} is marked for closure "
            f"but is still listed in Epic {epic_index}'s description. "
            f"Consider running /revise to update the epic file before "
            f"syncing, so the epic's Jira description stays accurate."
        )
    return None


def detect_changes(artifacts_dir: str | Path) -> dict[str, Any]:
    """Compare artifact files against the sync manifest.

    Returns a compact change plan as a dict with:
    - ``manifest_exists``: whether a manifest was found
    - ``schema_version``: manifest schema version (or 2 for fresh)
    - ``v1_migration``: True if migrating from v1
    - ``feature_key``: from manifest or None
    - ``synced_at``: from manifest or None
    - ``summary``: counts per category
    - ``items``: list of item dicts with category and metadata
    - ``warnings``: list of warning strings
    """
    artifacts_dir = Path(artifacts_dir)
    manifest_path = artifacts_dir / "sync-manifest.json"
    manifest = load_manifest(manifest_path)

    epic_files, story_files = _discover_artifact_files(artifacts_dir)

    items: list[dict[str, Any]] = []
    warnings: list[str] = []
    v1_migration = False
    feature_key = None
    synced_at = None

    # If 06-stories/ is missing entirely, fail closed rather than silently
    # presenting all manifest entries as orphans or showing zero items.
    stories_dir = artifacts_dir / "06-stories"
    if not stories_dir.is_dir():
        if manifest is not None:
            fail(f"06-stories/ directory missing at {artifacts_dir}. "
                 f"Cannot compare manifest entries against artifacts. "
                 f"Verify the artifacts path or run /decompose first.")
        else:
            fail(f"No decomposition artifacts found at {artifacts_dir}. "
                 f"Run /decompose before /sync.")

    # Build set of removed epic indices (for skipping their children)
    removed_epic_indices: set[int] = set()
    for ef in epic_files:
        idx = _parse_epic_index(ef.name)
        if idx is not None and has_removed_status(ef):
            removed_epic_indices.add(idx)

    if manifest is None:
        # Fresh sync — all non-removed items are new
        for ef in epic_files:
            epic_idx = _parse_epic_index(ef.name)
            if has_removed_status(ef):
                continue  # Never synced, skip
            items.append({
                "file": ef.name,
                "type": "epic",
                "category": "new",
                "title": _extract_title_from_file(ef),
                "epic_index": epic_idx,
                "jira_key": None,
                "content_hash": compute_file_hash(ef),
                "old_hash": None,
                "synced_status": None,
                "source_active": True,
            })

        for sf in story_files:
            epic_dir = sf.parent.name
            epic_idx = _parse_epic_index(epic_dir)
            story_idx = _parse_story_index(sf.name)
            if has_removed_status(sf):
                continue  # Never synced, skip
            # Skip children of removed epics on fresh sync
            if epic_idx is not None and epic_idx in removed_epic_indices:
                continue
            items.append({
                "file": f"{epic_dir}/{sf.name}",
                "type": "story",
                "category": "new",
                "title": _extract_title_from_file(sf),
                "epic_index": epic_idx,
                "story_index": story_idx,
                "jira_key": None,
                "content_hash": compute_file_hash(sf),
                "old_hash": None,
                "synced_status": None,
                "source_active": epic_idx is not None,
            })

        summary = _compute_summary(items)
        return {
            "manifest_exists": False,
            "schema_version": 2,
            "v1_migration": False,
            "feature_key": None,
            "synced_at": None,
            "summary": summary,
            "items": items,
            "warnings": warnings,
        }

    # Manifest exists
    schema_version = manifest.get("schema_version", 1)
    v1_migration = schema_version == 1
    feature_key = manifest.get("feature_key")
    synced_at = manifest.get("synced_at")

    epic_lookup = _manifest_epic_lookup(manifest)
    story_lookup = _manifest_story_lookup(manifest)

    # Track which manifest entries we've matched to files on disk
    matched_epic_files: set[str] = set()
    matched_story_files: dict[str, set[str]] = {
        ef: set() for ef in story_lookup
    }

    # Process epic files
    for ef in epic_files:
        epic_idx = _parse_epic_index(ef.name)
        removed = has_removed_status(ef)
        current_hash = compute_file_hash(ef)
        manifest_entry = epic_lookup.get(ef.name)

        if manifest_entry is not None:
            matched_epic_files.add(ef.name)
            m_status = manifest_entry.get("synced_status", "active")
            m_hash = manifest_entry.get("content_hash")
            jira_key = manifest_entry.get("jira_key")

            category = _categorize_item(removed, m_status, current_hash, m_hash)
            items.append({
                "file": ef.name,
                "type": "epic",
                "category": category,
                "title": _extract_title_from_file(ef),
                "epic_index": epic_idx,
                "jira_key": jira_key,
                "content_hash": current_hash,
                "old_hash": m_hash,
                "synced_status": m_status,
                "source_active": not removed,
            })
        else:
            if removed:
                continue  # Never synced, skip
            # Fail closed if a manifest epic has the same numeric index
            # under a different filename — epic was renamed on disk.
            if epic_idx is not None:
                manifest_epic_for_idx = next(
                    (name for name in epic_lookup
                     if _parse_epic_index(name) == epic_idx),
                    None,
                )
                if manifest_epic_for_idx is not None:
                    fail(
                        f"Epic '{ef.name}' on disk has index {epic_idx} "
                        f"but manifest records '{manifest_epic_for_idx}' "
                        f"for that index. Restore the original filename "
                        f"or update the manifest before syncing to avoid "
                        f"duplicate Jira issues."
                    )
            items.append({
                "file": ef.name,
                "type": "epic",
                "category": "new",
                "title": _extract_title_from_file(ef),
                "epic_index": epic_idx,
                "jira_key": None,
                "content_hash": current_hash,
                "old_hash": None,
                "synced_status": None,
                "source_active": True,
            })

    # Build set of epic indices whose epics are effectively removed/closed.
    # Children under these epics should not be created/reopened/updated.
    # A manifest-closed epic that has been REOPENED (file exists without
    # removed marker) is NOT in this set — its children can be processed.
    closed_epic_indices: set[int] = set(removed_epic_indices)
    # Map epic files by index for quick lookup
    _epic_file_by_idx: dict[int, Path] = {}
    for ef in epic_files:
        idx = _parse_epic_index(ef.name)
        if idx is not None:
            _epic_file_by_idx[idx] = ef
    for ef_name, entry in epic_lookup.items():
        idx = _parse_epic_index(ef_name)
        if idx is None:
            continue
        if entry.get("synced_status") != "closed":
            continue
        # Check if the epic file exists and is NOT removed → reopened
        disk_file = _epic_file_by_idx.get(idx)
        if disk_file is not None and not has_removed_status(disk_file):
            continue  # Will be categorized as reopened; allow children
        closed_epic_indices.add(idx)

    # Process story files
    for sf in story_files:
        epic_dir = sf.parent.name
        epic_idx = _parse_epic_index(epic_dir)
        story_idx = _parse_story_index(sf.name)
        removed = has_removed_status(sf)
        current_hash = compute_file_hash(sf)

        # If parent epic is removed/closed, treat child as following parent
        parent_removed = epic_idx is not None and epic_idx in closed_epic_indices

        # Safe: _discover_artifact_files already rejected duplicate indices
        epic_file_candidates = [
            ef.name for ef in epic_files
            if _parse_epic_index(ef.name) == epic_idx
        ]
        epic_file_name = epic_file_candidates[0] if epic_file_candidates else None

        manifest_entry = None
        if epic_file_name and epic_file_name in story_lookup:
            stories_map = story_lookup[epic_file_name]
            manifest_entry = stories_map.get(sf.name)
            if manifest_entry is not None:
                if epic_file_name not in matched_story_files:
                    matched_story_files[epic_file_name] = set()
                matched_story_files[epic_file_name].add(sf.name)

        # Fail closed: if the story wasn't matched above but the manifest
        # has an epic with the same numeric index under a different filename,
        # the epic was renamed or deleted.  Producing both an orphan close
        # and a new-create for the same child would duplicate Jira issues.
        if manifest_entry is None and epic_idx is not None:
            manifest_epic_for_idx = next(
                (name for name in epic_lookup
                 if _parse_epic_index(name) == epic_idx),
                None,
            )
            if (manifest_epic_for_idx is not None
                    and manifest_epic_for_idx != epic_file_name):
                fail(
                    f"Story '{epic_dir}/{sf.name}' belongs to epic "
                    f"index {epic_idx}, but the manifest records "
                    f"'{manifest_epic_for_idx}' for that index (disk "
                    f"has '{epic_file_name or 'no epic file'}'). "
                    f"Restore or rename the epic file before syncing "
                    f"to avoid duplicate Jira issues."
                )

        # Fail closed: if the story has no manifest entry but the manifest
        # has a DIFFERENT story filename with the same numeric index under
        # the same epic, the story was likely renamed.  Planning both an
        # orphan close and a new-create for the same index would duplicate
        # Jira issues.  This check applies regardless of the manifest
        # entry's synced_status — even a closed entry sharing the same
        # index under a different filename would create a duplicate-index
        # manifest that fails _validate_manifest_shape on subsequent load.
        if (manifest_entry is None and story_idx is not None
                and epic_file_name and epic_file_name in story_lookup):
            for m_story_name, m_story in story_lookup[epic_file_name].items():
                if (_parse_story_index(m_story_name) == story_idx
                        and m_story_name != sf.name):
                    fail(
                        f"Story index {story_idx} under "
                        f"'{epic_file_name}': disk has "
                        f"'{sf.name}' but the manifest records "
                        f"'{m_story_name}' (Jira key "
                        f"'{m_story.get('jira_key', '?')}', status "
                        f"'{m_story.get('synced_status', '?')}'). "
                        f"This looks like a rename — update the "
                        f"manifest or restore the original filename "
                        f"before syncing."
                    )

        if manifest_entry is not None:
            m_status = manifest_entry.get("synced_status", "active")
            m_hash = manifest_entry.get("content_hash")
            jira_key = manifest_entry.get("jira_key")

            category = _categorize_item(removed, m_status, current_hash, m_hash)

            # If parent is removed/closed and child would be
            # reopened/changed/new, suppress — treat as removed if
            # manifest entry is active, or unchanged if already closed
            if parent_removed and category in ("reopened", "changed", "new"):
                if m_status == "active":
                    category = "removed"
                else:
                    category = "unchanged"

            if category == "removed" and epic_file_name:
                epic_path = artifacts_dir / "06-stories" / epic_file_name
                warn = _check_removed_story_in_epic(
                    sf, epic_path, epic_idx, story_idx
                )
                if warn:
                    warnings.append(warn)

            items.append({
                "file": f"{epic_dir}/{sf.name}",
                "type": "story",
                "category": category,
                "title": _extract_title_from_file(sf),
                "epic_index": epic_idx,
                "story_index": story_idx,
                "jira_key": jira_key,
                "content_hash": current_hash,
                "old_hash": m_hash,
                "synced_status": m_status,
                "source_active": (not removed and not parent_removed
                                 and epic_idx is not None),
            })
        else:
            if removed or parent_removed:
                continue  # Never synced and parent removed, skip
            items.append({
                "file": f"{epic_dir}/{sf.name}",
                "type": "story",
                "category": "new",
                "title": _extract_title_from_file(sf),
                "epic_index": epic_idx,
                "story_index": story_idx,
                "jira_key": None,
                "content_hash": compute_file_hash(sf),
                "old_hash": None,
                "synced_status": None,
                "source_active": True,
            })

    # Orphaned manifest entries: active entries with no file on disk
    for epic_file, epic_entry in epic_lookup.items():
        if epic_file not in matched_epic_files:
            m_status = epic_entry.get("synced_status", "active")
            if m_status == "active":
                items.append({
                    "file": epic_file,
                    "type": "epic",
                    "category": "orphaned",
                    "title": epic_entry.get("title", ""),
                    "epic_index": _parse_epic_index(epic_file),
                    "jira_key": epic_entry.get("jira_key"),
                    "content_hash": None,
                    "old_hash": epic_entry.get("content_hash"),
                    "synced_status": m_status,
                    "source_active": False,
                })

    for epic_file, stories_map in story_lookup.items():
        matched = matched_story_files.get(epic_file, set())
        for story_file, story_entry in stories_map.items():
            if story_file not in matched:
                m_status = story_entry.get("synced_status", "active")
                if m_status == "active":
                    epic_idx = _parse_epic_index(epic_file)
                    epic_dir = f"epic-{epic_idx}" if epic_idx else epic_file.replace(".md", "")
                    items.append({
                        "file": f"{epic_dir}/{story_file}",
                        "type": "story",
                        "category": "orphaned",
                        "title": story_entry.get("title", ""),
                        "epic_index": epic_idx,
                        "story_index": _parse_story_index(story_file),
                        "jira_key": story_entry.get("jira_key"),
                        "content_hash": None,
                        "old_hash": story_entry.get("content_hash"),
                        "synced_status": m_status,
                        "source_active": False,
                    })

    summary = _compute_summary(items)
    return {
        "manifest_exists": True,
        "schema_version": schema_version,
        "v1_migration": v1_migration,
        "feature_key": feature_key,
        "synced_at": synced_at,
        "summary": summary,
        "items": items,
        "warnings": warnings,
    }


def _categorize_item(
    removed: bool,
    synced_status: str,
    current_hash: str,
    manifest_hash: str | None,
) -> str:
    """Categorize a single item given its file state and manifest state."""
    if removed:
        if synced_status == "closed":
            return "unchanged"  # already closed
        return "removed"
    if synced_status == "closed":
        return "reopened"
    if manifest_hash is None:
        return "changed"  # v1 migration: no hash stored
    if current_hash != manifest_hash:
        return "changed"
    return "unchanged"


def _compute_summary(items: list[dict[str, Any]]) -> dict[str, int]:
    """Count items per category."""
    counts: dict[str, int] = {
        "new": 0, "changed": 0, "removed": 0,
        "unchanged": 0, "orphaned": 0, "reopened": 0,
    }
    for item in items:
        cat = item.get("category", "")
        if cat in counts:
            counts[cat] += 1
    return counts


# ---------------------------------------------------------------------------
# Cascade closure preview
# ---------------------------------------------------------------------------


def compute_cascade_closures(
    items: list[dict[str, Any]],
    manifest: dict[str, Any] | None,
    close_orphans: bool = False,
) -> dict[str, Any]:
    """Compute child closures that parent epic closures will cascade.

    For each epic being closed (category ``"removed"``, or ``"orphaned"``
    when *close_orphans* is True), finds manifest-active child stories
    that are not already individually categorized as closing in *items*.
    These are the cascade closures that Step 5c will perform but that
    the detect-changes plan alone does not surface.

    Returns a dict with:

    - ``cascades``: list of cascade closure dicts.  Each entry has
      ``file``, ``jira_key``, ``title``, ``parent_epic_file``,
      ``parent_jira_key``, and ``parent_reason``.

    The caller uses this to include cascade closures in the Step 3
    preview, adjust To Close and Unchanged counts, and ensure the
    approval covers all operations Step 5c will perform.
    """
    if manifest is None:
        return {"cascades": []}

    # Identify closing parent epics
    closing_parents: dict[str, str] = {}  # epic_file -> reason
    for item in items:
        if item.get("type") != "epic":
            continue
        cat = item.get("category", "")
        if cat == "removed":
            closing_parents[item["file"]] = "removed"
        elif cat == "orphaned" and close_orphans:
            closing_parents[item["file"]] = "orphaned"

    if not closing_parents:
        return {"cascades": []}

    # Build set of story files already individually closing
    individually_closing: set[str] = set()
    for item in items:
        if item.get("type") != "story":
            continue
        cat = item.get("category", "")
        if cat == "removed":
            individually_closing.add(item["file"])
        elif cat == "orphaned" and close_orphans:
            individually_closing.add(item["file"])

    # Build reverse lookup: (epic_index, story_filename) → actual
    # qualified file from items (matches detect_changes identity).
    _item_files: dict[tuple[int | None, str], str] = {}
    for item in items:
        if item.get("type") != "story":
            continue
        eidx = item.get("epic_index")
        parts = item["file"].rsplit("/", 1)
        story_fname = parts[-1] if len(parts) > 1 else item["file"]
        _item_files[(eidx, story_fname)] = item["file"]

    # Find cascade closures from manifest
    cascades: list[dict[str, Any]] = []
    errors: list[str] = []
    for epic in manifest.get("epics", []):
        epic_file = epic.get("file", "")
        if epic_file not in closing_parents:
            continue
        epic_idx = _parse_epic_index(epic_file)
        parent_jira_key = epic.get("jira_key") or ""
        if not parent_jira_key:
            errors.append(
                f"closing parent epic '{epic_file}' has no Jira key "
                f"in manifest — cannot identify cascade operations")
            continue
        for story in epic.get("stories", []):
            # Use same default as detect_changes (.get with "active")
            if story.get("synced_status", "active") != "active":
                continue  # Already closed in manifest
            story_file = story.get("file", "")
            child_jira_key = story.get("jira_key") or ""
            if not child_jira_key:
                errors.append(
                    f"manifest child '{story_file}' under "
                    f"'{epic_file}' has no Jira key — cannot "
                    f"identify cascade close operation")
                continue
            # Use actual detect_changes path when available;
            # fall back to reconstruction for orphaned children
            qualified_file = _item_files.get(
                (epic_idx, story_file),
                f"epic-{epic_idx}/{story_file}"
                if epic_idx is not None
                else f"{epic_file.replace('.md', '')}/{story_file}")

            if qualified_file in individually_closing:
                continue  # Already counted as to-close

            cascades.append({
                "file": qualified_file,
                "jira_key": child_jira_key,
                "title": story.get("title", ""),
                "parent_epic_file": epic_file,
                "parent_jira_key": parent_jira_key,
                "parent_reason": closing_parents[epic_file],
            })

    result: dict[str, Any] = {"cascades": cascades}
    if errors:
        result["errors"] = errors
    return result


# ---------------------------------------------------------------------------
# Epic Value Contract validation
# ---------------------------------------------------------------------------

def _normalize_contract_field(name: str) -> str:
    """Normalize a value-contract field name for lookup."""
    return re.sub(r"\s+", " ", name.strip().rstrip(":").strip().lower())


def _parse_value_contract(section_text: str) -> dict[str, str]:
    """Parse ``- **Field:** value`` bullets from a value contract."""
    fields: dict[str, str] = {}
    current: str | None = None
    for line in section_text.splitlines():
        match = _VALUE_FIELD_RE.match(line)
        if match:
            current = _normalize_contract_field(match.group(1))
            fields[current] = match.group(2).strip()
        elif current is not None:
            if line.strip():
                fields[current] = (
                    fields[current] + "\n" + line.strip()).strip()
            else:
                current = None
    return fields


def _is_template_placeholder(value: str) -> bool:
    """Return True if *value* contains an unreplaced ``{...}`` segment.

    Complete JSON object spans are treated as examples, not placeholders.
    A single-token brace segment preceded by ``/`` (e.g.
    ``/devices/{device_id}``) is treated as a path parameter.
    """
    decoder = json.JSONDecoder()
    index = 0
    length = len(value)
    while index < length:
        if value[index] != "{":
            index += 1
            continue
        try:
            _, end = decoder.raw_decode(value[index:])
        except json.JSONDecodeError:
            match = _TEMPLATE_PLACEHOLDER_RE.match(value, index)
            if match is None:
                index += 1
                continue
            content = match.group(0)[1:-1]
            if (index > 0 and value[index - 1] == "/"
                    and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", content)):
                index = match.end()
                continue
            return True
        index += end
    return False


def _is_missing_contract_value(value: str) -> bool:
    """Return True for blank, placeholder, or None/TBD-style values."""
    stripped = value.strip()
    return (not stripped or bool(_MISSING_VALUE_RE.match(stripped))
            or _is_template_placeholder(stripped))


_LIST_MARKER_RE = re.compile(r"^\s*(?:\d+[.)]|[-*+])\s+")
_CONTINUATION_START_RE = re.compile(
    r"^(?:and|or|but|to|with|for|by|that|which|when|while|after|before|"
    r"into|from|on|in|of|as|at|than)\b",
    re.IGNORECASE,
)
_STEP_START_RE = re.compile(
    r"^(?:run|execute|perform|open|verify|check|use|call|invoke|exercise|"
    r"validate|test|start|stop|create|delete|update|apply|configure|"
    r"install|deploy|navigate|go|click|select|enter|submit|ensure|"
    r"confirm|inspect|review|read|write|build|make|add|remove|set|"
    r"get|list|describe|show|view|wait|log|sign|enable|disable|"
    r"register|fetch|query|request|send|receive|compare|assert)\b",
    re.IGNORECASE,
)


def _validation_steps(value: str) -> list[str]:
    """Split a validation declaration into individual steps.

    Newline-separated actions are separate steps, while wrapped lines
    that continue a sentence stay with their step. List markers start
    new steps. Each step is then split on sentence boundaries and
    semicolons.
    """
    raw_steps: list[str] = []
    current = ""
    for line in value.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        marker = _LIST_MARKER_RE.match(stripped)
        if marker:
            if current:
                raw_steps.append(current)
            current = stripped[marker.end():].strip()
            continue
        if not current:
            current = stripped
            continue
        if _CONTINUATION_START_RE.match(stripped):
            current = f"{current} {stripped}"
            continue
        if _STEP_START_RE.match(stripped):
            raw_steps.append(current)
            current = stripped
            continue
        current = f"{current} {stripped}"
    if current:
        raw_steps.append(current)

    steps: list[str] = []
    for raw in raw_steps:
        for segment in re.split(r"(?<=[.!?])\s+|;", raw):
            segment = re.sub(r"^\s*(?:then|next|finally|also)\s+", "",
                             segment.strip(), flags=re.IGNORECASE)
            if segment:
                steps.append(segment)
    return steps


def _is_test_only_validation(value: str) -> bool:
    """Return True when every validation step is test-only."""
    steps = _validation_steps(value)
    if not steps:
        return False
    return all(_INVALID_VALIDATION_RE.match(step) for step in steps)


def _extract_epic_refs_from_text(text: str) -> list[str]:
    """Extract all epic references from *text* using the list grammar."""
    refs: list[str] = []
    for match in _VALUE_EPIC_REF_RE.finditer(text):
        refs.extend(_split_epic_list(match.group(1)))
    return refs


def _is_negated_ref_occurrence(
    text: str, list_start: int, list_text: str, ref: str
) -> bool:
    """Return True when *ref* is negated at this list occurrence.

    Whole-list negation comes from the text before the list's
    ``Epic``/``Epics`` keyword; per-member negation comes from text
    before that member inside the list.
    """
    # "Not possible without Epic N" is a positive dependency trigger,
    # not a negation of the referenced epic.
    if text.lower().lstrip().startswith("not possible"):
        return False
    prefix = re.sub(r"Epics?\s*$", "", text[:list_start],
                    flags=re.IGNORECASE)
    if _NEGATED_EPIC_REF_PREFIX_RE.search(prefix):
        return True
    for match in re.finditer(
            rf"\bEpics?\s+{re.escape(ref)}\b", list_text, re.IGNORECASE):
        if _NEGATED_EPIC_REF_PREFIX_RE.search(list_text[:match.start()]):
            return True
    return False


def _positive_epic_refs(text: str) -> list[str]:
    """Return epic references in *text* that are not negated in context."""
    refs: list[str] = []
    for match in _VALUE_EPIC_REF_RE.finditer(text):
        verb_negated = bool(
            _NEGATED_REQUIREMENT_RE.search(text[:match.start()]))
        after_negated = bool(
            _NEGATED_AFTER_REF_RE.match(text[match.end():]))
        for ref in _split_epic_list(match.group(1)):
            if verb_negated or after_negated:
                continue
            if _is_negated_ref_occurrence(
                    text, match.start(), match.group(0), ref):
                continue
            refs.append(ref)
    return refs


def _is_negated_epic_ref(match_text: str, ref: str) -> bool:
    """Return True when *ref* is negated at its first list occurrence."""
    # "Not possible without Epic N" is a positive dependency trigger,
    # not a negation of the referenced epic.
    if match_text.lower().startswith("not possible"):
        return False
    for match in _VALUE_EPIC_REF_RE.finditer(match_text):
        if ref in _split_epic_list(match.group(1)):
            return _is_negated_ref_occurrence(
                match_text, match.start(), match.group(0), ref)
    return False


def _epic_size(sections: dict[str, str]) -> str:
    """Extract the T-Shirt Size from the epic preamble, if present."""
    match = _SIZE_RE.search(sections.get("_preamble", ""))
    return match.group(1) if match else ""


def _split_epic_list(text: str) -> list[str]:
    """Split a captured epic list into numeric references.

    Accepts comma- and conjunction-separated forms, including a repeated
    ``Epic`` before later numbers (``Epics 1 and 3``, ``Epic 1, Epic 3``).
    Conjunctions are case-insensitive (``AND``, ``And``).
    """
    refs: list[str] = []
    for part in re.split(r"\s*(?:,|and|&)\s*", text.strip(),
                         flags=re.IGNORECASE):
        match = re.fullmatch(r"(?:Epics?\s+)?(\d+)", part.strip(),
                             re.IGNORECASE)
        if match:
            refs.append(match.group(1))
    return refs


def validate_value_contracts(artifacts_dir: str | Path) -> dict[str, Any]:
    """Validate that every active epic has a standalone user-value contract.

    Retired epics (``status: removed``) are skipped. Returns a dict with
    ``valid`` (bool), ``epics`` (per-epic results), and ``errors``.
    """
    artifacts_dir = Path(artifacts_dir)
    epic_files, _ = _discover_artifact_files(artifacts_dir)
    results: list[dict[str, Any]] = []
    all_valid = True

    # Dependencies must resolve to active epics so predecessor ordering is
    # meaningful. Retired epics do not satisfy a dependency.
    active_epic_indices: set[int] = set()
    for epic_file in epic_files:
        epic_idx = _parse_epic_index(epic_file.name)
        if epic_idx is not None and not has_removed_status(epic_file):
            active_epic_indices.add(epic_idx)

    for epic_file in epic_files:
        epic_idx = _parse_epic_index(epic_file.name)
        entry: dict[str, Any] = {
            "file": epic_file.name,
            "epic_index": epic_idx,
            "title": _extract_title_from_file(epic_file),
            "size": "",
            "active": True,
            "valid": True,
            "violations": [],
        }
        if has_removed_status(epic_file):
            entry["active"] = False
            entry["skipped"] = True
            results.append(entry)
            continue

        try:
            sections = _extract_sections(epic_file)
        except OSError as exc:
            entry["valid"] = False
            entry["violations"].append({
                "code": "unreadable_epic",
                "message": f"cannot read {epic_file.name}: {exc}",
            })
            all_valid = False
            results.append(entry)
            continue

        entry["size"] = _epic_size(sections)
        contract = sections.get(_VALUE_CONTRACT_SECTION, "")
        violations: list[dict[str, str]] = entry["violations"]

        if not contract.strip():
            violations.append({
                "code": "missing_value_contract",
                "message": (f"{epic_file.name} has no '## "
                            f"{_VALUE_CONTRACT_SECTION}' section"),
            })
        else:
            fields = _parse_value_contract(contract)
            outcome = fields.get("user outcome", "")
            surface = fields.get("user-facing surface", "")
            validation = fields.get("standalone validation", "")
            deps_present = "dependencies" in fields
            deps = fields.get("dependencies", "")

            if _is_missing_contract_value(outcome):
                violations.append({
                    "code": "missing_user_outcome",
                    "message": f"{epic_file.name} has no user outcome",
                })
            if _is_missing_contract_value(surface):
                violations.append({
                    "code": "missing_user_facing_surface",
                    "message": f"{epic_file.name} has no user-facing surface",
                })
            if _is_missing_contract_value(validation):
                violations.append({
                    "code": "missing_standalone_validation",
                    "message": f"{epic_file.name} has no standalone validation",
                })
            elif _is_test_only_validation(validation):
                violations.append({
                    "code": "non_user_facing_validation",
                    "message": (f"{epic_file.name} standalone validation is "
                                f"not user-facing: "
                                f"{validation.splitlines()[0]}"),
                })
            deps_refs = (
                _extract_epic_refs_from_text(deps) if deps_present else [])
            if (not deps_present or not deps.strip()
                    or _is_template_placeholder(deps.strip())
                    or (not deps_refs
                        and not _VALID_NO_DEPENDENCY_RE.match(deps.strip()))):
                violations.append({
                    "code": "missing_dependencies",
                    "message": (f"{epic_file.name} does not declare its "
                                f"validation dependencies (use 'None' if "
                                f"there are none)"),
                })
            else:
                for ref in deps_refs:
                    ref_idx = int(ref)
                    if epic_idx is None:
                        violations.append({
                            "code": "invalid_dependency",
                            "message": (f"{epic_file.name} cannot "
                                        f"establish predecessor "
                                        f"ordering for Epic {ref}"),
                        })
                    elif ref_idx > epic_idx:
                        violations.append({
                            "code": "forward_dependency",
                            "message": (f"{epic_file.name} depends on "
                                        f"later Epic {ref} for "
                                        f"validation"),
                        })
                    elif ref_idx == epic_idx:
                        violations.append({
                            "code": "self_dependency",
                            "message": (f"{epic_file.name} depends on "
                                        f"itself for validation"),
                        })
                    elif ref_idx not in active_epic_indices:
                        violations.append({
                            "code": "unknown_dependency",
                            "message": (f"{epic_file.name} depends on "
                                        f"Epic {ref}, which is not an "
                                        f"active epic"),
                        })
            declared_deps: set[int] = {
                int(ref) for ref in deps_refs
            }

            if epic_idx is not None:
                reported_later_refs: set[str] = set()
                referenced_predecessors: set[int] = set()
                for match in _LATER_EPIC_VALIDATION_RE.finditer(validation):
                    before = re.split(
                        r"[.!?\n]", validation[:match.start()])[-1]
                    gap = match.group(0)
                    if _NEGATION_PREFIX_RE.search(before) or (
                            not gap.lower().startswith("not possible")
                            and _NEGATION_GAP_RE.search(gap)):
                        continue
                    for ref in _split_epic_list(match.group(1)):
                        ref_idx = int(ref)
                        if ref_idx > epic_idx:
                            if (ref not in reported_later_refs
                                    and not _is_negated_ref_occurrence(
                                        gap, match.start(1), gap, ref)):
                                violations.append({
                                    "code": "validation_requires_later_epic",
                                    "message": (f"{epic_file.name} "
                                                f"standalone validation "
                                                f"requires later Epic {ref}"),
                                })
                                reported_later_refs.add(ref)
                    # A negated reference can hide a later reference in
                    # the same clause ("Requires not Epic 2 but Epic 3").
                    # Scan the rest of the clause so only the negated
                    # reference is excluded.
                    remainder = re.split(
                        r"[.!?\n;]", validation[match.end():])[0]
                    for ref_match in _VALUE_EPIC_REF_RE.finditer(remainder):
                        before_ref = remainder[:ref_match.start()]
                        verb_negated = bool(
                            _NEGATED_REQUIREMENT_RE.search(before_ref))
                        for ref in _split_epic_list(ref_match.group(1)):
                            ref_idx = int(ref)
                            if ref_idx > epic_idx:
                                if (ref not in reported_later_refs
                                        and not verb_negated
                                        and not _is_negated_ref_occurrence(
                                            remainder, ref_match.start(),
                                            ref_match.group(0), ref)):
                                    violations.append({
                                        "code": (
                                            "validation_requires_later_epic"),
                                        "message": (
                                            f"{epic_file.name} standalone "
                                            f"validation requires later "
                                            f"Epic {ref}"),
                                    })
                                    reported_later_refs.add(ref)
                # Predecessor references may appear outside requirement
                # phrasing (e.g. "Use the API from Epic 1"). Scan the
                # full validation field, excluding negated references.
                for ref in _positive_epic_refs(validation):
                    ref_idx = int(ref)
                    if ref_idx < epic_idx:
                        referenced_predecessors.add(ref_idx)
                    elif (ref_idx > epic_idx
                            and ref not in reported_later_refs):
                        violations.append({
                            "code": "validation_requires_later_epic",
                            "message": (f"{epic_file.name} standalone "
                                        f"validation requires later "
                                        f"Epic {ref}"),
                        })
                        reported_later_refs.add(ref)
                for ref_idx in sorted(referenced_predecessors - declared_deps):
                    violations.append({
                        "code": "undeclared_validation_dependency",
                        "message": (f"{epic_file.name} standalone "
                                    f"validation uses Epic {ref_idx} but "
                                    f"Dependencies does not declare it"),
                    })

        entry["valid"] = not violations
        if not entry["valid"]:
            all_valid = False
        results.append(entry)

    return {"valid": all_valid, "epics": results, "errors": []}


# ---------------------------------------------------------------------------
# Creation-order planning
# ---------------------------------------------------------------------------


def _extract_story_refs(text: str) -> list[str]:
    """Extract qualified story references (e.g. '1.01') from text.

    Matches the same ``Story N.NN`` / ``Stories N.NN, M.MM`` syntax
    used by ``resolve_refs``.
    """
    refs: list[str] = []
    for m in _STORY_REF_RE.finditer(text):
        for part in m.group(1).split(","):
            part = part.strip()
            if part:
                refs.append(part)
    return refs


def _extract_epic_refs(text: str) -> list[str]:
    """Extract epic index references (e.g. '1', '2') from text.

    Matches the same ``Epic N`` / ``Epics N, M`` syntax used by
    ``resolve_refs``.  Returns integer strings like ``['1', '2']``.
    """
    refs: list[str] = []
    for m in _EPIC_REF_RE.finditer(text):
        refs.extend(_split_epic_list(m.group(1)))
    return refs


# Pattern: native Jira issue keys (e.g. "PROJ-123", "EDM-456")
_JIRA_KEY_RE = re.compile(r"\b([A-Z][A-Z0-9]+-\d+)\b")


def extract_required_refs(
    filepath: Path,
    story_title: str = "",
) -> dict[str, Any]:
    """Extract required refs from a story artifact file.

    Reads the file at *filepath*, extracts Dependencies (Story and Epic
    refs) and Contributing stories (DOCS only), and identifies native
    Jira keys.

    Returns a dict with:
    - ``refs``: list of qualified ref IDs (``story-N.NN``, ``epic-N``)
    - ``native_keys``: list of native Jira keys found (e.g. ``PROJ-123``)
    - ``error``: str or None — set on file-not-found or read failure

    The *story_title* is used to detect ``[DOCS]`` type for Contributing
    stories extraction.  If empty, the title is read from the file's
    ``# ...`` heading.
    """
    result: dict[str, Any] = {"refs": [], "native_keys": [], "error": None}
    try:
        content = filepath.read_text(encoding="utf-8")
    except OSError as exc:
        result["error"] = f"cannot read artifact {filepath}: {exc}"
        return result

    sections = _extract_sections_from_text(content)
    refs: list[str] = []
    native_keys: list[str] = []

    deps_text = sections.get("Dependencies", "")
    if deps_text:
        for sref in _extract_story_refs(deps_text):
            refs.append(f"story-{sref}")
        for eref in _extract_epic_refs(deps_text):
            refs.append(f"epic-{eref}")
        for jm in _JIRA_KEY_RE.finditer(deps_text):
            native_keys.append(jm.group(1))

    # Detect story type for Contributing-stories extraction
    if not story_title:
        for cline in content.splitlines():
            cs = cline.strip()
            if cs.startswith("# "):
                story_title = cs[2:].strip()
                break
    m = re.search(r"\[(\w+)\]", story_title)
    story_type = (m.group(1) if m else "").upper()
    if story_type == "DOCS":
        design_ref = sections.get("Design Reference", "")
        for line in design_ref.splitlines():
            stripped = line.strip()
            # Normalize supported Markdown list-item prefixes
            # (``- ``, ``* ``, ``+ ``) so a line like
            # ``- Contributing stories: Story 1.02`` is not ignored.
            for list_prefix in ("- ", "* ", "+ "):
                if stripped.startswith(list_prefix):
                    stripped = stripped[len(list_prefix):].strip()
                    break
            if stripped.startswith("Contributing stories:"):
                contrib_text = stripped.split(":", 1)[1]
                for sref in _extract_story_refs(contrib_text):
                    refs.append(f"story-{sref}")
                for eref in _extract_epic_refs(contrib_text):
                    refs.append(f"epic-{eref}")
                for jm in _JIRA_KEY_RE.finditer(contrib_text):
                    native_keys.append(jm.group(1))

    result["refs"] = refs
    result["native_keys"] = native_keys
    return result


def _detect_self_refs(
    own_qid: str,
    refs: list[str],
    native_keys: list[str],
    own_jira_key: str,
    available: dict[str, str],
) -> list[str]:
    """Detect self-references among a story's extracted refs.

    A self-reference is any ref that resolves to the story itself:

    - Direct match: a qualified ref equal to *own_qid*.
    - Native key match: a native Jira key equal to *own_jira_key*.
    - Resolved alias: a qualified ref whose manifest-mapped Jira key
      equals *own_jira_key*.

    Must be called BEFORE available-key satisfaction shortcuts so that
    mapped self-refs are not silently treated as satisfied dependencies.

    Returns a deduplicated list of self-referencing identifiers (empty
    if no self-references detected).
    """
    seen: set[str] = set()
    self_refs: list[str] = []

    for ref in refs:
        if ref == own_qid:
            if ref not in seen:
                seen.add(ref)
                self_refs.append(ref)
        elif (own_jira_key
              and ref in available
              and available[ref] == own_jira_key):
            if ref not in seen:
                seen.add(ref)
                self_refs.append(ref)

    if own_jira_key:
        for nk in native_keys:
            if nk == own_jira_key and nk not in seen:
                seen.add(nk)
                self_refs.append(nk)

    return self_refs


def plan_creation_order(
    items: list[dict[str, Any]],
    artifacts_dir: str | Path,
    manifest: dict[str, Any] | None,
) -> dict[str, Any]:
    """Plan a dependency-first creation order for new stories.

    Reads Dependencies and Contributing stories from each story that
    needs a Jira key.  Produces a topologically sorted creation plan so
    prerequisites are created before their dependents in a single
    ``/sync`` invocation.

    Returns a dict with:

    - ``ordered``: list of story items in prerequisite-first order.
    - ``blocked``: list of ``{"item": <item>, "missing": [<ref>, ...],
      "reason": <str>}`` for stories that cannot proceed.
    - ``errors``: list of human-readable diagnostic strings (cycles,
      missing local targets, unreadable sources).
    - ``satisfied_keys``: dict of ``story-N.NN`` / ``epic-N`` → Jira
      key already available (from manifest or item jira_key).

    Exit semantics: if ``errors`` is non-empty the plan is invalid and
    no Jira writes should proceed until resolved.
    """
    artifacts_dir = Path(artifacts_dir)
    stories_dir = artifacts_dir / "06-stories"

    # ── Available keys (already-synced or in-item) ──────────────
    available: dict[str, str] = {}
    if manifest:
        available = _build_ref_lookup(manifest)

    # Index items by qualified story ID; record existing keys.
    # Actionable items (new/changed/reopened) with unparseable parent
    # identity are structural errors — report them rather than
    # silently dropping planned work.
    item_by_id: dict[str, dict[str, Any]] = {}
    identity_errors: list[str] = []
    for item in items:
        if item.get("type") != "story":
            continue
        eidx = item.get("epic_index")
        sidx = item.get("story_index")
        if eidx is None or sidx is None:
            cat = item.get("category", "")
            if cat in ("new", "changed", "reopened"):
                identity_errors.append(
                    f"story '{item.get('file', '?')}' has no valid "
                    f"qualified ID (epic_index={eidx}, "
                    f"story_index={sidx}) — cannot plan Jira "
                    f"operations for this item")
            continue
        qid = f"story-{eidx}.{sidx:02d}"
        item_by_id[qid] = item
        jira_key = item.get("jira_key")
        if jira_key:
            available[qid] = jira_key

    # ── Locate story artifact file from change-plan item ────────
    def _find_story_path(item: dict[str, Any]) -> Path | None:
        """Resolve story file using the item's ``file`` field
        (same identity used by detect_changes)."""
        rel = item.get("file", "")
        if not rel:
            return None
        candidate = stories_dir / rel
        return candidate if candidate.is_file() else None

    # ── Extract required refs from a story artifact ─────────────
    errors: list[str] = list(identity_errors)
    # Track stories with unreadable/missing source files
    unreadable_sources: set[str] = set()
    # Track native Jira keys per story for self-reference detection
    native_keys_by_qid: dict[str, list[str]] = {}
    # Track stories with invalid self-references (for accurate diagnostics)
    has_self_ref: dict[str, list[str]] = {}

    def _get_required_refs(
        item: dict[str, Any], qid: str,
    ) -> list[str]:
        """Return qualified ref strings using the shared extractor."""
        path = _find_story_path(item)
        if path is None:
            errors.append(
                f"{qid}: artifact file not found at "
                f"{stories_dir / item.get('file', '?')}")
            unreadable_sources.add(qid)
            return []
        extraction = extract_required_refs(
            path, story_title=item.get("title", ""))
        if extraction["error"]:
            errors.append(f"{qid}: {extraction['error']}")
            unreadable_sources.add(qid)
            return []
        # Record native Jira keys as available
        for jkey in extraction["native_keys"]:
            available.setdefault(jkey, jkey)
        native_keys_by_qid[qid] = extraction["native_keys"]
        return extraction["refs"]

    # ── Classify stories ────────────────────────────────────────
    needs_creation: dict[str, dict[str, Any]] = {}
    for qid, item in item_by_id.items():
        if item.get("category") == "new" and qid not in available:
            needs_creation[qid] = item

    needs_write: dict[str, dict[str, Any]] = {}
    for qid, item in item_by_id.items():
        cat = item.get("category", "")
        if cat in ("changed", "reopened"):
            needs_write[qid] = item

    # ── Index epic items for epic-ref availability ───────────────
    epic_items_by_idx: dict[int, dict[str, Any]] = {}
    for item in items:
        if item.get("type") == "epic":
            eidx = item.get("epic_index")
            if eidx is not None:
                epic_items_by_idx[eidx] = item

    # ── Build dependency graph ──────────────────────────────────
    deps_graph: dict[str, list[str]] = {}
    # Track stories with hard-unavailable refs (must be excluded)
    has_unavailable_ref: set[str] = set()
    # Track actual unavailable ref IDs per story (for blocked[].missing)
    unavailable_ref_ids: dict[str, list[str]] = {}

    # ── Owning-parent preflight ────────────────────────────────
    # Every new story needs an owning epic: either already keyed in
    # the manifest (available), or a new epic that will be created
    # in Step 5 (epic_items_by_idx).  Stories whose owning epic has
    # neither are structural errors — they cannot be created.
    for qid, item in needs_creation.items():
        eidx = item.get("epic_index")
        if eidx is None:
            continue  # Already caught by identity_errors above
        epic_ref = f"epic-{eidx}"
        if epic_ref in available:
            continue  # Epic already has a Jira key
        if epic_items_by_idx.get(eidx) is not None:
            continue  # Epic will be created in Step 5
        errors.append(
            f"{qid} requires owning {epic_ref} which has no "
            f"source artifact and no manifest key — "
            f"cannot create story without a parent epic")
        has_unavailable_ref.add(qid)
        unavailable_ref_ids.setdefault(qid, []).append(epic_ref)

    for qid, item in needs_creation.items():
        raw_refs = _get_required_refs(item, qid)
        # Self-reference detection (before available-key shortcuts)
        own_key = item.get("jira_key", "") or available.get(qid, "")
        self_refs = _detect_self_refs(
            qid, raw_refs, native_keys_by_qid.get(qid, []),
            own_key, available)
        if self_refs:
            errors.append(
                f"{qid} contains invalid self-reference: "
                f"{', '.join(self_refs)}")
            has_self_ref[qid] = self_refs
            has_unavailable_ref.add(qid)
            deps_graph[qid] = []
            continue
        unsatisfied: list[str] = []
        for ref_qid in raw_refs:
            if ref_qid in available:
                continue  # Already satisfied
            if ref_qid.startswith("story-"):
                if ref_qid in needs_creation:
                    unsatisfied.append(ref_qid)
                elif ref_qid in item_by_id:
                    cat = item_by_id[ref_qid].get("category", "")
                    errors.append(
                        f"{qid} requires {ref_qid} which has no "
                        f"usable Jira key (category: {cat})")
                    has_unavailable_ref.add(qid)
                    unavailable_ref_ids.setdefault(qid, []).append(
                        ref_qid)
                else:
                    errors.append(
                        f"{qid} requires {ref_qid} which does not "
                        f"exist in artifacts or manifest")
                    has_unavailable_ref.add(qid)
                    unavailable_ref_ids.setdefault(qid, []).append(
                        ref_qid)
            elif ref_qid.startswith("epic-"):
                # Epic ref: check if this epic index has a mapped key
                # or is a new epic that will be created in Step 5
                epic_idx_str = ref_qid.split("-", 1)[1]
                try:
                    epic_idx = int(epic_idx_str)
                except ValueError:
                    errors.append(
                        f"{qid} references invalid epic: {ref_qid}")
                    has_unavailable_ref.add(qid)
                    unavailable_ref_ids.setdefault(qid, []).append(
                        ref_qid)
                    continue
                epic_item = epic_items_by_idx.get(epic_idx)
                if epic_item is not None:
                    ecat = epic_item.get("category", "")
                    if ecat == "new":
                        # Will be created in Step 5; treat as planned
                        pass
                    elif epic_item.get("jira_key"):
                        available[ref_qid] = epic_item["jira_key"]
                    else:
                        errors.append(
                            f"{qid} requires {ref_qid} which has no "
                            f"usable Jira key (category: {ecat})")
                        has_unavailable_ref.add(qid)
                        unavailable_ref_ids.setdefault(qid, []).append(
                            ref_qid)
                elif ref_qid not in available:
                    errors.append(
                        f"{qid} requires {ref_qid} which does not "
                        f"exist in artifacts or manifest")
                    has_unavailable_ref.add(qid)
                    unavailable_ref_ids.setdefault(qid, []).append(
                        ref_qid)
            # else: native Jira key already handled in _get_required_refs
        deps_graph[qid] = unsatisfied

    # Check changed/reopened stories for unavailable refs
    blocked_writes: list[dict[str, Any]] = []
    for qid, item in needs_write.items():
        raw_refs = _get_required_refs(item, qid)
        # Self-reference detection (before available-key shortcuts)
        own_key = item.get("jira_key", "") or available.get(qid, "")
        self_refs = _detect_self_refs(
            qid, raw_refs, native_keys_by_qid.get(qid, []),
            own_key, available)
        if self_refs:
            blocked_writes.append({
                "item": item, "missing": [],
                "invalid_refs": self_refs,
                "reason": f"invalid self-reference: "
                          f"{', '.join(self_refs)}"})
            errors.append(
                f"{qid} (category: {item.get('category', '?')}) "
                f"contains invalid self-reference: "
                f"{', '.join(self_refs)}")
            continue
        missing: list[str] = []
        for ref_qid in raw_refs:
            if ref_qid in available:
                continue
            if ref_qid.startswith("story-"):
                if ref_qid not in needs_creation:
                    missing.append(ref_qid)
            elif ref_qid.startswith("epic-"):
                epic_idx_str = ref_qid.split("-", 1)[1]
                try:
                    epic_idx = int(epic_idx_str)
                except ValueError:
                    missing.append(ref_qid)
                    continue
                epic_item = epic_items_by_idx.get(epic_idx)
                if epic_item is None or (
                        epic_item.get("category") != "new"
                        and not epic_item.get("jira_key")):
                    missing.append(ref_qid)
        if missing:
            blocked_writes.append({
                "item": item, "missing": missing,
                "reason": "required reference has no usable key "
                          "and is not in the approved creation plan"})
            for mref in missing:
                errors.append(
                    f"{qid} (category: {item.get('category', '?')}) "
                    f"requires {mref} which has no usable key and "
                    f"is not in the approved creation plan")

    # ── Exclude stories with unavailable refs and their dependents ─
    # Stories with hard-unavailable refs or unreadable sources cannot
    # proceed; transitively block any story that depends on them.
    preflight_blocked: set[str] = set(has_unavailable_ref) | unreadable_sources
    if preflight_blocked:
        # Build forward adjacency from needs_creation deps_graph
        fwd: dict[str, list[str]] = {qid: [] for qid in needs_creation}
        for qid, dep_list in deps_graph.items():
            for dep_qid in dep_list:
                if dep_qid in needs_creation:
                    fwd[dep_qid].append(qid)
        # BFS from preflight_blocked to find all transitively blocked
        expand_queue = sorted(preflight_blocked)
        while expand_queue:
            node = expand_queue.pop(0)
            for dependent in fwd.get(node, []):
                if dependent not in preflight_blocked:
                    preflight_blocked.add(dependent)
                    expand_queue.append(dependent)

    # Eligible set for topological sort: needs_creation minus blocked
    eligible: dict[str, dict[str, Any]] = {
        qid: item for qid, item in needs_creation.items()
        if qid not in preflight_blocked
    }

    # ── Topological sort (Kahn's algorithm) ─────────────────────
    in_degree: dict[str, int] = {qid: 0 for qid in eligible}
    adj: dict[str, list[str]] = {qid: [] for qid in eligible}
    for qid in eligible:
        for dep_qid in deps_graph.get(qid, []):
            if dep_qid in eligible:
                adj[dep_qid].append(qid)
                in_degree[qid] = in_degree.get(qid, 0) + 1

    queue: list[str] = sorted(
        qid for qid, deg in in_degree.items() if deg == 0)
    ordered_ids: list[str] = []
    while queue:
        node = queue.pop(0)
        ordered_ids.append(node)
        for dependent in sorted(adj.get(node, [])):
            in_degree[dependent] -= 1
            if in_degree[dependent] == 0:
                queue.append(dependent)
        queue.sort()

    # ── Distinguish real cycles from downstream-blocked ─────────
    ordered_set = set(ordered_ids)
    not_ordered = {qid for qid in eligible if qid not in ordered_set}
    if not_ordered:
        # Find actual cycle participants: a node is in a cycle if it
        # can reach itself via deps_graph edges within not_ordered.
        cycle_members: set[str] = set()
        for start in sorted(not_ordered):
            # BFS/DFS from start's dependencies to see if start is
            # reachable (= cycle)
            visited: set[str] = set()
            stack = []
            for dep in deps_graph.get(start, []):
                if dep in not_ordered:
                    stack.append(dep)
            while stack:
                node = stack.pop()
                if node in visited:
                    continue
                visited.add(node)
                if node == start:
                    break  # Found cycle back to start
                for dep in deps_graph.get(node, []):
                    if dep in not_ordered:
                        stack.append(dep)
            if start in visited:
                cycle_members.add(start)

        if cycle_members:
            errors.append(
                f"Creation cycle detected among: "
                f"{', '.join(sorted(cycle_members))}")

        downstream_only = not_ordered - cycle_members
        if downstream_only:
            for qid in sorted(downstream_only):
                errors.append(
                    f"{qid} blocked: depends on items that cannot "
                    f"be created (cycle or unavailable target)")

    # ── Build results ───────────────────────────────────────────
    ordered_items = [eligible[qid] for qid in ordered_ids]

    blocked: list[dict[str, Any]] = []
    # Preflight-blocked stories (unavailable refs and their dependents)
    for qid in sorted(preflight_blocked):
        if qid in needs_creation:
            # Self-ref stories: use accurate reason and invalid IDs
            if qid in has_self_ref:
                blocked.append({
                    "item": needs_creation[qid],
                    "missing": [],
                    "invalid_refs": has_self_ref[qid],
                    "reason": f"invalid self-reference: "
                              f"{', '.join(has_self_ref[qid])}"})
                continue
            missing_refs = [d for d in deps_graph.get(qid, [])
                           if d not in available and d not in ordered_set]
            # Include actual unavailable ref IDs (external targets not
            # in the graph) alongside blocked graph prerequisites.
            if qid in unavailable_ref_ids:
                for uid in unavailable_ref_ids[qid]:
                    if uid not in missing_refs:
                        missing_refs.append(uid)
            # Source-read failures: reason without fake ID in missing
            if qid in unreadable_sources:
                blocked.append({
                    "item": needs_creation[qid],
                    "missing": missing_refs,
                    "reason": "source file unreadable or missing"})
                continue
            blocked.append({
                "item": needs_creation[qid],
                "missing": missing_refs,
                "reason": "unavailable prerequisite"
                          if qid in has_unavailable_ref
                          else "depends on story with unavailable prerequisite"})
    # Cycle-blocked stories
    all_blocked_ids = preflight_blocked | not_ordered
    for qid in sorted(not_ordered):
        missing = [d for d in deps_graph.get(qid, [])
                   if d not in available and d not in ordered_set]
        blocked.append({
            "item": eligible[qid],
            "missing": missing,
            "reason": "cycle or unavailable prerequisite"})
    blocked.extend(blocked_writes)

    return {
        "ordered": ordered_items,
        "blocked": blocked,
        "errors": errors,
        "satisfied_keys": dict(available),
    }


# ---------------------------------------------------------------------------
# Reference-availability check (runtime guard for Steps 6a/6b)
# ---------------------------------------------------------------------------


def check_ref_availability(
    story_qids: list[str],
    artifacts_dir: str | Path,
    manifest_path: str | Path,
) -> dict[str, Any]:
    """Check whether referenced stories/epics have Jira keys.

    Reloads the manifest fresh from *manifest_path* (no cached copy).
    For each story in *story_qids* (qualified IDs like ``story-1.01``),
    reads its artifact file, extracts required refs (Dependencies and
    Contributing stories for DOCS), and checks each against the
    current manifest.  Also verifies that the owning epic has a Jira
    key (required for story creation).

    Returns a dict with:

    - ``ready``: list of ``{"qid": ..., "refs": {...}}`` — stories
      whose refs and owning epic are all available.
    - ``blocked``: list of ``{"qid": ..., "missing": [...], "reason":
      ...}`` — stories with unavailable refs or owning epic.

    **Invariants**: never mutates the manifest or source files; native
    Jira keys in Dependencies are always treated as available.
    """
    artifacts_dir = Path(artifacts_dir)
    stories_dir = artifacts_dir / "06-stories"
    manifest = load_manifest(Path(manifest_path))
    available: dict[str, str] = {}
    if manifest:
        available = _build_ref_lookup(manifest)

    ready: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []

    for qid in story_qids:
        # Parse epic_index and story_index from qualified ID
        m = re.fullmatch(r"story-(\d+)\.(\d+)", qid)
        if not m:
            blocked.append({
                "qid": qid, "missing": [],
                "reason": f"invalid qualified ID: {qid}"})
            continue
        epic_idx = int(m.group(1))
        story_idx = int(m.group(2))

        # Find the story artifact file using item file identity
        epic_dir = stories_dir / f"epic-{epic_idx}"
        if not epic_dir.is_dir():
            blocked.append({
                "qid": qid, "missing": [],
                "reason": f"epic directory not found: epic-{epic_idx}"})
            continue
        story_pattern = f"story-{story_idx:02d}-*.md"
        candidates = sorted(epic_dir.glob(story_pattern))
        if not candidates:
            blocked.append({
                "qid": qid, "missing": [],
                "reason": f"artifact file not found for {qid}"})
            continue
        if len(candidates) > 1:
            blocked.append({
                "qid": qid, "missing": [],
                "reason": f"ambiguous: multiple files match {qid}: "
                          f"{', '.join(c.name for c in candidates)}"})
            continue
        path = candidates[0]

        # Use shared extractor
        extraction = extract_required_refs(path, story_title="")
        if extraction["error"]:
            blocked.append({
                "qid": qid, "missing": [],
                "reason": extraction["error"]})
            continue
        refs = extraction["refs"]
        native_keys = extraction["native_keys"]

        # Self-reference detection (before available-key shortcuts)
        # Use canonical qid for own-key lookup (input qid may be
        # non-canonical, e.g. "story-1.1" vs canonical "story-1.01")
        canonical_qid = f"story-{epic_idx}.{story_idx:02d}"
        own_key = available.get(canonical_qid, "")
        self_refs = _detect_self_refs(
            canonical_qid, refs, native_keys, own_key, available)
        if self_refs:
            blocked.append({
                "qid": qid, "missing": [],
                "invalid_refs": self_refs,
                "reason": f"invalid self-reference: "
                          f"{', '.join(self_refs)}"})
            continue

        # Native Jira keys are always available
        for jkey in native_keys:
            available.setdefault(jkey, jkey)

        # Check owning epic has a key (for creation)
        epic_key_ref = f"epic-{epic_idx}"
        missing: list[str] = []
        if epic_key_ref not in available:
            missing.append(epic_key_ref)

        # Check all refs
        for ref_qid in refs:
            if ref_qid not in available:
                missing.append(ref_qid)

        if missing:
            blocked.append({
                "qid": qid, "missing": missing,
                "reason": "required reference or owning epic has no "
                          "usable Jira key"})
        else:
            ready.append({
                "qid": qid,
                "refs": {r: available.get(r, "") for r in refs},
            })

    return {"ready": ready, "blocked": blocked}


# ---------------------------------------------------------------------------
# Description rendering
# ---------------------------------------------------------------------------

def _extract_sections(filepath: Path) -> dict[str, str]:
    """Extract markdown sections from a file (heading -> content).

    Skips headings inside fenced code blocks (``` ... ```) to avoid
    treating example code as real sections.

    Content between ``# Title`` and the first ``##`` section is stored
    under the key ``_preamble`` — this captures the user story text that
    the decompose template places directly after the title heading.
    """
    content = _read_file_content(filepath)
    return _extract_sections_from_text(content)


def _extract_sections_from_text(text: str) -> dict[str, str]:
    """Extract markdown sections from text content.

    See ``_extract_sections`` for semantics.
    """
    sections: dict[str, str] = {}
    current_heading: str | None = None
    current_lines: list[str] = []
    in_frontmatter = False
    in_code_fence = False
    seen_title = False

    for raw_line in text.splitlines(keepends=True):
        line = raw_line.rstrip("\n")
        stripped = line.strip()

        # Frontmatter
        if stripped == "---":
            if not seen_title and not in_frontmatter and not in_code_fence:
                in_frontmatter = True
                continue
            elif in_frontmatter:
                in_frontmatter = False
                continue
        if in_frontmatter:
            continue

        # Fenced code blocks
        if stripped.startswith("```"):
            in_code_fence = not in_code_fence
            if current_heading is not None:
                current_lines.append(line)
            continue
        if in_code_fence:
            if current_heading is not None:
                current_lines.append(line)
            continue

        # Headings
        if stripped.startswith("## "):
            if current_heading is not None:
                sections[current_heading] = "\n".join(current_lines).strip()
            current_heading = stripped[3:].strip()
            current_lines = []
            seen_title = True
        elif stripped.startswith("# "):
            if current_heading is not None:
                sections[current_heading] = "\n".join(current_lines).strip()
            # Store content after # title under _preamble
            current_heading = "_preamble"
            current_lines = []
            seen_title = True
        elif current_heading is not None:
            current_lines.append(line)

    if current_heading is not None:
        sections[current_heading] = "\n".join(current_lines).strip()

    return sections


def render_epic_description(
    epic_path: str | Path,
    manifest: dict[str, Any] | None,
    design_doc_link: str = "",
    feature_key: str = "",
    *,
    _content: str | None = None,
) -> str:
    """Render a Jira-ready epic description from an artifact file.

    When ``_content`` is provided, sections are extracted from it instead
    of reading the file again (used by ``prepare`` for snapshot
    consistency).
    """
    epic_path = Path(epic_path)
    if _content is not None:
        sections = _extract_sections_from_text(_content)
    else:
        sections = _extract_sections(epic_path)

    summary_text = sections.get("Summary", "")
    value_contract_text = sections.get(_VALUE_CONTRACT_SECTION, "")
    ac_text = sections.get("Acceptance Criteria", "")

    parts = ["## Summary", "", summary_text, ""]
    if value_contract_text:
        parts.extend([
            f"## {_VALUE_CONTRACT_SECTION}", "", value_contract_text, "",
        ])
    if ac_text:
        parts.extend(["## Acceptance Criteria", "", ac_text, ""])

    parts.extend([
        "## Design Reference", "",
        f"Design document: {design_doc_link}" if design_doc_link else "Design document:",
        f"Feature: {feature_key}" if feature_key else "Feature:",
    ])

    description = "\n".join(parts)
    description = resolve_refs(description, manifest or {})
    return description


def render_story_description(
    story_path: str | Path,
    manifest: dict[str, Any] | None,
    design_doc_link: str = "",
    epic_jira_key: str = "",
    story_type: str = "",
    *,
    _content: str | None = None,
) -> str:
    """Render a Jira-ready story description from an artifact file.

    ``story_type`` should be the story prefix (DEV, UI, UX, QE, CI, DOCS).
    If not provided, it is inferred from the story title.
    """
    story_path = Path(story_path)
    if _content is not None:
        sections = _extract_sections_from_text(_content)
        # Parse frontmatter from content string for metadata
        fm: dict[str, str] = {}
        if _content.startswith("---\n"):
            end = _content.find("\n---\n", 4)
            if end != -1:
                for fmline in _content[4:end].splitlines():
                    if ":" in fmline:
                        k, _, v = fmline.partition(":")
                        fm[k.strip()] = v.strip()
    else:
        sections = _extract_sections(story_path)
        try:
            fm = read_frontmatter(story_path)
        except OSError:
            fm = {}

    # Infer type from title if not provided.
    # Canonical decompose title: "# Story 1.01: [DEV] Scaffold"
    # The prefix is after ":" — extract from _preamble source or file title.
    if not story_type:
        # Try extracting from the raw content/file title
        raw_title = ""
        if _content is not None:
            for cline in _content.splitlines():
                cs = cline.strip()
                if cs.startswith("# "):
                    raw_title = cs[2:].strip()
                    break
        else:
            raw_title = _extract_title_from_file(story_path)
        # Match [PREFIX] anywhere in the title (handles "Story 1.01: [DEV] ...")
        m = re.search(r"\[(\w+)\]", raw_title)
        story_type = m.group(1) if m else ""

    is_docs = story_type.upper() == "DOCS"

    parts: list[str] = []

    # User Story section — decompose template places the user story
    # directly after the # title (no ## User Story heading), so it ends
    # up in _preamble. Wrap it in ## User Story for the Jira description.
    user_story = sections.get("User Story", "") or sections.get("_preamble", "")
    if user_story:
        parts.extend(["## User Story", "", user_story, ""])

    # Acceptance Criteria
    ac = sections.get("Acceptance Criteria", "")
    if ac:
        parts.extend(["## Acceptance Criteria", "", ac, ""])

    if is_docs:
        doc_scope = sections.get("Documentation Scope", "")
        if doc_scope:
            parts.extend(["## Documentation Scope", "", doc_scope, ""])
        doc_inputs = sections.get("Documentation Inputs", "")
        if doc_inputs:
            parts.extend(["## Documentation Inputs", "", doc_inputs, ""])
    else:
        impl = sections.get("Implementation Guidance", "")
        if impl:
            parts.extend(["## Implementation Guidance", "", impl, ""])
        testing = sections.get("Testing Approach", "")
        if testing:
            parts.extend(["## Testing Approach", "", testing, ""])

    # Dependencies (both types)
    deps = sections.get("Dependencies", "")
    if deps:
        parts.extend(["## Dependencies", "", deps, ""])

    # Design Reference — preserve body fields and merge in provided links.
    # The canonical decompose template includes a Design Reference section
    # with Epic, PRD Requirements, Design section, Interface Changes, and
    # Validated by, but NO design document URL.  The caller provides the
    # URL via design_doc_link; merge it at the top of the section.
    design_ref = sections.get("Design Reference", "")
    if design_ref:
        ref_lines = ["## Design Reference", ""]
        # Insert design document link at top if provided and not already present
        if design_doc_link and "Design document:" not in design_ref:
            ref_lines.append(f"Design document: {design_doc_link}")
        # Merge epic_jira_key: replace local "Epic: Epic N — title" with Jira key
        if epic_jira_key:
            updated_ref = re.sub(
                r"^(Epic:\s*)Epic \d+.*$",
                rf"\g<1>{epic_jira_key}",
                design_ref,
                flags=re.MULTILINE,
            )
            ref_lines.append(updated_ref)
        else:
            ref_lines.append(design_ref)
        parts.extend(ref_lines)
    else:
        ref_parts = [
            "## Design Reference", "",
            f"Design document: {design_doc_link}" if design_doc_link else "Design document:",
            f"Epic: {epic_jira_key}" if epic_jira_key else "Epic:",
        ]
        if fm.get("prd_requirements"):
            ref_parts.append(f"PRD Requirements: {fm['prd_requirements']}")
        if fm.get("design_section"):
            ref_parts.append(f"Design section: {fm['design_section']}")
        parts.extend(ref_parts)

    description = "\n".join(parts)
    description = resolve_refs(description, manifest or {})
    return description


# ---------------------------------------------------------------------------
# Prepare (snapshot-consistent hash + description)
# ---------------------------------------------------------------------------

def prepare(
    artifact_path: str | Path,
    manifest_path: str | Path,
    item_type: str,
    design_doc_link: str = "",
    feature_key: str = "",
    epic_jira_key: str = "",
    story_type: str = "",
) -> dict[str, str]:
    """Read a file once and return its hash, rendered description, and metadata.

    Guarantees that ``content_hash`` corresponds to exactly the content
    used to produce ``description``.  The caller should pass this hash
    to ``update-manifest`` after a successful Jira write.

    Returns a dict with:
    - ``content_hash``: SHA-256 of the raw file bytes
    - ``description``: rendered Jira-ready description
    - ``title``: raw artifact title (from ``# ...`` heading)
    - ``summary``: Jira-ready summary field (epic title without
      numbering; story ``[PREFIX] title`` without numbering)
    - ``size``: T-Shirt size (epics only)
    - ``story_type``: detected prefix like ``DEV``, ``DOCS`` (stories)
    - ``dependencies``: raw Dependencies section text with refs resolved

    The caller uses ``summary`` as the Jira Summary field and all other
    metadata directly from this output — no re-reading the file.
    """
    artifact_path = Path(artifact_path)
    raw_bytes = artifact_path.read_bytes()
    content_hash = _hash_bytes(raw_bytes)
    content_text = raw_bytes.decode("utf-8")

    manifest = load_manifest(manifest_path)
    sections = _extract_sections_from_text(content_text)

    # Extract raw title from snapshot
    raw_title = ""
    for cline in content_text.splitlines():
        cs = cline.strip()
        if cs.startswith("# "):
            raw_title = cs[2:].strip()
            break

    result: dict[str, str] = {
        "content_hash": content_hash,
        "title": raw_title,
    }

    if item_type == "epic":
        # Validate essential epic sections
        if not sections.get("Summary", "").strip():
            fail(f"Epic artifact missing required Summary section: "
                 f"{artifact_path}")
        if not sections.get("Acceptance Criteria", "").strip():
            fail(f"Epic artifact missing required Acceptance Criteria "
                 f"section: {artifact_path}")

        description = render_epic_description(
            artifact_path, manifest,
            design_doc_link=design_doc_link,
            feature_key=feature_key,
            _content=content_text,
        )
        # Jira summary: strip "Epic N " or "Epic N: " prefix
        jira_summary = re.sub(r"^Epic\s+\d+[:\s]*", "", raw_title).strip()
        result["summary"] = jira_summary

        # Extract T-Shirt Size from preamble (same-line, non-empty)
        preamble = sections.get("_preamble", "")
        size_match = re.search(
            r"\*\*T-Shirt Size:\*\*[ \t]*(\S+)", preamble)
        if not size_match:
            fail(f"Epic artifact missing required T-Shirt Size field: "
                 f"{artifact_path}")
        result["size"] = size_match.group(1)
    else:
        # Detect story type from title
        detected_type = story_type
        if not detected_type:
            m = re.search(r"\[(\w+)\]", raw_title)
            detected_type = m.group(1) if m else ""
        result["story_type"] = detected_type

        is_docs = detected_type.upper() == "DOCS"

        # Validate essential story sections
        has_user_story = (sections.get("User Story", "").strip()
                          or sections.get("_preamble", "").strip())
        if not has_user_story:
            fail(f"Story artifact missing required User Story content: "
                 f"{artifact_path}")
        if not sections.get("Acceptance Criteria", "").strip():
            fail(f"Story artifact missing required Acceptance Criteria "
                 f"section: {artifact_path}")
        if is_docs and not sections.get("Documentation Scope", "").strip():
            fail(f"DOCS story missing required Documentation Scope "
                 f"section: {artifact_path}")

        description = render_story_description(
            artifact_path, manifest,
            design_doc_link=design_doc_link,
            epic_jira_key=epic_jira_key,
            story_type=detected_type,
            _content=content_text,
        )

        # Jira summary: "[PREFIX] title" — strip "Story N.NN: " prefix
        jira_summary = re.sub(r"^Story\s+\d+\.\d+:\s*", "", raw_title).strip()
        result["summary"] = jira_summary

        # Dependencies text with refs resolved (for issue links)
        deps_text = sections.get("Dependencies", "")
        if deps_text:
            deps_text = resolve_refs(deps_text, manifest or {})
        result["dependencies"] = deps_text

    result["description"] = description
    return result


# ---------------------------------------------------------------------------
# Manifest updates
# ---------------------------------------------------------------------------

def update_manifest(
    manifest_path: str | Path,
    operation: str,
    artifact_file: str,
    jira_key: str,
    content_hash: str,
    item_type: str = "epic",
    title: str = "",
    size: str = "",
    epic_file: str = "",
    feature_key: str = "",
) -> dict[str, Any]:
    """Record a single successful Jira operation in the manifest.

    This is the per-item checkpoint: called only after a Jira operation
    succeeds.  The ``content_hash`` must be the hash of the file content
    that was actually submitted to Jira, not a freshly recomputed hash
    that might reflect subsequent edits.

    ``operation`` must be one of: ``create``, ``update``, ``close``.
    ``item_type`` must be ``epic`` or ``story``.
    ``epic_file`` is required for story operations to ensure correct
    placement under the right parent epic.
    ``feature_key`` is recorded on manifest creation and preserved on
    subsequent calls.
    ``content_hash`` may be empty for orphan closures (no file on disk).
    """
    manifest_path = Path(manifest_path)
    manifest = load_manifest(manifest_path)

    if manifest is None:
        manifest = {
            "schema_version": 2,
            "feature_key": feature_key or "",
            "synced_at": "",
            "epics": [],
        }

    # Ensure v2
    manifest["schema_version"] = 2

    # Set feature_key on first call; preserve on subsequent calls
    if feature_key and not manifest.get("feature_key"):
        manifest["feature_key"] = feature_key
    elif feature_key and manifest.get("feature_key") != feature_key:
        # Feature key conflict — preserve existing, warn
        info(f"Feature key mismatch: manifest has '{manifest['feature_key']}', "
             f"caller passed '{feature_key}'. Keeping existing.")

    synced_status = "closed" if operation == "close" else "active"

    if item_type == "epic":
        _update_manifest_epic(
            manifest, artifact_file, jira_key, content_hash,
            synced_status, title, size,
        )
    elif item_type == "story":
        if not epic_file:
            fail("--epic-file is required for story operations to ensure "
                 "correct parent placement.")
        _update_manifest_story_under_epic(
            manifest, artifact_file, jira_key, content_hash,
            synced_status, title, epic_file,
        )
    else:
        fail(f"Unknown item_type: {item_type}")

    manifest["synced_at"] = datetime.now(timezone.utc).isoformat()
    save_manifest(manifest, manifest_path)
    return manifest


def _update_manifest_epic(
    manifest: dict[str, Any],
    epic_file: str,
    jira_key: str,
    content_hash: str,
    synced_status: str,
    title: str,
    size: str,
) -> None:
    """Update or insert an epic entry in the manifest."""
    for epic in manifest.get("epics", []):
        if epic.get("file") == epic_file:
            epic["jira_key"] = jira_key
            epic["content_hash"] = content_hash
            epic["synced_status"] = synced_status
            if title:
                epic["title"] = title
            if size:
                epic["size"] = size
            return
    # New epic entry
    entry: dict[str, Any] = {
        "file": epic_file,
        "jira_key": jira_key,
        "title": title,
        "size": size,
        "content_hash": content_hash,
        "synced_status": synced_status,
        "stories": [],
    }
    manifest.setdefault("epics", []).append(entry)


def _update_manifest_story_under_epic(
    manifest: dict[str, Any],
    story_file: str,
    jira_key: str,
    content_hash: str,
    synced_status: str,
    title: str,
    epic_file: str,
) -> None:
    """Update or insert a story entry under a specific epic.

    Fails if the specified epic is not found in the manifest.
    """
    for epic in manifest.get("epics", []):
        if epic.get("file") == epic_file:
            for story in epic.get("stories", []):
                if story.get("file") == story_file:
                    story["jira_key"] = jira_key
                    story["content_hash"] = content_hash
                    story["synced_status"] = synced_status
                    if title:
                        story["title"] = title
                    return
            # New story under this epic
            entry: dict[str, Any] = {
                "file": story_file,
                "jira_key": jira_key,
                "title": title,
                "content_hash": content_hash,
                "synced_status": synced_status,
            }
            epic.setdefault("stories", []).append(entry)
            return
    fail(f"Cannot record story '{story_file}': parent epic '{epic_file}' "
         f"not found in manifest. Ensure the epic is recorded first.")


def migrate_manifest(manifest_path: str | Path) -> dict[str, Any]:
    """Upgrade a v1 manifest to v2 schema in place.

    V1 manifests lack ``content_hash`` and ``synced_status`` fields.
    Migration sets ``synced_status: "active"`` on all entries and leaves
    ``content_hash`` as ``null`` (to be populated on next sync).
    """
    manifest_path = Path(manifest_path)
    manifest = load_manifest(manifest_path)
    if manifest is None:
        fail(f"Manifest not found: {manifest_path}")

    if manifest.get("schema_version", 1) >= 2:
        info("Manifest is already v2 — no migration needed.")
        return manifest

    manifest["schema_version"] = 2
    migrated_count = 0
    for epic in manifest.get("epics", []):
        if "synced_status" not in epic:
            epic["synced_status"] = "active"
        if "content_hash" not in epic:
            epic["content_hash"] = None
        migrated_count += 1
        for story in epic.get("stories", []):
            if "synced_status" not in story:
                story["synced_status"] = "active"
            if "content_hash" not in story:
                story["content_hash"] = None
            migrated_count += 1

    save_manifest(manifest, manifest_path)
    info(f"Migrated {migrated_count} entries from v1 to v2.")
    return manifest


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser."""
    parser = argparse.ArgumentParser(
        prog="sync_helper.py",
        description="Deterministic sync operations for the design workflow.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # detect-changes
    p_detect = sub.add_parser(
        "detect-changes",
        help="Compare artifact files against sync manifest.",
    )
    p_detect.add_argument(
        "artifacts_dir",
        help="Path to .artifacts/design/{issue-key}/ directory.",
    )

    # resolve-refs
    p_resolve = sub.add_parser(
        "resolve-refs",
        help="Replace local identifiers with Jira keys.",
    )
    p_resolve.add_argument("manifest_path", help="Path to sync-manifest.json.")
    p_resolve.add_argument("text", help="Text containing local references.")

    # render-description
    p_render = sub.add_parser(
        "render-description",
        help="Render a Jira-ready description from an artifact file.",
    )
    p_render.add_argument("artifact_file", help="Path to the artifact .md file.")
    p_render.add_argument("manifest_path", help="Path to sync-manifest.json.")
    p_render.add_argument(
        "--type", choices=["epic", "story"], required=True,
        help="Whether to render an epic or story description.",
    )
    p_render.add_argument("--design-doc-link", default="", help="Link to design doc.")
    p_render.add_argument("--feature-key", default="", help="Feature issue key.")
    p_render.add_argument("--epic-jira-key", default="", help="Epic Jira key (stories only).")
    p_render.add_argument("--story-type", default="", help="Story prefix (DEV, UI, etc.).")

    # prepare
    p_prepare = sub.add_parser(
        "prepare",
        help="Compute hash and render description from a single file read.",
    )
    p_prepare.add_argument("artifact_file", help="Path to the artifact .md file.")
    p_prepare.add_argument("manifest_path", help="Path to sync-manifest.json.")
    p_prepare.add_argument(
        "--type", choices=["epic", "story"], required=True,
        help="Whether to render an epic or story description.",
    )
    p_prepare.add_argument("--design-doc-link", default="", help="Link to design doc.")
    p_prepare.add_argument("--feature-key", default="", help="Feature issue key.")
    p_prepare.add_argument("--epic-jira-key", default="", help="Epic Jira key (stories only).")
    p_prepare.add_argument("--story-type", default="", help="Story prefix (DEV, UI, etc.).")

    # update-manifest
    p_update = sub.add_parser(
        "update-manifest",
        help="Record a successful Jira operation in the manifest.",
    )
    p_update.add_argument("manifest_path", help="Path to sync-manifest.json.")
    p_update.add_argument(
        "--operation", required=True, choices=["create", "update", "close"],
    )
    p_update.add_argument("--file", required=True, dest="artifact_file",
                          help="Artifact filename (e.g. epic-1-foo.md).")
    p_update.add_argument("--jira-key", required=True, help="Jira issue key.")
    p_update.add_argument("--content-hash", required=True,
                          help="SHA-256 hash of the submitted content. "
                               "Use empty string for orphan closures.")
    p_update.add_argument("--item-type", choices=["epic", "story"], default="epic")
    p_update.add_argument("--title", default="")
    p_update.add_argument("--size", default="")
    p_update.add_argument("--epic-file", default="",
                          help="Parent epic filename (required for stories).")
    p_update.add_argument("--feature-key", default="",
                          help="Feature issue key (recorded on first call).")

    # compute-hash
    p_hash = sub.add_parser(
        "compute-hash",
        help="Print the SHA-256 hex digest of a file.",
    )
    p_hash.add_argument("file_path", help="Path to the file.")

    # plan-creation-order
    p_plan = sub.add_parser(
        "plan-creation-order",
        help="Plan dependency-first creation order for new stories.",
    )
    p_plan.add_argument(
        "artifacts_dir",
        help="Path to .artifacts/design/{issue-key}/ directory.",
    )

    # check-ref-availability
    p_check = sub.add_parser(
        "check-ref-availability",
        help="Check whether referenced stories/epics have Jira keys.",
    )
    p_check.add_argument(
        "artifacts_dir",
        help="Path to .artifacts/design/{issue-key}/ directory.",
    )
    p_check.add_argument(
        "story_qids", nargs="+",
        help="Qualified story IDs (e.g. story-1.01 story-2.03).",
    )

    # compute-cascade-closures
    p_cascade = sub.add_parser(
        "compute-cascade-closures",
        help="Compute cascade child closures for parent epic closures.",
    )
    p_cascade.add_argument(
        "artifacts_dir",
        help="Path to .artifacts/design/{issue-key}/ directory.",
    )
    p_cascade.add_argument(
        "--close-orphans", action="store_true",
        help="Treat all orphaned epics as closing parents.",
    )

    # validate-value-contracts
    p_value = sub.add_parser(
        "validate-value-contracts",
        help="Validate active epics have standalone user-value contracts.",
    )
    p_value.add_argument(
        "artifacts_dir",
        help="Path to .artifacts/design/{issue-key}/ directory.",
    )

    # migrate-manifest
    p_migrate = sub.add_parser(
        "migrate-manifest",
        help="Upgrade a v1 manifest to v2 schema.",
    )
    p_migrate.add_argument("manifest_path", help="Path to sync-manifest.json.")

    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "detect-changes":
        result = detect_changes(args.artifacts_dir)
        json.dump(result, sys.stdout, indent=2)
        print()
        return EXIT_SUCCESS

    elif args.command == "resolve-refs":
        manifest = load_manifest(args.manifest_path)
        if manifest is None:
            fail(f"Manifest not found: {args.manifest_path}")
        resolved = resolve_refs(args.text, manifest)
        print(resolved, end="")
        return EXIT_SUCCESS

    elif args.command == "render-description":
        manifest = load_manifest(args.manifest_path)
        if args.type == "epic":
            desc = render_epic_description(
                args.artifact_file,
                manifest,
                design_doc_link=args.design_doc_link,
                feature_key=args.feature_key,
            )
        else:
            desc = render_story_description(
                args.artifact_file,
                manifest,
                design_doc_link=args.design_doc_link,
                epic_jira_key=args.epic_jira_key,
                story_type=args.story_type,
            )
        print(desc, end="")
        return EXIT_SUCCESS

    elif args.command == "prepare":
        result = prepare(
            args.artifact_file,
            args.manifest_path,
            args.type,
            design_doc_link=args.design_doc_link,
            feature_key=args.feature_key,
            epic_jira_key=args.epic_jira_key,
            story_type=args.story_type,
        )
        json.dump(result, sys.stdout, indent=2)
        print()
        return EXIT_SUCCESS

    elif args.command == "update-manifest":
        update_manifest(
            args.manifest_path,
            args.operation,
            args.artifact_file,
            args.jira_key,
            args.content_hash,
            item_type=args.item_type,
            title=args.title,
            size=args.size,
            epic_file=args.epic_file,
            feature_key=args.feature_key,
        )
        return EXIT_SUCCESS

    elif args.command == "compute-hash":
        try:
            h = compute_file_hash(args.file_path)
        except OSError as exc:
            fail(f"Cannot read file: {exc}")
        print(h)
        return EXIT_SUCCESS

    elif args.command == "plan-creation-order":
        change_plan = detect_changes(args.artifacts_dir)
        manifest_path = Path(args.artifacts_dir) / "sync-manifest.json"
        manifest = load_manifest(manifest_path)
        plan = plan_creation_order(
            change_plan["items"], args.artifacts_dir, manifest)
        json.dump(plan, sys.stdout, indent=2, default=str)
        print()
        if plan.get("errors"):
            return EXIT_ERROR
        return EXIT_SUCCESS

    elif args.command == "check-ref-availability":
        manifest_path = Path(args.artifacts_dir) / "sync-manifest.json"
        result = check_ref_availability(
            args.story_qids, args.artifacts_dir, manifest_path)
        json.dump(result, sys.stdout, indent=2)
        print()
        if result.get("blocked"):
            return EXIT_ERROR
        return EXIT_SUCCESS

    elif args.command == "compute-cascade-closures":
        change_plan = detect_changes(args.artifacts_dir)
        manifest_path = Path(args.artifacts_dir) / "sync-manifest.json"
        manifest = load_manifest(manifest_path)
        result = compute_cascade_closures(
            change_plan["items"], manifest,
            close_orphans=args.close_orphans,
        )
        json.dump(result, sys.stdout, indent=2)
        print()
        return EXIT_SUCCESS

    elif args.command == "validate-value-contracts":
        result = validate_value_contracts(args.artifacts_dir)
        json.dump(result, sys.stdout, indent=2)
        print()
        return EXIT_SUCCESS if result["valid"] else EXIT_ERROR

    elif args.command == "migrate-manifest":
        migrate_manifest(args.manifest_path)
        return EXIT_SUCCESS

    else:
        fail(f"Unknown command: {args.command}")

    return EXIT_SUCCESS


if __name__ == "__main__":
    raise SystemExit(main())
