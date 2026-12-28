"""A box counts only on a form whose main amount is recorded; otherwise the form's income line asks for it.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

# The entity kinds that name each form, its boxes' families, the main amount and the line it goes on.
W2 = ({"employer": "employer", "w2-slip": "w2-slip"}, ("w2", "w2.box1-wages"), "form1040.line-1a", "A Form W-2 has another box")
INT = ({"payer": "interest-payer", "statement": "1099int-statement"}, ("f1099int.b1", "f1099int.box1-interest"),
       "form1040.line-2b", "A Form 1099-INT has another box")
OID = ({"payer": "interest-payer", "statement": "1099oid-statement"}, ("f1099oid.b1", "f1099oid.box1-interest-oid"),
       "form1040.line-2b", "A Form 1099-OID has another box")
DIV = ({"payer": "dividend-payer", "statement": "1099div-statement"}, ("f1099div.1a", "f1099div.box1a-ordinary"),
       "form1040.line-3b", "A Form 1099-DIV has another box")
UNEMPLOYMENT = ({"payer": "unemployment-payer", "statement": "1099g-statement"}, ("f1099g.1", "f1099g.box1-unemployment"),
                "schedule1.line-7", "A Form 1099-G has another box")
IRA = ({"payer": "ira-payer", "statement": "1099r-statement"},
       ("f1099r.ira-fully-taxable", "f1099r.ira-box1-taxable-distribution"), "form1040.line-4b", "A Form 1099-R for an IRA, SEP or SIMPLE has another box")
BENEFITS = ({"statement": "ssa1099-statement"}, ("ssa1099.benefits", "ssa1099.box5-net-benefits"), "form1040.line-6b",
            "A Form SSA-1099 has another box")
# What the record already asks for beside an amount on the same form.
BESIDE: dict[str, dict[str, Any]] = {
    "f1099r.ira-box1-taxable-distribution": {
        "f1099r.ira-box2a-taxable-amount": 1000, "f1099r.ira-sep-simple-checkbox": True, "f1099r.distribution-code": "7",
        "f1099r.box2b-not-determined": False},
    "ssa1099.box5-net-benefits": {
        "ssa1099.box3-benefits-paid": 1000, "ssa1099.box4-repayment": 0,
        "ssa1099.recipient": "taxpayer", "ssa1099.statement-kind": "ssa-1099", "ssa1099.lump-sum-election": False},
}
BOXES = [
    (W2, "w2-box2", "w2.box2-withholding"), (W2, "w2-box4", "w2.box4-social-security"),
    (W2, "w2-box5", "w2.box5-medicare-wages"), (W2, "w2-box6", "w2.box6-medicare"),
    (W2, "w2-box10", "w2.box10-dependent-care-benefits"), (W2, "w2-box12", "w2.box12-retirement-plan-pay"),
    (W2, "w2-box17", "w2.box17-state-and-local-tax"),
    (INT, "f1099int.b4", "f1099int.box4-withholding"), (INT, "f1099int.b2", "f1099int.box2-early-withdrawal-penalty"),
    (OID, "f1099oid.b3", "f1099oid.box3-early-withdrawal-penalty"),
    (DIV, "f1099div.b4", "f1099div.box4-withholding"),
    (UNEMPLOYMENT, "f1099g.b4", "f1099g.box4-withholding"), (IRA, "f1099r.box4", "f1099r.ira-box4-withholding"),
    (BENEFITS, "ssa1099.b6", "ssa1099.box6-voluntary-withholding"),
    (DIV, "f1099div.1b", "f1099div.box1b-qualified"), (DIV, "f1099div.5", "f1099div.box5-section-199a-dividends"),
    (DIV, "f1099div.13", "f1099div.box13-private-activity-bond-interest"),
    (INT, "f1099int.b6", "f1099int.box6-foreign-tax"),
    (INT, "f1099int.b9", "f1099int.box9-private-activity-bond-interest"),
]


def _lines(form: Any, *recorded: tuple[str, str, int], also: dict[str, int] | None = None) -> dict[str, Any]:
    """One Form W-2, and another form with only ``recorded``."""
    kinds = form[0]
    r = Return()
    job = {"employer": r.entity("job", "employer", "Demo job"), "w2-slip": r.entity("job-w2", "w2-slip", "Demo job W-2")}
    r.member("w2", "w2.box1-wages", job, 50000)
    r.member("w2-box2", "w2.box2-withholding", job, 5000)
    keys = {name: r.entity(f"other-{name}", kind, f"Demo other {name}") for name, kind in kinds.items()}
    for family, fact, value in recorded:
        for beside, answer in BESIDE.get(fact, {}).items():
            r.answer(beside, answer, keys)
        r.member(family, fact, keys, value)
    for fact, value in (also or {}).items():
        r.answer(fact, value, keys)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    return {s["field"]["id"].removeprefix(P): s["resolved"] for s in saved["model"]["sections"]}


@pytest.mark.parametrize(("form", "family", "box"), BOXES, ids=[box for _, _, box in BOXES])
def test_a_box_with_no_main_amount_holds_the_income_line(form: Any, family: str, box: str) -> None:
    _, main, line, asks = form
    lines = _lines(form, (family, box, 100))
    [reason] = lines[line]["reasons"]
    assert asks in reason["sentence"]
    assert lines["form1040.line-34"].get("value") is None
    assert _lines(form, (family, box, 100), (*main, 1000))[line].get("value") is not None


@pytest.mark.parametrize(("form", "family", "main", "box"), [
    (INT, "f1099int.b3", "f1099int.box3-interest", ("f1099int.b4", "f1099int.box4-withholding", 100)),
    (INT, "f1099int.b8", "f1099int.box8-tax-exempt-interest", ("f1099int.b4", "f1099int.box4-withholding", 100)),
    (DIV, "f1099div.2a", "f1099div.box2a-capital-gain-distribution", ("f1099div.1b", "f1099div.box1b-qualified", 0)),
])
def test_any_main_amount_of_the_form_will_do(form: Any, family: str, main: str, box: tuple[str, str, int]) -> None:
    assert _lines(form, box, (family, main, 1000))[form[2]].get("value") is not None


@pytest.mark.parametrize(("form", "facts"), [
    (IRA, {"f1099r.ira-box2a-taxable-amount": 1000}),
    (BENEFITS, {"ssa1099.box3-benefits-paid": 1000}), (BENEFITS, {"ssa1099.box4-repayment": 100}),
])
def test_an_amount_that_goes_with_the_main_one_is_not_left_alone(form: Any, facts: dict[str, int]) -> None:
    lines = _lines(form, also=facts)
    [reason] = lines[form[2]]["reasons"]
    assert form[3] in reason["sentence"]


def test_qualified_dividends_wait_for_ordinary_ones() -> None:
    lines = _lines(DIV, ("f1099div.1b", "f1099div.box1b-qualified", 100))
    assert lines["form1040.line-3a"].get("value") is None
