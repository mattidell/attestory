"""A Form 1098 linked to its home loan always says what would settle its interest.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

AMOUNT = "f1098.interest-that-qualifies"
LOAN = {"mortgage.continuing-borrowing": "yes", "f1098.borrowing-year-ceiling": 395000, "mortgage.other-secured-home-debt": "no"}
STATEMENT = {
    "box3-origination-date": "2021-05-14", "box4-overpaid-refund": 0, "box5-mortgage-insurance": 0, "box6-points": 0,
    "box11-other": 0, "filing-unit-owns-home": "yes", "shared-main-home": "yes", "home-is-collateral": "yes",
    "paid-the-interest": "yes", "what-the-money-paid-for": "bought-the-home",
}
ONE, TWO = ((21400, 385000),), ((12000, 390000), (9400, 385000))
ASK_AMOUNT, ASK_BALANCE = "How much of the interest in box 1", "Enter the outstanding mortgage principal"
ASK_OTHER_DEBT = "Besides this borrowing, did you have debt"


def _line_12e(
    forms: tuple[tuple[int, int | None], ...], loan: dict[str, Any], amount: int | None = None, answers: dict[str, Any] | None = None,
) -> tuple[Any, list[tuple[Any, str]]]:
    """Line 12e and its reasons, with every form (interest, balance) linked to one loan."""
    r = Return()
    borrowing = {"borrowing": r.entity("loan", "mortgage-borrowing-reference", "Demo home loan")}
    for fact, value in loan.items():
        r.answer(fact, value, borrowing)
    for index, (interest, balance) in enumerate(forms):
        keys = {"payer": r.entity(f"lender-{index}", "mortgage-lender", f"Demo lender {index}"),
                "statement": r.entity(f"1098-{index}", "1098-statement", f"Demo 1098 {index}")}
        r.member("f1098", "f1098.box1-mortgage-interest", keys, interest)
        for name, value in (STATEMENT | (answers or {}) | ({} if balance is None else {"box2-outstanding-principal": balance})).items():
            r.answer("f1098." + name, value, keys)
        r.answer("f1098.borrowing-inclusion", "affirmed", {**keys, **borrowing})
        if amount is not None:
            r.answer(AMOUNT, amount, keys)
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    [found] = [s["resolved"] for s in saved["model"]["sections"] if s["field"]["id"] == P + "form1040.line-12e"]
    return found.get("value"), [(x.get("memberLabel"), x["sentence"]) for x in found.get("reasons", [])]


def _without(fact: str) -> dict[str, Any]:
    return {name: value for name, value in LOAN.items() if name != fact}


def test_a_loan_with_every_answer_needs_nothing_more() -> None:
    assert _line_12e(ONE, LOAN) == (21400, [])


@pytest.mark.parametrize("forms", [ONE, TWO])
@pytest.mark.parametrize("loan", [
    {}, _without("f1098.borrowing-year-ceiling"), _without("mortgage.continuing-borrowing"),
    LOAN | {"mortgage.other-secured-home-debt": "yes"}, LOAN | {"f1098.borrowing-year-ceiling": 300000},
])
def test_what_the_loan_cannot_settle_is_asked_about_each_form(forms: tuple[tuple[int, int], ...], loan: dict[str, Any]) -> None:
    value, reasons = _line_12e(forms, loan)
    assert value is None
    assert [form for form, _ in reasons] == [f"Demo 1098 {index}" for index in range(len(forms))]
    assert all(sentence.startswith(ASK_AMOUNT) for _, sentence in reasons)
    assert _line_12e(forms, loan, amount=9000) == (max(15750, 9000 * len(forms)), [])


def test_points_with_no_interest_yet_go_by_the_answers_about_the_loan() -> None:
    december = ((0, 385000),)
    assert _line_12e(december, LOAN, None, {"box6-points": 18000}) == (18000, [])
    [(form, sentence)] = _line_12e(december, LOAN, None, {"box6-points": 18000, "what-the-money-paid-for": "unrelated-personal-expense"})[1]
    assert form == "Demo 1098 0" and sentence.startswith("How much of the points in box 6")


def test_an_answer_the_loan_lacks_is_asked_for_first() -> None:
    [(about, sentence)] = _line_12e(ONE, _without("mortgage.other-secured-home-debt"))[1]
    assert about == "Demo home loan"
    assert sentence.startswith(ASK_OTHER_DEBT)


def test_a_blank_balance_is_asked_for() -> None:
    _, reasons = _line_12e(((12000, None), (9400, 385000)), LOAN)
    assert ("Demo 1098 0", ASK_BALANCE) in [(form, sentence[:len(ASK_BALANCE)]) for form, sentence in reasons]
