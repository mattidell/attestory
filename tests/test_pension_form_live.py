"""A Form 1099-R for a pension, an annuity or a plan at work. Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_divided_income_and_taxed_ira_money_live import _said
from tests.test_statements_that_matter_live import _line
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import Return, _wages

pytestmark = pytest.mark.live

ALL_PAID, TAXED, TOTAL, AGI = "form1040.line-5a", "form1040.line-5b", "form1040.line-9", "form1040.line-11a"
EXTRA, WITHHELD, IRA, BENEFITS = "schedule2.line-8", "form1040.line-25b", "form1040.line-4b", "form1040.line-6b"
NO_OTHER = "ss-benefits-scope.no-pension-annuity-line5b"
LEFT_OUT = "what a Form 1099-R shows as not taxed, nothing you took out of an IRA, a pension or a plan at work is left out"
Form = tuple[float | None, str | None, float | None]


def _model(*forms: Form, wages: int = 60000, twice: bool = False, put_in: int = 0, taken_out: int | None = None, ira: Form | None = None, benefits: int = 0, withheld: int | None = None,
           asked: bool = False, **answers: Any) -> dict[str, Any]:
    """One pension form for each (box 1, code in box 7, taxable amount). ``None`` is not recorded.

    ``twice`` enters the first form for an IRA too. ``put_in`` and ``taken_out`` are for the Saver's Credit.
    """
    r = Return()
    _wages(r, wages, 0)
    for i, (box1, code, taxable) in enumerate([*forms, *([ira] if ira else [])]):
        pension = i < len(forms)
        keys = {"payer": r.entity(f"payer-{i}", "ira-payer", f"Demo payer {i}"),
                "statement": r.entity(f"1099r-{i}", "1099r-statement", f"Demo 1099-R {i}")}
        if code is not None:
            r.answer("f1099r.distribution-code", code, keys)
        if taxable is not None:
            r.answer("f1099r.pension-taxable-amount" if pension else "f1099r.ira-box2a-taxable-amount", taxable, keys)
        if box1 is not None:
            r.member(*(("f1099r.pension", "f1099r.pension-box1") if pension else
                       ("f1099r.ira-fully-taxable", "f1099r.ira-box1-taxable-distribution")), keys, box1)
        if twice and i == 0:
            r.member("f1099r.ira-fully-taxable", "f1099r.ira-box1-taxable-distribution", keys, box1)
        if withheld is not None and i == 0:
            r.member("f1099r.box4", "f1099r.ira-box4-withholding", keys, withheld)
    if benefits:
        r.member("ssa1099.benefits", "ssa1099.box5-net-benefits", {"statement": r.entity("ssa", "ssa1099-statement", "Demo SSA-1099")}, benefits)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1955-06-15")
    if asked:
        r.answer("posture.ordinary-defaults", {"default": "off", "overrides": []})
    if put_in:
        r.answer("ira.taxpayer-contributions", put_in)
        r.answer("ira.taxpayer-covered-at-work", "no")
        r.answer("ira.already-taxed-money", "no")
    if taken_out is not None:
        r.answer("form8880.distributions", taken_out)
    for fact, value in answers.items():
        r.answer({"left_out": "ira.withdrawal-not-all-taxed", "exception": "ira.early-withdrawal-exception",
                  "no_other": NO_OTHER}[fact], value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: dict[str, Any] = saved["model"]
    return model


def _value(model: dict[str, Any], line: str) -> Any:
    return _line(model, line).get("value")


@pytest.mark.parametrize("code", ["2", "4", "7"])
def test_a_fully_taxed_pension_goes_on_line_5b_alone(code: str) -> None:
    model = _model((20000, code, 20000), withheld=1500)
    assert [_value(model, line) for line in (TAXED, TOTAL, AGI, WITHHELD, EXTRA)] == [20000, 80000, 80000, 1500, 0]
    assert _value(model, ALL_PAID) is None and LEFT_OUT in str(model["assumptionTree"])


@pytest.mark.parametrize(("form", "taxed"), [((20000, "7", 17500), 17500), ((50000, "G", 0), 0), ((50000, "G", 50000), 50000)],
                         ids=["already-taxed-money", "moved-to-another-plan", "moved-inside-to-roth"])
def test_what_is_not_taxed_shows_on_line_5a_only(form: Form, taxed: int) -> None:
    model = _model(form)
    assert _value(model, TAXED) == taxed and _value(model, TOTAL) == 60000 + taxed
    assert _value(model, ALL_PAID) == form[0]


def test_nothing_about_pensions_is_asked_or_said_without_one_but_the_one_statement() -> None:
    model = _model()
    assert (_value(model, TAXED), _value(model, TOTAL)) == (0, 60000) and LEFT_OUT not in str(model["assumptionTree"])
    assert "no taxable pension or annuity besides those on the Forms 1099-R you entered" in str(model["assumptionTree"])


@pytest.mark.parametrize("forms", [(), ((20000, "7", 20000),)], ids=["alone", "beside-a-form"])
def test_another_pension_stops_total_income_and_says_why(forms: tuple[Form, ...]) -> None:
    """It used to change nothing unless the person had social security benefits."""
    model = _model(*forms, no_other="no")
    for line in (TAXED, TOTAL, AGI, "form1040.line-15", "form1040.line-16"):
        assert _line(model, line)["disposition"] == "blocked", line
    assert "that isn't on a Form 1099-R you entered" in _said(_line(model, TAXED))


@pytest.mark.parametrize(("form", "asks"), [
    ((20000, "7", None), "How much of box 1 of this Form 1099-R is taxable"), ((20000, "7", 25000), "It can't be more than box 1"),
    ((20000, None, 20000), "Which code is in box 7"), ((20000, "3", 20000), "How much of the taxable amount was paid before you reached"),
    ((20000, "other", 20000), "Which code is in box 7"), ((0, "other", 0), "Which code is in box 7"),
    ((None, "7", None), "has another box entered but not box 1"), ((None, None, 20000), "has another box entered but not box 1"),
], ids=["no-taxable-amount", "more-than-box-1", "no-code", "disability", "another-code", "zero-and-another-code", "code-alone", "amount-alone"])
def test_a_form_that_leaves_something_open_asks_about_it(form: Form, asks: str) -> None:
    for forms in ((form,), ((1000, "7", 1000), form)):
        model = _model(*forms)
        assert _line(model, TAXED)["disposition"] == _line(model, TOTAL)["disposition"] == "blocked"
        assert asks in _said(_line(model, TAXED))


def test_money_left_out_of_income_holds_the_lines_with_a_form() -> None:
    both = _model((20000, "7", 20000), ira=(3000, "7", None), left_out="yes")
    for line in (TAXED, IRA):
        assert "How much of box 1 of this Form 1099-R was rolled over" in _said(_line(both, line))
    assert _value(_model((20000, "7", 20000), ira=(3000, "7", None)), TOTAL) == 83000


def test_an_early_withdrawal_from_a_plan_at_work_is_taxed_extra_on_the_taxed_part() -> None:
    early = (10000, "1", 8000)
    assert "a plan at a job you had already left, in or after the year you turned 55" in _said(_line(_model(early), EXTRA))
    assert _value(_model(early, exception="no"), EXTRA) == 800
    assert _value(_model(early, ira=(1000, "S", None), exception="no"), EXTRA) == 1050


def test_a_pension_counts_when_social_security_is_taxed() -> None:
    """With $10,000 of wages and $12,000 of benefits none is taxed; a $30,000 pension brings in 85% of them."""
    assert _value(_model(wages=10000, benefits=12000), BENEFITS) == 0
    assert _value(_model((30000, "7", 30000), wages=10000, benefits=12000), BENEFITS) == 10200


def test_a_pension_form_is_asked_for_its_withholding_when_nothing_is_assumed() -> None:
    assert "box 4 of each Form 1099-R" in _said(_line(_model((20000, "7", 20000), asked=True), WITHHELD))


@pytest.mark.parametrize("code", ["1", "7"])
def test_one_form_entered_twice_stops_instead_of_counting_twice(code: str) -> None:
    model = _model((1000, code, 1000), twice=True, exception="no")
    for line in (TAXED, TOTAL, EXTRA):
        assert _line(model, line)["disposition"] == "blocked", line
    assert "also entered as a form for an IRA" in _said(_line(model, TAXED))


def test_a_few_cents_not_taxed_still_show_everything_paid() -> None:
    model = _model((1000.49, "7", 1000.01))
    assert _value(model, ALL_PAID) == _value(model, TAXED) == 1000


def test_money_paid_out_counts_against_the_savers_credit_taxed_or_not() -> None:
    """Form 8880, line 4, leaves out rollovers, not money that was already taxed."""
    credit, asks = "schedule3.line-4", "How much did you take out of retirement plans"
    saver: dict[str, Any] = {"wages": 30000, "put_in": 1000}
    assert _value(_model(**saver), credit) > 0
    for paid in ((1000, "7", 0), (1000, "7", 1000)):
        assert asks in _said(_line(_model(paid, **saver), credit))
    for moved in ((1000, "G", 0), (1000, "G", 1000)):
        assert _value(_model(moved, **saver), credit) is not None
    assert _value(_model((1000, "7", 0), taken_out=1000, **saver), credit) == 0
