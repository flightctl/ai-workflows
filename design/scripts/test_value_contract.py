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
            "Apply the schema.",
            "Call the API with curl and verify devices are returned.",
            "Run `app inventory list` and verify the same devices.",
            "Open the Inventory page and verify the same devices.",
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
                         '"standalone_validation": ["Run the CLI"], '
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

    def test_non_string_validation_steps_fail(self) -> None:
        contract = _valid_contract(standalone_validation=["Run the CLI", 7])
        _write_epic(self.stories_dir, 1, "inventory", contract=contract)
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertFalse(result["valid"])
        codes = {v["code"] for v in result["epics"][0]["violations"]}
        self.assertIn("invalid_standalone_validation", codes)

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

    def test_coordinated_test_only_actions_fail(self) -> None:
        for step in [
            "Run unit tests and run integration tests.",
            "Run unit tests, run integration tests.",
            "Run unit tests and then run integration tests.",
            "Run unit tests & run integration tests.",
        ]:
            with self.subTest(step=step):
                case_dir = Path(tempfile.mkdtemp())
                try:
                    stories = case_dir / "06-stories"
                    stories.mkdir()
                    _write_epic(
                        stories, 1, "foundation",
                        contract=_valid_contract(
                            standalone_validation=[step],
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

    def test_coordinated_mixed_actions_pass(self) -> None:
        contract = _valid_contract(
            standalone_validation=[
                "Run unit tests and open the Inventory page.",
            ],
        )
        _write_epic(self.stories_dir, 1, "inventory", contract=contract)
        result = value_contract.validate_value_contracts(self.tmpdir)
        self.assertTrue(result["valid"])

    def test_path_parameters_and_json_examples_pass(self) -> None:
        contract = _valid_contract(
            user_facing_surface="GET /devices/{device_id}",
            standalone_validation=[
                "Call GET /devices/{device_id} and verify the device.",
                'Check the report API with {"pattern":"a{2}"} and verify.',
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
                    "Use the API from Epic 1 to open the report.",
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
                    "Use the API from Epic 1 to open the report.",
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
                    "Use Epics 1 and 2 to verify the report.",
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
                    "This does not require Epic 1.",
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
        (["Run the CLI and verify the output."], True),
        (["Run unit tests.", "Open the Inventory page."], True),
        (["Run unit tests."], False),
        (["Run unit tests.", "Run integration tests."], False),
        ([], False),
        ([""], False),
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

class TestTestOnlyValidationMatrix(_TempDirMixin, unittest.TestCase):
    test_only_steps = [
        "Run unit tests.",
        "Run only unit tests.",
        "Only run unit tests.",
        "Run just unit tests.",
        "Just run unit tests.",
        "Run the unit test suite.",
        "Run unit tests alone.",
        "Run unit tests by themselves.",
        "Run unit tests exclusively.",
        "Run unit tests for now.",
        "Run unit tests to verify the CLI.",
        "Run unit tests to verify the CLI and UI.",
        "Run unit & integration tests.",
        "Run unit tests and integration tests.",
        "Run unit tests plus integration tests.",
        "Run automated unit tests.",
        "Run unit testing.",
        "Run integration testing.",
        "Run unit tests for the inventory package.",
        "Run unit tests in the inventory package.",
        "Run unit tests for the API.",
        "Run unit tests with integration tests.",
        "Run unit tests with the database.",
        "Run integration tests for the inventory package.",
        "Run integration tests with the real database.",
        "Run unit tests for the inventory package and integration tests.",
        "Run unit tests and run integration tests.",
        "Run unit tests, then run integration tests.",
        "Direct database inspection.",
        "Not possible without Epic 2.",
    ]
    user_facing_steps = [
        "Run the CLI and verify the output.",
        "Open the Inventory page.",
        "Run unit tests, then exercise the CLI.",
        "Run unit tests and e2e tests.",
        "Run e2e tests.",
        "Run unit tests to verify the CLI, then open the UI.",
        "Run unit tests to verify the CLI; open UI.",
        "Run unit tests by themselves, then open the UI.",
        "Run unit tests with the API.",
        "Run unit tests with the UI.",
        "Run unit tests with the CLI.",
        "Run unit tests with e2e tests.",
        "Run unit tests with manual tests.",
        "Run integration tests using the real CLI.",
        "Run integration tests with the actual UI.",
        "Run integration tests using their API.",
        "Run integration tests with the real database UI.",
        "Run unit tests for the inventory package and open the UI.",
        "Run unit tests for the inventory package and e2e tests.",
        "Use the API to open the report.",
    ]

    def test_test_only_steps_rejected(self) -> None:
        for index, step in enumerate(self.test_only_steps, start=1):
            with self.subTest(step=step):
                case_dir = Path(tempfile.mkdtemp())
                try:
                    stories = case_dir / "06-stories"
                    stories.mkdir()
                    _write_epic(
                        stories, 1, "foundation",
                        contract=_valid_contract(
                            standalone_validation=[step],
                        ),
                    )
                    result = value_contract.validate_value_contracts(case_dir)
                    self.assertFalse(
                        result["valid"],
                        f"expected test-only rejection: {step}",
                    )
                    codes = {
                        v["code"]
                        for entry in result["epics"]
                        for v in entry["violations"]
                    }
                    self.assertIn("non_user_facing_validation", codes)
                finally:
                    shutil.rmtree(case_dir, ignore_errors=True)

    def test_user_facing_steps_accepted(self) -> None:
        for index, step in enumerate(self.user_facing_steps, start=1):
            with self.subTest(step=step):
                case_dir = Path(tempfile.mkdtemp())
                try:
                    stories = case_dir / "06-stories"
                    stories.mkdir()
                    _write_epic(
                        stories, 1, "inventory",
                        contract=_valid_contract(
                            standalone_validation=[step],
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

    def test_mixed_steps_accepted(self) -> None:
        contract = _valid_contract(
            standalone_validation=[
                "Run unit tests.",
                "Open the Inventory page and verify the device list.",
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