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
    "14": "armed-forces-moving-expenses",
    "23": "archer-msa-deduction", "25": "other-adjustments",
}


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
    assert [lines[f"schedule1.line-{line}"]["value"] for line in LINES] == [10 * i for i in range(1, 7)]
    assert lines["form1040.line-10"]["value"] == 210
    assert lines["form1040.line-11a"]["value"] == 47790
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


@pytest.mark.parametrize(("status", "most"), [("single", 9550), ("married_filing_jointly", 10600), ("married_filing_separately", 9550)])
def test_more_than_any_health_savings_deduction_is_asked_about_again(status: str, most: int) -> None:
    for amount in (most, most + 0.01):
        r = _start(60000, status)
        r.answer(A + "hsa-deduction", amount)
        line = _run(r)[0]["schedule1.line-13"]
        assert (line.get("value") == amount) is (amount == most)
    assert _says(line)[0].startswith("How much is your health savings account deduction")


def test_an_ira_deduction_beside_social_security_lowers_the_taxable_benefits() -> None:
    r = _start(30000, born="1955-06-15")
    _social_security(r, 20000)
    r.answer("ira.taxpayer-contributions", 2000)
    lines, _ = _run(r)
    assert (lines["schedule1.line-20"]["value"], lines["form1040.line-6b"]["value"]) == (2000, 7900)


@pytest.mark.parametrize(("fact", "says"), [
    ("schedule1-part1-scope.no-sch1-line3-business", "This return doesn't work out self-employment."),
    ("schedule1-adjustments-scope.no-line19-alimony-paid", "This return doesn't work that out"),
])
def test_an_adjustment_this_return_cannot_work_out_says_so(fact: str, says: str) -> None:
    r = _start(48000)
    r.answer(fact, "no")
    assert any(says in sentence for sentence in _says(_run(r)[0]["form1040.line-10"]))


INT2, OID3 = "f1099int.box2-early-withdrawal-penalty", "f1099oid.box3-early-withdrawal-penalty"


def _savings(r: Return, *forms: tuple[str, int, float | None]) -> None:
    """Forms 1099-INT and 1099-OID, each with its interest and the penalty in its box."""
    for n, (kind, interest, penalty) in enumerate(forms):
        keys = {"payer": r.entity(f"bank-{n}", "interest-payer", f"Demo bank {n}"),
                "statement": r.entity(f"{kind}-{n}", f"{kind}-statement", f"Demo form {n}")}
        family, fact = ("f1099int.b1", "f1099int.box1-interest") if kind == "1099int" else ("f1099oid.b1", "f1099oid.box1-interest-oid")
        r.member(family, fact, keys, interest)
        if penalty is not None:
            r.member(*(("f1099int.b2", INT2) if kind == "1099int" else ("f1099oid.b3", OID3)), keys, penalty)


def test_penalties_on_every_form_are_added_up_and_rounded_once() -> None:
    r = _start(48000)
    _savings(r, ("1099int", 300, 40.3), ("1099int", 100, 25.3), ("1099oid", 200, 400))  # 400 is more than its interest
    lines, _ = _run(r)
    assert lines["schedule1.line-18"]["value"] == 466
    assert lines["form1040.line-10"]["value"] == 466


def test_a_blank_penalty_box_is_an_assumption_only_beside_a_form() -> None:
    def assumed(*forms: tuple[str, int, float | None]) -> set[str]:
        r = _start(48000)
        _savings(r, *forms)
        nodes = _run(r)[1]["assumptionTree"]["nodes"].values()
        return {item["source"].removeprefix(P).partition("|")[0] for node in nodes for item in node["assumed"]} & {INT2, OID3}

    assert assumed() == set()
    assert assumed(("1099int", 300, None)) == {INT2}
    assert assumed(("1099oid", 200, None)) == {OID3}
    assert assumed(("1099int", 300, 40), ("1099oid", 200, 5)) == set()


def test_the_form_with_a_blank_penalty_box_is_named_when_nothing_is_assumed() -> None:
    r = _start(48000)
    _savings(r, ("1099int", 300, 40), ("1099int", 100, None))
    r.answer("posture.ordinary-defaults", {"default": "on", "overrides": [{"scope": "schedule1", "value": "off"}]})
    for fact in LINES.values():
        r.answer(A + fact, 0)
    [reason] = _run(r)[0]["schedule1.line-18"]["reasons"]
    assert reason["sentence"].startswith("Enter the penalty for taking savings out early in box 2 of each Form 1099-INT")
    assert reason["statementLabel"]["statement"] == "Demo form 1"
