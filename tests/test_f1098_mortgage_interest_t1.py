"""Track 1 Form 1098 Mortgage Interest, Schedule A Line 8a: rule evaluation on core v1."""

from __future__ import annotations

import unittest
from decimal import Decimal
from typing import Any

from packages.derivation.evaluator import AccessLog, Environment, EvalBlocked, evaluate
from tests import core_v1

TOTAL = "tax.us.2025.f1098.qualified-interest-total"


class TestF1098MortgageInterestRule(unittest.TestCase):
    rule_when: dict[str, Any]
    rule_value: dict[str, Any]

    @classmethod
    def setUpClass(cls) -> None:
        loaded = core_v1.load_content("tax.us.2025.rule.f1098-line8a.json")
        cls.rule_when = loaded["when"]
        cls.rule_value = loaded["value"]

    def _env(self, box1_values: list[str], *, total: str | None = "15000.0", closed: bool = True) -> Environment:
        return Environment(
            symbols={} if total is None else {TOTAL: Decimal(total)},
            sources={"tax.us.2025.f1098.box1-mortgage-interest": box1_values},
            closed_sets=frozenset(["tax.us.2025.f1098"]) if closed else frozenset(),
            parameters={},
            canon={},
        )

    def test_the_interest_that_counts_is_the_line(self) -> None:
        env = self._env(["15000.0", "5000.0"])
        self.assertTrue(evaluate(self.rule_when, env, AccessLog()))
        self.assertEqual(evaluate(self.rule_value, env, AccessLog()), Decimal("15000.0"))

    def test_an_open_statement_blocks(self) -> None:
        with self.assertRaisesRegex(EvalBlocked, "DEPENDENCY_ABSENT"):
            evaluate(self.rule_when, self._env(["15000.0"], total=None), AccessLog())

    def test_zero_f1098_is_false(self) -> None:
        env = self._env([])
        self.assertFalse(evaluate(self.rule_when, env, AccessLog()))

    def test_unclosed_f1098_blocks(self) -> None:
        env = self._env(["15000.0"], closed=False)
        with self.assertRaisesRegex(EvalBlocked, "SOURCE_SET_UNCLOSED"):
            evaluate(self.rule_when, env, AccessLog())

if __name__ == "__main__":
    unittest.main()
