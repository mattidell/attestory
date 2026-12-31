"""Residential clean energy credit (Form 5695, Part I), and how it shares the tax with the child tax credit.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.helpers.separate_return import nothing_divided
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

I = "form5695.item."
CARRIED = "form5695.carried-from-2024"
KINDS = ("solar-panels", "solar-water-heater", "wind-turbine", "geothermal-heat-pump", "battery")
Model = dict[str, Any]
Item = tuple[str | None, float, dict[str, str]]


def _item(cost: float, kind: str | None = "solar-panels", standard: str | None = "yes", **more: str) -> Item:
    answers = {I + name.replace("_", "-"): value for name, value in more.items()}
    return kind, cost, answers | ({I + "meets-standard": standard} if standard else {})


def _model(wages: int, items: tuple[Item, ...] = (), answers: dict[str, Any] | None = None, *, children: int = 0,
           older: int = 0, status: str = "single", withheld: tuple[float, float] | None = None,
           box5: float | None = None, interest: float = 0) -> Model:
    r = Return()
    keys = {"employer": r.entity("employer", "employer", "Demo employer"), "w2-slip": r.entity("w2", "w2-slip", "Demo W-2")}
    r.member("w2", "w2.box1-wages", keys, wages)
    r.member("w2-box2", "w2.box2-withholding", keys, 0)
    if withheld:
        r.member("w2-box4", "w2.box4-social-security", keys, withheld[0])
        r.member("w2-box6", "w2.box6-medicare", keys, withheld[1])
    if box5 is not None:
        r.member("w2-box5", "w2.box5-medicare-wages", keys, box5)
    if interest:
        r.member("f1099int.b1", "f1099int.box1-interest", {
            "payer": r.entity("bank", "interest-payer", "Demo bank"),
            "statement": r.entity("1099int", "1099int-statement", "Demo 1099-INT")}, interest)
    for index, (kind, cost, more) in enumerate(items):
        what = {"purchase": r.entity(f"purchase-{index}", "home-improvement", f"Demo purchase {index}")}
        r.member("form5695.purchases", I + "cost", what, cost)
        for fact, value in (({I + "kind": kind} if kind else {}) | more).items():
            r.answer(fact, value, what)
    for index in range(children + older):
        who = {"child": r.entity(f"child-{index}", "eic-child", f"Demo child {index}")}
        r.member("eic.child-roster", "eic.child.relationship", who, "yes")
        r.answer("birth-date.child", "2015-06-15" if index < children else "2008-06-15", who)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    nothing_divided(r, status)
    r.answer("birth-date.taxpayer", "1985-06-15")
    if status == "married_filing_jointly":
        r.answer("birth-date.spouse", "1985-06-15")
    for fact, value in (answers or {}).items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: Model = saved["model"]
    return model


def _line(model: Model, line: str) -> tuple[Any, list[str]]:
    [found] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + line]
    return found.get("value"), [reason["sentence"] for reason in found.get("reasons", ())]


def _values(model: Model, *lines: str) -> tuple[Any, ...]:
    return tuple(_line(model, line)[0] for line in lines)


USED, LEFT = "schedule3.line-5a", "form5695.line-16"


@pytest.mark.parametrize("kind", KINDS)
def test_each_kind_gives_30_percent_with_no_limit(kind: str) -> None:
    assert _values(_model(200000, (_item(30000, kind),)), USED, LEFT, "schedule3.line-5b") == (9000, 0, 0)


def test_what_there_is_no_tax_for_carries_over() -> None:
    model = _model(60000, (_item(30000),))
    tax, used, left, after = _values(model, "form1040.line-16", USED, LEFT, "form1040.tax-after-credits")
    assert (used, left, after) == (tax, 9000 - tax, 0) and 0 < tax < 9000
    assert _values(_model(10000, (_item(30000),)), USED, LEFT) == (0, 9000)


def test_an_amount_carried_over_from_2024_is_used_the_same_way() -> None:
    assert _values(_model(200000, (), {CARRIED: 2500}), USED, LEFT) == (2500, 0)
    assert _values(_model(200000, (_item(1000),), {CARRIED: 2500}), USED, LEFT) == (2800, 0)
    assert _values(_model(10000, (), {CARRIED: 2500}), USED, LEFT) == (0, 2500)


def test_what_does_not_count() -> None:
    assert _values(_model(200000, (_item(1000, standard="no"),)), USED) == (0,)
    assert _values(_model(200000, (_item(1000, in_your_home="no"),)), USED) == (0,)
    assert _values(_model(200000, (_item(1000, for_a_new_home="yes"),)), USED) == (300,)


def test_the_home_improvement_credit_comes_off_first() -> None:
    items = (_item(4000, "insulation"), _item(30000))
    model = _model(60000, items)
    tax, improvement, used, left = _values(model, "form1040.line-16", "schedule3.line-5b", USED, LEFT)
    assert (improvement, used, left) == (1200, tax - 1200, 9000 - tax + 1200)


def test_the_credit_for_other_dependents_comes_off_first() -> None:
    """No child under 17 counts, so Credit Limit Worksheet B is not used."""
    tax, used, dependents, paid_back = _values(
        _model(60000, (_item(30000),), older=1), "form1040.line-16", USED, "form1040.line-19", "form1040.line-28")
    assert (used, dependents, paid_back) == (tax - 500, 500, 0)


def test_with_a_child_this_credit_takes_the_tax_the_child_credit_can_be_paid_back_for() -> None:
    """$90,000 of wages on a joint return and two children: $1,000 of the credit can't be paid back."""
    model = _model(90000, (_item(30000),), children=2, status="married_filing_jointly")
    tax, used, left, child, paid_back, after = _values(
        model, "form1040.line-16", USED, LEFT, "form1040.line-19", "form1040.line-28", "form1040.tax-after-credits")
    assert (used, left) == (tax - 1000, 9000 - tax + 1000)
    assert (child, paid_back, after) == (1000, 3400, 0)


def test_with_enough_tax_for_both_the_order_makes_no_difference() -> None:
    model = _model(200000, (_item(30000),), children=2, status="married_filing_jointly")
    assert _values(model, USED, LEFT, "form1040.line-19", "form1040.line-28") == (9000, 0, 4400, 0)


def test_the_withheld_taxes_are_asked_only_when_they_can_change_something() -> None:
    """With three children, up to $5,100 can be paid back. At $36,000, 15% of earned income gives less."""
    status = "married_filing_jointly"
    waiting = _line(_model(36000, (_item(30000),), children=3, status=status), USED)
    assert waiting[0] is None and any("box 4" in says or "box 6" in says for says in waiting[1])
    known = _model(36000, (_item(30000),), children=3, status=status, withheld=(2232, 522))
    assert None not in _values(known, USED, "form1040.line-19", "form1040.line-28")
    assert _values(_model(42000, (_item(30000),), children=3, status=status), USED, LEFT, "form1040.line-28") == (0, 9000, 5100)


def test_additional_medicare_tax_counts_with_the_tax_withheld() -> None:
    """$150,000 of Medicare wages on a separate return owe $225 more than was withheld."""
    model = _model(15000, (_item(30000),), children=3, status="married_filing_separately", withheld=(0, 2175),
                   box5=150000, interest=65000)
    assert _values(model, USED, LEFT, "form1040.line-19", "form1040.line-28") == (4855, 4145, 4200, 2400)


def test_another_credit_that_is_not_worked_out_stops_this_one() -> None:
    model = _model(60000, (_item(30000),), {"schedule3-scope.no-other-part1-credits": "no"})
    for line in (USED, LEFT):
        value, says = _line(model, line)
        assert value is None and any(sentence.startswith("You said you claim another credit") for sentence in says)


def test_a_spouse_without_a_number_matters_only_when_there_is_tax_to_share() -> None:
    answers = {"odc.spouse-tin": "no"}
    low = _model(10000, (_item(30000),), answers, children=1, status="married_filing_jointly")
    assert _values(low, USED, LEFT) == (0, 9000)
    value, says = _line(_model(60000, (_item(30000),), answers, children=1, status="married_filing_jointly"), USED)
    assert value is None and says[0].startswith("Does your spouse have a Social Security number")


@pytest.mark.parametrize("answers", [{"odc.spouse-tin": "no"}, {"odc.spouse-tin": "yes", "eic.spouse-valid-ssn": "no"}])
@pytest.mark.parametrize("who", [{"children": 1}, {"older": 1}])
def test_one_answer_about_the_spouses_number_serves_both_credits(answers: dict[str, str], who: dict[str, Any]) -> None:
    """A no stops the credit for a child and for another dependent alike, and a yes allows both."""
    value, says = _line(_model(90000, (), answers, status="married_filing_jointly", **who), "form1040.line-19")
    if answers["odc.spouse-tin"] == "yes":
        assert (value, says) == (2200 if "children" in who else 500, [])
    else:
        assert value is None and says[0].startswith("Does your spouse have a Social Security number")


@pytest.mark.parametrize("mine", ["yes", "no"])
def test_the_spouse_with_no_number_for_work_still_needs_a_number(mine: str) -> None:
    """The child tax credit needs one number valid for work, and any timely number for the other spouse."""
    answers = {"senior-deduction.taxpayer-valid-ssn": "no", "senior-deduction.spouse-valid-ssn": "yes",
               "eic.taxpayer-valid-ssn": "no", "odc.taxpayer-tin": mine}
    value, says = _line(_model(90000, (), answers, children=1, status="married_filing_jointly"), "form1040.line-19")
    if mine == "yes":
        assert (value, says) == (2200, [])
    else:
        assert value is None and says[0].startswith("Do you have a Social Security number or an individual taxpayer")


@pytest.mark.parametrize(("status", "answers"), [
    ("married_filing_jointly", {"senior-deduction.taxpayer-valid-ssn": "no", "eic.taxpayer-valid-ssn": "no",
                                "odc.taxpayer-tin": "yes", "odc.spouse-tin": "no"}),
    ("married_filing_jointly", {"odc.taxpayer-tin": "no"}),
    ("married_filing_jointly", {"odc.spouse-tin": "no"}),
    ("single", {"odc.taxpayer-tin": "no"}),
    ("married_filing_separately", {"odc.taxpayer-tin": "no"}),
])
def test_no_number_at_all_is_no_number_valid_for_work(status: str, answers: dict[str, str]) -> None:
    """A number valid for work is assumed, but not for someone who has said they have none."""
    value, says = _line(_model(90000, (), answers, children=1, status=status), "form1040.line-19")
    assert value is None and says


def test_nothing_more_is_assumed_when_there_is_no_tax_to_share() -> None:
    """The worksheet for sharing the tax rests on answers that make no difference here."""
    def assumed(items: tuple[Item, ...]) -> set[str]:
        model = _model(10000, items, {"odc.spouse-tin": "no"}, children=3, status="married_filing_jointly")
        return {item["source"].partition("|")[0].removeprefix(P) for node in model["assumptionTree"]["nodes"].values()
                for item in node["assumed"]}

    assert {fact for fact in assumed((_item(30000),)) - assumed(()) if not fact.startswith(I)} == set()


def test_an_answer_that_stops_a_credit_for_children_is_named() -> None:
    joint = "married_filing_jointly"
    older = _model(60000, (_item(30000),), {"odc.spouse-tin": "no"}, older=1, status=joint)
    for line in (USED, LEFT, "form1040.line-19"):
        value, says = _line(older, line)
        assert value is None and says[0].startswith("Does your spouse have a Social Security number")
    other_tax = _model(15000, (), {"schedule2-partii-scope.no-line21-additional-taxes": "no"}, children=3,
                       withheld=(930, 218), interest=35000)
    value, says = _line(other_tax, "form1040.line-28")
    assert value is None and says


@pytest.mark.parametrize(("cost", "carried", "used"), [(0, 12.5, 13), (1004.75, 0, 302), (1004.75, 12.5, 315)])
def test_amounts_are_rounded_as_they_go_on_the_form(cost: float, carried: float, used: int) -> None:
    assert _values(_model(60000, (_item(cost),) if cost else (), {CARRIED: carried}), USED) == (used,)


def test_what_is_asked_about_solar_panels() -> None:
    assert _line(_model(200000, (_item(30000, None),)), USED)[1][0].startswith("What was this improvement?")
    assert _line(_model(200000, (_item(30000, standard=None),)), USED)[1][0].startswith("Was this new when you got it")
