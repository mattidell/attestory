"""A state or local income tax refund on the 2025 Schedule 1, line 1.

None of it is taxable for someone who did not deduct the tax. Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

REFUND = "schedule1-part1-scope.no-f1099g-box2-state-refund"
TAXABLE_REFUND = "schedule1-part1-scope.no-sch1-line1-taxable-refunds"
DEDUCTED, AMOUNT = "state-refund.deducted-state-income-tax", "state-refund.taxable-amount"
ASKS_DEDUCTED = "Did you itemize deductions on your federal return for the year your state or local income tax refund, credit or offset is for"
ASKS_AMOUNT = "How much of your state or local income tax refund, credit or offset is taxable?"


def _run(answers: dict[str, Any], *, unemployment: int = 0, assume: bool = True) -> tuple[dict[str, dict[str, Any]], str]:
    r = Return()
    _wages(r, 48000, 5000)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    for fact, value in answers.items():
        r.answer(fact, value)
    if unemployment:
        keys = {"payer": r.entity("state", "unemployment-payer", "Demo State"),
                "statement": r.entity("1099g", "1099g-statement", "Demo 1099-G")}
        r.member("f1099g.1", "f1099g.box1-unemployment", keys, unemployment)
    # The reference corpus records its settings, which leave most ordinary answers open.
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=not assume))
    assert saved["outcome"] == "success", saved
    attachment = next(row["disposition"] for row in saved["report"]["dispositions"]
                      if row["artifact_id"].endswith("rule.attachment.schedule-1"))
    return {s["field"]["id"].removeprefix(P): s["resolved"] for s in saved["model"]["sections"]}, attachment


@pytest.mark.parametrize(("answers", "taxable"), [
    ({DEDUCTED: "no"}, 0),
    ({REFUND: "no", DEDUCTED: "no"}, 0),
    ({TAXABLE_REFUND: "no", DEDUCTED: "no"}, 0),
    ({REFUND: "no", DEDUCTED: "yes", AMOUNT: 0}, 0),
    ({REFUND: "no", DEDUCTED: "yes", AMOUNT: 400.4}, 400),
    ({AMOUNT: 400}, 400),
    ({REFUND: "yes", DEDUCTED: "no", AMOUNT: 400}, 400),
], ids=["only-not-deducted", "not-deducted", "not-deducted-other-question", "none-taxable", "some-taxable", "amount-alone",
        "amount-beats-the-answers"])
@pytest.mark.parametrize("unemployment", [0, 1200])
def test_a_settled_refund_adds_only_its_taxable_part(answers: dict[str, Any], taxable: int, unemployment: int) -> None:
    lines, attachment = _run(answers, unemployment=unemployment)
    other = taxable + unemployment
    assert [lines[line].get("value") for line in ("schedule1.line-1", "schedule1.line-10", "form1040.line-8")] == [taxable, other, other]
    assert lines["form1040.line-11a"].get("value") == 48000 + other
    assert attachment == ("published" if other else "inapplicable")


def test_no_refund_is_assumed_until_something_says_otherwise() -> None:
    assert _run({})[0]["schedule1.line-1"].get("value") == 0
    assert "value" not in _run({}, assume=False)[0]["schedule1.line-1"]


@pytest.mark.parametrize(("answers", "taxable"), [({AMOUNT: 400}, 400), ({DEDUCTED: "no"}, 0)], ids=["amount", "not-deducted"])
def test_line_1_needs_no_assumption_once_settled(answers: dict[str, Any], taxable: int) -> None:
    assert _run(answers, assume=False)[0]["schedule1.line-1"].get("value") == taxable


@pytest.mark.parametrize(("answers", "question"), [
    ({REFUND: "no"}, ASKS_DEDUCTED),
    ({TAXABLE_REFUND: "no"}, ASKS_DEDUCTED),
    ({REFUND: "no", DEDUCTED: "yes"}, ASKS_AMOUNT),
    ({DEDUCTED: "yes"}, ASKS_AMOUNT),
], ids=["refund", "taxable-refund", "deducted", "only-deducted"])
def test_a_refund_asks_one_thing_at_a_time(answers: dict[str, Any], question: str) -> None:
    lines, _ = _run(answers)
    for line in ("schedule1.line-1", "form1040.line-24"):
        (reason,) = lines[line]["reasons"]
        assert reason["sentence"].startswith(question)
