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


def _is_github_ssh(url: str) -> bool:
    """Check if URL is a supported GitHub SSH transport.

    Accepts both SCP-like (git@github.com:owner/repo.git) and
    URI-form (ssh://git@github.com/owner/repo.git). The 'git' user
    is the standard SSH login for GitHub, not secret userinfo.
    """
    if url.startswith("git@github.com:"):
        return True
    if url.startswith("ssh://git@github.com/"):
        return True
    return False


def _url_has_credentials(url: str) -> bool:
    """Check if a URL embeds credentials (userinfo before @).

    GitHub SSH URLs use 'git' as the standard SSH login, which is
    not a secret credential. Only HTTPS userinfo and SSH URLs with
    a password or non-'git' username are rejected.
    """
    from urllib.parse import urlsplit
    if _is_github_ssh(url):
        # SSH URI form: check for password in userinfo
        if url.startswith("ssh://"):
            parsed = urlsplit(url)
            if parsed.password is not None:
                return True  # SSH with embedded password
            # username 'git' is the expected SSH login
            if parsed.username and parsed.username != "git":
                return True  # unexpected SSH user
        return False  # SCP-like or clean SSH URI
    try:
        parsed = urlsplit(url if "://" in url else f"//{url}")
        return parsed.username is not None or parsed.password is not None
    except ValueError:
        return "@" in url



def _redact_url(url: str) -> str:
    """Remove credentials from URL for error messages."""
    from urllib.parse import urlsplit, urlunsplit
    if not url or _is_github_ssh(url):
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
    """Load fork-parent metadata from an explicit github.com repository.

    Uses an HTTPS github.com positional URL to scope the query to
    github.com regardless of local gh host configuration.
    """
    # Validate repo looks like owner/repo before constructing URL
    parts = repo.strip().split("/")
    if len(parts) != 2 or not all(parts):
        _fail("repository identity is not a valid owner/repo")
    gh_url = f"https://github.com/{parts[0]}/{parts[1]}"
    r = subprocess.run(
        ["gh", "repo", "view", gh_url,
         "--json", "nameWithOwner,isFork,parent"],
        capture_output=True, text=True, timeout=30,
    )
    if r.returncode != 0:
        _fail("could not inspect the GitHub repository")
    try:
        data = json.loads(r.stdout)
    except (json.JSONDecodeError, ValueError):
        _fail("GitHub repository metadata is not valid JSON")
        return {}  # unreachable
    if not isinstance(data, dict):
        _fail("GitHub repository metadata has unexpected shape")
    return data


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
        return None  # Multiple fetch URLs → shared resolver

    r_push = _run_git("remote", "get-url", "--push", "--all", "--", "origin")
    if r_push.returncode != 0:
        return None  # Cannot read push URLs → shared resolver
    push_urls = [u.strip() for u in r_push.stdout.splitlines() if u.strip()]
    if len(push_urls) != 1:
        return None  # Multiple push URLs → shared resolver

    fetch_url = fetch_urls[0]
    push_url = push_urls[0]

    # Both URLs must normalize to the same GitHub repository for
    # the fork-only path.  When they differ (e.g. split fetch
    # upstream / push fork) or cannot be identified, delegate to
    # the shared resolver which handles that topology.
    fetch_repo = _normalize_github_repo(fetch_url)
    push_repo = _normalize_github_repo(push_url)
    if not fetch_repo or not push_repo:
        return None  # Cannot identify → shared resolver
    if fetch_repo.casefold() != push_repo.casefold():
        return None  # Different repos (split remote) → shared resolver

    # Strict URL validation for the fork-only special case: accept
    # only recognized credential-free GitHub HTTPS or SSH URLs with
    # valid owner/repo, no path extras, query, fragment, or auth.
    for url in (fetch_url, push_url):
        if _url_has_credentials(url):
            _fail("remote URL embeds credentials")
        if _is_github_ssh(url):
            # SCP-like (git@github.com:o/r.git) or SSH URI
            # (ssh://git@github.com/o/r.git)
            if url.startswith("git@github.com:"):
                path = url.split(":", 1)[1]
            else:
                from urllib.parse import urlsplit
                parsed = urlsplit(url)
                if parsed.query or parsed.fragment:
                    _fail("remote URL contains query or fragment")
                path = parsed.path
            segs = path.strip("/").removesuffix(".git").split("/")
            if len(segs) != 2 or not all(segs):
                _fail("SSH remote URL has invalid path")
        elif url.startswith("https://github.com/") or url.startswith("https://www.github.com/"):
            from urllib.parse import urlsplit
            parsed = urlsplit(url)
            if parsed.query or parsed.fragment:
                _fail("remote URL contains query or fragment")
            segs = parsed.path.strip("/").removesuffix(".git").split("/")
            if len(segs) != 2 or not all(segs):
                _fail("HTTPS remote URL has invalid path")
        else:
            _fail("remote URL is not a recognized GitHub transport")

    fork_identity = fetch_repo

    # GitHub metadata — require explicit boolean isFork and valid
    # canonical nameWithOwner matching the endpoint identity.
    meta = _gh_repo_metadata(fork_identity)
    canonical = meta.get("nameWithOwner", "")
    if not isinstance(canonical, str) or "/" not in canonical:
        _fail("repository metadata is missing or malformed")
    if canonical.casefold() != fork_identity.casefold():
        _fail("repository canonical name does not match remote identity")
    if meta.get("isFork") is not True:
        return None  # Not a fork → fall through to shared resolver

    parent_obj = meta.get("parent")
    if not isinstance(parent_obj, dict):
        _fail("fork metadata is missing parent information")
    # GitHub parent object may use nameWithOwner or owner.login + name
    parent_repo = parent_obj.get("nameWithOwner", "")
    if not parent_repo:
        owner_obj = parent_obj.get("owner")
        name = parent_obj.get("name", "")
        if isinstance(owner_obj, dict) and owner_obj.get("login") and name:
            parent_repo = f"{owner_obj['login']}/{name}"
    if (not isinstance(parent_repo, str)
            or "/" not in parent_repo
            or len(parent_repo.split("/")) != 2
            or not all(parent_repo.split("/"))):
        _fail("fork parent metadata is malformed")

    # Parent must be a different owner
    fork_owner = fork_identity.split("/")[0]
    parent_owner = parent_repo.split("/")[0]
    if fork_owner.casefold() == parent_owner.casefold():
        _fail("fork and parent have the same owner")

    # Expected upstream must be provided from the story context;
    # the fork-only path cannot safely guess the PR base.
    if not expected_upstream:
        _fail("fork-only topology requires --expected-upstream from "
              "the story context (01-context.md)")
    if parent_repo.casefold() != expected_upstream.casefold():
        _fail("fork parent does not match the expected upstream "
              "repository from the story context")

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
