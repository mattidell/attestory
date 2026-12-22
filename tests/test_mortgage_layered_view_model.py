"""What a person sees as a connected borrowing moves through the layered walk.

Defaults on, one child overridden, a child unresolved, the shortcut answered,
and the shortcut against a child already on record. Read from the view model of
a recorded two-statement borrowing. Confirming a supersession before an answer
is replaced is witnessed live in ``tests/test_mortgage_layered_live.py``.
"""

from __future__ import annotations

import unittest
from functools import lru_cache
from typing import Any

from tests.helpers.mortgage_slice import run_mortgage_case
from tests.helpers.return_act_builders import _assert
from tests.test_mortgage_borrowing_calculation import BORROWING_REF, _run_connected_case

POSTURE = "tax.us.2025.posture.ordinary-defaults"
CHILD = "tax.us.2025.f1098.owes-the-loan"
NODE = "tax.us.2025.mortgage.shared-owes-the-loan"
EFFECTIVE = "tax.us.2025.f1098.effective-owes-the-loan"
STATEMENT = "demo.f1098.stmt.a"
STATEMENT_KEYS = (("payer", "demo.f1098.lender.a"), ("statement", STATEMENT))
BORROWING_KEYS = (("borrowing", BORROWING_REF),)

# The answers a standing default can supply. What the money paid for stays answered.
DEFAULTABLE = tuple(
    f"tax.us.2025.{scope}|"
    for scope in (
        "f1098.owes-the-loan", "f1098.no-one-else-owes-it", "f1098.this-is-the-original-loan",
        "f1098.mortgage-credit-certificate-received", "mortgage.shared-owes-the-loan",
        "mortgage.shared-no-one-else-owes-it", "mortgage.shared-original-loan",
        "mortgage.shared-credit-certificate",
    )
)


@lru_cache(maxsize=1)
def _recorded() -> tuple[dict[str, Any], ...]:
    acts: list[dict[str, Any]] = []
    _run_connected_case(
        fully_supported_local=True, include_line12e_base_answers=True, engine="slice",
        stop_before_run=True, recorded_acts=acts,
    )
    return tuple(
        act for act in acts
        if not str(act["payload"].get("finding", {}).get("fact_id", "")).startswith(DEFAULTABLE)
    )


def _model(*answers: tuple[str, tuple[tuple[str, str], ...], str]) -> dict[str, Any]:
    acts = list(_recorded())
    _assert(acts, "demo.walk.posture", POSTURE, (),
            {"default": "on", "overrides": []})
    for index, (fact_type, keys, value) in enumerate(answers):
        _assert(acts, f"demo.walk.answer.{index}", fact_type, keys, value)
    model: dict[str, Any] = run_mortgage_case(acts, "demo.run.mortgage.walk").model
    return model


def _node(model: dict[str, Any]) -> dict[str, Any]:
    [node] = [
        row for row in model["assumptionTree"]["nodes"].values()
        if row["symbol"].startswith(EFFECTIVE + "|") and f"statement={STATEMENT}," in row["symbol"]
    ]
    found: dict[str, Any] = node
    return found


def _line8a(model: dict[str, Any]) -> list[float]:
    return [row["value"] for row in model["mortgageBorrowingExplanation"]["line8aFindings"]]


def _sources(items: list[dict[str, Any]]) -> set[str]:
    return {item["source"] for item in items}


class Walk(unittest.TestCase):
    def test_the_borrowing_card_states_the_limits_of_the_calculation(self) -> None:
        for report in _model()["mortgageBorrowingExplanation"]["reports"]:
            self.assertEqual(report["reasonChain"]["value"], "qualified")
            self.assertIn("$750,000", report["reasonChain"]["description"])

    def test_defaults_on_computes_the_line_and_shows_what_was_assumed(self) -> None:
        model = _model()
        self.assertEqual(_line8a(model), [25500.0])
        node = _node(model)
        self.assertEqual((node["status"], node["level"], node["value"]), ("published", "standing_default", "yes"))
        self.assertEqual(_sources(node["assumed"]), {CHILD})
        self.assertEqual(node["said"], [])
        self.assertTrue(node["leftWithPerson"])

    def test_one_statement_answered_no_overrides_only_that_default(self) -> None:
        model = _model((CHILD, STATEMENT_KEYS, "no"))
        node = _node(model)
        self.assertEqual((node["level"], node["value"]), ("granular", "no"))
        self.assertEqual(_sources(node["said"]), {CHILD})
        self.assertEqual(node["assumed"], [])
        self.assertEqual(_line8a(model), [])
        others = [
            row for row in model["assumptionTree"]["nodes"].values()
            if row["symbol"].startswith("tax.us.2025.f1098.effective-original-loan|")
        ]
        self.assertEqual({row["level"] for row in others}, {"standing_default"})

    def test_an_uncertain_answer_is_shown_as_said_and_withholds_the_line(self) -> None:
        model = _model((CHILD, STATEMENT_KEYS, "cannot-tell"))
        node = _node(model)
        self.assertEqual((node["level"], node["value"]), ("granular", "cannot-tell"))
        self.assertEqual(_sources(node["said"]), {CHILD})
        self.assertEqual(_line8a(model), [])

    def test_the_borrowing_answer_is_shown_as_said(self) -> None:
        model = _model((NODE, BORROWING_KEYS, "yes"))
        node = _node(model)
        self.assertEqual((node["level"], node["value"]), ("shortcut", "yes"))
        self.assertIn(NODE, _sources(node["said"]))
        self.assertEqual(node["assumed"], [])
        self.assertEqual(_line8a(model), [25500.0])

    def test_a_borrowing_answer_against_a_statement_answer_shows_both_sides(self) -> None:
        model = _model((NODE, BORROWING_KEYS, "yes"), (CHILD, STATEMENT_KEYS, "no"))
        node = _node(model)
        self.assertEqual(node["code"], "LAYER_CONFLICT")
        self.assertEqual(node["conflict"]["shortcut"]["source"], NODE)
        self.assertEqual(_sources(node["conflict"]["children"]), {CHILD})
        self.assertEqual(_line8a(model), [])


if __name__ == "__main__":
    unittest.main()
