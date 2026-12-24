"""ADR 0077 Parts 3 and 4 at runtime: presence selection with same-run subject reads.

The Track 1a-4 worksheet declaration is a real ``rule-artifact.v1`` rule in
an ``artifact-package.v1`` package (``adr0077_worksheet_fixture``). Every
runtime case goes through package validation, resolution, marshalling from
a kernel state, and both runners, which must agree on values, pins, and
blocked rows. Only the guard cases at the end edit a marshalled rule, to
reach contract failures package validation already refuses.
"""

from __future__ import annotations

import copy
import functools
import unittest
import pytest
from typing import Any

from packages.derivation.runner import RunContext, RunResult
from tests.derivation import adr0077_worksheet_fixture as fx


def setUpModule() -> None:
    # Validate and resolve the default worksheet package once per module/worker
    # so individual fast-lane runtime cases reuse it instead of paying cold
    # schema validation of the real worksheet citizen inside each timed call.
    fx.default_material()


def codes(validation: Any) -> list[str]:
    return [issue.code for issue in validation.issues]


def run_case(rows: list[dict[str, Any]], citizens: list[tuple[dict[str, Any], str]] | None = None,
             **kwargs: Any) -> tuple[RunResult, RunResult]:
    ctx = fx.marshal(citizens, rows, **kwargs)
    return fx.both_runners(ctx)


def derived_pins(pins: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [pin for pin in pins if pin.get("origin") == "derived"]


class Agreeing(unittest.TestCase):
    def assert_agree(self, forward: RunResult, reference: RunResult) -> None:
        self.assertEqual(fx.signature(forward), fx.signature(reference))


@pytest.mark.live  # Each case validates a whole v1 package; near the fast-lane budget on the CI runner.
class WorksheetValidates(unittest.TestCase):
    """Part 4 "Validation" and Part 3 "Validation" on the real declaration."""

    def test_the_track_1a4_declaration_validates_in_a_v1_package(self) -> None:
        _package, validation = fx.validate(fx.parts())
        self.assertTrue(validation.ok, validation.issues)

    def test_reachability_from_the_worksheet_alone(self) -> None:
        # The declared reads and the activity are edges: the worksheet reaches
        # every status rule, the conclusion chain, the activity facts and the
        # family without listing them. (A standalone fact type reached only
        # by a ref name is unreachable for every rule today; not this track.)
        _package, validation = fx.validate(fx.parts(), entrypoints=[fx.WORKSHEET, fx.COUNT_RULE])
        unreachable = {issue.member_id for issue in validation.issues if issue.code == "MEMBER_UNREACHABLE"}
        expected_reached = {
            *(fx.read_publisher_id(symbol) for symbol, _subject in fx.WORKSHEET_READS),
            fx.BOX1, fx.INERT_FACT,
        }
        self.assertEqual(unreachable & expected_reached, set())

    def _worksheet_issue(self, edit: Any) -> list[str]:
        sheet = fx.worksheet()
        edit(sheet)
        _package, validation = fx.validate(fx.parts(worksheet_rule=sheet))
        return codes(validation)

    def test_a_rule_with_subject_and_selection_is_rejected(self) -> None:
        def edit(sheet: dict[str, Any]) -> None:
            sheet["subject"] = {"id": fx.BOX1, "version": "v1"}
        self.assertIn("RULE_SELECTION_SUBJECT_INVALID", self._worksheet_issue(edit))

    def test_top_level_must_be_neutral(self) -> None:
        def edit(sheet: dict[str, Any]) -> None:
            sheet["requires"] = ["rounding.convention"]
        self.assertIn("RULE_DECLARATIVE_TOP_LEVEL_INVALID", self._worksheet_issue(edit))

    def test_path_ids_are_unique_and_neither_is_reserved(self) -> None:
        def duplicate(sheet: dict[str, Any]) -> None:
            sheet["selection"]["paths"][1]["id"] = sheet["selection"]["paths"][0]["id"]
        self.assertIn("RULE_SELECTION_PATH_IDS_NOT_UNIQUE", self._worksheet_issue(duplicate))

        def reserved(sheet: dict[str, Any]) -> None:
            sheet["selection"]["paths"][1]["id"] = "neither"
        self.assertIn("RULE_SELECTION_PATH_IDS_NOT_UNIQUE", self._worksheet_issue(reserved))

    def test_activity_members_resolve_on_the_fact_surface(self) -> None:
        def edit(sheet: dict[str, Any]) -> None:
            sheet["selection"]["paths"][1]["activity"]["member_fact_types"] = [
                {"id": "demo.tax.adr0077.undeclared", "version": "v1"},
            ]
        self.assertIn("RULE_SELECTION_ACTIVITY_SURFACE_INVALID", self._worksheet_issue(edit))

    def test_requires_are_the_refs_and_undeclared_collects(self) -> None:
        def missing_ref(sheet: dict[str, Any]) -> None:
            path = sheet["selection"]["paths"][0]
            path["requires"] = path["requires"][1:]
            path["pins"] = path["pins"][1:]
        self.assertIn("RULE_SELECTION_DEPENDENCIES_INVALID", self._worksheet_issue(missing_ref))

        def declared_symbol_as_requires(sheet: dict[str, Any]) -> None:
            path = sheet["selection"]["paths"][1]
            path["requires"] = [*path["requires"], fx.CONCLUSION]
            path["pins"] = [*path["pins"], {"role": "input", "id": fx.CONCLUSION, "version": "v1", "origin": "assertion"}]
        self.assertIn("RULE_SELECTION_DEPENDENCIES_INVALID", self._worksheet_issue(declared_symbol_as_requires))

    def test_path_pins_are_one_per_requires_in_order(self) -> None:
        def reordered(sheet: dict[str, Any]) -> None:
            path = sheet["selection"]["paths"][0]
            path["pins"] = list(reversed(path["pins"]))
        self.assertIn("RULE_SELECTION_PINS_INVALID", self._worksheet_issue(reordered))

        def relabelled(sheet: dict[str, Any]) -> None:
            path = sheet["selection"]["paths"][0]
            path["pins"][1] = {**path["pins"][1], "origin": "declared_default"}
        self.assertIn("RULE_SELECTION_PINS_INVALID", self._worksheet_issue(relabelled))

    def test_a_declared_read_needs_a_publisher_with_that_subject(self) -> None:
        def no_publisher(sheet: dict[str, Any]) -> None:
            sheet["selection"]["paths"][1]["reads_subject_results"] = [
                {"symbol": "demo.tax.adr0077.unpublished", "subject": {"id": fx.BOX1, "version": "v1"}},
            ]
        self.assertIn("RULE_SUBJECT_RESULTS_INVALID", self._worksheet_issue(no_publisher))

        def wrong_subject(sheet: dict[str, Any]) -> None:
            sheet["selection"]["paths"][1]["reads_subject_results"] = [
                {"symbol": fx.CONCLUSION, "subject": {"id": fx.INCL, "version": "v1"}},
            ]
        self.assertIn("RULE_SUBJECT_RESULTS_INVALID", self._worksheet_issue(wrong_subject))


class TrackOneA4Cases(Agreeing):
    """Selection outcomes that the current combined/inert worksheet still has.

    The old/new value-tree cases (five answer collects, a 2500 cap from that
    branch, derived-finding v3) described a shape ``rule.sli-worksheet`` no
    longer has.
    """

    def test_both_present_blocks_on_the_named_token_and_pins_activity(self) -> None:
        rows = [
            *fx.case_rows("old-only"),
            fx.row("demo.finding.inert", fx.INERT_FACT, (("tax-year", "2025"),), "present"),
        ]
        forward, reference = run_case(rows)
        self.assert_agree(forward, reference)
        for result in (forward, reference):
            outcome = fx.line21(result)
            self.assertEqual(outcome["disposition"], "blocked")
            self.assertEqual(outcome["code"], "DEPENDENCY_INVALID")
            self.assertEqual(outcome["missing"], [fx.REFUSAL_TOKEN])
            inputs = {pin["id"] for pin in outcome["pins"] if pin["role"] == "input"}
            self.assertEqual(inputs, {"demo.finding.box.demo-stmt", "demo.finding.inert"})
            self.assertEqual(derived_pins(outcome["pins"]), [])

    def test_closed_empty_publishes_zero_with_no_derived_pin(self) -> None:
        forward, reference = run_case(fx.case_rows("closed-empty"))
        self.assert_agree(forward, reference)
        for result in (forward, reference):
            outcome = fx.line21(result)
            self.assertEqual(outcome["value"], "0")
            self.assertEqual(outcome["finding"]["schema"], "derived-finding.v1")
            self.assertEqual(derived_pins(outcome["finding"]["pins"]), [])
            self.assertIn("demo.finding.f1098e-closure", {pin["id"] for pin in outcome["finding"]["pins"]})

    def test_nonempty_neither_blocks_naming_the_statements(self) -> None:
        # Combined activates on any box 1. It does not name the statement
        # facts; it waits on the effective scope symbols that path requires.
        rows = [*fx.case_rows("nonempty-neither"), fx.box("demo-stmt-b", "1000")]
        forward, reference = run_case(rows)
        self.assert_agree(forward, reference)
        for result in (forward, reference):
            outcome = fx.line21(result)
            self.assertEqual(outcome["disposition"], "blocked")
            self.assertEqual(outcome["code"], "DEPENDENCY_ABSENT")
            self.assertEqual(outcome["missing"], [
                "tax.us.2025.sli-scope.legally-obligated-for-interest-effective",
                "tax.us.2025.income-exclusions.no-form-2555-effective",
                "tax.us.2025.income-exclusions.no-form-4563-effective",
                "tax.us.2025.income-exclusions.no-excluded-puerto-rico-income-effective",
                "tax.us.2025.sli-scope.not-claimed-as-dependent-effective",
            ])
            self.assertEqual(derived_pins(outcome["pins"]), [])


class LazyRead(Agreeing):
    """The declared read refuses only when the selected expression reaches it."""

    def test_married_filing_separately_blocks_before_reading_the_entries(self) -> None:
        # The combined path requires the effective scope symbols before it
        # evaluates filing status. Those are supplied; the statement reads
        # are not, and the block still does not pin them.
        effective = (
            "tax.us.2025.schedule1-adjustments-scope.no-line15-deductible-se-effective",
            "tax.us.2025.sli-scope.legally-obligated-for-interest-effective",
            "tax.us.2025.income-exclusions.no-form-2555-effective",
            "tax.us.2025.income-exclusions.no-form-4563-effective",
            "tax.us.2025.income-exclusions.no-excluded-puerto-rico-income-effective",
            "tax.us.2025.sli-scope.not-claimed-as-dependent-effective",
        )
        rows = [
            *fx.return_inputs(filing_status="married_filing_separately"),
            fx.box(), *fx.links(loan_answer=None),
            *(
                fx.row(f"demo.finding.effective.{fact.rsplit('.', 1)[-1]}", fact, (("tax-year", "2025"),), "yes")
                for fact in effective
            ),
        ]
        forward, reference = run_case(rows)
        self.assert_agree(forward, reference)
        for result in (forward, reference):
            outcome = fx.line21(result)
            self.assertEqual(outcome["code"], "SLI_MFS_INELIGIBLE")
            self.assertEqual(derived_pins(outcome["pins"]), [])


class ActivityOnlySource(Agreeing):
    """A selection whose activity fact type appears nowhere else in any rule.

    The current row must reach marshalling and select its path, not
    silently take the default. It is registered as a source only: it binds
    no scalar input and is not a collect name.
    """

    ONLY_A = "demo.tax.adr0077.activity-only-a"
    ONLY_B = "demo.tax.adr0077.activity-only-b"
    SYMBOL = "demo.tax.adr0077.activity-only-result"

    def _citizens(self) -> list[tuple[dict[str, Any], str]]:
        def path(path_id: str, member: str, value: int) -> dict[str, Any]:
            return {
                "id": path_id,
                "activity": {"kind": "source_nonempty", "member_fact_types": [{"id": member, "version": "v1"}]},
                "reads_subject_results": [], "requires": [], "pins": [], "when": True, "value": value,
            }
        selector = fx.rule("demo.rule.adr0077.activity-only", publishes=self.SYMBOL, value=0)
        selector.pop("value")
        selector["selection"] = {
            "mode": "exclusive_presence",
            "conflict": "refuse",
            "paths": [path("a", self.ONLY_A, 1), path("b", self.ONLY_B, 2)],
            "default": {"id": "neither", "reads_subject_results": [], "requires": [], "pins": [],
                        "when": True, "value": 0},
            "refusal": {"code": "DEPENDENCY_INVALID", "missing": ["demo-activity-only-both"], "pins": []},
        }
        return [
            (fx.fact_type(self.ONLY_A, fx.YEAR_KEYS, ["present"]), "fact-type"),
            (fx.fact_type(self.ONLY_B, fx.YEAR_KEYS, ["present"]), "fact-type"),
            (selector, "computation"),
        ]

    def _row(self, member: str) -> dict[str, Any]:
        return fx.row(f"demo.finding.{member.rsplit('.', 1)[-1]}", member, (("tax-year", "2025"),), "present")

    def _run_rows(self, rows: list[dict[str, Any]]) -> tuple[RunContext, dict[str, Any]]:
        ctx = fx.marshal(self._citizens(), rows, closed=False)
        forward, reference = fx.both_runners(ctx)
        self.assert_agree(forward, reference)
        found = [pub.finding for pub in forward.publications if pub.finding["symbol"] == self.SYMBOL]
        rows_out = [row for row in forward.dispositions if row.get("artifact_id") == "demo.rule.adr0077.activity-only"]
        return ctx, {"value": found[0]["value"] if found else None, "row": rows_out[0]}

    def test_the_current_row_selects_its_path(self) -> None:
        ctx, outcome = self._run_rows([self._row(self.ONLY_A)])
        self.assertEqual(outcome["value"], "1")
        self.assertIn(self.ONLY_A, {source.name for source in ctx.sources})
        # Source delivery only: no scalar input, no collect read.
        self.assertNotIn(self.ONLY_A, {item.symbol for item in ctx.inputs})
        _ctx, outcome = self._run_rows([self._row(self.ONLY_B)])
        self.assertEqual(outcome["value"], "2")

    def test_no_row_takes_the_default_and_both_refuse(self) -> None:
        _ctx, outcome = self._run_rows([])
        self.assertEqual(outcome["value"], "0")
        _ctx, outcome = self._run_rows([self._row(self.ONLY_A), self._row(self.ONLY_B)])
        self.assertIsNone(outcome["value"])
        self.assertEqual(outcome["row"]["missing"], ["demo-activity-only-both"])
        self.assertEqual(
            sorted(pin["id"] for pin in outcome["row"]["pins"] if pin["role"] == "input"),
            ["demo.finding.activity-only-a", "demo.finding.activity-only-b"],
        )


@functools.cache
def _marshalled() -> RunContext:
    return fx.marshal(None, fx.case_rows("old-only"))


def _with_worksheet(ctx: RunContext, edit: Any) -> RunContext:
    rules = copy.deepcopy(ctx.rules)
    for item in rules:
        if item["id"] == fx.WORKSHEET:
            edit(item)
    return RunContext(**{**ctx.__dict__, "rules": rules})


class SelectionNeverFallsThrough(Agreeing):
    """A contract failure blocks with the existing token; ``rule["value"]`` is never read."""

    def _blocked(self, edit: Any, token: str) -> None:
        forward, reference = fx.both_runners(_with_worksheet(_marshalled(), edit))
        self.assert_agree(forward, reference)
        for result in (forward, reference):
            outcome = fx.line21(result)
            self.assertEqual(outcome["disposition"], "blocked")
            self.assertEqual(outcome["code"], "DEPENDENCY_INVALID")
            self.assertEqual(outcome["missing"], [token])

    def test_top_level_contract(self) -> None:
        def edit(sheet: dict[str, Any]) -> None:
            sheet["when"] = False
        self._blocked(edit, "declarative-top-level-contract-invalid")

    def test_duplicate_path_ids(self) -> None:
        def edit(sheet: dict[str, Any]) -> None:
            sheet["selection"]["paths"][1]["id"] = sheet["selection"]["paths"][0]["id"]
        self._blocked(edit, "selection-path-id-duplicate")

    def test_path_pin_contract(self) -> None:
        def edit(sheet: dict[str, Any]) -> None:
            sheet["selection"]["paths"][0]["pins"] = []
        self._blocked(edit, "selection-path-pin-contract-invalid")

    def test_a_selection_on_another_schema_is_never_evaluated_as_a_value_rule(self) -> None:
        def edit(sheet: dict[str, Any]) -> None:
            # rule-artifact.v1 is the selection schema. Another schema must
            # not fall through to ``rule["value"]`` (the worksheet has none).
            sheet["schema"] = "demo.not-rule-artifact"
        self._blocked(edit, "declarative-top-level-contract-invalid")


if __name__ == "__main__":
    unittest.main()
