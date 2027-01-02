"""Dependent care (Form 2441): the benefits that are taxed, and the credit.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

F = "form2441."
PAID, OTHERS, UNUSED, CARRIED, EARNED, OTHER_SPOUSE = (
    F + name for name in ("expenses", "others-unable-to-care", "benefits-not-used", "benefits-carried-in", "other-earnings",
                          "higher-earner-other-earnings"))
Model = dict[str, Any]
Form = tuple[int, int | None, str | None]  # box 1, box 10, and whether it is the spouse's
OFF = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "return-level-lines", "value": "off"}]},
       "line1.household-wages": 0, "line1.other-earned-income": 0, "ss-benefits-scope.no-unsupported-line1-entries": "yes"}


def _model(forms: tuple[Form, ...], answers: dict[str, Any], *, born: tuple[str, ...] = ("2018-06-15",),
           status: str = "single", interest: int = 0) -> Model:
    r = Return()
    for index, (wages, box10, spouses) in enumerate(forms):
        keys = {"employer": r.entity(f"employer-{index}", "employer", f"Demo employer {index}"),
                "w2-slip": r.entity(f"w2-{index}", "w2-slip", f"Demo W-2 {index}")}
        r.member("w2", "w2.box1-wages", keys, wages)
        r.member("w2-box2", "w2.box2-withholding", keys, wages // 5)
        if box10 is not None:
            r.member("w2-box10", "w2.box10-dependent-care-benefits", keys, box10)
        if spouses is not None:
            r.answer("w2.is-spouses", spouses, keys)
    for index, date in enumerate(born):
        child = {"child": r.entity(f"child-{index}", "eic-child", f"Demo child {index}")}
        r.member("eic.child-roster", "eic.child.relationship", child, "yes")
        if date:
            r.answer("birth-date.child", date, child)
    if interest:
        r.member("f1099int.b1", "f1099int.box1-interest", {
            "payer": r.entity("bank", "interest-payer", "Demo bank"),
            "statement": r.entity("1099int", "1099int-statement", "Demo 1099-INT")}, interest)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    r.answer("birth-date.taxpayer", "1985-06-15")
    if status == "married_filing_jointly":
        r.answer("birth-date.spouse", "1985-06-15")
    for fact, value in answers.items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: Model = saved["model"]
    return model


def _line(model: Model, line: str) -> dict[str, Any]:
    [found] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + line]
    return {"value": found.get("value"), "says": [reason["sentence"] for reason in found.get("reasons", ())]}


def _both(model: Model) -> tuple[Any, Any]:
    """Form 1040 line 1e and Schedule 3 line 2."""
    return _line(model, "form1040.line-1e")["value"], _line(model, "schedule3.line-2")["value"]


def _assumed(model: Model) -> set[str]:
    return {item["source"].removeprefix(P).partition("|")[0] for node in model["assumptionTree"]["nodes"].values()
            for item in node["assumed"] if F in item["source"] or "box10" in item["source"]}


@pytest.mark.parametrize(("income", "share"), [
    (43000, 21), (43001, 20), (41000, 22), (39001, 22), (37000, 24), (60000, 20),
])
def test_the_part_that_counts_goes_by_income(income: int, share: int) -> None:
    assert _both(_model(((income, None, None),), {PAID: 3000})) == (0, 30 * share)


@pytest.mark.parametrize(("paid", "born", "others", "credit"), [
    (2000, ("2018-06-15",), 0, 400),
    (5000, ("2018-06-15",), 0, 600),                     # $3,000 for one person
    (5000, ("2018-06-15", "2020-06-15"), 0, 1000),
    (9000, ("2018-06-15", "2020-06-15"), 0, 1200),       # $6,000 for two or more
    (5000, ("2018-06-15",), 1, 1000),
    (5000, ("2012-01-02",), 0, 600),                     # 13 on January 2, 2025
    (5000, ("2012-01-01",), 0, 0),
    (5000, (), 1, 600),
])
def test_who_qualifies_sets_the_most_that_counts(paid: int, born: tuple[str, ...], others: int, credit: int) -> None:
    assert _both(_model(((60000, None, None),), {PAID: paid, OTHERS: others}, born=born)) == (0, credit)


@pytest.mark.parametrize(("box10", "answers", "status", "taxed", "credit"), [
    (3000, {PAID: 8000}, "single", 0, 0),                                 # uses up the $3,000 for one child
    (2000, {PAID: 8000}, "single", 0, 200),
    (5000, {PAID: 4000}, "single", 1000, 0),
    (5000, {PAID: 0}, "single", 5000, 0),
    (5000, {PAID: 4000, UNUSED: 1000}, "single", 0, 0),
    (4000, {PAID: 9000, CARRIED: 2000}, "single", 1000, 0),               # $6,000 used, $5,000 not taxed
    (6000, {PAID: 9000}, "single", 0, 0),                                 # the last $1,000 is in box 1 already
    (5000, {PAID: 9000}, "married_filing_separately", 2500, 0),
])
def test_the_benefits_that_are_taxed(box10: int, answers: dict[str, Any], status: str, taxed: int, credit: int) -> None:
    assert _both(_model(((60000, box10, None),), answers, status=status)) == (taxed, credit)


def test_taxed_benefits_are_income_and_earnings() -> None:
    before, after = (_model(((20000, box10, None),), {PAID: 0}) for box10 in (0, 3000))
    for line in ("form1040.line-1z", "form1040.line-11a", "form.eic-worksheet-a.line-1"):
        assert _line(after, line)["value"] - _line(before, line)["value"] == 3000, line


def test_a_separate_return_gets_no_credit() -> None:
    assert _both(_model(((60000, None, None),), {PAID: 3000}, status="married_filing_separately")) == (0, 0)


@pytest.mark.parametrize(("forms", "answers", "credit"), [
    (((60000, None, "no"), (50000, None, "yes")), {}, 600),
    (((60000, None, "no"), (1000, None, "yes")), {}, 200),                # the lower earner made $1,000
    (((60000, None, "no"), (1000, None, "yes")), {EARNED: 1500}, 500),
    (((60000, None, None),), {}, 0),                                      # one of them had no earnings
    (((60000, None, None),), {EARNED: 3000}, 600),
])
def test_the_spouse_who_earned_less_sets_a_limit(forms: tuple[Form, ...], answers: dict[str, Any], credit: int) -> None:
    assert _both(_model(forms, {PAID: 3000, **answers}, status="married_filing_jointly")) == (0, credit)


@pytest.mark.parametrize(("forms", "paid", "taxed", "credit"), [
    # The lower earner made $1,000. Taxed benefits count as earnings of whoever got them.
    (((40000, None, "no"), (1000, 4000, "yes")), 5000, 3000, 400),
    (((40000, 4000, "no"), (1000, None, "yes")), 5000, 3000, 200),
    (((1000, 4000, "no"), (40000, None, "yes")), 5000, 3000, 400),
    (((40000, 4000, "no"), (30000, 4000, "yes")), 9000, 3000, 200),       # $8,000 in all, $5,000 not taxed
    (((40000, 0, "no"), (1000, 0, "no"), (30000, 0, "yes")), 3000, 0, 600),
])
def test_taxed_benefits_are_earnings_for_the_credit(forms: tuple[Form, ...], paid: int, taxed: int, credit: int) -> None:
    born = ("2018-06-15", "2020-06-15") if paid > 5000 else ("2018-06-15",)
    assert _both(_model(forms, {PAID: paid}, status="married_filing_jointly", born=born)) == (taxed, credit)


@pytest.mark.parametrize(("forms", "other", "credit"), [
    (((1000, 5000, None),), 4000, 800),                                   # $4,000, against $1,000 and $4,000 taxed
    (((500, 0, "no"), (1000, 5000, "yes")), 2000, 500),                   # other earnings change who earned less
    (((500, 0, "no"), (1000, 5000, "yes")), 0, 100),
])
def test_each_spouse_is_added_up_before_the_smaller_is_taken(forms: tuple[Form, ...], other: int, credit: int) -> None:
    model = _model(forms, {PAID: 8000, EARNED: other, OTHER_SPOUSE: 0}, status="married_filing_jointly", interest=60000,
                   born=("2018-06-15", "2020-06-15"))
    assert _line(model, "schedule3.line-2")["value"] == credit


def test_the_other_spouses_pay_is_asked_for_when_they_are_the_lower_earner() -> None:
    forms = ((1000, 3000, None),)
    answers = {PAID: 3000, EARNED: 3000}
    asked = _line(_model(forms, answers, status="married_filing_jointly", interest=60000), "schedule3.line-2")
    assert asked["value"] is None and "of the spouse who earned more on Forms W-2" in asked["says"][0]


def test_benefits_are_left_out_up_to_the_other_spouses_pay() -> None:
    # $3,000 each: all $3,000 in box 10 is left out of income, and no expenses are left for a credit.
    model = _model(((1000, 3000, None),), {PAID: 3000, EARNED: 3000, OTHER_SPOUSE: 2000},
                   status="married_filing_jointly", interest=60000)
    assert _both(model) == (0, 0)


@pytest.mark.parametrize(("more", "credit"), [(None, None), (3000, 1000)])
def test_taxed_benefits_can_make_the_other_spouse_the_lower_earner(more: int | None, credit: int | None) -> None:
    # $4,000 is taxed, so the first spouse has $5,000 of earnings for the credit. The other has $2,000 and ``more``.
    answers = {PAID: 6000, EARNED: 0} | ({} if more is None else {OTHER_SPOUSE: more})
    model = _model(((1000, 5000, "no"), (2000, 0, "yes")), answers, status="married_filing_jointly", interest=60000,
                   born=("2018-06-15", "2020-06-15"))
    assert _both(model) == (4000, credit)


def test_it_does_not_matter_who_is_listed_as_the_spouse() -> None:
    born = ("2018-06-15", "2020-06-15")
    for a, b, other in (((2000, 5000), (2000, 1000), 0), ((1500, 0), (1500, 5000), 2000), ((1000, 6500), (3000, 800), 0)):
        answers = {PAID: 9000, EARNED: other, OTHER_SPOUSE: 0}
        found = [_both(_model(((*a, first), (*b, second)), answers, status="married_filing_jointly", born=born,
                              interest=60000)) for first, second in (("yes", "no"), ("no", "yes"))]
        assert found[0] == found[1]
        assert found[0][1] > 0


def test_one_person_with_taxed_benefits_counts_them_as_earnings() -> None:
    # $2,000 of wages and $25,000 of interest. $2,000 is not taxed, and $1,000 is left to count at 28%.
    assert _both(_model(((2000, 4000, None),), {PAID: 4000}, interest=25000)) == (2000, 280)


def test_benefits_carried_in_count_with_nothing_in_box_10() -> None:
    assert _both(_model(((60000, 0, None),), {PAID: 3000, CARRIED: 2000})) == (0, 200)


def test_excess_social_security_tax_does_not_wait_for_an_answer_about_care() -> None:
    forms = ((150000, 3000, "no"), (150000, 0, "yes"))
    model = _model(forms, {}, status="married_filing_jointly")
    assert _line(model, "schedule3.line-2")["says"] and _line(model, "schedule3.line-11") == {"value": 0, "says": []}


def test_little_is_assumed_until_care_was_paid_for() -> None:
    both = {F + "expenses", "w2.box10-dependent-care-benefits"}
    assert _assumed(_model(((60000, None, None),), {})) == both
    assert _assumed(_model(((60000, 0, None),), {PAID: 3000})) == {OTHERS, CARRIED}
    assert _assumed(_model(((60000, 0, None),), {PAID: 3000}, born=("2018-06-15", "2020-06-15"))) == {CARRIED}
    assert _assumed(_model(((60000, 1000, None),), {PAID: 3000}, born=("2018-06-15", "2020-06-15"))) == {UNUSED, CARRIED}


def test_the_record_can_call_an_assumption_into_question() -> None:
    def asks(*args: Any, **kwargs: Any) -> list[str]:
        return [says.partition("?")[0] for says in _line(_model(*args, **kwargs), "schedule3.line-2")["says"]]

    # Benefits with nothing paid for care, care with nobody listed who needs it, and a child with no date of birth.
    assert asks(((60000, 3000, None),), {}) == ["How much did you pay in 2025 for care given in 2025 so that you could work or look for work"]
    [others] = asks(((60000, None, None),), {PAID: 3000}, born=())
    assert others.startswith("Besides the children under 13 on your list, how many people")
    [birth] = asks(((60000, None, None),), {PAID: 3000}, born=("",))
    assert "date of birth" in birth
    [whose] = asks(((60000, None, None), (50000, None, None)), {PAID: 3000}, status="married_filing_jointly")
    assert whose.startswith("Is this Form W-2 your spouse's")


def test_each_answer_is_asked_only_when_it_matters() -> None:
    def asks(answers: dict[str, Any], box10: int = 0, wages: int = 60000) -> list[str]:
        return [says[:40] for says in _line(_model(((wages, box10, None),), {**OFF, **answers}), "form1040.line-1e")["says"]]

    assert asks({PAID: 0}) == [] and [s[:26] for s in asks({PAID: 3000})] == ["How much of your 2024 depen"[:26]]
    assert {s[:14] for s in asks({PAID: 3000}, box10=1000)} == {"How much of yo"}
    assert asks({PAID: 3000, UNUSED: 0, CARRIED: 0, OTHERS: 0}, box10=1000) == []


def test_a_missing_date_of_birth_names_the_child() -> None:
    model = _model(((60000, 0, None),), {PAID: 3000}, born=("2018-06-15", ""))
    [resolved] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + "schedule3.line-2"]
    assert [(r["sentence"], r["memberLabel"]) for r in resolved["reasons"]] == [("What is this child's date of birth?", "Demo child 1")]


def test_no_more_benefits_can_go_unused_than_the_year_had() -> None:
    """What was carried over from 2024 was used, so it can't be part of what went unused."""
    forms = ((60000, 3000, None),)
    model = _model(forms, {PAID: 3000, CARRIED: 500, UNUSED: 3000})
    assert _both(model) == (0, 500)
    for unused in (3000.01, 3500):
        says = _line(_model(forms, {PAID: 3000, CARRIED: 500, UNUSED: unused}), "form1040.line-1e")["says"]
        assert says[0].startswith("How much of your 2025 dependent care benefits did you lose")
    # Nothing paid for care gives no credit, whatever went unused.
    model = _model(forms, {PAID: 0, UNUSED: 3001})
    assert _line(model, "form1040.line-1e")["value"] is None and _line(model, "schedule3.line-2")["value"] == 0
