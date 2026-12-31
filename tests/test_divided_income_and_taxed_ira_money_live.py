"""Income spouses divide under community property law, and IRA money already taxed. Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_statements_that_matter_live import _line
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import Return, _wages

pytestmark = pytest.mark.live

DIVIDED, TAXED, PUT_IN = "income.divided-under-community-property-law", "ira.already-taxed-money", "ira.taxpayer-contributions"
NOTHING_TO_DIVIDE = "You have no income to divide with a spouse under community property law."
NONE_TAXED = "None of the money in your traditional, SEP or SIMPLE IRAs, or your spouse's on a joint return, was already taxed"
INCOME, IRA = "form1040.line-9", "form1040.line-4b"


def _model(status: str = "single", *, withdrawn: int = 0, **answers: Any) -> dict[str, Any]:
    r = Return()
    _wages(r, 60000, 0)
    if withdrawn:
        keys = {"payer": r.entity("ira", "ira-payer", "Demo IRA"), "statement": r.entity("1099r", "1099r-statement", "Demo 1099-R")}
        for fact, value in (("ira-box2a-taxable-amount", withdrawn), ("ira-sep-simple-checkbox", True),
                            ("distribution-code", "7"), ("box2b-not-determined", False)):
            r.answer("f1099r." + fact, value, keys)
        r.member("f1099r.ira-fully-taxable", "f1099r.ira-box1-taxable-distribution", keys, withdrawn)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    r.answer("birth-date.taxpayer", "1985-06-15")
    if status == "married_filing_jointly":
        r.answer("birth-date.spouse", "1985-06-15")
    for fact, value in answers.items():
        r.answer({"divided": DIVIDED, "taxed": TAXED, "put_in": PUT_IN}[fact], value)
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


def test_only_a_return_that_could_have_a_spouse_to_divide_with_mentions_it() -> None:
    assert NOTHING_TO_DIVIDE in str(_model("head_of_household")["assumptionTree"])
    for status in ("single", "married_filing_jointly", "qualifying_surviving_spouse"):
        model = _model(status, divided="yes")
        assert _line(model, INCOME)["value"] == 60000 and NOTHING_TO_DIVIDE not in str(model["assumptionTree"])


def test_a_withdrawal_states_that_none_of_the_money_was_already_taxed() -> None:
    model = _model(withdrawn=5000)
    assert _line(model, IRA)["value"] == 5000 and NONE_TAXED in str(model["assumptionTree"])
    assert NONE_TAXED not in str(_model()["assumptionTree"])
    held = _line(_model(withdrawn=5000, taxed="yes"), IRA)
    assert held["disposition"] == "blocked" and "Form 8606" in _said(held)
    assert _line(_model(taxed="yes"), IRA)["value"] == 0


def test_money_put_in_the_same_year_makes_it_a_question() -> None:
    asked = _line(_model(withdrawn=5000, put_in=1000), IRA)
    assert asked["disposition"] == "blocked" and "already paid tax on" in _said(asked)
    assert _line(_model(withdrawn=5000, put_in=1000, taxed="no"), IRA)["value"] == 5000
