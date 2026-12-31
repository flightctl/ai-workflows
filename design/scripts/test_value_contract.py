#!/usr/bin/env python3
"""Systematic tests for design/scripts/value_contract.py."""

from __future__ import annotations

import importlib.util
import itertools
import json
import shutil
import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest import mock

_SCRIPT = Path(__file__).resolve().parent / "value_contract.py"
_spec = importlib.util.spec_from_file_location("value_contract", _SCRIPT)
assert _spec and _spec.loader
value_contract = importlib.util.module_from_spec(_spec)
sys.modules["value_contract"] = value_contract
_spec.loader.exec_module(value_contract)

_SYNC_SCRIPT = Path(__file__).resolve().parent / "sync_helper.py"
_sync_spec = importlib.util.spec_from_file_location(
    "sync_helper", _SYNC_SCRIPT)
assert _sync_spec and _sync_spec.loader
sync_helper = importlib.util.module_from_spec(_sync_spec)
sys.modules["sync_helper"] = sync_helper
_sync_spec.loader.exec_module(sync_helper)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _valid_contract(**overrides) -> dict:
    contract = {
        "user_outcome": "Operators can list device inventory (FR-1).",
        "user_facing_surface": (
            "GET /api/v1/inventory, `app inventory list`, Inventory page."
        ),
        "standalone_validation": [
            {"step": "Apply the schema.", "surface": "other"},
            {"step": "Call the API with curl and verify devices are returned.",
             "surface": "api"},
            {"step": "Run `app inventory list` and verify the same devices.",
             "surface": "cli"},
            {"step": "Open the Inventory page and verify the same devices.",
             "surface": "ui"},
        ],
        "dependencies": [],
    }
    contract.update(overrides)
    return contract


def _contract_section(contract, *, raw: str | None = None) -> str:
    if raw is not None:
        return "## Epic Value Contract\n\n" + raw
    return (
        "## Epic Value Contract\n\n"
        "```json\n" + json.dumps(contract, indent=2) + "\n```\n"
    )


def _write_epic(
    stories_dir: Path, index: int, slug: str, *,
    contract=None, raw_section: str | None = None,
    removed: bool = False, size: str = "M",
) -> Path:
    frontmatter = "---\nstatus: removed\n---\n" if removed else "---\n---\n"
    section = ""
    if raw_section is not None:
        section = raw_section
    elif contract is not None:
        section = _contract_section(contract)
    text = (
        f"{frontmatter}"
        f"# Epic {index}: {slug}\n\n"
        f"- **T-Shirt Size:** {size}\n\n"
        f"## Summary\n\nSummary text.\n\n"
        f"{section}"
        f"## Acceptance Criteria\n\n- [ ] AC\n"
    )
    path = stories_dir / f"epic-{index}-{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _write_epic_index(artifacts_dir: Path, order: list[int]) -> None:
    """Write 05-epics.md with Epics table rows in *order*.

    The ``#`` column is the epic's stable identity; row order is the
    implementation order.
    """
    rows = "\n".join(
        f"| {idx} | [Epic {idx}](06-stories/epic-{idx}-e{idx}.md) | M | "
        f"[1 stories](06-stories/epic-{idx}/) | FR-1 | None |"
        for idx in order
    )
    (artifacts_dir / "05-epics.md").write_text(
        "# Epic Breakdown\n\n## Epics\n\n"
        "| # | Epic | T-Shirt Size | Stories | PRD Requirements | "
        "Dependencies |\n"
        "|---|------|-------------|---------|-----------------|"
        "--------------|\n"
        f"{rows}\n",
        encoding="utf-8",
    )


class _TempDirMixin:
    def setUp(self) -> None:
        self.tmpdir = Path(tempfile.mkdtemp())
        self.stories_dir = self.tmpdir / "06-stories"
        self.stories_dir.mkdir()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _write_valid_epic(self, index: int, slug: str) -> Path:
        return _write_epic(
            self.stories_dir, index, slug, contract=_valid_contract())


# ---------------------------------------------------------------------------
# Schema and structural tests
# ---------------------------------------------------------------------------

class TestValueContractSchema(_TempDirMixin, unittest.TestCase):
    def test_valid_contract_passes(self) -> None:
        self._write_valid_epic(1, "inventory")
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertTrue(result["valid"])
        self.assertTrue(result["epics"][0]["valid"])
        self.assertEqual(result["epics"][0]["violations"], [])

    def test_missing_section_fails(self) -> None:
        _write_epic(self.stories_dir, 1, "inventory", raw_section="")
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][0]["violations"]}
        self.assertIn("missing_value_contract", codes)

    def test_section_without_json_fails(self) -> None:
        _write_epic(
            self.stories_dir, 1, "inventory",
            raw_section="## Epic Value Contract\n\nNo JSON here.\n\n",
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][0]["violations"]}
        self.assertIn("invalid_value_contract", codes)

    def test_malformed_json_fails(self) -> None:
        _write_epic(
            self.stories_dir, 1, "inventory",
            raw_section=("## Epic Value Contract\n\n```json\n"
                         "{not valid json}\n```\n\n"),
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][0]["violations"]}
        self.assertIn("invalid_value_contract", codes)

    def test_multiple_json_blocks_fail(self) -> None:
        block = json.dumps(_valid_contract(), indent=2)
        _write_epic(
            self.stories_dir, 1, "inventory",
            raw_section=("## Epic Value Contract\n\n"
                         f"```json\n{block}\n```\n\n"
                         f"```json\n{block}\n```\n\n"),
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][0]["violations"]}
        self.assertIn("invalid_value_contract", codes)

    def test_text_outside_json_block_fails(self) -> None:
        block = json.dumps(_valid_contract(), indent=2)
        _write_epic(
            self.stories_dir, 1, "inventory",
            raw_section=("## Epic Value Contract\n\n"
                         "Some prose\n\n"
                         f"```json\n{block}\n```\n\n"),
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][0]["violations"]}
        self.assertIn("invalid_value_contract", codes)

    def test_duplicate_keys_fail(self) -> None:
        _write_epic(
            self.stories_dir, 1, "inventory",
            raw_section=("## Epic Value Contract\n\n```json\n"
                         '{"user_outcome": "a", "user_outcome": "b", '
                         '"user_facing_surface": "CLI", '
                         '"standalone_validation": ['
                         '{"step": "Run the CLI", "surface": "cli"}], '
                         '"dependencies": []}\n```\n\n'),
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][0]["violations"]}
        self.assertIn("invalid_value_contract", codes)

    def test_unknown_fields_fail(self) -> None:
        contract = _valid_contract()
        contract["extra"] = "value"
        _write_epic(self.stories_dir, 1, "inventory", contract=contract)
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][0]["violations"]}
        self.assertIn("unknown_contract_fields", codes)

    def test_missing_fields_fail(self) -> None:
        contract = _valid_contract()
        del contract["user_outcome"]
        del contract["dependencies"]
        _write_epic(self.stories_dir, 1, "inventory", contract=contract)
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][0]["violations"]}
        self.assertIn("missing_user_outcome", codes)
        self.assertIn("missing_dependencies", codes)

    def test_null_and_empty_fields_fail(self) -> None:
        contract = _valid_contract(
            user_outcome=None,
            user_facing_surface="",
            standalone_validation=[],
            dependencies=None,
        )
        _write_epic(self.stories_dir, 1, "inventory", contract=contract)
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][0]["violations"]}
        self.assertIn("missing_user_outcome", codes)
        self.assertIn("missing_user_facing_surface", codes)
        self.assertIn("missing_standalone_validation", codes)
        self.assertIn("invalid_dependencies", codes)

    def _assert_invalid_steps(self, steps) -> None:
        case_dir = Path(tempfile.mkdtemp())
        try:
            stories = case_dir / "06-stories"
            stories.mkdir()
            _write_epic(
                stories, 1, "inventory",
                contract=_valid_contract(standalone_validation=steps),
            )
            result = value_contract.validate_value_contracts(case_dir)
            self.assertFalse(result["valid"])
            codes = {
                v["code"]
                for entry in result["epics"]
                for v in entry["violations"]
            }
            self.assertIn("invalid_standalone_validation", codes)
        finally:
            shutil.rmtree(case_dir, ignore_errors=True)

    def test_non_object_validation_steps_fail(self) -> None:
        for steps in (["Run the CLI"], [7], [None], ["Run the CLI", 7]):
            with self.subTest(steps=steps):
                self._assert_invalid_steps(steps)

    def test_malformed_validation_step_objects_fail(self) -> None:
        cases = [
            [{"surface": "cli"}],
            [{"step": "Run the CLI"}],
            [{"step": "", "surface": "cli"}],
            [{"step": "None", "surface": "cli"}],
            [{"step": "Run the CLI", "surface": "cli", "extra": "x"}],
            [{"step": "Run the CLI", "surface": "unknown"}],
            [{"step": "Run the CLI", "surface": None}],
        ]
        for steps in cases:
            with self.subTest(steps=steps):
                self._assert_invalid_steps(steps)

    def test_removed_epic_is_skipped(self) -> None:
        _write_epic(self.stories_dir, 1, "old", contract=None, removed=True)
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertTrue(result["valid"])
        self.assertFalse(result["epics"][0]["active"])
        self.assertTrue(result["epics"][0]["skipped"])

    def test_duplicate_contract_sections_fail(self) -> None:
        section = _contract_section(_valid_contract())
        _write_epic(
            self.stories_dir, 1, "inventory",
            raw_section=section + section,
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][0]["violations"]}
        self.assertIn("duplicate_value_contract", codes)

    def test_test_only_surfaces_fail(self) -> None:
        for surface in ("unit", "integration", "database"):
            with self.subTest(surface=surface):
                case_dir = Path(tempfile.mkdtemp())
                try:
                    stories = case_dir / "06-stories"
                    stories.mkdir()
                    _write_epic(
                        stories, 1, "foundation",
                        contract=_valid_contract(
                            standalone_validation=[
                                {"step": "Run the checks.",
                                 "surface": surface},
                            ],
                        ),
                    )
                    result = value_contract.validate_value_contracts(case_dir)
                    self.assertFalse(result["valid"])
                    codes = {
                        v["code"]
                        for entry in result["epics"]
                        for v in entry["violations"]
                    }
                    self.assertIn("non_user_facing_validation", codes)
                finally:
                    shutil.rmtree(case_dir, ignore_errors=True)

    def test_neutral_surface_alone_fails(self) -> None:
        contract = _valid_contract(
            standalone_validation=[
                {"step": "Apply the schema.", "surface": "other"},
            ],
        )
        _write_epic(self.stories_dir, 1, "inventory", contract=contract)
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][0]["violations"]}
        self.assertIn("non_user_facing_validation", codes)

    def test_user_facing_surfaces_pass(self) -> None:
        for surface in ("api", "cli", "ui", "e2e", "manual"):
            with self.subTest(surface=surface):
                case_dir = Path(tempfile.mkdtemp())
                try:
                    stories = case_dir / "06-stories"
                    stories.mkdir()
                    _write_epic(
                        stories, 1, "inventory",
                        contract=_valid_contract(
                            standalone_validation=[
                                {"step": "Run unit tests.",
                                 "surface": "unit"},
                                {"step": "Exercise the feature.",
                                 "surface": surface},
                            ],
                        ),
                    )
                    result = value_contract.validate_value_contracts(case_dir)
                    self.assertTrue(
                        result["valid"],
                        f"unexpected violations: "
                        f"{result['epics'][0]['violations']}",
                    )
                finally:
                    shutil.rmtree(case_dir, ignore_errors=True)

    def test_surface_declaration_controls_classification(self) -> None:
        """The declared surface, not the prose, drives the gate."""
        contract = _valid_contract(
            standalone_validation=[
                {"step": "Open the Inventory page.", "surface": "unit"},
            ],
        )
        _write_epic(self.stories_dir, 1, "inventory", contract=contract)
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][0]["violations"]}
        self.assertIn("non_user_facing_validation", codes)

        contract = _valid_contract(
            standalone_validation=[
                {"step": "Run unit tests.", "surface": "ui"},
            ],
        )
        _write_epic(self.stories_dir, 1, "inventory", contract=contract)
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertTrue(result["valid"])

    def test_no_natural_language_classifier(self) -> None:
        """The gate must not reintroduce prose classification."""
        for name in (
            "_INVALID_VALIDATION_RE",
            "_COORDINATED_ACTION_RE",
            "_QUALIFIER_SUFFIX_RE",
            "_WITH_QUALIFIER_SUFFIX_RE",
            "_split_step_text",
            "_is_test_only_validation",
        ):
            self.assertFalse(hasattr(value_contract, name), name)

    def test_path_parameters_and_json_examples_pass(self) -> None:
        contract = _valid_contract(
            user_facing_surface="GET /devices/{device_id}",
            standalone_validation=[
                {"step": "Call GET /devices/{device_id} and verify the device.",
                 "surface": "api"},
                {"step": 'Check the report API with {"pattern":"a{2}"} '
                         "and verify.",
                 "surface": "api"},
            ],
        )
        _write_epic(self.stories_dir, 1, "inventory", contract=contract)
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertTrue(result["valid"])

    def test_render_contract_section(self) -> None:
        section = _contract_section(_valid_contract(dependencies=[1, 2]))
        rendered = value_contract.render_contract_section(section)
        self.assertIsNotNone(rendered)
        assert rendered is not None
        self.assertIn("User outcome", rendered)
        self.assertIn("User-facing surface", rendered)
        self.assertIn("Standalone validation", rendered)
        self.assertIn("[api]", rendered)
        self.assertIn("[cli]", rendered)
        self.assertIn("[ui]", rendered)
        self.assertIn("Epic 1, Epic 2", rendered)

    def test_render_invalid_contract_returns_none(self) -> None:
        section = _contract_section(_valid_contract(user_outcome=None))
        self.assertIsNone(value_contract.render_contract_section(section))


# ---------------------------------------------------------------------------
# Dependency tests
# ---------------------------------------------------------------------------

class TestValueContractDependencies(_TempDirMixin, unittest.TestCase):
    def test_forward_dependency_fails(self) -> None:
        _write_epic(self.stories_dir, 1, "one", contract=_valid_contract())
        _write_epic(
            self.stories_dir, 2, "two",
            contract=_valid_contract(dependencies=[3]),
        )
        _write_epic(self.stories_dir, 3, "three", contract=_valid_contract())
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][1]["violations"]}
        self.assertIn("forward_dependency", codes)

    def test_self_dependency_fails(self) -> None:
        _write_epic(
            self.stories_dir, 1, "one",
            contract=_valid_contract(dependencies=[1]),
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][0]["violations"]}
        self.assertIn("self_dependency", codes)

    def test_unknown_and_removed_dependencies_fail(self) -> None:
        _write_epic(self.stories_dir, 1, "one", contract=_valid_contract(),
                    removed=True)
        _write_epic(
            self.stories_dir, 2, "two",
            contract=_valid_contract(dependencies=[1, 99]),
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][1]["violations"]}
        self.assertIn("unknown_dependency", codes)

    def test_undeclared_validation_predecessor_fails(self) -> None:
        _write_epic(self.stories_dir, 1, "one", contract=_valid_contract())
        _write_epic(
            self.stories_dir, 2, "two",
            contract=_valid_contract(
                standalone_validation=[
                    {"step": "Use the API from Epic 1 to open the report.",
                     "surface": "api"},
                ],
                dependencies=[],
            ),
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][1]["violations"]}
        self.assertIn("undeclared_validation_dependency", codes)

    def test_declared_validation_predecessor_passes(self) -> None:
        _write_epic(self.stories_dir, 1, "one", contract=_valid_contract())
        _write_epic(
            self.stories_dir, 2, "two",
            contract=_valid_contract(
                standalone_validation=[
                    {"step": "Use the API from Epic 1 to open the report.",
                     "surface": "api"},
                ],
                dependencies=[1],
            ),
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertTrue(result["valid"])

    def test_validation_epic_list_requires_all_declared(self) -> None:
        _write_epic(self.stories_dir, 1, "one", contract=_valid_contract())
        _write_epic(self.stories_dir, 2, "two", contract=_valid_contract())
        _write_epic(
            self.stories_dir, 3, "three",
            contract=_valid_contract(
                standalone_validation=[
                    {"step": "Use Epics 1 and 2 to verify the report.",
                     "surface": "api"},
                ],
                dependencies=[1],
            ),
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][2]["violations"]}
        self.assertIn("undeclared_validation_dependency", codes)

    def test_negated_validation_reference_still_requires_declaration(self) -> None:
        """The structured contract is fail-closed: any Epic N mention
        in validation must be declared, even in a negated sentence."""
        _write_epic(self.stories_dir, 1, "one", contract=_valid_contract())
        _write_epic(
            self.stories_dir, 2, "two",
            contract=_valid_contract(
                standalone_validation=[
                    {"step": "This does not require Epic 1.",
                     "surface": "api"},
                ],
                dependencies=[],
            ),
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][1]["violations"]}
        self.assertIn("undeclared_validation_dependency", codes)

    def test_invalid_dependency_types_fail(self) -> None:
        for deps in (["Epic 1"], [True], [1.5], [0], [-1], [1, 1]):
            with self.subTest(deps=deps):
                case_dir = Path(tempfile.mkdtemp())
                try:
                    stories = case_dir / "06-stories"
                    stories.mkdir()
                    _write_epic(
                        stories, 1, "one",
                        contract=_valid_contract(dependencies=deps),
                    )
                    result = value_contract.validate_value_contracts(case_dir)
                    self.assertFalse(result["valid"])
                    codes = {
                        v["code"]
                        for entry in result["epics"]
                        for v in entry["violations"]
                    }
                    self.assertIn("invalid_dependency", codes)
                finally:
                    shutil.rmtree(case_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# Implementation order (05-epics.md table row order)
# ---------------------------------------------------------------------------

class TestImplementationOrder(_TempDirMixin, unittest.TestCase):
    def test_dependency_on_earlier_row_with_higher_number_passes(self) -> None:
        _write_epic_index(self.tmpdir, [2, 1])
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract(dependencies=[2]))
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract(dependencies=[]))
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertTrue(
            result["valid"],
            f"violations: {[e['violations'] for e in result['epics']]}",
        )

    def test_dependency_on_later_row_with_lower_number_fails(self) -> None:
        _write_epic_index(self.tmpdir, [2, 1])
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract(dependencies=[]))
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract(dependencies=[1]))
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        epic2 = next(e for e in result["epics"] if e["epic_index"] == 2)
        codes = {v["code"] for v in epic2["violations"]}
        self.assertIn("forward_dependency", codes)

    def test_reordered_chain_validates_in_row_order(self) -> None:
        _write_epic_index(self.tmpdir, [3, 1, 2])
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract(dependencies=[3]))
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract(dependencies=[1]))
        _write_epic(self.stories_dir, 3, "three",
                    contract=_valid_contract(dependencies=[]))
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertTrue(
            result["valid"],
            f"violations: {[e['violations'] for e in result['epics']]}",
        )

    def test_numeric_fallback_without_index(self) -> None:
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract(dependencies=[2]))
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract(dependencies=[]))
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        epic1 = next(e for e in result["epics"] if e["epic_index"] == 1)
        codes = {v["code"] for v in epic1["violations"]}
        self.assertIn("forward_dependency", codes)

    def test_incomplete_table_rejects_unlisted_epic_dependency(self) -> None:
        # Table order is 3, 1; epic 2 is missing. Mixing table order with
        # numeric fallback would accept the 1 -> 3 -> 2 -> 1 cycle.
        _write_epic_index(self.tmpdir, [3, 1])
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract(dependencies=[3]))
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract(dependencies=[1]))
        _write_epic(self.stories_dir, 3, "three",
                    contract=_valid_contract(dependencies=[2]))
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {
            v["code"] for e in result["epics"] for v in e["violations"]
        }
        self.assertIn("missing_from_implementation_order", codes)

    def test_missing_from_table_skips_order_checks(self) -> None:
        _write_epic_index(self.tmpdir, [2])
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract(dependencies=[2]))
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract(dependencies=[]))
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        epic1 = next(e for e in result["epics"] if e["epic_index"] == 1)
        codes = {v["code"] for v in epic1["violations"]}
        self.assertIn("missing_from_implementation_order", codes)
        self.assertNotIn("forward_dependency", codes)

    def test_unparseable_index_fails_closed(self) -> None:
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract())
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract())
        (self.tmpdir / "05-epics.md").write_text(
            "# Epic Breakdown\n\n## Epics\n\n"
            "| # | Epic | T-Shirt Size | Stories | PRD Requirements | "
            "Dependencies |\n"
            "|---|------|-------------|---------|-----------------|"
            "--------------|\n"
            "| 2 | [Two](./06-stories/epic-2-two.md) | M | "
            "[0 stories](06-stories/epic-2/) | FR-1 | None |\n",
            encoding="utf-8",
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        self.assertTrue(result["errors"])
        self.assertIn("cannot parse Epics table row", result["errors"][0])

    def test_unparseable_header_with_rows_fails_closed(self) -> None:
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract())
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract())
        (self.tmpdir / "05-epics.md").write_text(
            "# Epic Breakdown\n\n## Epics\n\n"
            "| Order | Epic |\n"
            "|-------|------|\n"
            "| 2 | [Two](06-stories/epic-2-two.md) |\n"
            "| 1 | [One](06-stories/epic-1-one.md) |\n",
            encoding="utf-8",
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        self.assertTrue(result["errors"])
        self.assertIn("unparseable header", result["errors"][0])

    def test_empty_table_with_invalid_header_falls_back(self) -> None:
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract(dependencies=[2]))
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract(dependencies=[]))
        (self.tmpdir / "05-epics.md").write_text(
            "# Epic Breakdown\n\n## Epics\n\n"
            "| Order | Epic |\n"
            "|-------|------|\n",
            encoding="utf-8",
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        epic1 = next(e for e in result["epics"] if e["epic_index"] == 1)
        codes = {v["code"] for v in epic1["violations"]}
        self.assertIn("forward_dependency", codes)

    def test_singular_epic_heading_with_table_fails_closed(self) -> None:
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract())
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract())
        (self.tmpdir / "05-epics.md").write_text(
            "# Epic Breakdown\n\n## Epic\n\n"
            "| # | Epic | T-Shirt Size | Stories | PRD Requirements | "
            "Dependencies |\n"
            "|---|------|-------------|---------|-----------------|"
            "--------------|\n"
            "| 2 | [Two](06-stories/epic-2-two.md) | M | "
            "[0 stories](06-stories/epic-2/) | FR-1 | None |\n"
            "| 1 | [One](06-stories/epic-1-one.md) | M | "
            "[0 stories](06-stories/epic-1/) | FR-1 | Epic 2 |\n",
            encoding="utf-8",
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        self.assertTrue(result["errors"])
        self.assertIn("table-like content", result["errors"][0])

    def test_no_outer_pipe_table_fails_closed(self) -> None:
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract())
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract())
        (self.tmpdir / "05-epics.md").write_text(
            "# Epic Breakdown\n\n## Epics\n\n"
            "# | Epic\n"
            "---|---\n"
            "2 | [Two](06-stories/epic-2-two.md)\n"
            "1 | [One](06-stories/epic-1-one.md)\n",
            encoding="utf-8",
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        self.assertTrue(result["errors"])
        self.assertIn("table-like content", result["errors"][0])

    def test_single_row_without_header_fails_closed(self) -> None:
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract())
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract())
        (self.tmpdir / "05-epics.md").write_text(
            "# Epic Breakdown\n\n## Epics\n\n"
            "| 2 | [Two](06-stories/epic-2-two.md) | M | "
            "[0 stories](06-stories/epic-2/) | FR-1 | None |\n",
            encoding="utf-8",
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        self.assertTrue(result["errors"])
        self.assertIn("table-like content", result["errors"][0])

    def test_removed_status_whitespace_is_shared(self) -> None:
        (self.stories_dir / "epic-1-one.md").write_text(
            "---\nstatus:  removed\n---\n# Epic 1: one\n",
            encoding="utf-8",
        )
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract())
        _write_epic_index(self.tmpdir, [1, 2])
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertTrue(result["valid"])
        epic1 = next(e for e in result["epics"] if e["epic_index"] == 1)
        self.assertFalse(epic1["active"])
        self.assertTrue(epic1["skipped"])

    def test_fenced_code_pipes_do_not_trigger_table_error(self) -> None:
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract())
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract())
        (self.tmpdir / "05-epics.md").write_text(
            "# Epic Breakdown\n\n## Notes\n\n"
            "```bash\nprintf 'a|b\\n'; echo 'c|d'\n```\n",
            encoding="utf-8",
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertTrue(result["valid"])

    def test_fenced_example_table_is_ignored(self) -> None:
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract())
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract())
        (self.tmpdir / "05-epics.md").write_text(
            "# Epic Breakdown\n\n## Epics\n\n"
            "```markdown\n"
            "| # | Epic |\n"
            "|---|------|\n"
            "| 2 | [Two](06-stories/epic-2-two.md) |\n"
            "```\n",
            encoding="utf-8",
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertTrue(result["valid"])

    def test_long_fence_with_inner_short_fence_is_ignored(self) -> None:
        _write_epic(
            self.stories_dir, 1, "one",
            contract=_valid_contract(dependencies=[2]),
        )
        _write_epic(
            self.stories_dir, 2, "two",
            contract=_valid_contract(dependencies=[]),
        )
        (self.tmpdir / "05-epics.md").write_text(
            "# Epic Breakdown\n\n## Notes\n\n"
            "````markdown\n"
            "```\n"
            "| # | Epic |\n"
            "|---|------|\n"
            "| 2 | [Two](06-stories/epic-2-two.md) |\n"
            "````\n\n"
            "## Epics\n\n"
            "| # | Epic | T-Shirt Size | Stories | PRD Requirements | "
            "Dependencies |\n"
            "|---|------|-------------|---------|-----------------|"
            "--------------|\n"
            "| 2 | [Two](06-stories/epic-2-two.md) | M | "
            "[0 stories](06-stories/epic-2/) | FR-1 | None |\n"
            "| 1 | [One](06-stories/epic-1-one.md) | M | "
            "[0 stories](06-stories/epic-1/) | FR-1 | Epic 2 |\n",
            encoding="utf-8",
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertTrue(
            result["valid"],
            f"violations: {[e['violations'] for e in result['epics']]}",
        )

    def test_unclosed_fence_before_table_fails_closed(self) -> None:
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract())
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract())
        (self.tmpdir / "05-epics.md").write_text(
            "# Epic Breakdown\n\n## Notes\n\n"
            "```markdown\n"
            "unclosed example\n\n"
            "## Epics\n\n"
            "| # | Epic | T-Shirt Size | Stories | PRD Requirements | "
            "Dependencies |\n"
            "|---|------|-------------|---------|-----------------|"
            "--------------|\n"
            "| 2 | [Two](06-stories/epic-2-two.md) | M | "
            "[0 stories](06-stories/epic-2/) | FR-1 | None |\n",
            encoding="utf-8",
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        self.assertTrue(result["errors"])
        self.assertIn("unclosed fenced code block", result["errors"][0])

    def test_unclosed_fence_after_rows_fails_closed(self) -> None:
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract())
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract())
        (self.tmpdir / "05-epics.md").write_text(
            "# Epic Breakdown\n\n## Epics\n\n"
            "| # | Epic | T-Shirt Size | Stories | PRD Requirements | "
            "Dependencies |\n"
            "|---|------|-------------|---------|-----------------|"
            "--------------|\n"
            "| 2 | [Two](06-stories/epic-2-two.md) | M | "
            "[0 stories](06-stories/epic-2/) | FR-1 | None |\n"
            "\n```markdown\n"
            "unclosed example\n",
            encoding="utf-8",
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        self.assertTrue(result["errors"])
        self.assertIn("unclosed fenced code block", result["errors"][0])

    def test_active_epic_missing_from_table_fails(self) -> None:
        _write_epic_index(self.tmpdir, [1])
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract())
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract())
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        epic2 = next(e for e in result["epics"] if e["epic_index"] == 2)
        codes = {v["code"] for v in epic2["violations"]}
        self.assertIn("missing_from_implementation_order", codes)

    def test_removed_epic_missing_from_table_is_skipped(self) -> None:
        _write_epic_index(self.tmpdir, [1])
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract())
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract(), removed=True)
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertTrue(result["valid"])

    def test_empty_index_table_falls_back_to_numeric_order(self) -> None:
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract(dependencies=[2]))
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract(dependencies=[]))
        (self.tmpdir / "05-epics.md").write_text(
            "# Epic Breakdown\n\n## Epics\n\n"
            "| # | Epic | T-Shirt Size | Stories | PRD Requirements | "
            "Dependencies |\n"
            "|---|------|-------------|---------|-----------------|"
            "--------------|\n",
            encoding="utf-8",
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        epic1 = next(e for e in result["epics"] if e["epic_index"] == 1)
        codes = {v["code"] for v in epic1["violations"]}
        self.assertIn("forward_dependency", codes)

    def test_inactive_dependency_reports_unknown_before_forward(self) -> None:
        _write_epic_index(self.tmpdir, [2, 1])
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract(dependencies=[99]))
        _write_epic(self.stories_dir, 2, "two",
                    contract=_valid_contract(dependencies=[]))
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        epic1 = next(e for e in result["epics"] if e["epic_index"] == 1)
        codes = {v["code"] for v in epic1["violations"]}
        self.assertIn("unknown_dependency", codes)
        self.assertNotIn("forward_dependency", codes)


class TestEpicReferenceGrammar(_TempDirMixin, unittest.TestCase):
    def test_duration_phrases_are_not_epic_references(self) -> None:
        cases = {
            "Epic 1 and Epic 5": ["1", "5"],
            "Epics 1 and 5": ["1", "5"],
            "Epics 1 and 3": ["1", "3"],
            "Epic 1, 2, and 4": ["1", "2", "4"],
            "Use Epics 1 and 2 to verify the report.": ["1", "2"],
            "After Epic 1 and 5 minutes, verify the result.": ["1"],
            "After Epic 1 & 5 hours, verify the result.": ["1"],
            "After Epic 1 and 5-minute delay, verify.": ["1"],
            "After Epic 1 and 5.5 hours, verify.": ["1"],
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(
                    value_contract._extract_epic_refs(text), expected)

    def test_duration_step_does_not_require_undeclared_epic(self) -> None:
        _write_epic(self.stories_dir, 1, "one",
                    contract=_valid_contract())
        _write_epic(
            self.stories_dir, 2, "two",
            contract=_valid_contract(
                standalone_validation=[
                    {"step": "After Epic 1 and 5 minutes, verify the result.",
                     "surface": "api"},
                ],
                dependencies=[1],
            ),
        )
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertTrue(
            result["valid"],
            f"violations: {[e['violations'] for e in result['epics']]}",
        )


# ---------------------------------------------------------------------------
# Systematic matrix: field combinations
# ---------------------------------------------------------------------------

class TestValueContractMatrix(_TempDirMixin, unittest.TestCase):
    """Generate field combinations from a specification.

    Expected validity is computed from a simple independent model, not
    from the implementation's regexes.
    """

    outcomes = [
        ("Operators can list devices.", True),
        ("None of the enrolled devices need manual intervention.", True),
        ("", False),
        ("None yet", False),
        (None, False),
        (42, False),
    ]
    surfaces = [
        ("Inventory page", True),
        ("GET /devices/{device_id}", True),
        ('{"pattern":"a{2}"}', True),
        ("", False),
        ("None — schema only", False),
        (None, False),
    ]
    validations = [
        ([{"step": "Run the CLI and verify the output.",
           "surface": "cli"}], True),
        ([{"step": "Run unit tests.", "surface": "unit"},
          {"step": "Open the Inventory page.", "surface": "ui"}], True),
        ([{"step": "Run unit tests.", "surface": "unit"}], False),
        ([{"step": "Run unit tests.", "surface": "unit"},
          {"step": "Run integration tests.", "surface": "integration"}],
         False),
        ([{"step": "Apply the schema.", "surface": "other"}], False),
        ([], False),
        ([{"step": "", "surface": "cli"}], False),
        ([{"step": "Run the CLI", "surface": "bogus"}], False),
        ([None], False),
        ("Run the CLI", False),
    ]
    dependencies = [
        ([], True),
        ([1], True),
        ([2], False),   # self
        ([3], False),   # later
        ([99], False),  # unknown
        (["Epic 1"], False),
        ([True], False),
        (None, False),
    ]

    def test_field_combinations(self) -> None:
        case_count = 0
        for (outcome, outcome_ok), (surface, surface_ok), \
                (steps, steps_ok), (deps, deps_ok) in itertools.product(
                    self.outcomes, self.surfaces,
                    self.validations, self.dependencies):
            expected = outcome_ok and surface_ok and steps_ok and deps_ok
            with self.subTest(
                    outcome=outcome, surface=surface,
                    steps=steps, deps=deps, expected=expected):
                case_dir = Path(tempfile.mkdtemp())
                try:
                    stories = case_dir / "06-stories"
                    stories.mkdir()
                    _write_epic(
                        stories, 1, "one",
                        contract=_valid_contract(dependencies=[]),
                    )
                    _write_epic(
                        stories, 3, "three",
                        contract=_valid_contract(dependencies=[]),
                    )
                    _write_epic(
                        stories, 2, "two",
                        contract=_valid_contract(
                            user_outcome=outcome,
                            user_facing_surface=surface,
                            standalone_validation=steps,
                            dependencies=deps,
                        ),
                    )
                    result = value_contract.validate_value_contracts(case_dir)
                    epic2 = next(
                        entry for entry in result["epics"]
                        if entry["epic_index"] == 2
                    )
                    self.assertEqual(
                        epic2["valid"], expected,
                        f"violations: {epic2['violations']}",
                    )
                    case_count += 1
                finally:
                    shutil.rmtree(case_dir, ignore_errors=True)
        self.assertGreater(case_count, 500)


# ---------------------------------------------------------------------------
# Test-only validation matrix
# ---------------------------------------------------------------------------

class TestValidationSurfaceMatrix(_TempDirMixin, unittest.TestCase):
    """Systematic surface combinations: the gate is a set check."""

    surfaces = (
        "api", "cli", "ui", "e2e", "manual",
        "unit", "integration", "database", "other",
    )
    user_facing = frozenset({"api", "cli", "ui", "e2e", "manual"})

    def test_surface_combinations(self) -> None:
        case_count = 0
        for length in (1, 2, 3):
            for combo in itertools.product(self.surfaces, repeat=length):
                expected = any(
                    surface in self.user_facing for surface in combo)
                steps = [
                    {"step": f"Validation step {index}.",
                     "surface": surface}
                    for index, surface in enumerate(combo, start=1)
                ]
                with self.subTest(surfaces=combo, expected=expected):
                    case_dir = Path(tempfile.mkdtemp())
                    try:
                        stories = case_dir / "06-stories"
                        stories.mkdir()
                        _write_epic(
                            stories, 1, "inventory",
                            contract=_valid_contract(
                                standalone_validation=steps,
                            ),
                        )
                        result = value_contract.validate_value_contracts(
                            case_dir)
                        self.assertEqual(
                            result["valid"], expected,
                            f"violations: {result['epics'][0]['violations']}",
                        )
                        if not expected:
                            codes = {
                                v["code"]
                                for v in result["epics"][0]["violations"]
                            }
                            self.assertIn(
                                "non_user_facing_validation", codes)
                        case_count += 1
                    finally:
                        shutil.rmtree(case_dir, ignore_errors=True)
        self.assertGreater(case_count, 800)

    def test_reported_prose_cases_are_rejected_by_surface(self) -> None:
        """Regression cases from review: prose no longer matters."""
        cases = [
            [
                {"step": "First, run unit tests.", "surface": "unit"},
                {"step": "Then, run integration tests.",
                 "surface": "integration"},
            ],
            [
                {"step": "Inspect the database directly.",
                 "surface": "database"},
            ],
        ]
        for steps in cases:
            with self.subTest(steps=steps):
                case_dir = Path(tempfile.mkdtemp())
                try:
                    stories = case_dir / "06-stories"
                    stories.mkdir()
                    _write_epic(
                        stories, 1, "foundation",
                        contract=_valid_contract(
                            standalone_validation=steps,
                        ),
                    )
                    result = value_contract.validate_value_contracts(case_dir)
                    self.assertFalse(result["valid"])
                    codes = {
                        v["code"]
                        for entry in result["epics"]
                        for v in entry["violations"]
                    }
                    self.assertIn("non_user_facing_validation", codes)
                finally:
                    shutil.rmtree(case_dir, ignore_errors=True)

    def test_mixed_steps_accepted(self) -> None:
        contract = _valid_contract(
            standalone_validation=[
                {"step": "Run unit tests.", "surface": "unit"},
                {"step": "Open the Inventory page and verify the device list.",
                 "surface": "ui"},
            ],
        )
        _write_epic(self.stories_dir, 1, "inventory", contract=contract)
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertTrue(result["valid"])


class TestDuplicateContractRendering(_TempDirMixin, unittest.TestCase):
    def test_duplicate_sections_are_not_rendered(self) -> None:
        valid = _contract_section(_valid_contract())
        invalid = (
            "## Epic Value Contract\n\n```json\n{not valid json}\n```\n\n"
        )
        epic = _write_epic(
            self.stories_dir, 1, "dup",
            raw_section=valid + invalid,
        )
        desc = sync_helper.render_epic_description(epic, {})
        self.assertNotIn("Epic Value Contract", desc)
        self.assertNotIn("not valid json", desc)


class TestValueContractCLI(_TempDirMixin, unittest.TestCase):
    def test_cli_valid_and_invalid(self) -> None:
        _write_epic(self.stories_dir, 1, "inventory",
                    contract=_valid_contract())
        out = StringIO()
        with mock.patch("sys.stdout", out):
            rc = sync_helper.main([
                "validate-value-contracts", str(self.tmpdir)])
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(out.getvalue())["valid"])

        _write_epic(
            self.stories_dir, 1, "inventory",
            contract=_valid_contract(user_outcome=None),
        )
        out = StringIO()
        with mock.patch("sys.stdout", out):
            rc = sync_helper.main([
                "validate-value-contracts", str(self.tmpdir)])
        self.assertEqual(rc, 1)
        self.assertFalse(json.loads(out.getvalue())["valid"])


if __name__ == "__main__":
    unittest.main()