"""What an ordinary return is still asked, and that an answer never stops a line in silence.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests import core_v1
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

STOPS = "An answer you gave stops this line, because this return does not work that situation out."
LUMP_SUM = "ss-benefits-scope.no-lump-sum-election"


def _yes_no_questions() -> list[str]:
    """Every yes/no fact about the whole return that has a question, except whether a list is complete."""
    types = {
        fact["id"]: fact
        for path in core_v1.CONTENT.glob("*.json")
        for fact in json.loads(path.read_text()).get("fact_types", ())
    }
    asked = {json.loads(path.read_text())["fact_type"]["id"] for path in core_v1.CONTENT.glob("input-question.*.json")}
    return sorted(
        fact.removeprefix(P) for fact in asked & set(types)
        if [key["name"] for key in types[fact]["identity_keys"]] == ["tax-year"]
        and set(types[fact]["value_schema"].get("enum", ())) == {"yes", "no"}
        and not fact.endswith(".source-closure")
    )


def _start(wages: int = 48000, born: str = "1985-06-15") -> Return:
    r = Return()
    _wages(r, wages, 5000)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", born)
    return r


def _social_security(r: Return, benefits: int) -> None:
    keys = {"statement": r.entity("ssa", "ssa1099-statement", "Demo SSA-1099")}
    for fact, value in (("box3-benefits-paid", benefits), ("box4-repayment", 0), ("box6-withholding", 0),
                        ("recipient", "taxpayer"), ("statement-kind", "ssa-1099"), ("lump-sum-election", False)):
        r.answer(f"ssa1099.{fact}", value, keys)
    r.member("ssa1099.benefits", "ssa1099.box5-net-benefits", keys, benefits)


def _run(r: Return) -> dict[str, dict[str, Any]]:
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    return {section["field"]["id"].removeprefix(P): section["resolved"] for section in saved["model"]["sections"]}


def _blocked(lines: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    return {line: [reason["sentence"] for reason in resolved.get("reasons", ())]
            for line, resolved in lines.items() if resolved["disposition"] == "blocked"}


def test_wages_a_status_and_a_birth_date_finish_the_return() -> None:
    lines = _run(_start())
    assert _blocked(lines) == {}
    assert [lines[f"form1040.line-{line}"].get("value") for line in ("25b", "26")] == [0, 0]
    assert lines["form1040.line-35a"].get("value") == lines["form1040.line-34"]["value"] > 0


@pytest.mark.parametrize(("family", "fact", "kinds"), [
    ("f1099int.b1", "f1099int.box1-interest", ("interest-payer", "1099int-statement")),
    ("f1099g.1", "f1099g.box1-unemployment", ("unemployment-payer", "1099g-statement")),
    ("ssa1099.benefits", "", ()),
], ids=["interest", "unemployment", "social-security"])
def test_a_blank_withholding_box_is_none(family: str, fact: str, kinds: tuple[str, ...]) -> None:
    r = _start()
    if fact:
        r.member(family, fact, {"payer": r.entity("payer", kinds[0], "Demo payer"),
                                "statement": r.entity("statement", kinds[1], "Demo statement")}, 340)
    else:
        _social_security(r, 20000)
    lines = _run(r)
    assert _blocked(lines) == {}
    assert lines["form1040.line-25b"].get("value") == 0


def test_a_recorded_withholding_box_still_counts_beside_a_blank_one() -> None:
    r = _start()
    for name in ("one", "two"):
        keys = {"payer": r.entity(f"bank-{name}", "interest-payer", f"Demo Bank {name}"),
                "statement": r.entity(f"1099-{name}", "1099int-statement", f"Demo 1099-INT {name}")}
        r.member("f1099int.b1", "f1099int.box1-interest", keys, 340)
        if name == "one":
            r.member("f1099int.b4", "f1099int.box4-withholding", keys, 34)
    assert _run(r)["form1040.line-25b"].get("value") == 34


def test_entered_payments_replace_the_assumed_ones() -> None:
    r = _start()
    r.answer("payments.estimated-and-prior-year-applied", 1200)
    r.answer("payments.overpayment-applied-to-2026", 100)
    lines = _run(r)
    assert lines["form1040.line-26"].get("value") == 1200
    assert lines["form1040.line-35a"].get("value") == lines["form1040.line-34"]["value"] - 100


def test_applying_more_than_the_refund_asks_for_the_amount_again() -> None:
    r = _start()
    r.answer("payments.overpayment-applied-to-2026", 999999)
    says = _blocked(_run(r))["form1040.line-35a"]
    assert len(says) == 1 and "want applied to your 2026 estimated tax" in says[0]


def test_the_lump_sum_election_is_not_asked_and_an_answer_still_counts() -> None:
    lines: dict[str | None, dict[str, dict[str, Any]]] = {}
    for answer in (None, "yes", "no"):
        r = _start(30000, "1955-06-15")
        _social_security(r, 20000)
        if answer:
            r.answer(LUMP_SUM, answer)
        lines[answer] = _run(r)
    for answer in (None, "yes"):
        assert _blocked(lines[answer]) == {}
        assert lines[answer]["form1040.line-6b"].get("value") == 9600
    assert lines["no"]["form1040.line-6c-checked"]["disposition"].startswith("published")
    says = _blocked(lines["no"])["form1040.line-9"]
    assert says[0].startswith("Did you choose the lump-sum election") and says[1].startswith(STOPS)


@pytest.mark.parametrize("fact", _yes_no_questions())
@pytest.mark.parametrize("answer", ["yes", "no"])
def test_an_answer_never_stops_a_line_without_saying_so(fact: str, answer: str) -> None:
    r = _start()
    r.answer(fact, answer)
    assert [line for line, says in _blocked(_run(r)).items() if not says] == []
