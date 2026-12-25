"""Pay on Form 1040 line 1 besides Forms W-2, from the amount entered to what it changes.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

HOUSEHOLD, CARE, EARNED = "line1.household-wages", "line1.dependent-care-benefits", "line1.other-earned-income"
OTHER = "ss-benefits-scope.no-unsupported-line1-entries"


def _run(wages: int, answers: dict[str, Any], *, child: bool = False) -> tuple[dict[str, Any], set[str]]:
    r = Return()
    if wages:
        _wages(r, wages, wages // 10)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    if child:
        keys = {"child": r.entity("child", "eic-child", "Demo child")}
        r.member("eic.child-roster", "eic.child.relationship", keys, "yes")
        r.answer("birth-date.child", "2015-06-15", keys)
    for fact, value in answers.items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model = saved["model"]
    assumed = {item["source"].removeprefix(P) for node in model["assumptionTree"]["nodes"].values()
               for item in node["assumed"]}
    return {s["field"]["id"].removeprefix(P): s["resolved"] for s in model["sections"]}, assumed


def test_no_other_pay_is_assumed_and_listed() -> None:
    lines, assumed = _run(48000, {})
    assert lines["form1040.line-1z"]["value"] == lines["form1040.line-1a"]["value"] == 48000
    assert {HOUSEHOLD, CARE, EARNED, OTHER} <= assumed


def test_other_pay_adds_to_income() -> None:
    lines, assumed = _run(48000, {HOUSEHOLD: 2000, CARE: 300, EARNED: 50})
    assert [lines[f"form1040.line-{line}"]["value"] for line in ("1b", "1e", "1h", "1z")] == [2000, 300, 50, 50350]
    assert lines["form1040.line-9"]["value"] == 50350
    assert not {HOUSEHOLD, CARE, EARNED} & assumed


@pytest.mark.parametrize("pay", [HOUSEHOLD, CARE, EARNED])
def test_other_pay_is_earned_income_for_the_credits(pay: str) -> None:
    low, more = (_run(5000, answers, child=True)[0] for answers in ({}, {pay: 1000}))
    assert more["form1040.line-27a"]["value"] > low["form1040.line-27a"]["value"]
    # 15% of earned income above $2,500.
    assert [lines["form1040.line-28"]["value"] for lines in (low, more)] == [375, 525]


def test_household_pay_counts_with_no_form_w2() -> None:
    lines, _ = _run(0, {HOUSEHOLD: 2000})
    assert [lines[f"form1040.line-{line}"]["value"] for line in ("1a", "1z", "9")] == [0, 2000, 2000]
    assert lines["form1040.line-27a"]["value"] > 0


def test_pay_that_can_bring_other_taxes_stops_the_return_and_says_why() -> None:
    lines, _ = _run(48000, {OTHER: "no"})
    says = [reason["sentence"] for reason in lines["form1040.line-9"]["reasons"]]
    assert says[0].startswith("In 2025, did you have tips that aren't in box 1 of a Form W-2")
    assert "can bring other taxes" in says[1]
    assert lines["form1040.line-1a"]["value"] == 48000
