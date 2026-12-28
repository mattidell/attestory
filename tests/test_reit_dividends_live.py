"""The deduction for REIT dividends (Form 1099-DIV box 5), on Form 1040 line 13a.

Synthetic ``demo.*`` returns only. A single person's standard deduction is $15,750.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

BOX5 = "f1099div.box5-section-199a-dividends"
LOSS = "form8995.loss-carryforward"
LEFT_OVER = "No loss from a publicly traded partnership or REIT dividends is left over"
Model = dict[str, Any]


def _model(wages: int, *forms: dict[str, int], answers: dict[str, Any] | None = None) -> Model:
    """A return with wages and one Form 1099-DIV for each of ``forms``, by box."""
    r = Return()
    _wages(r, wages, wages // 4)
    for n, boxes in enumerate(forms):
        keys = {"payer": r.entity(f"fund-{n}", "dividend-payer", f"Demo fund {n}"),
                "statement": r.entity(f"1099-{n}", "1099div-statement", f"Demo 1099-DIV {n}")}
        for box, fact in (("1a", "f1099div.box1a-ordinary"), ("1b", "f1099div.box1b-qualified"),
                          ("2a", "f1099div.box2a-capital-gain-distribution"), ("5", BOX5)):
            if box in boxes:
                r.member(f"f1099div.{box}", fact, keys, boxes[box])
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    for fact, value in (answers or {}).items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: Model = saved["model"]
    return model


def _lines(model: Model) -> dict[str, Any]:
    return {s["field"]["id"].removeprefix(P): s["resolved"] for s in model["sections"]}


def _assumed(model: Model) -> str:
    return " ".join(str(n.get("description")) for n in model["assumptionTree"]["nodes"].values() if n["assumed"])


def test_box_5_of_every_form_is_added_up_and_a_fifth_comes_off_taxable_income() -> None:
    before = _lines(_model(48000, {"1a": 1000}, {"1a": 500}))
    after = _lines(_model(48000, {"1a": 1000, "5": 400}, {"1a": 500, "5": 200}))
    assert before["form1040.line-13a"]["value"] == 0
    assert after["form1040.line-13a"]["value"] == 120
    assert before["form1040.line-15"]["value"] - after["form1040.line-15"]["value"] == 120


@pytest.mark.parametrize(("wages", "boxes", "deduction"), [
    (10750, {"1a": 6000}, 200),             # $1,000 of taxable income: a fifth of it, less than a fifth of box 5
    (10750, {"1a": 6000, "1b": 400}, 120),  # qualified dividends don't count toward the limit
    (10750, {"1a": 6000, "2a": 300}, 200),  # and neither do capital gain distributions
    (9000, {"1a": 6000}, 0),                # no taxable income
    (300000, {"1a": 6000}, 1000),           # past the income where Form 8995-A is used
])
def test_the_limit_is_a_fifth_of_taxable_income_less_capital_gain(
    wages: int, boxes: dict[str, int], deduction: int,
) -> None:
    lines = _lines(_model(wages, {**boxes, "5": 5000}))
    assert lines["form1040.line-13a"]["value"] == deduction


def test_a_blank_box_5_is_an_assumption_only_beside_a_form_1099_div() -> None:
    blank = "No Form 1099-DIV with box 5 left blank has an amount there."
    assert blank not in _assumed(_model(48000))
    assert blank in _assumed(_model(48000, {"1a": 1000}))
    assert blank in _assumed(_model(48000, {"1a": 1000, "5": 600}, {"1a": 500}))
    assert blank not in _assumed(_model(48000, {"1a": 1000, "5": 600}))


def test_nothing_is_assumed_about_forms_the_person_does_not_have() -> None:
    assumed = _assumed(_model(48000))
    for form, box in (("1099-DIV", 5), ("1099-DIV", 13), ("1099-INT", 9)):
        assert f"No Form {form} with box {box} left blank" not in assumed


def test_box_5_is_asked_about_the_form_that_leaves_it_blank_when_nothing_is_assumed() -> None:
    settings = {"posture.ordinary-defaults": {"default": "on", "overrides": [
        {"scope": "additional-deductions", "value": "off"}]}}
    lines = _lines(_model(48000, {"1a": 1000, "5": 600}, {"1a": 500}, answers=settings))
    assert lines["form1040.line-13a"]["disposition"] == "blocked"
    [reason] = lines["form1040.line-13a"]["reasons"]
    assert "box 5" in reason["sentence"]
    assert reason["statementLabel"]["statement"] == "Demo 1099-DIV 1"


@pytest.mark.parametrize(("left_over", "deduction"), [(0, 120), (200, 80), (600, 0), (900, 0)])
def test_a_loss_left_over_from_2024_comes_off_the_dividends_first(left_over: int, deduction: int) -> None:
    lines = _lines(_model(48000, {"1a": 1000, "5": 600}, answers={LOSS: left_over}))
    assert lines["form1040.line-13a"]["value"] == deduction


def test_the_loss_left_over_matters_only_beside_reit_dividends() -> None:
    assert LEFT_OVER not in _assumed(_model(48000, {"1a": 1000}))
    assert LEFT_OVER in _assumed(_model(48000, {"1a": 1000, "5": 600}))
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "additional-deductions", "value": "off"}]},
           **{f"schedule1a.{name}": 0 for name in ("qualified-tips", "qualified-overtime", "vehicle-loan-interest")}}
    lines = _lines(_model(48000, {"1a": 1000, "5": 600}, answers=off))
    [reason] = lines["form1040.line-13a"]["reasons"]
    assert reason["sentence"].startswith("What loss from REIT dividends or a publicly traded partnership is left over")
    assert _lines(_model(48000, {"1a": 1000, "5": 0}, answers=off))["form1040.line-13a"]["value"] == 0


@pytest.mark.parametrize(("fact", "says"), [
    ("no-sch1-line3-business", "self-employment"), ("no-sch1-line5-rental", "rental property"), ("no-sch1-line6-farm", "farm"),
])
def test_business_income_still_stops_the_line_and_says_so(fact: str, says: str) -> None:
    lines = _lines(_model(48000, {"1a": 1000, "5": 600}, answers={"schedule1-part1-scope." + fact: "no"}))
    assert lines["form1040.line-13a"].get("value") is None
    assert any(says in reason["sentence"] for reason in lines["form1040.line-14"]["reasons"])
