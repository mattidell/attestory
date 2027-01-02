"""The Simplified Method: how much already taxed money comes back tax free in a year of a pension.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

PENSION = "f1099r.pension-"
# A pension from before 2025: line 4 and line 11 of last year's worksheet.
OLD = {"cost-left": 17000, "started-in-2025": "no", "monthly-tax-free": 119.23}
# One that started in 2025, at 65, and pays one person for nine months.
NEW = {"cost-left": 31000, "started-in-2025": "yes", "covers-two-lives": "no", "starting-age": 65, "months-paid": 9}


def _line(facts: dict[str, Any], *, box1: float = 24000, code: str = "7", answers: dict[str, Any] | None = None,
          born: str = "1950-02-15") -> tuple[Any, Any, list[str], set[str]]:
    """Lines 5a and 5b, what line 5b asks, and what is assumed about the pension."""
    r = Return()
    keys = {"payer": r.entity("plan", "ira-payer", "Demo pension plan"),
            "statement": r.entity("1099r", "1099r-statement", "Demo 1099-R")}
    r.answer("f1099r.distribution-code", code, keys)
    r.member("f1099r.pension", PENSION + "box1", keys, box1)
    for name, value in facts.items():
        r.answer(name if "." in name else PENSION + name, value, keys)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", born)
    for name, value in (answers or {}).items():
        r.answer(name, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model = saved["model"]
    lines = {s["field"]["id"].removeprefix(P + "form1040.line-"): s["resolved"] for s in model["sections"]}
    assumed = {item["source"].partition("|")[0].removeprefix(P + PENSION) for node in model["assumptionTree"]["nodes"].values()
               for item in node["assumed"] if item["source"].startswith(P + PENSION)}
    return (lines["5a"].get("value"), lines["5b"].get("value"), [x["sentence"] for x in lines["5b"].get("reasons", ())], assumed)


@pytest.mark.parametrize(("facts", "free"), [
    (OLD, 1430.76), ({**OLD, "months-paid": 5}, 596.15),                       # the same amount for each payment as last year
    ({**OLD, "cost-left": 1000}, 1000), ({**OLD, "cost-left": 0}, 0),          # no more than what is left
    (NEW, 1073.07),                                                            # 31,000 / 260, in whole cents, x 9
    ({**NEW, "starting-age": 55}, 774.99), ({**NEW, "starting-age": 56}, 900), ({**NEW, "starting-age": 60}, 900),
    ({**NEW, "starting-age": 61}, 1073.07), ({**NEW, "starting-age": 66}, 1328.58), ({**NEW, "starting-age": 71}, 1743.75),
    ({**NEW, "covers-two-lives": "yes", "starting-age": 65, "other-starting-age": 45}, 680.49), ({**NEW, "covers-two-lives": "yes", "starting-age": 65, "other-starting-age": 46}, 774.99),
    ({**NEW, "covers-two-lives": "yes", "starting-age": 65, "other-starting-age": 56}, 900), ({**NEW, "covers-two-lives": "yes", "starting-age": 65, "other-starting-age": 66}, 1073.07),
    ({**NEW, "covers-two-lives": "yes", "starting-age": 65, "other-starting-age": 76}, 1328.58),
    ({**OLD, "taxable-amount": 20000}, 4000), ({**OLD, "taxable-amount": 24000}, 1430.76),  # box 2a when it is less
])
def test_how_much_comes_back_tax_free(facts: dict[str, Any], free: float) -> None:
    everything, taxed, says, _ = _line(facts)
    assert says == [] and taxed == int(24000 - free + 0.5)
    assert everything == (24000 if free else None)


def test_each_fact_is_asked_only_when_it_matters() -> None:
    def asks(facts: dict[str, Any], **more: Any) -> list[str]:
        return sorted(says.partition("?")[0] for says in _line({**facts, **{k.replace("_", "-"): v for k, v in more.items()}})[2])

    taxable, left = "How much of box 1 of this Form 1099-R is taxable", "How much already taxed money in this pension hadn't come back tax free yet at the start of 2025"
    started, each = "Did this pension start in 2025", "How much of each monthly payment from this pension comes back tax free"
    two, age = "Does this pension keep paying another person for life, such as a spouse, after the first one dies", "How old was the person this pension was set up for when it started in 2025"
    assert asks({}) == [left, taxable]
    assert asks({}, cost_left=0) == asks({}, taxable_amount=24000) == asks({}, taxable_amount=0, cost_left=31000) == []
    assert asks({}, cost_left=17000) == [started]
    assert asks({}, cost_left=17000, started_in_2025="no") == [each]
    assert asks({}, cost_left=17000, started_in_2025="yes") == [two, age]
    assert asks({k: v for k, v in NEW.items() if k != "months-paid"}) == ["How many months of 2025 did this pension pay you for"]
    assert _line({}, box1=0)[2] == []
    # Box 2a is already as low as the worksheet could make it.
    assert _line({"cost-left": 4000, "taxable-amount": 20000})[1:3] == (20000, [])
    # One payment brings back all that is left, however many there were.
    assert _line({**OLD, "cost-left": 50})[1] == 23950 and _line({**OLD, "cost-left": 50})[3] == set()
    assert _line({"taxable-amount": 600}, box1=0)[1] is None


@pytest.mark.parametrize("facts", [
    {**NEW, "covers-two-lives": "yes"},                 # the other age is missing
    {**OLD, "taxable-amount": 25000},                   # box 2a above box 1
    {"cost-left": 0, "taxable-amount": 20000},          # nothing left to come back, and not all taxed
    {**OLD, "cost-left": 1000, "taxable-amount": 20000},
])
def test_facts_that_cannot_be_right_are_asked_for_again(facts: dict[str, Any]) -> None:
    assert _line(facts)[1] is None and _line(facts)[2]


def test_twelve_months_are_assumed_on_record_only_for_a_pension_from_before_2025() -> None:
    assert _line(OLD)[3] == {"months-paid"}
    assert _line({**OLD, "months-paid": 12})[3] == _line(NEW)[3] == _line({"cost-left": 0})[3] == _line({"taxable-amount": 24000})[3] == set()


def test_money_from_a_plan_that_is_not_a_pension_still_needs_its_taxable_amount() -> None:
    for code, facts in (("1", {}), ("G", {"cost-left": 5000})):
        says = _line(facts, code=code)[2]
        assert len(says) == 1 and says[0].startswith("How much of box 1 of this Form 1099-R is taxable")


def test_code_1_can_be_equal_payments_for_life() -> None:
    assert _line({**OLD, "taxable-amount": 24000}, code="1", answers={"ira.early-withdrawal-exception": "yes"})[1] == 22569
    assert _line({"cost-left": 17000}, code="1")[2][0].startswith("Did this pension start in 2025")


def test_payments_for_life_cannot_be_rolled_over() -> None:
    """26 USC 402(c)(4)(A)."""
    answers = {"ira.withdrawal-not-all-taxed": "yes", "retirement.left-out-for-another-reason": "no"}
    _, taxed, says, _ = _line({**OLD, "f1099r.rolled-over": 10000}, answers=answers)
    assert taxed is None and any("rolled over" in s for s in says)
    # Nor once all of the already taxed money has come back, and nothing is asked about it.
    assert _line({**OLD, "cost-left": 0, "f1099r.rolled-over": 10000}, answers=answers)[1] is None
    assert not any("rolled over into" in s for s in _line(OLD, answers=answers)[2])
    for code in ("1", "2", "4", "7"):  # code 1 can be equal payments for life too
        for said in ({"covers-two-lives": "yes"}, {"months-paid": 9}):
            known = {"taxable-amount": 24000, **said, "f1099r.rolled-over": 10000}
            assert _line(known, code=code, answers=answers)[1] is None
    assert _line({"taxable-amount": 24000, "f1099r.rolled-over": 10000}, answers=answers)[:2] == (24000, 14000)
