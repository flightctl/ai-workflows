#!/usr/bin/env python3
"""Epic Value Contract parsing and validation for the design workflow.

The contract is a fenced JSON block inside an epic's
``## Epic Value Contract`` section.  Its schema is:

``user_outcome``
    Non-empty string.
``user_facing_surface``
    Non-empty string.
``standalone_validation``
    Non-empty array of step objects.  Each object has exactly ``step``
    (a non-empty string) and ``surface`` (one of ``api``, ``cli``,
    ``ui``, ``e2e``, ``manual``, ``unit``, ``integration``,
    ``database``, ``other``).  At least one step must declare a
    user-facing surface (``api``, ``cli``, ``ui``, ``e2e``, or
    ``manual``); test-only and neutral steps may accompany it but
    cannot replace it.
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
_EPIC_TABLE_ROW_RE = re.compile(
    r"^\s*\|\s*\d+\s*\|\s*\[[^\]]*\]\(\s*06-stories/epic-(\d+)[^)]*\)",
    re.IGNORECASE,
)
_DURATION_UNIT_PATTERN = (
    r"(?:ms|msecs?|milliseconds?|s|secs?|seconds?|m|mins?|minutes?|"
    r"h|hrs?|hours?|d|days?|w|wks?|weeks?|mo|mos?|months?|"
    r"y|yrs?|years?)"
)
EPIC_LIST_PATTERN = (
    rf"\d+(?:\s*(?:(?:,\s*)?(?:and|&)|,)\s*"
    rf"(?:Epics?\s+\d+|"
    rf"(?!\d+(?:\.\d+)?[\s-]+{_DURATION_UNIT_PATTERN}\b)\d+))*")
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

# Validation surfaces.  A contract must include at least one step that
# exercises a user-facing surface.  Test-only and neutral steps may
# accompany it, but cannot replace it.
_USER_FACING_SURFACES = frozenset({"api", "cli", "ui", "e2e", "manual"})
_TEST_ONLY_SURFACES = frozenset({"unit", "integration", "database"})
_NEUTRAL_SURFACES = frozenset({"other"})
_VALIDATION_SURFACES = (
    _USER_FACING_SURFACES | _TEST_ONLY_SURFACES | _NEUTRAL_SURFACES
)
_STEP_FIELDS = frozenset({"step", "surface"})


class _DuplicateKeyError(ValueError):
    """Raised when a JSON object contains duplicate keys."""


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKeyError(key)
        result[key] = value
    return result


def has_removed_status(path: str | Path) -> bool:
    """Return True when the file's frontmatter has ``status: removed``.

    Uses the same simple ``key: value`` parsing as
    ``sync_helper.read_frontmatter``: keys and values are
    whitespace-trimmed and compared case-insensitively.
    """
    try:
        with open(path, "r", encoding="utf-8") as handle:
            if handle.readline().rstrip("\n") != "---":
                return False
            for line in handle:
                line = line.rstrip("\n")
                if line == "---":
                    break
                if ":" in line:
                    key, _, value = line.partition(":")
                    if key.strip().lower() == "status":
                        return value.strip().lower() == "removed"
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


def _has_user_facing_validation(steps: list[dict[str, Any]]) -> bool:
    """Return True when at least one step declares a user-facing surface."""
    return any(
        step["surface"] in _USER_FACING_SURFACES for step in steps
    )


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
            invalid_step = False
            for step in steps:
                if not isinstance(step, dict):
                    invalid_step = True
                    break
                if set(step) - _STEP_FIELDS:
                    invalid_step = True
                    break
                if "step" not in step or "surface" not in step:
                    invalid_step = True
                    break
                if _is_missing_string(step["step"]):
                    invalid_step = True
                    break
                surface = step["surface"]
                if (not isinstance(surface, str)
                        or surface not in _VALIDATION_SURFACES):
                    invalid_step = True
                    break
            if invalid_step:
                violations.append(_violation(
                    "invalid_standalone_validation",
                    "standalone_validation entries must be objects with "
                    "exactly a non-empty 'step' string and a 'surface' "
                    "of: " + ", ".join(sorted(_VALIDATION_SURFACES)),
                ))
            elif not _has_user_facing_validation(steps):
                violations.append(_violation(
                    "non_user_facing_validation",
                    "standalone_validation has no user-facing surface "
                    "(api, cli, ui, e2e, or manual)",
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


class ImplementationOrderError(ValueError):
    """Raised when ``05-epics.md`` exists but cannot provide an order."""


def _is_separator_cells(cells: list[str]) -> bool:
    return bool(cells) and all(
        cell and set(cell) <= set("-: ") for cell in cells)


def _looks_like_epic_data_row(line: str, cells: list[str]) -> bool:
    if _EPIC_TABLE_ROW_RE.match(line):
        return True
    if re.search(r"epic-\d+", line, re.IGNORECASE):
        return True
    return bool(cells) and cells[0].strip().isdigit()


def read_implementation_order(
    artifacts_dir: str | Path,
) -> list[int] | None:
    """Return epic indices in ``05-epics.md`` table row order.

    The Epics table's row order is the staged implementation order. The
    ``#`` column is stable identity, not order. Returns ``None`` when
    the file or its Epics table is absent or empty, meaning callers fall
    back to epic-number order. Raises :class:`ImplementationOrderError`
    when the file exists but cannot be read or its Epics table contains
    unparseable rows.
    """
    path = Path(artifacts_dir) / "05-epics.md"
    if not path.exists():
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ImplementationOrderError(
            f"cannot read {path}: {exc}") from exc

    in_epics = False
    saw_table_line = False
    saw_header = False
    saw_separator = False
    global_saw_table_line = False
    global_saw_separator = False
    global_saw_data_row = False
    fence_char = ""
    fence_len = 0
    order: list[int] = []
    for line in text.splitlines():
        stripped = line.strip()
        if fence_char:
            closing = re.match(r"^\s*(`{3,}|~{3,})\s*$", line)
            if (closing and closing.group(1)[0] == fence_char
                    and len(closing.group(1)) >= fence_len):
                fence_char = ""
                fence_len = 0
            continue
        opening = re.match(r"^\s*(`{3,}|~{3,})", line)
        if opening:
            fence_char = opening.group(1)[0]
            fence_len = len(opening.group(1))
            continue
        has_pipe = "|" in line
        global_cells = (
            [cell.strip() for cell in stripped.strip("|").split("|")]
            if has_pipe else []
        )
        if has_pipe:
            if not global_saw_table_line:
                global_saw_table_line = True
                if _looks_like_epic_data_row(line, global_cells):
                    global_saw_data_row = True
            elif (not global_saw_separator
                  and _is_separator_cells(global_cells)):
                global_saw_separator = True
            else:
                global_saw_data_row = True
        if stripped.startswith("## "):
            if in_epics:
                break
            in_epics = bool(re.match(
                r"^##\s+Epics\s*$", stripped, re.IGNORECASE))
            continue
        if not in_epics or not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if not saw_table_line:
            saw_table_line = True
            if (not _looks_like_epic_data_row(line, cells)
                    and "#" in cells and any(
                        "epic" in cell.lower() for cell in cells)):
                saw_header = True
            continue
        if not saw_header:
            # The table started with an unparseable header. A separator
            # alone is still an empty table; any data row is not.
            if _is_separator_cells(cells):
                saw_separator = True
                continue
            raise ImplementationOrderError(
                f"{path}: Epics table has an unparseable header")
        if not saw_separator:
            if _is_separator_cells(cells):
                saw_separator = True
                continue
            raise ImplementationOrderError(
                f"{path}: Epics table is missing its separator row")
        match = _EPIC_TABLE_ROW_RE.match(line)
        if not match:
            raise ImplementationOrderError(
                f"{path}: cannot parse Epics table row: {stripped}")
        idx = int(match.group(1))
        if idx not in order:
            order.append(idx)
    if fence_char:
        raise ImplementationOrderError(
            f"{path}: unclosed fenced code block")
    if order:
        return order
    if global_saw_data_row:
        raise ImplementationOrderError(
            f"{path}: contains table-like content but no parseable "
            f"Epics table")
    return None


def _dependency_precedes(
    dep: int, idx: int, order: list[int],
) -> bool:
    """Return True when *dep* precedes *idx* in implementation order.

    Epic-number order is used only when the ``05-epics.md`` table is
    absent or empty. When a table exists, both epics must appear in it;
    an epic missing from the table cannot be placed in the order, so the
    dependency is rejected.
    """
    if not order:
        return dep < idx
    if dep in order and idx in order:
        return order.index(dep) < order.index(idx)
    return False


def validate_epic_files(
    epic_files: list[Path],
    implementation_order: list[int] | None = None,
) -> dict[str, Any]:
    """Validate the given epic files and return a result dict."""
    order = implementation_order or []
    active_indices: set[int] = set()
    for path in epic_files:
        idx = _parse_epic_index(path.name)
        if idx is not None and not has_removed_status(path):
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
        if has_removed_status(path):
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
                    elif order and idx not in order:
                        # The missing table row is reported separately;
                        # dependency order cannot be evaluated.
                        continue
                    elif not _dependency_precedes(dep, idx, order):
                        entry["violations"].append(_violation(
                            "forward_dependency",
                            f"{path.name} depends on later Epic {dep} "
                            f"for validation",
                        ))

                declared = {
                    dep for dep in deps
                    if isinstance(dep, int) and not isinstance(dep, bool)
                }
                referenced: set[int] = set()
                steps = contract.get("standalone_validation")
                if isinstance(steps, list):
                    for step in steps:
                        if not isinstance(step, dict):
                            continue
                        step_text = step.get("step")
                        if isinstance(step_text, str):
                            referenced.update(
                                int(ref)
                                for ref in _extract_epic_refs(step_text)
                            )
                for ref_idx in sorted(referenced - declared):
                    entry["violations"].append(_violation(
                        "undeclared_validation_dependency",
                        f"{path.name} standalone validation references "
                        f"Epic {ref_idx} but dependencies does not "
                        f"declare it",
                    ))

        if idx is not None and order and idx not in order:
            entry["violations"].append(_violation(
                "missing_from_implementation_order",
                f"{path.name} has no row in the 05-epics.md Epics table",
            ))

        entry["valid"] = not entry["violations"]
        if not entry["valid"]:
            all_valid = False
        results.append(entry)

    return {"valid": all_valid, "epics": results, "errors": []}


def validate_value_contracts(artifacts_dir: str | Path) -> dict[str, Any]:
    """Validate every active epic's Epic Value Contract."""
    artifacts_dir = Path(artifacts_dir)
    try:
        order = read_implementation_order(artifacts_dir)
    except ImplementationOrderError as exc:
        return {
            "valid": False,
            "epics": [],
            "errors": [str(exc)],
        }
    return validate_epic_files(
        _discover_epics(artifacts_dir),
        implementation_order=order,
    )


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
        text = step["step"].replace(chr(10), " ")
        lines.append(f"  - [{step['surface']}] {text}")
    dep_text = ", ".join(f"Epic {dep}" for dep in deps) if deps else "None"
    lines.append(f"- **Dependencies:** {dep_text}")
    return "\n".join(lines)