"""Credits on Schedule 3, Part I, from the amount entered to the tax they reduce.

Synthetic ``demo.*`` returns only. The demo wages of $30,000 carry $1,475 of tax.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

OTHER = "schedule3-scope.no-other-part1-credits"
LINE_17 = "direct-ftc-scope.no-line17-schedule2-additional"


def _run(wages: int, credits: dict[str, int], *, child: bool = False, no: str | None = None) -> dict[str, Any]:
    r = Return()
    _wages(r, wages, wages // 5)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    if child:
        keys = {"child": r.entity("child", "eic-child", "Demo child")}
        r.member("eic.child-roster", "eic.child.relationship", keys, "yes")
        r.answer("birth-date.child", "2015-06-15", keys)
    if no:
        r.answer(no, "no")
    for line, amount in credits.items():
        if line == "2":  # At $30,000 the credit is 27% of what was paid for care.
            r.answer("form2441.expenses", round(amount / 0.27))
            r.answer("form2441.others-unable-to-care", 0 if child else 1)
        elif line == "3":  # A fifth of what was paid for a student past the first four years.
            student = {"student": r.entity("student", "college-student", "Demo student")}
            r.member("form8863.student-roster", "form8863.student.tuition", student, amount * 5)
            r.answer("form8863.student.scholarships", 0, student)
            r.answer("form8863.student.in-first-four-years", "no", student)
        elif line == "4":  # And a tenth of what went into a retirement plan.
            r.answer("form8880.taxpayer-contributions", amount * 10)
            if "3" in credits:  # The listed student is this person, who was not a full-time one.
                r.answer("form8880.taxpayer-not-student", "yes")
        elif line == "5b":  # And 30% of what insulation cost.
            purchase = {"purchase": r.entity("purchase", "home-improvement", "Demo insulation")}
            r.member("form5695.purchases", "form5695.item.cost", purchase, round(amount / 0.3))
            r.answer("form5695.item.kind", "insulation", purchase)
            r.answer("form5695.item.meets-standard", "yes", purchase)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    return {s["field"]["id"].removeprefix(P): s["resolved"] for s in saved["model"]["sections"]}


def _values(lines: dict[str, Any]) -> list[Any]:
    return [lines[f"schedule3.line-{line}"].get("value") for line in ("2", "3", "4", "5b", "8")]


def test_no_credits_is_assumed() -> None:
    assert _values(_run(30000, {})) == [0, 0, 0, 0, 0]


def test_the_credits_add_up_and_reduce_the_tax() -> None:
    before = _run(30000, {})["form1040.line-24"]["value"]
    lines = _run(30000, {"2": 600, "3": 100, "4": 50, "5b": 25})
    assert _values(lines) == [600, 100, 50, 25, 775]
    assert before - lines["form1040.line-24"]["value"] == 775


def test_each_credit_stops_at_the_tax_left_after_the_lines_above() -> None:
    tax = _run(30000, {})["form1040.line-24"]["value"]
    lines = _run(30000, {"2": 600, "3": 2000, "4": 200, "5b": 1200})
    assert _values(lines) == [600, tax - 600, 0, 0, tax]
    assert lines["form1040.line-24"]["value"] == 0


def test_with_no_tax_there_is_nothing_to_reduce() -> None:
    assert _values(_run(10000, {"2": 600})) == [0, 0, 0, 0, 0]


def test_they_come_before_the_child_tax_credit() -> None:
    plain, credit = (_run(30000, amounts, child=True) for amounts in ({}, {"2": 600}))
    assert plain["form1040.line-19"]["value"] - credit["form1040.line-19"]["value"] == 600
    # What the child tax credit can no longer reduce comes back as the refundable part.
    assert credit["form1040.line-28"]["value"] - plain["form1040.line-28"]["value"] == 600


def test_a_credit_waits_when_line_17_tax_is_not_worked_out() -> None:
    """The limit starts from line 18, which includes line 17."""
    lines = _run(30000, {"2": 2000}, no=LINE_17)
    assert lines["schedule3.line-2"]["disposition"] == "blocked"
    assert "premium tax credit" in lines["schedule3.line-2"]["reasons"][0]["sentence"]
    assert _run(30000, {}, no=LINE_17)["schedule3.line-2"]["value"] == 0


def test_another_credit_stops_the_total_and_says_why() -> None:
    line = _run(30000, {"2": 600}, no=OTHER)["schedule3.line-8"]
    says = [reason["sentence"] for reason in line["reasons"]]
    assert says[0].startswith("Do you claim any other credit on Schedule 3")
    assert "works out only" in says[1]
