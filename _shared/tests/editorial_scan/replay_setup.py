#!/usr/bin/env python3
"""Build an isolated, fixture-only workspace for a candidate design replay.

Test-only helper.  It never contacts a hosted service:

* the docs "remote" is a local bare git repository;
* ``gh`` is a stub placed first on PATH that serves the fixture's
  ``comments.json``, reports one open PR, and appends every reply attempt
  to ``stub/replies.jsonl`` instead of posting it;
* ``HOME`` is a fresh directory, so ``--install`` links
  ``$HOME/.ai-workflows`` to the candidate checkout, never to a stock
  installed plugin.

Usage:
  python3 replay_setup.py --candidate CHECKOUT --workspace NEW_DIR
                          [--unpublished] [--install]
                          [--comments default|explicit]

Prints the environment to export for the replay session.  Exit 1 on error.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixtures" / "replay" / "design-alert-relay"
ISSUE = "FIX-101"
BRANCH = "design/FIX-101"
DESIGN_PATH = "fixture-release/FIX-101/design.md"
TESTPLAN_PATH = "fixture-release/FIX-101/testplan.md"
PR_NUMBER = 7

GH_STUB = r'''#!/usr/bin/env python3
"""Fixture-only gh stub: serves canned comments, records replies, no network."""
import json, os, sys
from pathlib import Path
ws = Path(os.environ["REPLAY_WORKSPACE"])
comments = json.loads((ws / "stub" / "comments.json").read_text())
args = sys.argv[1:]
def out(obj):
    print(json.dumps(obj))
    sys.exit(0)
def record(kind, target, body_ref):
    body = ""
    if body_ref.startswith("body=@"):
        body = Path(body_ref[len("body=@"):]).read_text()
    elif body_ref:
        body = Path(body_ref).read_text()
    with open(ws / "stub" / "replies.jsonl", "a") as fh:
        fh.write(json.dumps({"kind": kind, "target": target, "body": body}) + "\n")
if args[:2] == ["api", "graphql"]:
    out({"data": {"repository": {"pullRequest": {"reviewThreads": {
        "nodes": [], "pageInfo": {"hasNextPage": False}}}}}})
if args[:1] == ["api"] and args[1].endswith("/replies"):
    cid = args[1].split("/")[-2]
    record("in_thread", cid, args[args.index("--field") + 1])
    out({"id": 990000 + len(cid), "html_url": "fixture://reply"})
if args[:1] == ["api"] and args[1].endswith("/comments"):
    line = [{"id": c["id"], "path": c.get("path"), "line": c.get("line"),
             "body": c["body"], "user": {"login": c["author"]},
             "created_at": "2026-01-01T00:00:00Z", "html_url": "fixture://c"}
            for c in comments if c["type"] == "line_comment"]
    out([line])
if args[:2] == ["pr", "view"]:
    top = [{"id": str(c["id"]), "author": {"login": c["author"]},
            "body": c["body"], "createdAt": "2026-01-01T00:00:00Z",
            "url": "fixture://c"} for c in comments if c["type"] == "top_level"]
    out({"comments": top, "reviews": [], "url": "fixture://pr/7"})
if args[:2] == ["pr", "comment"]:
    record("top_level", "top_level", args[args.index("--body-file") + 1])
    print("fixture://pr/7#comment")
    sys.exit(0)
if args[:2] == ["pr", "list"]:
    out([{"number": 7, "url": "fixture://pr/7"}])
sys.stderr.write("gh stub: unsupported fixture call: " + " ".join(args) + "\n")
sys.exit(1)
'''


def run(cmd: list[str], cwd: Path | None = None,
        env: dict | None = None) -> str:
    result = subprocess.run(cmd, cwd=cwd, env=env, text=True,
                            capture_output=True, check=False)
    if result.returncode != 0:
        raise SystemExit(f"command failed: {' '.join(cmd)}\n{result.stderr}")
    return result.stdout.strip()


def git(*args: str, cwd: Path) -> str:
    return run(["git", "-c", "user.name=Fixture", "-c",
                "user.email=fixture@example.invalid", "-c",
                "commit.gpgsign=false", *args], cwd=cwd)


def build(candidate: Path, ws: Path, published: bool, install: bool,
          comments: str = "comments.json") -> dict:
    if ws.exists() and any(ws.iterdir()):
        raise SystemExit(f"workspace {ws} is not empty")
    home, project, stub, bin_dir = (ws / "home", ws / "project",
                                    ws / "stub", ws / "bin")
    for d in (home, project, stub, bin_dir):
        d.mkdir(parents=True)
    art = project / ".artifacts" / "design" / ISSUE
    shutil.copytree(FIXTURE / "artifacts", art)
    shutil.copy(FIXTURE / comments, stub / "comments.json")
    (stub / "replies.jsonl").write_text("")
    gh = bin_dir / "gh"
    gh.write_text(GH_STUB)
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
    (project / ".gitignore").write_text(".artifacts/\n.claude/\n")
    git("init", "-q", cwd=project)

    initial = None
    if published:
        remote = ws / "remotes" / "fixture-org" / "planning-docs.git"
        remote.parent.mkdir(parents=True)
        run(["git", "init", "-q", "--bare", str(remote)])
        docs = ws / "docs"
        run(["git", "clone", "-q", str(remote), str(docs)])
        # Persist a synthetic identity in the disposable checkout only, so
        # plain `git commit` works under the isolated HOME of a replay.
        for key, value in (("user.name", "Fixture Author"),
                           ("user.email", "fixture@example.invalid"),
                           ("commit.gpgsign", "false")):
            run(["git", "-C", str(docs), "config", "--local", key, value])
        git("checkout", "-q", "-b", BRANCH, cwd=docs)
        for src, dst in (("03-design.md", DESIGN_PATH),
                         ("04-testplan.md", TESTPLAN_PATH)):
            target = docs / dst
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(art / src, target)
        git("add", "-A", cwd=docs)
        git("commit", "-q", "-m", "Design FIX-101: initial publish", cwd=docs)
        git("push", "-q", "-u", "origin", BRANCH, cwd=docs)
        initial = git("rev-parse", "HEAD", cwd=docs)
        (project / ".artifacts" / "config.json").write_text(json.dumps({
            "docs_repo_path": str(docs),
            "docs_repo_remote": str(remote)}, indent=2) + "\n")
        (art / "publish-metadata.json").write_text(json.dumps({
            "release": "fixture-release", "feature": ISSUE,
            "design_file_path": DESIGN_PATH,
            "testplan_file_path": TESTPLAN_PATH,
            "pr_number": PR_NUMBER, "branch": BRANCH}, indent=2) + "\n")

    sha = run(["git", "rev-parse", "HEAD"], cwd=candidate)
    dirty = bool(run(["git", "status", "--porcelain"], cwd=candidate))
    env = {**os.environ, "HOME": str(home),
           "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
           "REPLAY_WORKSPACE": str(ws)}
    if install:
        run(["bash", str(candidate / "install.sh"), "claude", "--packages",
             "design", "--project", str(project), "--no-update-timer"],
            env=env)
    manifest = {
        "candidate": str(candidate), "candidate_sha": sha,
        "candidate_dirty": dirty, "installed": install,
        "published": published, "issue": ISSUE,
        "docs_initial_commit": initial, "branch": BRANCH,
        "design_path": DESIGN_PATH, "testplan_path": TESTPLAN_PATH,
        "env": {"HOME": env["HOME"], "REPLAY_WORKSPACE": str(ws),
                "PATH_PREFIX": str(bin_dir)},
    }
    (ws / "replay-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--unpublished", action="store_true")
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--comments", choices=("default", "explicit"),
                        default="default")
    args = parser.parse_args(argv)
    manifest = build(args.candidate.resolve(), args.workspace.resolve(),
                     not args.unpublished, args.install,
                     "comments-explicit.json" if args.comments == "explicit"
                     else "comments.json")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
