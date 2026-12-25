"""How much of a Form 1099-K goes in the entry at the top of the 2025 Schedule 1.

Two amounts settle a statement when they add up to box 1a: what was included in error
or was for personal items sold at a loss, and what is already on the return.
Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

AMOUNT, REST = "error-or-personal-loss-amount", "already-reported-amount"
ASKS_AMOUNT = "How much of box 1a on this Form 1099-K was included in error"
ASKS_REST = "How much of box 1a on this Form 1099-K is for sales or other income already on this return"
# One item bought for 1,500 and sold for 900: the details that show a personal loss.
SOLD_AT_A_LOSS = {
    "covers-only-single-item": "yes", "acquired-by-purchase": "yes", "primary-purpose-at-acquisition": "personal-use",
    "exclusive-personal-use": "yes", "digital-asset-involvement": "no", "agreed-item-price": 900,
    "sales-tax-collected-by-platform": 0, "buyer-paid-shipping": 0, "refund-amount": 0, "shipping-arrangement": "none",
    "platform-fees": 50, "seller-paid-shipping": 0, "purchase-cost": 1500, "cost-basis-known": "yes",
    "lasting-improvements-or-adjustments": "no",
}


def _run(*statements: tuple[int, dict[str, Any]]) -> tuple[Any, Any, set[str]]:
    """The top entry, Form 1040 line 11a, and what the top entry and line 10 ask."""
    r = Return()
    _wages(r, 62000, 6100)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    for i, (box1a, answers) in enumerate(statements, 1):
        keys = {"payer": r.entity(f"platform-{i}", "1099k-platform", f"Demo Platform {i}"),
                "statement": r.entity(f"1099k-{i}", "1099k-statement", f"Demo Platform {i} 1099-K")}
        r.member("f1099k", "f1099k.box1a-gross-amount", keys, box1a)
        r.member("f1099k.b4", "f1099k.box4-withholding", keys, 0)
        for fact, value in answers.items():
            r.answer(f"f1099k.{fact}", value, keys)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    lines = {section["field"]["id"].removeprefix(P): section["resolved"] for section in saved["model"]["sections"]}
    asked = {reason["sentence"].partition(",")[0].partition("?")[0]
             for line in ("schedule1.top-entry.form-field", "schedule1.line-10") for reason in lines[line].get("reasons", ())}
    return lines["schedule1.top-entry.form-field"].get("value"), lines["form1040.line-11a"].get("value"), asked


@pytest.mark.parametrize(("answers", "entry"), [
    ({AMOUNT: 900}, 900),
    ({AMOUNT: 500.4, REST: 399.6}, 500.4),
    ({AMOUNT: 0, REST: 900}, 0),
    (SOLD_AT_A_LOSS, 900),
    ({**SOLD_AT_A_LOSS, "purchase-cost": 100, AMOUNT: 0, REST: 900}, 0),
], ids=["all", "part", "none", "details-of-a-loss", "a-gain-reported-elsewhere"])
def test_a_settled_statement_fills_the_top_entry_and_asks_nothing(answers: dict[str, Any], entry: int) -> None:
    assert _run((900, answers)) == (entry, 62000, set())


@pytest.mark.parametrize(("answers", "question", "said"), [
    ({}, ASKS_AMOUNT, ()),
    ({**SOLD_AT_A_LOSS, "covers-only-single-item": "no"}, ASKS_AMOUNT,
     ("The Form 1099-K statement covers more than a single personal item sale.",)),
    ({**SOLD_AT_A_LOSS, "purchase-cost": "cannot-tell"}, ASKS_AMOUNT,
     ("The original purchase cost of the item is unknown.",)),
    ({**SOLD_AT_A_LOSS, "purchase-cost": 100}, ASKS_AMOUNT,
     ("The details show this item sold at a gain. A gain goes on Form 8949",)),
    ({AMOUNT: 1000}, ASKS_AMOUNT, ()),
    ({AMOUNT: 500}, ASKS_REST, ()),
    ({AMOUNT: 500, REST: 0}, ASKS_REST, ()),
    ({AMOUNT: 400, REST: 400}, ASKS_REST, ()),
    ({AMOUNT: 900, REST: 480}, ASKS_REST, ()),
    ({**SOLD_AT_A_LOSS, REST: 480}, ASKS_AMOUNT, ()),
], ids=["nothing-said", "several-items", "cost-unknown", "a-gain", "more-than-box-1a", "part", "rest-not-reported",
        "amounts-that-fall-short", "amounts-that-go-over", "a-loss-partly-reported-elsewhere"])
def test_an_open_statement_asks_what_settles_it(answers: dict[str, Any], question: str, said: tuple[str, ...]) -> None:
    entry, income, asked = _run((900, answers))
    assert (entry, income) == (None, None)
    assert asked == {question, *said}


def test_statements_add_up_each_by_its_own_answers() -> None:
    assert _run((900, SOLD_AT_A_LOSS), (800, {AMOUNT: 300, REST: 500})) == (1200, 62000, set())
    entry, _, asked = _run((900, SOLD_AT_A_LOSS), (800, {}))
    assert entry is None and ASKS_AMOUNT in asked
