"""Schedule 1 adjustments the person enters as amounts, and what each one changes.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _student_loan, _wages

pytestmark = pytest.mark.live

A = "schedule1-adjustments."
LINES = {
    "11": "educator-expenses", "12": "reservist-artist-official-expenses", "13": "hsa-deduction",
    "14": "armed-forces-moving-expenses", "18": "early-withdrawal-penalty", "20": "ira-deduction",
    "23": "archer-msa-deduction", "25": "other-adjustments",
}
SS_IRA = "ss-benefits-scope.no-traditional-ira-deduction"


def _start(wages: int, status: str = "single", born: str = "1985-06-15") -> Return:
    r = Return()
    _wages(r, wages, 5000)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    r.answer("birth-date.taxpayer", born)
    return r


def _social_security(r: Return, benefits: int) -> None:
    keys = {"statement": r.entity("ssa", "ssa1099-statement", "Demo SSA-1099")}
    for fact, value in (("box3-benefits-paid", benefits), ("box4-repayment", 0), ("box6-withholding", 0),
                        ("recipient", "taxpayer"), ("statement-kind", "ssa-1099"), ("lump-sum-election", False)):
        r.answer(f"ssa1099.{fact}", value, keys)
    r.member("ssa1099.benefits", "ssa1099.box5-net-benefits", keys, benefits)


def _run(r: Return) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model = saved["model"]
    return {s["field"]["id"].removeprefix(P): s["resolved"] for s in model["sections"]}, model


def _says(resolved: dict[str, Any]) -> list[str]:
    return [reason["sentence"] for reason in resolved.get("reasons", ())]


def test_every_amount_lowers_income_and_puts_schedule_1_on_the_return() -> None:
    r = _start(48000)
    for index, fact in enumerate(LINES.values(), start=1):
        r.answer(A + fact, 10 * index)
    lines, model = _run(r)
    assert [lines[f"schedule1.line-{line}"]["value"] for line in LINES] == [10 * i for i in range(1, 9)]
    assert lines["form1040.line-10"]["value"] == 360
    assert lines["form1040.line-11a"]["value"] == 47640
    [schedule] = [a for a in model["attachments"] if a["id"].endswith("schedule-1")]
    assert schedule["resolved"]["disposition"] == "published"


def test_an_entered_amount_is_no_longer_assumed_to_be_zero() -> None:
    r = _start(48000)
    r.answer(A + "hsa-deduction", 500)
    _, model = _run(r)
    assumed = {item["source"].removeprefix(P) for node in model["assumptionTree"]["nodes"].values()
               for item in node["assumed"]}
    assert {fact for fact in LINES.values() if A + fact not in assumed} == {"hsa-deduction"}


@pytest.mark.parametrize(("status", "limit"), [("single", 300), ("married_filing_jointly", 600)])
def test_educator_expenses_over_the_limit_are_asked_about_again(status: str, limit: int) -> None:
    for amount in (limit, limit + 1):
        r = _start(48000, status)
        r.answer(A + "educator-expenses", amount)
        line = _run(r)[0]["schedule1.line-11"]
        if amount == limit:
            assert line["value"] == limit
        else:
            assert _says(line)[0].startswith("How much do you want to deduct for educator expenses?")


def test_an_adjustment_changes_the_student_loan_phase_out() -> None:
    found = {}
    for amount in (0, 4000, 5000):
        r = _start(90000)
        _student_loan(r)
        r.answer(A + "hsa-deduction", amount)
        found[amount] = _run(r)[0]["schedule1.line-21"]["value"]
    # Income $5,000 and $1,000 into a $15,000 phase-out, and just out of it, on $1,150 of interest.
    assert found == {0: 767, 4000: 1073, 5000: 1150}


def test_an_adjustment_lowers_the_taxable_social_security() -> None:
    found = []
    for amount in (0, 2000):
        r = _start(30000, born="1955-06-15")
        _social_security(r, 20000)
        r.answer(A + "hsa-deduction", amount)
        found.append(_run(r)[0]["form1040.line-6b"]["value"])
    assert found == [9600, 7900]


def test_an_ira_deduction_beside_social_security_asks_how_they_were_figured() -> None:
    r = _start(30000, born="1955-06-15")
    _social_security(r, 20000)
    r.answer(A + "ira-deduction", 2000)
    assert "traditional IRA" in _says(_run(r)[0]["form1040.line-6b"])[0]
    r.answer(SS_IRA, "yes")
    assert _run(r)[0]["form1040.line-6b"]["value"] == 7900


@pytest.mark.parametrize(("fact", "says"), [
    ("schedule1-part1-scope.no-sch1-line3-business", "This return doesn't work out self-employment."),
    ("schedule1-adjustments-scope.no-line19-alimony-paid", "This return doesn't work that out"),
])
def test_an_adjustment_this_return_cannot_work_out_says_so(fact: str, says: str) -> None:
    r = _start(48000)
    r.answer(fact, "no")
    assert any(says in sentence for sentence in _says(_run(r)[0]["form1040.line-10"]))
