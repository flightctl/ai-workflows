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
  close     Remove the handoff after it was consumed (every handed-off edit
            is reflected in the canonical files), superseded or abandoned.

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
  respond_handoff.py close    --artifact-dir DIR
                              --reason consumed|superseded|abandoned

Environment variables:
  None.  The script never contacts GitHub, Jira, a docs repo or any network
  service, and never writes provenance.

Exit codes:
  0 -- success (check: handoff is fresh)
  1 -- error or invalid input (nothing is written on error)
  2 -- no handoff file exists (check, apply, close)
  3 -- stale: canonical files differ from the recorded baseline
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import stat
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = 1
HANDOFF_NAME = "respond-handoff.json"
DESIGN = "03-design.md"
TESTPLAN = "04-testplan.md"
STORIES = "06-stories"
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


def bundle_files(root: Path) -> list[str]:
    """Return bundle-relative paths of design bundle files under ROOT."""
    found: list[str] = []
    for name in (DESIGN, TESTPLAN):
        if (root / name).is_file():
            found.append(name)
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
    if not isinstance(recovered, dict) or TESTPLAN not in recovered:
        return []
    if not published or not Path(published).is_file():
        return [f"{TESTPLAN} (published copy not supplied)"]
    if sha256_text(read_text(Path(published))) != recovered[TESTPLAN]:
        return [f"{TESTPLAN} (published copy changed)"]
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
    for rel in (TESTPLAN,):
        record.setdefault(rel, None)  # absent at snapshot, not removed
    unavailable, recovered = [], {}
    if record[TESTPLAN] is None and published_testplan(artifact_dir):
        if args.recovered_testplan:
            text = read_text(Path(args.recovered_testplan))
            if not text.strip():
                raise HandoffError("--recovered-testplan is empty; a recovery "
                                   "counts only after a successful read of the "
                                   "current published testplan")
            contents[TESTPLAN] = text
            recovered[TESTPLAN] = sha256_text(text)
        else:
            unavailable.append(TESTPLAN)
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
    manifest = {"schema": SCHEMA, "files": record,
                "unavailable": unavailable, "recovered": recovered}
    atomic_write(staging / "baseline.json",
                 json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return {"staging": str(staging), "files": record,
            "unavailable": unavailable, "recovered": recovered}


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
              "reason": data.get("reason"),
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


def _reflected(artifact_dir: Path, edit: dict) -> bool:
    path = artifact_dir / edit["file"]
    if edit.get("delete"):
        return not path.exists()
    if not path.is_file():
        return False
    content = read_text(path)
    if edit["after"]:
        return edit["after"] in content
    return edit["before"] not in content


def cmd_close(args: argparse.Namespace) -> dict:
    artifact_dir = Path(args.artifact_dir)
    data = load_handoff(artifact_dir)
    if args.reason == "consumed":
        missing = [e["id"] for e in data["approved_edits"]
                   if not _reflected(artifact_dir, e)]
        if missing:
            raise HandoffError(
                "handoff not consumed: approved edits not reflected in the "
                "canonical files: " + ", ".join(missing)
                + " (save first, or close with an explicit superseded or "
                "abandoned reason)")
    handoff_path(artifact_dir).unlink()
    return {"closed": str(handoff_path(artifact_dir)), "reason": args.reason}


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

    p = sub.add_parser("close")
    p.add_argument("--artifact-dir", required=True)
    p.add_argument("--reason", required=True, choices=CLOSE_REASONS)
    p.set_defaults(func=cmd_close)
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
