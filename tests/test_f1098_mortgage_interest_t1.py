"""Track 1 Form 1098 Mortgage Interest, Schedule A Line 8a: rule evaluation on core v1."""

from __future__ import annotations

import unittest
from decimal import Decimal
from typing import Any

from packages.derivation.evaluator import AccessLog, Environment, EvalBlocked, evaluate
from tests import core_v1


class TestF1098MortgageInterestRule(unittest.TestCase):
    rule_when: dict[str, Any]
    rule_value: dict[str, Any]

    @classmethod
    def setUpClass(cls) -> None:
        loaded = core_v1.load_content("tax.us.2025.rule.f1098-line8a.json")
        cls.rule_when = loaded["when"]
        cls.rule_value = loaded["value"]

    def _env(
        self,
        box1_values: list[str],
        *,
        same_borrowing_ready: bool = False,
        link_status: list[str] | None = None,
        reasons: list[str] | None = None,
        closed: bool = True,
    ) -> Environment:
        closed_sets = frozenset(["tax.us.2025.f1098"]) if closed else frozenset()
        return Environment(
            symbols={"tax.us.2025.mortgage.same-borrowing-ready": same_borrowing_ready},
            sources={
                "tax.us.2025.f1098.box1-mortgage-interest": box1_values,
                "tax.us.2025.f1098.borrowing-current-link-status": (
                    ["none"] * len(box1_values) if link_status is None else link_status
                ),
                "tax.us.2025.f1098.residence-interest-reason": (
                    ["qualified"] * len(box1_values) if reasons is None else reasons
                ),
            },
            closed_sets=closed_sets,
            parameters={},
            canon={},
            symbol_fact_types={
                "tax.us.2025.f1098.borrowing-current-link-status": "tax.us.2025.f1098.borrowing-current-link-status",
                "tax.us.2025.f1098.residence-interest-reason": "tax.us.2025.f1098.residence-interest-reason",
            },
            categorical_domains={
                "tax.us.2025.f1098.borrowing-current-link-status": ["none", "linked"],
                "tax.us.2025.f1098.residence-interest-reason": [
                    "qualified",
                    "not-paid",
                    "not-collateral",
                    "use-unrelated-personal-expense",
                    "other",
                ],
            },
        )

    def test_single_f1098_in_scope_is_true(self) -> None:
        env = self._env(["15000.0"])
        self.assertTrue(evaluate(self.rule_when, env, AccessLog()))
        self.assertEqual(evaluate(self.rule_value, env, AccessLog()), Decimal("15000.0"))

    def test_multiple_f1098_blocks(self) -> None:
        env = self._env(["15000.0", "5000.0"], same_borrowing_ready=False)
        self.assertTrue(evaluate(self.rule_when, env, AccessLog()))
        with self.assertRaisesRegex(EvalBlocked, "DEPENDENCY_INVALID"):
            evaluate(self.rule_value, env, AccessLog())

    def test_zero_f1098_is_false(self) -> None:
        env = self._env([])
        self.assertFalse(evaluate(self.rule_when, env, AccessLog()))

    def test_disqualified_reason_zeros_and_unhandled_reason_blocks(self) -> None:
        disqualified = self._env(["15000.0"], reasons=["not-collateral"])
        self.assertTrue(evaluate(self.rule_when, disqualified, AccessLog()))
        self.assertEqual(evaluate(self.rule_value, disqualified, AccessLog()), Decimal("0"))
        unhandled = self._env(["15000.0"], reasons=["other"])
        with self.assertRaisesRegex(EvalBlocked, "DEPENDENCY_ABSENT"):
            evaluate(self.rule_value, unhandled, AccessLog())

    def test_unclosed_f1098_blocks(self) -> None:
        env = self._env(["15000.0"], closed=False)
        with self.assertRaisesRegex(EvalBlocked, "SOURCE_SET_UNCLOSED"):
            evaluate(self.rule_when, env, AccessLog())

if __name__ == "__main__":
    unittest.main()
