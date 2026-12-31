"""The IRA deduction (Schedule 1, line 20), from what went into a traditional IRA.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.helpers.separate_return import nothing_divided
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

MINE, THEIRS = "ira.taxpayer-contributions", "ira.spouse-contributions"
COVERED, SPOUSE_COVERED = "ira.taxpayer-covered-at-work", "ira.spouse-covered-at-work"
OTHER_PAY, APART = "ira.other-pay", "mfs-lived-apart-all-year"
JOINT, SEPARATE = "married_filing_jointly", "married_filing_separately"
SURVIVING = "qualifying_surviving_spouse"
PLAN, SPOUSE_PLAN = "Did a retirement plan at a job cover you", "Did a retirement plan at a job cover your spouse"
HOW_MUCH = "How much did you put into a traditional IRA"
SPOUSE_MUCH, OTHER = "How much did your spouse put into a traditional IRA", "How much other pay did you have in 2025"
Model = dict[str, Any]


def _model(wages: int, answers: dict[str, Any], status: str = "single", *, born: str | None = "1985-06-15",
           spouse_born: str = "1985-06-15", benefits: int = 0, forms: tuple[tuple[str | None, int | None], ...] = ()) -> Model:
    """``forms`` are Forms W-2 that share the wages: whose each is, and what box 12 shows."""
    r = Return()
    for index, (whose, plan_pay) in enumerate(forms):
        keys = {"employer": r.entity(f"job-{index}", "employer", f"Demo job {index}"),
                "w2-slip": r.entity(f"w2-{index}", "w2-slip", f"Demo W-2 {index}")}
        r.member("w2", "w2.box1-wages", keys, wages / len(forms))
        r.member("w2-box2", "w2.box2-withholding", keys, 0)
        if plan_pay is not None:
            r.member("w2-box12", "w2.box12-retirement-plan-pay", keys, plan_pay)
        if whose:
            r.answer("w2.is-spouses", "yes" if whose == "spouse" else "no", keys)
    if not forms:
        _wages(r, wages, 0)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    nothing_divided(r, status)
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
    assert _line(_model(3000, {MINE: 3000}))["value"] == 3000
    # On a joint return the pay of both counts for each.
    assert _line(_model(9000, {MINE: 4000, THEIRS: 5000}, JOINT))["value"] == 9000
    # The questions are about the amounts that can be corrected, and pay that isn't in the wages.
    for contributions, asked in (
        ({MINE: 5000}, {HOW_MUCH, OTHER}), ({THEIRS: 5000}, {SPOUSE_MUCH, OTHER}),
        ({MINE: 2000, THEIRS: 3000}, {HOW_MUCH, SPOUSE_MUCH, OTHER}),
    ):
        says = _asks(_model(3000, contributions, JOINT))
        assert len(says) == len(asked) and all(any(one.startswith(start) for one in says) for start in asked)


@pytest.mark.parametrize("fact", [None, "line1.other-earned-income", "schedule1.taxable-scholarships"])
def test_other_income_counts_as_pay_only_when_the_person_says_so(fact: str | None) -> None:
    said = {MINE: 5000, **({fact: 6000} if fact else {})}
    assert any(one.startswith(OTHER) for one in _asks(_model(1000, said)))
    assert _line(_model(1000, {**said, OTHER_PAY: 4000}))["value"] == 5000
    assert any(one.startswith(HOW_MUCH) for one in _asks(_model(1000, {**said, OTHER_PAY: 3999})))
    assert _line(_model(5000, said))["value"] == 5000


def test_cents_in_other_income_do_not_take_away_from_the_wages() -> None:
    assert _line(_model(3000, {MINE: 3000, "line1.other-earned-income": 500.25}))["value"] == 3000
    assert _line(_model(3000, {MINE: 4000.5, OTHER_PAY: 1000.5}))["value"] == 4001


def test_a_plan_at_work_is_asked_about_only_when_it_can_change_the_deduction() -> None:
    assert _asks(_model(79000, {MINE: 7000})) == [] == _asks(_model(400000, {}))
    # At $84,000 a plan at work still allows $3,500.
    assert _line(_model(84000, {MINE: 3500}))["value"] == 3500
    [asked] = _asks(_model(84000, {MINE: 3501}))
    assert asked.startswith(PLAN)
    joint = {MINE: 7000, COVERED: "no"}
    assert _line(_model(236000, joint, JOINT))["value"] == 7000
    [asked] = _asks(_model(236100, joint, JOINT))
    assert asked.startswith(SPOUSE_PLAN)
    # Living apart all year brings the limits for a single person.
    assert _line(_model(60000, {MINE: 1000, APART: "yes"}, SEPARATE))["value"] == 1000


def test_nothing_is_asked_when_every_answer_gives_the_same_deduction() -> None:
    # A date of birth: $200 fits under either limit, and at $88,999 both limits allow only $200.
    assert _line(_model(84000, {MINE: 200, COVERED: "yes"}, born=None))["value"] == 200
    assert _line(_model(88999, {MINE: 7000, COVERED: "yes"}, born=None))["value"] == 200
    assert _asks(_model(84000, {MINE: 7000, COVERED: "yes"}, born=None)) == ["What is your date of birth?"]
    # On a separate return, a covered spouse someone lived with settles it.
    assert _line(_model(9000, {MINE: 1000, APART: "no", SPOUSE_COVERED: "yes"}, SEPARATE))["value"] == 700
    # Above both ranges, a covered spouse settles it.
    assert _line(_model(300000, {MINE: 7000, SPOUSE_COVERED: "yes"}, JOINT))["value"] == 0


ME, SPOUSE = ("me", 5000), ("spouse", 5000)
FROM_FORM = "because box 12 of a Form W-2 shows pay put into one"


@pytest.mark.parametrize(("status", "wages", "forms", "answers", "deduction"), [
    ("single", 84000, ((None, 5000),), {MINE: 7000}, 3500),
    ("single", 84000, (("me", 0), ME), {MINE: 7000}, 3500),
    (SEPARATE, 9000, (ME,), {MINE: 1000, APART: "no"}, 700),
    (JOINT, 136000, (ME,), {MINE: 7000}, 3500),
    # The spouse's plan has a limit of its own.
    (JOINT, 241000, (SPOUSE,), {MINE: 7000, COVERED: "no"}, 3500),
    (JOINT, 300000, (SPOUSE,), {MINE: 7000}, 0),
    (JOINT, 136000, (ME, SPOUSE), {MINE: 7000, THEIRS: 7000}, 7000),
])
def test_pay_put_into_a_plan_at_work_is_taken_to_mean_it_covers_the_person(
    status: str, wages: int, forms: tuple[tuple[str | None, int | None], ...], answers: dict[str, Any], deduction: int,
) -> None:
    model = _model(wages, answers, status, forms=forms)
    assert _line(model) == {"value": deduction, "says": []}
    assert FROM_FORM in str(model["assumptionTree"])


def test_what_the_person_says_about_the_plan_comes_first() -> None:
    # A 457(b) plan is in box 12 too, and doesn't count.
    model = _model(84000, {MINE: 7000, COVERED: "no"}, forms=(ME,))
    assert _line(model)["value"] == 7000 and FROM_FORM not in str(model["assumptionTree"])


def test_a_plan_is_assumed_only_when_it_can_change_the_deduction() -> None:
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "schedule1", "value": "off"}]}}
    assert FROM_FORM not in str(_model(60000, {MINE: 7000}, forms=(ME,))["assumptionTree"])
    assert not any(one.startswith(PLAN) for one in _asks(_model(60000, {MINE: 7000, **off}, forms=(ME,))))


@pytest.mark.parametrize(("contribution", "covered", "form"), [(MINE, COVERED, SPOUSE), (THEIRS, SPOUSE_COVERED, ME)])
def test_a_plan_of_ones_own_leaves_the_others_out_of_it(contribution: str, covered: str, form: tuple[str, int]) -> None:
    model = _model(300000, {contribution: 7000, covered: "yes"}, JOINT, forms=(form,))
    assert _line(model)["value"] == 0 and FROM_FORM not in str(model["assumptionTree"])


@pytest.mark.parametrize(("status", "wages", "forms"), [
    # A blank box or $0 doesn't rule out a pension, or money only the employer put in.
    ("single", 84000, (("me", None),)), ("single", 84000, (("me", 0),)),
    # On a joint return a form that isn't marked says nothing about whose plan it is.
    (JOINT, 136000, ((None, 5000),)), (JOINT, 136000, (SPOUSE,)),
])
def test_a_form_that_does_not_show_whose_plan_it_is_leaves_the_question(
    status: str, wages: int, forms: tuple[tuple[str | None, int | None], ...],
) -> None:
    [asked] = _asks(_model(wages, {MINE: 7000}, status, forms=forms))
    assert asked.startswith(PLAN)


LEFT_OUT = ["no-form-8815", "no-excluded-adoption-benefits", "no-pension-annuity-line5b"]


@pytest.mark.parametrize("fact", LEFT_OUT)
@pytest.mark.parametrize("benefits", [0, 10000])
def test_income_the_return_leaves_out_stops_only_a_deduction_that_income_limits(fact: str, benefits: int) -> None:
    said = {MINE: 7000, "ss-benefits-scope." + fact: "no"}
    assert _asks(_model(70000, said, benefits=benefits))[0].startswith(PLAN)
    assert _line(_model(70000, {**said, COVERED: "no"}, benefits=benefits))["value"] == 7000
    assert _line(_model(70000, {**said, COVERED: "yes"}, benefits=benefits))["value"] is None


def test_a_spouses_plan_does_not_matter_after_living_apart_all_year() -> None:
    said = {MINE: 1000, APART: "yes", COVERED: "no", SPOUSE_COVERED: "yes", "ss-benefits-scope.no-pension-annuity-line5b": "no"}
    assert _line(_model(60000, said, SEPARATE))["value"] == 1000
    assert _line(_model(60000, {**said, APART: "no"}, SEPARATE))["value"] is None


def test_a_spouses_ira_counts_only_on_a_joint_return() -> None:
    assert _line(_model(60000, {MINE: 1000, THEIRS: 2000}, JOINT))["value"] == 3000
    assert _line(_model(60000, {MINE: 1000, THEIRS: 2000}))["value"] == 1000


@pytest.mark.parametrize(("wages", "deduction", "taxable"), [
    (62000, 7000, 17000), (67000, 4000, 17000), (75000, 0, 17000), (20000, 7000, 0), (30000, 7000, 4000),
])
def test_beside_social_security_benefits(wages: int, deduction: int, taxable: int) -> None:
    """Publication 590-A, Appendix B: benefits are taxed first as if nothing were deducted, then for the return."""
    model = _model(wages, {MINE: 7000, COVERED: "yes"}, born="1960-06-15", benefits=20000)
    assert (_line(model)["value"], _line(model, "form1040.line-6b")["value"]) == (deduction, taxable)


def test_the_retirement_savings_credit_counts_the_same_money() -> None:
    model = _model(30000, {MINE: 1000})
    assert _line(model, "schedule3.line-4") == {"value": 100, "says": []}
    both = _model(30000, {MINE: 1000, "form8880.taxpayer-contributions": 500})
    assert _line(both, "schedule3.line-4")["value"] == 150
    # Each line of Form 8880 is in whole dollars.
    assert _line(_model(35000, {MINE: 1004.5}), "schedule3.line-4")["value"] == 101
    # The money is entered, so nothing says there was none.
    said = str(model["assumptionTree"])
    assert "no money into a traditional IRA" not in said and "no money of your own into a Roth IRA" in said
