"""Lifecycle of the current core: deduction, tax, interest closure, projection.

The scenario fixtures named a removed ``package.core-calculations.json`` and
their committed CLI reports byte-compared that snapshot. Those comparisons
are history. The same outcomes run here through ``live_coordinate_run``
(``tests.test_w2g_gambling._run``). Tax figures are the reference outputs
for the same returns. Forward/reference parity of an embedded scenario is
``tests/tax/test_track3_line1a_rule.py``.
"""

from __future__ import annotations

import unittest
from decimal import Decimal

from tests import core_v1
from tests.helpers import current_core_returns as returns
from tests.helpers.current_core_upgrade import base_return
from tests.test_form_1099_withholding import _assert
from tests.test_w2g_gambling import _run
from tests.tax.test_track2_line2b import itemized_mortgage, record_family_amount

P = "tax.us.2025."
STANDARD = "demo.form1040.standard_deduction"
LINE_12E = P + "deductions.line-12e"
TAXABLE = P + "income.taxable-income"
TAX = P + "tax.total-tax"
INTEREST = P + "interest.taxable-total"
UNPINNED = "tax.us.2025.unpinned_result"
UNPINNED_RULE = "tax.us.2025.rule.unpinned-hack"


def _wages(acts: list[dict[str, object]], amount: float) -> None:
    prefix = P + "w2.box1-wages|"
    hits = 0
    for act in acts:
        payload = act.get("payload")
        if not isinstance(payload, dict):
            continue
        finding = payload.get("finding")
        member = payload.get("member")
        if finding is None and isinstance(member, dict):
            finding = member.get("finding")
        if isinstance(finding, dict) and str(finding.get("fact_id", "")).startswith(prefix):
            finding["value"] = amount
            hits += 1
    if hits != 1:
        _assert(acts, "demo.track6.wages", P + "w2.box1-wages", (), amount)


class Track6IntegrationScenarios(unittest.TestCase):
    def test_single_return_matches_the_reference(self) -> None:
        run = _run(returns.base_return(), "demo.track6.single")
        self.assertEqual(run.value(STANDARD), Decimal("15750"))
        self.assertEqual(run.value(TAXABLE), Decimal("34250"))
        self.assertEqual(run.value(TAX), Decimal("3875"))
        self.assertNotIn(UNPINNED, run.pubs)

    def test_wages_120000_crosses_a_bracket(self) -> None:
        # Reference demo/coverage/wages-120000. Taxable income is past the
        # 22 percent bracket's 103,350 ceiling; the removed fixture's 11,600
        # ceiling is not the current schedule.
        acts = returns.base_return()
        _wages(acts, 120000.0)
        run = _run(acts, "demo.track6.bracket")
        self.assertEqual(run.value(TAXABLE), Decimal("104250"))
        self.assertEqual(run.value(TAX), Decimal("17867"))

    def test_itemized_mortgage_matches_the_reference(self) -> None:
        acts = returns.base_return()
        _wages(acts, 120000.0)
        acts = itemized_mortgage(acts, 24000.0)
        run = _run(acts, "demo.track6.itemized")
        self.assertEqual(run.value(STANDARD), Decimal("15750"))
        self.assertEqual(run.value(LINE_12E), Decimal("24000"))
        self.assertEqual(run.value(TAXABLE), Decimal("96000"))
        self.assertEqual(run.value(TAX), Decimal("16040"))

    def test_age_and_blindness_add_two_boxes(self) -> None:
        acts = returns.base_return()
        _assert(acts, "demo.track6.age", P + "taxpayer-over-65", (), True)
        _assert(acts, "demo.track6.blind", P + "taxpayer-blind", (), True)
        _assert(acts, "demo.track6.ssn", P + "senior-deduction.taxpayer-valid-ssn", (), "yes")
        run = _run(acts, "demo.track6.age-blind")
        self.assertEqual(run.value(STANDARD), Decimal("19750"))
        self.assertEqual(run.value(TAXABLE), Decimal("24250"))
        self.assertEqual(run.value(TAX), Decimal("2675"))

    def test_unclosed_interest_blocks_line_2b(self) -> None:
        acts = record_family_amount(
            base_return(), "non-form-interest", 10.0, close=False, tag="nf",
        )
        run = _run(acts, "demo.track6.unclosed")
        self.assertNotIn(INTEREST, run.pubs)
        blocked = {str(row["artifact_id"]): str(row["code"]) for row in run.blocked}
        self.assertEqual(blocked[P + "rule.non-form-interest-subtotal"], "SOURCE_SET_UNCLOSED")
        self.assertIn(P + "rule.form1040-line2b", blocked)

    def test_an_unpinned_rule_is_not_a_package_member(self) -> None:
        members = {member["id"] for member in core_v1.package()["members"]}
        self.assertNotIn(UNPINNED_RULE, members)


if __name__ == "__main__":
    unittest.main()
