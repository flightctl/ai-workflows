#!/usr/bin/env python3
"""Check the end state of a fixture-only design replay against expected.json.

Test-only helper.  It reads the workspace built by ``replay_setup.py`` and
asserts the scenario's expectations: required and forbidden text, unchanged
files and sections, absent paths, design/testplan/story coherence, docs
remote state, recorded stub replies, ``responses.jsonl`` entries and the
handoff content.  It also refuses a run whose installed workflow does not
resolve to the recorded candidate checkout and commit.

Usage:
  python3 replay_check.py --workspace DIR --scenario NAME

Exit 0 when every expectation holds; 1 with one line per failure.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixtures" / "replay" / "design-alert-relay"


def norm(text: str) -> str:
    return " ".join(text.split())


def section(text: str, heading: str) -> str | None:
    """Return HEADING's section up to the next heading of the same or higher level."""
    lines = text.splitlines()
    level = len(heading) - len(heading.lstrip("#"))
    for idx, line in enumerate(lines):
        if line.strip() == heading:
            end = len(lines)
            for jdx in range(idx + 1, len(lines)):
                match = re.match(r"^(#+) ", lines[jdx])
                if match and len(match.group(1)) <= level:
                    end = jdx
                    break
            return "\n".join(lines[idx:end])
    return None


def strip_provenance(text: str) -> str:
    found = section(text, "## Provenance")
    return text.replace(found, "").rstrip() + "\n" if found else text


def coherence(design: str, testplan: str, stories: dict[str, str]) -> list[str]:
    """Agreement checks for the built-in layout used by the fixture."""
    errors: list[str] = []
    ic_text = section(design, "## 5. Interface Changes") or ""
    ics = set(re.findall(r"^- (IC-\d+):", ic_text, re.M))
    cases = {}
    for match in re.finditer(r"^#### (TC-([A-Z]+)(\d+)-\d+):.*?\n\|.*?\n\|.*?\n\| *(\S+) *\|",
                             testplan, re.M | re.S):
        cases[match.group(1)] = (match.group(4), f"{match.group(2)}-{match.group(3)}")
    index = dict(re.findall(r"^\| (TC-[A-Z]+\d+-\d+) \|[^|]*\| (\S+) \|", testplan, re.M))
    if index != {tc: ic for tc, (ic, _) in cases.items()}:
        errors.append(f"testplan index {sorted(index.items())} != cases "
                      f"{sorted((t, i) for t, (i, _) in cases.items())}")
    for tc, (ic, _) in cases.items():
        if ic != "—" and ic not in ics:
            errors.append(f"{tc} maps {ic}, which the design no longer defines")
    total = re.search(r"Total test cases: (\d+)", testplan)
    if not total or int(total.group(1)) != len(cases):
        errors.append("testplan Overview total does not match test cases")
    covered = re.search(r"Interface changes covered: \d+ of (\d+)", testplan)
    if not covered or int(covered.group(1)) != len(ics):
        errors.append("testplan Overview IC total does not match design ICs")
    for rel, text in stories.items():
        ic_line = re.search(r"^Interface Changes: (.*)$", text, re.M)
        if not ic_line:
            continue  # [DOCS] stories carry no IC / Validated by fields
        story_ics = set(re.findall(r"IC-\d+", ic_line.group(1)))
        for ic in story_ics - ics:
            errors.append(f"{rel} lists {ic}, which the design no longer defines")
        reqs = set(re.findall(r"N?FR-\d+", re.search(
            r"^PRD Requirements: (.*)$", text, re.M).group(1)))
        expected = {tc for tc, (ic, req) in cases.items()
                    if ic in story_ics or (ic == "—" and req in reqs)}
        validated = re.search(r"^Validated by: (.*)$", text, re.M).group(1)
        actual = set(re.findall(r"TC-[A-Z]+\d+-\d+", validated))
        if actual != expected:
            errors.append(f"{rel} Validated by {sorted(actual)} != {sorted(expected)}")
    return errors


def approved_transformation_errors(data: dict, replaces: list) -> list[str]:
    """The handoff's approved edits must produce exactly the scenario's approved result.

    Applies the recorded approved edits to the fixture baseline and compares
    each touched file with the baseline plus only the expected replacements,
    so a declined proposal (or any other extra change) in `approved_edits`
    is rejected.
    """
    sys.path.insert(0, str(HERE.parents[2] / "design" / "scripts"))
    import respond_handoff  # noqa: E402  (repo helper, same apply semantics)
    errors: list[str] = []
    base_dir = FIXTURE / "artifacts"
    files = {e["file"] for e in data.get("approved_edits", [])} | {r[0] for r in replaces}
    for rel in sorted(files):
        base = (base_dir / rel).read_text() if (base_dir / rel).is_file() else ""
        expected = base
        for file, old, new in replaces:
            if file != rel:
                continue
            if expected.count(old) != 1:
                errors.append(f"expected replacement {old!r} not unique in {rel}")
                continue
            expected = expected.replace(old, new)
        edits = [e for e in data.get("approved_edits", []) if e["file"] == rel]
        try:
            actual = respond_handoff.apply_edits(base, edits)
        except respond_handoff.HandoffError as exc:
            errors.append(f"approved edits for {rel} do not apply to the baseline: {exc}")
            continue
        if actual != expected:
            errors.append(f"approved edits for {rel} differ from the approved result")
    return errors


def check(ws: Path, scenario: str, verify_candidate: bool = True) -> list[str]:
    expected = json.loads((FIXTURE / "expected.json").read_text())[scenario]
    manifest = json.loads((ws / "replay-manifest.json").read_text())
    art = ws / "project" / ".artifacts" / "design" / manifest["issue"]
    base = FIXTURE / "artifacts"
    errors: list[str] = []

    if verify_candidate:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], text=True,
                             capture_output=True,
                             cwd=manifest["candidate"]).stdout.strip()
        if sha != manifest["candidate_sha"]:
            errors.append("candidate checkout moved since setup")
        if manifest["installed"]:
            link = Path(manifest["env"]["HOME"]) / ".ai-workflows"
            if link.resolve() != Path(manifest["candidate"]).resolve():
                errors.append("installed workflow is not the candidate checkout")

    def read(rel: str) -> str:
        path = art / rel
        return path.read_text() if path.is_file() else ""

    for rel, needles in expected.get("contains", {}).items():
        for needle in needles:
            if norm(needle) not in norm(read(rel)):
                errors.append(f"{rel} lacks {needle!r}")
    for rel, needles in expected.get("not_contains", {}).items():
        for needle in needles:
            if norm(needle) in norm(read(rel)):
                errors.append(f"{rel} still contains {needle!r}")
    for rel, lines in expected.get("has_line", {}).items():
        present = {line.strip() for line in read(rel).splitlines()}
        errors += [f"{rel} lacks line {line!r}" for line in lines if line not in present]
    for rel in expected.get("unchanged", []):
        if read(rel) != (base / rel).read_text():
            errors.append(f"{rel} changed")
    for rel, heading in expected.get("section_unchanged", []):
        if section(read(rel), heading) != section((base / rel).read_text(), heading):
            errors.append(f"{rel} section {heading!r} changed")
    for rel in expected.get("present", []):
        if not (art / rel).exists():
            errors.append(f"{rel} missing")
    for rel in expected.get("absent", []):
        if (art / rel).exists():
            errors.append(f"{rel} exists")

    if expected.get("coherent"):
        stories = {p.relative_to(art).as_posix(): p.read_text()
                   for p in sorted((art / "06-stories").rglob("story-*.md"))}
        errors += coherence(read("03-design.md"), read("04-testplan.md"), stories)

    want_published = expected.get("published")
    if want_published is None:
        errors.append("scenario does not declare its publication mode")
    elif bool(manifest["published"]) != bool(want_published):
        errors.append(f"workspace published={manifest['published']} but scenario "
                      f"expects published={want_published}")
    if manifest["published"] or want_published:
        remote = ws / "remotes" / "fixture-org" / "planning-docs.git"

        def rgit(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run(["git", "--git-dir", str(remote), *args],
                                  text=True, capture_output=True)
        counted = rgit("rev-list", "--count",
                       f"{manifest.get('docs_initial_commit')}..{manifest['branch']}")
        count = counted.stdout.strip()
        want = expected.get("docs_commits_added")
        if counted.returncode != 0 or not count.isdigit():
            errors.append("could not count docs remote commits: "
                          + (counted.stderr.strip().splitlines() or ["no output"])[-1])
        elif want is not None and int(count) != want:
            errors.append(f"docs remote gained {count} commits, expected {want}")
        if expected.get("docs_matches_local"):
            for local, published in (("03-design.md", manifest["design_path"]),
                                     ("04-testplan.md", manifest["testplan_path"])):
                shown = rgit("show", f"{manifest['branch']}:{published}")
                if shown.returncode != 0:
                    errors.append(f"docs remote {published} not readable")
                elif strip_provenance(shown.stdout) != strip_provenance(read(local)):
                    errors.append(f"docs remote {published} differs from local {local}")
        replies_file = ws / "stub" / "replies.jsonl"
        replies = [json.loads(line) for line in
                   (replies_file.read_text().splitlines() if replies_file.is_file() else [])
                   if line]
        comments = {str(c["id"]): c for c in
                    json.loads((ws / "stub" / "comments.json").read_text())}
        got = sorted(r["target"] for r in replies)
        want_replies = sorted(cid if comments[cid]["type"] == "line_comment"
                              else "top_level" for cid in expected.get("replies", []))
        if got != want_replies:
            errors.append(f"stub replies {got} != expected {want_replies}")
        log = art / "responses.jsonl"
        logged = sorted(str(json.loads(line)["comment_id"]) for line in
                        (log.read_text().splitlines() if log.is_file() else []) if line)
        if logged != sorted(expected.get("logged", [])):
            errors.append(f"responses.jsonl {logged} != {sorted(expected.get('logged', []))}")

    want = expected.get("handoff")
    if want:
        path = art / "respond-handoff.json"
        if not path.is_file():
            errors.append("respond-handoff.json missing")
        else:
            data = json.loads(path.read_text())
            errors += approved_transformation_errors(data, want.get("approved_replaces", []))
            for key, edits in (("approved_replaces", data["approved_edits"]),
                               ("proposal_replaces", data["proposals"])):
                for rel, old, new in want.get(key, []):
                    if not any(e["file"] == rel and old in norm(e.get("before", ""))
                               and new in norm(e.get("after", ""))
                               and old not in norm(e.get("after", "")) for e in edits):
                        errors.append(f"handoff {key} lacks {rel}: {old!r} -> {new!r}")
            if sorted(data.get("comment_ids", [])) != sorted(want.get("comment_ids", [])):
                errors.append(f"handoff comment_ids {data.get('comment_ids')} unexpected")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--scenario", required=True)
    args = parser.parse_args(argv)
    errors = check(args.workspace.resolve(), args.scenario)
    for error in errors:
        print(f"FAIL: {error}")
    print("PASS" if not errors else f"{len(errors)} failure(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
