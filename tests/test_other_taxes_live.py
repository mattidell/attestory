"""Additional Medicare Tax and net investment income tax, worked out from what is on record.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.helpers.separate_return import nothing_divided
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

BOX5 = "w2.box5-medicare-wages"
BOX6 = "w2.box6-medicare"
Job = int | tuple[int, int | None, int | None]  # box 1, or boxes 1, 5 and 6
DEDUCTIONS = "form8960.deductions"
OTHER = "schedule2-partii-scope.no-line21-additional-taxes"
ASK5 = "Enter the Medicare wages and tips in box 5 of each Form W-2 you (and your spouse, on a joint return) received for 2025. If box 5 is blank, enter $0."
ASK6 = "Enter the Medicare tax withheld in box 6 of each Form W-2 you (and your spouse, on a joint return) received for 2025. If box 6 is blank, enter $0."
LINES = {"11": "schedule2.line-11", "12": "schedule2.line-12", "21": "schedule2.line-21", "25c": "form1040.line-25c"}


def _return(*jobs: Job, status: str = "single", interest: int = 0) -> Return:
    r = Return()
    for index, job in enumerate(jobs):
        wages, box5, box6 = job if isinstance(job, tuple) else (job, None, None)
        keys = {"employer": r.entity(f"employer-{index}", "employer", f"Demo employer {index}"),
                "w2-slip": r.entity(f"w2-{index}", "w2-slip", f"Demo W-2 {index}")}
        r.member("w2", "w2.box1-wages", keys, wages)
        r.member("w2-box2", "w2.box2-withholding", keys, wages // 3)
        for family, fact, value in (("w2-box5", BOX5, box5), ("w2-box6", BOX6, box6)):
            if value is not None:
                r.member(family, fact, keys, value)
    if interest:
        keys = {"payer": r.entity("bank", "interest-payer", "Demo bank"),
                "statement": r.entity("1099", "1099int-statement", "Demo 1099-INT")}
        r.member("f1099int.b1", "f1099int.box1-interest", keys, interest)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    nothing_divided(r, status)
    r.answer("birth-date.taxpayer", "1985-06-15")
    if status == "married_filing_jointly":
        r.answer("birth-date.spouse", "1985-06-15")
    return r


def _run(r: Return, **answers: Any) -> tuple[dict[str, Any], dict[str, list[str]]]:
    for name, fact in (("deductions", DEDUCTIONS),):
        if name in answers:
            r.answer(fact, answers[name])
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    lines = {s["field"]["id"].removeprefix(P): s["resolved"] for s in saved["model"]["sections"]}
    return ({name: lines[line].get("value") for name, line in LINES.items()},
            {name: [reason["sentence"] for reason in lines[line].get("reasons", ())] for name, line in LINES.items()})


@pytest.mark.parametrize(("jobs", "status"), [
    ((200000,), "single"), ((125000, 125000), "married_filing_jointly"), ((125000,), "married_filing_separately"),
    ((), "single"),
])
def test_wages_within_the_limit_ask_nothing(jobs: tuple[int, ...], status: str) -> None:
    values, asks = _run(_return(*jobs, status=status))
    assert values == {"11": 0, "12": 0, "21": 0, "25c": 0}
    assert not any(asks.values())


@pytest.mark.parametrize(("jobs", "status"), [
    ((200001,), "single"), ((120000, 130001), "married_filing_jointly"), ((210000,), "married_filing_jointly"),
    ((125001,), "married_filing_separately"), ((200001,), "head_of_household"),
])
def test_wages_over_the_limit_ask_for_boxes_5_and_6(jobs: tuple[int, ...], status: str) -> None:
    _, asks = _run(_return(*jobs, status=status))
    assert asks["11"] == [ASK5] and set(asks["25c"]) == {ASK5, ASK6}
    _, asks = _run(_return(*((wages, wages, None) for wages in jobs), status=status))
    assert asks["11"] == [] and asks["25c"] == [ASK6]


def test_a_form_w2_without_box_5_waits_when_another_has_it() -> None:
    _, asks = _run(_return((150000, 150000, 2175), 100000))
    assert asks["11"] == [ASK5]


def test_additional_medicare_tax_and_what_was_withheld() -> None:
    # 0.9% of $50,000 over the limit. The employer withheld 1.45% of $250,000 and that same $450.
    values, _ = _run(_return((240000, 250000, 4075)))
    assert values == {"11": 450, "12": 0, "21": 450, "25c": 450}


def test_medicare_wages_within_the_limit_owe_nothing_when_box_1_is_over_it() -> None:
    r = _return((210000, 190000, 2755))
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    [line] = [s["resolved"] for s in saved["model"]["sections"] if s["field"]["id"] == P + LINES["11"]]
    assert (line["value"], line["disposition"]) == (0, "computed_zero")


def test_recorded_boxes_are_only_confirmed_when_forms_are_not_assumed_complete() -> None:
    r = _return((210000, 210000, 3135))
    r.answer("posture.source-completeness", {"default": "on", "overrides": [
        {"scope": P + "w2-box5", "value": "off"}, {"scope": P + "w2-box6", "value": "off"}]})
    _, asks = _run(r)
    assert asks["11"] == ["Have you recorded the Medicare wages and tips in box 5 of every Form W-2 you (and your spouse, on a joint return) received for 2025?"]
    assert ASK5 not in asks["25c"] and ASK6 not in asks["25c"]


def test_two_jobs_owe_what_neither_employer_withheld() -> None:
    values, _ = _run(_return((150000, 150000, 2175), (100000, 100000, 1450)))
    assert values == {"11": 450, "12": 0, "21": 450, "25c": 0}


def test_a_couple_gets_back_what_one_employer_withheld() -> None:
    values, _ = _run(_return((210000, 210000, 3135), status="married_filing_jointly"))
    assert values == {"11": 0, "12": 0, "21": 0, "25c": 90}


def test_box_5_counts_when_box_1_is_within_the_limit() -> None:
    values, _ = _run(_return((190000, 210000, 3135)))
    assert values["11"] == values["25c"] == 90


def test_more_tax_in_box_6_than_the_wages_explain_asks_for_box_5() -> None:
    _, asks = _run(_return((190000, None, 3135)))
    assert asks["11"] == [ASK5]
    values, _ = _run(_return((100000, None, 1450)))
    assert values["11"] == values["25c"] == 0


@pytest.mark.parametrize(("wages", "interest", "tax"), [
    (195000, 5000, 0),        # income exactly at the limit
    (195000, 15000, 380),     # $10,000 over the limit, less than the interest
    (150000, 60000, 380),
    (199000, 1000, 0),
])
def test_net_investment_income_tax_on_the_smaller_amount(wages: int, interest: int, tax: int) -> None:
    assert _run(_return(wages, interest=interest))[0]["12"] == tax


def test_investment_deductions_lower_the_tax_only_when_entered() -> None:
    def tax(itemized: int = 30000, **answers: Any) -> Any:
        r = _return(200000, interest=10000)
        what = {"deduction": r.entity("deduction", "itemized-deduction", "Demo deduction")}
        r.member("schedule-a.items", "schedule-a.item.amount", what, itemized)
        r.answer("schedule-a.item.kind", "investment-interest", what)
        return _run(r, **answers)[0]["12"]

    assert tax() == 380
    assert tax(deductions=4000) == 228
    assert tax(deductions=20000) == 0
    # With the standard deduction there is nothing to deduct here either.
    assert tax(itemized=4000, deductions=4000) == 380


def test_another_tax_still_stops_the_total_and_says_so() -> None:
    r = _return(50000)
    r.answer(OTHER, "no")
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    [line] = [s["resolved"] for s in saved["model"]["sections"] if s["field"]["id"] == P + "form1040.line-24"]
    assert line["reasons"][0]["sentence"].startswith("Do you owe any of the other taxes on Schedule 2, Part II")


def test_the_taxes_reach_the_total() -> None:
    totals = []
    for box5 in (200000, 250000):
        r = _return((200000, box5, 2900 if box5 == 200000 else 4075))
        saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
        [line] = [s["resolved"] for s in saved["model"]["sections"] if s["field"]["id"] == P + "form1040.line-24"]
        totals.append(line["value"])
    assert totals[1] - totals[0] == 450


@pytest.mark.parametrize(("jobs", "withheld"), [
    # One employer took over the other, so the second withheld 0.9% of pay above $200,000 from both.
    (((150000, 150000, 2175), (80000, 80000, 1430)), 270),
    # $387 and $50 of wages: each box 6 was rounded up, and nothing more was withheld.
    (((387, 387, 6), (50, 50, 1)), 0),
])
def test_tax_withheld_is_told_from_rounding(jobs: tuple[Job, ...], withheld: int) -> None:
    values, _ = _run(_return(*jobs, status="married_filing_jointly"))
    assert values["25c"] == withheld and values["11"] == 0
