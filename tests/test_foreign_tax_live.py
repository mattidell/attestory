"""Foreign tax on Forms 1099-INT and 1099-DIV, and foreign tax that neither shows. Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

from tests.helpers.separate_return import nothing_divided
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

CLAIM, ELSEWHERE, OTHER_INCOME = ("direct-ftc.election", "foreign-tax.none-besides-forms",
                                  "direct-ftc-scope.all-foreign-income-on-1099div")
JOINT = "married_filing_jointly"
CREDIT, TOTAL = "schedule3.line-1", "form1040.line-24"
ASSUMED = "You paid no foreign income tax besides what your Forms 1099-INT and 1099-DIV show."
TOLD = "You said you paid foreign tax that isn't on a Form 1099-INT or 1099-DIV."


def _model(*, interest: float | None = None, dividends: float | None = None, answers: dict[str, Any] | None = None,
           status: str = "single", wages: int = 60000, taxable: int | None = 5000,
           exempt: int | None = None, deductions: tuple[tuple[str | None, float], ...] = ()) -> dict[str, Any]:
    """``interest`` is box 6 of a Form 1099-INT and ``dividends`` box 7 of a Form 1099-DIV."""
    r = Return()
    _wages(r, wages, 500)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    nothing_divided(r, status)
    r.answer("birth-date.taxpayer", "1985-06-15")
    if status == JOINT:
        r.answer("birth-date.spouse", "1985-06-15")
    bank = {"payer": r.entity("bank", "interest-payer", "Demo bank"),
            "statement": r.entity("1099int", "1099int-statement", "Demo 1099-INT")}
    for family, fact, amount in (("b1", "box1-interest", taxable), ("b8", "box8-tax-exempt-interest", exempt)):
        if amount is not None:
            r.member(f"f1099int.{family}", f"f1099int.{fact}", bank, amount)
    if interest is not None:
        r.member("f1099int.b6", "f1099int.box6-foreign-tax", bank, interest)
    if dividends is not None:
        fund = {"payer": r.entity("fund", "dividend-payer", "Demo fund"),
                "statement": r.entity("1099div", "1099div-statement", "Demo 1099-DIV")}
        r.member("f1099div.1a", "f1099div.box1a-ordinary", fund, 5000)
        r.answer("f1099div.box8-country-companion", "FR", fund)
        r.member("f1099div.7", "f1099div.box7-foreign-tax-paid", fund, dividends)
    for index, (kind, listed) in enumerate(deductions):
        what = {"deduction": r.entity(f"deduction-{index}", "itemized-deduction", f"Demo deduction {index}")}
        r.member("schedule-a.items", "schedule-a.item.amount", what, listed)
        if kind:
            r.answer("schedule-a.item.kind", kind, what)
    for fact, value in (answers or {}).items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: dict[str, Any] = saved["model"]
    return model


def _line(model: dict[str, Any], line: str) -> dict[str, Any]:
    [found] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + line]
    return dict(found)


@pytest.mark.parametrize(("interest", "dividends", "credit"), [
    (120, None, 120), (None, 80, 80), (120, 80, 200), (120.3, 80.3, 201), (0, None, 0), (150, 150, 300),
])
def test_foreign_tax_on_both_forms_is_added_up(interest: float | None, dividends: float | None, credit: int) -> None:
    model = _model(interest=interest, dividends=dividends, answers={CLAIM: "yes"})
    assert _line(model, CREDIT)["value"] == credit


@pytest.mark.parametrize(("status", "within", "over"), [("single", 300, 301), (JOINT, 600, 601)])
def test_the_limit_is_on_both_forms_together(status: str, within: int, over: int) -> None:
    for total, waits in ((within, False), (over, True)):
        line = _line(_model(interest=total - 100, dividends=100, answers={CLAIM: "yes"}, status=status), CREDIT)
        assert (line["disposition"] == "blocked") is waits, total


def test_the_limit_is_on_the_exact_total() -> None:
    line = _line(_model(interest=150.24, dividends=150.25, answers={CLAIM: "yes"}), CREDIT)
    assert line["disposition"] == "blocked"  # 300.49 rounds to 300 and is over the limit


@pytest.mark.parametrize("taxable", [None, 0])
def test_foreign_tax_needs_taxable_interest_on_the_same_form(taxable: int | None) -> None:
    line = _line(_model(interest=50, answers={CLAIM: "yes"}, taxable=taxable, exempt=1200), CREDIT)
    assert line["disposition"] == "blocked" and "counts only when box 1 shows some" in str(line)
    assert "Answer no to go without the credit." in str(line)


@pytest.mark.parametrize("off", [
    {"posture.source-completeness": {"default": "on", "overrides": [{"scope": P + "f1099int.b6", "value": "off"}]}},
    {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "direct-ftc", "value": "off"}]},
     "direct-ftc-scope.no-line17-schedule2-additional": "yes"},
])
def test_going_without_the_credit_settles_it_whatever_else_is_open(off: dict[str, Any]) -> None:
    assert _line(_model(answers=off), CREDIT)["disposition"] == "blocked"
    assert _line(_model(answers={**off, CLAIM: "no"}), CREDIT)["value"] == 0


def test_with_no_tax_to_reduce_nothing_is_asked() -> None:
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "direct-ftc", "value": "off"}]},
           "direct-ftc-scope.no-line17-schedule2-additional": "yes"}
    assert _line(_model(answers=off, wages=5000), CREDIT)["value"] == 0


def test_foreign_tax_on_interest_asks_whether_to_claim_it() -> None:
    line = _line(_model(interest=50), CREDIT)
    assert line["disposition"] == "blocked" and "Do you want to claim the foreign tax" in str(line)


def test_no_other_foreign_tax_is_an_assumption_on_record() -> None:
    model = _model()
    assert _line(model, CREDIT)["value"] == 0
    assert ASSUMED in str(model["assumptionTree"])


def test_foreign_tax_no_form_shows_waits_until_the_credit_is_declined() -> None:
    model = _model(answers={ELSEWHERE: "no"})
    for line in (CREDIT, TOTAL):
        assert _line(model, line)["disposition"] == "blocked" and TOLD in str(_line(model, line)), line
    declined = _model(answers={ELSEWHERE: "no", CLAIM: "no"})
    assert _line(declined, CREDIT)["value"] == 0
    assert _line(declined, TOTAL)["value"] == _line(_model(), TOTAL)["value"]


def test_other_foreign_income_matters_only_with_foreign_tax() -> None:
    assert _line(_model(answers={OTHER_INCOME: "no"}), CREDIT)["value"] == 0
    line = _line(_model(interest=50, answers={OTHER_INCOME: "no", CLAIM: "yes"}), CREDIT)
    assert line["disposition"] == "blocked" and "Did you have any foreign income in 2025 besides" in str(line)


def test_a_blank_box_6_is_an_assumption_only_beside_a_form() -> None:
    blank = "No Form 1099-INT with box 6 left blank has foreign tax there."
    assert blank in str(_model()["assumptionTree"])
    assert blank not in str(_model(interest=0)["assumptionTree"])


def test_a_credit_that_rounds_to_nothing_does_not_have_to_be_decided() -> None:
    assert _line(_model(interest=0.24), CREDIT)["value"] == 0
    assert _line(_model(interest=0.24, dividends=0.26), CREDIT)["disposition"] == "blocked"


@pytest.mark.parametrize("family", ["f1099int.b6", "f1099div.7"])
def test_going_without_the_credit_settles_the_whole_return(family: str) -> None:
    off = {"posture.source-completeness": {"default": "on", "overrides": [{"scope": P + family, "value": "off"}]}}
    declined = _model(interest=15, dividends=20, answers={**off, CLAIM: "no"})
    assert _line(declined, TOTAL)["value"] == _line(_model(interest=0, dividends=0), TOTAL)["value"]


DEDUCTION = "form1040.line-12e"
OTHERS = (("real-estate-tax", 9000), ("gift-of-money", 9000))
LISTED = (*OTHERS, ("foreign-income-tax", 120))


@pytest.mark.parametrize(("interest", "claim", "listed", "elsewhere", "deduction", "credit"), [
    (120, "yes", True, "yes", 18000, 120), (120, "yes", False, None, 18000, 120),
    # The tax on the form is deducted without listing it.
    (120, "no", False, None, 18120, 0),
    # A listed amount is the same tax, or more that no form shows.
    (120, "no", True, "yes", 18120, 0), (120, "no", True, "no", 18240, 0),
    (None, None, True, None, 18120, 0), (0, None, True, None, 18120, 0), (None, None, False, None, 18000, 0),
])
def test_foreign_income_tax_is_deducted_or_credited_and_not_both(
    interest: float | None, claim: str | None, listed: bool, elsewhere: str | None, deduction: int, credit: int,
) -> None:
    answers = {fact: value for fact, value in ((CLAIM, claim), (ELSEWHERE, elsewhere)) if value}
    model = _model(interest=interest, answers=answers, deductions=LISTED if listed else OTHERS)
    assert _line(model, DEDUCTION)["value"] == deduction and _line(model, CREDIT)["value"] == credit


def test_a_listed_foreign_tax_beside_the_forms_asks_whether_it_is_another_tax() -> None:
    line = _line(_model(interest=120, answers={CLAIM: "no"}, deductions=LISTED), DEDUCTION)
    assert line["disposition"] == "blocked"
    assert line["reasons"][0]["sentence"].startswith("Did you pay income tax to another country for 2025 that isn't in box 6")
    assert "leave out the tax in those boxes" in line["reasons"][0]["sentence"]


def test_the_tax_on_the_forms_can_make_itemizing_worth_more() -> None:
    almost = (("gift-of-money", 15700),)
    assert _line(_model(interest=120, answers={CLAIM: "no"}, deductions=almost), DEDUCTION)["value"] == 15820
    assert _line(_model(interest=120, answers={CLAIM: "yes"}, deductions=almost), DEDUCTION)["value"] == 15750
    # It can do that on its own.
    assert _line(_model(interest=9000, dividends=9000, answers={CLAIM: "no"}, taxable=100000), DEDUCTION)["value"] == 18000


@pytest.mark.parametrize("deductions", [(), OTHERS])
def test_schedule_a_shows_the_tax_from_each_form(deductions: tuple[tuple[str, int], ...]) -> None:
    answers = {CLAIM: "no", "standard-deduction.spouse-itemizes": "yes"}
    model = _model(interest=120, dividends=80, answers=answers, deductions=deductions, status="married_filing_separately")
    assert _line(model, DEDUCTION)["value"] == 200 + sum(amount for _, amount in deductions)
    [schedule] = [group for group in model["citationGroups"] if group["id"].endswith("attachment.schedule-a")]
    parts = [(part["heading"], part["tieOutText"]) for part in schedule["parts"] if "foreign income tax" in part["heading"]]
    for (heading, total), box, amount in zip(parts, ("box 6 of Forms 1099-INT", "box 7 of Forms 1099-DIV"), (120, 80), strict=True):
        assert box in heading and total.endswith(f": {amount}")


def test_refunded_foreign_tax_is_not_deducted_from_the_forms() -> None:
    refunded = {CLAIM: "no", "direct-ftc-scope.no-refund-rebate-subsidy": "no"}
    assert _line(_model(interest=120, answers=refunded, deductions=OTHERS), DEDUCTION)["value"] == 18000
    # What is left of it is listed.
    left = (*OTHERS, ("foreign-income-tax", 50))
    assert _line(_model(interest=120, answers=refunded, deductions=left), DEDUCTION)["value"] == 18050
    # So is tax that no form shows, and both count.
    both = (*left, ("foreign-income-tax", 30))
    assert _line(_model(interest=120, answers={**refunded, ELSEWHERE: "no"}, deductions=both), DEDUCTION)["value"] == 18080


@pytest.mark.parametrize("interest", [None, 0, 1])
@pytest.mark.parametrize("dividends", [None, 120])
def test_the_deduction_waits_for_every_form(interest: int | None, dividends: int | None) -> None:
    off = {"posture.source-completeness": {"default": "on", "overrides": [{"scope": P + "f1099int.b6", "value": "off"}]}}
    line = _line(_model(interest=interest, dividends=dividends, answers={**off, CLAIM: "no"}, deductions=OTHERS), DEDUCTION)
    assert line["disposition"] == "blocked" and "1099-INT" in str(line)


def test_refunded_foreign_tax_does_not_open_itemizing() -> None:
    refunded = {CLAIM: "no", "direct-ftc-scope.no-refund-rebate-subsidy": "no"}
    unsorted: tuple[tuple[str | None, float], ...] = ((None, 15700),)
    assert _line(_model(interest=120, answers=refunded, deductions=unsorted), DEDUCTION)["value"] == 15750
    assert _line(_model(interest=120, answers={CLAIM: "no"}, deductions=unsorted), DEDUCTION)["disposition"] == "blocked"


@pytest.mark.parametrize("answers", [{}, {CLAIM: "no"}, {CLAIM: "yes"}])
def test_tax_too_small_for_a_credit_is_deducted_whatever_the_choice(answers: dict[str, Any]) -> None:
    model = _model(interest=0.3, answers=answers, deductions=(*OTHERS, ("other-tax", 0.3)))
    assert (_line(model, DEDUCTION)["value"], _line(model, CREDIT)["value"]) == (18001, 0)


def test_a_few_cents_are_not_counted_twice() -> None:
    same = (("real-estate-tax", 9000), ("gift-of-money", 9000), ("foreign-income-tax", 1))
    model = _model(interest=0.3, answers={CLAIM: "no", ELSEWHERE: "yes"}, deductions=same)
    assert _line(model, DEDUCTION)["value"] == 18000


def test_a_listed_foreign_tax_waits_for_the_choice() -> None:
    line = _line(_model(interest=120, deductions=LISTED), DEDUCTION)
    assert line["disposition"] == "blocked" and "Do you want to claim the foreign tax" in line["reasons"][0]["sentence"]
    # Without a foreign tax among the deductions, or with the standard deduction, the choice changes nothing there.
    assert _line(_model(interest=120, deductions=OTHERS), DEDUCTION)["value"] == 18000
    assert _line(_model(interest=120, deductions=(*OTHERS, ("foreign-income-tax", 0))), DEDUCTION)["value"] == 18000
    assert _line(_model(interest=120, deductions=LISTED[2:]), DEDUCTION)["value"] == 15750


def test_another_tax_is_deducted_beside_the_credit() -> None:
    model = _model(interest=120, answers={CLAIM: "yes"}, deductions=(*OTHERS, ("other-tax", 700)))
    assert _line(model, DEDUCTION)["value"] == 18700 and _line(model, CREDIT)["value"] == 120


def test_foreign_tax_that_is_not_deducted_is_not_added_back_for_the_alternative_minimum_tax() -> None:
    def tax(claim: str, *foreign: tuple[str, int]) -> Any:
        return _line(_model(interest=120, answers={CLAIM: claim, ELSEWHERE: "no" if claim == "no" else "yes"}, wages=300000,
                            deductions=(*OTHERS, *foreign)), "schedule2.line-2")["value"]

    much = ("foreign-income-tax", 100000)
    assert tax("yes", much) == tax("yes") == 0 < tax("no", much)


def test_more_foreign_tax_listed_than_the_forms_show_asks_where_it_was_paid() -> None:
    more = (*OTHERS, ("foreign-income-tax", 700))
    line = _line(_model(interest=120, answers={CLAIM: "yes"}, deductions=more), CREDIT)
    assert line["disposition"] == "blocked"
    assert line["reasons"][0]["sentence"].startswith("Did you pay income tax to another country for 2025 that isn't in box 6")
    assert _line(_model(interest=120, answers={CLAIM: "yes", ELSEWHERE: "yes"}, deductions=more), CREDIT)["value"] == 120
    # Going without the credit settles it, and all of it is deducted.
    model = _model(interest=120, answers={CLAIM: "no", ELSEWHERE: "no"}, deductions=more)
    assert (_line(model, CREDIT)["value"], _line(model, DEDUCTION)["value"]) == (0, 18820)


GIFT = ("gift-of-money", 18000)


@pytest.mark.parametrize(("claim", "deductions", "tax"), [
    ("no", (GIFT,), 185), ("yes", (GIFT, LISTED[2]), 190), ("yes", (GIFT,), 190),
    ("yes", (GIFT, ("investment-interest", 50)), 188), ("yes", (GIFT, ("state-income-tax", 100)), 186),
    ("yes", (GIFT, ("real-estate-tax", 9000)), 185), ("yes", (GIFT, ("personal-property-tax", 100)), 186),
    # Sales tax doesn't count here, and leaves room only for the other taxes beside it.
    ("yes", (GIFT, ("sales-tax", 9000)), 190), ("yes", (GIFT, ("sales-tax", 9000), ("real-estate-tax", 100)), 186),
    ("yes", (GIFT, ("sales-tax", 100), ("state-income-tax", 9000)), 185),
    # Tax on investment land in another country goes under "another tax".
    ("yes", (GIFT, ("other-tax", 3000)), 185), ("yes", (GIFT, ("other", 100)), 186),
    ("no", (), 190),  # The standard deduction leaves nothing to deduct here.
])
def test_the_investment_income_tax_deducts_no_more_than_schedule_a(claim: str, deductions: tuple[tuple[str, int], ...], tax: int) -> None:
    model = _model(interest=120, answers={CLAIM: claim, "form8960.deductions": 120}, wages=200000, deductions=deductions)
    assert _line(model, "schedule2.line-12")["value"] == tax


def test_foreign_tax_that_no_form_shows_is_deducted_without_assuming_there_is_none() -> None:
    model = _model(deductions=LISTED)
    assert (_line(model, CREDIT)["value"], _line(model, DEDUCTION)["value"]) == (0, 18120)
    assert ASSUMED not in str(model["assumptionTree"]) and ASSUMED in str(_model(deductions=OTHERS)["assumptionTree"])
    # With the standard deduction it isn't deducted, so the credit is still open.
    line = _line(_model(deductions=LISTED[2:]), CREDIT)
    assert line["disposition"] == "blocked" and line["reasons"][0]["sentence"].startswith("Did you pay income tax to another country")


def test_a_deduction_of_no_known_kind_does_not_hold_up_the_credit() -> None:
    model = _model(interest=120, answers={CLAIM: "yes"}, deductions=((None, 500),))
    assert _line(model, CREDIT)["value"] == 120 and "value" in _line(model, TOTAL)
