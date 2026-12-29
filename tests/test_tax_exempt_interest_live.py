"""Tax-exempt interest on the 2025 Form 1040, line 2a: the forms, any other interest, less bond premium.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _sales_mortgage, _wages

pytestmark = pytest.mark.live

OTHER, PREMIUM = "tax-exempt-interest.other-amount", "tax-exempt-interest.bond-premium"
LINE_17_TAX = "direct-ftc-scope.no-line17-schedule2-additional"
CHILD_INCOME, LINE_16_TAX = "form8814.no-child-income-on-this-return", "line16-scope.no-added-tax"
ASKS_OTHER = "How much other tax-exempt interest did you get in 2025"
ASKS_PREMIUM = "How much premium comes off your tax-exempt interest"


def _run(answers: dict[str, Any], *, box8: float = 0, wages: int = 48000, benefits: int = 0, assume: bool = True) -> dict[str, dict[str, Any]]:
    r = Return()
    _wages(r, wages, 5000)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    for fact, value in answers.items():
        r.answer(fact, value)
    if not assume:
        r.answer("posture.ordinary-defaults",
                 {"default": "on", "overrides": [{"scope": "tax-exempt-interest", "value": "off"}]})
    if box8:
        keys = {"payer": r.entity("bank", "interest-payer", "Demo Bank"),
                "statement": r.entity("1099int", "1099int-statement", "Demo 1099-INT")}
        r.member("f1099int.b8", "f1099int.box8-tax-exempt-interest", keys, box8)
    if benefits:
        keys = {"statement": r.entity("ssa", "ssa1099-statement", "Demo SSA-1099")}
        boxes = {"box3-benefits-paid": benefits, "box4-repayment": 0, "box6-withholding": 0,
                 "recipient": "taxpayer", "statement-kind": "ssa-1099", "lump-sum-election": False}
        for box, amount in boxes.items():
            r.answer(f"ssa1099.{box}", amount, keys)
        r.member("ssa1099.benefits", "ssa1099.box5-net-benefits", keys, benefits)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    return {s["field"]["id"].removeprefix(P): s["resolved"] for s in saved["model"]["sections"]}


@pytest.mark.parametrize(("answers", "box8", "line_2a"), [
    ({}, 0, 0),
    ({}, 80, 80),
    ({OTHER: 50.4}, 80, 130),
    ({PREMIUM: 30}, 80, 50),
    ({OTHER: 50, PREMIUM: 30}, 0, 20),
    ({PREMIUM: 80}, 80, 0),
], ids=["none", "form", "form-and-other", "form-less-premium", "other-less-premium", "all-premium"])
def test_line_2a_adds_what_is_exempt_and_takes_off_premium(answers: dict[str, Any], box8: float, line_2a: int) -> None:
    lines, none = _run(answers, box8=box8), _run({})
    assert lines["form1040.line-2a"]["value"] == line_2a
    # Nothing on this line is taxed.
    for line in ("form1040.line-9", "form1040.line-16", "form1040.line-24"):
        assert lines[line]["value"] == none[line]["value"], line


@pytest.mark.parametrize(("known", "question"), [({PREMIUM: 0}, ASKS_OTHER), ({OTHER: 5}, ASKS_PREMIUM)])
def test_each_amount_is_asked_when_it_may_not_be_assumed(known: dict[str, Any], question: str) -> None:
    line = _run(known, assume=False)["form1040.line-2a"]
    assert line["disposition"] == "blocked"
    assert question in str(line)


def test_more_premium_than_interest_is_asked_about_again() -> None:
    line = _run({PREMIUM: 80.01}, box8=80)["form1040.line-2a"]
    assert line["disposition"] == "blocked" and ASKS_PREMIUM in str(line)


def test_premium_is_not_asked_about_with_no_interest_to_take_it_off() -> None:
    assert _run({OTHER: 0}, assume=False)["form1040.line-2a"]["value"] == 0


def test_interest_on_no_form_counts_toward_the_investment_income_limit() -> None:
    assert _run({OTHER: 11950}, wages=12000)["form1040.line-27a"]["value"] > 0
    assert _run({OTHER: 11951}, wages=12000)["form1040.line-27a"]["value"] == 0


@pytest.mark.parametrize(("answer", "waits", "stays", "told"), [
    (CHILD_INCOME, ("3a", "3b", "7a", "8", "9", "11a", "16", "24", "27a"), ("1z", "2a", "2b"), "You said you are reporting a child's interest and dividends"),
    (LINE_16_TAX, ("16", "24"), ("2a", "9", "15"), "You said another tax is added on line 16."),
    (LINE_17_TAX, ("24",), ("2a", "9", "16"), "You said you have an amount on lines 1a to 1y of Schedule 2."),
], ids=["child-income", "line-16", "line-17"])
def test_what_is_not_worked_out_stops_only_what_it_changes(
    answer: str, waits: tuple[str, ...], stays: tuple[str, ...], told: str,
) -> None:
    lines = _run({answer: "no"}, box8=80, wages=12000)
    for line in waits:
        row = lines[f"form1040.line-{line}"]
        assert row["disposition"] == "blocked" and told in str(row), line
    for line in stays:
        assert "value" in lines[f"form1040.line-{line}"], line
    assert lines["form1040.line-34"]["disposition"] == "blocked"
    child = answer == CHILD_INCOME
    for line in ("schedule-d.line-13", "schedule1.line-8z", "schedule1.line-10"):
        assert (lines[line]["disposition"] == "blocked") is child, line


def test_a_childs_income_does_not_reach_taxable_benefits_unseen() -> None:
    """The Social Security worksheet reads income too."""
    assert _run({CHILD_INCOME: "no"}, benefits=20000)["form1040.line-6b"]["disposition"] == "blocked"
    assert "value" in _run({LINE_16_TAX: "no"}, benefits=20000)["form1040.line-6b"]


def test_schedule_d_waits_for_a_childs_capital_gain_distributions() -> None:
    settled = {}
    for answer in ("yes", "no"):
        r = _sales_mortgage()
        keys = {"payer": r.entity("fund", "dividend-payer", "Demo Fund"),
                "statement": r.entity("1099div", "1099div-statement", "Demo 1099-DIV")}
        r.member("f1099div.2a", "f1099div.box2a-capital-gain-distribution", keys, 100)
        r.answer(CHILD_INCOME, answer)
        saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
        assert saved["outcome"] == "success", saved
        [settled[answer]] = [row["disposition"] for row in saved["report"]["dispositions"]
                             if row["artifact_id"] == P + "rule.attachment.schedule-d"]
    assert settled == {"yes": "published", "no": "blocked"}
