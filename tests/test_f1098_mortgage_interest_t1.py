"""Track 1 Form 1098 Mortgage Interest, Schedule A Line 8a: rule evaluation on core v1."""

from __future__ import annotations

import unittest
from decimal import Decimal
from typing import Any

from packages.derivation.evaluator import AccessLog, Environment, EvalBlocked, evaluate
from tests import core_v1

OUTCOME = "tax.us.2025.f1098.interest-outcome"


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
        outcome: str = "all",
        same_borrowing_ready: bool = False,
        closed: bool = True,
    ) -> Environment:
        return Environment(
            symbols={OUTCOME: outcome, "tax.us.2025.mortgage.same-borrowing-ready": same_borrowing_ready},
            sources={"tax.us.2025.f1098.box1-mortgage-interest": box1_values},
            closed_sets=frozenset(["tax.us.2025.f1098"]) if closed else frozenset(),
            parameters={},
            canon={},
            symbol_fact_types={OUTCOME: OUTCOME},
            categorical_domains={OUTCOME: ["all", "none", "per-loan"]},
        )

    def test_single_f1098_in_scope_is_true(self) -> None:
        env = self._env(["15000.0"])
        self.assertTrue(evaluate(self.rule_when, env, AccessLog()))
        self.assertEqual(evaluate(self.rule_value, env, AccessLog()), Decimal("15000.0"))

    def test_multiple_f1098_blocks(self) -> None:
        for outcome in ("all", "per-loan"):
            env = self._env(["15000.0", "5000.0"], outcome=outcome)
            self.assertTrue(evaluate(self.rule_when, env, AccessLog()))
            with self.assertRaisesRegex(EvalBlocked, "DEPENDENCY_INVALID"):
                evaluate(self.rule_value, env, AccessLog())

    def test_a_ready_loan_adds_its_statements(self) -> None:
        env = self._env(["15000.0", "5000.0"], outcome="per-loan", same_borrowing_ready=True)
        self.assertEqual(evaluate(self.rule_value, env, AccessLog()), Decimal("20000.0"))

    def test_no_qualifying_interest_is_zero(self) -> None:
        env = self._env(["15000.0"], outcome="none")
        self.assertTrue(evaluate(self.rule_when, env, AccessLog()))
        self.assertEqual(evaluate(self.rule_value, env, AccessLog()), Decimal("0"))

    def test_zero_f1098_is_false(self) -> None:
        env = self._env([])
        self.assertFalse(evaluate(self.rule_when, env, AccessLog()))

    def test_unclosed_f1098_blocks(self) -> None:
        env = self._env(["15000.0"], closed=False)
        with self.assertRaisesRegex(EvalBlocked, "SOURCE_SET_UNCLOSED"):
            evaluate(self.rule_when, env, AccessLog())

if __name__ == "__main__":
    unittest.main()
