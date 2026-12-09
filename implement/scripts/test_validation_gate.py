#!/usr/bin/env python3
"""Tests for the validation_gate module.

These tests exercise the actual production gate against real git state
in disposable repositories.  They import and call validation_gate
functions directly — no duplicated toy logic.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from io import StringIO
from unittest import mock

import validation_gate

# Derive CLI script path from the production module, not from CWD.
GATE_CLI = os.path.join(validation_gate.SCRIPT_DIR, "validation_gate.py")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_temp_repo():
    """Create a temporary git repo with one commit and .gitignore for .artifacts/."""
    d = tempfile.mkdtemp()
    subprocess.run(["git", "init", d], check=True, capture_output=True)
    subprocess.run(["git", "-C", d, "config", "user.email", "test@test"],
                   check=True, capture_output=True)
    subprocess.run(["git", "-C", d, "config", "user.name", "Test"],
                   check=True, capture_output=True)
    for name, content in [("README.md", "# Test\n"),
                          (".gitignore", ".artifacts\n")]:
        with open(os.path.join(d, name), "w") as f:
            f.write(content)
    subprocess.run(["git", "-C", d, "add", "README.md", ".gitignore"],
                   check=True, capture_output=True)
    subprocess.run(["git", "-C", d, "commit", "-m", "initial"],
                   check=True, capture_output=True)
    return d


def get_head(repo_dir):
    r = subprocess.run(["git", "-C", repo_dir, "rev-parse", "HEAD"],
                       capture_output=True, text=True, check=True)
    return r.stdout.strip()


def write_report(repo_dir, result_text, sha):
    """Write a validation report under .artifacts/ (gitignored, no commit)."""
    d = os.path.join(repo_dir, ".artifacts", "implement", "TEST-001")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "05-validation-report.md")
    with open(path, "w") as f:
        f.write(textwrap.dedent(f"""\
            # Validation Report

            ## Result

            {result_text}

            ## Validated Commit

            {sha}
        """))
    return path


def parse_status_z(output_bytes):
    """Test-only helper: parse NUL-delimited porcelain, return set of paths.

    This is a test mechanism for verifying git state in assertions, not
    a production guard.  The production isolation logic is in review.md
    (prose instructions).  For renames/copies (R/C in either XY column),
    both source and destination paths are included.
    """
    if not output_bytes:
        return set()
    entries = output_bytes.decode("utf-8", errors="replace").split("\0")
    paths = set()
    i = 0
    while i < len(entries):
        entry = entries[i]
        if len(entry) < 3:
            i += 1
            continue
        xy = entry[:2]
        path = entry[3:]
        paths.add(path)
        if xy[0] in ("R", "C") or xy[1] in ("R", "C"):
            # Next NUL field is the destination path
            i += 1
            if i < len(entries) and entries[i]:
                paths.add(entries[i])
        i += 1
    return paths


_FILE_ENV = {**os.environ,
             "GIT_CONFIG_COUNT": "1",
             "GIT_CONFIG_KEY_0": "protocol.file.allow",
             "GIT_CONFIG_VALUE_0": "always"}


# ---------------------------------------------------------------------------
# TestParseReport
# ---------------------------------------------------------------------------

class TestParseReport(unittest.TestCase):
    """Parse logic only — no git needed."""

    def _parse(self, content):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md",
                                         delete=False) as f:
            f.write(textwrap.dedent(content))
            f.flush()
            info = validation_gate.parse_report(f.name)
        os.unlink(f.name)
        return info

    def test_valid_pass_report(self):
        info = self._parse("""\
            ## Result

            PASS — all checks pass.

            ## Validated Commit

            abcdef1234567890abcdef1234567890abcdef12
        """)
        self.assertIsNone(info["parse_error"])
        self.assertTrue(info["result_value"].startswith("PASS"))
        self.assertEqual(info["validated_commit"],
                         "abcdef1234567890abcdef1234567890abcdef12")

    def test_missing_file(self):
        info = validation_gate.parse_report("/nonexistent/path.md")
        self.assertFalse(info["exists"])

    def test_fail_result(self):
        info = self._parse("""\
            ## Result

            FAIL — lint errors.

            ## Validated Commit

            abcdef1234567890abcdef1234567890abcdef12
        """)
        self.assertFalse(info["result_value"].startswith("PASS"))

    def test_no_result_section(self):
        info = self._parse("## Validated Commit\n\nabcdef1234567890abcdef1234567890abcdef12\n")
        self.assertIn("no '## Result'", info["parse_error"])

    def test_no_validated_commit_section(self):
        info = self._parse("## Result\n\nPASS\n")
        self.assertIn("no '## Validated Commit'", info["parse_error"])

    def test_duplicate_result_sections(self):
        info = self._parse("""\
            ## Result

            PASS

            ## Result

            FAIL

            ## Validated Commit

            abcdef1234567890abcdef1234567890abcdef12
        """)
        self.assertIn("multiple '## Result'", info["parse_error"])

    def test_duplicate_validated_commit_sections(self):
        info = self._parse("""\
            ## Result

            PASS

            ## Validated Commit

            abcdef1234567890abcdef1234567890abcdef12

            ## Validated Commit

            1234567890abcdef1234567890abcdef12345678
        """)
        self.assertIn("multiple '## Validated Commit'", info["parse_error"])

    def test_short_sha_rejected(self):
        info = self._parse("## Result\n\nPASS\n\n## Validated Commit\n\nabcdef1\n")
        self.assertIsNone(info["validated_commit"])

    def test_empty_validated_commit(self):
        info = self._parse("## Result\n\nPASS\n\n## Validated Commit\n\n")
        self.assertIn("empty", info["parse_error"])

    def test_pass_with_explanation(self):
        info = self._parse("""\
            ## Result

            PASS — all checks pass, coverage comprehensive.

            ## Validated Commit

            abcdef1234567890abcdef1234567890abcdef12
        """)
        self.assertIsNone(info["parse_error"])

    def test_passing_rejected(self):
        info = self._parse("""\
            ## Result

            PASSING

            ## Validated Commit

            abcdef1234567890abcdef1234567890abcdef12
        """)
        self.assertEqual(info["result_value"], "PASSING")

    def test_passport_rejected(self):
        info = self._parse("""\
            ## Result

            PASSPORT

            ## Validated Commit

            abcdef1234567890abcdef1234567890abcdef12
        """)
        self.assertEqual(info["result_value"], "PASSPORT")

    def test_multiple_sha_lines_rejected(self):
        info = self._parse("""\
            ## Result

            PASS

            ## Validated Commit

            abcdef1234567890abcdef1234567890abcdef12
            1234567890abcdef1234567890abcdef12345678
        """)
        self.assertIsNone(info["validated_commit"])
        self.assertIn("exactly one", info["parse_error"])

    def test_sha_with_extra_prose_rejected(self):
        info = self._parse("""\
            ## Result

            PASS

            ## Validated Commit

            abcdef1234567890abcdef1234567890abcdef12
            This was validated on Tuesday.
        """)
        self.assertIsNone(info["validated_commit"])
        self.assertIn("exactly one", info["parse_error"])

    def test_template_placeholder_rejected(self):
        info = self._parse("""\
            ## Result

            PASS

            ## Validated Commit

            {full commit SHA from git rev-parse HEAD}
        """)
        self.assertIsNone(info["validated_commit"])
        self.assertIn("does not contain a valid", info["parse_error"])

    def test_json_like_rejected(self):
        info = self._parse("""\
            ## Result

            PASS

            ## Validated Commit

            {"sha": "abcdef1234567890abcdef1234567890abcdef12"}
        """)
        self.assertIsNone(info["validated_commit"])
        self.assertIsNotNone(info["parse_error"])

    def test_non_utf8_fails_closed(self):
        with tempfile.NamedTemporaryFile(suffix=".md", delete=False) as f:
            f.write(b"\x80\x81## Result\n\nPASS\n\n## Validated Commit\n\n")
            f.write(b"abcdef1234567890abcdef1234567890abcdef12\n")
            f.flush()
            info = validation_gate.parse_report(f.name)
        os.unlink(f.name)
        self.assertIn("not valid UTF-8", info["parse_error"])

    def test_template_placeholder_replaced_accepted(self):
        """Template with placeholder replaced by actual SHA is accepted."""
        template = "{validated-commit-sha}"
        actual_sha = "abcdef1234567890abcdef1234567890abcdef12"
        rendered = template.replace("{validated-commit-sha}", actual_sha)
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".md", delete=False,
        ) as f:
            f.write(f"## Result\n\nPASS\n\n## Validated Commit\n\n{rendered}\n")
            f.flush()
            info = validation_gate.parse_report(f.name)
        os.unlink(f.name)
        self.assertIsNone(info["parse_error"])
        self.assertEqual(info["validated_commit"], actual_sha)


# ---------------------------------------------------------------------------
# TestParseLsRemote
# ---------------------------------------------------------------------------

class TestParseLsRemote(unittest.TestCase):
    """Test _parse_ls_remote_exact independently."""

    def test_exact_match(self):
        output = b"abcdef1234567890abcdef1234567890abcdef12\trefs/heads/main\n"
        sha, err = validation_gate._parse_ls_remote_exact(
            output, "refs/heads/main")
        self.assertEqual(sha, "abcdef1234567890abcdef1234567890abcdef12")
        self.assertIsNone(err)

    def test_suffix_ambiguity(self):
        """When ls-remote returns multiple lines, only exact ref matches."""
        output = (
            b"aaaa1234567890abcdef1234567890abcdef1234\trefs/heads/feature\n"
            b"bbbb1234567890abcdef1234567890abcdef1234\trefs/heads/my-feature\n"
        )
        sha, err = validation_gate._parse_ls_remote_exact(
            output, "refs/heads/feature")
        self.assertEqual(sha, "aaaa1234567890abcdef1234567890abcdef1234")

        sha2, err2 = validation_gate._parse_ls_remote_exact(
            output, "refs/heads/my-feature")
        self.assertEqual(sha2, "bbbb1234567890abcdef1234567890abcdef1234")

    def test_no_exact_match(self):
        output = b"abcdef1234567890abcdef1234567890abcdef12\trefs/heads/other\n"
        sha, err = validation_gate._parse_ls_remote_exact(
            output, "refs/heads/main")
        self.assertIsNone(sha)
        self.assertIn("no exact match", err)

    def test_malformed_line(self):
        output = b"not-a-sha refs/heads/main\n"  # space not tab
        sha, err = validation_gate._parse_ls_remote_exact(
            output, "refs/heads/main")
        self.assertIsNone(sha)

    def test_empty_output(self):
        sha, err = validation_gate._parse_ls_remote_exact(
            b"", "refs/heads/main")
        self.assertIsNone(sha)
        self.assertIn("empty", err)

    def test_duplicate_identical_exact_refs(self):
        """Two records with same ref and same SHA are ambiguous."""
        sha_val = "abcdef1234567890abcdef1234567890abcdef12"
        output = (f"{sha_val}\trefs/heads/main\n"
                  f"{sha_val}\trefs/heads/main\n").encode()
        sha, err = validation_gate._parse_ls_remote_exact(
            output, "refs/heads/main")
        self.assertIsNone(sha)
        self.assertIn("ambiguous", err)

    def test_duplicate_conflicting_exact_refs(self):
        """Two records with same ref but different SHAs are rejected."""
        output = (
            b"aaaa1234567890abcdef1234567890abcdef1234\trefs/heads/main\n"
            b"bbbb1234567890abcdef1234567890abcdef1234\trefs/heads/main\n"
        )
        sha, err = validation_gate._parse_ls_remote_exact(
            output, "refs/heads/main")
        self.assertIsNone(sha)
        self.assertIn("ambiguous", err)

    def test_malformed_sha_on_exact_ref(self):
        """Exact ref match with invalid SHA is rejected."""
        output = b"not-a-hex-sha-at-all-nope-nope-nopex\trefs/heads/main\n"
        sha, err = validation_gate._parse_ls_remote_exact(
            output, "refs/heads/main")
        self.assertIsNone(sha)
        self.assertIn("malformed", err)

    def test_nested_ref_selects_exact(self):
        """Nested ref that sorts before the target doesn't confuse parser.

        refs/heads/a/refs/heads/feature-x could match an ls-remote
        pattern for refs/heads/feature-x by suffix. The parser must
        select only the exact ref match.
        """
        output = (
            b"aaaa1234567890abcdef1234567890abcdef1234\t"
            b"refs/heads/a/refs/heads/feature-x\n"
            b"bbbb1234567890abcdef1234567890abcdef1234\t"
            b"refs/heads/feature-x\n"
        )
        sha, err = validation_gate._parse_ls_remote_exact(
            output, "refs/heads/feature-x")
        self.assertEqual(sha, "bbbb1234567890abcdef1234567890abcdef1234")
        self.assertIsNone(err)

    def test_malformed_exact_plus_valid_nonmatching(self):
        """Malformed exact record fails even when valid non-matching exists."""
        output = (
            b"XXXX1234567890abcdef1234567890abcdef1234\trefs/heads/main\n"
            b"abcdef1234567890abcdef1234567890abcdef12\trefs/heads/other\n"
        )
        sha, err = validation_gate._parse_ls_remote_exact(
            output, "refs/heads/main")
        self.assertIsNone(sha)
        self.assertIn("malformed", err)


# ---------------------------------------------------------------------------
# TestStructuredReport — current validate.md template format
# ---------------------------------------------------------------------------

class TestStructuredReport(unittest.TestCase):
    """Gate must accept the structured report format from current validate.md.

    The template produces a ## Result with summary lines followed by an
    explicit Overall: PASS/FAIL verdict, then a ## Validated Commit."""

    def _parse(self, content):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md",
                                         delete=False) as f:
            f.write(textwrap.dedent(content))
            f.flush()
            info = validation_gate.parse_report(f.name)
        os.unlink(f.name)
        return info

    def test_structured_overall_pass(self):
        """Structured report with Overall: PASS is accepted."""
        info = self._parse("""\
            ## Result

            Automated test coverage: PASS — all TCs have passing tests.

            External validation: COMPLETE — all entries verified.

            Overall: PASS

            ## Validated Commit

            abcdef1234567890abcdef1234567890abcdef12
        """)
        self.assertIsNone(info["parse_error"])
        self.assertEqual(info["result_value"], "Overall: PASS")
        self.assertEqual(info["validated_commit"],
                         "abcdef1234567890abcdef1234567890abcdef12")

    def test_structured_overall_fail(self):
        """Structured report with Overall: FAIL is recognized as failure."""
        info = self._parse("""\
            ## Result

            Automated test coverage: FAIL — lint errors.

            Overall: FAIL

            ## Validated Commit

            abcdef1234567890abcdef1234567890abcdef12
        """)
        self.assertEqual(info["result_value"], "Overall: FAIL")

    def test_qualified_pass_rejected(self):
        """PASS (automated) is not full readiness."""
        info = self._parse("""\
            ## Result

            Overall: PASS (automated) — awaiting external validation

            ## Validated Commit

            abcdef1234567890abcdef1234567890abcdef12
        """)
        self.assertEqual(info["result_value"],
                         "Overall: PASS (automated) — awaiting external validation")

    def test_duplicate_overall_lines_rejected(self):
        """Multiple Overall: verdict lines in a Result section are rejected."""
        info = self._parse("""\
            ## Result

            Overall: PASS (automated)

            Overall: PASS

            ## Validated Commit

            abcdef1234567890abcdef1234567890abcdef12
        """)
        self.assertIn("'Overall:' verdict lines", info["parse_error"])

    def test_qualified_overall_pass_fails_gate(self):
        """Overall: PASS with trailing explanation fails the structured check."""
        td = tempfile.mkdtemp()
        try:
            subprocess.run(["git", "init", td], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.email",
                          "t@t.local"], check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.name",
                          "T"], check=True, capture_output=True)
            with open(os.path.join(td, "f.txt"), "w") as fh:
                fh.write("x")
            with open(os.path.join(td, ".gitignore"), "w") as fh:
                fh.write(".artifacts/\n")
            subprocess.run(["git", "-C", td, "add", "."], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "commit", "-m", "init"],
                          check=True, capture_output=True)
            head = subprocess.run(["git", "-C", td, "rev-parse", "HEAD"],
                                 check=True, capture_output=True,
                                 text=True).stdout.strip()
            art = os.path.join(td, ".artifacts")
            os.makedirs(art)
            report = os.path.join(art, "report.md")
            with open(report, "w") as fh:
                fh.write(
                    "## Result\n\n"
                    "Overall: PASS — all checks pass\n\n"
                    "## Validated Commit\n\n"
                    f"{head}\n"
                )
            result = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(result.returncode, 1,
                            "qualified Overall must fail gate")
            data = json.loads(result.stdout)
            self.assertEqual(data["gate"], "fail")
        finally:
            shutil.rmtree(td)

    def test_legacy_report_fails_verify_identity(self):
        """Report without Validated Identity section fails --verify-identity."""
        td = tempfile.mkdtemp()
        try:
            subprocess.run(["git", "init", td], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.email",
                          "t@t.local"], check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.name",
                          "T"], check=True, capture_output=True)
            with open(os.path.join(td, "f.txt"), "w") as fh:
                fh.write("x")
            with open(os.path.join(td, ".gitignore"), "w") as fh:
                fh.write(".artifacts/\n")
            subprocess.run(["git", "-C", td, "add", "."], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "commit", "-m", "init"],
                          check=True, capture_output=True)
            head = subprocess.run(["git", "-C", td, "rev-parse", "HEAD"],
                                 check=True, capture_output=True,
                                 text=True).stdout.strip()
            art = os.path.join(td, ".artifacts")
            os.makedirs(art)
            report = os.path.join(art, "report.md")
            with open(report, "w") as fh:
                fh.write(
                    "## Result\n\nOverall: PASS\n\n"
                    "## Validated Commit\n\n"
                    f"{head}\n"
                )
            # Without --verify-identity: passes
            r0 = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r0.returncode, 0)
            # With --verify-identity: fails (no identity section)
            r1 = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report,
                 "--verify-identity"],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r1.returncode, 1,
                            "legacy report must fail identity check")
            data = json.loads(r1.stdout)
            self.assertEqual(data["gate"], "fail")
            self.assertIn("identity", data["reason"])
        finally:
            shutil.rmtree(td)

    def test_plain_pass_still_accepted(self):
        """Simple PASS report (upstream baseline format) still works."""
        info = self._parse("""\
            ## Result

            PASS — all checks pass.

            ## Validated Commit

            abcdef1234567890abcdef1234567890abcdef12
        """)
        self.assertTrue(info["result_value"].startswith("PASS"))

    def test_structured_pass_through_gate(self):
        """Full gate accepts structured Overall: PASS with matching HEAD."""
        td = tempfile.mkdtemp()
        try:
            # Create a git repo for the gate to check HEAD
            subprocess.run(["git", "init", td], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.email",
                          "t@t.local"], check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.name",
                          "T"], check=True, capture_output=True)
            # Create a file and commit
            with open(os.path.join(td, "f.txt"), "w") as fh:
                fh.write("x")
            subprocess.run(["git", "-C", td, "add", "."], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "commit", "-m", "init"],
                          check=True, capture_output=True)
            head = subprocess.run(["git", "-C", td, "rev-parse", "HEAD"],
                                 check=True, capture_output=True,
                                 text=True).stdout.strip()
            # Write structured report — place under .artifacts/ to keep
            # the worktree clean (gate checks for untracked files).
            art = os.path.join(td, ".artifacts")
            os.makedirs(art)
            # Ensure .artifacts is gitignored so the report is clean
            with open(os.path.join(td, ".gitignore"), "w") as fh:
                fh.write(".artifacts/\n")
            subprocess.run(["git", "-C", td, "add", ".gitignore"],
                          check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "commit", "-m", "ignore"],
                          check=True, capture_output=True)
            head = subprocess.run(["git", "-C", td, "rev-parse", "HEAD"],
                                 check=True, capture_output=True,
                                 text=True).stdout.strip()
            report = os.path.join(art, "report.md")
            with open(report, "w") as fh:
                fh.write(
                    "## Result\n\n"
                    "Automated test coverage: PASS\n\n"
                    "External validation: COMPLETE\n\n"
                    "Overall: PASS\n\n"
                    "## Validated Commit\n\n"
                    f"{head}\n"
                )
            # Run gate from the repo directory
            result = subprocess.run(
                [sys.executable, validation_gate.SCRIPT_DIR + "/validation_gate.py",
                 "--report", report],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(result.returncode, 0,
                            f"gate must pass: {result.stdout}")
            data = json.loads(result.stdout)
            self.assertEqual(data["gate"], "pass")
        finally:
            import shutil
            shutil.rmtree(td)

    def test_qualified_pass_fails_gate(self):
        """Gate rejects qualified PASS (automated) as not full readiness."""
        td = tempfile.mkdtemp()
        try:
            subprocess.run(["git", "init", td], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.email",
                          "t@t.local"], check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.name",
                          "T"], check=True, capture_output=True)
            with open(os.path.join(td, "f.txt"), "w") as fh:
                fh.write("x")
            subprocess.run(["git", "-C", td, "add", "."], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "commit", "-m", "init"],
                          check=True, capture_output=True)
            art = os.path.join(td, ".artifacts")
            os.makedirs(art)
            with open(os.path.join(td, ".gitignore"), "w") as fh:
                fh.write(".artifacts/\n")
            subprocess.run(["git", "-C", td, "add", ".gitignore"],
                          check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "commit", "-m", "ignore"],
                          check=True, capture_output=True)
            head = subprocess.run(["git", "-C", td, "rev-parse", "HEAD"],
                                 check=True, capture_output=True,
                                 text=True).stdout.strip()
            report = os.path.join(art, "report.md")
            with open(report, "w") as fh:
                fh.write(
                    "## Result\n\n"
                    "Overall: PASS (automated) — awaiting external validation\n\n"
                    "## Validated Commit\n\n"
                    f"{head}\n"
                )
            result = subprocess.run(
                [sys.executable, validation_gate.SCRIPT_DIR + "/validation_gate.py",
                 "--report", report],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(result.returncode, 1,
                            "qualified PASS must fail gate")
            data = json.loads(result.stdout)
            self.assertEqual(data["gate"], "fail")
        finally:
            import shutil
            shutil.rmtree(td)

    def test_changed_story_input_detected_by_identity(self):
        """Stable HEAD with changed story input: --verify-identity detects
        stale context, both ordinary and pre-PR modes refuse."""
        td = tempfile.mkdtemp()
        try:
            subprocess.run(["git", "init", td], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.email",
                          "t@t.local"], check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.name",
                          "T"], check=True, capture_output=True)
            with open(os.path.join(td, "code.py"), "w") as fh:
                fh.write("pass\n")
            with open(os.path.join(td, ".gitignore"), "w") as fh:
                fh.write(".artifacts/\n")
            subprocess.run(["git", "-C", td, "add", "."], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "commit", "-m", "init"],
                          check=True, capture_output=True)
            head = subprocess.run(["git", "-C", td, "rev-parse", "HEAD"],
                                 check=True, capture_output=True,
                                 text=True).stdout.strip()
            # Set up artifact directory with context and plan
            art = os.path.join(td, ".artifacts", "implement", "TEST-001")
            os.makedirs(art, exist_ok=True)
            ctx = os.path.join(art, "01-context.md")
            plan = os.path.join(art, "02-plan.md")
            with open(ctx, "w") as fh:
                fh.write("# Context\nOriginal story input\n")
            with open(plan, "w") as fh:
                fh.write("# Plan\nOriginal plan\n")
            # Compute SHA-256 of current inputs
            import hashlib
            ctx_sha = hashlib.sha256(open(ctx, "rb").read()).hexdigest()
            plan_sha = hashlib.sha256(open(plan, "rb").read()).hexdigest()
            # Write report with identity binding
            report = os.path.join(art, "05-validation-report.md")
            with open(report, "w") as fh:
                fh.write(
                    "## Validated Identity\n\n"
                    f"- **Branch HEAD:** {head}\n"
                    f"- **Context SHA-256:** {ctx_sha}\n"
                    f"- **Plan SHA-256:** {plan_sha}\n"
                    "- **Testplan SHA-256:** absent\n\n"
                    "## Result\n\nOverall: PASS\n\n"
                    "## Validated Commit\n\n"
                    f"{head}\n"
                )
            # Gate passes WITHOUT --verify-identity (HEAD matches)
            r0 = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r0.returncode, 0,
                            f"gate without identity must pass: {r0.stdout}")
            # Gate passes WITH --verify-identity (inputs match)
            r1 = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report,
                 "--verify-identity"],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r1.returncode, 0,
                            f"gate with identity must pass: {r1.stdout}")
            # Pre-PR gate with identity PASSES (before mutation)
            bare = tempfile.mkdtemp()
            subprocess.run(["git", "clone", "--bare", td, bare],
                          check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "remote", "add",
                           "test-remote", bare],
                          check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "checkout", "-b", "feat"],
                          check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "push", "test-remote", "feat"],
                          check=True, capture_output=True)
            r1b = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report,
                 "--expected-sha", head,
                 "--remote", "test-remote", "--branch", "feat",
                 "--verify-identity"],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r1b.returncode, 0,
                            f"pre-PR gate must pass before mutation: "
                            f"{r1b.stdout}")
            # --- Mutate ignored story input (Jira update scenario) ---
            with open(ctx, "w") as fh:
                fh.write("# Context\nUpdated story — ACs changed\n")
            # HEAD unchanged (context is gitignored)
            head2 = subprocess.run(["git", "-C", td, "rev-parse", "HEAD"],
                                  check=True, capture_output=True,
                                  text=True).stdout.strip()
            self.assertEqual(head, head2, "HEAD must not change")
            # Gate WITHOUT identity: still passes (HEAD matches)
            r2 = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r2.returncode, 0,
                            "gate without identity must still pass")
            # Gate WITH identity: now FAILS (context changed)
            r3 = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report,
                 "--verify-identity"],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r3.returncode, 1,
                            "gate with identity must fail on stale context")
            data3 = json.loads(r3.stdout)
            self.assertEqual(data3["gate"], "fail")
            self.assertIn("01-context.md", data3["reason"])
            self.assertIn("changed", data3["reason"])
            # Pre-PR gate with identity also FAILS (bare/remote/branch
            # already set up before mutation)
            r4 = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report,
                 "--expected-sha", head,
                 "--remote", "test-remote", "--branch", "feat",
                 "--verify-identity"],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r4.returncode, 1,
                            "pre-PR gate with identity must fail")
            data4 = json.loads(r4.stdout)
            self.assertEqual(data4["gate"], "fail")
            self.assertIn("01-context.md", data4["reason"])
            subprocess.run(["rm", "-rf", bare], check=False)
        finally:
            shutil.rmtree(td)

    def test_absent_optional_input_accepted(self):
        """Testplan recorded as absent and genuinely missing: identity passes."""
        td = tempfile.mkdtemp()
        try:
            subprocess.run(["git", "init", td], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.email",
                          "t@t.local"], check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.name",
                          "T"], check=True, capture_output=True)
            with open(os.path.join(td, "f.txt"), "w") as fh:
                fh.write("x\n")
            with open(os.path.join(td, ".gitignore"), "w") as fh:
                fh.write(".artifacts/\n")
            subprocess.run(["git", "-C", td, "add", "."], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "commit", "-m", "init"],
                          check=True, capture_output=True)
            head = subprocess.run(["git", "-C", td, "rev-parse", "HEAD"],
                                 check=True, capture_output=True,
                                 text=True).stdout.strip()
            art = os.path.join(td, ".artifacts", "implement", "TEST-001")
            os.makedirs(art, exist_ok=True)
            ctx = os.path.join(art, "01-context.md")
            plan = os.path.join(art, "02-plan.md")
            with open(ctx, "w") as fh:
                fh.write("# Context\n")
            with open(plan, "w") as fh:
                fh.write("# Plan\n")
            import hashlib
            ctx_sha = hashlib.sha256(open(ctx, "rb").read()).hexdigest()
            plan_sha = hashlib.sha256(open(plan, "rb").read()).hexdigest()
            # testplan.md does NOT exist — absent is genuine
            report = os.path.join(art, "05-validation-report.md")
            with open(report, "w") as fh:
                fh.write(
                    "## Validated Identity\n\n"
                    f"- **Branch HEAD:** {head}\n"
                    f"- **Context SHA-256:** {ctx_sha}\n"
                    f"- **Plan SHA-256:** {plan_sha}\n"
                    "- **Testplan SHA-256:** absent\n\n"
                    "## Result\n\nOverall: PASS\n\n"
                    "## Validated Commit\n\n"
                    f"{head}\n"
                )
            r = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report,
                 "--verify-identity"],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r.returncode, 0,
                            f"absent optional input must pass: {r.stdout}")
            data = json.loads(r.stdout)
            self.assertEqual(data["gate"], "pass")
        finally:
            shutil.rmtree(td)

    def test_absent_input_now_present_fails_identity(self):
        """Testplan recorded as absent but now exists: identity fails."""
        td = tempfile.mkdtemp()
        try:
            subprocess.run(["git", "init", td], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.email",
                          "t@t.local"], check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.name",
                          "T"], check=True, capture_output=True)
            with open(os.path.join(td, "f.txt"), "w") as fh:
                fh.write("x\n")
            with open(os.path.join(td, ".gitignore"), "w") as fh:
                fh.write(".artifacts/\n")
            subprocess.run(["git", "-C", td, "add", "."], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "commit", "-m", "init"],
                          check=True, capture_output=True)
            head = subprocess.run(["git", "-C", td, "rev-parse", "HEAD"],
                                 check=True, capture_output=True,
                                 text=True).stdout.strip()
            art = os.path.join(td, ".artifacts", "implement", "TEST-001")
            os.makedirs(art, exist_ok=True)
            ctx = os.path.join(art, "01-context.md")
            plan = os.path.join(art, "02-plan.md")
            with open(ctx, "w") as fh:
                fh.write("# Context\n")
            with open(plan, "w") as fh:
                fh.write("# Plan\n")
            import hashlib
            ctx_sha = hashlib.sha256(open(ctx, "rb").read()).hexdigest()
            plan_sha = hashlib.sha256(open(plan, "rb").read()).hexdigest()
            report = os.path.join(art, "05-validation-report.md")
            with open(report, "w") as fh:
                fh.write(
                    "## Validated Identity\n\n"
                    f"- **Branch HEAD:** {head}\n"
                    f"- **Context SHA-256:** {ctx_sha}\n"
                    f"- **Plan SHA-256:** {plan_sha}\n"
                    "- **Testplan SHA-256:** absent\n\n"
                    "## Result\n\nOverall: PASS\n\n"
                    "## Validated Commit\n\n"
                    f"{head}\n"
                )
            # Create testplan AFTER the report (gate addition scenario)
            tp = os.path.join(art, "testplan.md")
            with open(tp, "w") as fh:
                fh.write("# Test Plan\nNew gates added\n")
            r = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report,
                 "--verify-identity"],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r.returncode, 1,
                            "absent-now-present must fail gate")
            data = json.loads(r.stdout)
            self.assertEqual(data["gate"], "fail")
            self.assertIn("testplan.md", data["reason"])
        finally:
            shutil.rmtree(td)

    def test_strict_rejects_simple_pass_with_identity(self):
        """In strict mode (--verify-identity), a simple 'PASS' result
        without 'Overall:' prefix is rejected even when identity is
        present."""
        td = tempfile.mkdtemp()
        try:
            subprocess.run(["git", "init", td], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.email",
                          "t@t.local"], check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.name",
                          "T"], check=True, capture_output=True)
            with open(os.path.join(td, "f.txt"), "w") as fh:
                fh.write("x\n")
            with open(os.path.join(td, ".gitignore"), "w") as fh:
                fh.write(".artifacts/\n")
            subprocess.run(["git", "-C", td, "add", "."], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "commit", "-m", "init"],
                          check=True, capture_output=True)
            head = subprocess.run(["git", "-C", td, "rev-parse", "HEAD"],
                                 check=True, capture_output=True,
                                 text=True).stdout.strip()
            art = os.path.join(td, ".artifacts", "implement", "TEST-001")
            os.makedirs(art, exist_ok=True)
            ctx = os.path.join(art, "01-context.md")
            plan = os.path.join(art, "02-plan.md")
            with open(ctx, "w") as fh:
                fh.write("# Context\n")
            with open(plan, "w") as fh:
                fh.write("# Plan\n")
            import hashlib
            ctx_sha = hashlib.sha256(open(ctx, "rb").read()).hexdigest()
            plan_sha = hashlib.sha256(open(plan, "rb").read()).hexdigest()
            report = os.path.join(art, "05-validation-report.md")
            with open(report, "w") as fh:
                fh.write(
                    "## Validated Identity\n\n"
                    f"- **Branch HEAD:** {head}\n"
                    f"- **Context SHA-256:** {ctx_sha}\n"
                    f"- **Plan SHA-256:** {plan_sha}\n"
                    "- **Testplan SHA-256:** absent\n\n"
                    "## Result\n\nPASS — all checks pass.\n\n"
                    "## Validated Commit\n\n"
                    f"{head}\n"
                )
            # Without --verify-identity: simple PASS accepted
            r0 = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r0.returncode, 0,
                            "simple PASS must pass without strict mode")
            # WITH --verify-identity: simple PASS rejected
            r1 = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report,
                 "--verify-identity"],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r1.returncode, 1,
                            "simple PASS must fail in strict mode")
            data = json.loads(r1.stdout)
            self.assertEqual(data["gate"], "fail")
            self.assertIn("not PASS", data["reason"])
        finally:
            shutil.rmtree(td)

    def test_strict_branch_head_mismatch_fails(self):
        """Identity Branch HEAD that doesn't match current HEAD fails."""
        td = tempfile.mkdtemp()
        try:
            subprocess.run(["git", "init", td], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.email",
                          "t@t.local"], check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.name",
                          "T"], check=True, capture_output=True)
            with open(os.path.join(td, "f.txt"), "w") as fh:
                fh.write("x\n")
            with open(os.path.join(td, ".gitignore"), "w") as fh:
                fh.write(".artifacts/\n")
            subprocess.run(["git", "-C", td, "add", "."], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "commit", "-m", "init"],
                          check=True, capture_output=True)
            head = subprocess.run(["git", "-C", td, "rev-parse", "HEAD"],
                                 check=True, capture_output=True,
                                 text=True).stdout.strip()
            art = os.path.join(td, ".artifacts", "implement", "TEST-001")
            os.makedirs(art, exist_ok=True)
            ctx = os.path.join(art, "01-context.md")
            plan = os.path.join(art, "02-plan.md")
            with open(ctx, "w") as fh:
                fh.write("# Context\n")
            with open(plan, "w") as fh:
                fh.write("# Plan\n")
            import hashlib
            ctx_sha = hashlib.sha256(open(ctx, "rb").read()).hexdigest()
            plan_sha = hashlib.sha256(open(plan, "rb").read()).hexdigest()
            # Use a fake old SHA for Branch HEAD
            fake_head = "a" * 40
            report = os.path.join(art, "05-validation-report.md")
            with open(report, "w") as fh:
                fh.write(
                    "## Validated Identity\n\n"
                    f"- **Branch HEAD:** {fake_head}\n"
                    f"- **Context SHA-256:** {ctx_sha}\n"
                    f"- **Plan SHA-256:** {plan_sha}\n"
                    "- **Testplan SHA-256:** absent\n\n"
                    "## Result\n\nOverall: PASS\n\n"
                    "## Validated Commit\n\n"
                    f"{head}\n"
                )
            r = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report,
                 "--verify-identity"],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r.returncode, 1,
                            "mismatched Branch HEAD must fail gate")
            data = json.loads(r.stdout)
            self.assertEqual(data["gate"], "fail")
            self.assertIn("Branch HEAD", data["reason"])
        finally:
            shutil.rmtree(td)

    def test_strict_trailing_paragraph_after_verdict_rejected(self):
        """Overall: PASS followed by prose inside ## Result must fail
        in strict mode.  Positive control: same report without the
        trailing paragraph passes both ordinary and pre-PR gates."""
        td = tempfile.mkdtemp()
        try:
            subprocess.run(["git", "init", td], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.email",
                          "t@t.local"], check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "config", "user.name",
                          "T"], check=True, capture_output=True)
            with open(os.path.join(td, "f.txt"), "w") as fh:
                fh.write("x\n")
            with open(os.path.join(td, ".gitignore"), "w") as fh:
                fh.write(".artifacts/\n")
            subprocess.run(["git", "-C", td, "add", "."], check=True,
                          capture_output=True)
            subprocess.run(["git", "-C", td, "commit", "-m", "init"],
                          check=True, capture_output=True)
            head = subprocess.run(["git", "-C", td, "rev-parse", "HEAD"],
                                 check=True, capture_output=True,
                                 text=True).stdout.strip()
            art = os.path.join(td, ".artifacts", "implement", "TEST-001")
            os.makedirs(art, exist_ok=True)
            ctx = os.path.join(art, "01-context.md")
            plan = os.path.join(art, "02-plan.md")
            with open(ctx, "w") as fh:
                fh.write("# Context\n")
            with open(plan, "w") as fh:
                fh.write("# Plan\n")
            import hashlib
            ctx_sha = hashlib.sha256(open(ctx, "rb").read()).hexdigest()
            plan_sha = hashlib.sha256(open(plan, "rb").read()).hexdigest()

            def _identity_header():
                return (
                    "## Validated Identity\n\n"
                    f"- **Branch HEAD:** {head}\n"
                    f"- **Context SHA-256:** {ctx_sha}\n"
                    f"- **Plan SHA-256:** {plan_sha}\n"
                    "- **Testplan SHA-256:** absent\n\n"
                )

            report = os.path.join(art, "05-validation-report.md")

            # --- Positive control: terminal Overall: PASS ---
            with open(report, "w") as fh:
                fh.write(
                    _identity_header()
                    + "## Result\n\n"
                      "Automated test coverage: PASS\n\n"
                      "Overall: PASS\n\n"
                      "## Validated Commit\n\n"
                    + f"{head}\n"
                )
            r_pos = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report,
                 "--verify-identity"],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r_pos.returncode, 0,
                            f"positive control must pass: {r_pos.stdout}")

            # Pre-PR positive control via disposable bare remote
            bare = tempfile.mkdtemp()
            subprocess.run(["git", "clone", "--bare", td, bare],
                          check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "remote", "add",
                           "test-remote", bare],
                          check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "checkout", "-b", "feat"],
                          check=True, capture_output=True)
            subprocess.run(["git", "-C", td, "push", "test-remote",
                           "feat"], check=True, capture_output=True)
            r_pos_pr = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report,
                 "--expected-sha", head,
                 "--remote", "test-remote", "--branch", "feat",
                 "--verify-identity"],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r_pos_pr.returncode, 0,
                            f"pre-PR positive control must pass: "
                            f"{r_pos_pr.stdout}")

            # --- Negative: trailing paragraph after Overall: PASS ---
            with open(report, "w") as fh:
                fh.write(
                    _identity_header()
                    + "## Result\n\n"
                      "Automated test coverage: PASS\n\n"
                      "Overall: PASS\n\n"
                      "All acceptance criteria verified.\n\n"
                      "## Validated Commit\n\n"
                    + f"{head}\n"
                )
            r_neg = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report,
                 "--verify-identity"],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r_neg.returncode, 1,
                            "trailing paragraph must fail strict gate")
            data_neg = json.loads(r_neg.stdout)
            self.assertEqual(data_neg["gate"], "fail")
            self.assertIn("not PASS", data_neg["reason"])

            # Pre-PR also rejects
            r_neg_pr = subprocess.run(
                [sys.executable, GATE_CLI, "--report", report,
                 "--expected-sha", head,
                 "--remote", "test-remote", "--branch", "feat",
                 "--verify-identity"],
                capture_output=True, text=True, cwd=td)
            self.assertEqual(r_neg_pr.returncode, 1,
                            "pre-PR must also reject trailing paragraph")
            data_neg_pr = json.loads(r_neg_pr.stdout)
            self.assertEqual(data_neg_pr["gate"], "fail")

            subprocess.run(["rm", "-rf", bare], check=False)
        finally:
            shutil.rmtree(td)


# ---------------------------------------------------------------------------
# TestRunGate
# ---------------------------------------------------------------------------

class TestRunGate(unittest.TestCase):

    def setUp(self):
        self.repo = make_temp_repo()
        self.orig_dir = os.getcwd()
        os.chdir(self.repo)

    def tearDown(self):
        os.chdir(self.orig_dir)
        subprocess.run(["rm", "-rf", self.repo], check=False)

    def test_valid_current_sha(self):
        head = get_head(self.repo)
        r = validation_gate.run_gate(write_report(self.repo, "PASS", head))
        self.assertEqual(r["gate"], "pass")

    def test_old_sha_fails(self):
        old = get_head(self.repo)
        with open(os.path.join(self.repo, "new.txt"), "w") as f:
            f.write("x\n")
        subprocess.run(["git", "add", "new.txt"], check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "2nd"], check=True, capture_output=True)
        r = validation_gate.run_gate(write_report(self.repo, "PASS", old))
        self.assertEqual(r["gate"], "fail")
        self.assertIn("does not match", r["reason"])

    def test_fail_result(self):
        head = get_head(self.repo)
        r = validation_gate.run_gate(write_report(self.repo, "FAIL", head))
        self.assertEqual(r["gate"], "fail")

    def test_missing_report(self):
        r = validation_gate.run_gate("/nonexistent")
        self.assertEqual(r["gate"], "fail")
        self.assertIn("missing", r["reason"])

    def test_malformed_no_result(self):
        p = os.path.join(self.repo, "r.md")
        with open(p, "w") as f:
            f.write("# Report\n")
        r = validation_gate.run_gate(p)
        self.assertEqual(r["gate"], "fail")

    def test_malformed_no_sha(self):
        p = os.path.join(self.repo, "r.md")
        with open(p, "w") as f:
            f.write("## Result\n\nPASS\n")
        r = validation_gate.run_gate(p)
        self.assertEqual(r["gate"], "fail")

    def test_dirty_unstaged(self):
        head = get_head(self.repo)
        write_report(self.repo, "PASS", head)
        with open(os.path.join(self.repo, "README.md"), "a") as f:
            f.write("dirty\n")
        r = validation_gate.run_gate(
            os.path.join(self.repo, ".artifacts", "implement",
                         "TEST-001", "05-validation-report.md"))
        self.assertEqual(r["gate"], "fail")
        self.assertIn("not clean", r["reason"])

    def test_dirty_staged(self):
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASS", head)
        with open(os.path.join(self.repo, "README.md"), "a") as f:
            f.write("s\n")
        subprocess.run(["git", "add", "README.md"], check=True, capture_output=True)
        r = validation_gate.run_gate(rpt)
        self.assertEqual(r["gate"], "fail")

    def test_dirty_untracked(self):
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASS", head)
        with open(os.path.join(self.repo, "untracked.txt"), "w") as f:
            f.write("u\n")
        r = validation_gate.run_gate(rpt)
        self.assertEqual(r["gate"], "fail")

    def test_gitignored_artifacts_clean(self):
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASS", head)
        os.makedirs(os.path.join(self.repo, ".artifacts", "extra"), exist_ok=True)
        with open(os.path.join(self.repo, ".artifacts", "extra", "x"), "w") as f:
            f.write("x\n")
        r = validation_gate.run_gate(rpt)
        self.assertEqual(r["gate"], "pass")

    def test_tracked_artifacts_modified_fails(self):
        """Gate blocks when a tracked file under .artifacts/ is modified.

        Report is written outside the repo to avoid confounding untracked
        report with the tracked-edit finding.
        """
        # Clear .gitignore so .artifacts is not ignored
        gi = os.path.join(self.repo, ".gitignore")
        with open(gi, "w") as f:
            f.write("# no ignores\n")
        subprocess.run(["git", "add", ".gitignore"], check=True,
                       capture_output=True)
        # Track a file under .artifacts
        d = os.path.join(self.repo, ".artifacts", "t")
        os.makedirs(d, exist_ok=True)
        tf = os.path.join(d, "cfg.md")
        with open(tf, "w") as f:
            f.write("orig\n")
        subprocess.run(["git", "add", tf], check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "tracked artifact"],
                       check=True, capture_output=True)
        head = get_head(self.repo)
        # Write report OUTSIDE repo so it doesn't dirty the worktree
        ext_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, ext_dir)
        ext_report = os.path.join(ext_dir, "report.md")
        with open(ext_report, "w") as f:
            f.write(f"## Result\n\nPASS\n\n## Validated Commit\n\n{head}\n")
        # Verify gate passes with clean tracked artifact
        r_clean = validation_gate.run_gate(ext_report)
        self.assertEqual(r_clean["gate"], "pass",
                         "gate should pass before tracked artifact is edited")
        # Now modify the tracked artifact
        with open(tf, "w") as f:
            f.write("modified\n")
        r = validation_gate.run_gate(ext_report)
        self.assertEqual(r["gate"], "fail")
        # Verify the dirty detail names the exact tracked path
        dirty_detail = str(r["checks"][-1].get("detail", ""))
        self.assertIn(".artifacts/t/cfg.md", dirty_detail)

    def test_post_self_review_commit(self):
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASS", head)
        with open(os.path.join(self.repo, "fix.txt"), "w") as f:
            f.write("fix\n")
        subprocess.run(["git", "add", "fix.txt"], check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "fix"], check=True, capture_output=True)
        r = validation_gate.run_gate(rpt)
        self.assertEqual(r["gate"], "fail")
        self.assertIn("does not match", r["reason"])

    def test_pass_long_explanation(self):
        head = get_head(self.repo)
        rpt = write_report(self.repo,
                           "PASS — all checks pass, comprehensive.", head)
        r = validation_gate.run_gate(rpt)
        self.assertEqual(r["gate"], "pass")

    def test_wrong_sha_format(self):
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASS", head[:7])
        r = validation_gate.run_gate(rpt)
        self.assertEqual(r["gate"], "fail")

    def test_passing_not_canonical(self):
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASSING", head)
        r = validation_gate.run_gate(rpt)
        self.assertEqual(r["gate"], "fail")

    def test_passport_not_canonical(self):
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASSPORT", head)
        r = validation_gate.run_gate(rpt)
        self.assertEqual(r["gate"], "fail")

    def test_multiple_sha_rejected(self):
        head = get_head(self.repo)
        p = os.path.join(self.repo, "r.md")
        sha2 = "1234567890abcdef1234567890abcdef12345678"
        with open(p, "w") as f:
            f.write(f"## Result\n\nPASS\n\n## Validated Commit\n\n{head}\n{sha2}\n")
        r = validation_gate.run_gate(p)
        self.assertEqual(r["gate"], "fail")

    def test_duplicate_result_sections(self):
        head = get_head(self.repo)
        p = os.path.join(self.repo, "r.md")
        with open(p, "w") as f:
            f.write(f"## Result\n\nPASS\n\n## Result\n\nFAIL\n\n## Validated Commit\n\n{head}\n")
        r = validation_gate.run_gate(p)
        self.assertEqual(r["gate"], "fail")

    def test_output_is_valid_json(self):
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASS", head)
        r = validation_gate.run_gate(rpt)
        parsed = json.loads(json.dumps(r))
        self.assertEqual(parsed["gate"], "pass")

    def test_non_utf8_fails_closed(self):
        head = get_head(self.repo)
        p = os.path.join(self.repo, "bad.md")
        with open(p, "wb") as f:
            f.write(b"\x80\x81## Result\n\nPASS\n\n## Validated Commit\n\n")
            f.write(head.encode())
            f.write(b"\n")
        r = validation_gate.run_gate(p)
        self.assertEqual(r["gate"], "fail")

    def test_submodule_dirty(self):
        sub_source = tempfile.mkdtemp()
        subprocess.run(["git", "init", "--bare", sub_source],
                       check=True, capture_output=True)
        sub_work = tempfile.mkdtemp()
        subprocess.run(["git", "init", sub_work], check=True, capture_output=True)
        subprocess.run(["git", "-C", sub_work, "config", "user.email", "t@t"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", sub_work, "config", "user.name", "T"],
                       check=True, capture_output=True)
        with open(os.path.join(sub_work, "sub.txt"), "w") as f:
            f.write("sub\n")
        subprocess.run(["git", "-C", sub_work, "add", "."],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", sub_work, "commit", "-m", "sub"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", sub_work, "remote", "add",
                        "origin", sub_source], check=True, capture_output=True)
        branch = subprocess.run(
            ["git", "-C", sub_work, "branch", "--show-current"],
            capture_output=True, text=True, check=True).stdout.strip()
        subprocess.run(["git", "-C", sub_work, "push", "origin", branch],
                       check=True, capture_output=True, env=_FILE_ENV)
        subprocess.run(["git", "-C", self.repo, "submodule", "add",
                        sub_source, "mysub"],
                       check=True, capture_output=True, env=_FILE_ENV)
        subprocess.run(["git", "-C", self.repo, "commit", "-m", "add sub"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", self.repo, "config",
                        "diff.ignoreSubmodules", "all"],
                       check=True, capture_output=True)
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASS", head)
        with open(os.path.join(self.repo, "mysub", "sub.txt"), "a") as f:
            f.write("dirty\n")
        r = validation_gate.run_gate(rpt)
        self.assertEqual(r["gate"], "fail")
        subprocess.run(["rm", "-rf", sub_source, sub_work], check=False)


# ---------------------------------------------------------------------------
# TestPrePRGate
# ---------------------------------------------------------------------------

class TestPrePRGate(unittest.TestCase):

    def setUp(self):
        self.repo = make_temp_repo()
        self.orig_dir = os.getcwd()
        os.chdir(self.repo)
        self.bare = tempfile.mkdtemp()
        subprocess.run(["git", "clone", "--bare", self.repo, self.bare],
                       check=True, capture_output=True)
        subprocess.run(["git", "remote", "add", "test-remote", self.bare],
                       check=True, capture_output=True)
        subprocess.run(["git", "checkout", "-b", "feature-x"],
                       check=True, capture_output=True)
        with open("feature.txt", "w") as f:
            f.write("feature\n")
        subprocess.run(["git", "add", "feature.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "feature"],
                       check=True, capture_output=True)
        subprocess.run(["git", "push", "test-remote", "feature-x"],
                       check=True, capture_output=True)

    def tearDown(self):
        os.chdir(self.orig_dir)
        subprocess.run(["rm", "-rf", self.repo, self.bare], check=False)

    def test_success(self):
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASS", head)
        r = validation_gate.run_pre_pr_gate(
            rpt, head, "test-remote", "feature-x")
        self.assertEqual(r["gate"], "pass")

    def test_remote_ahead(self):
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASS", head)
        clone = tempfile.mkdtemp()
        subprocess.run(["git", "clone", self.bare, clone],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", clone, "config", "user.email", "t@t"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", clone, "config", "user.name", "T"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", clone, "checkout", "feature-x"],
                       check=True, capture_output=True)
        with open(os.path.join(clone, "extra.txt"), "w") as f:
            f.write("ext\n")
        subprocess.run(["git", "-C", clone, "add", "extra.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", clone, "commit", "-m", "ext"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", clone, "push", "origin", "feature-x"],
                       check=True, capture_output=True)
        subprocess.run(["rm", "-rf", clone], check=False)
        r = validation_gate.run_pre_pr_gate(
            rpt, head, "test-remote", "feature-x")
        self.assertEqual(r["gate"], "fail")
        self.assertIn("remote", r["reason"].lower())

    def test_ref_missing(self):
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASS", head)
        r = validation_gate.run_pre_pr_gate(
            rpt, head, "test-remote", "nonexistent")
        self.assertEqual(r["gate"], "fail")
        self.assertIn("cannot verify", r["reason"])

    def test_dirty_after_push(self):
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASS", head)
        with open("dirty.txt", "w") as f:
            f.write("d\n")
        r = validation_gate.run_pre_pr_gate(
            rpt, head, "test-remote", "feature-x")
        self.assertEqual(r["gate"], "fail")

    def test_unpushed_local_commit(self):
        pushed = get_head(self.repo)
        with open("local.txt", "w") as f:
            f.write("l\n")
        subprocess.run(["git", "add", "local.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "local"],
                       check=True, capture_output=True)
        new_head = get_head(self.repo)
        rpt = write_report(self.repo, "PASS", new_head)
        r = validation_gate.run_pre_pr_gate(
            rpt, pushed, "test-remote", "feature-x")
        self.assertEqual(r["gate"], "fail")
        self.assertIn("pushed", r["reason"].lower())

    def test_cli_invocation(self):
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASS", head)
        r = subprocess.run(
            ["python3", "-I", GATE_CLI,
             "--report", rpt,
             "--expected-sha", head,
             "--remote", "test-remote",
             "--branch", "feature-x"],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["gate"], "pass")

    def test_cli_remote_fail(self):
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASS", head)
        r = subprocess.run(
            ["python3", "-I", GATE_CLI,
             "--report", rpt,
             "--expected-sha", head,
             "--remote", "test-remote",
             "--branch", "no-such"],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(json.loads(r.stdout)["gate"], "fail")

    def test_option_boundary_runtime(self):
        """Verify -- prevents remote name from being treated as git option.

        Patches run_git to capture the actual argv passed and verifies
        the '--' separator precedes the remote argument.
        """
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASS", head)
        captured_calls = []
        original_run_git = validation_gate.run_git

        def spy_run_git(*args):
            captured_calls.append(list(args))
            return original_run_git(*args)

        with mock.patch.object(validation_gate, "run_git", side_effect=spy_run_git):
            validation_gate.run_pre_pr_gate(
                rpt, head, "test-remote", "feature-x")

        # Find the ls-remote call
        ls_calls = [c for c in captured_calls if "ls-remote" in c]
        self.assertTrue(ls_calls, "expected at least one ls-remote call")
        ls_args = ls_calls[0]
        # Verify '--' appears before the remote name
        self.assertIn("--", ls_args)
        dd_idx = ls_args.index("--")
        remote_idx = ls_args.index("test-remote")
        self.assertLess(dd_idx, remote_idx,
                        "'--' must precede the remote name")


# ---------------------------------------------------------------------------
# TestRunGitBehavior
# ---------------------------------------------------------------------------

class TestRunGitBehavior(unittest.TestCase):

    def test_timeout_kwargs(self):
        """run_git passes timeout and GIT_TERMINAL_PROMPT=0 to subprocess."""
        with mock.patch("validation_gate.subprocess.run") as mock_run:
            mock_run.return_value = subprocess.CompletedProcess(
                args=["git", "status"], returncode=0,
                stdout=b"", stderr=b"")
            validation_gate.run_git("status")
            call_kwargs = mock_run.call_args
            self.assertEqual(call_kwargs.kwargs["timeout"],
                             validation_gate._GIT_TIMEOUT)
            self.assertEqual(
                call_kwargs.kwargs["env"]["GIT_TERMINAL_PROMPT"], "0")

    def test_timeout_returns_error(self):
        """Timeout produces rc=124 and error message."""
        with mock.patch("validation_gate.subprocess.run",
                        side_effect=subprocess.TimeoutExpired(
                            cmd=["git"], timeout=30)):
            rc, out, err = validation_gate.run_git("status")
            self.assertEqual(rc, 124)
            self.assertIn("timed out", err)

    def test_cli_exit2_on_crash(self):
        """Script crash → exit 2, non-empty stderr, no JSON on stdout.

        Patches run_gate inside the production main() to raise, then
        invokes main() directly capturing SystemExit, stdout, stderr.
        """
        import io
        from contextlib import redirect_stdout, redirect_stderr

        with mock.patch.object(
            validation_gate, "run_gate",
            side_effect=RuntimeError("injected test crash"),
        ):
            captured_out = io.StringIO()
            captured_err = io.StringIO()
            with redirect_stdout(captured_out), redirect_stderr(captured_err):
                with mock.patch(
                    "sys.argv",
                    ["validation_gate.py", "--report", "/tmp/fake"],
                ):
                    with self.assertRaises(SystemExit) as cm:
                        validation_gate.main()

            self.assertEqual(cm.exception.code, 2)
            self.assertIn("internal error", captured_err.getvalue())
            # stdout must NOT contain valid JSON
            stdout_text = captured_out.getvalue()
            if stdout_text.strip():
                with self.assertRaises(json.JSONDecodeError):
                    json.loads(stdout_text)


# ---------------------------------------------------------------------------
# TestReviewCommitIsolation
# ---------------------------------------------------------------------------

class TestReviewCommitIsolation(unittest.TestCase):

    def setUp(self):
        self.repo = make_temp_repo()
        self.orig_dir = os.getcwd()
        os.chdir(self.repo)

    def tearDown(self):
        os.chdir(self.orig_dir)
        subprocess.run(["rm", "-rf", self.repo], check=False)

    def test_commit_only_preserves_unrelated_staged(self):
        """git commit --only preserves pre-existing staged+unstaged state."""
        for name, content in [("a.txt", "a\n"), ("b.txt", "b\n"),
                              ("target.txt", "orig\n")]:
            with open(name, "w") as f:
                f.write(content)
        subprocess.run(["git", "add", "a.txt", "b.txt", "target.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"],
                       check=True, capture_output=True)

        # Pre-existing: stage a.txt, unstaged modify b.txt
        with open("a.txt", "w") as f:
            f.write("user staged\n")
        subprocess.run(["git", "add", "a.txt"],
                       check=True, capture_output=True)
        with open("b.txt", "w") as f:
            f.write("user unstaged\n")

        # Review: modify target
        with open("target.txt", "w") as f:
            f.write("review fix\n")
        subprocess.run(["git", "add", "--", "target.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "--only", "-m", "review fix",
                        "--", "target.txt"],
                       check=True, capture_output=True)

        # Verify committed paths
        committed = subprocess.run(
            ["git", "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD"],
            capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(committed, "target.txt")

        # Verify committed content
        content = subprocess.run(
            ["git", "show", "HEAD:target.txt"],
            capture_output=True, text=True, check=True).stdout
        self.assertEqual(content, "review fix\n")

        # Verify pre-existing state preserved
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            capture_output=True, text=True, check=True).stdout
        smap = {}
        for line in status.strip().splitlines():
            smap[line[3:]] = line[:2]
        self.assertEqual(smap["a.txt"][0], "M")
        self.assertEqual(smap["b.txt"][1], "M")
        with open("a.txt") as f:
            self.assertEqual(f.read(), "user staged\n")
        with open("b.txt") as f:
            self.assertEqual(f.read(), "user unstaged\n")

    def test_new_file_committed_preserving_unrelated(self):
        """NEW untracked file committed via add+commit --only pattern."""
        with open("existing.txt", "w") as f:
            f.write("orig\n")
        subprocess.run(["git", "add", "existing.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"],
                       check=True, capture_output=True)

        # Pre-existing staged change
        with open("existing.txt", "w") as f:
            f.write("user staged\n")
        subprocess.run(["git", "add", "existing.txt"],
                       check=True, capture_output=True)

        # Review creates NEW file
        with open("new_file.py", "w") as f:
            f.write("def test(): pass\n")
        subprocess.run(["git", "add", "--", "new_file.py"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "--only", "-m", "review: new file",
                        "--", "new_file.py"],
                       check=True, capture_output=True)

        committed = subprocess.run(
            ["git", "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD"],
            capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(committed, "new_file.py")

        smap = {}
        for line in subprocess.run(
                ["git", "status", "--porcelain"],
                capture_output=True, text=True, check=True).stdout.strip().splitlines():
            smap[line[3:]] = line[:2]
        self.assertIn("existing.txt", smap)
        self.assertEqual(smap["existing.txt"][0], "M")

    def test_preexisting_change_detected(self):
        """Pre-existing change is detected by exact parsed path comparison."""
        with open("target.txt", "w") as f:
            f.write("original\n")
        subprocess.run(["git", "add", "target.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "add"],
                       check=True, capture_output=True)
        with open("target.txt", "w") as f:
            f.write("user change\n")

        out = subprocess.run(
            ["git", "status", "--porcelain", "-z",
             "--untracked-files=all", "--ignore-submodules=none"],
            capture_output=True, check=True).stdout
        paths = parse_status_z(out)
        self.assertIn("target.txt", paths)


# ---------------------------------------------------------------------------
# TestPreExistingDetection
# ---------------------------------------------------------------------------

class TestPreExistingDetection(unittest.TestCase):
    """Verify NUL-delimited git status parsing catches all pre-existing state."""

    def setUp(self):
        self.repo = make_temp_repo()
        self.orig_dir = os.getcwd()
        os.chdir(self.repo)

    def tearDown(self):
        os.chdir(self.orig_dir)
        subprocess.run(["rm", "-rf", self.repo], check=False)

    def test_untracked_target_detected(self):
        """An untracked file at a target path is detected."""
        with open("pkg_new_test.go", "w") as f:
            f.write("package pkg\n")
        out = subprocess.run(
            ["git", "status", "--porcelain", "-z",
             "--untracked-files=all", "--ignore-submodules=none"],
            capture_output=True, check=True).stdout
        paths = parse_status_z(out)
        self.assertIn("pkg_new_test.go", paths)

    def test_untracked_dir_detected(self):
        """Files inside an untracked directory are individually listed."""
        os.makedirs("newpkg", exist_ok=True)
        with open("newpkg/helper.go", "w") as f:
            f.write("package newpkg\n")
        out = subprocess.run(
            ["git", "status", "--porcelain", "-z",
             "--untracked-files=all", "--ignore-submodules=none"],
            capture_output=True, check=True).stdout
        paths = parse_status_z(out)
        self.assertIn("newpkg/helper.go", paths)

    def test_rename_paths_detected(self):
        """Both old and new paths of a rename are captured."""
        with open("old_name.txt", "w") as f:
            f.write("content\n")
        subprocess.run(["git", "add", "old_name.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "add old"],
                       check=True, capture_output=True)
        subprocess.run(["git", "mv", "old_name.txt", "new_name.txt"],
                       check=True, capture_output=True)
        out = subprocess.run(
            ["git", "status", "--porcelain", "-z",
             "--untracked-files=all", "--ignore-submodules=none"],
            capture_output=True, check=True).stdout
        paths = parse_status_z(out)
        self.assertIn("old_name.txt", paths)
        self.assertIn("new_name.txt", paths)

    def test_path_with_spaces_detected(self):
        """Paths containing spaces are correctly parsed from -z output."""
        with open("my file.txt", "w") as f:
            f.write("space\n")
        out = subprocess.run(
            ["git", "status", "--porcelain", "-z",
             "--untracked-files=all", "--ignore-submodules=none"],
            capture_output=True, check=True).stdout
        paths = parse_status_z(out)
        self.assertIn("my file.txt", paths)

    def test_preserved_unrelated_index(self):
        """Pre-existing staged content survives commit --only of other paths."""
        # Set up: tracked file with staged change + untracked target
        with open("mine.txt", "w") as f:
            f.write("orig\n")
        subprocess.run(["git", "add", "mine.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"],
                       check=True, capture_output=True)
        with open("mine.txt", "w") as f:
            f.write("my staged change\n")
        subprocess.run(["git", "add", "mine.txt"],
                       check=True, capture_output=True)

        # Snapshot baseline
        baseline = subprocess.run(
            ["git", "status", "--porcelain", "-z",
             "--untracked-files=all", "--ignore-submodules=none"],
            capture_output=True, check=True).stdout

        # Create review file and commit with --only
        with open("review_new.txt", "w") as f:
            f.write("review\n")
        subprocess.run(["git", "add", "--", "review_new.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "--only", "-m", "review",
                        "--", "review_new.txt"],
                       check=True, capture_output=True)

        # Verify baseline state preserved
        after = subprocess.run(
            ["git", "status", "--porcelain", "-z",
             "--untracked-files=all", "--ignore-submodules=none"],
            capture_output=True, check=True).stdout
        baseline_paths = parse_status_z(baseline)
        after_paths = parse_status_z(after)
        self.assertEqual(baseline_paths, after_paths)
        # Verify raw NUL status bytes preserved (not just path set)
        self.assertEqual(baseline, after)
        # Verify user working-file bytes preserved
        with open("mine.txt") as f:
            self.assertEqual(f.read(), "my staged change\n")
        # Verify user index diff bytes preserved
        idx_diff = subprocess.run(
            ["git", "diff", "--cached", "--", "mine.txt"],
            capture_output=True, check=True).stdout
        self.assertIn(b"my staged change", idx_diff)

    def test_filename_with_newline(self):
        """Paths with embedded newlines are correctly parsed via -z."""
        fname = "line\nbreak.txt"
        with open(fname, "w") as f:
            f.write("data\n")
        out = subprocess.run(
            ["git", "status", "--porcelain", "-z",
             "--untracked-files=all", "--ignore-submodules=none"],
            capture_output=True, check=True).stdout
        paths = parse_status_z(out)
        self.assertIn(fname, paths)
        os.unlink(fname)


    def test_ignored_target_absent_from_status(self):
        """An existing ignored file is absent from git status but can be
        detected by git check-ignore. This tests the git mechanism that
        review.md Step 3.2b relies on (not end-to-end LLM execution)."""
        # Create an ignored file
        with open("ignored_data.log", "w") as f:
            f.write("user data\n")
        gi = os.path.join(self.repo, ".gitignore")
        with open(gi, "a") as f:
            f.write("ignored_data.log\n")
        subprocess.run(["git", "add", ".gitignore"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "ignore rule"],
                       check=True, capture_output=True)
        # Verify: git status does NOT show the ignored file
        out = subprocess.run(
            ["git", "status", "--porcelain", "-z",
             "--untracked-files=all", "--ignore-submodules=none"],
            capture_output=True, check=True).stdout
        paths = parse_status_z(out)
        self.assertNotIn("ignored_data.log", paths,
                         "ignored file should not appear in status")
        # Verify: git check-ignore catches it
        r = subprocess.run(
            ["git", "check-ignore", "--", "ignored_data.log"],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0,
                         "check-ignore should detect the ignored file")
        # Verify user bytes are untouched
        with open("ignored_data.log") as f:
            self.assertEqual(f.read(), "user data\n")

    def test_submodule_root_blocks_nested_target(self):
        """Dirty submodule root in status blocks a nested target path.

        Tests git mechanism: outer status shows submodule root, not inner
        files. A target inside the dirty submodule must be blocked by
        path-component prefix matching (review.md Step 3.2a).
        """
        # Create submodule source
        sub_src = tempfile.mkdtemp()
        subprocess.run(["git", "init", "--bare", sub_src],
                       check=True, capture_output=True)
        sub_work = tempfile.mkdtemp()
        subprocess.run(["git", "init", sub_work],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", sub_work, "config",
                        "user.email", "t@t"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", sub_work, "config",
                        "user.name", "T"],
                       check=True, capture_output=True)
        with open(os.path.join(sub_work, "sub.txt"), "w") as f:
            f.write("sub content\n")
        subprocess.run(["git", "-C", sub_work, "add", "."],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", sub_work, "commit", "-m", "init"],
                       check=True, capture_output=True)
        branch = subprocess.run(
            ["git", "-C", sub_work, "branch", "--show-current"],
            capture_output=True, text=True, check=True).stdout.strip()
        subprocess.run(["git", "-C", sub_work, "config",
                        "protocol.file.allow", "always"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", sub_work, "remote", "add",
                        "origin", sub_src],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", sub_work, "push", "origin", branch],
                       check=True, capture_output=True)
        # Add submodule
        subprocess.run(["git", "-C", self.repo, "submodule", "add",
                        sub_src, "mysub"],
                       check=True, capture_output=True, env=_FILE_ENV)
        subprocess.run(["git", "-C", self.repo, "commit", "-m", "add sub"],
                       check=True, capture_output=True)
        # Dirty the submodule
        with open(os.path.join(self.repo, "mysub", "sub.txt"), "a") as f:
            f.write("dirty\n")
        # Status shows "mysub" as dirty (not "mysub/sub.txt")
        out = subprocess.run(
            ["git", "status", "--porcelain", "-z",
             "--untracked-files=all", "--ignore-submodules=none"],
            capture_output=True, check=True).stdout
        paths = parse_status_z(out)
        self.assertIn("mysub", paths,
                       "dirty submodule root should appear in status")
        self.assertNotIn("mysub/sub.txt", paths,
                          "inner file should NOT appear in outer status")
        # A target "mysub/file.go" should be blocked by path-component
        # prefix matching: "mysub" is a component of "mysub/file.go"
        target = "mysub/file.go"
        blocked = any(
            target == p or target.startswith(p + "/")
            for p in paths
        )
        self.assertTrue(blocked,
                        "target inside dirty submodule should be blocked")
        # But "mysubfoo" should NOT be blocked (no path-component match)
        not_blocked = any(
            "mysubfoo" == p or "mysubfoo".startswith(p + "/")
            for p in paths
        )
        self.assertFalse(not_blocked,
                          "unrelated prefix should not collide")
        # User bytes preserved
        with open(os.path.join(self.repo, "mysub", "sub.txt")) as f:
            self.assertIn("dirty", f.read())
        self.addCleanup(shutil.rmtree, sub_src, ignore_errors=True)
        self.addCleanup(shutil.rmtree, sub_work, ignore_errors=True)

    def test_directory_target_blocks_dirty_descendant(self):
        """Target 'assets' replacing a directory blocks on dirty
        'assets/draft.txt' (bidirectional prefix). Mechanism test."""
        os.makedirs("assets", exist_ok=True)
        with open("assets/draft.txt", "w") as f:
            f.write("user draft\n")
        subprocess.run(["git", "add", "assets/draft.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "add draft"],
                       check=True, capture_output=True)
        with open("assets/draft.txt", "w") as f:
            f.write("modified draft\n")
        out = subprocess.run(
            ["git", "status", "--porcelain", "-z",
             "--untracked-files=all", "--ignore-submodules=none"],
            capture_output=True, check=True).stdout
        paths = parse_status_z(out)
        # Target "assets" is prefix of dirty "assets/draft.txt"
        target = "assets"
        blocked = any(
            p == target or p.startswith(target + "/") or
            target.startswith(p + "/")
            for p in paths)
        self.assertTrue(blocked, "dirty descendant should block directory target")
        # "assetsv2" must NOT collide
        self.assertFalse(any(
            p == "assetsv2" or p.startswith("assetsv2/") or
            "assetsv2".startswith(p + "/")
            for p in paths))

    def test_check_ignore_submodule_error(self):
        """git check-ignore exits 128 for paths inside submodule.
        Review.md Step 3.2b must stop on this error. Mechanism test."""
        sub_src = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, sub_src, ignore_errors=True)
        subprocess.run(["git", "init", "--bare", sub_src],
                       check=True, capture_output=True)
        sub_work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, sub_work, ignore_errors=True)
        subprocess.run(["git", "init", sub_work],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", sub_work, "config",
                        "user.email", "t@t"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", sub_work, "config",
                        "user.name", "T"],
                       check=True, capture_output=True)
        with open(os.path.join(sub_work, "f.txt"), "w") as f:
            f.write("x\n")
        # Add ignore rule inside submodule
        with open(os.path.join(sub_work, ".gitignore"), "w") as f:
            f.write("*.log\n")
        subprocess.run(["git", "-C", sub_work, "add", "."],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", sub_work, "commit", "-m", "init"],
                       check=True, capture_output=True)
        branch = subprocess.run(
            ["git", "-C", sub_work, "branch", "--show-current"],
            capture_output=True, text=True, check=True).stdout.strip()
        subprocess.run(["git", "-C", sub_work, "config",
                        "protocol.file.allow", "always"],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", sub_work, "remote", "add",
                        "origin", sub_src],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", sub_work, "push", "origin", branch],
                       check=True, capture_output=True)
        subprocess.run(["git", "-C", self.repo, "submodule", "add",
                        sub_src, "cleansub"],
                       check=True, capture_output=True, env=_FILE_ENV)
        subprocess.run(["git", "commit", "-m", "add cleansub"],
                       check=True, capture_output=True)
        # Create an ignored file inside the clean submodule
        with open(os.path.join(self.repo, "cleansub", "user.log"), "w") as f:
            f.write("user data\n")
        # Superproject status is clean (submodule not dirty)
        out = subprocess.run(
            ["git", "status", "--porcelain", "-z",
             "--untracked-files=all", "--ignore-submodules=none"],
            capture_output=True, check=True).stdout
        self.assertEqual(out, b"",
                         "outer status must be completely empty for clean "
                         "submodule with only ignored files")
        paths = parse_status_z(out)
        self.assertEqual(paths, set())
        # check-ignore exits 128 (not 0 or 1)
        r = subprocess.run(
            ["git", "check-ignore", "--", "cleansub/user.log"],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 128,
                         "check-ignore should error on submodule path")
        # Stderr should identify the submodule path (locale-independent check)
        self.assertIn("cleansub", r.stderr,
                       "error should reference the submodule name")
        # User bytes untouched
        with open(os.path.join(self.repo, "cleansub", "user.log")) as f:
            self.assertEqual(f.read(), "user data\n")

    def test_ignored_dangling_symlink_detected(self):
        """An existing ignored dangling symlink is detected by lexical
        existence (os.path.lexists), not os.path.exists which returns
        False for dangling symlinks. Tests the git mechanism for
        review.md Step 3.2b."""
        # Create an ignored symlink target pattern
        gi = os.path.join(self.repo, ".gitignore")
        with open(gi, "a") as f:
            f.write("*.log\n")
        subprocess.run(["git", "add", ".gitignore"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "ignore logs"],
                       check=True, capture_output=True)
        # Create a dangling symlink to a non-existent target
        link_path = os.path.join(self.repo, "data.log")
        os.symlink("/nonexistent/target", link_path)
        # os.path.exists returns False for dangling symlinks
        self.assertFalse(os.path.exists(link_path))
        # But lexists (or is_symlink) catches it
        self.assertTrue(os.path.lexists(link_path))
        # git check-ignore confirms it's ignored
        r = subprocess.run(["git", "check-ignore", "--", "data.log"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        # Symlink bytes/target untouched
        self.assertEqual(os.readlink(link_path), "/nonexistent/target")
        os.unlink(link_path)

    def test_tracked_file_matching_ignore_pattern_safe(self):
        """A clean tracked file whose name matches a .gitignore pattern
        is NOT reported as ignored by default git check-ignore (without
        --no-index). It is safe to edit. Tests the git mechanism for
        review.md Step 3.2b countercase."""
        # Add ignore pattern
        gi = os.path.join(self.repo, ".gitignore")
        with open(gi, "a") as f:
            f.write("*.dat\n")
        subprocess.run(["git", "add", ".gitignore"],
                       check=True, capture_output=True)
        # Create and track a .dat file (before the ignore rule applies)
        with open("tracked.dat", "w") as f:
            f.write("tracked data\n")
        subprocess.run(["git", "add", "-f", "tracked.dat"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "track dat"],
                       check=True, capture_output=True)
        # Default git check-ignore (no --no-index) does NOT flag tracked files
        r = subprocess.run(["git", "check-ignore", "--", "tracked.dat"],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0,
                            "tracked file should NOT be reported as ignored")
        # Positive control: an UNTRACKED .dat file IS ignored by the rule
        with open("untracked.dat", "w") as f:
            f.write("untracked data\n")
        r2 = subprocess.run(["git", "check-ignore", "--", "untracked.dat"],
                            capture_output=True, text=True)
        self.assertEqual(r2.returncode, 0,
                         "untracked .dat should be reported as ignored")

    def test_artifact_root_vs_report_file_ignore(self):
        """Tests git mechanism: '.artifacts/**' in .gitignore ignores
        files under .artifacts/ even if the directory entry itself is not
        separately matched. The gate check-ignore on the actual report
        path must succeed. Mechanism test, not prose workflow execution."""
        gi = os.path.join(self.repo, ".gitignore")
        with open(gi, "w") as f:
            f.write(".artifacts/**\n")
        subprocess.run(["git", "add", ".gitignore"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "glob ignore"],
                       check=True, capture_output=True)
        # The report file path should be ignored
        rpt = ".artifacts/implement/TEST-001/05-validation-report.md"
        r = subprocess.run(["git", "check-ignore", "--", rpt],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0,
                         f"{rpt} should be ignored by .artifacts/**")
        # The root directory itself may or may not match (depends on git)
        # but the file path must match for the preflight to succeed


class TestPathNormalization(unittest.TestCase):
    """Test filesystem/git mechanisms for target path normalization
    (review.md Step 3). These verify the mechanisms the prose
    instructions rely on, not end-to-end LLM execution.
    """

    def setUp(self):
        self.repo = make_temp_repo()
        self.orig_dir = os.getcwd()
        os.chdir(self.repo)

    def tearDown(self):
        os.chdir(self.orig_dir)
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_dot_slash_target_matches_status(self):
        """./pkg/a.go normalized to pkg/a.go matches git status output."""
        os.makedirs("pkg", exist_ok=True)
        with open("pkg/a.go", "w") as f:
            f.write("package pkg\n")
        subprocess.run(["git", "add", "pkg/a.go"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "add"],
                       check=True, capture_output=True)
        with open("pkg/a.go", "w") as f:
            f.write("modified\n")
        # Status from repo root reports "pkg/a.go"
        out = subprocess.run(
            ["git", "status", "--porcelain", "-z",
             "--untracked-files=all", "--ignore-submodules=none"],
            capture_output=True, check=True).stdout
        paths = parse_status_z(out)
        self.assertIn("pkg/a.go", paths)
        # Normalize ./pkg/a.go → pkg/a.go
        target = os.path.normpath("./pkg/a.go")
        self.assertEqual(target, "pkg/a.go")
        self.assertIn(target, paths)

    def test_leading_dot_filename_preserved(self):
        """Leading-dot filenames like .env are not damaged by normalization."""
        target = os.path.normpath("./.env")
        self.assertEqual(target, ".env")

    def test_outside_repo_detected_by_component(self):
        """Path outside repo detected by path-component containment."""
        root = os.path.realpath(self.repo)
        outside = os.path.realpath(os.path.join(root, "..", "escape.txt"))
        rel = os.path.relpath(outside, root)
        # Component-aware check: first component must not be ".."
        parts = rel.split(os.sep)
        self.assertEqual(parts[0], "..",
                         "outside path should start with .. component")

    def test_dotdot_filename_not_escape(self):
        """..notes is a valid filename, not a directory escape."""
        rel = os.path.relpath(
            os.path.join(os.path.realpath(self.repo), "..notes"),
            os.path.realpath(self.repo))
        parts = rel.split(os.sep)
        self.assertNotEqual(parts[0], "..",
                            "..notes is a filename, not an escape component")
        self.assertEqual(rel, "..notes")

    def test_parent_symlink_escape(self):
        """Symlink in parent + .. can escape repo; physical resolve catches it."""
        # Create a symlink inside repo pointing outside
        outside_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outside_dir, ignore_errors=True)
        os.symlink(outside_dir, os.path.join(self.repo, "link_out"))
        # Target: link_out/../../../etc/passwd → escapes via symlink
        target_parent = os.path.join(self.repo, "link_out", "..")
        resolved_parent = os.path.realpath(target_parent)
        resolved = os.path.join(resolved_parent, "escape.txt")
        root = os.path.realpath(self.repo)
        rel = os.path.relpath(resolved, root)
        parts = rel.split(os.sep)
        self.assertEqual(parts[0], "..",
                         "symlink + .. escape should be caught after realpath")

    def test_final_symlink_preserved_for_lexists(self):
        """Final symlink component preserved for lexists/ignore guard."""
        os.symlink("/nonexistent", os.path.join(self.repo, "dangling_link"))
        root = os.path.realpath(self.repo)
        target = "dangling_link"
        # Normalize: resolve parent (repo root), append final unchanged
        parent_resolved = os.path.realpath(self.repo)
        full = os.path.join(parent_resolved, target)
        # lexists detects the dangling symlink
        self.assertTrue(os.path.lexists(full))
        # exists does not
        self.assertFalse(os.path.exists(full))
        # Containment check passes (it's in the repo)
        rel = os.path.relpath(full, root)
        self.assertNotEqual(rel.split(os.sep)[0], "..")

    def test_subdirectory_base_resolution(self):
        """Relative target from known subdirectory base resolves correctly."""
        os.makedirs("src/pkg", exist_ok=True)
        with open("src/pkg/main.go", "w") as f:
            f.write("package main\n")
        # From base "src/pkg", target "main.go" → "src/pkg/main.go"
        base = os.path.join(os.path.realpath(self.repo), "src", "pkg")
        target = os.path.join(base, "main.go")
        root = os.path.realpath(self.repo)
        rel = os.path.relpath(target, root)
        self.assertEqual(rel, os.path.join("src", "pkg", "main.go"))


class TestBranchMismatch(unittest.TestCase):
    """Test git mechanism: pushing a named branch pushes that branch's
    tip, which can differ from the current checkout's HEAD.

    This demonstrates the raw git behavior that publish.md Step 5's
    branch-equality check guards against. The test exercises git push
    directly (not the shared publish.py helper, which wraps the same
    git push command at _shared/scripts/publish.py:469). The prose
    guard in Step 5 is not executed by this test.
    """

    def setUp(self):
        self.repo = make_temp_repo()
        self.orig_dir = os.getcwd()
        os.chdir(self.repo)

    def tearDown(self):
        os.chdir(self.orig_dir)
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_push_named_branch_pushes_branch_state(self):
        """git push remote branch pushes the named branch's tip, not HEAD."""
        # Capture the initial branch (varies with init.defaultBranch config)
        initial_branch = subprocess.run(
            ["git", "branch", "--show-current"],
            capture_output=True, text=True, check=True).stdout.strip()
        # Create a bare remote
        bare = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, bare, ignore_errors=True)
        subprocess.run(["git", "clone", "--bare", self.repo, bare],
                       check=True, capture_output=True)
        subprocess.run(["git", "remote", "add", "test-bare", bare],
                       check=True, capture_output=True)
        # Create feature branch with a commit
        subprocess.run(["git", "checkout", "-b", "feature"],
                       check=True, capture_output=True)
        with open("feat.txt", "w") as f:
            f.write("feature\n")
        subprocess.run(["git", "add", "feat.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "feat"],
                       check=True, capture_output=True)
        feat_sha = get_head(self.repo)
        # Switch back to the initial branch and make a different commit
        subprocess.run(["git", "checkout", initial_branch],
                       check=True, capture_output=True)
        with open("main.txt", "w") as f:
            f.write("main\n")
        subprocess.run(["git", "add", "main.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "main update"],
                       check=True, capture_output=True)
        main_sha = get_head(self.repo)
        self.assertNotEqual(feat_sha, main_sha)
        # HEAD is now on main, but push feature branch
        subprocess.run(["git", "push", "test-bare", "feature"],
                       check=True, capture_output=True)
        # Remote has feature at feat_sha, not main_sha (HEAD)
        r = subprocess.run(
            ["git", "ls-remote", "test-bare", "refs/heads/feature"],
            capture_output=True, text=True, check=True)
        remote_sha = r.stdout.split()[0]
        self.assertEqual(remote_sha, feat_sha,
                         "push named branch pushes that branch's tip, not HEAD")
        self.assertNotEqual(remote_sha, main_sha)


class TestGatePathResolution(unittest.TestCase):
    """Test gate script path resolution via symlink traversal.

    Verifies the filesystem mechanism publish.md relies on: resolving
    ../scripts/validation_gate.py from a symlinked skill location
    finds the correct script. Does not test full agent execution.
    """

    def test_symlink_resolution_finds_correct_script(self):
        """Real symlink to skills/ resolves ../scripts/ to actual gate."""
        real_script = os.path.join(
            validation_gate.SCRIPT_DIR, "validation_gate.py")
        self.assertTrue(os.path.isfile(real_script))
        # Create a temp dir simulating an install target
        install_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, install_dir, ignore_errors=True)
        # Symlink the entire implement dir (as the installer does)
        impl_dir = os.path.realpath(
            os.path.join(validation_gate.SCRIPT_DIR, ".."))
        link = os.path.join(install_dir, "implement")
        os.symlink(impl_dir, link)
        # Resolve from the symlinked skills location
        resolved = os.path.realpath(os.path.join(
            link, "skills", "..", "scripts", "validation_gate.py"))
        self.assertEqual(resolved, os.path.realpath(real_script))

    def test_path_with_spaces_gate_cli(self):
        """Gate script at a path with spaces executes correctly."""
        space_dir = tempfile.mkdtemp(prefix="path with spaces ")
        self.addCleanup(shutil.rmtree, space_dir, ignore_errors=True)
        real_script = os.path.join(
            validation_gate.SCRIPT_DIR, "validation_gate.py")
        link = os.path.join(space_dir, "validation_gate.py")
        os.symlink(real_script, link)
        # Actually invoke the gate CLI via the spaced path
        repo = make_temp_repo()
        self.addCleanup(shutil.rmtree, repo, ignore_errors=True)
        r = subprocess.run(
            ["python3", "-I", link,
             "--report", "/nonexistent/report.md"],
            capture_output=True, text=True,
            cwd=repo)
        self.assertEqual(r.returncode, 1, "gate should fail (missing report)")
        parsed = json.loads(r.stdout)
        self.assertEqual(parsed["gate"], "fail")


class TestLiteralPathspecIsolation(unittest.TestCase):
    """Test that GIT_LITERAL_PATHSPECS prevents bracket-glob pathspec
    expansion during the review.md Step 6 staging recipe.

    Demonstrates the bug: `git add -- '[id].tsx'` treats [id] as a
    glob matching 'i.tsx', clobbering its staged index content.
    The fix uses GIT_LITERAL_PATHSPECS=1 for add, diff, and commit.
    """

    def setUp(self):
        self.repo = make_temp_repo()
        self.orig_dir = os.getcwd()
        os.chdir(self.repo)

    def tearDown(self):
        os.chdir(self.orig_dir)
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_bracket_filename_without_literal_clobbers_index(self):
        """Old recipe: git add -- '[id].tsx' treats brackets as glob,
        clobbers unrelated i.tsx index content."""
        # Create tracked files
        with open("[id].tsx", "w") as f:
            f.write("bracket\n")
        with open("i.tsx", "w") as f:
            f.write("i content\n")
        env_lit = {**os.environ, "GIT_LITERAL_PATHSPECS": "1"}
        subprocess.run(["git", "add", "[id].tsx", "i.tsx"],
                       check=True, capture_output=True, env=env_lit)
        subprocess.run(["git", "commit", "-m", "init"],
                       check=True, capture_output=True)
        # Pre-existing user work on i.tsx (MM state)
        with open("i.tsx", "w") as f:
            f.write("user staged work\n")
        subprocess.run(["git", "add", "--", "i.tsx"],
                       check=True, capture_output=True)
        with open("i.tsx", "w") as f:
            f.write("user unstaged work\n")
        # Record baseline index
        idx_before = subprocess.run(
            ["git", "show", ":i.tsx"],
            capture_output=True, check=True).stdout
        self.assertEqual(idx_before, b"user staged work\n")
        # Simulate review edit
        with open("[id].tsx", "w") as f:
            f.write("review change\n")
        # OLD recipe: git add -- '[id].tsx' (no literal pathspecs)
        subprocess.run(["git", "add", "--", "[id].tsx"],
                       check=True, capture_output=True)
        # Bug: i.tsx index was clobbered
        idx_after = subprocess.run(
            ["git", "show", ":i.tsx"],
            capture_output=True, check=True).stdout
        self.assertNotEqual(idx_after, idx_before,
                            "old recipe should clobber i.tsx index via glob")

    def test_bracket_filename_with_literal_preserves_index(self):
        """Fixed recipe: GIT_LITERAL_PATHSPECS=1 preserves unrelated
        staged+unstaged state while committing only the target file."""
        env_lit = {**os.environ, "GIT_LITERAL_PATHSPECS": "1"}
        # Create tracked files
        with open("[id].tsx", "w") as f:
            f.write("bracket\n")
        with open("i.tsx", "w") as f:
            f.write("i content\n")
        subprocess.run(["git", "add", "[id].tsx", "i.tsx"],
                       check=True, capture_output=True, env=env_lit)
        subprocess.run(["git", "commit", "-m", "init"],
                       check=True, capture_output=True)
        # Pre-existing user work on i.tsx (MM state)
        with open("i.tsx", "w") as f:
            f.write("user staged work\n")
        subprocess.run(["git", "add", "--", "i.tsx"],
                       check=True, capture_output=True)
        with open("i.tsx", "w") as f:
            f.write("user unstaged work\n")
        # Record baseline
        idx_before = subprocess.run(
            ["git", "show", ":i.tsx"],
            capture_output=True, check=True).stdout
        self.assertEqual(idx_before, b"user staged work\n")
        with open("i.tsx", "rb") as f:
            wt_before = f.read()
        status_before = subprocess.run(
            ["git", "status", "--porcelain"],
            capture_output=True, text=True, check=True).stdout
        self.assertIn("MM i.tsx", status_before)
        # Simulate review edit
        with open("[id].tsx", "w") as f:
            f.write("review change\n")
        # FIXED recipe: literal pathspecs with -- for add, diff, commit
        subprocess.run(["git", "add", "--", "[id].tsx"],
                       check=True, capture_output=True, env=env_lit)
        diff = subprocess.run(
            ["git", "diff", "--cached", "--", "[id].tsx"],
            capture_output=True, check=True, env=env_lit).stdout
        self.assertIn(b"review change", diff)
        subprocess.run(
            ["git", "commit", "--only", "-m", "review fix",
             "--", "[id].tsx"],
            check=True, capture_output=True, env=env_lit)
        # Verify: only [id].tsx committed with correct content
        committed = subprocess.run(
            ["git", "diff-tree", "--no-commit-id", "--name-only", "-r",
             "HEAD"],
            capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(committed, "[id].tsx")
        content = subprocess.run(
            ["git", "show", "HEAD:[id].tsx"],
            capture_output=True, check=True, env=env_lit).stdout
        self.assertEqual(content, b"review change\n")
        # Verify: i.tsx index preserved
        idx_after = subprocess.run(
            ["git", "show", ":i.tsx"],
            capture_output=True, check=True).stdout
        self.assertEqual(idx_after, idx_before,
                         "user staged index must be preserved")
        # Verify: i.tsx worktree preserved
        with open("i.tsx", "rb") as f:
            wt_after = f.read()
        self.assertEqual(wt_after, wt_before,
                         "user worktree bytes must be preserved")
        # Verify: MM state preserved
        status_after = subprocess.run(
            ["git", "status", "--porcelain"],
            capture_output=True, text=True, check=True).stdout
        self.assertIn("MM i.tsx", status_after)
        # Source consistency: review.md documents all three recipes with
        # GIT_LITERAL_PATHSPECS and -- option boundary. This checks the
        # documented recipe text, not agent execution of the prose.
        review_md = os.path.join(validation_gate.SCRIPT_DIR, "..",
                                 "skills", "review.md")
        self.assertTrue(os.path.isfile(review_md),
                        "review.md must exist relative to SCRIPT_DIR")
        with open(review_md) as f:
            text = f.read()
        for recipe in ["GIT_LITERAL_PATHSPECS=1 git add --",
                        "GIT_LITERAL_PATHSPECS=1 git diff --cached --",
                        "GIT_LITERAL_PATHSPECS=1 git commit --only"]:
            self.assertIn(recipe, text, f"review.md must contain: {recipe}")


class TestStalePASSInvalidation(unittest.TestCase):
    """Verify gate consumer rejects overwritten reports on same HEAD.

    Tests the mechanism validate.md Step 1 relies on: overwriting a
    prior PASS report with FAIL makes the gate reject publication for
    the same HEAD. This is a gate-consumer test, not prose execution.
    """

    def setUp(self):
        self.repo = make_temp_repo()
        self.orig_dir = os.getcwd()
        os.chdir(self.repo)

    def tearDown(self):
        os.chdir(self.orig_dir)
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_overwritten_pass_blocks_publication(self):
        """PASS overwritten with FAIL-in-progress blocks gate on same HEAD."""
        head = get_head(self.repo)
        rpt = write_report(self.repo, "PASS", head)
        # Gate passes with the PASS report
        r1 = validation_gate.run_gate(rpt)
        self.assertEqual(r1["gate"], "pass")
        # Overwrite with FAIL (simulating Step 1 invalidation)
        with open(rpt, "w") as f:
            f.write(f"## Result\n\nFAIL — validation in progress\n\n"
                    f"## Validated Commit\n\n{head}\n")
        # Same HEAD, but gate now rejects
        r2 = validation_gate.run_gate(rpt)
        self.assertEqual(r2["gate"], "fail")
        self.assertIn("not PASS", r2["reason"])


class TestPublishBindingMechanisms(unittest.TestCase):
    """Test branch binding, SHA push, and split-remote gate mechanisms.

    Exercises actual production gate CLI and git commands against
    disposable local bare repos. No live pushes or real PR creation.
    Stubs: GitHub metadata resolution is not tested here (requires
    network); resolver output format is verified by source inspection.
    """

    def setUp(self):
        self.repo = make_temp_repo()
        self.orig_dir = os.getcwd()
        os.chdir(self.repo)

    def tearDown(self):
        os.chdir(self.orig_dir)
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_branch_name_match_exact(self):
        """Plan branch must exactly equal current branch (review.md Step 1)."""
        subprocess.run(["git", "checkout", "-b", "feat/story-123"],
                       check=True, capture_output=True)
        current = subprocess.run(
            ["git", "branch", "--show-current"],
            capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(current, "feat/story-123")
        self.assertNotEqual(current, "feat/story-124")

    def test_detached_head_detected(self):
        """Detached HEAD returns empty branch (review/publish stop)."""
        sha = get_head(self.repo)
        subprocess.run(["git", "checkout", sha],
                       check=True, capture_output=True)
        current = subprocess.run(
            ["git", "branch", "--show-current"],
            capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(current, "")

    def test_explicit_sha_push_single_ref(self):
        """SHA:refs/heads/ push creates exactly one ref, no tags."""
        bare = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, bare, ignore_errors=True)
        subprocess.run(["git", "clone", "--bare", self.repo, bare],
                       check=True, capture_output=True)
        subprocess.run(["git", "remote", "add", "test-bare", bare],
                       check=True, capture_output=True)
        subprocess.run(["git", "checkout", "-b", "feature"],
                       check=True, capture_output=True)
        with open("f.txt", "w") as fh:
            fh.write("x\n")
        subprocess.run(["git", "add", "f.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "feat"],
                       check=True, capture_output=True)
        sha = get_head(self.repo)
        subprocess.run(
            ["git", "push", "test-bare",
             f"{sha}:refs/heads/feature"],
            check=True, capture_output=True)
        # Exact ref present
        r = subprocess.run(
            ["git", "ls-remote", "test-bare", "refs/heads/feature"],
            capture_output=True, text=True, check=True)
        self.assertEqual(r.stdout.split()[0], sha)
        # No tags pushed
        r_tags = subprocess.run(
            ["git", "ls-remote", "--tags", "test-bare"],
            capture_output=True, text=True)
        self.assertEqual(r_tags.stdout.strip(), "")

    def test_split_remote_gate_fork_endpoint(self):
        """Pre-PR gate with fork endpoint URL passes; alias fetch fails.

        Exercises actual production run_pre_pr_gate: passing the fork
        bare path as --remote checks the correct repository. Using the
        split remote alias checks the fetch (upstream) URL instead.
        """
        upstream = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, upstream, ignore_errors=True)
        fork = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, fork, ignore_errors=True)
        subprocess.run(["git", "clone", "--bare", self.repo, upstream],
                       check=True, capture_output=True)
        subprocess.run(["git", "clone", "--bare", self.repo, fork],
                       check=True, capture_output=True)
        subprocess.run(["git", "remote", "add", "split", upstream],
                       check=True, capture_output=True)
        subprocess.run(
            ["git", "remote", "set-url", "--push", "split", fork],
            check=True, capture_output=True)
        sha = get_head(self.repo)
        subprocess.run(
            ["git", "push", "split",
             f"{sha}:refs/heads/feature"],
            check=True, capture_output=True)
        rpt = write_report(self.repo, "PASS", sha)
        # Gate with fork endpoint (verified push URL) passes
        r_ok = validation_gate.run_pre_pr_gate(
            rpt, sha, fork, "feature")
        self.assertEqual(r_ok["gate"], "pass",
                         "gate with fork endpoint should pass")
        # Gate with remote alias fails (checks upstream fetch URL)
        r_fail = validation_gate.run_pre_pr_gate(
            rpt, sha, "split", "feature")
        self.assertEqual(r_fail["gate"], "fail",
                         "gate with alias checks upstream (no ref)")

    def test_gate_cli_fork_endpoint(self):
        """Production CLI --remote with fork endpoint passes."""
        fork = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, fork, ignore_errors=True)
        subprocess.run(["git", "clone", "--bare", self.repo, fork],
                       check=True, capture_output=True)
        sha = get_head(self.repo)
        subprocess.run(
            ["git", "push", fork,
             f"{sha}:refs/heads/feature"],
            check=True, capture_output=True)
        rpt = write_report(self.repo, "PASS", sha)
        r = subprocess.run(
            ["python3", "-I",
             os.path.join(validation_gate.SCRIPT_DIR,
                          "validation_gate.py"),
             "--report", rpt,
             "--expected-sha", sha,
             "--remote", fork,
             "--branch", "feature"],
            capture_output=True, text=True, cwd=self.repo)
        self.assertEqual(r.returncode, 0, r.stderr)
        parsed = json.loads(r.stdout)
        self.assertEqual(parsed["gate"], "pass")

    def test_push_url_all_returns_configured(self):
        """git remote get-url --push --all -- returns all push URLs.

        Publish.md Step 3b uses --all to detect multi-push ambiguity.
        """
        bare = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, bare, ignore_errors=True)
        subprocess.run(["git", "remote", "add", "single-push", bare],
                       check=True, capture_output=True)
        # Single push URL — --all returns exactly one
        r = subprocess.run(
            ["git", "remote", "get-url", "--push", "--all", "--",
             "single-push"],
            capture_output=True, text=True, check=True)
        urls = [l for l in r.stdout.strip().splitlines() if l.strip()]
        self.assertEqual(len(urls), 1)
        self.assertEqual(urls[0], bare)

    def test_explicit_sha_push_pins_exact_commit(self):
        """Pushing pinned SHA-A sends A even when branch advanced to B."""
        bare = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, bare, ignore_errors=True)
        subprocess.run(["git", "clone", "--bare", self.repo, bare],
                       check=True, capture_output=True)
        subprocess.run(["git", "remote", "add", "pin-test", bare],
                       check=True, capture_output=True)
        sha_a = get_head(self.repo)
        # Advance branch to B
        with open("advance.txt", "w") as fh:
            fh.write("b\n")
        subprocess.run(["git", "add", "advance.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "advance"],
                       check=True, capture_output=True)
        sha_b = get_head(self.repo)
        self.assertNotEqual(sha_a, sha_b)
        # Push pinned A, not current B
        subprocess.run(
            ["git", "push", "--no-tags", "pin-test",
             f"{sha_a}:refs/heads/feature"],
            check=True, capture_output=True)
        # Remote has A
        r = subprocess.run(
            ["git", "ls-remote", "pin-test", "refs/heads/feature"],
            capture_output=True, text=True, check=True)
        self.assertEqual(r.stdout.split()[0], sha_a,
                         "pinned SHA must arrive, not advanced HEAD")

    def test_no_follow_tags_suppresses_annotated_tag(self):
        """--no-follow-tags prevents annotated tag from being pushed.

        Publish.md Step 5 uses --no-follow-tags --recurse-submodules=no.
        With push.followTags enabled, --no-follow-tags must suppress the
        tag; without it the tag would be pushed alongside the branch.
        """
        bare = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, bare, ignore_errors=True)
        subprocess.run(["git", "clone", "--bare", self.repo, bare],
                       check=True, capture_output=True)
        subprocess.run(["git", "remote", "add", "tag-test", bare],
                       check=True, capture_output=True)
        # Enable followTags — the default we must override
        subprocess.run(
            ["git", "config", "push.followTags", "true"],
            check=True, capture_output=True)
        subprocess.run(["git", "checkout", "-b", "feat-tag"],
                       check=True, capture_output=True)
        with open("tagged.txt", "w") as fh:
            fh.write("content\n")
        subprocess.run(["git", "add", "tagged.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "tagged commit"],
                       check=True, capture_output=True)
        sha = get_head(self.repo)
        # Create an annotated tag pointing at this commit
        subprocess.run(
            ["git", "tag", "-a", "v1.0.0", "-m", "release"],
            check=True, capture_output=True)
        # Push with --no-follow-tags — tag must NOT arrive
        subprocess.run(
            ["git", "push", "--no-follow-tags", "--recurse-submodules=no",
             "tag-test", f"{sha}:refs/heads/feat-tag"],
            check=True, capture_output=True)
        # Branch ref present
        r_branch = subprocess.run(
            ["git", "ls-remote", "tag-test", "refs/heads/feat-tag"],
            capture_output=True, text=True, check=True)
        self.assertEqual(r_branch.stdout.split()[0], sha)
        # Tag must NOT be present
        r_tags = subprocess.run(
            ["git", "ls-remote", "--tags", "tag-test"],
            capture_output=True, text=True)
        self.assertEqual(r_tags.stdout.strip(), "",
                         "annotated tag must not be pushed with --no-follow-tags")

    def test_multi_pushurl_all_returns_both(self):
        """--all with two configured pushurls returns both — stop condition.

        Publish.md Step 3b requires exactly one URL; two must stop.
        """
        bare1 = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, bare1, ignore_errors=True)
        bare2 = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, bare2, ignore_errors=True)
        subprocess.run(["git", "remote", "add", "multi", bare1],
                       check=True, capture_output=True)
        subprocess.run(
            ["git", "remote", "set-url", "--push", "multi", bare1],
            check=True, capture_output=True)
        subprocess.run(
            ["git", "remote", "set-url", "--push", "--add", "multi", bare2],
            check=True, capture_output=True)
        r = subprocess.run(
            ["git", "remote", "get-url", "--push", "--all", "--", "multi"],
            capture_output=True, text=True, check=True)
        urls = [ln for ln in r.stdout.strip().splitlines() if ln.strip()]
        self.assertEqual(len(urls), 2,
                         "two pushurls must both be returned by --all")
        self.assertIn(bare1, urls)
        self.assertIn(bare2, urls)

    def test_endpoint_rewrite_verification_fetch(self):
        """ls-remote --get-url detects url.*.insteadOf rewrites.

        Publish.md Step 3b probes fetch direction with ls-remote --get-url.
        """
        # Configure a rewrite rule
        subprocess.run(
            ["git", "config", "url.https://other.example.com/.insteadOf",
             "https://github.com/owner/repo"],
            check=True, capture_output=True)
        url = "https://github.com/owner/repo"
        r = subprocess.run(
            ["git", "ls-remote", "--get-url", "--", url],
            capture_output=True, text=True, check=True)
        resolved = r.stdout.strip()
        # The resolved URL should NOT match the original — rewrite happened
        self.assertNotEqual(resolved, url,
                            "rewrite should change the resolved URL")
        self.assertIn("other.example.com", resolved)

    def test_push_rewrite_enumeration_read_only(self):
        """Read-only pushInsteadOf enumeration detects push-direction rewrites.

        Publish.md Step 3b uses git config --get-regexp to enumerate
        pushInsteadOf rules and applies longest-prefix-match, without
        mutating repository config or refs.
        """
        # Snapshot config before — no pushInsteadOf rules initially
        cfg_before = subprocess.run(
            ["git", "config", "--local", "--list"],
            capture_output=True, text=True, check=True).stdout
        r_none = subprocess.run(
            ["git", "config", "--get-regexp",
             r"url\..*\.pushInsteadOf"],
            capture_output=True, text=True)
        self.assertEqual(r_none.returncode, 1,
                         "no pushInsteadOf rules initially")
        # Add a pushInsteadOf rule
        subprocess.run(
            ["git", "config",
             "url.https://redirect.example.com/.pushInsteadOf",
             "https://github.com/owner/"],
            check=True, capture_output=True)
        r_match = subprocess.run(
            ["git", "config", "--get-regexp",
             r"url\..*\.pushInsteadOf"],
            capture_output=True, text=True, check=True)
        # Verify the rule is detected and prefix matches endpoint
        endpoint = "https://github.com/owner/repo.git"
        for line in r_match.stdout.strip().splitlines():
            parts = line.split(None, 1)
            if len(parts) == 2 and endpoint.startswith(parts[1]):
                # Longest-prefix replacement: extract new prefix from key
                key = parts[0]  # url.https://redirect.example.com/.pushinsteadof
                new_prefix = key.split(".pushinsteadof")[0]
                new_prefix = new_prefix[len("url."):]  # https://redirect.example.com/
                rewritten = new_prefix + endpoint[len(parts[1]):]
                self.assertIn("redirect.example.com", rewritten,
                              "pushInsteadOf redirect must be detected")
                break
        else:
            self.fail("pushInsteadOf rule should match the endpoint")
        # Verify the enumeration itself did not mutate config
        # (the rule we set above is expected; no probe remote was created)
        cfg_after = subprocess.run(
            ["git", "config", "--local", "--list"],
            capture_output=True, text=True, check=True).stdout
        self.assertNotIn("__publish_verify__", cfg_after,
                         "no probe remote should exist in config")

    def test_push_to_explicit_url(self):
        """Push using explicit URL endpoint (not remote name) succeeds.

        Publish.md Step 5 uses {push-endpoint} URL directly.
        """
        bare = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, bare, ignore_errors=True)
        subprocess.run(["git", "clone", "--bare", self.repo, bare],
                       check=True, capture_output=True)
        subprocess.run(["git", "checkout", "-b", "url-push"],
                       check=True, capture_output=True)
        with open("url-push.txt", "w") as fh:
            fh.write("via url\n")
        subprocess.run(["git", "add", "url-push.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "url push test"],
                       check=True, capture_output=True)
        sha = get_head(self.repo)
        # Push using bare path as URL endpoint, not a named remote
        subprocess.run(
            ["git", "push", "--no-follow-tags", "--recurse-submodules=no",
             bare, f"{sha}:refs/heads/url-push"],
            check=True, capture_output=True)
        r = subprocess.run(
            ["git", "ls-remote", bare, "refs/heads/url-push"],
            capture_output=True, text=True, check=True)
        self.assertEqual(r.stdout.split()[0], sha,
                         "push via explicit URL must deliver the SHA")


class TestResolveRemotesMechanisms(unittest.TestCase):
    """Test resolve-remotes topology resolution with patched inputs.

    Patches both _remote_records (Git remote data) and
    _github_repo_metadata (GitHub API) to exercise the resolver's
    topology logic without network or URL-rewrite side effects. No
    network calls — both functions are mocked.
    """

    _publish_mod = None

    @classmethod
    def setUpClass(cls):
        """Import publish module once from the shared scripts directory."""
        shared_scripts = os.path.realpath(os.path.join(
            os.path.dirname(validation_gate.SCRIPT_DIR),
            "..", "_shared", "scripts"))
        if shared_scripts not in sys.path:
            sys.path.insert(0, shared_scripts)
        from importlib import import_module
        cls._publish_mod = import_module("publish")

    @staticmethod
    def _make_metadata(name_with_owner, is_fork=False, parent=None):
        """Build a stubbed GitHub repo metadata dict."""
        m = {"nameWithOwner": name_with_owner, "isFork": is_fork}
        if parent:
            m["parent"] = {"nameWithOwner": parent}
        return m

    @staticmethod
    def _make_record(name, fetch_repo, push_repos=None,
                     fetch_url=None, push_urls=None):
        """Build a stubbed _remote_records entry."""
        if push_repos is None:
            push_repos = [fetch_repo]
        if fetch_url is None:
            fetch_url = f"https://github.com/{fetch_repo}.git"
        if push_urls is None:
            push_urls = [f"https://github.com/{r}.git"
                         for r in push_repos]
        return {
            "name": name,
            "fetch_url": fetch_url,
            "fetch_repo": fetch_repo,
            "push_urls": push_urls,
            "push_repos": push_repos,
        }

    def _run_resolver(self, records, meta, configured_remote=""):
        """Run resolve-remotes with patched records and metadata."""
        publish = self._publish_mod
        with mock.patch.object(publish, "_remote_records",
                               return_value=records), \
             mock.patch.object(publish, "_github_repo_metadata",
                               side_effect=lambda repo: meta[repo]):
            captured = StringIO()
            with mock.patch("sys.stdout", captured):
                ns = argparse.Namespace(
                    configured_remote=configured_remote)
                rc = publish.cmd_resolve_remotes(ns)
        return rc, captured.getvalue()

    def test_direct_clone_single_remote(self):
        """Direct clone resolves when origin is non-fork upstream."""
        records = [self._make_record("origin", "org/project")]
        meta = {"org/project": self._make_metadata("org/project")}

        rc, output = self._run_resolver(records, meta)

        self.assertEqual(rc, 0)
        result = json.loads(output)
        self.assertEqual(result["upstream_repo"], "org/project")
        self.assertEqual(result["push_repo"], "org/project")
        self.assertEqual(result["push_remote"], "origin")
        self.assertFalse(result["cross_repository"])
        self.assertEqual(result["fork_owner"], "")

    def test_fork_split_remote(self):
        """Fork topology: upstream fetch, fork push on same remote."""
        records = [self._make_record(
            "origin", "upstream/project",
            push_repos=["myfork/project"])]
        meta = {
            "upstream/project": self._make_metadata("upstream/project"),
            "myfork/project": self._make_metadata(
                "myfork/project", is_fork=True,
                parent="upstream/project"),
        }

        rc, output = self._run_resolver(records, meta)

        self.assertEqual(rc, 0)
        result = json.loads(output)
        self.assertEqual(result["upstream_repo"], "upstream/project")
        self.assertEqual(result["push_repo"], "myfork/project")
        self.assertEqual(result["push_remote"], "origin")
        self.assertTrue(result["cross_repository"])
        self.assertEqual(result["fork_owner"], "myfork")

    def test_named_fork_remote(self):
        """Named fork remote: separate origin and fork remotes."""
        records = [
            self._make_record("upstream", "upstream/project"),
            self._make_record("fork", "dev/project"),
        ]
        meta = {
            "upstream/project": self._make_metadata("upstream/project"),
            "dev/project": self._make_metadata(
                "dev/project", is_fork=True,
                parent="upstream/project"),
        }

        rc, output = self._run_resolver(records, meta)

        self.assertEqual(rc, 0)
        result = json.loads(output)
        self.assertEqual(result["upstream_repo"], "upstream/project")
        self.assertEqual(result["push_repo"], "dev/project")
        self.assertEqual(result["push_remote"], "fork")
        self.assertTrue(result["cross_repository"])
        self.assertEqual(result["fork_owner"], "dev")

    def test_ambiguous_topology_stops(self):
        """Ambiguous topology (two non-fork repos) causes resolver failure."""
        records = [
            self._make_record("r1", "org1/project"),
            self._make_record("r2", "org2/project"),
        ]
        meta = {
            "org1/project": self._make_metadata("org1/project"),
            "org2/project": self._make_metadata("org2/project"),
        }
        publish = self._publish_mod
        with mock.patch.object(publish, "_remote_records",
                               return_value=records), \
             mock.patch.object(publish, "_github_repo_metadata",
                               side_effect=lambda repo: meta[repo]):
            with self.assertRaises(SystemExit) as cm:
                ns = argparse.Namespace(configured_remote="")
                publish.cmd_resolve_remotes(ns)
        self.assertNotEqual(cm.exception.code, 0,
                            "ambiguous topology must fail")


class TestRespondPushHandoff(unittest.TestCase):
    """Test initial-publish to respond-fix push handoff.

    Exercises: explicit SHA:ref initial publish sets no tracking;
    bare push fails; explicit SHA:ref respond push succeeds and
    updates only the target branch.
    """

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.orig_dir = os.getcwd()
        # Create bare remote
        self.remote = os.path.join(self.d, "remote.git")
        subprocess.run(["git", "init", "--bare", self.remote],
                       check=True, capture_output=True)
        # Create working repo
        self.work = os.path.join(self.d, "work")
        subprocess.run(["git", "init", self.work],
                       check=True, capture_output=True)
        os.chdir(self.work)
        for key, val in [("user.email", "t@t"), ("user.name", "T"),
                         ("push.default", "simple")]:
            subprocess.run(["git", "config", key, val],
                           check=True, capture_output=True)
        with open("file.txt", "w") as f:
            f.write("content\n")
        subprocess.run(["git", "add", "file.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"],
                       check=True, capture_output=True)
        subprocess.run(["git", "checkout", "-b", "feature-branch"],
                       check=True, capture_output=True)
        with open("feat.txt", "w") as f:
            f.write("feature\n")
        subprocess.run(["git", "add", "feat.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "feature"],
                       check=True, capture_output=True)
        self.sha_initial = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True,
            check=True).stdout.strip()
        subprocess.run(["git", "remote", "add", "origin", self.remote],
                       check=True, capture_output=True)

    def tearDown(self):
        os.chdir(self.orig_dir)
        shutil.rmtree(self.d, ignore_errors=True)

    def test_initial_publish_no_tracking(self):
        """Explicit SHA:ref push does not set upstream tracking."""
        subprocess.run(
            ["git", "push", "--no-follow-tags", "--recurse-submodules=no",
             "--", self.remote,
             f"{self.sha_initial}:refs/heads/feature-branch"],
            check=True, capture_output=True)
        # Verify no tracking
        r = subprocess.run(
            ["git", "config", "branch.feature-branch.remote"],
            capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0,
                            "explicit SHA:ref push must not set tracking")

    def test_bare_push_fails_without_tracking(self):
        """Bare git push fails when no tracking is configured."""
        # Initial publish
        subprocess.run(
            ["git", "push", "--no-follow-tags", "--recurse-submodules=no",
             "--", self.remote,
             f"{self.sha_initial}:refs/heads/feature-branch"],
            check=True, capture_output=True)
        # Make a fix commit
        with open("feat.txt", "a") as f:
            f.write("fix\n")
        subprocess.run(["git", "add", "feat.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "fix review"],
                       check=True, capture_output=True)
        # Bare push should fail
        r = subprocess.run(["git", "push"],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0,
                            "bare push must fail without tracking")

    def test_explicit_respond_push_succeeds(self):
        """Explicit SHA:ref push (respond fix) succeeds and updates ref."""
        # Initial publish
        subprocess.run(
            ["git", "push", "--no-follow-tags", "--recurse-submodules=no",
             "--", self.remote,
             f"{self.sha_initial}:refs/heads/feature-branch"],
            check=True, capture_output=True)
        # Make a fix commit
        with open("feat.txt", "a") as f:
            f.write("fix\n")
        subprocess.run(["git", "add", "feat.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "fix review"],
                       check=True, capture_output=True)
        sha_fix = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True,
            check=True).stdout.strip()
        # Explicit SHA:ref push (what fixed respond Step 5 does)
        subprocess.run(
            ["git", "push", "--no-follow-tags", "--recurse-submodules=no",
             "--", self.remote,
             f"{sha_fix}:refs/heads/feature-branch"],
            check=True, capture_output=True)
        # Verify remote has the fix commit
        r = subprocess.run(
            ["git", "ls-remote", self.remote, "refs/heads/feature-branch"],
            capture_output=True, text=True, check=True)
        self.assertEqual(r.stdout.split()[0], sha_fix,
                         "respond push must update the remote branch")

    def test_respond_push_does_not_set_tracking(self):
        """Respond explicit push also does not set tracking."""
        subprocess.run(
            ["git", "push", "--no-follow-tags", "--recurse-submodules=no",
             "--", self.remote,
             f"{self.sha_initial}:refs/heads/feature-branch"],
            check=True, capture_output=True)
        with open("feat.txt", "a") as f:
            f.write("fix\n")
        subprocess.run(["git", "add", "feat.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "fix"],
                       check=True, capture_output=True)
        sha_fix = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True,
            check=True).stdout.strip()
        subprocess.run(
            ["git", "push", "--no-follow-tags", "--recurse-submodules=no",
             "--", self.remote,
             f"{sha_fix}:refs/heads/feature-branch"],
            check=True, capture_output=True)
        r = subprocess.run(
            ["git", "config", "branch.feature-branch.remote"],
            capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0,
                            "explicit push must not set tracking")

    def test_other_branch_untouched(self):
        """Respond push only updates the target branch, not others."""
        # Push initial to feature-branch
        subprocess.run(
            ["git", "push", "--no-follow-tags", "--recurse-submodules=no",
             "--", self.remote,
             f"{self.sha_initial}:refs/heads/feature-branch"],
            check=True, capture_output=True)
        # Also push to another-branch
        subprocess.run(
            ["git", "push", "--no-follow-tags", "--recurse-submodules=no",
             "--", self.remote,
             f"{self.sha_initial}:refs/heads/other-branch"],
            check=True, capture_output=True)
        # Make a fix commit
        with open("feat.txt", "a") as f:
            f.write("fix\n")
        subprocess.run(["git", "add", "feat.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "fix"],
                       check=True, capture_output=True)
        sha_fix = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True,
            check=True).stdout.strip()
        # Push fix only to feature-branch
        subprocess.run(
            ["git", "push", "--no-follow-tags", "--recurse-submodules=no",
             "--", self.remote,
             f"{sha_fix}:refs/heads/feature-branch"],
            check=True, capture_output=True)
        # Verify other-branch is unchanged
        r_other = subprocess.run(
            ["git", "ls-remote", self.remote, "refs/heads/other-branch"],
            capture_output=True, text=True, check=True)
        self.assertEqual(r_other.stdout.split()[0], self.sha_initial,
                         "other branch must remain at initial SHA")
        # feature-branch is updated
        r_feat = subprocess.run(
            ["git", "ls-remote", self.remote, "refs/heads/feature-branch"],
            capture_output=True, text=True, check=True)
        self.assertEqual(r_feat.stdout.split()[0], sha_fix)

    def test_bare_push_fails_with_auto_setup_remote_off(self):
        """Bare push fails with push.autoSetupRemote=false (default).

        Verifies that the lack of tracking after explicit SHA:ref
        initial publish causes bare push to fail with the expected
        'no upstream branch' error, even with autoSetupRemote
        explicitly disabled.
        """
        subprocess.run(
            ["git", "config", "push.autoSetupRemote", "false"],
            check=True, capture_output=True)
        # Initial publish via explicit SHA:ref
        subprocess.run(
            ["git", "push", "--no-follow-tags", "--recurse-submodules=no",
             "--", self.remote,
             f"{self.sha_initial}:refs/heads/feature-branch"],
            check=True, capture_output=True)
        # Make fix commit
        with open("feat.txt", "a") as f:
            f.write("auto-fix\n")
        subprocess.run(["git", "add", "feat.txt"],
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "auto fix"],
                       check=True, capture_output=True)
        sha_fix = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True,
            check=True).stdout.strip()
        # Bare push must fail — no tracking set
        r_push = subprocess.run(["git", "push"],
                                capture_output=True, text=True)
        self.assertNotEqual(r_push.returncode, 0,
                            "bare push must fail with autoSetupRemote=false")
        self.assertIn("no upstream", r_push.stderr.lower(),
                      "error should mention missing upstream")


class TestImplementResolvePublish(unittest.TestCase):
    """Test implement-specific resolve_publish.py with real Git config.

    Uses real disposable repos with GitHub SSH URLs. Mocks only
    _gh_repo_metadata (network access). Exercises the production
    resolve_publish.py consumer paths.
    """

    def setUp(self):
        self.repo = make_temp_repo()
        self.orig_dir = os.getcwd()
        os.chdir(self.repo)

    def tearDown(self):
        os.chdir(self.orig_dir)
        shutil.rmtree(self.repo, ignore_errors=True)

    def _remove_default_origin(self):
        subprocess.run(["git", "remote", "remove", "origin"],
                       capture_output=True)

    def _run_resolve_fork_only(self, expected_upstream="", meta=None):
        """Run _try_fork_only with mocked GitHub metadata.

        Tests the fork-only path directly. For shared resolver
        delegation, the split and direct tests verify _try_fork_only
        returns None and then exercise the shared resolver separately.
        """
        import resolve_publish
        with mock.patch.object(resolve_publish, "_gh_repo_metadata",
                               side_effect=lambda r: meta[r]):
            result = resolve_publish._try_fork_only(expected_upstream)
        return result

    @staticmethod
    def _make_meta(name, is_fork=False, parent=None):
        m = {"nameWithOwner": name, "isFork": is_fork}
        if parent:
            m["parent"] = {"nameWithOwner": parent}
        return m

    def test_fork_only_origin_resolves(self):
        """Single fork origin with expected upstream resolves."""
        self._remove_default_origin()
        subprocess.run(
            ["git", "remote", "add", "origin",
             "git@github.com:contributor/project.git"],
            check=True, capture_output=True)
        meta = {
            "contributor/project": self._make_meta(
                "contributor/project", is_fork=True,
                parent="upstream/project"),
        }
        result = self._run_resolve_fork_only(
            expected_upstream="upstream/project", meta=meta)
        self.assertIsNotNone(result, "fork-only must succeed")
        self.assertEqual(result["upstream_repo"], "upstream/project")
        self.assertEqual(result["push_repo"], "contributor/project")
        self.assertTrue(result["cross_repository"])
        self.assertEqual(result["upstream_remote"], "")

    def test_fork_only_without_expected_upstream_fails(self):
        """Fork-only without --expected-upstream stops."""
        self._remove_default_origin()
        subprocess.run(
            ["git", "remote", "add", "origin",
             "git@github.com:dev/repo.git"],
            check=True, capture_output=True)
        meta = {
            "dev/repo": self._make_meta(
                "dev/repo", is_fork=True, parent="org/repo"),
        }
        with self.assertRaises(SystemExit) as cm:
            self._run_resolve_fork_only(expected_upstream="", meta=meta)
        self.assertNotEqual(cm.exception.code, 0)

    def test_fork_only_wrong_expected_upstream_fails(self):
        """Fork-only with mismatched --expected-upstream stops."""
        self._remove_default_origin()
        subprocess.run(
            ["git", "remote", "add", "origin",
             "git@github.com:dev/repo.git"],
            check=True, capture_output=True)
        meta = {
            "dev/repo": self._make_meta(
                "dev/repo", is_fork=True, parent="org/repo"),
        }
        with self.assertRaises(SystemExit) as cm:
            self._run_resolve_fork_only(
                expected_upstream="other/repo", meta=meta)
        self.assertNotEqual(cm.exception.code, 0)

    def test_fork_only_missing_parent_fails(self):
        """Fork with no parent metadata stops."""
        self._remove_default_origin()
        subprocess.run(
            ["git", "remote", "add", "origin",
             "git@github.com:dev/repo.git"],
            check=True, capture_output=True)
        meta = {
            "dev/repo": self._make_meta(
                "dev/repo", is_fork=True, parent=None),
        }
        with self.assertRaises(SystemExit) as cm:
            self._run_resolve_fork_only(
                expected_upstream="org/repo", meta=meta)
        self.assertNotEqual(cm.exception.code, 0)

    def test_split_origin_delegates_to_shared(self):
        """Split fetch upstream / push fork: fork-only returns None,
        shared resolver handles the topology correctly."""
        self._remove_default_origin()
        subprocess.run(
            ["git", "remote", "add", "origin",
             "git@github.com:upstream/project.git"],
            check=True, capture_output=True)
        subprocess.run(
            ["git", "remote", "set-url", "--push", "origin",
             "git@github.com:contributor/project.git"],
            check=True, capture_output=True)
        meta = {
            "upstream/project": self._make_meta("upstream/project"),
            "contributor/project": self._make_meta(
                "contributor/project", is_fork=True,
                parent="upstream/project"),
        }
        # Fork-only path returns None (different fetch/push identity)
        import resolve_publish
        with mock.patch.object(resolve_publish, "_gh_repo_metadata",
                               side_effect=lambda r: meta[r]):
            result = resolve_publish._try_fork_only("")
        self.assertIsNone(result, "split remote must delegate")
        # Shared resolver handles it (tested via shared resolver tests)
        shared_scripts = os.path.realpath(os.path.join(
            os.path.dirname(validation_gate.SCRIPT_DIR),
            "..", "_shared", "scripts"))
        if shared_scripts not in sys.path:
            sys.path.insert(0, shared_scripts)
        import publish
        with mock.patch.object(publish, "_github_repo_metadata",
                               side_effect=lambda r: meta[r]):
            captured = StringIO()
            with mock.patch("sys.stdout", captured):
                ns = argparse.Namespace(configured_remote="")
                rc = publish.cmd_resolve_remotes(ns)
        self.assertEqual(rc, 0, "shared resolver must handle split")
        shared_result = json.loads(captured.getvalue())
        self.assertEqual(shared_result["upstream_repo"], "upstream/project")
        self.assertEqual(shared_result["push_repo"], "contributor/project")
        self.assertTrue(shared_result["cross_repository"])
        self.assertEqual(shared_result["upstream_remote"], "origin")

    def test_direct_clone_delegates_to_shared(self):
        """Non-fork direct clone: fork-only returns None, shared works."""
        self._remove_default_origin()
        subprocess.run(
            ["git", "remote", "add", "origin",
             "git@github.com:org/project.git"],
            check=True, capture_output=True)
        meta = {
            "org/project": self._make_meta("org/project"),
        }
        import resolve_publish
        with mock.patch.object(resolve_publish, "_gh_repo_metadata",
                               side_effect=lambda r: meta[r]):
            result = resolve_publish._try_fork_only("")
        self.assertIsNone(result, "direct clone must delegate")

    def test_multi_fetch_url_delegates(self):
        """Multiple fetch URLs delegate to shared resolver (not hard fail)."""
        self._remove_default_origin()
        subprocess.run(
            ["git", "remote", "add", "origin",
             "git@github.com:dev/repo.git"],
            check=True, capture_output=True)
        subprocess.run(
            ["git", "remote", "set-url", "--add", "origin",
             "git@github.com:dev/other.git"],
            check=True, capture_output=True)
        meta = {
            "dev/repo": self._make_meta(
                "dev/repo", is_fork=True, parent="org/repo"),
            "dev/other": self._make_meta("dev/other"),
        }
        # Should not hard-fail; delegates to shared which may fail
        # for its own reasons (ambiguous), but not fork-only error
        import resolve_publish
        with mock.patch.object(resolve_publish, "_gh_repo_metadata",
                               side_effect=lambda r: meta.get(r, {})):
            result = resolve_publish._try_fork_only("org/repo")
        self.assertIsNone(result, "multi-fetch must delegate")


class TestResolvePublishMetadataArgv(unittest.TestCase):
    """Verify _gh_repo_metadata uses correct gh CLI argv and handles results."""

    def test_metadata_argv_uses_https_url_no_hostname_flag(self):
        """_gh_repo_metadata must use HTTPS positional URL, no --hostname."""
        import resolve_publish
        captured_cmd = []

        def _capture_run(cmd, **kwargs):
            captured_cmd.append(list(cmd))
            return subprocess.CompletedProcess(
                cmd, 0,
                stdout='{"nameWithOwner":"org/repo","isFork":false,"parent":null}',
                stderr="")

        with mock.patch("subprocess.run", side_effect=_capture_run):
            result = resolve_publish._gh_repo_metadata("org/repo")

        self.assertEqual(len(captured_cmd), 1)
        argv = captured_cmd[0]
        # Must use HTTPS github.com URL as positional arg
        self.assertIn("https://github.com/org/repo", argv)
        # Must NOT use --hostname (unsupported flag)
        self.assertNotIn("--hostname", argv)
        # Must request JSON fields
        self.assertIn("--json", argv)
        self.assertIn("nameWithOwner,isFork,parent", argv)
        # Result must be a dict
        self.assertIsInstance(result, dict)

    def test_metadata_rejects_non_dict_response(self):
        """_gh_repo_metadata must reject non-object JSON responses."""
        import resolve_publish

        def _return_array(cmd, **kwargs):
            return subprocess.CompletedProcess(
                cmd, 0, stdout='[{"nameWithOwner":"org/repo"}]', stderr="")

        with mock.patch("subprocess.run", side_effect=_return_array):
            with self.assertRaises(SystemExit):
                resolve_publish._gh_repo_metadata("org/repo")

    def test_metadata_rejects_non_json(self):
        """_gh_repo_metadata must reject non-JSON stdout."""
        import resolve_publish

        def _return_help(cmd, **kwargs):
            return subprocess.CompletedProcess(
                cmd, 0, stdout="Display the description...\n", stderr="")

        with mock.patch("subprocess.run", side_effect=_return_help):
            with self.assertRaises(SystemExit):
                resolve_publish._gh_repo_metadata("org/repo")


class TestRespondStagedGuard(unittest.TestCase):
    """Test respond Step 5 staged-change guard with real disposable repos.

    Uses documented git diff --cached --quiet exit-status check,
    literal pathspec staging, write-tree/rev-list parent+tree proof.
    All commands run via subprocess with cwd, no os.chdir.
    """

    def setUp(self):
        self.repo = make_temp_repo()

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def _git(self, *args, **kw):
        kw.setdefault("cwd", self.repo)
        kw.setdefault("capture_output", True)
        kw.setdefault("text", True)
        return subprocess.run(["git"] + list(args), **kw)

    def test_staged_change_blocks_pre_edit(self):
        """Pre-existing staged change: --quiet exits 1, bytes preserved."""
        head_before = get_head(self.repo)
        # Stage an unrelated file, then edit worktree differently
        path = os.path.join(self.repo, "unrelated.txt")
        with open(path, "w") as f:
            f.write("staged work\n")
        self._git("add", "unrelated.txt", check=True)
        # Capture staged blob hash
        staged_entry = self._git("ls-files", "-s", "unrelated.txt",
                                 check=True).stdout.strip()
        staged_blob = staged_entry.split()[1]
        # Edit worktree to differ from index
        with open(path, "w") as f:
            f.write("unstaged edit\n")
        # Documented guard check
        r = self._git("diff", "--cached", "--quiet", "--no-ext-diff",
                       "--ignore-submodules=none", "HEAD", "--")
        self.assertEqual(r.returncode, 1, "staged change must exit 1")
        # Verify index blob unchanged
        after_entry = self._git("ls-files", "-s", "unrelated.txt",
                                check=True).stdout.strip()
        self.assertEqual(after_entry.split()[1], staged_blob,
                         "staged blob must be preserved")
        # Verify worktree bytes unchanged
        with open(path) as f:
            self.assertEqual(f.read(), "unstaged edit\n")
        self.assertEqual(get_head(self.repo), head_before)

    def test_clean_bracket_path_commit_with_tree_proof(self):
        """Clean index + [bracket] filename: tree/parent/changed-paths."""
        base_sha = get_head(self.repo)
        # Confirm clean
        r = self._git("diff", "--cached", "--quiet", "--no-ext-diff",
                       "--ignore-submodules=none", "HEAD", "--")
        self.assertEqual(r.returncode, 0)
        # Stage literal bracket filename
        fname = "[fix].txt"
        with open(os.path.join(self.repo, fname), "w") as f:
            f.write("review fix\n")
        env = {**os.environ, "GIT_LITERAL_PATHSPECS": "1"}
        self._git("add", "--", fname, check=True,
                  env=env, text=False)
        # Capture approved tree
        approved_tree = self._git("write-tree", check=True).stdout.strip()
        # Derive changed paths from base→tree (documented command)
        r_paths = self._git(
            "diff", "--no-ext-diff", "--no-textconv",
            "--ignore-submodules=none", "--no-renames",
            "--name-only", "-z", base_sha, approved_tree, "--",
            check=True)
        paths = [p for p in r_paths.stdout.split("\0") if p]
        self.assertEqual(paths, [fname])
        # Pre-commit recheck: branch, HEAD, tree
        self.assertEqual(
            self._git("write-tree", check=True).stdout.strip(),
            approved_tree, "tree must not drift before commit")
        # Commit with --only
        self._git("commit", "--only", "-m", "fix: review",
                  "--", fname, check=True, env=env)
        candidate = get_head(self.repo)
        # Single parent = base
        parts = self._git("rev-list", "--parents", "-n", "1",
                          candidate, check=True).stdout.strip().split()
        self.assertEqual(len(parts), 2)
        self.assertEqual(parts[1], base_sha)
        # Tree = approved tree
        actual = self._git("rev-parse", f"{candidate}^{{tree}}",
                           check=True).stdout.strip()
        self.assertEqual(actual, approved_tree)

    def test_mismatched_candidate_tree_detected(self):
        """Candidate with different content has different tree from approved."""
        base_sha = get_head(self.repo)
        # Stage version A and capture approved tree
        with open(os.path.join(self.repo, "fix.txt"), "w") as f:
            f.write("version A\n")
        self._git("add", "--", "fix.txt", check=True)
        approved_tree = self._git("write-tree", check=True).stdout.strip()
        self._git("commit", "--only", "-m", "A", "--", "fix.txt",
                  check=True)
        sha_a = get_head(self.repo)
        # Amend with version B (creates different tree)
        with open(os.path.join(self.repo, "fix.txt"), "w") as f:
            f.write("version B\n")
        self._git("add", "--", "fix.txt", check=True)
        self._git("commit", "--amend", "--no-edit", check=True)
        sha_b = get_head(self.repo)
        tree_b = self._git("rev-parse", f"{sha_b}^{{tree}}",
                           check=True).stdout.strip()
        self.assertNotEqual(tree_b, approved_tree,
                            "different content must produce different tree")

    def test_prior_commit_detected_by_parent(self):
        """Prior unapproved commit: parent != bound PR SHA."""
        bound_pr_sha = get_head(self.repo)
        with open(os.path.join(self.repo, "prior.txt"), "w") as f:
            f.write("prior\n")
        self._git("add", "prior.txt", check=True)
        self._git("commit", "-m", "prior", check=True)
        self.assertNotEqual(get_head(self.repo), bound_pr_sha)
        with open(os.path.join(self.repo, "fix.txt"), "w") as f:
            f.write("fix\n")
        self._git("add", "fix.txt", check=True)
        self._git("commit", "-m", "fix", check=True)
        candidate = get_head(self.repo)
        parent = self._git("rev-list", "--parents", "-n", "1",
                           candidate, check=True).stdout.strip().split()[1]
        self.assertNotEqual(parent, bound_pr_sha)


class TestSSHURIResolverCLI(unittest.TestCase):
    """Test resolve_publish.py via subprocess CLI with gh fixture.

    Runs the actual installed script as a subprocess with real Git
    remote config. A temporary executable 'gh' fixture in isolated
    PATH validates argv and returns synthetic JSON for known repos.
    No in-process mocking of metadata helpers or subprocess.
    """

    RESOLVE_SCRIPT = os.path.join(validation_gate.SCRIPT_DIR,
                                  "resolve_publish.py")
    # Shared script used by the resolver's fallback subprocess call
    SHARED_SCRIPT = os.path.realpath(os.path.join(
        validation_gate.SCRIPT_DIR, "..", "..", "_shared",
        "scripts", "publish.py"))

    def setUp(self):
        self.repo = make_temp_repo()
        self.fixture_dir = tempfile.mkdtemp()
        # Create gh fixture script
        self._create_gh_fixture()

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)
        shutil.rmtree(self.fixture_dir, ignore_errors=True)

    def _create_gh_fixture(self, meta=None):
        """Write a temporary 'gh' script that validates argv and returns JSON."""
        if meta is None:
            meta = {}
        gh_path = os.path.join(self.fixture_dir, "gh")
        # Encode metadata as JSON for the fixture script
        meta_json = json.dumps(meta)
        with open(gh_path, "w") as f:
            f.write(f"""#!/usr/bin/env python3
import sys, json
meta = json.loads('''{meta_json}''')
# Validate: must be "repo view <url-or-repo> --json ..."
if len(sys.argv) < 5 or sys.argv[1] != "repo" or sys.argv[2] != "view":
    print("unexpected gh argv", file=sys.stderr)
    sys.exit(1)
repo_arg = sys.argv[3]
# Extract owner/repo from positional URL or bare name
if repo_arg.startswith("https://github.com/"):
    parts = repo_arg.replace("https://github.com/", "").strip("/").split("/")
    repo_key = "/".join(parts[:2]) if len(parts) >= 2 else ""
else:
    repo_key = repo_arg
if repo_key in meta:
    print(json.dumps(meta[repo_key]))
else:
    print(f"Could not resolve repository: {{repo_key}}", file=sys.stderr)
    sys.exit(1)
""")
        os.chmod(gh_path, 0o755)

    def _run_resolver(self, expected_upstream="", meta=None):
        """Run the resolver CLI with the gh fixture in PATH."""
        self._create_gh_fixture(meta or {})
        env = {
            "PATH": self.fixture_dir + ":" + os.environ.get("PATH", ""),
            "HOME": os.environ.get("HOME", "/tmp"),
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        cmd = [sys.executable, "-I", self.RESOLVE_SCRIPT]
        if expected_upstream:
            cmd += ["--expected-upstream", expected_upstream]
        return subprocess.run(cmd, capture_output=True, text=True,
                              cwd=self.repo, env=env, timeout=15)

    def _remove_default_origin(self):
        subprocess.run(["git", "-C", self.repo, "remote", "remove",
                         "origin"], capture_output=True)

    def test_ssh_uri_fork_only(self):
        """ssh:// fork origin via full CLI with gh fixture."""
        self._remove_default_origin()
        subprocess.run(
            ["git", "-C", self.repo, "remote", "add", "origin",
             "ssh://git@github.com/contributor/project.git"],
            check=True, capture_output=True)
        meta = {
            "contributor/project": {
                "nameWithOwner": "contributor/project",
                "isFork": True,
                "parent": {"nameWithOwner": "upstream/project"}},
        }
        r = self._run_resolver("upstream/project", meta)
        self.assertEqual(r.returncode, 0, r.stderr)
        result = json.loads(r.stdout)
        self.assertEqual(result["upstream_repo"], "upstream/project")
        self.assertEqual(result["push_repo"], "contributor/project")
        self.assertTrue(result["cross_repository"])

    def test_scp_fork_via_cli(self):
        """git@github.com: SCP-like fork via full CLI."""
        self._remove_default_origin()
        subprocess.run(
            ["git", "-C", self.repo, "remote", "add", "origin",
             "git@github.com:dev/repo.git"],
            check=True, capture_output=True)
        meta = {
            "dev/repo": {"nameWithOwner": "dev/repo", "isFork": True,
                         "parent": {"nameWithOwner": "org/repo"}},
        }
        r = self._run_resolver("org/repo", meta)
        self.assertEqual(r.returncode, 0, r.stderr)
        result = json.loads(r.stdout)
        self.assertEqual(result["upstream_repo"], "org/repo")

    def test_ssh_uri_direct_delegates_via_cli(self):
        """ssh:// direct clone delegates to shared resolver via CLI."""
        self._remove_default_origin()
        subprocess.run(
            ["git", "-C", self.repo, "remote", "add", "origin",
             "ssh://git@github.com/org/project.git"],
            check=True, capture_output=True)
        meta = {
            "org/project": {"nameWithOwner": "org/project",
                            "isFork": False, "parent": None},
        }
        r = self._run_resolver(meta=meta)
        self.assertEqual(r.returncode, 0, r.stderr)
        result = json.loads(r.stdout)
        self.assertEqual(result["upstream_remote"], "origin")
        self.assertFalse(result["cross_repository"])

    def test_mixed_scp_fetch_ssh_push_fork(self):
        """SCP fetch + ssh:// pushurl, same repo → fork resolved."""
        self._remove_default_origin()
        subprocess.run(
            ["git", "-C", self.repo, "remote", "add", "origin",
             "git@github.com:dev/repo.git"],
            check=True, capture_output=True)
        subprocess.run(
            ["git", "-C", self.repo, "remote", "set-url", "--push",
             "origin", "ssh://git@github.com/dev/repo.git"],
            check=True, capture_output=True)
        meta = {
            "dev/repo": {"nameWithOwner": "dev/repo", "isFork": True,
                         "parent": {"nameWithOwner": "org/repo"}},
        }
        r = self._run_resolver("org/repo", meta)
        self.assertEqual(r.returncode, 0, r.stderr)
        result = json.loads(r.stdout)
        self.assertEqual(result["push_repo"], "dev/repo")

    def test_https_credential_fetch_rejected_no_leak(self):
        """HTTPS origin with fake credentials: rejected, no leak."""
        self._remove_default_origin()
        subprocess.run(
            ["git", "-C", self.repo, "remote", "add", "origin",
             "https://fakeuser:fakepass@github.com/dev/repo.git"],
            check=True, capture_output=True)
        meta = {}
        r = self._run_resolver("org/repo", meta)
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("fakeuser", r.stdout + r.stderr)
        self.assertNotIn("fakepass", r.stdout + r.stderr)

    def test_ssh_password_push_url_rejected(self):
        """SSH pushurl with password rejected, no leak."""
        self._remove_default_origin()
        subprocess.run(
            ["git", "-C", self.repo, "remote", "add", "origin",
             "git@github.com:dev/repo.git"],
            check=True, capture_output=True)
        subprocess.run(
            ["git", "-C", self.repo, "remote", "set-url", "--push",
             "origin", "ssh://user:fakepass@github.com/dev/repo.git"],
            check=True, capture_output=True)
        meta = {}
        r = self._run_resolver("org/repo", meta)
        # Different fetch/push identities → delegates; shared may fail
        # but no credentials should leak
        self.assertNotIn("fakepass", r.stdout + r.stderr)

    def test_malformed_ssh_port_no_traceback(self):
        """Malformed SSH URI port does not cause traceback."""
        import resolve_publish
        # This would throw ValueError if port accessed outside try
        result = resolve_publish._is_github_ssh(
            "ssh://git@github.com:abc/o/r.git")
        self.assertFalse(result, "malformed port must return False")

    def test_ssh_predicate_rejects_extras(self):
        """SSH predicate rejects port, query, fragment."""
        import resolve_publish
        for url in [
            "ssh://git@github.com:2222/o/r.git",
            "ssh://git@github.com/o/r.git?foo=bar",
            "ssh://git@github.com/o/r.git#frag",
        ]:
            self.assertFalse(resolve_publish._is_github_ssh(url),
                             f"must reject: {url}")

    def test_credential_helpers_reject(self):
        """Credential-bearing URLs rejected by _url_has_credentials."""
        import resolve_publish
        for url, desc in [
            ("ssh://user:pass@github.com/o/r.git", "SSH password"),
            ("https://tok:x@github.com/o/r.git", "HTTPS userinfo"),
            ("ssh://admin@github.com/o/r.git", "non-git SSH user"),
        ]:
            self.assertTrue(resolve_publish._url_has_credentials(url),
                            f"must reject {desc}")


if __name__ == "__main__":
    unittest.main()
