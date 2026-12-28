"""Foreign tax on Forms 1099-INT and 1099-DIV, and foreign tax that neither shows. Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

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
           status: str = "single") -> dict[str, Any]:
    """``interest`` is box 6 of a Form 1099-INT and ``dividends`` box 7 of a Form 1099-DIV."""
    r = Return()
    _wages(r, 60000, 5000)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    r.answer("birth-date.taxpayer", "1985-06-15")
    if status == JOINT:
        r.answer("birth-date.spouse", "1985-06-15")
    bank = {"payer": r.entity("bank", "interest-payer", "Demo bank"),
            "statement": r.entity("1099int", "1099int-statement", "Demo 1099-INT")}
    r.member("f1099int.b1", "f1099int.box1-interest", bank, 5000)
    if interest is not None:
        r.member("f1099int.b6", "f1099int.box6-foreign-tax", bank, interest)
    if dividends is not None:
        fund = {"payer": r.entity("fund", "dividend-payer", "Demo fund"),
                "statement": r.entity("1099div", "1099div-statement", "Demo 1099-DIV")}
        r.member("f1099div.1a", "f1099div.box1a-ordinary", fund, 5000)
        r.answer("f1099div.box8-country-companion", "FR", fund)
        r.member("f1099div.7", "f1099div.box7-foreign-tax-paid", fund, dividends)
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
