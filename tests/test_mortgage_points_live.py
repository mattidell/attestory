"""Points in box 6 of Form 1098 (Schedule A, line 8a). Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

COUNTS, OWN = "f1098.interest-that-qualifies", "f1098.points-that-qualify"
BLANK = "No Form 1098 with box 6 left blank has points there."
HOW_MUCH = "How much of the points in box 6 of this Form 1098 can you deduct"
Model = dict[str, Any]


def _model(*loans: dict[str, Any], answers: dict[str, Any] | None = None, listed: tuple[tuple[str | None, float], ...] = ()) -> Model:
    """A loan gives ``interest`` (box 1), ``points`` (box 6), and answers about it by name."""
    r = Return()
    _wages(r, 90000, 0)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    forms: dict[int, str] = {}
    for index, loan in enumerate(loans):
        form = loan.get("form", index)
        keys = {"payer": r.entity(f"lender-{index}", "mortgage-lender", f"Demo lender {index}"),
                "statement": forms[form] if form in forms else r.entity(f"1098-{form}", "1098-statement", f"Demo 1098 {form}")}
        forms[form] = keys["statement"]
        for fact, value in {"f1098.interest-qualifies": "all", "f1098.box2-outstanding-principal": 200000, **loan}.items():
            if value is None:
                continue
            if fact == "form":
                continue
            if fact == "interest":
                r.member("f1098", "f1098.box1-mortgage-interest", keys, value)
            elif fact == "points":
                r.answer("f1098.box6-points", value, keys)
            else:
                r.answer(fact, value, keys)
    for index, (kind, amount) in enumerate(listed):
        what = {"deduction": r.entity(f"deduction-{index}", "itemized-deduction", f"Demo deduction {index}")}
        r.member("schedule-a.items", "schedule-a.item.amount", what, amount)
        if kind:
            r.answer("schedule-a.item.kind", kind, what)
    for fact, value in (answers or {}).items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: Model = saved["model"]
    return model


def _line(model: Model, line: str = "form1040.line-12e") -> dict[str, Any]:
    [found] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + line]
    return dict(found)


def _says(model: Model) -> list[str]:
    return [reason["sentence"] for reason in _line(model).get("reasons", ())]


@pytest.mark.parametrize(("loans", "deduction"), [
    (({"interest": 17000, "points": 3000},), 20000),
    (({"interest": 17000, "points": 0},), 17000),
    (({"interest": 17000.3, "points": 3000.3},), 20001),
    # They can make itemizing worth more, and don't matter when it isn't.
    (({"interest": 14000, "points": 3000},), 17000),
    (({"interest": 9000, "points": 3000},), 15750),
    # The person says how much counts when only part of the interest does.
    (({"interest": 20000, "points": 7500, COUNTS: 15000, OWN: 7500},), 22500),
    (({"interest": 20000, "points": 4000, COUNTS: 0, OWN: 0}, {"interest": 16000}), 16000),
    (({"interest": 20000, "points": 4000, COUNTS: 15000, OWN: 3500},), 18500),
    (({"interest": 20000, "points": 4000, OWN: 0},), 20000),
    (({"interest": 10000, "points": 2000}, {"interest": 8000, "points": 1000}), 21000),
    # A loan closed in December has points and no interest yet.
    (({"interest": 0, "points": 3000}, {"interest": 16000}), 19000),
    (({"interest": 0, "points": 18000, "f1098.interest-qualifies": "some", OWN: 17000},), 17000),
    (({"interest": 0, "points": 18000, "f1098.interest-qualifies": None},), 18000),
    # An answer about another lender's form says nothing about this one.
    (({"interest": 0, "points": 18000}, {"interest": 20000, COUNTS: 15000, "form": 0}), 33000),
    (({"interest": 16000, "points": 2000}, {"interest": 1000, "points": 0, OWN: 0, "form": 0}), 19000),
    # Limited points can settle the standard deduction before anything else is asked.
    (({"interest": 14000, "points": 4000, "f1098.interest-qualifies": "some", OWN: 0},), 15750),
])
def test_points_on_the_form_are_deducted_with_the_interest(loans: tuple[dict[str, Any], ...], deduction: int) -> None:
    model = _model(*loans)
    assert (_line(model).get("value"), _says(model)) == (deduction, [])


def test_schedule_a_shows_the_points() -> None:
    model = _model({"interest": 20000, "points": 4000, COUNTS: 15000, OWN: 3000})
    [schedule] = [group for group in model["citationGroups"] if group["id"].endswith("attachment.schedule-a")]
    parts = {part["heading"]: part["tieOutText"] for part in schedule["parts"]}
    assert parts["Line 8a: points in box 6 of Form 1098"] == (
        "Recorded: 4000. Limited to points that count of 3000. On this line: 3000. Not counted: 1000.")


def test_a_blank_box_6_is_an_assumption_beside_a_form() -> None:
    # Points could also make itemizing worth more, so the standard deduction rests on it too.
    for interest in (17000, 9000):
        assert BLANK in str(_model({"interest": interest})["assumptionTree"])
    assert BLANK not in str(_model({"interest": 17000, "points": 0})["assumptionTree"])
    assert BLANK not in str(_model(listed=(("gift-of-money", 20000),))["assumptionTree"])


def test_without_the_assumption_box_6_is_asked_for() -> None:
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "f1098-statement", "value": "off"}]}}
    says = _says(_model({"interest": 17000, "f1098.box9-number-of-properties": 1}, answers=off))
    assert any("points in box 6" in one for one in says), says


def test_points_need_box_1_of_the_same_form() -> None:
    for others in ((), ({"interest": 17000},)):
        model = _model({"points": 3000}, *others, listed=(("gift-of-money", 20000),))
        assert _line(model)["disposition"] == "blocked"
        assert any("box 1 of this Form 1098" in one for one in _says(model))
    # The same form under another lender is another form.
    assert _line(_model({"interest": 14000, "points": 2000}, {"points": 4000, "form": 0}))["disposition"] == "blocked"
    # A form that was removed can leave a $0 behind, which matters to nothing.
    assert _line(_model({"points": 0}, {"interest": 17000}))["value"] == 17000


@pytest.mark.parametrize("loan", [
    {"interest": 20000, "points": 4000, OWN: 4001},
    {"interest": 0, "points": 18000, "f1098.interest-qualifies": "some"},
    # The lender leaves out points on a loan over the limit, so no share of them is assumed.
    {"interest": 20000, "points": 7500, COUNTS: 15000},
    {"interest": 17000, OWN: 3000},
    # Nor does it say anything about the points that none of the interest counts, or who paid it.
    {"interest": 20000, "points": 18000, "f1098.interest-qualifies": "none"},
    {"interest": 2000, "points": 18000, "f1098.interest-qualifies": None, "f1098.paid-the-interest": "no"},
])
def test_an_amount_that_cannot_be_worked_out_is_asked_for(loan: dict[str, Any]) -> None:
    assert any(one.startswith(HOW_MUCH) for one in _says(_model(loan)))


DECEMBER = {"interest": 0, "points": 18000, "f1098.interest-qualifies": None}


@pytest.mark.parametrize(("said", "asked"), [
    ({"f1098.interest-qualifies": "none"}, HOW_MUCH), ({"f1098.paid-the-interest": "no"}, HOW_MUCH),
    ({"f1098.what-the-money-paid-for": "unrelated-personal-expense"}, HOW_MUCH),
    ({"f1098.shared-main-home": "no"}, HOW_MUCH),
    ({"f1098.box2-outstanding-principal": None}, "Enter the outstanding mortgage principal in box 2"),
])
def test_with_no_interest_an_answer_against_an_ordinary_loan_asks_for_the_points(said: dict[str, Any], asked: str) -> None:
    # Answers about the interest don't say who paid the points.
    [one] = _says(_model({**DECEMBER, **said}))
    assert one.startswith(asked)


@pytest.mark.parametrize("said", [{}, {"f1098.paid-the-interest": "yes", "f1098.what-the-money-paid-for": "bought-the-home"}])
def test_with_no_interest_an_ordinary_loan_needs_nothing_more(said: dict[str, Any]) -> None:
    model = _model({**DECEMBER, **said})
    assert (_line(model).get("value"), _says(model)) == (18000, [])


def test_loans_over_the_limit_together_ask_for_the_points() -> None:
    big = {"f1098.box2-outstanding-principal": 500000}
    [one] = _says(_model({**DECEMBER, **big}, {"interest": 17000, COUNTS: 15000, **big}))
    assert one.startswith(HOW_MUCH)


def test_an_amount_of_interest_goes_straight_to_the_points() -> None:
    [said] = _says(_model({"interest": 20000, "points": 4000, COUNTS: 15000, "f1098.interest-qualifies": None}))
    assert said.startswith(HOW_MUCH)


def test_points_not_on_a_form_are_still_listed() -> None:
    assert _line(_model({"interest": 17000, "points": 3000}, listed=(("points", 500),)))["value"] == 20500
