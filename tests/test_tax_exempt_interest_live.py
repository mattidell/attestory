"""Tax-exempt interest on the 2025 Form 1040, line 2a: the forms, any other interest, less bond premium.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

OTHER, PREMIUM = "tax-exempt-interest.other-amount", "tax-exempt-interest.bond-premium"
ADDED_TAX = "direct-ftc-scope.no-line17-schedule2-additional"
ASKS_OTHER = "How much other tax-exempt interest did you get in 2025"
ASKS_PREMIUM = "How much bond premium comes off your tax-exempt interest"


def _run(answers: dict[str, Any], *, box8: float = 0, wages: int = 48000, assume: bool = True) -> dict[str, dict[str, Any]]:
    r = Return()
    _wages(r, wages, 5000)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    for fact, value in answers.items():
        r.answer(fact, value)
    if not assume:
        r.answer("posture.ordinary-defaults",
                 {"default": "on", "overrides": [{"scope": "return-level-lines", "value": "off"}]})
    if box8:
        keys = {"payer": r.entity("bank", "interest-payer", "Demo Bank"),
                "statement": r.entity("1099int", "1099int-statement", "Demo 1099-INT")}
        r.answer("f1099int.box9-specified-pab-authority", None, keys)
        r.member("f1099int.b8", "f1099int.box8-tax-exempt-interest", keys, box8)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    return {s["field"]["id"].removeprefix(P): s["resolved"] for s in saved["model"]["sections"]}


@pytest.mark.parametrize(("answers", "box8", "line_2a"), [
    ({}, 0, 0),
    ({}, 80, 80),
    ({OTHER: 50.4}, 80, 130),
    ({PREMIUM: 30}, 80, 50),
    ({OTHER: 50, PREMIUM: 30}, 0, 20),
    ({PREMIUM: 90}, 80, 0),
], ids=["none", "form", "form-and-other", "form-less-premium", "other-less-premium", "never-below-zero"])
def test_line_2a_adds_what_is_exempt_and_takes_off_premium(answers: dict[str, Any], box8: float, line_2a: int) -> None:
    lines, none = _run(answers, box8=box8), _run({})
    assert lines["form1040.line-2a"]["value"] == line_2a
    # Nothing on this line is taxed.
    for line in ("form1040.line-9", "form1040.line-16", "form1040.line-24"):
        assert lines[line]["value"] == none[line]["value"], line


@pytest.mark.parametrize(("known", "question"), [({PREMIUM: 0}, ASKS_OTHER), ({OTHER: 0}, ASKS_PREMIUM)])
def test_each_amount_is_asked_when_it_may_not_be_assumed(known: dict[str, Any], question: str) -> None:
    line = _run(known, assume=False)["form1040.line-2a"]
    assert line["disposition"] == "blocked"
    assert question in str(line)


def test_interest_on_no_form_counts_toward_the_investment_income_limit() -> None:
    assert _run({OTHER: 11950}, wages=12000)["form1040.line-27a"]["value"] > 0
    assert _run({OTHER: 11951}, wages=12000)["form1040.line-27a"]["value"] == 0


def test_a_tax_added_to_the_return_stops_the_total_and_not_line_2a() -> None:
    lines = _run({ADDED_TAX: "no"}, box8=80)
    assert lines["form1040.line-2a"]["value"] == 80
    assert lines["form1040.line-24"]["disposition"] == "blocked"
    assert "You said you owe the alternative minimum tax or another tax" in str(lines["form1040.line-24"])
