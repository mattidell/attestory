"""The deduction for REIT dividends (Form 1099-DIV box 5), on Form 1040 line 13a.

Synthetic ``demo.*`` returns only. A single person's standard deduction is $15,750.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

BOX5 = "form8995.reit-dividends"
OTHER = "qbi.no-qbi-deduction-declared"


def _run(wages: int, answers: dict[str, Any], *, ordinary: int = 0, qualified: int = 0, gain: int = 0) -> dict[str, Any]:
    r = Return()
    _wages(r, wages, wages // 4)
    if ordinary:
        keys = {"payer": r.entity("fund", "dividend-payer", "Demo fund"),
                "statement": r.entity("1099", "1099div-statement", "Demo 1099-DIV")}
        r.member("f1099div.1a", "f1099div.box1a-ordinary", keys, ordinary)
        if qualified:
            r.member("f1099div.1b", "f1099div.box1b-qualified", keys, qualified)
        if gain:
            r.member("f1099div.2a", "f1099div.box2a-capital-gain-distribution", keys, gain)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    for fact, value in answers.items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    return {s["field"]["id"].removeprefix(P): s["resolved"] for s in saved["model"]["sections"]}


def test_a_fifth_of_the_dividends_comes_off_taxable_income() -> None:
    before = _run(48000, {}, ordinary=1000)
    after = _run(48000, {BOX5: 600}, ordinary=1000)
    assert before["form1040.line-13a"]["value"] == 0
    assert after["form1040.line-13a"]["value"] == 120
    assert before["form1040.line-15"]["value"] - after["form1040.line-15"]["value"] == 120


@pytest.mark.parametrize(("wages", "ordinary", "qualified", "gain", "deduction"), [
    (15750, 1000, 0, 0, 200),    # $1,000 of taxable income: a fifth of it, less than a fifth of box 5
    (15750, 1000, 400, 0, 120),  # qualified dividends don't count toward the limit
    (15750, 1000, 0, 300, 200),  # and neither do capital gain distributions
    (14000, 1000, 0, 0, 0),      # no taxable income
    (300000, 5000, 0, 0, 1000),  # past the income where Form 8995-A is used
])
def test_the_limit_is_a_fifth_of_taxable_income_less_capital_gain(
    wages: int, ordinary: int, qualified: int, gain: int, deduction: int,
) -> None:
    lines = _run(wages, {BOX5: 5000}, ordinary=ordinary, qualified=qualified, gain=gain)
    assert lines["form1040.line-13a"]["value"] == deduction


def test_business_income_still_stops_the_line_and_says_so() -> None:
    lines = _run(48000, {BOX5: 600, OTHER: "no"}, ordinary=1000)
    says = [reason["sentence"] for reason in lines["form1040.line-14"]["reasons"]]
    assert says[0].startswith("In 2025, did you have income from a business of your own")
    assert "only for dividends in box 5" in says[1]
