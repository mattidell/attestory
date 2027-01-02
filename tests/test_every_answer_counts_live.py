"""Each answer a return asks for changes a line or stops one, in the situation it is about.

A question whose answer changes nothing is either asked for no reason or, worse, heard and
ignored: "yes, I had a taxable pension" once changed nothing without social security benefits.
Reading the rules doesn't show that, because a rule can name a fact and never reach it, so
this answers each question on a return.

The ordinary situation is a single filer with $48,000 of wages and everything assumed. A
question that matters only in another one names it in ``SITUATIONS``. A new question whose
answer changes nothing in the ordinary situation fails until it is added there.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import cache
from typing import Any

import pytest

from tests import core_v1
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

Json = dict[str, Any]
Recorder = Callable[[Return], None]
JOINT, SEPARATE, HEAD = "married_filing_jointly", "married_filing_separately", "head_of_household"


# What a situation can record besides the wages of the person who files.


def _said(**answers: Any) -> Recorder:
    """Plain answers: ``ira__taxpayer_contributions`` is ``ira.taxpayer-contributions``."""
    def record(r: Return) -> None:
        for name, value in answers.items():
            r.answer(name.replace("__", ".").replace("_", "-"), value)
    return record


def _children(r: Return) -> None:
    for index, born in enumerate(("2015-06-15", "2018-06-15")):
        keys = {"child": r.entity(f"child-{index}", "eic-child", f"Demo child {index}")}
        r.member("eic.child-roster", "eic.child.relationship", keys, "yes")
        r.answer("birth-date.child", born, keys)


def _w2(r: Return, name: str, wages: int, withheld: int, **boxes: int) -> None:
    keys = {"employer": r.entity(f"employer-{name}", "employer", f"Demo employer {name}"),
            "w2-slip": r.entity(f"w2-{name}", "w2-slip", f"Demo W-2 {name}")}
    r.member("w2", "w2.box1-wages", keys, wages)
    r.member("w2-box2", "w2.box2-withholding", keys, withheld)
    for box, amount in boxes.items():
        number, fact = {"medicare_wages": ("5", "medicare-wages"), "medicare_tax": ("6", "medicare"),
                        "care": ("10", "dependent-care-benefits"),
                        "social_security": ("4", "social-security")}[box]
        r.member(f"w2-box{number}", f"w2.box{number}-{fact}", keys, amount)


def _interest(**boxes: int) -> Recorder:
    facts = {"taxable": ("b1", "box1-interest"), "foreign_tax": ("b6", "box6-foreign-tax"),
             "exempt": ("b8", "box8-tax-exempt-interest"), "private": ("b9", "box9-private-activity-bond-interest")}

    def record(r: Return) -> None:
        keys = {"payer": r.entity("bank", "interest-payer", "Demo bank"),
                "statement": r.entity("1099int", "1099int-statement", "Demo 1099-INT")}
        for box, amount in boxes.items():
            family, fact = facts[box]
            r.member(f"f1099int.{family}", f"f1099int.{fact}", keys, amount)
    return record


def _reit_dividends(r: Return) -> None:
    keys = {"payer": r.entity("fund", "dividend-payer", "Demo fund"),
            "statement": r.entity("1099div", "1099div-statement", "Demo 1099-DIV")}
    r.member("f1099div.1a", "f1099div.box1a-ordinary", keys, 5000)
    r.member("f1099div.5", "f1099div.box5-section-199a-dividends", keys, 4000)


def _ira_withdrawal(code: str) -> Recorder:
    def record(r: Return) -> None:
        keys = {"payer": r.entity("ira", "ira-payer", "Demo IRA"),
                "statement": r.entity("1099r", "1099r-statement", "Demo 1099-R")}
        r.answer("f1099r.distribution-code", code, keys)
        r.member("f1099r.ira-fully-taxable", "f1099r.ira-box1-taxable-distribution", keys, 3000)
    return record


def _benefits(r: Return) -> None:
    r.member("ssa1099.benefits", "ssa1099.box5-net-benefits",
             {"statement": r.entity("ssa", "ssa1099-statement", "Demo SSA-1099")}, 20000)


def _student(r: Return) -> None:
    keys = {"student": r.entity("student", "college-student", "Demo student")}
    r.member("form8863.student-roster", "form8863.student.tuition", keys, 4000)
    r.answer("form8863.student.scholarships", 0, keys)
    r.answer("form8863.student.in-first-four-years", "yes", keys)


def _student_loan(r: Return) -> None:
    keys = {"lender": r.entity("lender", "student-loan-lender", "Demo lender"),
            "statement": r.entity("1098e", "1098e-statement", "Demo 1098-E")}
    r.member("f1098e.1", "f1098e.box1-student-loan-interest", keys, 900)


def _state_tax(r: Return) -> None:
    keys = {"deduction": r.entity("deduction", "itemized-deduction", "Demo state tax")}
    r.member("schedule-a.items", "schedule-a.item.amount", keys, 30000)
    r.answer("schedule-a.item.kind", "state-income-tax", keys)


def _winnings(r: Return) -> None:
    r.member("w2g.b1", "w2g.box1-winnings", {"payer": r.entity("casino", "gambling-payer", "Demo casino"),
             "statement": r.entity("w2g", "w2g-statement", "Demo W-2G")}, 2000)


NO_FOREIGN_ACCOUNT = _said(scheduleb__foreign_account="no", scheduleb__foreign_trust="no")
def _rolled_over(r: Return) -> None:
    _ira_withdrawal("7")(r)
    keys = {"payer": "demo.stage3.ira", "statement": "demo.stage3.1099r"}
    r.answer("f1099r.rolled-over", 3000, keys)
    r.answer("f1099r.given-to-charity", 0, keys)


def _gift(r: Return) -> None:
    r.answer("f1099r.given-to-charity", 3000, {"payer": "demo.stage3.ira", "statement": "demo.stage3.1099r"})


EARLY = (_ira_withdrawal("1"), _said(ira__already_taxed_money="no", ira__early_withdrawal_exception="no"))
CARE = _said(form2441__expenses=2000)


def _situation(status: str = "single", wages: int = 48000, *records: Recorder, born: str | None = "1985-06-15",
               spouse_born: str | None = "1985-06-15") -> Callable[[], Return]:
    def build() -> Return:
        r = Return()
        if wages >= 200000:
            _w2(r, "0", wages, 5000, medicare_wages=wages, medicare_tax=4000)
        elif wages:
            _w2(r, "0", wages, 5000)
        r.answer("rounding.convention", "half_up", prefix="")
        r.answer("filing-status", status)
        if born:
            r.answer("birth-date.taxpayer", born)
        if spouse_born and status == JOINT:
            r.answer("birth-date.spouse", spouse_born)
        if status == SEPARATE:
            r.answer("income.divided-under-community-property-law", "no")
            r.answer("standard-deduction.spouse-itemizes", "no")
        for record in records:
            record(r)
        return r
    return build


ORDINARY = _situation()
COUPLE = _situation(JOINT)
LOW_WAGES = _situation("single", 18000)
LOW_WAGES_WITH_CHILDREN = _situation("single", 18000, _children)
COUPLE_WITH_CHILDREN = _situation(JOINT, 48000, _children)
HEAD_WITH_CHILDREN = _situation(HEAD, 48000, _children)
APART = _situation(SEPARATE)
BENEFITS = _situation("single", 48000, _benefits)
WITHDRAWAL = _situation("single", 48000, *EARLY)
FOREIGN_TAX = _situation("single", 48000, _interest(taxable=1200, foreign_tax=200), _said(direct_ftc__election="yes"))
YOUNG_STUDENT = _situation("single", 30000, _student, _said(
    form8863__full_time_student="yes", form8863__earned_half_of_support="no"), born="2004-06-15")
SAVERS = _situation(JOINT, 48000, _said(form8880__taxpayer_contributions=1500, form8880__spouse_contributions=1500))

# The situation a question is about, when its answer changes nothing in the ordinary one.
SITUATIONS: dict[str, Callable[[], Return]] = {
    **dict.fromkeys(("birth-date.spouse", "ira.spouse-contributions", "spouse-blind",
                     "form8880.spouse-contributions", "form8880.spouse-not-student"), COUPLE),
    "eic.main-home-in-us": LOW_WAGES,
    # Asked only without the date of birth, which answers them and would disagree.
    "taxpayer-over-65": _situation(born=None), "spouse-over-65": _situation(JOINT, spouse_born=None),
    "eic.age-25-under-65": _situation("single", 18000, born=None),
    **dict.fromkeys(("ctc.denied-before", "eic.no-unsupported-situations", "eic.not-nonresident-alien",
                     "eic.not-qualifying-child-of-another", "eic.taxpayer-valid-ssn", "odc.taxpayer-tin",
                     "form8880.taxpayer-contributions", "senior-deduction.taxpayer-valid-ssn",
                     "standard-deduction.can-be-claimed-as-dependent"), LOW_WAGES_WITH_CHILDREN),
    **dict.fromkeys(("eic.spouse-valid-ssn", "odc.spouse-tin", "senior-deduction.spouse-valid-ssn"), COUPLE_WITH_CHILDREN),
    **dict.fromkeys(("eic.married-taxpayer", "eic.separated-spouse", "hoh.tests-met"), HEAD_WITH_CHILDREN),
    **dict.fromkeys(("standard-deduction.spouse-itemizes", "standard-deduction.spouse-separate-condition"), APART),
    "mfs-lived-apart-all-year": _situation(SEPARATE, 48000, _benefits),
    "qss.tests-met": _situation("qualifying_surviving_spouse", 48000, _children),
    **dict.fromkeys(("ss-benefits-scope.no-excluded-adoption-benefits", "ss-benefits-scope.no-form-8815"), BENEFITS),
    **dict.fromkeys(("ira.already-taxed-money", "ira.early-withdrawal-exception", "ira.withdrawal-not-all-taxed"), WITHDRAWAL),
    "retirement.left-out-for-another-reason": _situation("single", 48000, _rolled_over),
    "ira.deducted-since-seventy-and-a-half": _situation(
        "single", 48000, _ira_withdrawal("Y7"), _gift, _said(retirement__left_out_for_another_reason="no"), born="1950-06-15"),
    "ira.other-pay": _situation("single", 4000, _said(ira__taxpayer_contributions=7000)),
    "ira.taxpayer-covered-at-work": _situation("single", 260000, _said(ira__taxpayer_contributions=5000)),
    "ira.spouse-covered-at-work": _situation(JOINT, 260000, _said(ira__spouse_contributions=5000)),
    "ira.undeducted-money-outside-withdrawals": _situation("single", 260000, _ira_withdrawal("7"), _said(
        ira__taxpayer_contributions=5000, ira__taxpayer_covered_at_work="yes", ira__already_taxed_money="no")),
    **dict.fromkeys(("direct-ftc.election", "direct-ftc-scope.all-foreign-income-on-1099div",
                     "direct-ftc-scope.country-recognized-non-terrorism", "direct-ftc-scope.holding-period-16-day-met",
                     "direct-ftc-scope.no-refund-rebate-subsidy"), FOREIGN_TAX),
    "scheduleb.fincen-form-114-required": _situation(
        "single", 48000, _said(scheduleb__foreign_account="yes", scheduleb__foreign_trust="no")),
    "tax-exempt-interest.bond-premium": _situation("single", 48000, _interest(exempt=3000)),
    "form6251.premium-on-private-activity-bonds": _situation(
        "single", 260000, _interest(taxable=4000, exempt=3000, private=2000), _said(tax_exempt_interest__bond_premium=1000)),
    "form8960.deductions": _situation("single", 260000, _interest(taxable=9000), _state_tax, NO_FOREIGN_ACCOUNT,
                                      _said(payments__estimated_and_prior_year_applied=9000)),
    "form8995.loss-carryforward": _situation("single", 48000, _reit_dividends, NO_FOREIGN_ACCOUNT),
    "form2441.benefits-not-used": _situation(
        HEAD, 0, _children, lambda r: _w2(r, "care", 48000, 5000, care=6000), _said(form2441__expenses=1000)),
    "form2441.benefits-carried-in": _situation("single", 48000, _children, CARE),
    "form2441.others-unable-to-care": _situation("single", 48000, CARE),
    "form2441.other-earnings": _situation(JOINT, 48000, _children, CARE, _said(form2441__benefits_carried_in=3000)),
    "form2441.higher-earner-other-earnings": _situation(
        JOINT, 1000, _children, CARE, _interest(taxable=60000), NO_FOREIGN_ACCOUNT, _said(form2441__other_earnings=9000)),
    "form8863.american-opportunity-denied-before": _situation("single", 48000, _student),
    "form8863.earned-half-of-support": _situation(
        "single", 30000, _student, _said(form8863__full_time_student="yes"), born="2004-06-15"),
    "form8863.no-living-parent": YOUNG_STUDENT,
    **dict.fromkeys(("form8880.distributions", "form8880.taxpayer-distributions-apart",
                     "form8880.spouse-distributions-apart"), SAVERS),
    "form8880.taxpayer-not-student": LOW_WAGES_WITH_CHILDREN,
    "line38-scope.no-estimated-tax-penalty": _situation(
        "single", 260000, _said(payments__estimated_and_prior_year_applied=0)),
    "schedule1a.qualified-tips-confirmed": _situation("single", 18000, _said(schedule1a__qualified_tips=30000)),
    "schedule1a.qualified-overtime-confirmed": _situation("single", 18000, _said(schedule1a__qualified_overtime=12000)),
    "sli-scope.legally-obligated-for-interest": _situation("single", 48000, _student_loan),
    "w2.box3-within-social-security-limit": _situation("single", 170000, lambda r: _w2(r, "second", 1000, 0)),
}
# Two values that change something, for a fact that isn't yes or no. An amount is $0 and $3,000 otherwise.
VALUES: dict[str, tuple[Any, Any]] = {
    "filing-status": ("single", HEAD),
    "birth-date.taxpayer": ("1950-06-15", "1985-06-15"), "birth-date.spouse": ("1950-06-15", "1985-06-15"),
    "form2441.others-unable-to-care": (0, 1), "ira.other-pay": (0, 5000),
    "f1099b.no-sale-box4-present": ("yes", "no"),
    "schedule1a.qualified-tips-confirmed": (5, 30000), "schedule1a.qualified-overtime-confirmed": (5, 12000),
}
CHANGES_NO_LINE = {
    "rounding.convention": "It has one answer, which confirms how this return rounds.",
    "scheduleb.7b-country": "Schedule B prints it, and no line depends on it.",
}

# "Have you recorded every one?": the situation a no is about, when it stops nothing in the ordinary one.
LISTS: dict[str, Callable[[], Return]] = {
    "f1099int.b9": _situation("single", 260000, _interest(taxable=1000, exempt=3000, private=2000), NO_FOREIGN_ACCOUNT),
    "gambling.losses": _situation("single", 48000, _winnings, _state_tax),
    "w2-box12": LOW_WAGES_WITH_CHILDREN,
    "w2-box4": _situation("single", 0, lambda r: _w2(r, "first", 170000, 5000, social_security=10540),
                          lambda r: _w2(r, "second", 30000, 0, social_security=1860)),
    # Asked only once something was sold.
    **dict.fromkeys(("f1099b.covered-lt", "f1099b.covered-st"),
                    _situation("single", 48000, _said(exception1__only_box2a_capital_gains="no"))),
    "w2-box5": _situation("single", 260000), "w2-box6": _situation("single", 260000),
}
NO_LIST_STOPS = {
    # Planned in docs/plans/logic-paper-test.md.
    "scheduleb.adjustment.nominee": "Line 2b reads the amounts on record and not whether that is all of them.",
}


@cache
def _bodies() -> list[Json]:
    members = {(m["id"], m["version"]) for m in core_v1.package()["members"]}
    bodies = (json.loads(path.read_text(encoding="utf-8")) for path in core_v1.CONTENT.glob("*.json"))
    return [b for b in bodies if isinstance(b, dict) and (b.get("id"), b.get("version")) in members]


@cache
def _questions() -> dict[str, Json]:
    """Each fact about the whole return that a question asks for."""
    facts = {fact["id"]: fact for body in _bodies() for fact in body.get("fact_types", ())}
    asked = {b["fact_type"]["id"] for b in _bodies() if b.get("schema") == "input-question.v1"}
    return {fact.removeprefix(P): facts[fact] for fact in sorted(asked)
            if fact in facts and [key["name"] for key in facts[fact]["identity_keys"]] in (["tax-year"], [])}


def _values(name: str) -> tuple[Any, Any]:
    schema = _questions()[name]["value_schema"]
    if name in VALUES:
        return VALUES[name]
    if "yes" in schema.get("enum", ()):
        return "yes", "no"
    return (True, False) if schema.get("type") == "boolean" else (0, 3000)


def _lines(r: Return) -> Json:
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    shown = [(x["field"]["id"], x["resolved"]) for x in saved["model"]["sections"]]
    shown += [(x["id"], x["resolved"]) for x in saved["model"]["attachments"]]
    return {line.removeprefix(P): (x["disposition"], x.get("value"), [reason["sentence"] for reason in x.get("reasons", ())])
            for line, x in shown}


def _answered(name: str, value: Any, situation: Callable[[], Return]) -> Json:
    r = situation()
    r.answer(name, value)
    return _lines(r)


@pytest.mark.parametrize("name", [name for name in _questions() if name not in CHANGES_NO_LINE])
def test_each_answer_changes_or_stops_a_line(name: str) -> None:
    situation = SITUATIONS.get(name, ORDINARY)
    # The figure, or whether there is one. Another reason for the same wait is not a change.
    one, other = ({line: shown[:2] for line, shown in _answered(name, value, situation).items()} for value in _values(name))
    assert one != other, (
        f"{name}: {_values(name)} give the same return. Add the situation it is about to SITUATIONS, or drop it.")


@cache
def _lists() -> dict[str, str]:
    """Each family of forms or entries a question asks whether every one of is recorded, and the fact that answers it."""
    return {m["family"]["id"].removeprefix(P): m["closure_fact_type"]["id"].removeprefix(P) for m in _bodies()
            if m.get("schema") == "source-closure-mapping.v1" and "family" in m and m.get("closure_question")}


def _list_said(family: str, every: bool, situation: Callable[[], Return]) -> Json:
    r = situation()
    recorded = r._horizons.get(family)
    horizon = r._open(family) if recorded is None else f"demo.stage3.{family}.h{recorded}"
    r.answer(_lists()[family], every, {"family-horizon": horizon})
    return _lines(r)


@pytest.mark.parametrize("family", [family for family in sorted(_lists()) if family not in NO_LIST_STOPS])
def test_an_unfinished_list_stops_a_line(family: str) -> None:
    situation = LISTS.get(family, ORDINARY)
    done, unfinished = _list_said(family, True, situation), _list_said(family, False, situation)
    # A schedule that waits doesn't say why yet (planned); each form line does.
    stopped = [line for line in done if unfinished[line][0] == "blocked" != done[line][0] and not line.startswith("rule.attachment.")]
    assert stopped and all(unfinished[line][2] for line in stopped), f"{family}: saying the list is unfinished stops nothing"


def test_every_listed_fact_is_still_asked_for() -> None:
    assert {*SITUATIONS, *VALUES, *CHANGES_NO_LINE} <= set(_questions())
    assert {*LISTS, *NO_LIST_STOPS} <= set(_lists())
