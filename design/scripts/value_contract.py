#!/usr/bin/env python3
"""Epic Value Contract parsing and validation for the design workflow.

The contract is a fenced JSON block inside an epic's
``## Epic Value Contract`` section.  Its schema is:

``user_outcome``
    Non-empty string.
``user_facing_surface``
    Non-empty string.
``standalone_validation``
    Non-empty array of non-empty step strings.
``dependencies``
    Array of positive epic indices (integers).  An empty array means
    no predecessor epics.

The parser is intentionally strict: unknown fields, duplicate keys,
malformed JSON, multiple contract blocks, and non-whitespace content
outside the JSON block are rejected.  This keeps the gate fail-closed
instead of interpreting ambiguous prose.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

VALUE_CONTRACT_SECTION = "Epic Value Contract"
_REQUIRED_FIELDS = {
    "user_outcome",
    "user_facing_surface",
    "standalone_validation",
    "dependencies",
}

_JSON_FENCE_START = re.compile(r"^\s*```json\s*$", re.IGNORECASE)
_FENCE_END = re.compile(r"^\s*```\s*$")
_SIZE_RE = re.compile(r"\*\*T-Shirt Size:\*\*[ \t]*(\S+)")
EPIC_LIST_PATTERN = (
    r"\d+(?:\s*(?:(?:,\s*)?(?:and|&)|,)\s*(?:Epics?\s+)?\d+)*")
_EPIC_REF_RE = re.compile(
    rf"(?:Epics|Epic)\s+({EPIC_LIST_PATTERN})", re.IGNORECASE)

# Placeholder/missing-value markers for required string fields.
_MISSING_VALUE_RE = re.compile(
    r"^(?:none|n/a|na|not\s+applicable|tbd|todo)"
    r"(?:\s+(?:yet|for\s+now|currently|at\s+this\s+time))?"
    r"(?:\s*[—–\-:(,].*)?\.?$"
    r"|^[—–-]+$",
    re.IGNORECASE,
)

# Test-only validation phrases.  A contract is rejected when every
# validation step matches one of these forms.
_INVALID_VALIDATION_RE = re.compile(
    r"^(?:"
    r"(?:(?:only|just)\s+)?"
    r"(?:(?:run|execute|perform|do|validate|verify|use|using)\b[\s,]*"
    r"(?:(?:by|with|via)\s+)?"
    r"(?:(?:running|executing|performing|using)\s+)?)?"
    r"(?:only\s+|just\s+)?"
    r"(?:the\s+)?"
    r"(?:"
    r"unit(?:\s*(?:/|\+|&|,|and|plus|with)\s*|\s+)integration\s+"
    r"(?:tests?(?:\s+suite)?|testing)"
    r"|integration(?:\s*(?:/|\+|&|,|and|plus|with)\s*|\s+)unit\s+"
    r"(?:tests?(?:\s+suite)?|testing)"
    r"|(?:(?:unit|integration|automated)\s+)*"
    r"(?:tests?(?:\s+suite)?|testing)"
    r"(?:\s*(?:/|\+|&|,|and|plus|with)\s*"
    r"(?:(?:the\s+)?(?:unit|integration|automated)\s+)*"
    r"(?:tests?(?:\s+suite)?|testing))*"
    r"|direct\s+database\s+inspection"
    r"|database\s+inspection"
    r")"
    r"(?:\s+only|\s+alone|\s+by\s+themselves|\s+exclusively)?"
    r"(?:\s+to\s+(?:verify|validate|check|confirm)\b"
    r"(?:(?!\bthen\b)[^.!?;])*)?"
    r"|not\s+possible\b.*"
    r")"
    r"(?:\s+(?:for\s+now|currently|at\s+this\s+time|at\s+this\s+stage|yet))?"
    r"\.?$",
    re.IGNORECASE,
)


class _DuplicateKeyError(ValueError):
    """Raised when a JSON object contains duplicate keys."""


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKeyError(key)
        result[key] = value
    return result


def _has_removed_status(path: Path) -> bool:
    """Return True when the file's frontmatter has ``status: removed``."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            if handle.readline().rstrip("\n") != "---":
                return False
            for line in handle:
                line = line.rstrip("\n")
                if line == "---":
                    break
                if line.strip().lower() == "status: removed":
                    return True
    except OSError:
        return False
    return False


def _parse_epic_index(filename: str) -> int | None:
    match = re.match(r"epic-(\d+)", filename)
    return int(match.group(1)) if match else None


def _extract_title(path: Path) -> str:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            in_frontmatter = False
            for line in handle:
                stripped = line.strip()
                if stripped == "---":
                    in_frontmatter = not in_frontmatter
                    continue
                if in_frontmatter:
                    continue
                if stripped.startswith("# "):
                    return stripped[2:].strip()
    except OSError:
        pass
    return path.stem


def _extract_size(text: str) -> str:
    match = _SIZE_RE.search(text)
    return match.group(1) if match else ""


def _scan_contract_sections(text: str) -> list[str]:
    """Return every ``## Epic Value Contract`` section body."""
    lines = text.splitlines()
    in_frontmatter = False
    seen_title = False
    in_fence = False
    in_section = False
    sections: list[str] = []
    current: list[str] = []

    for line in lines:
        stripped = line.strip()
        if stripped == "---" and not seen_title and not in_fence:
            in_frontmatter = not in_frontmatter
            continue
        if in_frontmatter:
            continue
        if stripped.startswith("```"):
            in_fence = not in_fence
            if in_section:
                current.append(line)
            continue
        if in_fence:
            if in_section:
                current.append(line)
            continue
        if stripped.startswith("## "):
            if in_section:
                sections.append("\n".join(current).strip())
                current = []
                in_section = False
            if stripped[3:].strip() == VALUE_CONTRACT_SECTION:
                in_section = True
            continue
        if stripped.startswith("# "):
            seen_title = True
            continue
        if in_section:
            current.append(line)

    if in_section:
        sections.append("\n".join(current).strip())
    return sections


def _extract_contract_section(text: str) -> str | None:
    """Extract the first ``## Epic Value Contract`` section, or None."""
    sections = _scan_contract_sections(text)
    return sections[0] if sections else None


def has_duplicate_contract_sections(text: str) -> bool:
    """Return True when *text* has more than one contract section."""
    return len(_scan_contract_sections(text)) > 1


def _extract_json_blocks(section_text: str) -> list[str]:
    """Return JSON fenced blocks, rejecting other section content."""
    blocks: list[str] = []
    buffer: list[str] | None = None
    outside: list[str] = []

    for line in section_text.splitlines():
        if buffer is None:
            if _JSON_FENCE_START.match(line):
                buffer = []
            elif line.strip():
                outside.append(line)
        else:
            if _FENCE_END.match(line):
                blocks.append("\n".join(buffer))
                buffer = None
            else:
                buffer.append(line)

    if buffer is not None:
        raise ValueError("unterminated JSON code fence")
    if outside:
        raise ValueError("unexpected content outside the JSON block")
    return blocks


def _is_missing_string(value: Any) -> bool:
    return (not isinstance(value, str) or not value.strip()
            or bool(_MISSING_VALUE_RE.match(value.strip())))


_LIST_MARKER_RE = re.compile(r"^\s*(?:\d+[.)]|[-*+])\s+")
_COORDINATED_ACTION_RE = re.compile(
    r"(?:\s*(?:,|&|\+)|\s+\b(?:and|then|with)\b)\s+"
    r"(?=(?:the\s+)?(?:run|execute|perform|open|verify|check|use|call|"
    r"invoke|exercise|validate|test|start|stop|create|delete|update|"
    r"apply|configure|install|deploy|navigate|go|click|select|enter|"
    r"submit|ensure|confirm|inspect|review|read|write|build|make|add|"
    r"remove|set|get|list|describe|show|view|wait|log|sign|enable|"
    r"disable|register|fetch|query|request|send|receive|compare|assert|"
    r"e2e\s+tests?|ui\s+tests?|api\s+tests?|cli\s+tests?|"
    r"manual\s+tests?|acceptance\s+tests?|regression\s+tests?|"
    r"smoke\s+tests?|sanity\s+tests?|exploratory\s+tests?)\b)"
    r"|\s*\bthen\b\s+",
    re.IGNORECASE,
)
_QUALIFIER_SUFFIX_RE = re.compile(
    r"\s+(?:for|in|within|against|on)\s+"
    r"(?:the\s+)?[\w.,-]+(?:\s+[\w.,-]+){0,6}$",
    re.IGNORECASE,
)
_WITH_QUALIFIER_SUFFIX_RE = re.compile(
    r"\s+(?:with|using|via)\s+"
    r"(?!(?:the\s+)?(?:[\w.-]+\s+){0,2}(?:api|ui|cli|e2e|manual)\b)"
    r"(?:the\s+)?[\w.,-]+(?:\s+[\w.,-]+){0,6}$",
    re.IGNORECASE,
)
_CONTINUATION_START_RE = re.compile(
    r"^(?:and|or|but|to|with|for|by|that|which|when|while|after|before|"
    r"into|from|on|in|of|as|at|than)\b",
    re.IGNORECASE,
)
_STEP_START_RE = re.compile(
    r"^(?:run|execute|perform|open|verify|check|use|call|invoke|exercise|"
    r"validate|test|start|stop|create|delete|update|apply|configure|"
    r"install|deploy|navigate|go|click|select|enter|submit|ensure|"
    r"confirm|inspect|review|read|write|build|make|add|remove|set|"
    r"get|list|describe|show|view|wait|log|sign|enable|disable|"
    r"register|fetch|query|request|send|receive|compare|assert)\b",
    re.IGNORECASE,
)


def _split_step_text(text: str) -> list[str]:
    """Split a validation step into individual actions."""
    raw_steps: list[str] = []
    current = ""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        marker = _LIST_MARKER_RE.match(stripped)
        if marker:
            if current:
                raw_steps.append(current)
            current = stripped[marker.end():].strip()
            continue
        if not current:
            current = stripped
            continue
        if _CONTINUATION_START_RE.match(stripped):
            current = f"{current} {stripped}"
            continue
        if _STEP_START_RE.match(stripped):
            raw_steps.append(current)
            current = stripped
            continue
        current = f"{current} {stripped}"
    if current:
        raw_steps.append(current)

    steps: list[str] = []
    for raw in raw_steps:
        for segment in re.split(r"(?<=[.!?])\s+|;", raw):
            segment = re.sub(r"^\s*(?:then|next|finally|also)\s+", "",
                             segment.strip(), flags=re.IGNORECASE)
            if not segment:
                continue
            for action in _COORDINATED_ACTION_RE.split(segment):
                action = action.strip()
                stripped = _QUALIFIER_SUFFIX_RE.sub("", action)
                stripped = _WITH_QUALIFIER_SUFFIX_RE.sub("", stripped)
                stripped = re.sub(r"[\s,]+(?:and|then|also)?$", "",
                                  stripped, flags=re.IGNORECASE)
                if stripped and _INVALID_VALIDATION_RE.match(stripped):
                    steps.append(stripped)
                elif action:
                    steps.append(action)
    return steps


def split_epic_list(text: str) -> list[str]:
    """Split a captured epic list into numeric references."""
    refs: list[str] = []
    for part in re.split(r"\s*(?:,|and|&)\s*", text.strip(),
                         flags=re.IGNORECASE):
        match = re.fullmatch(r"(?:Epics?\s+)?(\d+)", part.strip(),
                             re.IGNORECASE)
        if match:
            refs.append(match.group(1))
    return refs


def _extract_epic_refs(text: str) -> list[str]:
    """Extract all epic references from *text* using the list grammar."""
    refs: list[str] = []
    for match in _EPIC_REF_RE.finditer(text):
        refs.extend(split_epic_list(match.group(1)))
    return refs


def _is_test_only_validation(steps: list[str]) -> bool:
    """Return True when every validation step is test-only."""
    segments: list[str] = []
    for step in steps:
        segments.extend(_split_step_text(step))
    if not segments:
        return True
    return all(_INVALID_VALIDATION_RE.match(segment)
               for segment in segments)


def _violation(code: str, message: str) -> dict[str, str]:
    return {"code": code, "message": message}


def parse_contract_section(
    section_text: str | None,
) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    """Parse and validate one epic's contract section.

    Returns ``(contract, violations)``. ``contract`` is None when the
    section is missing or structurally invalid.
    """
    if section_text is None:
        return None, [_violation(
            "missing_value_contract",
            f"missing '## {VALUE_CONTRACT_SECTION}' section",
        )]

    lines = section_text.lstrip().splitlines()
    if lines and lines[0].strip() == f"## {VALUE_CONTRACT_SECTION}":
        section_text = "\n".join(lines[1:])

    try:
        blocks = _extract_json_blocks(section_text)
    except ValueError as exc:
        return None, [_violation("invalid_value_contract", str(exc))]

    if not blocks:
        return None, [_violation(
            "missing_value_contract",
            "Epic Value Contract section has no JSON block",
        )]
    if len(blocks) > 1:
        return None, [_violation(
            "invalid_value_contract",
            "Epic Value Contract section has multiple JSON blocks",
        )]

    try:
        contract = json.loads(
            blocks[0], object_pairs_hook=_no_duplicate_keys)
    except _DuplicateKeyError as exc:
        return None, [_violation(
            "invalid_value_contract",
            f"duplicate JSON key: {exc}",
        )]
    except json.JSONDecodeError as exc:
        return None, [_violation(
            "invalid_value_contract",
            f"invalid JSON: {exc}",
        )]

    if not isinstance(contract, dict):
        return None, [_violation(
            "invalid_value_contract",
            "contract must be a JSON object",
        )]

    violations: list[dict[str, str]] = []
    keys = set(contract)
    unknown = keys - _REQUIRED_FIELDS
    if unknown:
        violations.append(_violation(
            "unknown_contract_fields",
            f"unknown contract fields: {', '.join(sorted(unknown))}",
        ))

    if "user_outcome" not in contract:
        violations.append(_violation(
            "missing_user_outcome", "missing user_outcome"))
    elif _is_missing_string(contract["user_outcome"]):
        violations.append(_violation(
            "missing_user_outcome", "user_outcome must be a non-empty string"))

    if "user_facing_surface" not in contract:
        violations.append(_violation(
            "missing_user_facing_surface", "missing user_facing_surface"))
    elif _is_missing_string(contract["user_facing_surface"]):
        violations.append(_violation(
            "missing_user_facing_surface",
            "user_facing_surface must be a non-empty string"))

    if "standalone_validation" not in contract:
        violations.append(_violation(
            "missing_standalone_validation",
            "missing standalone_validation"))
    else:
        steps = contract["standalone_validation"]
        if not isinstance(steps, list) or not steps:
            violations.append(_violation(
                "missing_standalone_validation",
                "standalone_validation must be a non-empty array",
            ))
        else:
            bad_steps = [
                step for step in steps
                if not isinstance(step, str) or not step.strip()
                or _is_missing_string(step)
            ]
            if bad_steps:
                violations.append(_violation(
                    "invalid_standalone_validation",
                    "standalone_validation entries must be non-empty strings",
                ))
            elif _is_test_only_validation(steps):
                violations.append(_violation(
                    "non_user_facing_validation",
                    "standalone_validation is test-only",
                ))

    if "dependencies" not in contract:
        violations.append(_violation(
            "missing_dependencies", "missing dependencies"))
    else:
        deps = contract["dependencies"]
        if not isinstance(deps, list):
            violations.append(_violation(
                "invalid_dependencies",
                "dependencies must be an array of epic indices",
            ))
        else:
            seen: set[int] = set()
            for dep in deps:
                if (not isinstance(dep, int) or isinstance(dep, bool)
                        or dep <= 0):
                    violations.append(_violation(
                        "invalid_dependency",
                        f"invalid dependency entry: {dep!r}",
                    ))
                    continue
                if dep in seen:
                    violations.append(_violation(
                        "invalid_dependency",
                        f"duplicate dependency: Epic {dep}",
                    ))
                    continue
                seen.add(dep)

    return contract, violations


def _discover_epics(artifacts_dir: Path) -> list[Path]:
    stories_dir = artifacts_dir / "06-stories"
    if not stories_dir.is_dir():
        return []
    return sorted(
        stories_dir.glob("epic-*.md"),
        key=lambda path: (_parse_epic_index(path.name) or 0, path.name),
    )


def validate_epic_files(epic_files: list[Path]) -> dict[str, Any]:
    """Validate the given epic files and return a result dict."""
    active_indices: set[int] = set()
    for path in epic_files:
        idx = _parse_epic_index(path.name)
        if idx is not None and not _has_removed_status(path):
            active_indices.add(idx)

    results: list[dict[str, Any]] = []
    all_valid = True

    for path in epic_files:
        idx = _parse_epic_index(path.name)
        entry: dict[str, Any] = {
            "file": path.name,
            "epic_index": idx,
            "title": _extract_title(path),
            "size": "",
            "active": True,
            "valid": True,
            "violations": [],
        }
        if _has_removed_status(path):
            entry["active"] = False
            entry["skipped"] = True
            results.append(entry)
            continue

        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            entry["valid"] = False
            entry["violations"].append(_violation(
                "unreadable_epic", f"cannot read {path.name}: {exc}"))
            all_valid = False
            results.append(entry)
            continue

        entry["size"] = _extract_size(text)
        sections = _scan_contract_sections(text)
        if len(sections) > 1:
            entry["violations"].append(_violation(
                "duplicate_value_contract",
                f"{path.name} has multiple Epic Value Contract sections",
            ))
            contract = None
        else:
            contract, violations = parse_contract_section(
                sections[0] if sections else None)
            entry["violations"].extend(violations)

        if contract is not None:
            deps = contract.get("dependencies")
            if isinstance(deps, list):
                seen_deps: set[int] = set()
                for dep in deps:
                    if (not isinstance(dep, int) or isinstance(dep, bool)
                            or dep <= 0 or dep in seen_deps):
                        continue
                    seen_deps.add(dep)
                    if idx is None:
                        entry["violations"].append(_violation(
                            "invalid_dependency",
                            f"{path.name} cannot establish predecessor "
                            f"ordering for Epic {dep}",
                        ))
                    elif dep > idx:
                        entry["violations"].append(_violation(
                            "forward_dependency",
                            f"{path.name} depends on later Epic {dep} "
                            f"for validation",
                        ))
                    elif dep == idx:
                        entry["violations"].append(_violation(
                            "self_dependency",
                            f"{path.name} depends on itself for validation",
                        ))
                    elif dep not in active_indices:
                        entry["violations"].append(_violation(
                            "unknown_dependency",
                            f"{path.name} depends on Epic {dep}, which is "
                            f"not an active epic",
                        ))

                declared = {
                    dep for dep in deps
                    if isinstance(dep, int) and not isinstance(dep, bool)
                }
                referenced: set[int] = set()
                steps = contract.get("standalone_validation")
                if isinstance(steps, list):
                    for step in steps:
                        if isinstance(step, str):
                            referenced.update(
                                int(ref)
                                for ref in _extract_epic_refs(step)
                            )
                for ref_idx in sorted(referenced - declared):
                    entry["violations"].append(_violation(
                        "undeclared_validation_dependency",
                        f"{path.name} standalone validation references "
                        f"Epic {ref_idx} but dependencies does not "
                        f"declare it",
                    ))

        entry["valid"] = not entry["violations"]
        if not entry["valid"]:
            all_valid = False
        results.append(entry)

    return {"valid": all_valid, "epics": results, "errors": []}


def validate_value_contracts(artifacts_dir: str | Path) -> dict[str, Any]:
    """Validate every active epic's Epic Value Contract."""
    artifacts_dir = Path(artifacts_dir)
    return validate_epic_files(_discover_epics(artifacts_dir))


def render_contract_section(section_text: str | None) -> str | None:
    """Render a valid contract as human-readable markdown for Jira."""
    contract, violations = parse_contract_section(section_text)
    if contract is None or violations:
        return None
    steps = contract["standalone_validation"]
    deps = contract["dependencies"]
    lines = [
        f"- **User outcome:** {contract['user_outcome']}",
        f"- **User-facing surface:** {contract['user_facing_surface']}",
        "- **Standalone validation:**",
    ]
    for step in steps:
        lines.append(f"  - {step.replace(chr(10), ' ')}")
    dep_text = ", ".join(f"Epic {dep}" for dep in deps) if deps else "None"
    lines.append(f"- **Dependencies:** {dep_text}")
    return "\n".join(lines)