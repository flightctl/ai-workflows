"""Tests for share_session.py, using a temporary home folder per test."""

import contextlib
import io
import json
import os
import stat
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import share_session  # noqa: E402

SECRET = "hunter2-very-secret"
UUID = "01a2a886-1cae-758a-8df2-63fe43ea336f"


def text(value, kind="text"):
    return {"type": kind, "text": value}


CLAUDE = [
    {"type": "session-owner", "accountUuid": "account-1234"},
    {"type": "user", "isMeta": True, "message": {"role": "user", "content": "injected"}},
    {
        "type": "user",
        "cwd": "/work/app",
        "version": "2.1.0",
        "message": {
            "role": "user",
            "content": "<system-reminder>rules</system-reminder>\nmake a prototype",
        },
    },
    {
        "type": "assistant",
        "message": {
            "role": "assistant",
            "model": "claude-test",
            "content": [
                text("On it"),
                {"type": "tool_use", "name": "Bash", "input": {"command": "deploy"}},
            ],
        },
    },
    {
        "type": "user",
        "message": {
            "role": "user",
            "content": [{"type": "tool_result", "content": f"password={SECRET}\nfailed: E42"}],
        },
    },
]
CODEX = [
    {"type": "session_meta", "payload": {"id": UUID, "cwd": "/work/app", "cli_version": "0.1"}},
    {"type": "turn_context", "payload": {"model": "gpt-test"}},
    {
        "type": "response_item",
        "payload": {
            "type": "message",
            "role": "user",
            "content": [
                text("# AGENTS.md instructions\nrules", "input_text"),
                text("<environment_context>x</environment_context>", "input_text"),
            ],
        },
    },
    {
        "type": "response_item",
        "payload": {
            "type": "message",
            "role": "user",
            "content": [text("make a prototype", "input_text")],
        },
    },
    {
        "type": "response_item",
        "payload": {"type": "function_call", "name": "shell", "arguments": '{"command":"deploy"}'},
    },
    {
        "type": "response_item",
        "payload": {
            "type": "function_call_output",
            "output": f"password={SECRET}\nfailed: E42",
        },
    },
]
CURSOR = [
    {
        "role": "user",
        "message": {
            "content": [
                text(
                    "<timestamp>today</timestamp>\n<user_query>\nmake a prototype\n</user_query>"
                )
            ]
        },
    },
    {
        "role": "assistant",
        "message": {
            "content": [
                text(f"password={SECRET} failed: E42"),
                {"type": "tool_use", "name": "Shell", "input": {"command": "deploy"}},
            ]
        },
    },
    {"type": "turn_ended", "status": "completed"},
]
PI = [
    {"type": "session", "version": 3, "id": UUID, "cwd": "/work/app"},
    {"type": "message", "message": {"role": "user", "content": [text("make a prototype")]}},
    {
        "type": "message",
        "message": {
            "role": "assistant",
            "model": "pi-test",
            "content": [{"type": "toolCall", "name": "bash", "arguments": {"command": "deploy"}}],
        },
    },
    {
        "type": "message",
        "message": {
            "role": "toolResult",
            "toolName": "bash",
            "content": [text(f"password={SECRET}\nfailed: E42")],
        },
    },
]
OPENCODE = {
    "info": {"id": "ses_1", "version": "1.0"},
    "messages": [
        {"info": {"role": "user"}, "parts": [text("make a prototype")]},
        {
            "info": {"role": "assistant", "modelID": "oc-test"},
            "parts": [
                {
                    "type": "tool",
                    "tool": "bash",
                    "state": {
                        "input": {"command": "deploy"},
                        "output": f"password={SECRET}\nfailed: E42",
                    },
                }
            ],
        },
    ],
}


class HomeTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve() / "janedoe"
        (self.home / "Desktop").mkdir(parents=True)
        self.summary = self.home / "summary.txt"
        self.summary.write_text(f"# It failed\n\ntoken: {SECRET}\n", encoding="utf-8")
        environment = {
            key: os.environ[key] for key in ("PATH", "SYSTEMROOT") if key in os.environ
        }
        environment.update(HOME=str(self.home), USERPROFILE=str(self.home))
        patcher = mock.patch.dict(os.environ, environment, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, path, records):
        path = self.home / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(item) + "\n" for item in records), encoding="utf-8")
        return path

    def run_script(self, *args):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = share_session.main(list(args))
        return code, json.loads(output.getvalue()) if code == 0 else errors.getvalue()

    def bundle(self, tool, session, *extra):
        return self.run_script(
            "bundle", "--tool", tool, "--session", session,
            "--summary-file", str(self.summary), *extra,
        )

    def contents(self, result):
        with zipfile.ZipFile(result["path"]) as archive:
            return {name: archive.read(name).decode("utf-8") for name in archive.namelist()}


class ToolTests(HomeTest):
    def check(self, tool, session, model=None):
        code, rows = self.run_script("list", "--tool", tool)
        self.assertEqual(code, 0, rows)
        self.assertEqual([row["id"] for row in rows], [session])
        self.assertEqual(rows[0]["first_message"], "make a prototype")

        code, result = self.bundle(tool, session)
        self.assertEqual(code, 0, result)
        self.assertEqual(Path(result["path"]).parent, self.home / "Desktop")
        files = self.contents(result)
        self.assertEqual(sorted(files), sorted(result["files"]))
        for name, content in files.items():
            self.assertNotIn(SECRET, content, name)
        for expected in ("make a prototype", "deploy", "failed: E42", "[masked secret]"):
            self.assertIn(expected, files["transcript.md"])
        self.assertNotIn("rules", files["transcript.md"])
        environment = json.loads(files["environment.json"])
        self.assertEqual(environment["models"], [model] if model else [])
        self.assertIn("share-session", environment["ai_workflows"]["packages"])
        return result, files

    def test_claude(self):
        self.write("work.jsonl", [])  # Unrelated file outside the session folder.
        self.write(".claude/projects/-work-app/abc.jsonl", CLAUDE)
        self.write(".claude/projects/-work-app/abc/subagents/agent-1.jsonl", CLAUDE)
        results = self.home / ".claude/projects/-work-app/abc/tool-results"
        results.mkdir()
        (results / "out.txt").write_text(f"api_key={SECRET}", encoding="utf-8")
        (results / "shot.png").write_bytes(b"\x89PNG\xff\xfe")
        os.environ["CLAUDE_CODE_SESSION_ID"] = "abc"
        self.assertTrue(self.run_script("list", "--tool", "claude")[1][0]["current"])
        result, files = self.check("claude", "abc", "claude-test")
        self.assertIn("raw/subagents/agent-1.jsonl", files)
        self.assertIn("raw/tool-results/out.txt", files)
        self.assertNotIn("raw/tool-results/shot.png", files)
        self.assertIn("Left out 1 image", result["warnings"][0])
        self.assertNotIn("account-1234", files["raw/session.jsonl"])
        self.assertNotIn("injected", files["transcript.md"])

    def test_codex_skips_subagents(self):
        folder = ".codex/sessions/2026/01/02"
        self.write(f"{folder}/rollout-2026-01-02T00-00-00-{UUID}.jsonl", CODEX)
        child = [{"type": "session_meta", "payload": {"source": {"subagent": "x"}}}, *CODEX[1:]]
        self.write(f"{folder}/rollout-2026-01-02T00-00-01-{UUID[:-1]}0.jsonl", child)
        self.check("codex", UUID, "gpt-test")

    def test_cursor_nested_layout(self):
        base = ".cursor/projects/work-app/agent-transcripts/c1"
        self.write(f"{base}/c1.jsonl", CURSOR)
        self.write(f"{base}/subagents/c2.jsonl", CURSOR)
        _, files = self.check("cursor", "c1")
        self.assertIn("raw/subagents/c2.jsonl", files)

    def test_cursor_chat_with_only_an_error(self):
        base = ".cursor/projects/work-app/agent-transcripts/c1"
        ending = {"type": "turn_ended", "status": "error", "error": "E99 no connection"}
        self.write(f"{base}/c1.jsonl", [ending])
        rows = self.run_script("list", "--tool", "cursor")[1]
        self.assertIn("[no message saved] error E99", rows[0]["first_message"])
        _, result = self.bundle("cursor", "c1")
        self.assertIn("E99 no connection", self.contents(result)["transcript.md"])
        self.write(f"{base}/c1.jsonl", [ending, *CURSOR])
        rows = self.run_script("list", "--tool", "cursor")[1]
        self.assertEqual(rows[0]["first_message"], "make a prototype")

    def test_cursor_flat_layouts(self):
        base = self.home / ".cursor/projects/work-app/agent-transcripts"
        self.write(f"{base}/c1.jsonl", CURSOR)
        self.check("cursor", "c1")
        (base / "c1.jsonl").unlink()
        (base / "c0.txt").write_text(f"user:\nhello\npassword={SECRET}\n", encoding="utf-8")
        code, result = self.bundle("cursor", "c0")
        self.assertEqual(code, 0, result)
        self.assertIn("hello", self.contents(result)["transcript.md"])

    def test_pi(self):
        self.write(f".pi/agent/sessions/--work-app--/2026_{UUID}.jsonl", PI)
        self.check("pi", UUID, "pi-test")

    @unittest.skipIf(os.name == "nt", "uses a shell script as the opencode command")
    def test_opencode(self):
        listing = [{"id": "ses_1", "title": "make a prototype", "updated": 1, "directory": "/w"}]
        self.write("list.json", [listing])
        self.write("export.json", [OPENCODE])
        command = self.home / "bin" / "opencode"
        command.parent.mkdir()
        command.write_text(
            '#!/bin/sh\ncase "$1" in\n'
            f'session) cat "{self.home}/list.json" ;;\n'
            f'export) echo "Exporting session" >&2; cat "{self.home}/export.json" ;;\nesac\n',
            encoding="utf-8",
        )
        command.chmod(0o755)
        os.environ["PATH"] = f"{command.parent}{os.pathsep}{os.environ['PATH']}"
        self.check("opencode", "ses_1", "oc-test")
        # A session from another project is not listed, but can be exported.
        code, result = self.bundle("opencode", "opencode -s ses_other", "--out", str(self.home))
        self.assertEqual(code, 0, result)

    def test_opencode_missing(self):
        os.environ["PATH"] = ""
        code, error = self.run_script("list", "--tool", "opencode")
        self.assertEqual(code, 2)
        self.assertIn("was not found", error)


class BundleTests(HomeTest):
    def setUp(self):
        super().setUp()
        self.log = self.write(".claude/projects/-work-app/abc.jsonl", CLAUDE)

    def test_session_from_link_without_naming_the_tool(self):
        self.write(f".codex/sessions/2026/01/02/rollout-2026-01-02T00-00-00-{UUID}.jsonl", CODEX)
        for wanted in (UUID, f"codex resume {UUID}", f"codex://threads/{UUID}?x=1"):
            code, result = self.run_script(
                "bundle", "--session", wanted, "--summary-file", str(self.summary),
                "--out", tempfile.mkdtemp(dir=self.home),
            )
            self.assertEqual(code, 0, result)
            self.assertIn("ai-session-codex", result["path"])
        # An ID this short could match by accident, so it must be exact.
        self.assertEqual(self.bundle("claude", "see abc")[0], 2)

    def test_list_covers_every_tool(self):
        self.write(f".pi/agent/sessions/--work-app--/2026_{UUID}.jsonl", PI)
        os.environ["PATH"] = ""  # OpenCode is not installed.
        code, rows = self.run_script("list")
        self.assertEqual(code, 0, rows)
        self.assertEqual({row["tool"] for row in rows}, {"claude", "pi"})

    def test_show_is_masked_and_short(self):
        extra = [{"type": "user", "message": {"role": "user", "content": "word " * 5000}}]
        for records, expected in ((CLAUDE, "failed: E42"), (CLAUDE + extra, "hidden")):
            self.write(".claude/projects/-work-app/abc.jsonl", records)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(share_session.main(["show", "--session", "abc"]), 0)
            self.assertIn(expected, output.getvalue())
            self.assertNotIn(SECRET, output.getvalue())
            self.assertLess(len(output.getvalue()), 9000)

    def test_unknown_session_and_bad_summary(self):
        self.assertEqual(self.bundle("claude", "../abc")[0], 2)
        self.summary.write_text(" \n", encoding="utf-8")
        self.assertIn("empty", self.bundle("claude", "abc")[1])
        self.summary.unlink()
        self.assertIn("could not be read", self.bundle("claude", "abc")[1])
        self.assertEqual(list((self.home / "Desktop").iterdir()), [])

    def test_empty_log_leaves_no_zip(self):
        self.log.write_text("", encoding="utf-8")
        self.assertEqual(self.bundle("claude", "abc")[0], 2)
        self.assertEqual(list((self.home / "Desktop").iterdir()), [])

    def test_unfinished_line_is_kept_and_masked(self):
        with self.log.open("a", encoding="utf-8") as stream:
            stream.write(f'{{"type":"user","text":"password={SECRET}')
        _, result = self.bundle("claude", "abc")
        last = self.contents(result)["raw/session.jsonl"].splitlines()[-1]
        self.assertIn("[masked secret]", json.loads(last)["unreadable_line"])

    def test_original_is_untouched(self):
        before = self.log.read_bytes()
        self.bundle("claude", "abc")
        self.assertEqual(self.log.read_bytes(), before)

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_zip_is_private(self):
        _, result = self.bundle("claude", "abc")
        self.assertEqual(stat.S_IMODE(Path(result["path"]).stat().st_mode), 0o600)

    def test_output_folder_choice(self):
        target = self.home / "elsewhere"
        target.mkdir()
        _, result = self.bundle("claude", "abc", "--out", str(target))
        self.assertEqual(Path(result["path"]).parent, target)
        self.assertEqual(self.bundle("claude", "abc", "--out", str(target / "no"))[0], 2)
        (self.home / "Desktop").rmdir()
        (self.home / "Downloads").mkdir()
        _, result = self.bundle("claude", "abc")
        self.assertEqual(Path(result["path"]).parent.name, "Downloads")

    def test_unrecognized_log_warns(self):
        self.write(".claude/projects/-work-app/abc.jsonl", [{"type": "new-format"}])
        _, result = self.bundle("claude", "abc")
        self.assertIn("No user messages", result["warnings"][0])


class MaskerTests(unittest.TestCase):
    def setUp(self):
        self.masker = share_session.Masker(login="jane.doe")

    def test_masks_secrets(self):
        # Assembled here so that secret scanners do not flag this file.
        for value in (
            "sk-" + "a1" * 12,
            "ghp_" + "a1" * 12,
            "AKIA" + "A1" * 8,
            "eyJ" + "a" * 12 + "." + "b" * 12 + "." + "c" * 12,
        ):
            self.assertEqual(self.masker.text(f"use {value} now"), "use [masked secret] now")
        for template in (
            "Authorization: Bearer {}",
            "https://bob:{}@example.com/x",
            "PASSWORD={}",
            'API_KEY="{} with spaces"',
            '{{"client_secret": "{}"}}',
            '{{\\"token\\": \\"{}\\"}}',
            "login --password {}",
            "Cookie: session={}",
            "-----BEGIN RSA PRIVATE KEY-----\n{}\n-----END RSA PRIVATE KEY-----",
        ):
            masked = self.masker.text(template.format(SECRET))
            self.assertNotIn(SECRET, masked)
            self.assertIn("[masked", masked)

    def test_masks_secret_fields(self):
        data = {"accessToken": "abc", "password": "x y", "input_tokens": 5, "note": "ok"}
        masked = self.masker.data(data)
        self.assertEqual(masked["accessToken"], "[masked secret]")
        self.assertEqual(masked["password"], "[masked secret]")
        self.assertEqual((masked["input_tokens"], masked["note"]), (5, "ok"))

    def test_masks_personal_details(self):
        self.assertEqual(self.masker.text("mail jo@example.com"), "mail [masked email]")
        for value in (
            "/home/someone/app",
            "/Users/someone/app",
            "C:\\Users\\Some One\\app",
            "owner jane.doe staff",
            "-home-jane-doe-app",
        ):
            masked = self.masker.text(value)
            self.assertIn("[user]", masked)
            self.assertNotIn("someone", masked)
            self.assertNotRegex(masked, "jane.doe")

    def test_removes_binary_data(self):
        self.assertNotIn("QUJD", self.masker.text("data:image/png;base64,QUJDQUJD"))
        self.assertNotIn("AAAA", self.masker.text("before " + "A" * 5000 + " after"))

    def test_keeps_ordinary_text(self):
        for value in (
            "The token count is 5 and the secret is out",
            "git@github.com:org/repo.git",
            "Error: tokens: 12345 used",
            "https://example.com:8080/path",
        ):
            self.assertEqual(self.masker.text(value), value)

    def test_common_login_is_not_replaced(self):
        self.assertEqual(share_session.Masker(login="root").text("the root cause"), "the root cause")

    def test_repeated_text_is_counted_each_time(self):
        value = "a long enough line to be remembered: jo@example.com"
        self.masker.text(value)
        self.masker.text(value, count=False)
        self.masker.text(value)
        self.assertEqual(self.masker.counts["email address"], 2)

    def test_colliding_keys_are_kept(self):
        masked = self.masker.data({"a@example.com": 1, "b@example.com": 2})
        self.assertEqual(sorted(masked.values()), [1, 2])


class TranscriptTests(unittest.TestCase):
    def test_long_output_is_shortened_and_fenced(self):
        transcript = share_session.Transcript("claude", share_session.Masker(login=""))
        content = [{"type": "tool_result", "content": "```\n" + "x y " * 2000}]
        transcript.add({"type": "user", "message": {"role": "user", "content": content}})
        rendered = transcript.render()
        self.assertIn("characters hidden, see raw/", rendered)
        self.assertIn("````text", rendered)
        self.assertLess(len(rendered), 2500)

    def test_cursor_command_name_is_kept(self):
        value = (
            "<cursor_commands>\n--- Cursor Command: prd-draft.md ---\nlong text\n"
            "--- End Command ---\n</cursor_commands>\n<user_query>\nEDM-1\n</user_query>"
        )
        self.assertEqual(
            share_session.human_text(value), "EDM-1\n\n[Cursor command: prd-draft.md]"
        )

    def test_slash_command_is_readable(self):
        value = "<command-name>/prd:draft</command-name><command-args>EDM-1</command-args>"
        self.assertEqual(share_session.human_text(value), "/prd:draft EDM-1")


if __name__ == "__main__":
    unittest.main()
