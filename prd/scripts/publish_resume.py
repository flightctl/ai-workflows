#!/usr/bin/env python3
"""Deterministic resume support for a PRD revision saved but not yet published.

`/revise` saves the canonical PRD before it updates the docs repo.  If the
docs-repo commit or push then fails, the next run must finish that exact
publication instead of re-running the revision or guessing from the docs
repo's shape.  This script records the saved revision just before the docs
copy and later classifies the docs repo against that record.

Subcommands:
  check-pr  Read-only: verify that `gh pr view` JSON for the PR number in
          publish-metadata.json, read from the resolver's canonical repo,
          is open and has exactly the confirmed head repository and the
          recorded branch.  Run before any docs-repo checkout or write.
  record  After the canonical save, with the docs repo clean and on the PR
          branch: verify the confirmed push remote has exactly the
          confirmed (redacted) push URL, read the branch tip from that
          push destination, fast-forward a branch that is only behind,
          and write publish-pending.json (branch, published path, push
          remote and redacted push URL, destination tip, and a
          footer-insensitive hash of the saved PRD).
  status  Fetch, then classify: published, pending-push (one exact local
          commit), pending-commit (only the exact PRD copy is changed),
          pending-copy (clean, nothing done yet) or blocked.
  push    Push the one exact local commit to the recorded branch at the
          recorded push destination, re-read it there and verify.
  clear   Remove the record once the remote has the saved PRD.

Usage:
  publish_resume.py check-pr --artifact-dir DIR --pr-json FILE
                           --upstream-repo OWNER/REPO --push-repo OWNER/REPO
  publish_resume.py record --artifact-dir DIR --docs-repo DIR
                           --push-remote NAME --push-url REDACTED_URL
                           --pr-json FILE --upstream-repo OWNER/REPO
                           --push-repo OWNER/REPO
  publish_resume.py push   --artifact-dir DIR --docs-repo DIR --pr-json FILE
  publish_resume.py status --artifact-dir DIR --docs-repo DIR
  publish_resume.py clear  --artifact-dir DIR --docs-repo DIR

Environment variables:
  None.  The script never contacts GitHub or Jira and never writes
  provenance.  It reads the feature branch only from the recorded push
  destination (into the private local ref refs/prd-publish/<branch>);
  only `push` writes, and only that branch at that destination.  Remote
  URLs are stored and printed redacted.

Exit codes:
  0 -- success (status: a non-blocked state was printed)
  1 -- invalid input or state (nothing written)
  2 -- no pending publication record
  3 -- blocked: the state cannot be verified as the exact saved revision
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

RECORD = "publish-pending.json"
PRD = "03-prd.md"


class ResumeError(Exception):
    def __init__(self, message: str, code: int = 1, payload: dict | None = None):
        super().__init__(message)
        self.code, self.payload = code, payload


def _strip_footer(text: str) -> str:
    script = Path(__file__).resolve().parents[2] / "_shared/scripts/provenance.py"
    spec = importlib.util.spec_from_file_location("_provenance", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.strip_provenance_section(text)


def _digest(text: str) -> str:
    return hashlib.sha256(_strip_footer(text).encode("utf-8")).hexdigest()


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], text=True,
                          capture_output=True, check=False)


def _out(repo: Path, *args: str) -> str | None:
    done = _git(repo, *args)
    return done.stdout.strip() if done.returncode == 0 else None


def _redact(url: str) -> str:
    script = Path(__file__).resolve().parents[2] / "_shared/scripts/publish.py"
    spec = importlib.util.spec_from_file_location("_publish", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._redact_remote_url(url)


def _destination(repo: Path, remote: str | None, confirmed: str | None) -> str:
    """Raw push URL of REMOTE, which must have exactly the confirmed URL."""
    if not remote or not confirmed:
        raise ResumeError("no confirmed push destination for this publication; the "
                          "PRD is saved locally but not published", 3)
    urls = (_out(repo, "remote", "get-url", "--push", "--all", remote) or "").split()
    if len(urls) != 1:
        raise ResumeError(f"push remote '{remote}' must have exactly one push "
                          f"destination (found {len(urls)})", 3)
    if _redact(urls[0]) != confirmed:
        raise ResumeError(f"push remote '{remote}' no longer points to the confirmed "
                          "push URL", 3)
    return urls[0]


def _destination_tip(repo: Path, raw_url: str, branch: str) -> str | None:
    """Read BRANCH from the push destination into a private local ref."""
    listed = _git(repo, "ls-remote", "--heads", raw_url, f"refs/heads/{branch}")
    if listed.returncode != 0:
        raise ResumeError("could not read the push destination", 3)
    if not listed.stdout.strip():
        return None
    sha = listed.stdout.split()[0]
    private = f"refs/prd-publish/{branch}"
    fetched = _git(repo, "fetch", "--no-tags", "--quiet", raw_url,
                   f"+refs/heads/{branch}:{private}")
    if fetched.returncode != 0 or _out(repo, "rev-parse", private) != sha:
        raise ResumeError("fetch from the push destination failed", 3)
    return sha


def _write(path: Path, data: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(data, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, path)


def _target(artifact_dir: Path) -> dict:
    meta = artifact_dir / "publish-metadata.json"
    if not meta.is_file():
        raise ResumeError("publish-metadata.json missing; the PRD is not published")
    data = json.loads(meta.read_text(encoding="utf-8"))
    path = data.get("prd_file_path") or data.get("file_path")
    if not data.get("branch") or not path:
        raise ResumeError("publish-metadata.json lacks branch or PRD path")
    return {"branch": data["branch"], "path": path, "pr_number": data.get("pr_number")}


def _pr_problems(pr_json: str | None, number, upstream: str, push_repo: str,
                 branch: str) -> list[str]:
    """Problems with the open docs PR head, from `gh pr view --json` output."""
    if not pr_json or not Path(pr_json).is_file():
        return ["docs PR metadata not available"]
    try:
        pr = json.loads(Path(pr_json).read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return ["docs PR metadata is not valid JSON"]
    problems = []
    if not number or str(pr.get("number")) != str(number):
        problems.append("docs PR number does not match publish-metadata.json")
    if pr.get("state") != "OPEN":
        problems.append("docs PR is not open")
    head_owner = ((pr.get("headRepositoryOwner") or {}).get("login") or "")
    head_name = ((pr.get("headRepository") or {}).get("name") or "")
    if f"{head_owner}/{head_name}".casefold() != (push_repo or "").casefold():
        problems.append("docs PR head repository is not the confirmed push repository")
    if pr.get("headRefName") != branch:
        problems.append("docs PR head branch is not the recorded branch")
    if not upstream:
        problems.append("canonical repository not resolved")
    return problems


def cmd_check_pr(args: argparse.Namespace) -> dict:
    target = _target(Path(args.artifact_dir))
    problems = _pr_problems(args.pr_json, target["pr_number"], args.upstream_repo,
                            args.push_repo, target["branch"])
    if problems:
        raise ResumeError("docs PR does not match the publication target; the PRD is "
                          "saved locally but not published", 3, {"blocked": problems})
    return {"pr": target["pr_number"], "upstream_repo": args.upstream_repo,
            "push_repo": args.push_repo, "branch": target["branch"]}


def _canonical(artifact_dir: Path) -> str:
    prd = artifact_dir / PRD
    if not prd.is_file():
        raise ResumeError(f"{prd} missing")
    return _digest(prd.read_text(encoding="utf-8"))


def cmd_record(args: argparse.Namespace) -> dict:
    artifact_dir, repo = Path(args.artifact_dir), Path(args.docs_repo)
    if (artifact_dir / RECORD).exists():
        raise ResumeError("an unfinished publication is already recorded; resume it first")
    target = _target(artifact_dir)
    pr = cmd_check_pr(args)
    if _out(repo, "symbolic-ref", "--short", "HEAD") != target["branch"]:
        raise ResumeError(f"docs repo is not on {target['branch']}")
    if _out(repo, "status", "--porcelain") != "":
        raise ResumeError("docs repo has uncommitted or untracked changes, or its "
                          "status could not be read")
    raw = _destination(repo, args.push_remote, args.push_url)
    tip = _destination_tip(repo, raw, target["branch"])
    if not tip:
        raise ResumeError(f"branch {target['branch']} not found at the push destination", 3)
    head = _out(repo, "rev-parse", "HEAD")
    if head != tip:
        if _git(repo, "merge-base", "--is-ancestor", head, tip).returncode != 0 or \
                _git(repo, "merge", "--ff-only", "--quiet", tip).returncode != 0:
            raise ResumeError("docs branch diverged from the push destination", 3)
    record = {"schema": 1, "branch": target["branch"], "path": target["path"],
              "pr_number": pr["pr"], "upstream_repo": pr["upstream_repo"],
              "push_repo": pr["push_repo"], "remote_base": tip,
              "push_remote": args.push_remote, "push_url": args.push_url,
              "saved": _canonical(artifact_dir)}
    _write(artifact_dir / RECORD, record)
    return record


def _status(artifact_dir: Path, repo: Path) -> dict:
    path = artifact_dir / RECORD
    if not path.is_file():
        raise ResumeError("no pending publication", 2)
    record = json.loads(path.read_text(encoding="utf-8"))
    blocked: list[str] = []
    result = {"status": "blocked", "blocked": blocked, "branch": record["branch"],
              "path": record["path"]}
    try:
        current = _target(artifact_dir)
        if (current["branch"], current["path"]) != (record["branch"], record["path"]):
            blocked.append("publish metadata changed since the save")
        if _canonical(artifact_dir) != record["saved"]:
            blocked.append("canonical PRD changed since the save")
    except ResumeError as exc:
        blocked.append(str(exc))
    if _out(repo, "symbolic-ref", "--short", "HEAD") != record["branch"]:
        blocked.append(f"docs repo is not on {record['branch']}")
    tip = None
    if not blocked:
        try:
            raw = _destination(repo, record.get("push_remote"), record.get("push_url"))
            tip = _destination_tip(repo, raw, record["branch"])
            if not tip:
                blocked.append("branch not found at the push destination")
        except ResumeError as exc:
            blocked.append(str(exc))
    if blocked:
        return result
    result["push_remote"], result["push_url"] = record["push_remote"], record["push_url"]
    remote_file = _git(repo, "show", f"{tip}:{record['path']}")
    if remote_file.returncode == 0 and _digest(remote_file.stdout) == record["saved"]:
        result.update(status="published")
        return result
    base, head = record["remote_base"], _out(repo, "rev-parse", "HEAD")
    if tip != base:
        blocked.append("remote branch moved since the save")
        return result
    porcelain = _out(repo, "status", "--porcelain")
    if porcelain is None:
        blocked.append("docs repo status could not be read")
        return result
    dirty = [line for line in porcelain.splitlines() if line]
    if head != base:
        problems = []
        if _out(repo, "rev-parse", f"{head}^") != base or \
                _out(repo, "rev-list", "--count", f"{base}..{head}") != "1":
            problems.append("local branch is not one commit on the recorded remote tip")
        elif (_out(repo, "diff", "--name-only", base, head) or "").splitlines() != [record["path"]]:
            problems.append("local commit changes paths other than the PRD")
        else:
            shown = _git(repo, "show", f"{head}:{record['path']}")
            if shown.returncode != 0 or _digest(shown.stdout) != record["saved"]:
                problems.append("local commit does not contain the saved PRD")
        if dirty:
            problems.append("docs repo has uncommitted or untracked changes")
        if problems:
            blocked.extend(problems)
            return result
        result.update(status="pending-push", commit=head)
        return result
    if not dirty:
        result.update(status="pending-copy")
        return result
    paths = {line[3:] for line in dirty}
    copy = repo / record["path"]
    if paths == {record["path"]} and copy.is_file() and \
            _digest(copy.read_text(encoding="utf-8")) == record["saved"]:
        result.update(status="pending-commit")
        return result
    blocked.append("docs repo has uncommitted changes other than the exact saved PRD")
    return result


def cmd_status(args: argparse.Namespace) -> dict:
    result = _status(Path(args.artifact_dir), Path(args.docs_repo))
    if result["status"] == "blocked":
        raise ResumeError("blocked", 3, result)
    return result


def cmd_push(args: argparse.Namespace) -> dict:
    artifact_dir, repo = Path(args.artifact_dir), Path(args.docs_repo)
    result = cmd_status(args)
    if result["status"] == "published":
        return result
    if result["status"] != "pending-push":
        raise ResumeError(f"nothing to push ({result['status']})", 3, result)
    record = json.loads((artifact_dir / RECORD).read_text(encoding="utf-8"))
    problems = (["record lacks the docs PR identity; reconcile manually"]
                if not record.get("push_repo") else
                _pr_problems(args.pr_json, record.get("pr_number"),
                             record.get("upstream_repo"), record["push_repo"],
                             record["branch"]))
    if problems:
        raise ResumeError("docs PR no longer matches the recorded target", 3,
                          {**result, "status": "blocked", "blocked": problems})
    pushed = _git(repo, "push", result["push_remote"],
                  f"{result['commit']}:refs/heads/{result['branch']}")
    if pushed.returncode != 0:
        raise ResumeError("push to the docs remote failed or was rejected", 3,
                          {**result, "status": "push-failed"})
    after = _status(artifact_dir, repo)
    if after["status"] != "published":
        raise ResumeError("push not verified on the docs remote", 3, after)
    return after


def cmd_clear(args: argparse.Namespace) -> dict:
    result = cmd_status(args)
    if result["status"] != "published":
        raise ResumeError(f"publication not verified ({result['status']})", 3, result)
    (Path(args.artifact_dir) / RECORD).unlink()
    return {"cleared": True, **result}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("check-pr")
    p.add_argument("--artifact-dir", required=True)
    p.add_argument("--pr-json", required=True)
    p.add_argument("--upstream-repo", required=True)
    p.add_argument("--push-repo", required=True)
    p.set_defaults(func=cmd_check_pr)
    for name, func in (("record", cmd_record), ("status", cmd_status),
                       ("push", cmd_push), ("clear", cmd_clear)):
        p = sub.add_parser(name)
        p.add_argument("--artifact-dir", required=True)
        p.add_argument("--docs-repo", required=True)
        if name == "record":
            p.add_argument("--push-remote", required=True)
            p.add_argument("--push-url", required=True)
            p.add_argument("--upstream-repo", required=True)
            p.add_argument("--push-repo", required=True)
        if name in ("record", "push"):
            p.add_argument("--pr-json", required=True)
        p.set_defaults(func=func)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(args.func(args), indent=2, sort_keys=True))
        return 0
    except ResumeError as exc:
        if exc.payload is not None:
            print(json.dumps(exc.payload, indent=2, sort_keys=True))
        print(f"error: {exc}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
