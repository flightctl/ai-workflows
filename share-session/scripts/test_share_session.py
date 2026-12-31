"""Tests for share_session.py, using a temporary home folder per test."""

import contextlib
import io
import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import share_session

# A made-up value that must never appear in the output.
PLANTED = "hunter2-very-hidden"
UUID = "01a2a886-1cae-758a-8df2-63fe43ea336f"
# A 1x1 PNG, small enough to slip past the long-blob heuristic.
SMALL_PNG = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
    "+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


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
            "content": [{"type": "tool_result", "content": f"password={PLANTED}\nfailed: E42"}],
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
            "output": f"password={PLANTED}\nfailed: E42",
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
                text(f"password={PLANTED} failed: E42"),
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
            "content": [text(f"password={PLANTED}\nfailed: E42")],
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
                        "output": f"password={PLANTED}\nfailed: E42",
                    },
                }
            ],
        },
    ],
}
OPENCODE_V2 = {
    "info": {"id": "ses_1", "title": "make a prototype", "time": {"updated": 2}},
    "messages": [
        {"id": "m1", "type": "user", "text": "make a prototype"},
        {
            "id": "m2",
            "type": "assistant",
            "model": {"id": "oc-test", "providerID": "test"},
            "content": [
                {"type": "reasoning", "text": "hidden thinking"},
                {"type": "text", "text": "On it"},
                {
                    "type": "tool",
                    "name": "bash",
                    "state": {
                        "status": "completed",
                        "input": {"command": "deploy"},
                        "content": [
                            {"type": "text", "text": f"password={PLANTED}\nfailed: E42"}
                        ],
                    },
                },
            ],
        },
        {
            "id": "m3",
            "type": "assistant",
            "model": {"id": "oc-test", "providerID": "test"},
            "content": [
                {
                    "type": "tool",
                    "name": "bash",
                    "state": {
                        "status": "error",
                        "input": {"command": "deploy"},
                        "error": {"type": "tool.error", "message": "error: E43"},
                        "content": [{"type": "text", "text": "partial output"}],
                    },
                }
            ],
        },
        {"id": "m4", "type": "synthetic", "text": "background job finished"},
        {
            "id": "m5",
            "type": "shell",
            "command": "echo hello",
            "status": "exited",
            "exit": 0,
            "output": {"output": "hello", "cursor": 5, "size": 5, "truncated": False},
        },
        {"id": "m6", "type": "shell", "command": "sleep 100", "status": "running"},
        {
            "id": "m7",
            "type": "user",
            "text": "look at this pixel",
            "files": [
                {
                    "data": SMALL_PNG,
                    "mime": "image/png",
                    "source": {"type": "inline"},
                    "name": "pixel.png",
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
        self.summary.write_text(f"# It failed\n\ntoken: {PLANTED}\n", encoding="utf-8")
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
        self.saves = getattr(self, "saves", 0) + 1
        out = self.home / "Desktop" / f"{self.saves}.zip"
        return self.run_script(
            "bundle", "--tool", tool, "--session", session,
            "--summary-file", str(self.summary), "--out", str(out), *extra,
        )

    def contents(self, result):
        with zipfile.ZipFile(result["path"]) as archive:
            return {name: archive.read(name).decode("utf-8") for name in archive.namelist()}

    def codex_index(self, sources):
        connection = sqlite3.connect(self.home / ".codex" / "state_5.sqlite")
        connection.execute("CREATE TABLE threads (id TEXT, source TEXT)")
        connection.executemany("INSERT INTO threads VALUES (?, ?)", sources.items())
        connection.commit()
        connection.close()

    def fake_opencode(self, legacy=False):
        listing = [{"id": "ses_1", "title": "make a prototype", "updated": 1, "directory": "/w"}]
        self.write("list.json", [listing])
        self.write("export.json", [OPENCODE if legacy else OPENCODE_V2])
        command = self.home / "bin" / "opencode"
        command.parent.mkdir()
        if legacy:
            # OpenCode 1.x: top-level export; `session export` prints help and fails.
            cases = (
                'case "$1" in\n'
                f'session) if [ "$2" = list ]; then cat "{self.home}/list.json"; '
                'else echo "usage: opencode session list"; exit 1; fi ;;\n'
                f'export) echo "Exporting session" >&2; cat "{self.home}/export.json" ;;\n'
                '*) echo "unsupported: $*" >&2; exit 1 ;;\nesac\n'
            )
        else:
            cases = (
                'case "$1 $2" in\n'
                f'"session list") cat "{self.home}/list.json" ;;\n'
                f'"session export") echo "Exporting session" >&2; cat "{self.home}/export.json" ;;\n'
                '*) echo "unsupported: $*" >&2; exit 1 ;;\nesac\n'
            )
        command.write_text(
            '#!/bin/sh\n' f'echo "$*" >> "{self.home}/opencode-args.log"\n' + cases,
            encoding="utf-8",
        )
        command.chmod(0o755)
        os.environ["PATH"] = f"{command.parent}{os.pathsep}{os.environ['PATH']}"

    def shared_tool(self, result):
        return json.loads(self.contents(result)["environment.json"])["tool"]


class ToolTests(HomeTest):
    def check(self, tool, session, model=None):
        code, rows = self.run_script("list", "--tool", tool)
        self.assertEqual(code, 0, rows)
        self.assertEqual([row["id"] for row in rows], [session])
        # The user has not agreed yet that the assistant reads any of these chats.
        self.assertEqual(set(rows[0]), {"tool", "id", "updated", "current"})

        code, result = self.bundle(tool, session)
        self.assertEqual(code, 0, result)
        self.assertEqual(Path(result["path"]).parent, self.home / "Desktop")
        files = self.contents(result)
        self.assertEqual(sorted(files), sorted(result["files"]))
        for name, content in files.items():
            self.assertNotIn(PLANTED, content, name)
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
        (results / "out.txt").write_text(f"api_key={PLANTED}", encoding="utf-8")
        (results / "shot.png").write_bytes(b"\x89PNG\xff\xfe")
        (results / "drawing.svg").write_text("<svg/>", encoding="utf-8")
        os.environ["CLAUDE_CODE_SESSION_ID"] = "abc"
        self.assertTrue(self.run_script("list", "--tool", "claude")[1][0]["current"])
        result, files = self.check("claude", "abc", "claude-test")
        self.assertIn("raw/subagents/agent-1.jsonl", files)
        self.assertIn("raw/tool-results/out.txt", files)
        self.assertNotIn("raw/tool-results/shot.png", files)
        self.assertIn("Left out 2 image", result["warnings"][0])
        self.assertNotIn("account-1234", files["raw/session.jsonl"])
        self.assertNotIn("injected", files["transcript.md"])

    def test_codex_skips_subagents(self):
        folder = ".codex/sessions/2026/01/02"
        self.write(f"{folder}/rollout-2026-01-02T00-00-00-{UUID}.jsonl", CODEX)
        child = [{"type": "session_meta", "payload": {"source": {"subagent": "x"}}}, *CODEX[1:]]
        self.write(f"{folder}/rollout-2026-01-02T00-00-01-{UUID[:-1]}0.jsonl", child)
        self.codex_index({UUID: "cli", f"{UUID[:-1]}0": '{"subagent":"x"}'})
        _, files = self.check("codex", UUID, "gpt-test")
        self.assertFalse([name for name in files if "subagents" in name])
        # Without an index that can be read, they are listed rather than opened.
        (self.home / ".codex" / "state_5.sqlite").write_text("not a database")
        self.assertEqual(len(self.run_script("list", "--tool", "codex")[1]), 2)

    def test_codex_subagent_logs_are_included(self):
        folder = ".codex/sessions/2026/01/02"
        self.write(f"{folder}/rollout-2026-01-02T00-00-00-{UUID}.jsonl", CODEX)
        # A child, its own child, and the child of an unrelated session.
        for number, parent in ((1, UUID), (2, f"{UUID[:-1]}1"), (3, "other")):
            source = {"subagent": {"thread_spawn": {"parent_thread_id": parent}}}
            child = [{"type": "session_meta", "payload": {"source": source}}, *CODEX[1:]]
            name = f"rollout-2026-01-02T00-00-0{number}-{UUID[:-1]}{number}.jsonl"
            self.write(f"{folder}/{name}", child)
        children = {f"{UUID[:-1]}{number}": '{"subagent":{}}' for number in (1, 2, 3)}
        self.codex_index({UUID: "cli", **children})
        _, files = self.check("codex", UUID, "gpt-test")
        found = sorted(name[-7:-6] for name in files if name.startswith("raw/subagents/"))
        self.assertEqual(found, ["1", "2"])

        # One unreadable log of another chat must not stop the bundle.
        read = share_session.read_records

        def deny(path):
            if path.stem.endswith("3"):
                raise PermissionError("denied")
            return read(path)

        with mock.patch.object(share_session, "read_records", deny):
            code, result = self.bundle("codex", UUID)
        self.assertEqual(code, 0, result)
        self.assertIn("1 other Codex log(s) could not be read", result["warnings"][0])
        self.assertEqual(sum("subagents" in name for name in result["files"]), 2)

    @unittest.skipIf(os.name == "nt", "uses a shell script as the codex command")
    def test_codex_reader_is_preferred(self):
        folder = ".codex/sessions/2026/01/02"
        self.write(f"{folder}/rollout-2026-01-02T00-00-00-{UUID}.jsonl", CODEX)
        items = [
            {"type": "userMessage", "content": [text("make a prototype")]},
            {
                "type": "commandExecution",
                "command": "deploy",
                "aggregatedOutput": f"password={PLANTED}\nfailed: E42\n",
                "status": "failed",
                "exitCode": 7,
            },
            {"type": "fileChange", "status": "completed", "changes": [{"path": "a", "diff": "+b"}]},
            {"type": "mcpToolCall", "server": "jira", "tool": "get", "error": {"message": "E43"}},
            {"type": "reasoning", "summary": ["private thought"]},
            {"type": "webSearch", "query": "how to"},
            {
                "type": "commandExecution",
                "command": "log",
                "aggregatedOutput": f"{'a ' * 900}{'x' * 900}END a@example.com{' b' * 900}",
            },
        ]
        turns = [{"items": items, "error": {"message": "E44 usage limit"}}]
        thread = {"id": 2, "result": {"thread": {"turns": turns}}}
        self.write("answers", [{"id": 1}, {"method": "x"}, thread])
        command = self.home / "bin" / "codex"
        command.parent.mkdir()
        command.write_text(f'#!/bin/sh\ncat "{self.home}/answers"\ncat >/dev/null\n', encoding="utf-8")
        command.chmod(0o755)
        os.environ["PATH"] = f"{command.parent}{os.pathsep}{os.environ['PATH']}"
        result, files = self.check("codex", UUID, "gpt-test")
        shown = files["transcript.md"]
        for expected in ("[failed, exit code 7]", "a\n+b", "jira.get", "E43", "E44", "how to"):
            self.assertIn(expected, shown)
        self.assertNotIn("private thought", shown)
        self.assertIn("codex app-server", files["environment.json"])
        # What only Codex returned is kept in full, and its masking is counted once.
        self.assertIn("x" * 900 + "END", files["raw/codex-thread.json"])
        self.assertNotIn("x" * 900 + "END", shown)
        self.assertEqual(result["redactions"]["email address"], 1)

        # Anything unexpected, including no answer at all, falls back to the log.
        for answers in ([], [{"id": 1}, {"id": 2, "error": {"code": 1}}], [[1]]):
            self.write("answers", answers)
            for path in (self.home / "Desktop").iterdir():
                path.unlink()
            with mock.patch.object(share_session, "CODEX_READ_SECONDS", 0.3):
                _, files = self.check("codex", UUID, "gpt-test")
            self.assertIn('"transcript_source": "session log"', files["environment.json"])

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
        self.assertEqual([row["id"] for row in rows], ["c1"])
        _, result = self.bundle("cursor", "c1")
        self.assertIn("E99 no connection", self.contents(result)["transcript.md"])

    def test_cursor_flat_layouts(self):
        base = self.home / ".cursor/projects/work-app/agent-transcripts"
        self.write(f"{base}/c1.jsonl", CURSOR)
        self.check("cursor", "c1")
        (base / "c1.jsonl").unlink()
        (base / "c0.txt").write_text(f"user:\nhello\npassword={PLANTED}\n", encoding="utf-8")
        code, result = self.bundle("cursor", "c0")
        self.assertEqual(code, 0, result)
        self.assertIn("hello", self.contents(result)["transcript.md"])

    def test_pi(self):
        self.write(f".pi/agent/sessions/--work-app--/2026_{UUID}.jsonl", PI)
        self.check("pi", UUID, "pi-test")

    @unittest.skipIf(os.name == "nt", "uses a shell script as the opencode command")
    def test_opencode(self):
        self.fake_opencode()
        self.check("opencode", "ses_1", "oc-test")
        # A session from another project is not listed, but can be exported.
        code, result = self.bundle("opencode", "opencode -s ses_other")
        self.assertEqual(code, 0, result)

    @unittest.skipIf(os.name == "nt", "uses a shell script as the opencode command")
    def test_opencode_v2_transcript(self):
        self.fake_opencode()
        _, files = self.check("opencode", "ses_1", "oc-test")
        transcript = files["transcript.md"]
        self.assertIn("## Assistant\n\nOn it", transcript)
        self.assertNotIn("hidden thinking", transcript)
        self.assertNotIn("background job finished", transcript)
        # Error states can carry content too; both stay visible.
        self.assertIn("error: E43", transcript)
        self.assertIn("partial output", transcript)
        # Settled shell commands are included; running ones are not.
        self.assertIn("echo hello", transcript)
        self.assertIn("hello\n[exited, exit code 0]", transcript)
        self.assertNotIn("sleep 100", transcript)

    @unittest.skipIf(os.name == "nt", "uses a shell script as the opencode command")
    def test_opencode_v2_attachments_are_removed_from_zip(self):
        self.fake_opencode()
        _, files = self.check("opencode", "ses_1", "oc-test")
        raw = files["raw/session.json"]
        self.assertNotIn(SMALL_PNG, raw)
        self.assertIn("[removed image or binary data]", raw)
        self.assertIn('"mime": "image/png"', raw)
        self.assertIn("pixel.png", raw)
        self.assertIn("look at this pixel", files["transcript.md"])

    @unittest.skipIf(os.name == "nt", "uses a shell script as the opencode command")
    def test_opencode_export_uses_session_subcommand(self):
        self.fake_opencode()
        self.check("opencode", "ses_1", "oc-test")
        calls = (self.home / "opencode-args.log").read_text(encoding="utf-8").splitlines()
        self.assertIn("session export ses_1", calls)
        self.assertFalse(any(call.startswith("export ") for call in calls), calls)

    @unittest.skipIf(os.name == "nt", "uses a shell script as the opencode command")
    def test_opencode_1x_export_fallback(self):
        self.fake_opencode(legacy=True)
        self.check("opencode", "ses_1", "oc-test")
        calls = (self.home / "opencode-args.log").read_text(encoding="utf-8").splitlines()
        self.assertIn("session export ses_1", calls)
        self.assertIn("export ses_1", calls)

    @unittest.skipIf(os.name == "nt", "uses a shell script as the opencode command")
    def test_opencode_export_error_names_current_command(self):
        self.fake_opencode()
        (self.home / "bin" / "opencode").write_text(
            '#!/bin/sh\n'
            'if [ "$1 $2" = "session list" ]; then\n'
            f'  cat "{self.home}/list.json"\n'
            '  exit 0\n'
            'fi\n'
            'if [ "$1 $2" = "session export" ]; then\n'
            '  echo "session export broke" >&2\n'
            'else\n'
            '  echo "legacy export broke" >&2\n'
            'fi\n'
            'exit 1\n',
            encoding="utf-8",
        )
        code, error = self.bundle("opencode", "ses_1")
        self.assertEqual(code, 2)
        self.assertIn("opencode session export failed", error)
        self.assertIn("session export broke", error)
        self.assertIn("legacy export broke", error)

    @unittest.skipIf(os.name == "nt", "uses a shell script as the opencode command")
    def test_opencode_1x_error_is_kept_when_session_export_is_unsupported(self):
        self.fake_opencode()
        (self.home / "bin" / "opencode").write_text(
            '#!/bin/sh\n'
            'if [ "$1 $2" = "session list" ]; then\n'
            f'  cat "{self.home}/list.json"\n'
            '  exit 0\n'
            'fi\n'
            'if [ "$1 $2" = "session export" ]; then\n'
            '  exit 1\n'
            'fi\n'
            'echo "legacy export broke" >&2\n'
            'exit 1\n',
            encoding="utf-8",
        )
        code, error = self.bundle("opencode", "ses_1")
        self.assertEqual(code, 2)
        self.assertIn("legacy export broke", error)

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
                "--out", str(Path(tempfile.mkdtemp(dir=self.home)) / "a.zip"),
            )
            self.assertEqual(code, 0, result)
            self.assertEqual(self.shared_tool(result), "codex")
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
            self.assertNotIn(PLANTED, output.getvalue())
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
            stream.write(f'{{"type":"user","text":"password={PLANTED}')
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

    def test_never_picks_another_name(self):
        for name in ("elsewhere", "report.zip"):
            target = self.home / name
            target.mkdir()
            for out in (target, target / "no" / "a.zip", self.home / "no-extension"):
                self.assertEqual(self.bundle("claude", "abc", "--out", str(out))[0], 2, out)
            self.assertEqual(list(target.iterdir()), [])
        self.assertFalse((self.home / "no-extension").exists())

    def test_unrecognized_log_warns(self):
        self.write(".claude/projects/-work-app/abc.jsonl", [{"type": "new-format"}])
        _, result = self.bundle("claude", "abc")
        self.assertIn("No user messages", result["warnings"][0])


class T3CodeTests(HomeTest):
    HERE = "11111111-2222-4333-8444-555555555555"
    THREAD = "251de1a7-92ce-4a35-be50-27b1dd03b5e4"

    def setUp(self):
        super().setUp()
        folder = self.home / ".t3" / "userdata"
        folder.mkdir(parents=True)
        (folder / "environment-id").write_text(self.HERE, encoding="utf-8")
        self.database = sqlite3.connect(folder / "statev2.sqlite")
        self.addCleanup(self.database.close)
        self.database.execute(
            "CREATE TABLE orchestration_v2_projection_provider_threads (thread_id TEXT, "
            "driver TEXT, owner_node_id TEXT, last_run_ordinal INT, updated_at TEXT, "
            "payload_json TEXT)"
        )
        self.write(f".codex/sessions/2026/01/02/rollout-2026-01-02T00-00-00-{UUID}.jsonl", CODEX)
        self.write(".claude/projects/-work-app/abc.jsonl", CLAUDE)

    def add(self, thread, driver, native, ordinal=1, owner=None):
        payload = json.dumps({"nativeThreadRef": {"nativeId": native} if native else None})
        self.database.execute(
            "INSERT INTO orchestration_v2_projection_provider_threads VALUES (?,?,?,?,?,?)",
            (thread, driver, owner, ordinal, "2026", payload),
        )
        self.database.commit()

    def link(self, thread, environment=HERE):
        return f"t3-thread://v2/{environment}/{thread}"

    def share(self, wanted):
        return self.run_script(
            "bundle", "--session", wanted, "--summary-file", str(self.summary),
            "--out", str(Path(tempfile.mkdtemp(dir=self.home)) / "a.zip"),
        )

    def test_link_id_and_web_address(self):
        self.add(self.THREAD, "codex", UUID)
        self.add(self.THREAD, "claudeAgent", "abc", ordinal=9, owner="node:subagent")
        address = f"http://localhost:3773/{self.HERE}/{self.THREAD}?tab=1"
        for wanted in (self.link(self.THREAD), self.THREAD, address):
            code, result = self.share(wanted)
            self.assertEqual(code, 0, result)
            self.assertEqual(self.shared_tool(result), "codex")
            self.assertEqual(result["warnings"], [])

    def test_escaped_thread_id(self):
        self.add("thread:delegated-task:command%3Amcp", "codex", UUID)
        for thread in (
            "thread:delegated-task:command%3Amcp",
            "thread%3Adelegated-task%3Acommand%253Amcp",
        ):
            self.assertEqual(self.share(self.link(thread))[0], 0, thread)

    def test_thread_that_switched_tools(self):
        self.add(self.THREAD, "claudeAgent", "abc", ordinal=1)
        self.add(self.THREAD, "codex", UUID, ordinal=2)
        _, result = self.share(self.link(self.THREAD))
        self.assertEqual(self.shared_tool(result), "codex")
        self.assertIn("Earlier: claude abc.", result["warnings"][0])
        _, result = self.run_script("save-path", "--session", self.link(self.THREAD))
        self.assertEqual(result["session_id"], UUID)
        self.assertIn("Earlier: claude abc.", result["note"])

    def test_problems_are_explained(self):
        self.add("empty", "codex", None)
        self.add("gone", "codex", "00000000-0000-4000-8000-000000000000")
        self.add("other", "newtool", "x")
        for wanted, expected in (
            (self.link(self.THREAD, "99999999-2222-4333-8444-555555555555"), "different computer"),
            (self.link(self.THREAD), "not found"),
            (self.link("empty"), "no messages yet"),
            (self.link("gone"), "could not be read on this computer"),
            (self.link("other"), "newtool, which is not supported"),
        ):
            code, error = self.share(wanted)
            self.assertEqual(code, 2, wanted)
            self.assertIn(expected, error)

    def test_changed_database_is_explained(self):
        self.database.execute("DROP TABLE orchestration_v2_projection_provider_threads")
        self.database.commit()
        self.assertIn("could not be read", self.share(self.link(self.THREAD))[1])
        os.environ["T3CODE_THREAD_ID"] = self.THREAD
        self.assertEqual(self.run_script("list")[0], 0)

    def test_marks_current_chat(self):
        self.add(self.THREAD, "cursor", "c1")
        self.write(".cursor/projects/work-app/agent-transcripts/c1/c1.jsonl", CURSOR)
        os.environ["T3CODE_THREAD_ID"] = self.THREAD
        rows = self.run_script("list")[1]
        self.assertEqual([row["tool"] for row in rows if row["current"]], ["cursor"])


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
            masked = self.masker.text(template.format(PLANTED))
            self.assertNotIn(PLANTED, masked)
            self.assertIn("[masked", masked)

    def test_masks_secret_fields(self):
        data = {"accessToken": "abc", "password": "x y", "input_tokens": 5, "note": "ok"}
        masked = self.masker.data(data)
        self.assertEqual(masked["accessToken"], "[masked secret]")
        self.assertEqual(masked["password"], "[masked secret]")
        self.assertEqual((masked["input_tokens"], masked["note"]), (5, "ok"))

    def test_masks_secret_fields_of_any_type(self):
        masker = share_session.Masker("")
        schema = {"type": "string"}
        value = {"password": 1234, "token": ["opaque"], "input_tokens": 7, "page_token": schema}
        self.assertEqual(
            masker.data(value),
            {
                "password": "[masked secret]",
                "token": "[masked secret]",
                "input_tokens": 7,
                "page_token": schema,
            },
        )

    def test_masks_values_nested_in_secret_fields(self):
        value = {
            "password": {"value": PLANTED, "type": "string"},
            "credentials": {"items": [{"name": "main", "data": {"pin": 1234}}]},
            "token": {"name": PLANTED, "type": PLANTED, "$ref": PLANTED},
            "api_key": {"type": "string", "name": PLANTED, "description": PLANTED},
            "secret": {"secretName": "app-login"},
            "passphrase": 0,
        }
        for masked in (share_session.Masker("").data(value), share_session.fields_only(value)):
            self.assertEqual(
                masked,
                {
                    "password": {"value": "[masked secret]", "type": "string"},
                    "credentials": {"items": "[masked secret]"},
                    "token": dict.fromkeys(("name", "type", "$ref"), "[masked secret]"),
                    "api_key": {
                        "type": "string",
                        "name": "[masked secret]",
                        "description": "[masked secret]",
                    },
                    "secret": {"secretName": "app-login"},
                    "passphrase": "[masked secret]",
                },
            )

    def test_masks_quoted_header_names(self):
        for header in ("Cookie", "Set-Cookie", "Authorization"):
            plain = json.dumps({"headers": {header: PLANTED}})
            for value in (plain, json.dumps(plain)):
                masked = share_session.Masker("").text(value)
                self.assertNotIn(PLANTED, masked)
                json.loads(masked)

    def test_removes_small_images(self):
        source = {"type": "base64", "media_type": "image/png", "data": "aGk="}
        for value in (
            {"type": "image", "source": source},
            {"type": "image", "data": "aGk=", "mimeType": "image/png"},
            {"type": "image", "file": {"base64": "aGk=", "type": "image/png"}},
        ):
            self.assertNotIn("aGk=", json.dumps(share_session.Masker("").data(value)))
        self.assertEqual(share_session.Masker("").data({"data": "text"}), {"data": "text"})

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

    def test_secret_fields_are_masked(self):
        for arguments in (
            {"headers": {"Cookie": PLANTED}},
            json.dumps({"headers": {"Cookie": PLANTED}}),
            {"password": [PLANTED]},
        ):
            masker = share_session.Masker("")
            conversation = share_session.Transcript("pi", masker)
            block = {"type": "toolCall", "name": "fetch", "arguments": arguments}
            conversation.add({"message": {"role": "assistant", "content": [block]}})
            self.assertNotIn(PLANTED, conversation.render())
            self.assertFalse(masker.counts)

    def test_secrets_after_an_escape_are_masked(self):
        secrets = (f"ghp_{'a1' * 12}", f"Bearer {PLANTED}", f"Cookie: {PLANTED}", "janedoe")
        for secret in secrets:
            for space in ("\n", "\t", "\r\n", "\x01"):
                command = {"command": f"echo{space}{secret}"}
                for arguments in (command, json.dumps(command)):
                    masker = share_session.Masker("janedoe")
                    conversation = share_session.Transcript("pi", masker)
                    block = {"type": "toolCall", "name": "bash", "arguments": arguments}
                    record = {"message": {"role": "assistant", "content": [block]}}
                    conversation.add(record)
                    raw = share_session.dump_record("pi", record, masker)
                    for output in (conversation.render(), raw):
                        self.assertNotIn(secret.split()[-1], output, (space, arguments))

    def test_login_that_matches_a_field_name(self):
        conversation = share_session.Transcript("pi", share_session.Masker("message"))
        conversation.add({"message": {"role": "user", "content": "my message"}})
        self.assertIn("my [user]", conversation.render())

    def test_typed_tags_are_kept(self):
        typed = "<task>Explain this error</task>"
        injected = "<system-reminder>rules</system-reminder>\n"
        self.assertEqual(share_session.human_text(injected + typed), typed)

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


class SavePathTests(HomeTest):
    def suggested(self):
        self.write(".claude/projects/p/abc.jsonl", CLAUDE)
        code, result = self.run_script("save-path", "--session", "abc")
        self.assertEqual(code, 0, result)
        return Path(result["path"])

    def test_suggests_downloads_then_home_but_never_the_desktop(self):
        self.assertEqual(self.suggested().parent, self.home)
        (self.home / "Downloads").mkdir()
        path = self.suggested()
        self.assertEqual(path.parent, self.home / "Downloads")
        self.assertEqual(path.suffix, ".zip")
        self.assertFalse(path.exists())

    def test_does_not_suggest_a_synced_folder(self):
        synced = self.home / "OneDrive - Example" / "Downloads"
        synced.mkdir(parents=True)
        try:
            (self.home / "Downloads").symlink_to(synced, target_is_directory=True)
        except OSError:
            self.skipTest("this computer does not allow symbolic links")
        self.assertEqual(self.suggested().parent, self.home)

    def test_saves_only_to_the_approved_path(self):
        self.write(".claude/projects/p/abc.jsonl", CLAUDE)
        (self.home / "Downloads").mkdir()
        wanted = self.home / "Downloads" / "report.zip"
        code, result = self.bundle("claude", "abc", "--out", str(wanted))
        self.assertEqual(code, 0, result)
        self.assertEqual(Path(result["path"]), wanted)
        saved = wanted.read_bytes()

        # Neither a taken name nor a missing folder makes it save somewhere else.
        for out in (wanted, self.home / "missing" / "report.zip"):
            self.assertEqual(self.bundle("claude", "abc", "--out", str(out))[0], 2)
        self.assertEqual(wanted.read_bytes(), saved)
        self.assertEqual(list(self.home.rglob("*.zip")), [wanted])

    def test_refuses_synced_folders(self):
        self.write(".claude/projects/p/abc.jsonl", CLAUDE)
        company = self.home / "Company files"
        with mock.patch.dict(os.environ, {"OneDriveCommercial": str(company)}):
            for folder in (
                self.home / "OneDrive" / "Desktop",
                self.home / "Dropbox",
                self.home / "Library" / "CloudStorage" / "GoogleDrive-x",
                company / "Desktop",
            ):
                folder.mkdir(parents=True)
                code, message = self.bundle("claude", "abc", "--out", str(folder / "a.zip"))
                self.assertEqual(code, 2, folder)
                self.assertIn("synced", message)
        self.assertEqual(list(self.home.rglob("*.zip")), [])

    def test_similar_names_are_not_synced_folders(self):
        for name in ("OneDriveFan", "onedriveuser", "dropboxes"):
            self.assertFalse(share_session.is_synced(self.home / name), name)
        for name in ("Dropbox", "Dropbox (Work)", "OneDrive - Example", "iCloudDrive"):
            self.assertTrue(share_session.is_synced(self.home / name), name)

    def test_cancelling_leaves_nothing_behind(self):
        self.write(".claude/projects/p/abc.jsonl", CLAUDE)
        with mock.patch.object(share_session, "add_extra_logs", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.bundle("claude", "abc")
        self.assertEqual(list((self.home / "Desktop").iterdir()), [])
        self.assertEqual(self.bundle("claude", "abc")[0], 0)

    def test_no_copy_is_written_outside_the_approved_path(self):
        self.write(".claude/projects/p/abc.jsonl", CLAUDE)
        with mock.patch.object(tempfile, "mkdtemp", side_effect=AssertionError("staged")):
            self.assertEqual(self.bundle("claude", "abc")[0], 0)

    def test_needs_a_path(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            share_session.main(["bundle", "--session", "abc", "--summary-file", "x"])


class QuotedSecretTests(unittest.TestCase):
    """Each secret is checked as plain text, and inside JSON text once and twice."""

    def check(self, command, hidden, kept=()):
        masker = share_session.Masker("janedoe")
        for depth in range(3):
            masked = masker.text(command)
            for part in hidden:
                self.assertNotIn(part, masked, (depth, command))
            for part in kept:
                self.assertIn(part, masked, (depth, command))
            command = json.dumps({"command": command})

    def test_escaped_quotes_do_not_end_a_secret(self):
        self.check(r'PASSWORD="hunter2\" very hidden" run-it', ("hunter2", "hidden"), ("run-it",))
        self.check(r'PASSWORD="hunter2\\" run-it "x"', ("hunter2",), ("run-it",))
        self.check(r"PASSWORD='hunter2\' run-it", ("hunter2",), ("run-it",))

    def test_quoted_arguments(self):
        for value in ("'hunter2 very hidden'", '"hunter2 very hidden"', r"hunter2\ very\ hidden"):
            self.check(f"login --password {value} run-it", ("hunter2", "hidden"), ("run-it",))

    def test_quoted_secrets_across_lines(self):
        for command in (
            'PASSWORD="hunter2\n very hidden" run-it',
            "login --password 'hunter2\n very hidden' run-it",
            'PASSWORD="hunter2\\" x\n very hidden" run-it',
        ):
            self.check(command, ("hunter2", "hidden"), ("run-it",))
        # An unusual number of backslashes before the quotes.
        self.check(
            'PASSWORD=\\\\"hunter2\n very hidden\\\\" run-it', ("hunter2", "hidden"), ("run-it",)
        )
        text = 'password="unfinished\n' + "a line\n" * 2000 + 'a "word"'
        self.assertIn("a line", share_session.Masker("janedoe").text(text))

    def test_registry_logins(self):
        encoded = "amFuZTpodW50ZXIyLXZlcnk="
        config = json.dumps({"auths": {"registry.example.com": {"auth": encoded}}})
        self.check(f"DOCKER_AUTH_CONFIG='{config}' run-it", (encoded,), ("run-it",))
        self.check(f"echo '{config}' > config.json", (encoded,), ("config.json",))
        masker = share_session.Masker("janedoe")
        for data in ({"env": {"DOCKER_AUTH_CONFIG": config}}, json.loads(config)):
            self.assertNotIn(encoded, json.dumps(masker.data(data)))
        for method in ("none", "Basic", "oauth2"):
            self.assertEqual(masker.data({"auth": method}), {"auth": method})

    def test_short_registry_logins(self):
        config = '{"auths": {"registry.example.com": {"auth": "dTpw"}}}'
        self.check(f"echo '{config}' > config.json", ("dTpw",), ("config.json",))
        masker = share_session.Masker("janedoe")
        for value in (json.loads(config), {"arguments": config}):
            self.assertNotIn("dTpw", json.dumps(masker.data(value)))
            self.assertNotIn("dTpw", masker.text(json.dumps(share_session.fields_only(value))))

    def test_long_runs_of_backslashes_stay_fast(self):
        started = time.monotonic()
        share_session.Masker("janedoe").text('password="' + "\\" * 50_000)
        self.assertLess(time.monotonic() - started, 5)

    def test_windows_user_folder_with_a_space(self):
        for login in ("Some One", "other"):
            text = share_session.Masker(login).text(r"open C:\Users\Some One\app now")
            self.assertEqual(text, r"open C:\Users\[user]\app now")
        text = share_session.Masker("other").text("C:/Users/Some One/app and /home/sam/x y/z")
        self.assertEqual(text, "C:/Users/[user]/app and /home/[user]/x y/z")
        text = share_session.Masker("Some One").text(r"cd C:\Users\Some One")
        self.assertEqual(text, r"cd C:\Users\[user]")


class QuotedSecretBundleTests(HomeTest):
    COMMANDS = (
        "login --password 'hunter2 very hidden' run-it",
        r'login --password "hunter2\" very hidden" run-it',
        r"login --password hunter2\ very\ hidden run-it",
        r'PASSWORD="hunter2\" very hidden" run-it',
        'PASSWORD="hunter2\n very hidden" run-it',
    )

    def check(self, tool, path, session, records):
        self.write(path, records)
        code, result = self.bundle(tool, session)
        self.assertEqual(code, 0, result)
        files = self.contents(result)
        for name in ("transcript.md", "raw/session.jsonl"):
            self.assertNotIn("hunter2", files[name], name)
            self.assertNotIn("hidden", files[name], name)
            self.assertEqual(files[name].count("run-it"), len(self.COMMANDS), name)

    def test_claude_arguments(self):
        calls = [
            {"type": "tool_use", "name": "Bash", "input": {"command": command}}
            for command in self.COMMANDS
        ]
        record = {"type": "assistant", "message": {"role": "assistant", "content": calls}}
        self.check("claude", ".claude/projects/p/abc.jsonl", "abc", [record])

    def test_codex_arguments_that_are_json_text(self):
        records = [
            {
                "type": "response_item",
                "payload": {
                    "type": "function_call",
                    "name": "shell",
                    "arguments": json.dumps({"command": command}),
                },
            }
            for command in self.COMMANDS
        ]
        path = f".codex/sessions/2026/01/01/rollout-2026-01-01T00-00-00-{UUID}.jsonl"
        self.check("codex", path, UUID, records)


class ShowToFileTests(HomeTest):
    def setUp(self):
        super().setUp()
        middle = [
            {"type": "user", "message": {"role": "user", "content": f"step {n} " + "x" * 200}}
            for n in range(100)
        ]
        self.write(".claude/projects/p/abc.jsonl", CLAUDE + middle)
        self.target = self.home / "transcript.md"

    def show(self, *extra):
        return self.run_script("show", "--session", "abc", "--out", str(self.target), *extra)

    def test_writes_the_whole_masked_conversation(self):
        code, result = self.show()
        self.assertEqual((code, result), (0, {"path": str(self.target)}))
        text = self.target.read_text(encoding="utf-8")
        for part in ("make a prototype", "failed: E42", "step 0 ", "step 99 "):
            self.assertIn(part, text)
        self.assertNotIn(PLANTED, text)
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(self.target.stat().st_mode), 0o600)

    def test_never_replaces_a_file_or_uses_a_synced_folder(self):
        self.target.write_text("mine", encoding="utf-8")
        self.assertEqual(self.show()[0], 2)
        self.assertEqual(self.target.read_text(encoding="utf-8"), "mine")
        self.target = self.home / "Dropbox" / "transcript.md"
        self.target.parent.mkdir()
        code, message = self.show()
        self.assertEqual((code, self.target.exists()), (2, False))
        self.assertIn("synced", message)


NEW_ISSUE = "new issue in flightctl/ai-workflows"
ISSUE_LINK = "https://github.com/flightctl/ai-workflows/issues/12"


class PayloadTests(HomeTest):
    """What is posted is exactly what the user saw, whatever characters it has."""

    TITLE = """prd: "done" $(touch pwned) `touch pwned` 'x' \\ $HOME"""
    BODY = "**Actual results:**\n\n- The user reports: $(touch pwned) \"no\" `id` é\n- Second"

    def setUp(self):
        super().setUp()
        self.draft = self.home / "02-issue-1.md"
        self.shown = self.home / "shown.md"
        self.out = self.home / "payload.json"

    def payload(self, title=TITLE, place=NEW_ISSUE, body=BODY, shown=None):
        text = f"Title: {title}\nGoes to: {place}\n\n{body}\n"
        self.draft.write_text(text, encoding="utf-8")
        self.shown.write_text(text if shown is None else shown, encoding="utf-8")
        self.out.unlink(missing_ok=True)
        return self.run_script(
            "payload", "--draft", str(self.draft), "--shown", str(self.shown),
            "--out", str(self.out),
        )

    def test_new_issue(self):
        code, result = self.payload()
        self.assertEqual(code, 0, result)
        self.assertEqual(result["endpoint"], "repos/flightctl/ai-workflows/issues")
        sent = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(sent, {"title": self.TITLE, "body": self.BODY})

    def test_comment(self):
        code, result = self.payload("none", f"comment on {ISSUE_LINK} (Some title #99)")
        self.assertEqual(code, 0, result)
        self.assertEqual(result["endpoint"], "repos/flightctl/ai-workflows/issues/12/comments")
        self.assertEqual(json.loads(self.out.read_text(encoding="utf-8")), {"body": self.BODY})

    def test_refuses_anything_the_user_has_not_seen(self):
        code, message = self.payload(shown="Title: other\n")
        self.assertEqual(code, 2)
        self.assertIn("last saw", message)
        self.assertFalse(self.out.exists())
        self.shown.unlink()
        self.assertEqual(
            self.run_script(
                "payload", "--draft", str(self.draft), "--shown", str(self.shown),
                "--out", str(self.out),
            )[0],
            2,
        )
        self.assertFalse(self.out.exists())

    def test_refuses_other_places_and_incomplete_drafts(self):
        other = ISSUE_LINK.replace("flightctl", "someone")
        for title, place, body in (
            ("x", "new issue in someone/ai-workflows", "text"),
            ("none", f"comment on {other}", "text"),
            ("none", f"comment on {ISSUE_LINK}/../13", "text"),
            ("none", NEW_ISSUE, "text"),
            ("", NEW_ISSUE, "text"),
            ("x", f"comment on {ISSUE_LINK}", "text"),
            ("x", NEW_ISSUE, ""),
        ):
            code, message = self.payload(title, place, body)
            self.assertEqual(code, 2, (title, place, body, message))
            self.assertFalse(self.out.exists())


class Watcher:
    """Records every file that Python opens and every command that it starts."""

    active: list[str] | None = None

    @classmethod
    def hook(cls, event, args):
        if cls.active is not None and event in ("open", "subprocess.Popen"):
            cls.active.append(f"{event} {args[0]} {args[1] if event != 'open' else ''}")

    @classmethod
    @contextlib.contextmanager
    def watch(cls):
        cls.active = seen = []
        try:
            yield seen
        finally:
            cls.active = None


sys.addaudithook(Watcher.hook)


class PermissionTests(HomeTest):
    """Listing chats and suggesting a path happen before the user agrees to any reading."""

    @unittest.skipIf(os.name == "nt", "uses a shell script as the opencode command")
    def test_no_chat_is_opened_or_exported(self):
        codex = f".codex/sessions/2026/01/02/rollout-2026-01-02T00-00-00-{UUID}.jsonl"
        pi = f"{UUID[:-1]}0"
        cursor = ".cursor/projects/work-app/agent-transcripts/c1/c1.jsonl"
        logs = [
            self.write(".claude/projects/p/abc.jsonl", CLAUDE),
            self.write(codex, CODEX),
            self.write(cursor, CURSOR),
            self.write(f".pi/agent/sessions/w/2026_{pi}.jsonl", PI),
        ]
        self.codex_index({UUID: "cli"})
        self.fake_opencode()

        def opened(*args):
            with Watcher.watch() as seen:
                code, result = self.run_script(*args)
            self.assertEqual(code, 0, result)
            return result, [
                item for item in seen
                if any(str(log) in item for log in logs)
                or ("Popen" in item and "'session', 'list'" not in item)
            ]

        rows, found = opened("list")
        self.assertEqual({row["tool"] for row in rows}, set(share_session.TOOLS))
        self.assertEqual(found, [])
        # "ses_other" belongs to another project, so OpenCode does not list it.
        for wanted in ("abc", UUID, "c1", pi, "ses_1", "ses_other"):
            result, found = opened("save-path", "--session", wanted)
            self.assertEqual((result["session_id"], found), (wanted, []))

        # The same check does notice a chat that is read once the user agreed.
        for tool, wanted in (("claude", "abc"), ("opencode", "ses_other")):
            with Watcher.watch() as seen, contextlib.redirect_stdout(io.StringIO()):
                share_session.main(["show", "--tool", tool, "--session", wanted])
            self.assertTrue(any(str(logs[0]) in x or "'export'" in x for x in seen), tool)

    def test_empty_logs_are_not_listed(self):
        self.write(".claude/projects/p/abc.jsonl", [])
        self.assertEqual(self.run_script("list", "--tool", "claude"), (0, []))


class SessionNameTests(HomeTest):
    @unittest.skipIf(os.name == "nt", "names that Windows does not allow")
    def test_ids_with_shell_characters_are_ignored(self):
        for name in ("a'; touch x; '", "$(touch x)", "a b", "-option"):
            self.write(f".claude/projects/p/{name}.jsonl", CLAUDE)
            if name[0] != "-":  # Those are refused before the search.
                self.assertEqual(self.bundle("claude", name)[0], 2, name)
        self.assertEqual(self.run_script("list", "--tool", "claude")[1], [])


class InterruptedTests(HomeTest):
    @unittest.skipIf(os.name == "nt", "POSIX signals")
    def test_being_stopped_leaves_no_partial_zip(self):
        self.write(".claude/projects/p/abc.jsonl", CLAUDE * 60_000)
        target = self.home / "Desktop" / "a.zip"
        process = subprocess.Popen(
            [sys.executable, share_session.__file__, "bundle", "--tool", "claude", "--session",
             "abc", "--summary-file", str(self.summary), "--out", str(target)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 30
        while not target.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(target.exists())
        process.terminate()
        self.assertNotEqual(process.wait(30), 0)
        self.assertFalse(target.exists())

    def test_save_path_names_the_chat(self):
        self.write(".claude/projects/p/abc.jsonl", CLAUDE)
        code, result = self.run_script("save-path", "--session", "abc")
        self.assertEqual((code, result["session_id"], result["tool"]), (0, "abc", "claude"))
        with mock.patch.object(share_session, "is_synced", return_value=True):
            code, result = self.run_script("save-path", "--session", "abc")
        self.assertEqual((code, result["path"]), (0, None))


if __name__ == "__main__":
    unittest.main()
