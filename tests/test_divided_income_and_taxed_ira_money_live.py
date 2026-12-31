"""Income spouses divide under community property law, and IRA money already taxed. Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_statements_that_matter_live import _line
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import Return, _wages

pytestmark = pytest.mark.live

DIVIDED, TAXED, PUT_IN = "income.divided-under-community-property-law", "ira.already-taxed-money", "ira.taxpayer-contributions"
SPOUSE_PUT_IN = "ira.spouse-contributions"
NOTHING_TO_DIVIDE = "You have no income to divide with a spouse, a former spouse or a registered domestic partner"
NONE_TAXED = "None of the money in the IRAs you took money out of was already taxed"
OUTSIDE, COVERED = "ira.undeducted-money-outside-withdrawals", "ira.taxpayer-covered-at-work"
INCOME, IRA = "form1040.line-9", "form1040.line-4b"


def _model(status: str | None = "single", *, withdrawn: int = 0, wages: int = 60000, asked: bool = False, **answers: Any) -> dict[str, Any]:
    r = Return()
    _wages(r, wages, 0)
    if withdrawn:
        keys = {"payer": r.entity("ira", "ira-payer", "Demo IRA"), "statement": r.entity("1099r", "1099r-statement", "Demo 1099-R")}
        for fact, value in (("ira-box2a-taxable-amount", withdrawn), ("ira-sep-simple-checkbox", True),
                            ("distribution-code", "7"), ("box2b-not-determined", False)):
            r.answer("f1099r." + fact, value, keys)
        r.member("f1099r.ira-fully-taxable", "f1099r.ira-box1-taxable-distribution", keys, withdrawn)
    r.answer("rounding.convention", "half_up", prefix="")
    if status:
        r.answer("filing-status", status)
    if asked:
        r.answer("posture.ordinary-defaults", {"default": "off", "overrides": []})
    r.answer("birth-date.taxpayer", "1985-06-15")
    if status == "married_filing_jointly":
        r.answer("birth-date.spouse", "1985-06-15")
    for fact, value in answers.items():
        r.answer({"divided": DIVIDED, "taxed": TAXED, "put_in": PUT_IN, "spouse_put_in": SPOUSE_PUT_IN, "outside": OUTSIDE, "covered": COVERED}[fact], value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: dict[str, Any] = saved["model"]
    return model


def _said(resolved: dict[str, Any]) -> str:
    return " ".join(reason["sentence"] for reason in resolved.get("reasons", []))


def test_a_separate_return_asks_whether_income_is_divided() -> None:
    asked = _line(_model("married_filing_separately"), INCOME)
    assert asked["disposition"] == "blocked" and "California" in _said(asked)
    assert _line(_model("married_filing_separately", divided="no"), INCOME)["value"] == 60000


@pytest.mark.parametrize("status", ["married_filing_separately", "head_of_household"])
def test_divided_income_holds_the_return_and_says_why(status: str) -> None:
    held = _line(_model(status, divided="yes"), INCOME)
    assert held["disposition"] == "blocked" and "Form 8958" in _said(held)


def test_every_return_but_a_separate_one_says_that_none_is_divided() -> None:
    for status in ("single", "head_of_household", "qualifying_surviving_spouse", "married_filing_jointly"):
        model = _model(status)
        assert _line(model, INCOME)["value"] == 60000 and NOTHING_TO_DIVIDE in str(model["assumptionTree"])


@pytest.mark.parametrize("status", ["single", "married_filing_jointly"])
def test_income_can_be_divided_with_a_former_spouse(status: str) -> None:
    """After a divorce during the year, even for someone who then married again."""
    held = _line(_model(status, divided="yes"), INCOME)
    assert held["disposition"] == "blocked" and "still show the full amounts" in _said(held)


def test_a_withdrawal_states_that_none_of_the_money_was_already_taxed() -> None:
    model = _model(withdrawn=5000)
    assert _line(model, IRA)["value"] == 5000 and NONE_TAXED in str(model["assumptionTree"])
    assert NONE_TAXED not in str(_model()["assumptionTree"])
    held = _line(_model(withdrawn=5000, taxed="yes"), IRA)
    assert held["disposition"] == "blocked" and "Form 8606" in _said(held)
    assert _line(_model(taxed="yes"), IRA)["value"] == 0


def test_money_put_in_the_same_year_makes_it_a_question() -> None:
    asked = _line(_model(withdrawn=5000, put_in=1000), IRA)
    assert asked["disposition"] == "blocked" and "Before the 2025 withdrawals" in _said(asked)
    assert _line(_model(withdrawn=5000, put_in=1000, taxed="no"), IRA)["value"] == 5000


@pytest.mark.parametrize(("status", "asked"), [(None, False), ("single", True)], ids=["no-filing-status", "nothing-assumed"])
def test_an_answer_about_the_money_settles_the_withdrawal_by_itself(status: str | None, asked: bool) -> None:
    assert _line(_model(status, withdrawn=5000, taxed="no", asked=asked), IRA)["value"] == 5000


def test_money_put_in_and_not_deducted_contradicts_none_already_taxed() -> None:
    """Covered at work with $95,000, none of the $1,000 is deducted, so it was already taxed unless it went in later."""
    agi = "form1040.line-11a"
    given: dict[str, Any] = {"withdrawn": 5000, "wages": 95000, "put_in": 1000, "covered": "yes", "taxed": "no"}
    asked = _line(_model(**given), agi)
    assert asked["disposition"] == "blocked" and "Can all of that part be left out" in _said(asked)
    assert _line(_model(**given, outside="yes"), agi)["value"] == 100000
    assert "Change the answer" in _said(_line(_model(**given, outside="no"), agi))
    # With all of it deducted there is nothing to ask.
    assert _line(_model(**{**given, "wages": 60000, "covered": "no"}), agi)["value"] == 64000


def test_cents_put_in_do_not_contradict_the_rounded_deduction() -> None:
    model = _model(withdrawn=5000, put_in=1000.10, covered="no", taxed="no")
    assert _line(model, "schedule1.line-20")["value"] == 1000 and _line(model, "form1040.line-11a")["value"] == 64000


def test_what_a_spouse_put_in_counts_only_on_a_joint_return() -> None:
    """The answer can be left over from a change of filing status."""
    model = _model(withdrawn=5000, spouse_put_in=1000)
    assert _line(model, IRA)["value"] == 5000 and _line(model, "form1040.line-11a")["value"] == 65000
    assert _line(_model("married_filing_jointly", withdrawn=5000, spouse_put_in=1000), IRA)["disposition"] == "blocked"
    assert _line(_model(None, withdrawn=5000, spouse_put_in=0), IRA)["value"] == 5000
