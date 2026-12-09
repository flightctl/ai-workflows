#!/usr/bin/env python3
"""Deterministic staging and handoff operations for design /respond and /revise.

The calling skill keeps ownership of every judgment call (what changed in
meaning, what the driver approved, whether the bundle is coherent).  This
script only performs the mechanical parts that must not drift between
sessions: a read-only baseline snapshot, exact before/after edit capture,
freshness checks, deterministic re-application and guarded cleanup.

Subcommands:
  snapshot  Copy the canonical design bundle (03-design.md, 04-testplan.md,
            06-stories/**/*.md) into STAGING/baseline (read-only reference)
            and STAGING/candidate (working copies), and record
            STAGING/baseline.json with a SHA-256 per file.  A file that does
            not exist is recorded as absent -- never as removed.  A testplan
            that publish-metadata.json names but that is missing locally is
            recorded as "unavailable"; --recovered-testplan FILE supplies a
            read-only authoritative copy (e.g. from the docs repo) instead.
  write     Build respond-handoff.json in the artifact directory from STAGING:
            approved edits are the exact differences baseline -> candidate;
            unapproved proposals are the differences candidate -> proposed.
            A candidate file that is missing is an error unless it is named
            with --delete (only 04-testplan.md may be deleted).
  check     Report whether the handoff baseline still matches the canonical
            files (fresh) or not (stale).
  apply     Write copies of the canonical bundle with the handoff's approved
            edits -- plus only the proposals named with --accept-proposal --
            applied into a new output directory.  Never writes canonical
            files.
  receipt   Record, in the active handoff, a receipt of the exact selected
            and validated staged result of this /revise run (hash per
            affected file, or intended absence) before the canonical save.
  close     Remove the handoff after it was consumed (the canonical files
            match this run's receipt), superseded or abandoned.
  commit    /respond commit boundary: revalidate every baseline input
            (including recorded absences and new files) and only then copy
            the changed staged files to the canonical directory; for a
            published design, first write a pending-publication record.
  publication  Work the pending-publication record: check (fetch, then
            verify the recorded origin URLs, branch, saved files and remote
            baseline), committed (accept only a docs commit that changes
            exactly the saved paths), push (push that commit to the recorded
            branch, then re-fetch and verify), replied, and clear (only when
            the remote has the saved files and every reply is logged or
            explicitly skipped).

Usage:
  respond_handoff.py snapshot --artifact-dir DIR --staging DIR
                              [--recovered-testplan FILE]
  respond_handoff.py write    --artifact-dir DIR --staging DIR --reason R
                              [--comment-id ID ...] [--delete FILE]
                              [--supersede]
  respond_handoff.py check    --artifact-dir DIR [--published-testplan FILE]
  respond_handoff.py apply    --artifact-dir DIR --out-dir DIR
                              [--accept-proposal ID ...] [--decline ID ...]
                              [--published-testplan FILE] [--reconfirmed-stale]
  respond_handoff.py receipt  --artifact-dir DIR --staging DIR
                              [--delete 04-testplan.md]
                              [--published-testplan FILE]
  respond_handoff.py close    --artifact-dir DIR
                              --reason consumed|superseded|abandoned
                              [--run-id ID]
  respond_handoff.py commit   --artifact-dir DIR --staging DIR
                              [--docs-repo DIR --push-remote NAME
                               --push-url REDACTED_URL]
                              [--delete 04-testplan.md]
                              [--comment-id ID ...]
                              [--supersedes-handoff CREATED_AT]
  respond_handoff.py publication --artifact-dir DIR --docs-repo DIR
                              check | prepare | committed --sha SHA | push
                              | clear [--skip-reply ID ...]
  respond_handoff.py publication --artifact-dir DIR replied --comment-id ID
  respond_handoff.py publication --artifact-dir DIR abandon
  respond_handoff.py published-file --docs-repo DIR --push-remote NAME
                              --push-url REDACTED_URL --branch BRANCH
                              --path PATH --out FILE

Environment variables:
  None.  The script never contacts GitHub or Jira and never writes
  provenance.  `commit` (published design) and `publication check`, `push`
  and `clear` read the feature branch from the single push destination of
  the recorded push remote (into the private local ref
  refs/respond-publish/<branch>); only `publication push` writes, and only
  that branch at that destination.  Remote URLs are stored redacted.

Exit codes:
  0 -- success (check: handoff is fresh; publication check: pending or
       published)
  1 -- error or invalid input (nothing is written on error)
  2 -- no handoff file exists (check, apply, close); no pending
       publication (publication actions)
  3 -- stale: canonical files differ from the recorded baseline, or the
       pending publication cannot be verified (blocked)
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import importlib.util
import json
import os
import secrets
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = 1
HANDOFF_NAME = "respond-handoff.json"
DESIGN = "03-design.md"
TESTPLAN = "04-testplan.md"
STORIES = "06-stories"
REVISE_EXTRA = ("05-epics.md", "07-coverage.md")
PUBLISH_NAME = "respond-publish.json"
DELETABLE = {TESTPLAN}
REASONS = ("declined", "uncertain", "blocked", "incoherent")
CLOSE_REASONS = ("consumed", "superseded", "abandoned")

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_HANDOFF = 2
EXIT_STALE = 3


class HandoffError(Exception):
    """Raised for invalid input; carries the exit code."""

    def __init__(self, message: str, code: int = EXIT_ERROR):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise HandoffError(f"cannot read {path}: {exc}") from exc


def _load_vi():
    """Import the sibling validation_index module."""
    vi_path = Path(__file__).resolve().parent / "validation_index.py"
    if not vi_path.is_file():
        raise HandoffError(f"validation_index.py not found at {vi_path}")
    spec = importlib.util.spec_from_file_location("_vi", vi_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _resolve_indexed_artifacts(root: Path) -> list[dict] | None:
    """Resolve validated indexed artifacts via the authoritative resolver.

    Returns the artifact list from resolve_artifacts() on success, None
    when no index exists (legacy/no-artifact layout), and raises
    HandoffError on a present-but-invalid index.

    Fail closed: a path that exists but is not a regular file (directory,
    dangling symlink, device node) is a present-but-invalid index, not a
    missing one — it must not fall through to legacy behavior.
    """
    index_path = root / "validation-index.json"
    if index_path.is_symlink():
        raise HandoffError("validation-index.json is a symlink (not allowed)")
    if index_path.exists() and not index_path.is_file():
        raise HandoffError(
            "validation-index.json exists but is not a regular file")
    if not index_path.is_file():
        return None
    vi = _load_vi()
    try:
        return vi.resolve_artifacts(root)
    except vi.ValidationIndexError as exc:
        raise HandoffError(f"validation-index.json is invalid: {exc}") from exc


def _index_digest(root: Path) -> str | None:
    """SHA-256 of the raw validation-index.json at *root*, or None."""
    index_path = root / "validation-index.json"
    if not index_path.is_file():
        return None
    return sha256_text(read_text(index_path))


def _primary_testplan_name(root: Path) -> str:
    """Return the actual primary testplan filename for *root*.

    When a valid validation-index.json exists, its ``primary_testplan``
    field names the primary.  Otherwise (legacy or no-artifact), the
    default ``04-testplan.md`` is used.
    """
    indexed = _resolve_indexed_artifacts(root)
    if indexed is not None:
        for art in indexed:
            if art.get("type") == "testplan":
                return art.get("local", TESTPLAN)
    return TESTPLAN


def bundle_files(root: Path) -> list[str]:
    """Return bundle-relative paths of design bundle files under ROOT."""
    found: list[str] = []
    for name in (DESIGN, TESTPLAN):
        if (root / name).is_file():
            found.append(name)
    indexed = _resolve_indexed_artifacts(root)
    if indexed is not None:
        for art in indexed:
            local = art.get("local", "")
            if local and local not in found:
                found.append(local)
    stories = root / STORIES
    if stories.is_dir():
        for path in sorted(stories.rglob("*.md")):
            if path.is_file():
                found.append(path.relative_to(root).as_posix())
    return found


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def require_new_dir(path: Path, label: str) -> None:
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise HandoffError(
            f"{label} {path} already exists and is not empty; another run "
            "may own it. Confirm and remove it explicitly before retrying.")


def make_edits(file: str, before_text: str, after_text: str,
               prefix: str) -> list[dict]:
    """Return exact, non-overlapping before/after edits turning A into B.

    Each ``before`` occurs exactly once in ``before_text`` (context lines are
    added until it does), so the edit can be located deterministically.
    """
    if before_text == after_text:
        return []
    a = before_text.splitlines(keepends=True)
    b = after_text.splitlines(keepends=True)
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    spans = [[i1, i2, j1, j2] for tag, i1, i2, j1, j2 in matcher.get_opcodes()
             if tag != "equal"]

    def expand(span: list[int]) -> tuple[int, int]:
        i1, i2, _, _ = span
        ctx = 0
        while True:
            start, end = max(0, i1 - ctx), min(len(a), i2 + ctx)
            text = "".join(a[start:end])
            if text and before_text.count(text) == 1:
                return start, end
            if start == 0 and end == len(a):
                return start, end
            ctx += 1

    merged = True
    while merged:
        merged = False
        ranges = [expand(s) for s in spans]
        for idx in range(len(spans) - 1):
            if ranges[idx][1] >= ranges[idx + 1][0]:
                first, second = spans[idx], spans[idx + 1]
                spans[idx:idx + 2] = [[first[0], second[1], first[2], second[3]]]
                merged = True
                break

    edits = []
    for number, span in enumerate(spans, start=1):
        i1, i2, j1, j2 = span
        start, end = expand(span)
        edits.append({
            "id": f"{prefix}{number}",
            "file": file,
            "before": "".join(a[start:end]),
            "after": "".join(a[start:i1] + b[j1:j2] + a[i2:end]),
        })
    return edits


def apply_edits(content: str, edits: list[dict]) -> str:
    """Apply exact edits to CONTENT; each ``before`` must occur exactly once."""
    located = []
    for edit in edits:
        before = edit["before"]
        if before == "":
            if content != "":
                raise HandoffError(
                    f"edit {edit['id']}: empty 'before' requires an empty file")
            located.append((0, 0, edit))
            continue
        count = content.count(before)
        if count != 1:
            raise HandoffError(
                f"edit {edit['id']} ({edit['file']}): expected exact 'before' "
                f"text once, found {count} times")
        pos = content.index(before)
        located.append((pos, pos + len(before), edit))
    located.sort(key=lambda item: item[0])
    for (s1, e1, ed1), (s2, _, ed2) in zip(located, located[1:]):
        if s2 < e1:
            raise HandoffError(f"edits {ed1['id']} and {ed2['id']} overlap")
    for start, end, edit in reversed(located):
        content = content[:start] + edit["after"] + content[end:]
    return content


def handoff_path(artifact_dir: Path) -> Path:
    return artifact_dir / HANDOFF_NAME


def load_handoff(artifact_dir: Path) -> dict:
    path = handoff_path(artifact_dir)
    if not path.is_file():
        raise HandoffError(f"no handoff at {path}", EXIT_NO_HANDOFF)
    try:
        data = json.loads(read_text(path))
    except json.JSONDecodeError as exc:
        raise HandoffError(f"handoff {path} is not valid JSON: {exc}") from exc
    required = {"schema", "status", "baseline", "approved_edits", "proposals"}
    if not isinstance(data, dict) or not required <= set(data):
        raise HandoffError(f"handoff {path} is missing required fields")
    if data["schema"] != SCHEMA or data["status"] != "pending":
        raise HandoffError(f"handoff {path} has unsupported schema/status")
    for edit in data["approved_edits"] + data["proposals"]:
        if not {"id", "file"} <= set(edit):
            raise HandoffError(f"handoff {path} has a malformed edit")
    return data


def published_stale(data: dict, published: str | None) -> list[str]:
    """Stale entries for edits rendered on a recovered published testplan."""
    recovered = data.get("recovered") or {}
    if not isinstance(recovered, dict) or not recovered:
        return []
    # The recovered key is the actual primary testplan name (may differ
    # from the TESTPLAN constant when a validation index is present).
    for rel, digest in recovered.items():
        if not published or not Path(published).is_file():
            return [f"{rel} (published copy not supplied)"]
        if sha256_text(read_text(Path(published))) != digest:
            return [f"{rel} (published copy changed)"]
    return []


def stale_files(artifact_dir: Path, baseline: dict) -> list[str]:
    stale = []
    for rel, digest in sorted(baseline.items()):
        path = artifact_dir / rel
        current = sha256_text(read_text(path)) if path.is_file() else None
        if current != digest:
            stale.append(rel)
    return stale


# ---------------------------------------------------------------------------
# subcommands
# ---------------------------------------------------------------------------
def cmd_snapshot(args: argparse.Namespace) -> dict:
    artifact_dir, staging = Path(args.artifact_dir), Path(args.staging)
    if not (artifact_dir / DESIGN).is_file():
        raise HandoffError(f"canonical {DESIGN} not found in {artifact_dir}")
    require_new_dir(staging, "staging directory")
    files = bundle_files(artifact_dir)
    contents = {rel: read_text(artifact_dir / rel) for rel in files}
    record = {rel: sha256_text(text) for rel, text in contents.items()}
    primary = _primary_testplan_name(artifact_dir)
    for rel in (primary,):
        record.setdefault(rel, None)  # absent at snapshot, not removed
    unavailable, recovered = [], {}
    if record[primary] is None and published_testplan(artifact_dir):
        if args.recovered_testplan:
            text = read_text(Path(args.recovered_testplan))
            if not text.strip():
                raise HandoffError("--recovered-testplan is empty; a recovery "
                                   "counts only after a successful read of the "
                                   "current published testplan")
            contents[primary] = text
            recovered[primary] = sha256_text(text)
        else:
            unavailable.append(primary)
    elif args.recovered_testplan:
        raise HandoffError("--recovered-testplan applies only to a published "
                           "testplan that is missing locally")
    for rel, text in contents.items():
        for side in ("baseline", "candidate"):
            target = staging / side / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        base = staging / "baseline" / rel
        base.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    idx_digest = _index_digest(artifact_dir)
    manifest = {"schema": SCHEMA, "files": record,
                "unavailable": unavailable, "recovered": recovered,
                "index_digest": idx_digest}
    atomic_write(staging / "baseline.json",
                 json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return {"staging": str(staging), "files": record,
            "unavailable": unavailable, "recovered": recovered,
            "index_digest": idx_digest}


def published_testplan(artifact_dir: Path) -> bool:
    """True when publish-metadata.json records a published testplan."""
    meta = artifact_dir / "publish-metadata.json"
    if not meta.is_file():
        return False
    try:
        return bool(json.loads(read_text(meta)).get("testplan_file_path"))
    except (json.JSONDecodeError, AttributeError) as exc:
        raise HandoffError(f"cannot read {meta}: {exc}") from exc


def _load_staging(artifact_dir: Path, staging: Path) -> dict:
    manifest_path = staging / "baseline.json"
    if not manifest_path.is_file():
        raise HandoffError(f"{manifest_path} missing; run snapshot first")
    manifest = json.loads(read_text(manifest_path))
    record = manifest["files"]
    recovered = manifest.get("recovered", {})
    for rel, digest in record.items():
        base = staging / "baseline" / rel
        actual = sha256_text(read_text(base)) if base.is_file() else None
        if actual != recovered.get(rel, digest):
            raise HandoffError(f"baseline copy of {rel} was modified")
    stale = stale_files(artifact_dir, record)
    if stale:
        raise HandoffError(
            "canonical files changed after the snapshot (a write happened "
            "before the commit boundary): " + ", ".join(stale), EXIT_STALE)
    # Index drift: the validation-index.json must not change between
    # snapshot and commit.  A changed digest means the artifact mapping
    # is no longer the one the snapshot recorded.
    recorded_idx = manifest.get("index_digest")
    current_idx = _index_digest(artifact_dir)
    if recorded_idx != current_idx:
        raise HandoffError(
            "validation-index.json changed after the snapshot", EXIT_STALE)
    return manifest


def cmd_write(args: argparse.Namespace) -> dict:
    artifact_dir, staging = Path(args.artifact_dir), Path(args.staging)
    manifest = _load_staging(artifact_dir, staging)
    record, recovered = manifest["files"], manifest.get("recovered", {})
    deletes = set(args.delete or [])
    for rel in deletes & set(manifest.get("unavailable", [])):
        raise HandoffError(f"{rel} is published but unavailable locally; "
                           "recover it before recording a deletion")
    bad = deletes - DELETABLE
    if bad:
        raise HandoffError("only 04-testplan.md may be deleted: "
                           + ", ".join(sorted(bad)))
    existing = handoff_path(artifact_dir)
    supersedes = None
    if existing.exists():
        if not args.supersede:
            raise HandoffError(
                f"a pending handoff already exists at {existing}; consume it "
                "with /revise, or pass --supersede after the driver chose to "
                "replace it")
        supersedes = json.loads(read_text(existing)).get("created_at")

    candidate_dir = staging / "candidate"
    approved: list[dict] = []
    present = {rel for rel, digest in record.items() if digest is not None}
    for rel in sorted(present | set(recovered) | set(bundle_files(candidate_dir))):
        base = staging / "baseline" / rel
        cand = candidate_dir / rel
        if rel in recovered:
            # Canonical file is absent; edits create it from scratch.
            if not cand.is_file():
                if rel in deletes:
                    approved.append({"id": f"D{len(approved) + 1}",
                                     "file": rel, "delete": True})
                    continue
                raise HandoffError(f"candidate {rel} is missing; an absent "
                                   "file is not a removal")
            if read_text(cand) != read_text(base):
                approved += make_edits(rel, "", read_text(cand),
                                       f"A{len(approved) + 1}.")
            continue
        if rel in present and not cand.is_file():
            if rel not in deletes:
                raise HandoffError(
                    f"candidate {rel} is missing; an absent file is not a "
                    "removal (pass --delete only for an approved testplan "
                    "deletion)")
            approved.append({"id": f"D{len(approved) + 1}", "file": rel,
                             "delete": True})
            continue
        if rel in deletes:
            raise HandoffError(f"--delete {rel} but the candidate still has it")
        before = read_text(base) if base.is_file() else ""
        approved += make_edits(rel, before, read_text(cand),
                               f"A{len(approved) + 1}.")

    proposals: list[dict] = []
    proposed_dir = staging / "proposed"
    for rel in bundle_files(proposed_dir) if proposed_dir.is_dir() else []:
        source = candidate_dir / rel
        before = read_text(source) if source.is_file() else ""
        if rel in recovered and not any(e["file"] == rel for e in approved):
            if before == read_text(proposed_dir / rel):
                continue
            before = ""  # canonical absent: the proposal creates the file
        proposals += make_edits(rel, before, read_text(proposed_dir / rel),
                                f"P{len(proposals) + 1}.")
    if not approved and not proposals:
        raise HandoffError("nothing to hand off: candidate equals baseline")
    touched = {DESIGN} | {e["file"] for e in approved + proposals}

    data = {
        "schema": SCHEMA,
        "status": "pending",
        "producer": "design/respond",
        "reason": args.reason,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "supersedes": supersedes,
        "comment_ids": [str(cid) for cid in (args.comment_id or [])],
        "unavailable": manifest.get("unavailable", []),
        "recovered": {rel: recovered[rel] for rel in sorted(recovered)
                      if rel in touched},
        "baseline": {rel: record.get(rel) for rel in sorted(touched)},
        "approved_edits": approved,
        "proposals": proposals,
    }
    atomic_write(existing, json.dumps(data, indent=2, sort_keys=True) + "\n")
    return {"handoff": str(existing), "approved": len(approved),
            "proposals": len(proposals)}


def cmd_check(args: argparse.Namespace) -> dict:
    artifact_dir = Path(args.artifact_dir)
    data = load_handoff(artifact_dir)
    stale = (stale_files(artifact_dir, data["baseline"])
             + published_stale(data, args.published_testplan))
    result = {"status": "stale" if stale else "fresh", "stale": stale,
              "reason": data.get("reason"), "created_at": data.get("created_at"),
              "comment_ids": data.get("comment_ids", []),
              "approved": [e["id"] for e in data["approved_edits"]],
              "proposals": [e["id"] for e in data["proposals"]]}
    if stale:
        raise _Report(result, EXIT_STALE)
    return result


class _Report(Exception):
    def __init__(self, payload: dict, code: int):
        super().__init__("report")
        self.payload, self.code = payload, code


def cmd_apply(args: argparse.Namespace) -> dict:
    artifact_dir, out_dir = Path(args.artifact_dir), Path(args.out_dir)
    data = load_handoff(artifact_dir)
    stale = (stale_files(artifact_dir, data["baseline"])
             + published_stale(data, args.published_testplan))
    if stale and not args.reconfirmed_stale:
        raise _Report({"status": "stale", "stale": stale}, EXIT_STALE)
    by_id = {e["id"]: e for e in data["proposals"]}
    unknown = set(args.accept_proposal or []) - set(by_id)
    if unknown:
        raise HandoffError("unknown proposal ids: " + ", ".join(sorted(unknown)))
    declined = set(args.decline or [])
    unknown = declined - {e["id"] for e in data["approved_edits"]}
    if unknown:
        raise HandoffError("unknown approved edit ids: "
                           + ", ".join(sorted(unknown)))
    approved = [e for e in data["approved_edits"] if e["id"] not in declined]
    accepted = [by_id[pid] for pid in (args.accept_proposal or [])]
    edits = approved + accepted
    require_new_dir(out_dir, "output directory")

    outputs: dict[str, str | None] = {}
    files = set(bundle_files(artifact_dir)) | {e["file"] for e in edits}
    for rel in sorted(files):
        path = artifact_dir / rel
        content = read_text(path) if path.is_file() else ""
        mine = [e for e in edits if e["file"] == rel]
        if any(e.get("delete") for e in mine):
            outputs[rel] = None
            continue
        # Proposals were rendered on top of the approved edits, so apply
        # them to the result of the approved edits.
        content = apply_edits(content, [e for e in approved if e["file"] == rel])
        outputs[rel] = apply_edits(content, [e for e in accepted if e["file"] == rel])
    for rel, text in outputs.items():
        if text is not None:
            target = out_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
    result = {"status": "stale-reconfirmed" if stale else "fresh",
              "applied": [e["id"] for e in edits],
              "declined": sorted(declined),
              "deleted": sorted(r for r, t in outputs.items() if t is None),
              "outputs": {r: sha256_text(t) for r, t in outputs.items()
                          if t is not None}}
    return result


def _strip_footer(text: str) -> str:
    """Remove the rendered provenance footer so it does not count as an edit."""
    script = Path(__file__).resolve().parents[2] / "_shared/scripts/provenance.py"
    if not script.is_file():
        raise HandoffError(f"cannot strip provenance footer: {script} missing")
    spec = importlib.util.spec_from_file_location("_provenance", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.strip_provenance_section(text)


def content_hash(path: Path) -> str | None:
    """Footer-insensitive hash of a file, or None when it does not exist."""
    if not path.is_file():
        return None
    return sha256_text(_strip_footer(read_text(path)))


def cmd_receipt(args: argparse.Namespace) -> dict:
    """Bind the exact validated staged result of this run to the handoff.

    The expectation comes from the staging directory, never from the
    canonical files at closure time.  A file absent from staging is an
    expected absence only when it is absent canonically too (unchanged),
    when an approved handoff deletion covers it, or when this run's user
    approved deleting it (--delete).  A staged testplan identical to the
    recovered published copy stays remote-only and is expected absent.
    """
    artifact_dir, staging = Path(args.artifact_dir), Path(args.staging)
    data = load_handoff(artifact_dir)
    if not staging.is_dir():
        raise HandoffError(f"staging directory {staging} not found")
    deletes = set(args.delete or [])
    if deletes - DELETABLE:
        raise HandoffError("only 04-testplan.md may be deleted")
    approved_deletes = {e["file"] for e in data["approved_edits"] if e.get("delete")}
    touched = {e["file"] for e in data["approved_edits"] + data["proposals"]}
    staged = set(bundle_files(staging)) | {
        rel for rel in REVISE_EXTRA if (staging / rel).is_file()}
    published = Path(args.published_testplan) if args.published_testplan else None
    files: dict[str, str | None] = {}
    for rel in sorted(touched | staged | deletes):
        staged_path, canonical = staging / rel, artifact_dir / rel
        if staged_path.is_file():
            if rel in deletes:
                raise HandoffError(f"--delete {rel} but staging still has it")
            if (rel == TESTPLAN and not canonical.exists() and published
                    and published.is_file()
                    and read_text(staged_path) == read_text(published)):
                files[rel] = None          # unchanged, remote-only
                continue
            files[rel] = content_hash(staged_path)
        elif not canonical.exists() or rel in approved_deletes or rel in deletes:
            files[rel] = None              # unchanged or approved absence
        else:
            raise HandoffError(
                f"{rel} is absent from staging but no approved deletion covers "
                "it; an absent file is not a removal")
    run_id = secrets.token_hex(8)
    data["receipt"] = {"run_id": run_id, "handoff_created_at": data.get("created_at"),
                       "files": files}
    atomic_write(handoff_path(artifact_dir),
                 json.dumps(data, indent=2, sort_keys=True) + "\n")
    return {"run_id": run_id, "files": files}


def cmd_close(args: argparse.Namespace) -> dict:
    artifact_dir = Path(args.artifact_dir)
    data = load_handoff(artifact_dir)
    if args.reason == "consumed":
        receipt = data.get("receipt")
        if not isinstance(receipt, dict) or not receipt.get("files"):
            raise HandoffError("handoff not consumed: no receipt of a validated "
                               "staged result (run receipt before the save)")
        if not args.run_id or receipt.get("run_id") != args.run_id \
                or receipt.get("handoff_created_at") != data.get("created_at"):
            raise HandoffError("handoff not consumed: the receipt belongs to "
                               "another run or handoff")
        mismatched = [rel for rel, digest in sorted(receipt["files"].items())
                      if content_hash(artifact_dir / rel) != digest]
        if mismatched:
            raise HandoffError(
                "handoff not consumed: canonical files do not match the "
                "receipt: " + ", ".join(mismatched)
                + " (save first, or close with an explicit superseded or "
                "abandoned reason)")
    handoff_path(artifact_dir).unlink()
    return {"closed": str(handoff_path(artifact_dir)), "reason": args.reason}


def _publish_target(artifact_dir: Path) -> dict | None:
    meta = artifact_dir / "publish-metadata.json"
    if not meta.is_file():
        return None
    data = json.loads(read_text(meta))
    target = {key: data.get(key) for key in
              ("branch", "design_file_path", "testplan_file_path")}
    dfp = target.get("design_file_path") or ""
    feature_dir = str(Path(dfp).parent) if dfp else ""
    indexed = _resolve_indexed_artifacts(artifact_dir)
    if indexed is not None and feature_dir:
        companions = {}
        for art in indexed:
            local = art.get("local", "")
            pub = art.get("published_as", "")
            if art.get("type") == "testplan" and local and local != TESTPLAN:
                target["primary_local"] = local
            elif local and pub and art.get("type") == "companion":
                companions[local] = f"{feature_dir}/{pub}"
        if companions:
            target["companions"] = companions
    return target


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], text=True,
                          capture_output=True, check=False)


def _git_out(repo: Path, *args: str) -> str | None:
    result = _git(repo, *args)
    return result.stdout.strip() if result.returncode == 0 else None


def _load_shared(name: str, filename: str):
    script = Path(__file__).resolve().parents[2] / "_shared/scripts" / filename
    if not script.is_file():
        raise HandoffError(f"shared script {script} missing")
    spec = importlib.util.spec_from_file_location(name, script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def redact_url(url: str) -> str:
    """Credential-free form of a remote URL (publish.py's redaction rule)."""
    return _load_shared("_publish", "publish.py")._redact_remote_url(url)


def _push_destination(repo: Path, remote: str,
                      confirmed: str | None = None) -> tuple[str, str]:
    """Return (raw, redacted) of the single push URL of REMOTE, or fail.

    CONFIRMED is the redacted push URL the user confirmed; a remote that now
    points elsewhere is rejected instead of silently becoming the target.
    """
    if not remote:
        raise HandoffError("no push remote given; resolve it with "
                           "publish.py resolve-remotes first")
    urls = (_git_out(repo, "remote", "get-url", "--push", "--all", remote) or "").split()
    if len(urls) != 1:
        raise HandoffError(f"push remote '{remote}' must have exactly one push "
                           f"destination (found {len(urls)})", EXIT_STALE)
    if confirmed is not None and redact_url(urls[0]) != confirmed:
        raise HandoffError(f"push remote '{remote}' no longer points to the "
                           "confirmed push URL", EXIT_STALE)
    return urls[0], redact_url(urls[0])


def _destination_tip(repo: Path, raw_url: str, branch: str) -> str | None:
    """Fetch BRANCH from the push destination into a private local ref."""
    listed = _git(repo, "ls-remote", "--heads", raw_url, f"refs/heads/{branch}")
    if listed.returncode != 0:
        raise HandoffError("could not read the push destination", EXIT_STALE)
    if not listed.stdout.strip():
        return None
    sha = listed.stdout.split()[0]
    private = f"refs/respond-publish/{branch}"
    fetched = _git(repo, "fetch", "--no-tags", "--quiet", raw_url,
                   f"+refs/heads/{branch}:{private}")
    if fetched.returncode != 0 or _git_out(repo, "rev-parse", private) != sha:
        raise HandoffError("fetch from the push destination failed", EXIT_STALE)
    return sha


def _published_paths(target: dict) -> dict:
    primary_key = target.get("primary_local", TESTPLAN)
    paths = {rel: path for rel, path in (
        (DESIGN, target.get("design_file_path")),
        (primary_key, target.get("testplan_file_path"))) if path}
    for local, published in (target.get("companions") or {}).items():
        paths[local] = published
    return paths


def _tree_hash(repo: Path, rev: str, path: str) -> str | None:
    shown = _git(repo, "show", f"{rev}:{path}")
    return sha256_text(_strip_footer(shown.stdout)) if shown.returncode == 0 else None


def _superseded_matches(artifact_dir: Path, created_at: str) -> bool:
    path = handoff_path(artifact_dir)
    if not path.is_file():
        return False
    try:
        return json.loads(read_text(path)).get("created_at") == created_at
    except json.JSONDecodeError:
        return False


def _retire_superseded(artifact_dir: Path, created_at: str | None) -> str:
    """Remove the explicitly superseded handoff, but only that exact one."""
    if not created_at:
        return "none"
    if _superseded_matches(artifact_dir, created_at):
        handoff_path(artifact_dir).unlink()
        return "retired"
    return "kept (a different or no handoff is present)"


def cmd_commit(args: argparse.Namespace) -> dict:
    artifact_dir, staging = Path(args.artifact_dir), Path(args.staging)
    if args.supersedes_handoff and not _superseded_matches(artifact_dir,
                                                           args.supersedes_handoff):
        raise HandoffError("the handoff to supersede is no longer the pending one; "
                           "nothing saved", EXIT_STALE)
    manifest = _load_staging(artifact_dir, staging)   # baseline revalidation
    record = manifest["files"]
    recovered = manifest.get("recovered", {})
    candidate_dir = staging / "candidate"
    deletes = set(args.delete or [])
    if deletes - DELETABLE:
        raise HandoffError("only 04-testplan.md may be deleted")
    if (artifact_dir / PUBLISH_NAME).exists():
        raise HandoffError("a pending publication exists; resume it first")
    writes: dict[str, str] = {}
    removals: list[str] = []
    for rel in sorted(set(record) | set(bundle_files(candidate_dir))):
        cand, base = candidate_dir / rel, staging / "baseline" / rel
        if rel not in record and (artifact_dir / rel).exists():
            raise HandoffError(f"{rel} appeared in the canonical directory after "
                               "the snapshot", EXIT_STALE)
        if not cand.is_file():
            if rel in deletes and (record.get(rel) or rel in recovered):
                removals.append(rel)
            elif record.get(rel) is not None:
                raise HandoffError(f"candidate {rel} is missing; an absent file "
                                   "is not a removal")
            continue
        if rel in deletes:
            raise HandoffError(f"--delete {rel} but the candidate still has it")
        text = read_text(cand)
        if not base.is_file() or text != read_text(base):
            writes[rel] = text
    if not writes and not removals:
        return {"status": "no-op", "written": [], "removed": []}
    target = _publish_target(artifact_dir)
    pending = None
    if target is not None:
        if not args.docs_repo:
            raise HandoffError("a published design needs --docs-repo and "
                               "--push-remote to record the publication target "
                               "before saving")
        repo = Path(args.docs_repo)
        if not args.push_url:
            raise HandoffError("--push-url (the confirmed redacted push URL) is required")
        raw_url, push_url = _push_destination(repo, args.push_remote, args.push_url)
        remote_base = _destination_tip(repo, raw_url, target["branch"])
        if not remote_base:
            raise HandoffError(f"branch {target['branch']} not found at the push "
                               f"destination {push_url}", EXIT_STALE)
        primary_key = target.get("primary_local", TESTPLAN)
        if (primary_key in recovered and target.get("testplan_file_path")
                and (primary_key in writes or primary_key in removals)):
            shown = _git(repo, "show", f"{remote_base}:{target['testplan_file_path']}")
            if shown.returncode != 0 or sha256_text(shown.stdout) != recovered[primary_key]:
                raise HandoffError(
                    "the published testplan changed since it was recovered; the "
                    "staged bundle is kept — recover it again and re-confirm",
                    EXIT_STALE)
        pending = {"schema": SCHEMA, "state": "saving", "target": target,
                   "push": {"remote": args.push_remote, "url": push_url},
                   "remote_base": remote_base,
                   "comment_ids": [str(c) for c in (args.comment_id or [])],
                   "replied": [],
                   "supersedes_handoff": args.supersedes_handoff,
                   "index_digest": _index_digest(artifact_dir),
                   "files": {**{rel: sha256_text(_strip_footer(text))
                                for rel, text in writes.items()},
                             **{rel: None for rel in removals}},
                   "docs_commit": None}
        atomic_write(artifact_dir / PUBLISH_NAME,
                     json.dumps(pending, indent=2, sort_keys=True) + "\n")
    for rel, text in writes.items():
        atomic_write(artifact_dir / rel, text)
    for rel in removals:
        if (artifact_dir / rel).exists():
            (artifact_dir / rel).unlink()
    superseded = "deferred to publication"
    if pending is not None:
        pending["state"] = "saved"
        atomic_write(artifact_dir / PUBLISH_NAME,
                     json.dumps(pending, indent=2, sort_keys=True) + "\n")
    else:
        superseded = _retire_superseded(artifact_dir, args.supersedes_handoff)
    return {"status": "committed", "written": sorted(writes),
            "removed": removals, "pending_publication": pending is not None,
            "superseded_handoff": superseded if args.supersedes_handoff else "none"}


def _load_pending(artifact_dir: Path) -> dict:
    path = artifact_dir / PUBLISH_NAME
    if not path.is_file():
        raise HandoffError("no pending publication", EXIT_NO_HANDOFF)
    return json.loads(read_text(path))


def _save_pending(artifact_dir: Path, pending: dict) -> None:
    atomic_write(artifact_dir / PUBLISH_NAME,
                 json.dumps(pending, indent=2, sort_keys=True) + "\n")


def _verify_published_mapping(artifact_dir: Path, repo: Path,
                              target: dict, pending: dict) -> list[str]:
    """Pre-write gate: verify published mapping at the trusted docs root.

    When the pending publication has an ``index_digest`` (indexed
    artifacts), use the existing ``resolve_published_artifacts``
    resolver to confirm that the published artifact set at the docs
    root matches the pending target's companion/testplan paths.

    For legacy or non-indexed publications this is a no-op (returns []).
    """
    if not pending.get("index_digest"):
        return []                                 # legacy or no index
    dfp = target.get("design_file_path") or ""
    if not dfp:
        return []
    feature_path = str(Path(dfp).parent)
    docs_feature = repo / feature_path
    if not docs_feature.is_dir():
        return []        # first publish: no existing published artifacts
    try:
        vi = _load_vi()
        published_arts = vi.resolve_published_artifacts(
            docs_feature, docs_root=repo)
    except Exception as exc:                      # noqa: BLE001
        return [f"published mapping verification failed: {exc}"]
    # Build expected published filenames from the pending target
    expected_pub = set()
    tp_path = target.get("testplan_file_path")
    if tp_path:
        expected_pub.add(Path(tp_path).name)
    for _local, pub_path in (target.get("companions") or {}).items():
        expected_pub.add(Path(pub_path).name)
    # Build actual published filenames from the resolver
    actual_pub = {a.get("file") for a in published_arts}
    if actual_pub != expected_pub:
        return [
            "published validation artifact set does not match the pending "
            f"target (expected {sorted(expected_pub)}, "
            f"found {sorted(actual_pub)})"]
    return []


def _publication_status(artifact_dir: Path, docs_repo: str | None,
                        fetch: bool = False) -> dict:
    pending = _load_pending(artifact_dir)
    target = pending.get("target") or {}
    published_paths = _published_paths(target)
    expected = {published_paths[rel]: digest
                for rel, digest in pending.get("files", {}).items()
                if rel in published_paths}
    result = {"state": pending.get("state"),
              "comment_ids": pending.get("comment_ids", []),
              "replied": pending.get("replied", []),
              "docs_commit": pending.get("docs_commit"),
              "publish": {path: ("delete" if digest is None else "write")
                          for path, digest in sorted(expected.items())},
              "blocked": []}
    blocked = result["blocked"]
    current = _publish_target(artifact_dir) or {}
    primary_key = target.get("primary_local", TESTPLAN)
    if (pending.get("files", {}).get(primary_key, "") is None
            and current.get("testplan_file_path") is None):
        current = {**current, "testplan_file_path": target.get("testplan_file_path")}
    if current != target:
        blocked.append("publish target changed since the save")
    for rel, digest in sorted(pending.get("files", {}).items()):
        if content_hash(artifact_dir / rel) != digest:
            blocked.append(f"local {rel} does not match the saved content"
                           + (" (partial save)" if pending.get("state") == "saving" else ""))
    # Index drift: the validation-index.json mapping must not change
    # between the commit save and the publication action.
    recorded_idx = pending.get("index_digest")
    current_idx = _index_digest(artifact_dir)
    if recorded_idx != current_idx:
        blocked.append("validation-index.json changed since the save")
    if not expected:
        result["status"] = "blocked" if blocked else "local-only"
        return result
    if not docs_repo:
        result["status"] = "blocked" if blocked else "pending"
        return result
    repo, branch = Path(docs_repo), target.get("branch")
    push = pending.get("push") or {}
    raw_url = None
    try:
        raw_url, push_url = _push_destination(repo, push.get("remote", ""))
        if push_url != push.get("url"):
            blocked.append("push destination differs from the recorded target")
    except HandoffError as exc:
        blocked.append(str(exc))
    if _git_out(repo, "symbolic-ref", "--short", "HEAD") != branch:
        blocked.append(f"docs repo is not on branch {branch}")
    remote_tip = None
    if not blocked:
        try:
            remote_tip = (_destination_tip(repo, raw_url, branch) if fetch else
                          _git_out(repo, "rev-parse", "--verify",
                                   f"refs/respond-publish/{branch}"))
        except HandoffError as exc:
            blocked.append(str(exc))
        if not blocked and not remote_tip:
            blocked.append(f"branch {branch} not found at the push destination")
    if blocked:
        result["status"] = "blocked"
        return result
    result["remote_tip"] = remote_tip
    if all(_tree_hash(repo, remote_tip, path) == digest
           for path, digest in expected.items()):
        result.update(status="published", publish={})
        return result
    tracked = _git(repo, "status", "--porcelain", "--untracked-files=no")
    in_paths = _git(repo, "status", "--porcelain", "--", *expected)
    if tracked.returncode != 0 or in_paths.returncode != 0:
        blocked.append("could not read the docs repo status")
    elif tracked.stdout.strip() or in_paths.stdout.strip():
        blocked.append("docs repo has uncommitted or staged changes")
    if blocked:
        result["status"] = "blocked"
        return result
    base = pending.get("remote_base")
    commit = pending.get("docs_commit")
    head = _git_out(repo, "rev-parse", "HEAD")

    def is_ancestor(a: str, b: str) -> bool:
        return _git(repo, "merge-base", "--is-ancestor", a, b).returncode == 0

    if commit or (head and head != remote_tip and is_ancestor(remote_tip, head)):
        # A recorded docs commit, or a local commit left unrecorded by an
        # interruption: accept only the single approved update on top of
        # the freshly verified destination tip.
        candidate = commit or head
        problems = _validate_docs_commit(artifact_dir, repo, candidate, pending)
        if problems:
            blocked.append(("recorded" if commit else "unrecorded local")
                           + " docs commit does not match the save: "
                           + "; ".join(problems))
            result["status"] = "blocked"
            return result
        result.update(status="pending-push", docs_commit=candidate,
                      found_commit=not commit)
        return result
    if not base or any(_tree_hash(repo, remote_tip, path) != _tree_hash(repo, base, path)
                       for path in expected):
        blocked.append("affected docs content changed on the push destination since the save")
        result["status"] = "blocked"
        return result
    if head == remote_tip:
        # Checkout is current — verify published mapping before allowing
        # writes.  This is the pre-write gate: use the existing resolver
        # to confirm the published artifact set at the trusted docs root
        # matches the pending target's expectation.
        mapping_problems = _verify_published_mapping(
            artifact_dir, repo, target, pending)
        if mapping_problems:
            blocked.extend(mapping_problems)
            result["status"] = "blocked"
            return result
        result["status"] = "pending-publish"
    elif head and is_ancestor(head, remote_tip):
        result.update(status="pending-publish", behind=True)
    else:
        blocked.append("local docs branch diverged from the push destination")
        result["status"] = "blocked"
    return result


def _validate_docs_commit(artifact_dir: Path, repo: Path, sha: str,
                          pending: dict) -> list[str]:
    problems = []
    target = pending["target"]
    head = _git_out(repo, "rev-parse", "HEAD")
    if head != sha:
        problems.append("the docs commit is not the checked-out HEAD")
    expected = {_published_paths(target)[rel]: digest
                for rel, digest in pending["files"].items()
                if rel in _published_paths(target)}
    start = _git_out(repo, "rev-parse", "--verify",
                     f"refs/respond-publish/{target['branch']}")
    if not start or _git_out(repo, "rev-parse", f"{sha}^") != start \
            or _git_out(repo, "rev-list", "--count", f"{start}..{sha}") != "1":
        problems.append("the docs commit is not a single commit on the verified "
                        "push destination tip")
        return problems
    changed = set((_git_out(repo, "diff", "--name-only", start, sha) or "").splitlines())
    extra = changed - set(expected)
    if extra:
        problems.append("the docs commit changes unexpected paths: "
                        + ", ".join(sorted(extra)))
    for path, digest in expected.items():
        if _tree_hash(repo, sha, path) != digest:
            problems.append(f"the docs commit content of {path} does not match the save")
    return problems


def cmd_published_file(args: argparse.Namespace) -> dict:
    """Read-only: copy PATH from BRANCH at the push destination to OUT."""
    repo, out = Path(args.docs_repo), Path(args.out)
    if out.exists():
        out.unlink()            # never leave an older copy behind on failure
    raw_url, push_url = _push_destination(repo, args.push_remote, args.push_url)
    tip = _destination_tip(repo, raw_url, args.branch)
    if not tip:
        raise HandoffError(f"branch {args.branch} not found at {push_url}", EXIT_STALE)
    shown = _git(repo, "show", f"{tip}:{args.path}")
    if shown.returncode != 0 or not shown.stdout.strip():
        raise HandoffError(f"{args.path} not readable at {push_url}", EXIT_STALE)
    atomic_write(out, shown.stdout)
    return {"path": args.path, "push_url": push_url, "commit": tip, "out": str(out)}


def cmd_publication(args: argparse.Namespace) -> dict:
    artifact_dir = Path(args.artifact_dir)
    if args.action == "abandon":
        _load_pending(artifact_dir)
        (artifact_dir / PUBLISH_NAME).unlink()
        return {"abandoned": True}
    if args.action == "replied":
        pending = _load_pending(artifact_dir)
        ids = [str(c) for c in (args.comment_id or [])]
        if not set(ids) <= set(pending.get("comment_ids", [])):
            raise HandoffError("comment ids are not pending in this publication")
        pending["replied"] = sorted(set(pending.get("replied", [])) | set(ids))
        _save_pending(artifact_dir, pending)
        return {"replied": pending["replied"]}
    if not args.docs_repo:
        raise HandoffError(f"{args.action} needs --docs-repo")
    repo = Path(args.docs_repo)
    status = _publication_status(artifact_dir, args.docs_repo,
                                 fetch=args.action in ("check", "prepare", "push", "clear"))
    if status["status"] == "blocked":
        raise _Report(status, EXIT_STALE)
    if args.action == "check":
        return status
    if args.action == "prepare":
        if status.get("behind"):
            merged = _git(repo, "merge", "--ff-only", "--quiet", status["remote_tip"])
            if merged.returncode != 0:
                raise _Report({**status, "status": "blocked",
                               "blocked": ["fast-forward to the push destination failed"]},
                              EXIT_STALE)
            status = _publication_status(artifact_dir, args.docs_repo, fetch=False)
            if status["status"] == "blocked" or status.get("behind"):
                raise _Report({**status, "status": "blocked"}, EXIT_STALE)
        return status
    pending = _load_pending(artifact_dir)
    if args.action == "committed":
        found = status["status"] == "pending-push" and status.get("found_commit")
        if not (status["status"] == "pending-publish" or found) or not args.sha:
            raise HandoffError("committed needs a new docs commit for the save and --sha")
        problems = _validate_docs_commit(artifact_dir, repo, args.sha, pending)
        if problems:
            raise _Report({**status, "status": "blocked", "blocked": problems}, EXIT_STALE)
        pending.update(state="committed", docs_commit=args.sha)
        _save_pending(artifact_dir, pending)
        return {"state": "committed", "docs_commit": args.sha}
    if args.action == "push":
        if status["status"] == "pending-push":
            commit, branch = status["docs_commit"], pending["target"]["branch"]
            problems = _validate_docs_commit(artifact_dir, repo, commit, pending) \
                if status.get("found_commit") else []
            if problems:
                raise _Report({**status, "status": "blocked", "blocked": problems},
                              EXIT_STALE)
            pending.update(state="committed", docs_commit=commit)
            _save_pending(artifact_dir, pending)
            pushed = _git(repo, "push", pending["push"]["remote"],
                          f"{commit}:refs/heads/{branch}")
            if pushed.returncode != 0:
                raise _Report({**status, "status": "push-failed",
                               "error": "push to the recorded destination "
                                        f"{pending['push']['url']} failed or was rejected"},
                              EXIT_STALE)
            status = _publication_status(artifact_dir, args.docs_repo, fetch=True)
        if status["status"] not in ("published", "local-only"):
            raise _Report(status, EXIT_STALE)
        pending["state"] = "published"
        _save_pending(artifact_dir, pending)
        return status
    # clear
    if status["status"] not in ("published", "local-only"):
        raise HandoffError("publication not verified on the docs remote: "
                           + status["status"], EXIT_STALE)
    log = artifact_dir / "responses.jsonl"
    logged = set()
    if log.is_file():
        for line in read_text(log).splitlines():
            if line.strip():
                logged.add(str(json.loads(line).get("comment_id")))
    skipped = {str(c) for c in (args.skip_reply or [])}
    open_ids = [c for c in status["comment_ids"] if c not in logged | skipped]
    if open_ids:
        raise HandoffError("replies not yet logged or dispositioned: "
                           + ", ".join(open_ids))
    pending = _load_pending(artifact_dir)
    metadata_cleaned = False
    p_target = pending.get("target") or {}
    deleted_path = p_target.get("testplan_file_path")
    p_primary = p_target.get("primary_local", TESTPLAN)
    if pending.get("files", {}).get(p_primary, "") is None and deleted_path:
        # The approved, verified testplan deletion is final: drop only the
        # recorded testplan path from the publish metadata (idempotent).
        meta_path = artifact_dir / "publish-metadata.json"
        meta = json.loads(read_text(meta_path))
        current = meta.get("testplan_file_path")
        if current not in (None, deleted_path):
            raise HandoffError("publish-metadata.json names a different testplan "
                               "path than the approved deletion; record kept", EXIT_STALE)
        if current is not None:
            meta.pop("testplan_file_path")
            atomic_write(meta_path, json.dumps(meta, indent=2) + "\n")
            metadata_cleaned = True
    superseded = _retire_superseded(artifact_dir, pending.get("supersedes_handoff"))
    (artifact_dir / PUBLISH_NAME).unlink()
    return {"cleared": True, "metadata_cleaned": metadata_cleaned,
            "superseded_handoff": superseded, **status}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("snapshot")
    p.add_argument("--artifact-dir", required=True)
    p.add_argument("--staging", required=True)
    p.add_argument("--recovered-testplan")
    p.set_defaults(func=cmd_snapshot)

    p = sub.add_parser("write")
    p.add_argument("--artifact-dir", required=True)
    p.add_argument("--staging", required=True)
    p.add_argument("--reason", required=True, choices=REASONS)
    p.add_argument("--comment-id", action="append")
    p.add_argument("--delete", action="append")
    p.add_argument("--supersede", action="store_true")
    p.set_defaults(func=cmd_write)

    p = sub.add_parser("check")
    p.add_argument("--artifact-dir", required=True)
    p.add_argument("--published-testplan")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("apply")
    p.add_argument("--artifact-dir", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--accept-proposal", action="append")
    p.add_argument("--decline", action="append")
    p.add_argument("--published-testplan")
    p.add_argument("--reconfirmed-stale", action="store_true")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("receipt")
    p.add_argument("--artifact-dir", required=True)
    p.add_argument("--staging", required=True)
    p.add_argument("--delete", action="append")
    p.add_argument("--published-testplan")
    p.set_defaults(func=cmd_receipt)

    p = sub.add_parser("close")
    p.add_argument("--artifact-dir", required=True)
    p.add_argument("--reason", required=True, choices=CLOSE_REASONS)
    p.add_argument("--run-id")
    p.set_defaults(func=cmd_close)

    p = sub.add_parser("commit")
    p.add_argument("--artifact-dir", required=True)
    p.add_argument("--staging", required=True)
    p.add_argument("--delete", action="append")
    p.add_argument("--comment-id", action="append")
    p.add_argument("--docs-repo")
    p.add_argument("--push-remote")
    p.add_argument("--push-url")
    p.add_argument("--supersedes-handoff")
    p.set_defaults(func=cmd_commit)

    p = sub.add_parser("published-file")
    p.add_argument("--docs-repo", required=True)
    p.add_argument("--push-remote", required=True)
    p.add_argument("--push-url", required=True)
    p.add_argument("--branch", required=True)
    p.add_argument("--path", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_published_file)

    p = sub.add_parser("publication")
    p.add_argument("--artifact-dir", required=True)
    p.add_argument("action", choices=("check", "prepare", "committed", "push",
                                      "replied", "clear", "abandon"))
    p.add_argument("--docs-repo")
    p.add_argument("--sha")
    p.add_argument("--comment-id", action="append")
    p.add_argument("--skip-reply", action="append")
    p.set_defaults(func=cmd_publication)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = args.func(args)
    except _Report as report:
        print(json.dumps(report.payload, indent=2, sort_keys=True))
        return report.code
    except HandoffError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    print(json.dumps(result, indent=2, sort_keys=True))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
