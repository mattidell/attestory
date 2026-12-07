"""Standard deduction, taxable income, and tax on the current core.

The removed core-calculations fixture package is gone. Returns run through
``live_coordinate_run`` (``tests.test_w2g_gambling._run``). Figures that
differ from the old 15,000 / 30,000 standard deduction are the 2025 amounts
on core v1, which the reference outputs record for the same wages
(``demo/coverage/wages-50000``, ``demo/coverage/wages-120000``,
``demo/coverage/mortgage-24000``) and which the age chart records for one
and two boxes (``docs/.../age-blindness-asked-evidence/track0.py``).

A person 65 or older also receives the senior deduction. That is current
behaviour, not a change to the standard-deduction boxes.
"""

from __future__ import annotations

import unittest
from decimal import Decimal
from typing import Any

from packages.derivation.evaluator import BLOCK_CATEGORICAL_DOMAIN_MISMATCH, BLOCK_INVALID
from packages.derivation.loader import DerivationSchemas, load_canon
from packages.derivation.runner import InputFinding, RunContext, run
from tests import core_v1
from tests.helpers import current_core_returns as returns
from tests.test_form_1099_withholding import _assert
from tests.test_w2g_gambling import _run, _w2g_return
from tests.tax.test_track2_line2b import itemized_mortgage

P = "tax.us.2025."
STANDARD = "demo.form1040.standard_deduction"
LINE_12E = P + "deductions.line-12e"
SENIOR = P + "deductions.schedule-1a"
TAXABLE = P + "income.taxable-income"
TAX = P + "tax.total-tax"


def _say(acts: list[dict[str, object]], fact_type: str, value: object, finding_id: str) -> None:
    prefix = fact_type + "|"
    for act in acts:
        payload = act.get("payload")
        if not isinstance(payload, dict):
            continue
        finding = payload.get("finding")
        member = payload.get("member")
        if finding is None and isinstance(member, dict):
            finding = member.get("finding")
        if isinstance(finding, dict) and str(finding.get("fact_id", "")).startswith(prefix):
            finding["value"] = value
            return
    _assert(acts, finding_id, fact_type, (), value)


def _wages(acts: list[dict[str, object]], amount: float) -> None:
    _say(acts, P + "w2.box1-wages", amount, "demo.track3.wages")


class TestCoreTaxConditions(unittest.TestCase):
    def test_single_filer_standard_deduction_and_tax(self) -> None:
        # wages 50,000, single. Reference demo/coverage/wages-50000.
        run = _run(_w2g_return([]), "demo.track3.single")
        self.assertEqual(run.value(STANDARD), Decimal("15750"))
        self.assertEqual(run.value(LINE_12E), Decimal("15750"))
        self.assertEqual(run.value(TAXABLE), Decimal("34250"))
        self.assertEqual(run.value(TAX), Decimal("3875"))

    def test_mfj_filer_with_spouse_age_addition(self) -> None:
        # wages 50,000, joint, spouse 65 or older: base 31,500 + 1,600, senior 6,000.
        # Taxable 10,900 and tax 1,093 are the age chart's married-filing-jointly row.
        acts = _w2g_return([], joint=True)
        _say(acts, P + "spouse-over-65", True, "demo.track3.spouse-age")
        _say(acts, P + "senior-deduction.spouse-valid-ssn", "yes", "demo.track3.spouse-ssn")
        run = _run(acts, "demo.track3.mfj-age")
        self.assertEqual(run.value(STANDARD), Decimal("33100"))
        self.assertEqual(run.value(LINE_12E), Decimal("33100"))
        self.assertEqual(run.value(SENIOR), Decimal("6000"))
        self.assertEqual(run.value(TAXABLE), Decimal("10900"))
        self.assertEqual(run.value(TAX), Decimal("1093"))

    def test_single_over_65_and_blind(self) -> None:
        # wages 50,000, single, both boxes: 15,750 + 4,000, senior 6,000.
        # Taxable 24,250 and tax 2,675 are the age chart's single row.
        acts = _w2g_return([])
        _say(acts, P + "taxpayer-over-65", True, "demo.track3.age")
        _say(acts, P + "taxpayer-blind", True, "demo.track3.blind")
        _say(acts, P + "senior-deduction.taxpayer-valid-ssn", "yes", "demo.track3.ssn")
        run = _run(acts, "demo.track3.age-blind")
        self.assertEqual(run.value(STANDARD), Decimal("19750"))
        self.assertEqual(run.value(LINE_12E), Decimal("19750"))
        self.assertEqual(run.value(SENIOR), Decimal("6000"))
        self.assertEqual(run.value(TAXABLE), Decimal("24250"))
        self.assertEqual(run.value(TAX), Decimal("2675"))

    def test_itemized_deductions_override(self) -> None:
        # wages 120,000 and Form 1098 interest 24,000. Reference
        # demo/coverage/mortgage-24000: the standard amount stays 15,750 and
        # line 12e is the larger itemized total.
        acts = returns.base_return()
        _wages(acts, 120000.0)
        acts = itemized_mortgage(acts, 24000.0)
        run = _run(acts, "demo.track3.itemized")
        self.assertEqual(run.value(STANDARD), Decimal("15750"))
        self.assertEqual(run.value(LINE_12E), Decimal("24000"))
        self.assertEqual(run.value(TAXABLE), Decimal("96000"))
        self.assertEqual(run.value(TAX), Decimal("16040"))

    def test_categorical_validation_invalid_enum(self) -> None:
        ctx = _categorical_context("divorced")
        result = run(ctx, DerivationSchemas())
        blocked = next(row for row in result.blocked if row["artifact_id"] == "demo.rule.filing-status")
        self.assertEqual(blocked["code"], BLOCK_INVALID)

    def test_categorical_validation_domain_mismatch(self) -> None:
        rule = _compare_rule(
            right_fact="tax.us.2025.taxpayer-over-65",
            right_value="single",
            rule_id="demo.rule.bad-compare",
        )
        ctx = _categorical_context("single", rules=[rule])
        result = run(ctx, DerivationSchemas())
        blocked = next(row for row in result.blocked if row["artifact_id"] == "demo.rule.bad-compare")
        self.assertEqual(blocked["code"], BLOCK_CATEGORICAL_DOMAIN_MISMATCH)


def _fact_types() -> list[dict[str, Any]]:
    bundle = core_v1.load_content("core_calculations.bundle.json")
    wanted = {"tax.us.2025.filing-status", "tax.us.2025.taxpayer-over-65"}
    return [fact for fact in bundle["fact_types"] if fact["id"] in wanted]


def _compare_rule(*, right_fact: str, right_value: str, rule_id: str) -> dict[str, Any]:
    return {
        "schema": "rule-artifact.v1",
        "id": rule_id,
        "version": "v1",
        "scope": {"tax_year": 2025, "jurisdiction": "US-federal", "family": "individual-income-tax"},
        "role": "computation",
        "requires": ["filing_status"],
        "pins": [{"role": "input", "id": "tax.us.2025.filing-status", "version": "v1", "origin": "assertion"}],
        "when": True,
        "value": {
            "op": "categorical_compare",
            "cmp": "eq",
            "left": {"op": "ref", "name": "filing_status"},
            "right": {
                "op": "category_literal",
                "fact_type": {"id": right_fact, "version": "v1"},
                "value": right_value,
            },
        },
        "publishes": "demo.track3.compare",
        "blocked": {"code": "DEPENDENCY_ABSENT", "missing": ["filing_status"]},
    }


def _categorical_context(filing_status: str, rules: list[dict[str, Any]] | None = None) -> RunContext:
    schemas = DerivationSchemas()
    rule = _compare_rule(
        right_fact="tax.us.2025.filing-status",
        right_value="single",
        rule_id="demo.rule.filing-status",
    )
    return RunContext(
        run_id="demo.track3.categorical",
        rules=rules if rules is not None else [rule],
        parameters={},
        canon=load_canon(schemas),
        inputs=[
            InputFinding(
                finding_id="demo-filing-status",
                role="input",
                symbol="filing_status",
                value=filing_status,
            )
        ],
        sources=[],
        adoption_pin={
            "id": core_v1.PACKAGE_ID,
            "role": "adoption",
            "version": core_v1.PACKAGE_VERSION,
        },
        governance_pins=[{"id": "governance.constitution", "role": "governance", "version": "v1"}],
        fact_types=_fact_types(),
        input_bindings=[
            row for row in core_v1.package()["input_bindings"] if row["symbol"] == "filing_status"
        ],
    )


if __name__ == "__main__":
    unittest.main()
