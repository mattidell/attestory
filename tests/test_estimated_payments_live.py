"""When estimated tax payments and the penalty for paying too little are asked about.

Synthetic ``demo.*`` returns only. The demo wages carry $3,635 of tax.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

PAID = "payments.estimated-and-prior-year-applied"
PENALTY = "line38-scope.no-estimated-tax-penalty"
ASKS_PAID = "Enter the estimated tax payments you made for 2025"
ASKS_PENALTY = "Did you pay less on time for 2025"


def _run(withheld: int, wages: int = 48000, **answers: Any) -> tuple[dict[str, dict[str, Any]], set[str]]:
    r = Return()
    _wages(r, wages, withheld)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    for name, fact in (("paid", PAID), ("penalty", PENALTY)):
        if name in answers:
            r.answer(fact, answers[name])
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    lines = {s["field"]["id"].removeprefix(P + "form1040.line-"): s["resolved"] for s in saved["model"]["sections"]}
    assumed = {item["source"].removeprefix(P) for node in saved["model"]["assumptionTree"]["nodes"].values()
               for item in node["assumed"]}
    return lines, assumed


def _asks(resolved: dict[str, Any]) -> list[str]:
    return [reason["sentence"] for reason in resolved.get("reasons", ())]


@pytest.mark.parametrize("withheld", [5000, 2636], ids=["a refund", "$999 owed"])
def test_owing_little_after_withholding_assumes_no_payments_and_needs_no_penalty_answer(withheld: int) -> None:
    lines, assumed = _run(withheld)
    assert [lines[line].get("value") for line in ("26", "38")] == [0, 0]
    assert PAID in assumed and PENALTY not in assumed


def test_owing_1000_or_more_asks_for_the_payments_first() -> None:
    lines, assumed = _run(2635)
    for line in ("26", "33", "37", "38"):
        says = _asks(lines[line])
        assert len(says) == 1 and says[0].startswith(ASKS_PAID)
    assert not {PAID, PENALTY} & assumed


def test_owing_no_more_than_a_tenth_of_the_tax_asks_nothing() -> None:
    tax = _run(90000, wages=150000)[0]["24"]["value"]
    tenth = tax // 10
    assert tenth > 1000
    assert _run(tax - tenth, wages=150000)[0]["26"].get("value") == 0
    assert _asks(_run(tax - tenth - 1, wages=150000)[0]["26"])[0].startswith(ASKS_PAID)


def test_payments_that_cover_the_tax_are_assumed_to_be_on_time() -> None:
    lines, assumed = _run(2000, paid=1500)
    assert [lines[line].get("value") for line in ("26", "37", "38")] == [1500, 135, 0]
    assert PENALTY in assumed


def test_still_owing_1000_or_more_asks_about_the_penalty_only() -> None:
    lines, _ = _run(2000, paid=0)
    assert [lines[line].get("value") for line in ("26", "37")] == [0, 1635]
    says = _asks(lines["38"])
    assert len(says) == 1 and says[0].startswith(ASKS_PENALTY)


@pytest.mark.parametrize("paid", [0, 1500])
def test_the_penalty_answer_settles_line_38(paid: int) -> None:
    assert _run(2000, paid=paid, penalty="yes")[0]["38"].get("value") == 0
    lines, _ = _run(2000, paid=paid, penalty="no")
    assert lines["38"]["disposition"] == "guard_inapplicable"
    assert lines["37"].get("value") == 1635 - paid


def test_the_penalty_answer_does_not_matter_when_withholding_covers_the_tax() -> None:
    assert _run(5000, penalty="no")[0]["38"].get("value") == 0
