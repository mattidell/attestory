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
HEAD, SURVIVING = "head_of_household", "qualifying_surviving_spouse"


def _run(
    wages: int, status: str = "single", answers: dict[str, str] | None = None, **amounts: int,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    r = Return()
    _wages(r, wages, wages // 3)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    r.answer("birth-date.taxpayer", "1985-06-15")
    if status == JOINT:
        r.answer("birth-date.spouse", "1985-06-15")
    if status in (HEAD, SURVIVING):
        r.answer("hoh.tests-met" if status == HEAD else "qss.tests-met", "yes")
    for fact, value in (answers or {}).items():
        r.answer(fact, value)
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
    (JOINT, 78000, OVERTIME, 26000, 25000),
    ("single", 152500, OVERTIME, 3000, 2800),
    (SEPARATE, 60000, OVERTIME, 3000, 0),
    (HEAD, 60000, OVERTIME, 14000, 12500),
    (SURVIVING, 60000, OVERTIME, 14000, 12500),
    (HEAD, 151000, TIPS, 8000, 7900),
    (SURVIVING, 151000, TIPS, 8000, 7900),
    (HEAD, 100001, CAR, 2000, 1800),
    (SURVIVING, 100001, CAR, 2000, 1800),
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
    lines, _ = _run(wages, status, None, **{name: amount})
    assert lines[LINE[fact]]["value"] == deduction
    assert lines["form1040.line-13b"]["value"] == lines["schedule1a.line-38"]["value"] == deduction


@pytest.mark.parametrize(("status", "numbers", "deduction"), [
    ("single", {"taxpayer": "no"}, 0),
    (JOINT, {"taxpayer": "no"}, 5000),      # the spouse's, as the question asks
    (JOINT, {"taxpayer": "no", "spouse": "no"}, 0),
])
def test_tips_and_overtime_need_a_social_security_number(
    status: str, numbers: dict[str, str], deduction: int,
) -> None:
    answers = {f"senior-deduction.{who}-valid-ssn": answer for who, answer in numbers.items()}
    lines, _ = _run(60000, status, answers, tips=5000, overtime=5000, car=900)
    assert [lines[LINE[fact]]["value"] for fact in (TIPS, OVERTIME, CAR)] == [deduction, deduction, 900]


def test_one_amount_never_waits_for_another_and_separate_returns_ask_nothing() -> None:
    """With assumptions off, tips are settled before overtime is answered."""
    def run(status: str, answers: dict[str, Any]) -> dict[str, Any]:
        r = Return()
        _wages(r, 60000, 9000)
        r.answer("rounding.convention", "half_up", prefix="")
        r.answer("filing-status", status)
        r.answer("birth-date.taxpayer", "1985-06-15")
        r.postures(ordinary={"additional-deductions": "off", "about-you": "off"})
        for fact, value in answers.items():
            r.answer(fact, value)
        saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
        found: dict[str, Any] = next(
            s["resolved"] for s in saved["model"]["sections"] if s["field"]["id"] == P + LINE[TIPS]
        )
        return found

    assert run("single", {TIPS: 5000, "senior-deduction.taxpayer-valid-ssn": "yes"})["value"] == 5000
    asked = run("single", {TIPS: 5000})
    assert [reason["sentence"][:36] for reason in asked["reasons"]] == ["Do you have a Social Security number"]
    assert run(SEPARATE, {TIPS: 5000})["value"] == 0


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


@pytest.mark.parametrize(("wages", "fact", "most"), [(12000, TIPS, 12000), (30000, OVERTIME, 10000)])
def test_an_amount_that_the_pay_can_not_hold_is_asked_about_again(wages: int, fact: str, most: int) -> None:
    """Tips are part of pay. The part of time-and-a-half that counts is a third of it."""
    def enter(amount: int) -> dict[str, Any]:
        lines = _run(wages, tips=amount)[0] if fact == TIPS else _run(wages, overtime=amount)[0]
        return lines[LINE[fact]]

    assert enter(most)["value"] == most
    line = enter(most + 1)
    [reason] = line["reasons"]
    assert line["disposition"] == "blocked" and "of your 2025" in reason["sentence"] and "can't come to more than" in reason["sentence"]


def test_pay_put_into_a_retirement_plan_counts_as_pay() -> None:
    def tips(plan: int) -> Any:
        r = Return()
        keys = {"employer": r.entity("employer", "employer", "Demo employer"), "w2-slip": r.entity("w2", "w2-slip", "Demo W-2")}
        for family, fact, amount in (("w2", "box1-wages", 10000), ("w2-box2", "box2-withholding", 0),
                                     ("w2-box12", "box12-retirement-plan-pay", plan)):
            r.member(family, f"w2.{fact}", keys, amount)
        r.answer("rounding.convention", "half_up", prefix="")
        r.answer("filing-status", "single")
        r.answer("birth-date.taxpayer", "1985-06-15")
        r.answer(TIPS, 12000)
        saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
        return {s["field"]["id"].removeprefix(P): s["resolved"] for s in saved["model"]["sections"]}[LINE[TIPS]].get("value")

    assert (tips(1000), tips(2000)) == (None, 12000)


@pytest.mark.parametrize(("status", "wages"), [(SEPARATE, 3000), ("single", 400000)])
def test_an_amount_that_gives_no_deduction_is_not_questioned(status: str, wages: int) -> None:
    assert _run(wages, status, tips=wages + 1)[0][LINE[TIPS]]["value"] == 0
