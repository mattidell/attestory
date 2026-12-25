"""Tips, overtime and car loan interest, from the amount entered to Form 1040 line 13b.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

TIPS, OVERTIME, CAR = "schedule1a.qualified-tips", "schedule1a.qualified-overtime", "schedule1a.vehicle-loan-interest"
LINE = {TIPS: "schedule1a.line-13", OVERTIME: "schedule1a.line-21", CAR: "schedule1a.line-30"}
JOINT, SEPARATE = "married_filing_jointly", "married_filing_separately"


def _run(wages: int, status: str = "single", **amounts: int) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    r = Return()
    _wages(r, wages, wages // 3)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    r.answer("birth-date.taxpayer", "1985-06-15")
    if status == JOINT:
        r.answer("birth-date.spouse", "1985-06-15")
    for name, amount in amounts.items():
        r.answer({"tips": TIPS, "overtime": OVERTIME, "car": CAR}[name], amount)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    return {s["field"]["id"].removeprefix(P): s["resolved"] for s in saved["model"]["sections"]}, saved["model"]


@pytest.mark.parametrize(("status", "wages", "fact", "amount", "deduction"), [
    ("single", 60000, TIPS, 8000, 8000),
    ("single", 60000, TIPS, 30000, 25000),
    (JOINT, 60000, TIPS, 30000, 25000),
    ("single", 150999, TIPS, 8000, 8000),       # less than a full $1,000 over
    ("single", 151000, TIPS, 8000, 7900),
    (JOINT, 301000, TIPS, 8000, 7900),
    ("single", 400000, TIPS, 8000, 0),
    (SEPARATE, 60000, TIPS, 8000, 0),
    ("single", 60000, OVERTIME, 14000, 12500),
    (JOINT, 60000, OVERTIME, 14000, 14000),
    (JOINT, 60000, OVERTIME, 26000, 25000),
    ("single", 152500, OVERTIME, 3000, 2800),
    (SEPARATE, 60000, OVERTIME, 3000, 0),
    ("single", 60000, CAR, 12000, 10000),
    ("single", 100000, CAR, 2000, 2000),
    ("single", 100001, CAR, 2000, 1800),        # part of $1,000 counts as all of it
    (JOINT, 200001, CAR, 2000, 1800),
    (SEPARATE, 60000, CAR, 2000, 2000),
])
def test_the_limit_and_the_reduction_for_income(
    status: str, wages: int, fact: str, amount: int, deduction: int,
) -> None:
    name = {TIPS: "tips", OVERTIME: "overtime", CAR: "car"}[fact]
    lines, _ = _run(wages, status, **{name: amount})
    assert lines[LINE[fact]]["value"] == deduction
    assert lines["form1040.line-13b"]["value"] == lines["schedule1a.line-38"]["value"] == deduction


def test_they_add_up_and_lower_taxable_income() -> None:
    before, _ = _run(60000)
    after, _ = _run(60000, tips=4000, overtime=2000, car=900)
    assert after["form1040.line-13b"]["value"] == 6900
    assert before["form1040.line-15"]["value"] - after["form1040.line-15"]["value"] == 6900


def test_an_entered_amount_is_no_longer_assumed_to_be_zero() -> None:
    _, model = _run(60000, tips=4000)
    assumed = {item["source"].removeprefix(P) for node in model["assumptionTree"]["nodes"].values()
               for item in node["assumed"]}
    assert TIPS not in assumed and {OVERTIME, CAR} <= assumed
