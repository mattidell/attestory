"""A return never stops without saying what it waits for: rounding, Schedule B, and the earned income credit.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

OFF = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "return-level-lines", "value": "off"}]}}
Model = dict[str, Any]


def _model(wages: int, answers: dict[str, Any], *, interest: int = 0, rounding: bool = True, child: bool = False,
           record: Callable[[Return], None] | None = None) -> Model:
    r = Return()
    keys = {"employer": r.entity("employer", "employer", "Demo employer"), "w2-slip": r.entity("w2", "w2-slip", "Demo W-2")}
    r.member("w2", "w2.box1-wages", keys, wages)
    r.member("w2-box2", "w2.box2-withholding", keys, wages // 5)
    if interest:
        r.member("f1099int.b1", "f1099int.box1-interest", {
            "payer": r.entity("bank", "interest-payer", "Demo bank"),
            "statement": r.entity("1099int", "1099int-statement", "Demo 1099-INT")}, interest)
    if child:
        who = {"child": r.entity("child", "eic-child", "Demo child")}
        r.member("eic.child-roster", "eic.child.relationship", who, "yes")
        r.answer("birth-date.child", "2015-06-15", who)
    if record:
        record(r)
    if rounding:
        r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    for fact, value in answers.items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: Model = saved["model"]
    return model


def _line(model: Model, line: str) -> dict[str, Any]:
    [found] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + line]
    return {"value": found.get("value"), "says": [reason["sentence"] for reason in found.get("reasons", ())]}


def _schedule_b(model: Model) -> tuple[str, list[str]]:
    [found] = [a["resolved"] for a in model["attachments"] if a["id"] == P + "rule.attachment.schedule-b"]
    return found["disposition"], [reason["sentence"].partition("?")[0] for reason in found.get("reasons", ())]


def test_rounding_is_assumed_on_record() -> None:
    model, stated = _model(50000, {}, rounding=False), _model(50000, {})
    assert _line(model, "form1040.line-34") == _line(stated, "form1040.line-34") != {"value": None, "says": []}
    assumed = {item["source"] for node in model["assumptionTree"]["nodes"].values() for item in node["assumed"]}
    assert "rounding.convention" in assumed


def test_rounding_is_asked_when_nothing_is_assumed() -> None:
    says = _line(_model(50000, OFF, rounding=False), "form1040.line-1a")["says"]
    assert says[0].startswith("This return rounds every amount to whole dollars")


ANY_FOREIGN = "scheduleb.any-foreign-account-or-trust"
ACCOUNT, TRUST, FINCEN = "scheduleb.foreign-account", "scheduleb.foreign-trust", "scheduleb.fincen-form-114-required"
FINCEN_114 = "Do you have to file FinCEN Form 114 to report your foreign accounts"


@pytest.mark.parametrize(("interest", "answers", "expected"), [
    (1500, {}, ("guard_inapplicable", [])),
    (2000, {}, ("blocked", [
        "At any time during 2025, did you have a financial interest in, or signature authority over, a financial account in a "
        "foreign country, such as a bank or brokerage account",
        "During 2025, did you receive a distribution from a foreign trust, or were you the grantor of, or transferor to, one"])),
    (2000, {ACCOUNT: "yes", TRUST: "no"}, ("blocked", [FINCEN_114])),
    (2000, {ACCOUNT: "yes", TRUST: "no", FINCEN: "yes"},
     ("blocked", ["In which foreign country is the financial account: Canada, the United Kingdom, Mexico, or another"])),
    (2000, {ACCOUNT: "yes", TRUST: "no", FINCEN: "no"}, ("published", [])),
    (2000, {ACCOUNT: "no", TRUST: "no"}, ("published", [])),
    # Left over from when there was an account.
    (2000, {ACCOUNT: "no", TRUST: "no", FINCEN: "yes"}, ("published", [])),
    # A foreign account or trust needs Schedule B, however little interest there is.
    (10, {ACCOUNT: "yes", TRUST: "no"}, ("blocked", [FINCEN_114])),
    (10, {ACCOUNT: "yes", TRUST: "no", FINCEN: "yes", "scheduleb.7b-country": "ca"}, ("published", [])),
    (10, {ACCOUNT: "no", TRUST: "yes"}, ("published", [])),
    (10, {ACCOUNT: "no", TRUST: "no"}, ("guard_inapplicable", [])),
    (10, {ACCOUNT: "no", TRUST: "no", ANY_FOREIGN: "yes"}, ("guard_inapplicable", [])),
    (10, {ANY_FOREIGN: "yes"}, ("blocked", [
        "At any time during 2025, did you have a financial interest in, or signature authority over, a financial account in a "
        "foreign country, such as a bank or brokerage account",
        "During 2025, did you receive a distribution from a foreign trust, or were you the grantor of, or transferor to, one"])),
])
def test_schedule_b_asks_its_own_questions(interest: int, answers: dict[str, Any], expected: tuple[str, list[str]]) -> None:
    assert _schedule_b(_model(50000, answers, interest=interest)) == expected


@pytest.mark.parametrize("interest", [0, 1500])
def test_with_assumptions_off_schedule_b_asks_the_general_question(interest: int) -> None:
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "about-you", "value": "off"}]}}
    disposition, [ask] = _schedule_b(_model(50000, off, interest=interest))
    assert disposition == "blocked"
    assert ask.startswith("In 2025, did you have a financial interest in, or signature authority over, a financial account")


@pytest.mark.parametrize(("interest", "answers", "assumed"), [
    (0, {}, True), (1500, {}, True), (2000, {}, False), (10, {ACCOUNT: "no", TRUST: "no"}, False), (10, {ACCOUNT: "no"}, True),
])
def test_no_foreign_account_is_assumed_on_record_when_it_decides(interest: int, answers: dict[str, Any], assumed: bool) -> None:
    model = _model(50000, answers, interest=interest)
    sources = {item["source"].removeprefix(P) for node in model["assumptionTree"]["nodes"].values() for item in node["assumed"]}
    assert (ANY_FOREIGN in sources) is assumed

def test_the_earned_income_credit_says_why_it_stops() -> None:
    model = _model(15000, {"eic.no-unsupported-situations": "no"})
    for line in ("form1040.line-27a", "form1040.line-34"):
        assert any(says.startswith("You said one of the situations") for says in _line(model, line)["says"]), line


def test_a_child_tax_credit_line_gets_a_reason_that_fits_it() -> None:
    model = _model(100000, {"eic.no-unsupported-situations": "no"}, child=True)
    assert _line(model, "form1040.line-27a")["value"] == 0
    says = _line(model, "form1040.line-19")["says"]
    assert any("the child tax credit, and the earned income credit if your income is low enough" in sentence for sentence in says)


def _waiting(model: Model) -> tuple[list[str], set[tuple[str | None, str]]]:
    """The lines that wait and give no reason, and what the refund line says, with the form it names."""
    waiting = {s["field"]["id"].removeprefix(P): s["resolved"].get("reasons", ()) for s in model["sections"]
               if s["resolved"]["disposition"] == "blocked"}
    says = {(reason.get("memberLabel"), reason["sentence"]) for reason in waiting.get("form1040.line-34", ())}
    for line, reasons in waiting.items():
        shown = [(r["sentence"], r.get("memberLabel") or (r.get("statementLabel") or {}).get("statement")) for r in reasons]
        assert len(shown) == len(set(shown)), line
    return [line for line, reasons in waiting.items() if not reasons], says


def _payments(answers: dict[str, int]) -> Callable[[Return], None]:
    def record(r: Return) -> None:
        keys = {"payer": r.entity("app", "1099k-platform", "Demo app"), "statement": r.entity("1099k", "1099k-statement", "Demo 1099-K")}
        r.member("f1099k", "f1099k.box1a-gross-amount", keys, 900)
        for fact, value in answers.items():
            if fact == "box4-withholding":
                r.member("f1099k.b4", "f1099k." + fact, keys, value)
            else:
                r.answer("f1099k." + fact, value, keys)
    return record


QUALIFIES, BALANCE = "How much of the interest on this statement qualifies", "Enter the outstanding mortgage principal in box 2"
ERROR = "How much of box 1a on this Form 1099-K was included in error"
ALREADY = "How much of box 1a on this Form 1099-K is for sales or other income already on this return"


@pytest.mark.parametrize(("answers", "asks"), [
    ({}, {("Demo 1099-K", ERROR)}),
    ({"box4-withholding": 0}, {("Demo 1099-K", ERROR)}),
    ({"box4-withholding": 0, "error-or-personal-loss-amount": 400}, {("Demo 1099-K", ALREADY)}),
    ({"box4-withholding": 0, "error-or-personal-loss-amount": 900}, set()),
])
def test_an_unanswered_1099_k_is_named_on_every_line_that_waits(answers: dict[str, int], asks: set[tuple[str | None, str]]) -> None:
    silent, says = _waiting(_model(62000, {}, record=_payments(answers)))
    assert silent == []
    assert {(label, next((ask for _, ask in asks if sentence.startswith(ask)), sentence)) for label, sentence in says} == asks


def _loan(*skip: str) -> Callable[[Return], None]:
    """A Form 1098, linked to its loan unless everything about the loan is skipped."""
    def record(r: Return) -> None:
        keys = {"payer": r.entity("lender", "mortgage-lender", "Demo lender"), "statement": r.entity("1098", "1098-statement", "Demo 1098")}
        loan = {"borrowing": r.entity("loan", "mortgage-borrowing-reference", "Demo loan")}
        r.member("f1098", "f1098.box1-mortgage-interest", keys, 21400)
        if "box2" not in skip:
            r.answer("f1098.box2-outstanding-principal", 385000, keys)
        if "loan" in skip:
            return
        for fact, value in {"box3-origination-date": "2021-05-14", "filing-unit-owns-home": "yes", "shared-main-home": "yes",
                            "home-is-collateral": "yes", "paid-the-interest": "yes",
                            "what-the-money-paid-for": "bought-the-home"}.items():
            r.answer("f1098." + fact, value, keys)
        r.answer("f1098.borrowing-inclusion", "affirmed", {**keys, **loan})
        about_loan: dict[str, Any] = {"mortgage.continuing-borrowing": "yes", "f1098.borrowing-year-ceiling": 395000,
                                      "mortgage.other-secured-home-debt": "no"}
        for name in about_loan.keys() - set(skip):
            r.answer(name, about_loan[name], loan)
    return record


@pytest.mark.parametrize(("skip", "asks"), [
    (("loan", "box2"), "How much of the interest on this statement qualifies for the mortgage deduction"),
    (("loan",), None),                                       # with its balance, the rest is assumed
    ((), None),
    (("box2",), BALANCE),
    (("mortgage.other-secured-home-debt",), "Besides this borrowing, did you have debt secured by your main home"),
])
def test_a_form_1098_that_holds_the_refund_is_named(skip: tuple[str, ...], asks: str | None) -> None:
    silent, says = _waiting(_model(118000, {}, record=_loan(*skip)))
    assert silent == []
    assert (not says) if asks is None else any(sentence.startswith(asks) for _, sentence in says)



def _statements(balances: tuple[int | None, ...], answers: tuple[str | None, ...]) -> Callable[[Return], None]:
    """Forms 1098, each with its balance in box 2 and the answer for the whole statement, or None for no answer."""
    def record(r: Return) -> None:
        for index, (balance, answer) in enumerate(zip(balances, answers)):
            keys = {"payer": r.entity(f"lender-{index}", "mortgage-lender", f"Demo lender {index}"),
                    "statement": r.entity(f"1098-{index}", "1098-statement", f"Demo 1098 {index}")}
            r.member("f1098", "f1098.box1-mortgage-interest", keys, 20000)
            if balance is not None:
                r.answer("f1098.box2-outstanding-principal", balance, keys)
            if answer is not None:
                r.answer("f1098.interest-qualifies", answer, keys)
    return record


@pytest.mark.parametrize(("record", "asks"), [
    (_statements((None,), (None,)), {(0, QUALIFIES)}),
    (_statements((None, None), (None, None)), {(0, QUALIFIES), (1, QUALIFIES)}),
    (_statements((300000, None), (None, None)), {(1, QUALIFIES), (1, BALANCE)}),
    (_statements((None, None), ("all", "all")), {(0, BALANCE), (1, BALANCE)}),
    (_statements((300000, None), ("none", "all")), {(1, BALANCE)}),                      # the other form is settled
    (_statements((None, None), ("none", "all")), {(0, BALANCE), (1, BALANCE)}),
    (_statements((None, None), ("all", None)), {(0, BALANCE), (1, BALANCE), (1, QUALIFIES)}),
    (_statements((300000,), ("some",)), {(0, "How much of the interest in box 1 of this Form 1098 can you deduct")}),
])
def test_each_open_form_1098_is_named(record: Callable[[Return], None], asks: set[tuple[int, str]]) -> None:
    silent, says = _waiting(_model(118000, {}, record=record))
    assert silent == []
    assert {(label, next((ask for _, ask in asks if sentence.startswith(ask)), sentence)) for label, sentence in says} == {
        (f"Demo 1098 {index}", ask) for index, ask in asks}
