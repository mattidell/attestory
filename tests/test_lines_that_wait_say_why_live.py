"""A return never stops without saying what it waits for: rounding, Schedule B, and the earned income credit.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

OFF = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "return-level-lines", "value": "off"}]}}
Model = dict[str, Any]


def _model(wages: int, answers: dict[str, Any], *, interest: int = 0, rounding: bool = True, child: bool = False) -> Model:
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


@pytest.mark.parametrize(("interest", "answers", "expected"), [
    (1500, {}, ("guard_inapplicable", [])),
    (2000, {}, ("blocked", [
        "At any time during 2025, did you have a financial interest in, or signature authority over, a financial account in a "
        "foreign country, such as a bank or brokerage account",
        "During 2025, did you receive a distribution from a foreign trust, or were you the grantor of, or transferor to, one"])),
    (2000, {"scheduleb.foreign-account": "yes", "scheduleb.foreign-trust": "no"},
     ("blocked", ["In which foreign country is the financial account: Canada, the United Kingdom, Mexico, or another"])),
    (2000, {"scheduleb.foreign-account": "no", "scheduleb.foreign-trust": "no"}, ("published", [])),
])
def test_schedule_b_asks_its_own_questions(interest: int, answers: dict[str, Any], expected: tuple[str, list[str]]) -> None:
    assert _schedule_b(_model(50000, answers, interest=interest)) == expected


def test_the_earned_income_credit_says_why_it_stops() -> None:
    model = _model(15000, {"eic.no-unsupported-situations": "no"})
    for line in ("form1040.line-27a", "form1040.line-34"):
        assert any(says.startswith("You said one of the situations") for says in _line(model, line)["says"]), line


def test_a_child_tax_credit_line_gets_a_reason_that_fits_it() -> None:
    model = _model(100000, {"eic.no-unsupported-situations": "no"}, child=True)
    assert _line(model, "form1040.line-27a")["value"] == 0
    says = _line(model, "form1040.line-19")["says"]
    assert any("the child tax credit, and the earned income credit if your income is low enough" in sentence for sentence in says)
