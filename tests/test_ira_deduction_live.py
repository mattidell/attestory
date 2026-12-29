"""The IRA deduction (Schedule 1, line 20), from what went into a traditional IRA.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

MINE, THEIRS = "ira.taxpayer-contributions", "ira.spouse-contributions"
COVERED, SPOUSE_COVERED = "ira.taxpayer-covered-at-work", "ira.spouse-covered-at-work"
BY_HAND, APART = "ira.deduction-with-benefits", "mfs-lived-apart-all-year"
JOINT, SEPARATE = "married_filing_jointly", "married_filing_separately"
SURVIVING = "qualifying_surviving_spouse"
PLAN, SPOUSE_PLAN = "Did a job in 2025 cover you", "Did a job in 2025 cover your spouse"
HOW_MUCH = "How much did you put into a traditional IRA"
Model = dict[str, Any]


def _model(wages: int, answers: dict[str, Any], status: str = "single", *, born: str | None = "1985-06-15",
           spouse_born: str = "1985-06-15", benefits: int = 0) -> Model:
    r = Return()
    _wages(r, wages, 0)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    if born:
        r.answer("birth-date.taxpayer", born)
    if status == JOINT:
        r.answer("birth-date.spouse", spouse_born)
    if status == SURVIVING:
        r.answer("qss.tests-met", "yes")
    if benefits:
        keys = {"statement": r.entity("ssa", "ssa1099-statement", "Demo SSA-1099")}
        for fact, value in (("box3-benefits-paid", benefits), ("box4-repayment", 0), ("box6-withholding", 0),
                            ("recipient", "taxpayer"), ("statement-kind", "ssa-1099"), ("lump-sum-election", False)):
            r.answer(f"ssa1099.{fact}", value, keys)
        r.member("ssa1099.benefits", "ssa1099.box5-net-benefits", keys, benefits)
    for fact, value in answers.items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: Model = saved["model"]
    return model


def _line(model: Model, line: str = "schedule1.line-20") -> dict[str, Any]:
    [found] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + line]
    return {"value": found.get("value"), "says": [reason["sentence"] for reason in found.get("reasons", ())]}


def _asks(model: Model) -> list[str]:
    says: list[str] = _line(model)["says"]
    return says


@pytest.mark.parametrize(("status", "wages", "answers", "deduction"), [
    ("single", 79000, {MINE: 7000}, 7000),                              # a plan at work doesn't matter yet
    ("single", 84000, {MINE: 7000, COVERED: "no"}, 7000),
    ("single", 84000, {MINE: 7000, COVERED: "yes"}, 3500),
    ("single", 84001, {MINE: 7000, COVERED: "yes"}, 3500),              # rounded up to $10
    ("single", 84000, {MINE: 2000, COVERED: "yes"}, 2000),              # the limit falls, not what was put in
    ("single", 88999, {MINE: 7000, COVERED: "yes"}, 200),               # never less than $200 inside the range
    ("single", 89000, {MINE: 7000, COVERED: "yes"}, 0),
    (SURVIVING, 136000, {MINE: 7000, COVERED: "yes"}, 3500),
    (JOINT, 136000, {MINE: 7000, THEIRS: 7000, COVERED: "yes", SPOUSE_COVERED: "no"}, 10500),
    (JOINT, 241000, {MINE: 7000, THEIRS: 7000, COVERED: "yes", SPOUSE_COVERED: "no"}, 3500),
    (JOINT, 300000, {MINE: 7000, THEIRS: 7000, COVERED: "no", SPOUSE_COVERED: "no"}, 14000),
    (SEPARATE, 8000, {MINE: 1000, COVERED: "yes", APART: "no"}, 1000),
    (SEPARATE, 9000, {MINE: 1000, COVERED: "yes", APART: "no"}, 700),
    (SEPARATE, 9000, {MINE: 1000, COVERED: "no", APART: "no", SPOUSE_COVERED: "yes"}, 700),
    (SEPARATE, 60000, {MINE: 1000, COVERED: "yes", APART: "yes"}, 1000),
])
def test_the_worksheet(status: str, wages: int, answers: dict[str, Any], deduction: int) -> None:
    model = _model(wages, answers, status)
    assert _line(model) == {"value": deduction, "says": []}
    assert _line(model, "form1040.line-11a")["value"] == wages - deduction


def test_age_50_raises_the_limit() -> None:
    assert _line(_model(60000, {MINE: 8000}, born="1976-01-01"))["value"] == 8000
    assert _asks(_model(60000, {MINE: 8000}, born="1976-01-02"))[0].startswith(HOW_MUCH)
    assert _line(_model(84000, {MINE: 8000, COVERED: "yes"}, born="1976-01-01"))["value"] == 4000
    assert _asks(_model(60000, {MINE: 7500}, born=None)) == ["What is your date of birth?"]


def test_more_than_the_most_allowed_or_than_the_pay_is_asked_about_again() -> None:
    assert _asks(_model(60000, {MINE: 7001}))[0].startswith(HOW_MUCH)
    assert _asks(_model(3000, {MINE: 3001}))[0].startswith(HOW_MUCH)
    assert _line(_model(3000, {MINE: 3000}))["value"] == 3000
    # On a joint return the pay of both counts for each.
    assert _line(_model(9000, {MINE: 4000, THEIRS: 5000}, JOINT))["value"] == 9000
    assert _asks(_model(9000, {MINE: 4000, THEIRS: 5001}, JOINT))[0].startswith(HOW_MUCH)


def test_a_plan_at_work_is_asked_about_only_when_income_makes_it_matter() -> None:
    assert _asks(_model(79000, {MINE: 1000})) == [] == _asks(_model(400000, {}))
    [asked] = _asks(_model(79001, {MINE: 1000}))
    assert asked.startswith(PLAN)
    joint = {MINE: 1000, COVERED: "no"}
    assert _line(_model(236000, joint, JOINT))["value"] == 1000
    [asked] = _asks(_model(236001, joint, JOINT))
    assert asked.startswith(SPOUSE_PLAN)


def test_a_spouses_ira_counts_only_on_a_joint_return() -> None:
    assert _line(_model(60000, {MINE: 1000, THEIRS: 2000}, JOINT))["value"] == 3000
    assert _line(_model(60000, {MINE: 1000, THEIRS: 2000}))["value"] == 1000


def test_beside_social_security_benefits() -> None:
    """The deduction and the taxable benefits depend on each other only inside the range with a plan at work."""
    def line(wages: int, **answers: Any) -> dict[str, Any]:
        said = {MINE: 7000, COVERED: "yes", **{BY_HAND: value for value in answers.values()}}
        return _line(_model(wages, said, born="1960-06-15", benefits=20000))

    assert line(62000)["value"] == 7000     # even with 85% of the benefits taxed, income is $79,000
    assert line(89000)["value"] == 0
    [asked] = line(75000)["says"]
    assert asked.startswith("How much is your IRA deduction for 2025?") and "Publication 590-A" in asked
    assert line(75000, by_hand=3000)["value"] == 3000
    assert _line(_model(75000, {MINE: 7000, COVERED: "no"}, born="1960-06-15", benefits=20000))["value"] == 7000


def test_the_retirement_savings_credit_counts_the_same_money() -> None:
    model = _model(30000, {MINE: 1000})
    assert _line(model, "schedule3.line-4") == {"value": 100, "says": []}
    both = _model(30000, {MINE: 1000, "form8880.taxpayer-contributions": 500})
    assert _line(both, "schedule3.line-4")["value"] == 150
