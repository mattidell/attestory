"""A Form 1099-R for an IRA, recorded the way payers fill it in. Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_divided_income_and_taxed_ira_money_live import _said
from tests.test_statements_that_matter_live import _line
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import Return, _wages

pytestmark = pytest.mark.live

IRA, EXTRA, TAXES, AGI = "form1040.line-4b", "schedule2.line-8", "schedule2.line-21", "form1040.line-11a"
ALL_TAXED = "All the money you took out of an IRA is taxed"
Form = tuple[int, str | None, int | None]


def _model(*forms: Form, asked: bool = False, **answers: Any) -> dict[str, Any]:
    """Wages of $60,000 and one Form 1099-R for each (box 1, code in box 7, box 2a)."""
    r = Return()
    _wages(r, 60000, 0)
    for i, (box1, code, box2a) in enumerate(forms):
        keys = {"payer": r.entity(f"ira-{i}", "ira-payer", f"Demo IRA {i}"),
                "statement": r.entity(f"1099r-{i}", "1099r-statement", f"Demo 1099-R {i}")}
        if code is not None:
            r.answer("f1099r.distribution-code", code, keys)
        if box2a is not None:
            r.answer("f1099r.ira-box2a-taxable-amount", box2a, keys)
        r.member("f1099r.ira-fully-taxable", "f1099r.ira-box1-taxable-distribution", keys, box1)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    if asked:
        r.answer("posture.ordinary-defaults", {"default": "off", "overrides": []})
    for fact, value in answers.items():
        r.answer({"part": "ira.withdrawal-not-all-taxed", "exception": "ira.early-withdrawal-exception",
                  "basis": "ira.already-taxed-money"}[fact], value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: dict[str, Any] = saved["model"]
    return model


@pytest.mark.parametrize("code", ["2", "3", "4", "7"])
@pytest.mark.parametrize("box2a", [None, 5000], ids=["blank-2a", "same-2a"])
def test_the_ordinary_form_is_taxed_in_full(code: str, box2a: int | None) -> None:
    model = _model((5000, code, box2a))
    assert _line(model, IRA)["value"] == 5000 and _line(model, AGI)["value"] == 65000
    assert _line(model, EXTRA)["value"] == 0 and ALL_TAXED in str(model["assumptionTree"])


def test_nothing_is_said_about_withdrawals_with_none_recorded() -> None:
    model = _model()
    assert _line(model, IRA)["value"] == _line(model, EXTRA)["value"] == 0
    assert ALL_TAXED not in str(model["assumptionTree"])


@pytest.mark.parametrize(("form", "asks"), [
    ((5000, None, None), "Which code is in box 7"), ((5000, "other", None), "Which code is in box 7"),
    ((5000, "7", 1000), "Box 2a of this Form 1099-R is not the same as box 1"),
], ids=["no-code", "another-code", "box-2a-differs"])
def test_a_form_that_leaves_the_taxed_part_open_asks_about_it(form: Form, asks: str) -> None:
    for forms in ((form,), ((2000, "7", None), form)):
        held = _line(_model(*forms), IRA)
        assert held["disposition"] == "blocked" and asks in _said(held)


def test_part_of_a_withdrawal_that_is_not_taxed_holds_the_line() -> None:
    held = _line(_model((5000, "7", None), part="yes"), IRA)
    assert held["disposition"] == "blocked" and "only the taxed part on line 4b" in _said(held)
    assert "within 60 days" in _said(_line(_model((5000, "7", None), asked=True, basis="no"), IRA))


def test_an_early_withdrawal_is_taxed_extra_once_no_exception_applies() -> None:
    early = (5000, "1", None)
    asked = _model(early)
    assert _line(asked, IRA)["value"] == 5000
    for line in (EXTRA, TAXES):
        assert "Does an exception cover any of it" in _said(_line(asked, line))
    owed = _model(early, (2000, "7", None), exception="no")
    assert _line(owed, EXTRA)["value"] == _line(owed, TAXES)["value"] == 500 and _line(owed, IRA)["value"] == 7000
    assert "Form 5329" in _said(_line(_model(early, exception="yes"), EXTRA))
    assert _line(_model(early, (1000, "S", None), exception="no"), EXTRA)["value"] == 750


def test_the_extra_tax_waits_for_what_is_taxed() -> None:
    held = _model((5000, "1", None), exception="no", part="yes")
    assert _line(held, EXTRA)["disposition"] == _line(held, TAXES)["disposition"] == "blocked"
