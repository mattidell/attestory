"""A figure isn't shown over an answer that undercuts it. Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_education_credits_live import _model as _college, _student
from tests.test_investment_sales_live import CORRECTED, GAIN, PRIOR, UNREPORTED, _run
from tests.test_statements_that_matter_live import _line, _model
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import Return, _wages

pytestmark = pytest.mark.live

CHILD, COLLEGE = "ctc.denied-before", "form8863.american-opportunity-denied-before"
CHILD_CREDIT, REFUNDED = "form1040.line-19", "form1040.line-29"
NEVER_DENIED = {CHILD: "The child tax credit, additional child tax credit or credit for other dependents was never reduced or denied",
                COLLEGE: "The American opportunity credit was never reduced or denied"}
OTHER_ADJUSTMENT = "schedule-d-boundary.sale-needs-other-adjustment"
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
        assert "Form 8862" in _said(_line(held, line)) and "10 years after it" in _said(_line(held, line))


def test_a_past_denial_matters_only_with_that_credit() -> None:
    alone = _model()
    assert not [statement for statement in NEVER_DENIED.values() if statement in str(alone["assumptionTree"])]
    assert _line(_model((CHILD, "yes")), CHILD_CREDIT)["value"] == 0
    assert _line(_model((COLLEGE, "yes"), child=True), CHILD_CREDIT)["value"] == 2200
    # Over the income limit there is no credit left to deny.
    assert _line(_model((CHILD, "yes"), child=True, wages=260000), CHILD_CREDIT)["value"] == 0


def test_a_past_denial_does_not_hold_a_credit_worth_nothing() -> None:
    # A grown child, no tax to reduce and nothing paid back.
    nothing = _college(10000, (), {CHILD: "yes"}, children=("2008-06-15",))
    assert [_line(nothing, line)["value"] for line in (CHILD_CREDIT, "form1040.line-28", "form1040.line-24")] == [0, 0, 0]
    # The American opportunity credit rounds to $0 at this income.
    rounded = _college(89999, (_student(4000),), {COLLEGE: "yes"})
    assert _line(rounded, REFUNDED)["value"] == _line(rounded, "schedule3.line-3")["value"] == 0


def test_a_past_denial_holds_only_the_part_of_the_college_credit_that_is_used() -> None:
    said = {COLLEGE: "yes"}
    against, total = "schedule3.line-3", "form1040.line-24"
    # No tax to reduce: only the part paid back waits.
    no_tax = _college(9000, (_student(4000),), said)
    assert _line(no_tax, REFUNDED)["disposition"] == "blocked"
    assert _line(no_tax, against)["value"] == _line(no_tax, total)["value"] == 0
    # Lifetime learning alone uses up the tax, so the other part changes nothing.
    learning = _college(17000, (_student(1), _student(4000, "no")), said)
    assert _line(learning, against)["value"] == _line(_college(17000, (_student(4000, "no"),)), against)["value"] > 0
    # With more tax left, both parts would come off it.
    assert _line(_college(60000, (_student(4000), _student(4000, "no")), said), against)["disposition"] == "blocked"


def test_the_part_paid_back_is_held_too() -> None:
    paid = _model(child=True, wages=20000)
    assert _line(paid, "form1040.line-28")["value"] > 0
    assert _line(_model((CHILD, "yes"), child=True, wages=20000), "form1040.line-28")["disposition"] == "blocked"


def test_excluded_territory_income_counts_against_the_education_credits() -> None:
    held = _line(_college(60000, (_student(4000),), {NO_TERRITORY: "no"}), REFUNDED)
    assert held["disposition"] == "blocked" and "exclude income from Puerto Rico" in _said(held)


@pytest.mark.parametrize("fact", ["qualified-tips", "qualified-overtime", "vehicle-loan-interest"])
def test_excluded_territory_income_counts_against_the_newer_deductions(fact: str) -> None:
    amount = (f"schedule1a.{fact}", 3000)
    assert _line(_model(amount), "form1040.line-13b")["value"] == 3000
    held = _line(_model(amount, (NO_TERRITORY, "no")), "form1040.line-13b")
    assert held["disposition"] == "blocked" and "exclude income from Puerto Rico" in _said(held)
    # Income alone has already used the deduction up, and more income can't bring it back.
    assert _line(_model(amount, (NO_TERRITORY, "no"), wages=260000), "form1040.line-13b")["value"] == 0


def test_schedule_d_is_not_filled_in_over_a_sale_it_leaves_out() -> None:
    carried = {"schedule-d-boundary.no-inbound-capital-loss-carryovers": "no", **PRIOR}
    assert "schedule-d" in _run(carried)["attached"]
    unhandled = {OTHER_ADJUSTMENT: "yes"}
    assert "schedule-d" not in _run({**carried, **unhandled})["attached"]
    beside = _run(unhandled, ("f1099b.covered-lt", GAIN))
    assert "schedule-d" not in beside["attached"] and beside["form1040.line-7a"]["disposition"] == "blocked"


def test_every_kind_of_sale_rests_on_one_answer_about_adjustments() -> None:
    """Whatever kinds are recorded together, "yes" holds them all and "no" settles them all."""
    sales = (("f1099b.code-b-lt", CORRECTED), ("f8949.no1099b-lt", UNREPORTED), ("f1099b.covered-lt", GAIN))
    settled = _run({OTHER_ADJUSTMENT: "no"}, *sales)
    assert settled["form1040.line-7a"]["value"] == 5500 and {"schedule-d", "f8949"} <= settled["attached"]
    held = _run({OTHER_ADJUSTMENT: "yes"}, *sales)
    assert held["form1040.line-7a"]["disposition"] == "blocked" and not {"schedule-d", "f8949"} & held["attached"]


WASHED = {**GAIN, "proceeds": 1000, "basis": 3000, "box_1g_wash_sale_adjustment": "yes", "box_1g_wash_sale_disallowed_amount": 500}


@pytest.mark.parametrize(("term", "line"), [("st", "schedule-d.line-1b"), ("lt", "schedule-d.line-8b")])
def test_a_wash_sale_is_a_form_8949_sale_like_the_others(term: str, line: str) -> None:
    sale = (f"f1099b.covered-w-{term}", {**WASHED, "long_term": "yes" if term == "lt" else "no"})
    assert _run({}, sale)[line]["value"] == -1500
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "capital-gains", "value": "off"}]},
           "schedule-d-boundary.no-form8949-sources": "yes"}
    for answers in ({OTHER_ADJUSTMENT: "yes"}, {"schedule-d-boundary.no-form8949-sources": "yes"}, off):
        held = _run(answers, sale)
        assert not {"schedule-d", "f8949"} & held["attached"]
        for blank in (line, "form1040.line-7a", "form1040.line-15", "form1040.line-16"):
            assert held[blank]["disposition"] == "blocked", (answers, blank)


def test_nothing_on_form_8949_does_not_ask_about_adjustments() -> None:
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "capital-gains", "value": "off"}]}}
    asked = {line: _run({**off, "schedule-d-boundary.no-form8949-sources": said}, ("f1099b.covered-lt", GAIN))["schedule-d.line-8a"]
             for line, said in (("none", "yes"), ("some", "no"))}
    assert asked["none"].get("value") == 3300 and asked["some"]["disposition"] == "blocked"


def test_form_8949_is_not_filled_in_over_a_sale_it_leaves_out() -> None:
    lines = _run({OTHER_ADJUSTMENT: "yes"}, ("f8949.no1099b-lt", UNREPORTED))
    assert not lines["attached"] & {"schedule-d", "f8949"}


def test_a_denied_college_credit_does_not_reduce_the_alternative_minimum_tax() -> None:
    """The credit comes off Form 1040, line 18, so tax that is all alternative minimum tax counts too."""
    def lines(denied: str) -> dict[str, dict[str, Any]]:
        r = Return()
        _wages(r, 15000, 0)
        bank = {"payer": r.entity("bank", "interest-payer", "Demo bank"),
                "statement": r.entity("1099int", "1099int-statement", "Demo 1099-INT")}
        r.member("f1099int.b8", "f1099int.box8-tax-exempt-interest", bank, 100000)
        r.answer("f1099int.box9-private-activity-bond-interest", 100000, bank)
        who = {"student": r.entity("student", "college-student", "Demo student")}
        r.member("form8863.student-roster", "form8863.student.tuition", who, 4000)
        r.answer("form8863.student.scholarships", 0, who)
        r.answer("form8863.student.in-first-four-years", "yes", who)
        for fact, value in (("filing-status", "single"), ("birth-date.taxpayer", "2008-06-15"), (COLLEGE, denied),
                            ("schedule1.taxable-scholarships", 0)):
            r.answer(fact, value)
        r.answer("rounding.convention", "half_up", prefix="")
        saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
        assert saved["outcome"] == "success", saved
        return {line: _line(saved["model"], line) for line in ("form1040.line-16", "form1040.line-17", "schedule3.line-3")}

    allowed, denied = lines("no"), lines("yes")
    assert allowed["form1040.line-16"]["value"] == 0 and allowed["form1040.line-17"]["value"] > 2500
    assert allowed["schedule3.line-3"]["value"] == 2500 and denied["schedule3.line-3"]["disposition"] == "blocked"
