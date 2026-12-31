"""A return rests only on what can change it. Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_answers_disagree_live import _return
from tests.test_foreign_tax_live import _model as _foreign
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P

pytestmark = pytest.mark.live

NO_EXCLUSION = "ctc.no-puerto-rico-or-4563-exclusion"
NO_FORM_2555 = "ctc.sch8812.no-form-2555-line45-or-line50-amount"
CREDIT, TOTAL_INCOME = "form1040.line-19", "form1040.line-9"
ABOUT_THE_LIMIT = ("No Puerto Rico income is excluded and Form 4563 line 15 has no amount.", "Form 2555 lines 45 and 50 have no amount")
LEFT_OUT_ABROAD = "income earned abroad and left out on Form 2555"


def _model(*answers: tuple[str, Any], child: bool = False, wages: int = 90000) -> dict[str, Any]:
    saved = ro.run_saved(ro.materialize(_return(answers, child_listed=child, wages=wages).person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: dict[str, Any] = saved["model"]
    return model


def _line(model: dict[str, Any], line: str) -> dict[str, Any]:
    [found] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + line]
    return dict(found)


def test_the_limit_on_the_child_tax_credit_matters_only_with_a_credit() -> None:
    alone, parent = _model(), _model(child=True)
    assert _line(alone, CREDIT)["value"] == 0 and _line(parent, CREDIT)["value"] == 2200
    for statement in ABOUT_THE_LIMIT:
        assert statement not in str(alone["assumptionTree"]) and statement in str(parent["assumptionTree"])


def test_puerto_rico_income_holds_only_a_return_with_a_credit() -> None:
    assert _line(_model((NO_EXCLUSION, "no")), CREDIT)["value"] == 0
    held = _line(_model((NO_EXCLUSION, "no"), child=True), CREDIT)
    assert held["disposition"] == "blocked" and "excluded Puerto Rico income" in str(held["reasons"])


def test_income_earned_abroad_matters_to_everyone_and_the_statement_says_so() -> None:
    assert LEFT_OUT_ABROAD in str(_model()["assumptionTree"])
    assert _line(_model((NO_FORM_2555, "no")), TOTAL_INCOME)["disposition"] == "blocked"


def test_the_limit_still_reduces_the_credit() -> None:
    assert _line(_model(child=True, wages=210000), CREDIT)["value"] == 1700


def test_claiming_the_foreign_tax_is_a_choice_only_when_there_is_some() -> None:
    choice = "You claim the foreign tax on your Forms 1099-DIV and 1099-INT as a credit"
    assert choice not in str(_foreign()["assumptionTree"])
    assert choice in str(_foreign(interest=50)["assumptionTree"])
