"""A Form 1099-R with code 3: wages before the plan's minimum retirement age, and a pension after.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

BEFORE = "f1099r.disability-before-retirement-age"
BOTH = {"filing-status": "married_filing_jointly", "birth-date.spouse": "1985-06-15", "form2441.expenses": 3000,
        "form2441.other-earnings": 30000}
Lines = dict[str, tuple[Any, list[str]]]


def _lines(*forms: dict[str, Any], answers: dict[str, Any] | None = None, child: bool = False, wages: int = 0,
           born: str = "1985-06-15") -> Lines:
    """``forms``: box 1, and the code in box 7, the taxable amount and other facts of each Form 1099-R."""
    r = Return()
    if wages:
        keys = {"employer": r.entity("employer", "employer", "Demo employer"), "w2-slip": r.entity("w2", "w2-slip", "Demo W-2")}
        r.member("w2", "w2.box1-wages", keys, wages)
        r.member("w2-box2", "w2.box2-withholding", keys, 0)
    for index, form in enumerate(forms):
        keys = {"payer": r.entity(f"plan-{index}", "ira-payer", f"Demo plan {index}"),
                "statement": r.entity(f"1099r-{index}", "1099r-statement", f"Demo 1099-R {index}")}
        facts = {"f1099r.distribution-code": "3", "f1099r.pension-taxable-amount": form["box1"], **form}
        r.member("f1099r.pension", "f1099r.pension-box1", keys, facts.pop("box1"))
        for fact, value in facts.items():
            r.answer(fact, value, keys)
    if child:
        who = {"child": r.entity("child", "eic-child", "Demo child")}
        r.member("eic.child-roster", "eic.child.relationship", who, "yes")
        r.answer("birth-date.child", "2015-06-15", who)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("birth-date.taxpayer", born)
    for fact, value in {"filing-status": "single", **(answers or {})}.items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    return {s["field"]["id"].removeprefix(P): (s["resolved"].get("value"), [x["sentence"] for x in s["resolved"].get("reasons", ())])
            for s in saved["model"]["sections"]}


def _split(lines: Lines) -> tuple[Any, ...]:
    return tuple(lines[f"form1040.line-{line}"][0] for line in ("1h", "5a", "5b", "9"))


@pytest.mark.parametrize(("form", "expected"), [
    ({"box1": 24000, BEFORE: 24000}, (24000, None, 0, 24000)),                # not there yet: all of it is wages
    ({"box1": 24000, BEFORE: 0}, (0, None, 24000, 24000)),                    # past it: all of it is a pension
    ({"box1": 24000, BEFORE: 10000}, (10000, None, 14000, 24000)),            # reached during the year
    ({"box1": 24000, "f1099r.pension-taxable-amount": 20000, BEFORE: 20000}, (20000, None, 0, 20000)),
    ({"box1": 24000, "f1099r.pension-taxable-amount": 20000, BEFORE: 0}, (0, 24000, 20000, 20000)),
    ({"box1": 24000, "f1099r.pension-taxable-amount": 20000, BEFORE: 5000}, (5000, 19000, 15000, 20000)),
    ({"box1": 24000, "f1099r.pension-taxable-amount": 0}, (0, 24000, 0, 0)),  # nothing taxed, so nothing to ask
])
def test_a_disability_pension_is_wages_until_the_minimum_retirement_age(form: dict[str, Any], expected: tuple[Any, ...]) -> None:
    assert _split(_lines(form)) == expected


def test_it_adds_to_other_earned_income_and_other_pensions() -> None:
    other = {"box1": 6000, "f1099r.distribution-code": "7"}
    assert _split(_lines({"box1": 9000, BEFORE: 9000}, other, answers={"line1.other-earned-income": 500})) == (9500, None, 6000, 15500)


@pytest.mark.parametrize("form", [
    {"box1": 24000},                                                          # not answered
    {"box1": 24000, BEFORE: 25000},                                           # more than is taxed
    {"box1": 24000, "f1099r.distribution-code": "7", BEFORE: 5000},           # code 7 isn't disability
])
def test_an_amount_that_is_missing_or_cannot_be_right_is_asked_for(form: dict[str, Any]) -> None:
    lines = _lines(form)
    for line in ("1h", "5b", "9"):
        value, says = lines[f"form1040.line-{line}"]
        assert value is None and any(s.startswith("If box 7 of this Form 1099-R shows code 3, disability") for s in says), line


def test_only_the_part_that_is_wages_earns_credits() -> None:
    """It is earned income for the earned income credit (Publication 596) and the child tax credit."""
    wages, pension = _lines({"box1": 15000, BEFORE: 15000}, child=True), _lines({"box1": 15000, BEFORE: 0}, child=True)
    assert wages["form1040.line-27a"][0] > 4000 and wages["form1040.line-28"][0] > 0
    assert pension["form1040.line-27a"][0] == pension["form1040.line-28"][0] == 0


def test_it_is_not_pay_for_an_ira() -> None:
    """Publication 590-A: a pension is not compensation."""
    put_in = {"ira.taxpayer-contributions": 3000, "ira.taxpayer-covered-at-work": "no"}
    value, says = _lines({"box1": 15000, BEFORE: 15000}, answers=put_in)["schedule1.line-20"]
    assert value is None and says
    assert _lines({"box1": 15000, BEFORE: 15000}, answers=put_in, wages=3000)["schedule1.line-20"][0] == 3000


def test_what_is_rolled_over_is_neither() -> None:
    said = {"ira.withdrawal-not-all-taxed": "yes", "retirement.left-out-for-another-reason": "no"}
    lines = _lines({"box1": 24000, "f1099r.rolled-over": 4000, BEFORE: 20000}, answers=said)
    assert (lines["form1040.line-1h"][0], lines["form1040.line-5b"][0]) == (20000, 0)
    assert _lines({"box1": 24000, "f1099r.rolled-over": 4000, BEFORE: 21000}, answers=said)["form1040.line-5b"][0] is None


def test_another_reason_money_is_left_out_holds_the_wages_too() -> None:
    """A retired public safety officer's premiums come off line 1h as well (Publication 575)."""
    said = {"ira.withdrawal-not-all-taxed": "yes", "retirement.left-out-for-another-reason": "yes"}
    for before in (24000, 20000):
        lines = _lines({"box1": 24000, "f1099r.rolled-over": 0, BEFORE: before}, answers=said)
        assert lines["form1040.line-1h"][0] is None and lines["form1040.line-9"][0] is None and lines["form1040.line-1h"][1]


def test_a_pension_that_waits_does_not_hold_up_wages_from_another() -> None:
    lines = _lines({"box1": 15000, BEFORE: 15000}, {"box1": 6000, "f1099r.distribution-code": "other"})
    assert lines["form1040.line-1h"][0] == 15000 and lines["form1040.line-5b"][0] is None


@pytest.mark.parametrize("entered", (1, 3))
def test_a_form_with_no_box_1_holds_the_wages(entered: int) -> None:
    r = Return()
    keys = {"payer": r.entity("plan", "ira-payer", "Demo plan"), "statement": r.entity("1099r", "1099r-statement", "Demo 1099-R")}
    facts = (("distribution-code", "3"), ("pension-taxable-amount", 15000), ("disability-before-retirement-age", 15000))
    for fact, value in facts[:entered]:
        r.answer("f1099r." + fact, value, keys)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    [line] = [s["resolved"] for s in saved["model"]["sections"] if s["field"]["id"] == P + "form1040.line-1h"]
    assert line.get("value") is None and any("but not box 1" in reason["sentence"] for reason in line["reasons"])


def test_a_couples_dependent_care_asks_whose_earnings_it_is() -> None:
    joint = {"filing-status": "married_filing_jointly", "birth-date.spouse": "1985-06-15", "form2441.expenses": 3000}
    form = {"box1": 15000, BEFORE: 15000}
    value, says = _lines(form, answers=joint, child=True, wages=60000)["schedule3.line-2"]
    assert value is None and len(says) == 1 and says[0].startswith("What were your earnings in 2025 that are not on a Form W-2")
    assert _lines(form, answers={**joint, "form2441.other-earnings": 15000}, child=True, wages=60000)["schedule3.line-2"][0] == 600


def test_a_couples_dependent_care_asks_for_both_when_the_lower_earner_isnt_lower() -> None:
    form = {"box1": 30000, BEFORE: 30000}
    value, says = _lines(form, form, answers=BOTH, child=True, wages=1000)["schedule3.line-2"]
    assert value is None and len(says) == 1 and "of the spouse who earned more on Forms W-2" in says[0]


@pytest.mark.parametrize("more, credit", ((30000, 600), (0, 200)))
def test_a_couple_can_each_have_a_disability_pension(more: int, credit: int) -> None:
    form = {"box1": 30000, BEFORE: 30000}
    answers = {**BOTH, "form2441.higher-earner-other-earnings": more}
    assert _lines(form, form, answers=answers, child=True, wages=1000)["schedule3.line-2"][0] == credit
