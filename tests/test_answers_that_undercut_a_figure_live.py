"""A figure isn't shown over an answer that undercuts it. Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_education_credits_live import _model as _college, _student
from tests.test_investment_sales_live import GAIN, PRIOR, _run
from tests.test_statements_that_matter_live import _line, _model

pytestmark = pytest.mark.live

CHILD, COLLEGE = "ctc.denied-before", "form8863.american-opportunity-denied-before"
CHILD_CREDIT, REFUNDED = "form1040.line-19", "form1040.line-29"
NEVER_DENIED = {CHILD: "Your child tax credit, additional child tax credit or credit for other dependents was never denied",
                COLLEGE: "Your American opportunity credit was never denied"}
NO_TERRITORY = "income-exclusions.no-excluded-puerto-rico-income"


def _said(resolved: dict[str, Any]) -> str:
    return " ".join(reason["sentence"] for reason in resolved.get("reasons", []))


def test_a_credit_denied_before_is_held_and_form_8862_explained() -> None:
    parent, student = _model(child=True), _college(60000, (_student(4000),))
    assert _line(parent, CHILD_CREDIT)["value"] == 2200 and _line(student, REFUNDED)["value"] == 1000
    assert NEVER_DENIED[CHILD] in str(parent["assumptionTree"]) and NEVER_DENIED[COLLEGE] in str(student["assumptionTree"])
    for held, line in ((_model((CHILD, "yes"), child=True), CHILD_CREDIT),
                       (_college(60000, (_student(4000),), {COLLEGE: "yes"}), REFUNDED)):
        assert _line(held, line)["disposition"] == "blocked"
        assert "Form 8862" in _said(_line(held, line)) and "10 years" in _said(_line(held, line))


def test_a_past_denial_matters_only_with_that_credit() -> None:
    alone = _model()
    assert not [statement for statement in NEVER_DENIED.values() if statement in str(alone["assumptionTree"])]
    assert _line(_model((CHILD, "yes")), CHILD_CREDIT)["value"] == 0
    assert _line(_model((COLLEGE, "yes"), child=True), CHILD_CREDIT)["value"] == 2200
    # Over the income limit there is no credit left to deny.
    assert _line(_model((CHILD, "yes"), child=True, wages=260000), CHILD_CREDIT)["value"] == 0


@pytest.mark.parametrize("fact", ["qualified-tips", "qualified-overtime", "vehicle-loan-interest"])
def test_excluded_territory_income_counts_against_the_newer_deductions(fact: str) -> None:
    amount = (f"schedule1a.{fact}", 3000)
    assert _line(_model(amount), "form1040.line-13b")["value"] == 3000
    held = _line(_model(amount, (NO_TERRITORY, "no")), "form1040.line-13b")
    assert held["disposition"] == "blocked" and "exclude income from Puerto Rico" in _said(held)


@pytest.mark.parametrize("kind", ["noncovered", "form8949", "form8949-code-b"])
def test_schedule_d_is_not_filled_in_over_a_sale_it_leaves_out(kind: str) -> None:
    carried = {"schedule-d-boundary.no-inbound-capital-loss-carryovers": "no", **PRIOR}
    assert "schedule-d" in _run(carried)["attached"]
    unhandled = {f"schedule-d-boundary.{kind}-in-class": "no"}
    assert "schedule-d" not in _run({**carried, **unhandled})["attached"]
    beside = _run(unhandled, ("f1099b.covered-lt", GAIN))
    assert "schedule-d" not in beside["attached"] and beside["form1040.line-7a"]["disposition"] == "blocked"
