#!/usr/bin/env python3
"""Implement-specific publish destination resolver.

Wraps the shared resolve-remotes for normal topologies and adds a
fork-only early path for the common single-origin contributor case.

Usage:
  resolve_publish.py [--expected-upstream OWNER/REPO]

Output (stdout): JSON matching the shared resolve-remotes schema.

Exit codes:
  0  Success
  1  Resolution failed (details on stderr)

The fork-only path activates only when:
  - Exactly one local remote named 'origin'
  - Single fetch and single push URL identifying the same GitHub fork
  - isFork is true with a well-formed parent from a different owner
  - Parent consistent with --expected-upstream if supplied
  - No credential-bearing or unsupported transport URLs

For all other topologies (direct clone, split fetch/push, named fork
remote, multiple remotes) the shared resolver is called unchanged.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from typing import Any


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def _fail(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def _run_git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git"] + list(args),
        capture_output=True, text=True,
        timeout=30,
    )


def _normalize_github_repo(url: str) -> str:
    """Return owner/repo for a GitHub remote URL, or empty string."""
    from urllib.parse import urlparse
    value = url.strip()
    if not value:
        return ""
    if value.startswith("git@github.com:"):
        path = value.split(":", 1)[1]
    else:
        parsed = urlparse(value if "://" in value else f"//{value}")
        if parsed.hostname not in ("github.com", "www.github.com"):
            return ""
        path = parsed.path
    parts = path.strip("/").removesuffix(".git").split("/")
    if len(parts) != 2 or not all(parts):
        return ""
    return "/".join(parts)


def _url_has_credentials(url: str) -> bool:
    """Check if a URL embeds credentials (userinfo before @)."""
    from urllib.parse import urlsplit
    if url.startswith("git@github.com:"):
        return False  # SSH key auth, not embedded credentials
    try:
        parsed = urlsplit(url if "://" in url else f"//{url}")
        return parsed.username is not None or parsed.password is not None
    except ValueError:
        return "@" in url


def _is_supported_transport(url: str) -> bool:
    """Check URL is HTTPS or SSH GitHub transport."""
    if url.startswith("git@github.com:"):
        return True
    if url.startswith("https://github.com/") or url.startswith("https://www.github.com/"):
        return True
    return False


def _redact_url(url: str) -> str:
    """Remove credentials from URL for error messages."""
    from urllib.parse import urlsplit, urlunsplit
    if not url or url.startswith("git@github.com:"):
        return url
    try:
        parsed = urlsplit(url if "://" in url else f"//{url}")
        if parsed.username is None and parsed.password is None:
            return url
        hostname = parsed.hostname or ""
        if parsed.port is not None:
            hostname = f"{hostname}:{parsed.port}"
        return urlunsplit((parsed.scheme, hostname, parsed.path, "", ""))
    except ValueError:
        return "<redacted>" if "@" in url else url


def _gh_repo_metadata(repo: str) -> dict[str, Any]:
    """Load fork-parent metadata from GitHub."""
    r = subprocess.run(
        ["gh", "repo", "view", repo,
         "--json", "nameWithOwner,isFork,parent"],
        capture_output=True, text=True, timeout=30,
    )
    if r.returncode != 0:
        _fail(f"could not inspect GitHub repository '{repo}'")
    try:
        return json.loads(r.stdout)
    except (json.JSONDecodeError, ValueError):
        _fail(f"invalid GitHub metadata for '{repo}'")
    return {}  # unreachable


def _try_fork_only(expected_upstream: str) -> dict[str, Any] | None:
    """Attempt fork-only resolution. Returns output dict or None."""
    # Exactly one remote named 'origin'
    r = _run_git("remote")
    if r.returncode != 0:
        return None
    remotes = [n.strip() for n in r.stdout.splitlines() if n.strip()]
    if remotes != ["origin"]:
        return None  # Multiple or non-origin remotes → use shared resolver

    # Read ALL fetch URLs (not just first)
    r_fetch = _run_git("remote", "get-url", "--all", "--", "origin")
    if r_fetch.returncode != 0:
        _fail("could not read fetch URLs for 'origin'")
    fetch_urls = [u.strip() for u in r_fetch.stdout.splitlines() if u.strip()]
    if len(fetch_urls) != 1:
        _fail(f"fork-only: origin has {len(fetch_urls)} fetch URLs, need exactly 1")

    r_push = _run_git("remote", "get-url", "--push", "--all", "--", "origin")
    if r_push.returncode != 0:
        _fail("could not read push URLs for 'origin'")
    push_urls = [u.strip() for u in r_push.stdout.splitlines() if u.strip()]
    if len(push_urls) != 1:
        _fail(f"fork-only: origin has {len(push_urls)} push URLs, need exactly 1")

    fetch_url = fetch_urls[0]
    push_url = push_urls[0]

    # Credential and transport checks
    for url in (fetch_url, push_url):
        if _url_has_credentials(url):
            _fail("fork-only: URL embeds credentials")
        if not _is_supported_transport(url):
            # Allow non-github.com URLs only if they normalize to a
            # GitHub repo (e.g., proxy rewrites)
            if not _normalize_github_repo(url):
                _fail(f"fork-only: unsupported transport: {_redact_url(url)}")

    # Both must identify the same GitHub fork
    fetch_repo = _normalize_github_repo(fetch_url)
    push_repo = _normalize_github_repo(push_url)
    if not fetch_repo:
        _fail("fork-only: could not identify fetch URL as GitHub repository")
    if not push_repo:
        _fail("fork-only: could not identify push URL as GitHub repository")
    if fetch_repo.casefold() != push_repo.casefold():
        _fail("fork-only: fetch and push URLs identify different repositories")

    fork_identity = fetch_repo

    # GitHub metadata
    meta = _gh_repo_metadata(fork_identity)
    canonical = meta.get("nameWithOwner", "")
    if not canonical or canonical.casefold() != fork_identity.casefold():
        _fail(f"fork-only: canonical name '{canonical}' does not match "
              f"remote identity '{fork_identity}'")
    if not meta.get("isFork"):
        return None  # Not a fork → fall through to shared resolver (direct clone)

    parent_obj = meta.get("parent")
    if not isinstance(parent_obj, dict):
        _fail("fork-only: fork has no parent metadata")
    parent_repo = parent_obj.get("nameWithOwner", "")
    if not parent_repo or "/" not in parent_repo:
        _fail(f"fork-only: malformed parent: {parent_repo!r}")

    # Parent must be a different owner
    fork_owner = fork_identity.split("/")[0]
    parent_owner = parent_repo.split("/")[0]
    if fork_owner.casefold() == parent_owner.casefold():
        _fail("fork-only: fork and parent have the same owner")

    # Check against expected upstream if provided
    if expected_upstream:
        if parent_repo.casefold() != expected_upstream.casefold():
            _fail(f"fork-only: parent '{parent_repo}' does not match "
                  f"expected upstream '{expected_upstream}'")

    return {
        "upstream_remote": "",
        "push_remote": "origin",
        "push_url": _redact_url(push_url),
        "upstream_repo": parent_repo,
        "push_repo": canonical,
        "fork_owner": fork_owner,
        "cross_repository": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Implement-specific publish destination resolver",
    )
    parser.add_argument(
        "--expected-upstream", default="",
        help="Expected upstream owner/repo from ingest context",
    )
    args = parser.parse_args()

    # Try fork-only path first
    result = _try_fork_only(args.expected_upstream)
    if result is not None:
        print(json.dumps(result, indent=2))
        return 0

    # Fall through to shared resolver for normal topologies
    shared_script = os.path.join(SCRIPT_DIR, "..", "..", "_shared",
                                 "scripts", "publish.py")
    shared_script = os.path.realpath(shared_script)
    if not os.path.isfile(shared_script):
        _fail(f"shared publish script not found: {shared_script}")

    r = subprocess.run(
        [sys.executable, "-I", shared_script, "resolve-remotes"],
        capture_output=True, text=True, timeout=30,
    )
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr, end="")
        sys.exit(r.returncode)
    print(r.stdout, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
