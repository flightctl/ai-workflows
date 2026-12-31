#!/usr/bin/env python3
"""Find an AI assistant session on this computer and package it for debugging.

Usage:
  share_session.py list   [--tool TOOL] [--limit N]
  share_session.py show   [--tool TOOL] --session SESSION [--out FILE]
  share_session.py save-path [--tool TOOL] --session SESSION
  share_session.py bundle [--tool TOOL] --session SESSION --summary-file FILE
                          --out PATH
  share_session.py payload --draft FILE --shown FILE --out FILE

TOOL is claude, codex, cursor, opencode or pi; without it, all are searched.
SESSION is an ID, or any link, path or command that contains one, including a
T3 Code thread link.
PATH is the exact .zip file to create. The zip is saved there or
not at all, and never in a folder known to be synced to a cloud service.
"save-path" suggests one without saving anything, or null if no folder is suitable, and
names the session.
"list" and "save-path" do not open any chat. "payload" writes the title and text of a draft as a
GitHub request, only if the draft is the same as the copy that the user saw.
"show" prints the masked end of a conversation, or writes all of it to a new FILE. The
other commands print JSON.
Nothing is uploaded, and the original session files are only read.

Exit codes: 0 = success, 2 = the session, summary or output was unusable.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import mimetypes
import os
import platform
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import IO, Any
from urllib.parse import unquote

TOOLS = ("claude", "codex", "cursor", "opencode", "pi")
TOOL_OUTPUT_LIMIT = 2000
# Folder names of common cloud services, also with a suffix such as "OneDrive - Company".
SYNCED_FOLDER = re.compile(
    r"(?:onedrive|dropbox|google ?drive|my drive|icloud ?(?:drive)?|mobile documents|"
    r"cloudstorage|nextcloud|owncloud)(?![a-z0-9])",
    re.IGNORECASE,
)
ONEDRIVE_VARIABLES = ("OneDrive", "OneDriveCommercial", "OneDriveConsumer")
SAFE_ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")
SHOW_LIMIT = 8000
CODEX_READ_SECONDS = 45
# Account details that never help with debugging.
CLAUDE_PRIVATE_RECORDS = {"session-owner", "api-request-route"}


class ShareError(Exception):
    """A problem to explain to the user."""


# --- Masking ---------------------------------------------------------------

SECRET_WORD = (
    r"(?:password|passwd|passphrase|secret|token|api[_-]?key|access[_-]?key|"
    r"private[_-]?key|secret[_-]?key|credentials?|docker[_-]?auth[_-]?config)"
)
SECRET_HINTS = ("pass", "secret", "token", "key", "credential", "docker")
# The user and password of a container registry, in the "auth" field of its config. Some
# other configs name a login method there.
REGISTRY_LOGIN = (
    r"(?!(?:none|basic|bearer|digest|ntlm|token|jwt|oauth2?|required|optional|true|false)"
    r"(?![A-Za-z0-9+/=_-]))[A-Za-z0-9+/=_-]+"
)
SECRET_FIELD = re.compile(
    rf"(?:^|.*[_-])(?:{SECRET_WORD}|authorization|cookie|set-cookie)$"
    r"|.*(?:Token|Secret|Password|ApiKey|AccessKey|PrivateKey)$|^apikey$",
    re.IGNORECASE,
)

# Values of "type" in an API schema, which describe a secret and do not hold it.
SCHEMA_TYPES = {"array", "boolean", "integer", "null", "number", "object", "string"}


# Where a word starts. Text inside JSON can have an escape, such as \n, right before it.
AFTER_ESCAPE = r"(?<=\\[nrtbf])|(?<=\\u[0-9A-Fa-f]{4})"
START = rf"(?:\b|{AFTER_ESCAPE})"


def quoted_value() -> str:
    """Match a quoted value, also when it is inside JSON text once, twice or three times.

    Each time, the backslashes before a quote grow from n to 2n + 1. A quote with more of
    them than the opening one is part of the value.
    """
    options = []
    # First on one line. Then across lines, with a limit in case the quote never ends.
    for name, any_character, length in (("q", ".", "+"), ("m", r"[\s\S]", "{1,4000}")):
        for n in (0, 1, 3, 7):
            quote = f"(?P={name}{n})"
            escaped = rf"\\{{{2 * n + 2}}}|\\{{{n + 1}}}{quote}"
            options.append(
                rf"(?P<{name}{n}>\\{{{n}}}[\"'])"
                rf"(?:{escaped}|(?!{escaped}|{quote}){any_character}){length}{quote}"
            )
    # Otherwise, end at the first matching quote.
    options.append(r"(?P<q>\\*[\"'])(?:(?!(?P=q)).)+(?P=q)")
    options.append(r"(?P<m>\\*[\"'])(?:(?!(?P=m))[\s\S]){1,4000}(?P=m)")
    return "(?:" + "|".join(options) + ")"


def mask_value(match: re.Match[str]) -> str:
    """Keep the name in the first group, and the quotes around the value."""
    quote = next((q for q in match.groupdict().values() if q), "")
    return f"{match[1]}{quote}[masked secret]{quote}"


@dataclass(frozen=True)
class Rule:
    label: str
    pattern: re.Pattern[str]
    replacement: str | Callable[[re.Match[str]], str]
    # Lowercase text of which at least one must be present; saves most scans.
    hints: tuple[str, ...]


WINDOWS_USERS = r"\b[A-Za-z]:(?:\\+|/)Users(?:\\+|/)"
FOLDER_WORD = r"[^/\\\s\"'`:<>|]+"
RULES = (
    Rule(
        "private key",
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)",
            re.DOTALL,
        ),
        "[masked private key]",
        ("private key-----",),
    ),
    Rule(
        "image or binary data",
        re.compile(r"data:[\w.+-]+/[\w.+-]+;base64,[A-Za-z0-9+/=_-]+"),
        "[removed image or binary data]",
        (";base64,",),
    ),
    Rule(
        "credential",
        re.compile(
            START + r"(?:sk-[\w-]{16,}|gh[pousr]_\w{16,}|github_pat_\w{16,}|glpat-[\w-]{16,}"
            r"|xox[a-z]-[\w-]{10,}|(?:AKIA|ASIA)[A-Z0-9]{16}|AIza[\w-]{30,}"
            r"|ya29\.[\w-]{16,}|ATATT[\w=-]{16,}|npm_\w{20,}|hf_\w{20,}|figd_[\w-]{16,}"
            r"|eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*)"
        ),
        "[masked secret]",
        (
            "sk-", "ghp_", "gho_", "ghu_", "ghs_", "ghr_", "github_pat_", "glpat-", "xox",
            "akia", "asia", "aiza", "ya29.", "atatt", "npm_", "hf_", "figd_", "eyj",
        ),
    ),
    Rule(
        "credential",
        re.compile(START + r"(bearer|basic)\s+[A-Za-z0-9+/=._~-]{12,}", re.IGNORECASE),
        r"\1 [masked secret]",
        ("bearer", "basic"),
    ),
    Rule(
        "credential",
        # The name can be a quoted key, also inside JSON that is itself quoted.
        re.compile(
            START + r"((?:(?:set-)?cookie(?:\\*[\"'])?|authorization\\*[\"'])\s*:\s*(?:\\*[\"'])?)"
            r"(?!\[masked|(?:bearer|basic)\s)[^\r\n\"'\\]+",
            re.IGNORECASE,
        ),
        r"\1[masked secret]",
        ("cookie", "authorization"),
    ),
    Rule(
        "credential",
        re.compile(r"(://[^\s/:@\"']{0,256}:)[^\s/@\"']{1,512}(?=@)"),
        r"\1[masked secret]",
        ("://",),
    ),
    Rule(
        "credential",
        re.compile(
            rf"({SECRET_WORD}(?:\\*[\"'])?\s*(?:=|:)\s*)"
            rf"(?!\[masked)(?:{quoted_value()}|[^\s\"'\\,;&)}}\]]{{6,}})",
            re.IGNORECASE,
        ),
        mask_value,
        SECRET_HINTS,
    ),
    Rule(
        "credential",
        re.compile(
            rf"(--(?:[\w-]*-)?{SECRET_WORD}\s+)(?!\[masked|-)"
            rf"(?:{quoted_value()}|(?:\\+[ ]|[^\s\"'\\])+)",
            re.IGNORECASE,
        ),
        mask_value,
        SECRET_HINTS,
    ),
    Rule(
        "credential",
        re.compile(rf"((\\*[\"'])auth\2\s*:\s*\2){REGISTRY_LOGIN}(?=\2)", re.IGNORECASE),
        r"\1[masked secret]",
        ("auth",),
    ),
    Rule(
        "email address",
        re.compile(r"\b(?!git@)[\w.+-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b"),
        "[masked email]",
        ("@",),
    ),
    # User folders. These rules come last, so that the login name is masked before them.
    Rule(
        "user name",
        # On Windows the name can have spaces, when a folder follows it.
        re.compile(
            rf"({WINDOWS_USERS})(?!\[){FOLDER_WORD}(?:[ ]{FOLDER_WORD}){{1,3}}(?=[\\/])"
        ),
        r"\1[user]",
        ("users",),
    ),
    Rule(
        "user name",
        re.compile(rf"(/home/|/Users/|{WINDOWS_USERS})(?!\[){FOLDER_WORD}"),
        r"\1[user]",
        ("/home/", "users"),
    ),
)
BLOB_LENGTH = 1000
BLOB = re.compile(rf"[A-Za-z0-9+/=_-]{{{BLOB_LENGTH},}}")
SHARED_ACCOUNTS = {"admin", "administrator", "home", "root", "runner", "ubuntu", "user", "users"}
CACHE_LIMIT = 50_000_000  # characters


def login_rule(name: str) -> Rule | None:
    """Mask the login name anywhere, including in encoded folder names."""
    if len(name) < 4 or name.lower() in SHARED_ACCOUNTS:
        return None  # Too short or common to replace without damaging the text.
    words = [re.escape(word) for word in re.split(r"[^A-Za-z0-9]+", name) if word]
    if not words:
        return None
    pattern = rf"(?:(?<![A-Za-z0-9])|{AFTER_ESCAPE}){'[^A-Za-z0-9]'.join(words)}(?![A-Za-z0-9])"
    return Rule(
        "user name", re.compile(pattern, re.IGNORECASE), "[user]", (words[0].lower(),)
    )


def is_media_field(block: dict[str, Any], key: str) -> bool:
    """Whether this field holds the bytes of an image or other media, of any size."""
    if key == "base64":
        return True
    # OpenCode 2.x attachments name their media type "mime".
    return key == "data" and (
        "media_type" in block
        or "mimeType" in block
        or "mime" in block
        or "image" in str(block.get("type", ""))
    )


def is_secret_field(key: str) -> bool:
    return bool(SECRET_FIELD.match(key))


def describes_secret(key: str, item: Any) -> bool:
    """Whether a field below a secret name is known not to hold the secret itself."""
    if key == "secretName":
        return True  # Kubernetes: the name of an object that holds the secret.
    return key == "type" and isinstance(item, str) and item in SCHEMA_TYPES


def removed_field(
    block: dict[str, Any], key: str, inside_secret: bool
) -> tuple[str, str] | None:
    """The type and replacement of a field to remove whole, or None to look inside it."""
    item = block[key]
    if item in (None, "", []) or isinstance(item, (bool, dict)):
        return None
    if is_secret_field(key) or (inside_secret and not describes_secret(key, item)):
        return "credential", "[masked secret]"
    if key == "auth" and isinstance(item, str) and re.fullmatch(REGISTRY_LOGIN, item, re.I):
        return "credential", "[masked secret]"
    if isinstance(item, str) and is_media_field(block, key):
        return "image or binary data", "[removed image or binary data]"
    return None


class Masker:
    """Mask common secrets and personal details, counting each type."""

    def __init__(self, login: str | None = None) -> None:
        self.counts: Counter[str] = Counter()
        extra = login_rule(Path.home().name if login is None else login)
        self.rules = (*RULES[:-2], extra, *RULES[-2:]) if extra else RULES
        # Logs repeat the same long strings many times.
        self.cache: dict[str, tuple[str, Counter[str]]] = {}
        self.cache_size = 0

    def text(self, value: str, count: bool = True) -> str:
        known = self.cache.get(value)
        if known is None:
            known = self._mask(value)
            if len(value) >= 40:
                if self.cache_size > CACHE_LIMIT:
                    self.cache.clear()
                    self.cache_size = 0
                self.cache[value] = known
                self.cache_size += len(value)
        if count and known[1]:
            self.counts.update(known[1])
        return known[0]

    def _mask(self, value: str) -> tuple[str, Counter[str]]:
        found: Counter[str] = Counter()
        if len(value) >= BLOB_LENGTH:
            value, number = BLOB.subn("[removed image or binary data]", value)
            if number:
                found["image or binary data"] = number
        lowered = value.lower()
        for rule in self.rules:
            if any(hint in lowered for hint in rule.hints):
                value, number = rule.pattern.subn(rule.replacement, value)
                if number:
                    found[rule.label] += number
        return value, found

    def data(self, value: Any, inside_secret: bool = False) -> Any:
        """A fully masked copy, for the raw log."""
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, list):
            return [self.data(item, inside_secret) for item in value]
        if not isinstance(value, dict):
            return value
        result: dict[str, Any] = {}
        for key, item in value.items():
            safe_key = base = self.text(key)
            suffix = 2
            while safe_key in result:
                safe_key = f"{base} ({suffix})"
                suffix += 1
            removed = removed_field(value, key, inside_secret)
            if removed:
                self.counts[removed[0]] += 1
                result[safe_key] = removed[1]
            else:
                result[safe_key] = self.data(item, inside_secret or is_secret_field(key))
        return result


def fields_only(value: Any, inside_secret: bool = False) -> Any:
    """A copy without secret and media fields, but with names and text unchanged.

    Used before a record becomes text, where field names are harder to recognize.
    """
    if isinstance(value, list):
        return [fields_only(item, inside_secret) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        removed = removed_field(value, key, inside_secret)
        inside = inside_secret or is_secret_field(key)
        result[key] = removed[1] if removed else fields_only(item, inside)
    return result


# --- Reading sessions ------------------------------------------------------


@dataclass
class Session:
    tool: str
    id: str
    updated: float
    path: Path | None = None  # OpenCode keeps sessions in a database.
    note: str = ""  # A warning for the user about this choice of session.


@dataclass
class Event:
    role: str  # user, assistant, tool or result
    text: str
    name: str = ""


def read_records(path: Path) -> Iterator[Any]:
    """Yield JSONL records; an unreadable line is yielded as plain text."""
    with path.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            if not line.strip():
                continue
            try:
                yield json.loads(line)
            except ValueError:
                yield line.rstrip("\n")


def as_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(filter(None, (as_text(item) for item in content)))
    if isinstance(content, dict):
        if isinstance(content.get("text"), str):
            return content["text"]
        if "image" in str(content.get("type", "")):
            return "[image]"
        return json.dumps(content, ensure_ascii=False)
    return "" if content is None else str(content)


# Only wrappers that the tools add; other tags can be part of what the person typed.
INJECTED = re.compile(
    r"\s*<(system[-_]reminder|environment_context|user_instructions|INSTRUCTIONS|skill"
    r"|collaboration_mode|turn_aborted|subagent_notification|task-notification"
    r"|command-message|local-command-[a-z]+|user-prompt-submit-hook|ide_\w+"
    r"|timestamp|user_info|git_status|rules|attached_files|open_and_recently_viewed_files"
    r"|manually_attached_skills|agent_transcripts)(?:\s[^>]*)?>.*?</\1>",
    re.DOTALL,
)


def human_text(text: str) -> str:
    """Drop context that the tool added in front of what the person typed."""
    query = re.search(r"<user_query>(.*?)</user_query>", text, re.DOTALL)
    if query:
        # Cursor keeps the text of a slash command apart from what was typed.
        names = re.findall(r"^--- Cursor Command: (.+?) ---", text, re.MULTILINE)
        typed = query.group(1).strip()
        return f"{typed}\n\n[Cursor command: {', '.join(names)}]" if names else typed
    if text.lstrip().startswith("# AGENTS.md instructions"):
        return ""
    command = re.search(r"<command-name>(.*?)</command-name>", text, re.DOTALL)
    if command:
        args = re.search(r"<command-args>(.*?)</command-args>", text, re.DOTALL)
        return f"{command.group(1)} {args.group(1) if args else ''}".strip()
    while match := INJECTED.match(text):
        text = text[match.end():]
    return text.strip()


def message_events(role: str, content: Any) -> Iterator[Event]:
    """Events from a Claude Code, Codex, Cursor or Pi message."""
    blocks = content if isinstance(content, list) else [content]
    for block in blocks:
        kind = block.get("type", "") if isinstance(block, dict) else "text"
        if kind in ("tool_use", "toolCall"):
            args = block.get("input", block.get("arguments"))
            yield Event("tool", as_text(args), str(block.get("name", "")))
        elif kind == "tool_result":
            yield Event("result", as_text(block.get("content")))
        elif kind in ("text", "input_text", "output_text") or "image" in kind:
            text = as_text(block)
            text = human_text(text) if role == "user" else text.strip()
            if text:
                yield Event(role, text)


def cursor_ending(record: dict[str, Any]) -> str:
    """Why a Cursor turn stopped, or an empty string for a normal ending."""
    if record.get("type") != "turn_ended":
        return ""
    status = as_text(record.get("status"))
    stopped = re.search(r"error|fail|abort|cancel|interrupt", status, re.IGNORECASE)
    if not record.get("error") and not stopped:
        return ""
    return "\n".join(filter(None, (status, as_text(record.get("error")))))


def events(tool: str, records: Iterable[Any]) -> Iterator[Event]:
    for record in records:
        if isinstance(record, str) and tool == "cursor":
            yield Event("assistant", record)  # Older plain-text transcript.
        if not isinstance(record, dict):
            continue
        if tool == "opencode":
            yield from opencode_events(record)
            continue
        if tool == "codex" and "turns" in record:
            yield from codex_thread_events(record)
            continue
        if tool == "codex":
            if record.get("type") != "response_item":
                continue
            item = record.get("payload") or {}
            kind = str(item.get("type", ""))
            if kind.endswith("_call_output"):
                yield Event("result", as_text(item.get("output")))
            elif kind.endswith("_call"):
                args = item.get("arguments", item.get("input", item.get("action")))
                yield Event("tool", as_text(args), str(item.get("name", kind)))
            elif kind == "message" and item.get("role") in ("user", "assistant"):
                yield from message_events(item["role"], item.get("content"))
            continue
        if tool == "cursor" and (ending := cursor_ending(record)):
            yield Event("result", ending, "turn ended")
            continue
        message = record.get("message")
        if not isinstance(message, dict) or record.get("isMeta"):
            continue
        role = message.get("role") or record.get("role") or record.get("type")
        if role == "toolResult":
            yield Event("result", as_text(message.get("content")), str(message.get("toolName", "")))
        elif role in ("user", "assistant"):
            yield from message_events(role, message.get("content"))


def codex_thread_events(thread: dict[str, Any]) -> Iterator[Event]:
    """Events from the thread that Codex itself returns; see read_codex_thread."""
    for turn in thread.get("turns") or []:
        for item in turn.get("items") or []:
            kind = item.get("type")
            if kind == "userMessage":
                yield from message_events("user", item.get("content") or [])
            elif kind in ("agentMessage", "plan"):
                yield Event("assistant", as_text(item.get("text")))
            elif kind == "commandExecution":
                yield Event("tool", as_text(item.get("command")), "command")
                ending = f"[{item.get('status')}, exit code {item.get('exitCode')}]"
                output = as_text(item.get("aggregatedOutput")).rstrip()
                yield Event("result", f"{output}\n{ending}".lstrip())
            elif kind == "fileChange":
                changes = [
                    f"{change.get('path')}\n{as_text(change.get('diff'))}"
                    for change in item.get("changes") or []
                ]
                yield Event("tool", "\n".join(changes), f"file change, {item.get('status')}")
            elif kind in ("mcpToolCall", "dynamicToolCall"):
                name = ".".join(filter(None, (item.get("server"), item.get("tool"))))
                yield Event("tool", as_text(item.get("arguments")), name)
                result = item.get("error") or item.get("result") or item.get("contentItems")
                yield Event("result", as_text(result))
            elif kind not in ("reasoning", "sleep"):
                details = {key: value for key, value in item.items() if key not in ("id", "type")}
                yield Event("tool", as_text(details), str(kind))
        if turn.get("error"):
            yield Event("result", as_text(turn["error"]), "turn ended")


def opencode_error(error: Any) -> str:
    """OpenCode 2.x errors are objects with a message; 1.x errors are text."""
    if isinstance(error, dict):
        return as_text(error.get("message") or error)
    return as_text(error)


def opencode_v1_events(message: dict[str, Any]) -> Iterator[Event]:
    role = (message.get("info") or {}).get("role", "assistant")
    for part in message.get("parts") or []:
        if part.get("type") == "text" and not part.get("synthetic"):
            yield Event(role, str(part.get("text", "")))
        elif part.get("type") == "tool":
            state = part.get("state") or {}
            yield Event("tool", as_text(state.get("input")), str(part.get("tool", "")))
            yield Event("result", as_text(state.get("error") or state.get("output")))
    error = (message.get("info") or {}).get("error")
    if error:
        yield Event("result", as_text(error), "error")


def opencode_v2_events(message: dict[str, Any]) -> Iterator[Event]:
    kind = message.get("type")
    if kind == "user":
        yield Event("user", as_text(message.get("text")))
    elif kind == "assistant":
        for part in message.get("content") or []:
            if part.get("type") == "text":
                yield Event("assistant", as_text(part.get("text")))
            elif part.get("type") == "tool":
                state = part.get("state") or {}
                yield Event("tool", as_text(state.get("input")), str(part.get("name", "")))
                # An error state can also carry content; keep both.
                result = "\n".join(
                    filter(
                        None,
                        (
                            opencode_error(state["error"]) if state.get("error") else "",
                            as_text(state.get("content")),
                        ),
                    )
                )
                yield Event("result", result)
        if message.get("error"):
            yield Event("result", opencode_error(message["error"]), "error")
    elif kind == "shell" and message.get("status") != "running":
        # A settled shell command: the command itself, then its output and exit.
        yield Event("tool", as_text(message.get("command")), "shell")
        output = message.get("output")
        text = as_text(output.get("output") if isinstance(output, dict) else output)
        status = as_text(message.get("status"))
        exit_code = message.get("exit")
        ending = f"[{status}, exit code {exit_code}]" if exit_code is not None else f"[{status}]"
        yield Event("result", f"{text}\n{ending}".lstrip())
    # synthetic, system, idle and compaction messages are not conversation.


def opencode_events(export: dict[str, Any]) -> Iterator[Event]:
    for message in export.get("messages") or []:
        if "info" in message or "parts" in message:
            yield from opencode_v1_events(message)
        else:
            yield from opencode_v2_events(message)


# --- Finding sessions ------------------------------------------------------


def env_path(name: str, default: str) -> Path:
    return Path(os.environ.get(name) or Path.home() / default).expanduser()


def session_files(tool: str) -> list[Path]:
    if tool == "claude":
        files = env_path("CLAUDE_CONFIG_DIR", ".claude").glob("projects/*/*.jsonl")
    elif tool == "codex":
        files = env_path("CODEX_HOME", ".codex").glob("*sessions/**/rollout-*.jsonl")
    elif tool == "pi":
        agent = env_path("PI_CODING_AGENT_DIR", ".pi/agent")
        root = Path(os.environ.get("PI_CODING_AGENT_SESSION_DIR") or agent / "sessions")
        found = set(root.expanduser().glob("**/*.jsonl"))
        current = os.environ.get("PI_SESSION_FILE")
        if current and Path(current).is_file():
            found.add(Path(current))
        files = found
    else:
        base = Path.home() / ".cursor" / "projects"
        files = [
            path
            for pattern in ("*.jsonl", "*.txt", "*/*.jsonl")
            for path in base.glob(f"*/agent-transcripts/{pattern}")
        ]
    return [path for path in files if path.is_file()]


def session_id(tool: str, path: Path) -> str:
    if tool == "codex":
        return path.stem[-36:]
    if tool == "pi":
        return path.stem.split("_", 1)[-1]
    return path.stem


def current_id(tool: str) -> str:
    names = {
        "claude": "CLAUDE_CODE_SESSION_ID",
        "codex": "CODEX_THREAD_ID",
        "pi": "PI_SESSION_ID",
    }
    return os.environ.get(names.get(tool, ""), "")


def command_name(args: tuple[str, ...]) -> str:
    """The subcommand for messages: "session export", not just "session"."""
    return " ".join(args[:2]) if args[:1] == ("session",) else args[0]


def run_opencode(*args: str) -> str:
    executable = shutil.which("opencode")
    if not executable:
        raise ShareError("The opencode command was not found, so its sessions cannot be read.")
    # Large exports can be cut short when written to a pipe, so use a file.
    with tempfile.TemporaryFile() as output:
        try:
            result = subprocess.run(
                [executable, *args],
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.PIPE,
                timeout=90,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ShareError(f"opencode {command_name(args)} did not finish: {error}") from error
        output.seek(0)
        text = output.read().decode("utf-8", errors="replace")
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise ShareError(f"opencode {command_name(args)} failed: {Masker().text(detail)[-500:]}")
    return text


def opencode_sessions() -> list[Session]:
    text = run_opencode("session", "list", "--format", "json")
    try:
        rows = json.loads(text) if text.strip() else []
        return [
            Session(
                tool="opencode",
                id=row["id"],
                updated=row.get("updated", 0) / 1000,
            )
            for row in rows
        ]
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise ShareError("The opencode session list could not be understood.") from error


def find_sessions(tool: str | None) -> list[Session]:
    """Sessions of one tool, or of every tool found here, newest first."""
    found: list[Session] = []
    for name in [tool] if tool else TOOLS:
        if name == "opencode":
            try:
                found += opencode_sessions()
            except ShareError:
                if tool:
                    raise  # When searching everywhere, a missing tool is normal.
        else:
            found += [
                Session(name, session_id(name, path), path.stat().st_mtime, path)
                for path in session_files(name)
            ]
    # IDs end up in shell commands. No tool creates one with other characters.
    found = [session for session in found if SAFE_ID.fullmatch(session.id)]
    return sorted(found, key=lambda session: session.updated, reverse=True)


def is_codex_subagent(record: Any) -> bool:
    if not isinstance(record, dict) or record.get("type") != "session_meta":
        return False
    source = (record.get("payload") or {}).get("source")
    return isinstance(source, dict) and "subagent" in source


def codex_subagents() -> set[str]:
    """IDs that Codex's own index marks as subagents; empty if it cannot be read."""
    found: set[str] = set()
    for database in env_path("CODEX_HOME", ".codex").glob("state_*.sqlite"):
        try:
            rows = read_database(database, "SELECT id FROM threads WHERE source LIKE '%subagent%'")
        except sqlite3.Error:
            continue
        found.update(row[0] for row in rows)
    return found


def read_database(database: Path, query: str, *values: str) -> list[tuple[Any, ...]]:
    connection = sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    try:
        return connection.execute(query, values).fetchall()
    finally:
        connection.close()


# T3 Code runs the other tools and records which of their sessions a thread uses.
T3_DRIVERS = {
    "claudeAgent": "claude",
    "codex": "codex",
    "cursor": "cursor",
    "opencode": "opencode",
    "pi": "pi",
}


def t3_sessions(thread: str) -> list[tuple[str, str]]:
    """The (driver, session ID) pairs of a T3 Code thread, latest first."""
    database = env_path("T3CODE_HOME", ".t3") / "userdata" / "statev2.sqlite"
    if not database.is_file():
        return []
    try:
        rows = read_database(
            database,
            "SELECT driver, payload_json FROM orchestration_v2_projection_provider_threads "
            "WHERE thread_id = ? AND owner_node_id IS NULL "
            "ORDER BY last_run_ordinal DESC, updated_at DESC",
            thread,
        )
        found = [
            (driver, (json.loads(payload).get("nativeThreadRef") or {}).get("nativeId"))
            for driver, payload in rows
        ]
    except (sqlite3.Error, ValueError, AttributeError) as error:
        raise ShareError(f"The T3 Code thread list could not be read: {error}") from error
    return list(dict.fromkeys((driver, native) for driver, native in found if native))


def t3_current() -> tuple[str, str] | None:
    """The tool and session ID of the T3 Code thread this runs in, if any."""
    thread = os.environ.get("T3CODE_THREAD_ID")
    try:
        found = t3_sessions(thread) if thread else []
    except ShareError:
        return None
    return (T3_DRIVERS.get(found[0][0], ""), found[0][1]) if found else None


def pick_t3_session(wanted: str) -> Session | None:
    """The session behind a T3 Code thread link or ID, or None if it is neither."""
    parts = re.split(r"[?#]", wanted)[0].rstrip("/").split("/")
    thread = parts[-1]
    found: list[tuple[str, str]] = []
    for _ in range(3):  # Thread IDs can hold escaped text, which a link escapes again.
        found = t3_sessions(thread)
        if found or thread == unquote(thread):
            break
        thread = unquote(thread)
    if not found:
        if not wanted.startswith("t3-thread:"):
            return None
        marker = env_path("T3CODE_HOME", ".t3") / "userdata" / "environment-id"
        here = marker.read_text(encoding="utf-8").strip() if marker.is_file() else ""
        if len(parts) > 1 and parts[-2] != here:
            raise ShareError(
                "This T3 Code thread is on a different computer. Run the skill on that computer."
            )
        raise ShareError("This T3 Code thread was not found, or has no messages yet.")
    driver, native = found[0]
    if driver not in T3_DRIVERS:
        raise ShareError(f"This T3 Code thread ran on {driver}, which is not supported.")
    try:
        session = pick_session(T3_DRIVERS[driver], native)
    except ShareError as error:
        raise ShareError(
            f"This T3 Code thread is {T3_DRIVERS[driver]} session {native}, "
            "but the log of that session could not be read on this computer."
        ) from error
    if len(found) > 1:
        others = ", ".join(f"{T3_DRIVERS.get(name, name)} {other}" for name, other in found[1:])
        session.note = (
            "This T3 Code thread used more than one session, and only the latest is included. "
            f"Earlier: {others}."
        )
    return session


def list_sessions(tool: str | None, limit: int) -> list[dict[str, Any]]:
    """Recent chats, without opening any: the user has not agreed to that yet."""
    subagents = codex_subagents()
    rows: list[dict[str, Any]] = []
    t3_session = t3_current()
    for session in find_sessions(tool):
        if len(rows) >= limit:
            break
        current = (
            session.id == current_id(session.tool) or (session.tool, session.id) == t3_session
        )
        is_empty = session.path is not None and not session.path.stat().st_size
        if not current and (is_empty or (session.tool == "codex" and session.id in subagents)):
            continue
        rows.append(
            {
                "tool": session.tool,
                "id": session.id,
                "updated": datetime.fromtimestamp(session.updated).strftime("%Y-%m-%d %H:%M"),
                "current": current,
            }
        )
    return rows


def pick_session(tool: str | None, wanted: str) -> Session:
    """Find a chat by its ID, without opening it."""
    wanted = wanted.strip()
    if wanted.startswith("t3-thread:") and (session := pick_t3_session(wanted)):
        return session
    sessions = find_sessions(tool)
    for session in sessions:
        if session.id == wanted:
            return session
    for session in sessions:
        if len(session.id) >= 8 and session.id in wanted:
            return session
    # OpenCode lists one project only, but can export any session by ID.
    match = re.search(r"\bses_\w+", wanted)
    if match and tool in (None, "opencode"):
        return Session("opencode", match.group(), updated=0)
    # A T3 Code thread can also be given by its bare ID or web address.
    if tool is None and (session := pick_t3_session(wanted)):
        return session
    raise ShareError(
        "No matching session was found on this computer. Choose from the list instead."
    )


# --- Building the zip ------------------------------------------------------


def export_opencode(identifier: str) -> dict[str, Any]:
    try:
        # OpenCode 2.x groups this under `session`; 1.x has a top-level `export`.
        text = run_opencode("session", "export", identifier)
    except ShareError as current_error:
        try:
            text = run_opencode("export", identifier)
        except ShareError as legacy_error:
            # On 1.x the first command is unsupported; keep its error too.
            raise ShareError(f"{current_error}\n{legacy_error}") from None
    try:
        export = json.loads(text)
    except ValueError as error:
        raise ShareError("The opencode export could not be understood.") from error
    if not isinstance(export, dict):
        raise ShareError("The opencode export could not be understood.")
    return export


def load(session: Session) -> Iterable[Any]:
    if session.path is not None:
        return read_records(session.path)
    export = export_opencode(session.id)
    if not session.updated:
        session.updated = ((export.get("info") or {}).get("time") or {}).get("updated", 0) / 1000
    return [export]


def stop_process(process: subprocess.Popen[str]) -> None:
    """Stop a process and anything it started, such as the program behind a wrapper."""
    with contextlib.suppress(OSError):
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()


def read_codex_thread(identifier: str) -> dict[str, Any] | None:
    """Ask Codex for a thread, or return None to read the log instead.

    Codex reports the commands that really ran, with output and exit codes, where
    its log may hold only the script around them. The interface is experimental and
    can be blocked by a sandbox, so every failure falls back to the log.
    """
    executable = shutil.which("codex")
    if not executable:
        return None
    try:
        process = subprocess.Popen(
            [executable, "app-server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )
    except OSError:
        return None
    timer = threading.Timer(CODEX_READ_SECONDS, stop_process, [process])
    timer.start()
    client = {"name": "share-session", "version": "0"}
    requests = (
        {"id": 1, "method": "initialize", "params": {"clientInfo": client}},
        {"method": "initialized"},
        {
            "id": 2,
            "method": "thread/read",
            "params": {"threadId": identifier, "includeTurns": True},
        },
    )
    try:
        for request in requests:
            process.stdin.write(json.dumps(request) + "\n")
            process.stdin.flush()
            while "id" in request:
                line = process.stdout.readline()
                if not line:
                    return None
                answer = json.loads(line)
                if isinstance(answer, dict) and answer.get("id") == request["id"]:
                    break
        thread = (answer.get("result") or {}).get("thread") or {}
        return thread if any(turn.get("items") for turn in thread.get("turns") or []) else None
    except (OSError, ValueError, AttributeError):
        return None
    finally:
        timer.cancel()
        stop_process(process)
        for stream in (process.stdin, process.stdout):
            with contextlib.suppress(OSError):
                stream.close()
        process.wait()


def dump_record(tool: str, record: Any, masker: Masker) -> str:
    """One masked log line, or an empty string for a record to leave out."""
    if isinstance(record, str):
        text = masker.text(record)
        return text if tool == "cursor" else json.dumps({"unreadable_line": text})
    if (
        tool == "claude"
        and isinstance(record, dict)
        and record.get("type") in CLAUDE_PRIVATE_RECORDS
    ):
        return ""
    return json.dumps(masker.data(record), ensure_ascii=False)


def fenced(text: str) -> str:
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}text\n{text}\n{fence}"


def shorten(text: str) -> str:
    if len(text) <= TOOL_OUTPUT_LIMIT:
        return text
    half = TOOL_OUTPUT_LIMIT // 2
    hidden = len(text) - 2 * half
    return f"{text[:half]}\n[... {hidden} characters hidden, see raw/ ...]\n{text[-half:]}"


class Transcript:
    """Readable version of the conversation, built one record at a time."""

    def __init__(self, tool: str, masker: Masker) -> None:
        self.tool = tool
        self.masker = masker
        self.parts = ["# Conversation"]
        self.speaker = ""
        self.has_user = False

    def add(self, record: Any) -> None:
        for event in events(self.tool, [fields_only(record)]):
            # Mask before shortening, so that a cut cannot hide part of a secret.
            # The same text is counted when the raw record is masked.
            text = self.masker.text(event.text, count=False)
            if event.role in ("user", "assistant"):
                self.has_user = self.has_user or event.role == "user"
                if event.role != self.speaker:
                    self.parts.append(f"## {event.role.capitalize()}")
                self.speaker = event.role
                self.parts.append(text)
                continue
            if self.speaker == "user":
                self.speaker = ""
            label = "Tool" if event.role == "tool" else "Result"
            name = f": {self.masker.text(event.name, count=False)}" if event.name else ""
            self.parts.append(f"**{label}{name}**\n\n{fenced(shorten(text))}")

    def render(self) -> str:
        return "\n\n".join(self.parts) + "\n"


class Versions:
    """Models and tool versions named in the log, in order of appearance."""

    def __init__(self, tool: str) -> None:
        self.tool = tool
        self.models: dict[str, None] = {}
        self.versions: dict[str, None] = {}

    @staticmethod
    def _add(target: dict[str, None], value: Any) -> None:
        if isinstance(value, str) and value and value != "<synthetic>":
            target[value] = None

    def add(self, record: Any) -> None:
        if not isinstance(record, dict):
            return
        if self.tool == "opencode":
            self._add(self.versions, (record.get("info") or {}).get("version"))
            for message in record.get("messages") or []:
                self._add(self.models, (message.get("info") or {}).get("modelID"))
                model = message.get("model")
                if isinstance(model, dict):
                    self._add(self.models, model.get("id"))
            return
        source = record.get("payload" if self.tool == "codex" else "message")
        if isinstance(source, dict):
            self._add(self.models, source.get("model"))
            self._add(self.versions, source.get("cli_version"))
        if self.tool == "claude":
            self._add(self.versions, record.get("version"))


def ai_workflows_info(root: Path) -> dict[str, Any]:
    def git(*args: str) -> str | None:
        try:
            result = subprocess.run(
                ["git", "-C", str(root), *args], capture_output=True, text=True, timeout=10
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        return result.stdout.strip() if result.returncode == 0 else None

    packages = {}
    for path in sorted([*root.glob("*/SKILL.md"), *root.glob("skills/*/SKILL.md")]):
        match = re.search(r"^version:\s*(\S+)", path.read_text(encoding="utf-8"), re.MULTILINE)
        packages[path.parent.name] = match.group(1) if match else "unknown"
    status = git("status", "--porcelain")
    return {
        "commit": git("rev-parse", "HEAD"),
        "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "local_changes": None if status is None else bool(status),
        "packages": packages,
    }


def write_lines(archive: zipfile.ZipFile, name: str, lines: Iterable[str]) -> int:
    """Stream lines into the archive, so that huge logs do not fill the memory."""
    count = 0
    with archive.open(name, "w", force_zip64=True) as stream:
        for line in lines:
            count += 1
            if line:
                stream.write(line.encode("utf-8", errors="replace") + b"\n")
    return count


def codex_subagent_logs(parent: str) -> tuple[list[Path], int]:
    """Logs of a Codex session's subagents and of theirs, and how many logs were unreadable."""
    unreadable = 0
    children: dict[str, list[Path]] = {}
    for path in session_files("codex"):
        try:
            record = next(read_records(path), None)
        except OSError:
            unreadable += 1
            continue
        if is_codex_subagent(record):
            payload = record["payload"]
            subagent = payload["source"]["subagent"]
            spawn = subagent.get("thread_spawn") if isinstance(subagent, dict) else None
            starter = payload.get("parent_thread_id") or (spawn or {}).get("parent_thread_id")
            children.setdefault(str(starter), []).append(path)
    found: list[Path] = []
    waiting = [parent]
    while waiting:
        for path in children.pop(waiting.pop(), []):
            found.append(path)
            waiting.append(session_id("codex", path))
    return sorted(found), unreadable


def add_extra_logs(archive: zipfile.ZipFile, session: Session, masker: Masker) -> list[str]:
    """Add subagent logs and saved tool output; return warnings."""
    tool = session.tool
    if tool == "codex":
        logs, unreadable = codex_subagent_logs(session.id)
        for path in logs:
            lines = (dump_record(tool, item, masker) for item in read_records(path))
            write_lines(archive, f"raw/subagents/{path.name}", lines)
        if unreadable:
            return [
                f"{unreadable} other Codex log(s) could not be read, "
                "so subagent logs may be missing."
            ]
        return []
    if session.path is None or tool not in ("claude", "cursor"):
        return []
    folder = session.path.with_suffix("") if tool == "claude" else session.path.parent
    if tool == "cursor" and folder.name != session.id:
        return []  # Older layout: the folder is shared by all sessions.
    skipped = 0
    for path in sorted([*folder.glob("subagents/**/*.jsonl"), *folder.glob("tool-results/*")]):
        if path.is_symlink() or not path.is_file():
            continue
        name = f"raw/{masker.text(path.relative_to(folder).as_posix())}"
        if path.suffix == ".jsonl":
            records = read_records(path)
            write_lines(archive, name, (dump_record(tool, item, masker) for item in records))
            continue
        if (mimetypes.guess_type(path.name)[0] or "").startswith("image/"):
            skipped += 1  # Some image formats, such as SVG, are readable as text.
            continue
        try:
            archive.writestr(name, masker.text(path.read_text(encoding="utf-8")))
        except UnicodeDecodeError:
            skipped += 1
    if skipped:
        return [f"Left out {skipped} image or other non-text file(s) that cannot be masked."]
    return []


def is_synced(folder: Path) -> bool:
    """Tell whether a cloud service is known to copy this folder off the computer."""
    folder = folder.resolve()
    if any(SYNCED_FOLDER.match(part) for part in folder.parts):
        return True
    roots = [os.environ.get(name) for name in ONEDRIVE_VARIABLES]
    return any(folder.is_relative_to(Path(root).resolve()) for root in roots if root)


def suggest_path() -> Path | None:
    # Not the Desktop: OneDrive and iCloud often sync it.
    for folder in (Path.home() / "Downloads", Path.home()):
        if folder.is_dir() and os.access(folder, os.W_OK) and not is_synced(folder):
            return folder.resolve() / f"ai-session-{datetime.now():%Y%m%d-%H%M%S}.zip"
    return None


def output_path(out: str) -> Path:
    target = Path(out).expanduser()
    if target.is_dir():
        raise ShareError(f"{target} is a folder. Give the full path of a new .zip file.")
    if target.suffix.lower() != ".zip":
        raise ShareError(f"{target} does not end in .zip. Give the full path of a new .zip file.")
    refuse_synced(target.parent)
    return target


def refuse_synced(folder: Path) -> None:
    if is_synced(folder):
        raise ShareError(
            f"{folder} is synced to a cloud service, which would upload the file. "
            "Choose another folder."
        )


@contextlib.contextmanager
def new_file(target: Path) -> Iterator[IO[bytes]]:
    """Create a private file at exactly this path, and leave nothing there if it fails."""
    try:
        descriptor = os.open(
            target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600
        )
    except OSError as error:
        raise ShareError(f"The file could not be saved: {error}") from error
    try:
        with os.fdopen(descriptor, "wb") as output:
            yield output
    except BaseException:  # Also when the user cancels.
        target.unlink(missing_ok=True)
        raise


def show(tool: str | None, wanted: str, whole: bool = False) -> str:
    session = pick_session(tool, wanted)
    conversation = Transcript(session.tool, Masker())
    thread = read_codex_thread(session.id) if session.tool == "codex" else None
    for record in [thread] if thread else load(session):
        conversation.add(record)
    text = conversation.render()
    if whole or len(text) <= SHOW_LIMIT:
        return text
    return f"[... earlier conversation hidden ...]\n{text[-SHOW_LIMIT:]}"


def bundle(tool: str | None, wanted: str, summary_file: str, out: str) -> dict[str, Any]:
    try:
        summary = Path(summary_file).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError) as error:
        raise ShareError(f"The summary file could not be read: {error}") from error
    if not summary:
        raise ShareError("The summary file is empty.")

    session = pick_session(tool, wanted)
    tool = session.tool
    target = output_path(out)
    masker = Masker()
    conversation = Transcript(tool, masker)
    versions = Versions(tool)
    thread = read_codex_thread(session.id) if tool == "codex" else None
    if thread:
        conversation.add(thread)

    def masked_lines() -> Iterator[str]:
        for record in load(session):
            if not thread:
                conversation.add(record)
            versions.add(record)
            yield dump_record(tool, record, masker)

    suffix = ".json" if session.path is None else session.path.suffix
    with new_file(target) as output, zipfile.ZipFile(
        output, "w", zipfile.ZIP_DEFLATED
    ) as archive:
        if not write_lines(archive, f"raw/session{suffix}", masked_lines()):
            raise ShareError("The session log is empty.")
        if thread:
            # It can hold output that the log does not. Most text is in both, so
            # keep the higher count of each type, as a lower bound, instead of a sum.
            log_counts, masker.counts = masker.counts, Counter()
            write_lines(archive, "raw/codex-thread.json", [dump_record(tool, thread, masker)])
            masker.counts |= log_counts
        warnings = add_extra_logs(archive, session, masker)
        if session.note:
            warnings.append(session.note)
        if not conversation.has_user:
            warnings.append(
                "No user messages were recognized, so transcript.md may be incomplete. "
                "The log in raw/ is still included."
            )
        if tool == "cursor":
            warnings.append("Cursor does not save tool results, models or versions in its logs.")
        updated = datetime.fromtimestamp(session.updated).astimezone()
        environment = {
            "tool": tool,
            "session_id": session.id,
            "transcript_source": "codex app-server" if thread else "session log",
            "last_updated": updated.isoformat("T", "seconds"),
            "models": list(versions.models),
            "tool_versions": list(versions.versions),
            "operating_system": platform.platform(),
            "ai_workflows": ai_workflows_info(Path(__file__).resolve().parents[2]),
            "warnings": warnings,
        }
        archive.writestr("summary.md", masker.text(summary) + "\n")
        archive.writestr(
            "transcript.md", conversation.render().encode("utf-8", errors="replace")
        )
        archive.writestr(
            "environment.json", json.dumps(masker.data(environment), indent=2) + "\n"
        )
        files = archive.namelist()
    return {
        "path": str(target.resolve()),
        "size_kb": max(1, target.stat().st_size // 1024),
        "files": files,
        "redactions": dict(masker.counts),
        "warnings": warnings,
    }


REPOSITORY = "flightctl/ai-workflows"
NEW_ISSUE_PLACE = f"new issue in {REPOSITORY}"
COMMENT_PLACE = re.compile(
    rf"comment on https://github\.com/{REPOSITORY}/issues/([0-9]+)(?: \(.*\))?"
)


def payload(draft: str, shown: str, out: str) -> dict[str, Any]:
    """Turn the draft that the user saw into a GitHub request, with its text unchanged."""
    try:
        text = Path(draft).read_text(encoding="utf-8")
        seen = Path(shown).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ShareError(f"The draft could not be read: {error}") from error
    if text != seen:
        raise ShareError("The draft is not the same as the one that the user last saw.")
    match = re.fullmatch(r"Title:(.*)\nGoes to:(.*)\n((?s:.*))", text)
    title, place, body = match.groups() if match else ("", "", "")
    title, place, body = title.strip(), place.strip(), body.strip("\n")
    if not title or not body.strip():
        raise ShareError("The draft needs a title line, a place line, and text below them.")
    comment = COMMENT_PLACE.fullmatch(place)
    if (not comment and place != NEW_ISSUE_PLACE) or bool(comment) != (title == "none"):
        raise ShareError(
            f'The place must be "{NEW_ISSUE_PLACE}" with a title, or '
            f'"comment on https://github.com/{REPOSITORY}/issues/<number>" with the title "none".'
        )
    endpoint = f"repos/{REPOSITORY}/issues"
    if comment:
        endpoint += f"/{comment[1]}/comments"
    request = {"body": body} if comment else {"title": title, "body": body}
    with new_file(Path(out)) as output:
        output.write(json.dumps(request, ensure_ascii=False, indent=2).encode("utf-8"))
    return {"path": str(Path(out).resolve()), "endpoint": endpoint}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Package an AI assistant session for debugging.")
    commands = parser.add_subparsers(dest="command", required=True)
    list_parser = commands.add_parser("list", help="show recent sessions")
    list_parser.add_argument("--limit", type=int, default=10)
    show_parser = commands.add_parser("show", help="print the end of a conversation")
    show_parser.add_argument("--out", help="write the whole conversation to this new file")
    path_parser = commands.add_parser("save-path", help="suggest where to save the zip")
    bundle_parser = commands.add_parser("bundle", help="create the zip")
    bundle_parser.add_argument("--summary-file", required=True)
    bundle_parser.add_argument("--out", required=True, help="the exact .zip file to create")
    payload_parser = commands.add_parser("payload", help="prepare the approved draft for GitHub")
    for name in ("--draft", "--shown", "--out"):
        payload_parser.add_argument(name, required=True)
    for command in (show_parser, path_parser, bundle_parser):
        command.add_argument("--session", required=True, help="ID, or a link that contains it")
    for command in (list_parser, show_parser, path_parser, bundle_parser):
        command.add_argument("--tool", choices=TOOLS, help="search one tool only")
    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            result: Any = list_sessions(args.tool, args.limit)
        elif args.command == "save-path":
            session, path = pick_session(args.tool, args.session), suggest_path()
            result = {
                "path": str(path) if path else None,
                "tool": session.tool,
                "session_id": session.id,
                "note": session.note,
            }
        elif args.command == "show":
            if not args.out:
                print(show(args.tool, args.session))
                return 0
            target = Path(args.out).expanduser()
            refuse_synced(target.parent)
            text = show(args.tool, args.session, whole=True)
            with new_file(target) as output:
                output.write(text.encode("utf-8", errors="replace"))
            result = {"path": str(target.resolve())}
        elif args.command == "payload":
            result = payload(args.draft, args.shown, args.out)
        else:
            result = bundle(args.tool, args.session, args.summary_file, args.out)
    except (ShareError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


def stop(*_: object) -> None:
    sys.exit(143)  # An ordinary exit, so that new_file removes an unfinished file.


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, stop)
    sys.exit(main())
