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
# $31,000 already taxed, for a pension that started at 65 in 2015 and pays one person.
PLAN = {"cost": 31000, "start-date": "2015-03-01", "starting-age": 65, "covers-two-lives": "no", "recovered-before": 14000}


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


@pytest.mark.parametrize(("change", "free"), [
    ({}, 1430.77),                                                            # 31,000 / 260 x 12
    ({"covers-two-lives": "yes", "starting-age": 130}, 1200),                 # both lives, together 130: 310 payments
    ({"covers-two-lives": "yes", "starting-age": 110}, 907.32), ({"covers-two-lives": "yes", "starting-age": 111}, 1033.33),
    ({"covers-two-lives": "yes", "starting-age": 140}, 1430.77), ({"covers-two-lives": "yes", "starting-age": 141}, 1771.43),
    ({"starting-age": 55}, 1033.33), ({"starting-age": 56}, 1200), ({"starting-age": 60}, 1200), ({"starting-age": 61}, 1430.77),
    ({"starting-age": 66}, 1771.43), ({"starting-age": 71}, 2325),
    ({"months-paid": 5}, 596.15),
    ({"recovered-before": 30000}, 1000), ({"recovered-before": 31000}, 0),    # only what hasn't come back yet
    ({"start-date": "1997-12-31"}, 1430.77), ({"start-date": "1996-11-19"}, 1430.77),
    ({"start-date": "1996-11-18"}, 1550), ({"start-date": "1987-01-01"}, 1550),            # 240 payments
    ({"start-date": "1986-12-31", "recovered-before": 31000}, 1550),          # before 1987 it goes on for life
    ({"start-date": "2025-04-01", "months-paid": 9}, 1073.08),                # nothing came back before it started
    ({"taxable-amount": 20000}, 4000), ({"taxable-amount": 24000}, 1430.77),  # box 2a when it is less
])
def test_how_much_comes_back_tax_free(change: dict[str, Any], free: float) -> None:
    everything, taxed, says, _ = _line({**PLAN, **change})
    assert says == [] and taxed == int(24000 - free + 0.5)
    assert everything == (24000 if free else None)


def test_each_fact_is_asked_only_when_it_matters() -> None:
    def asks(**facts: Any) -> list[str]:
        return sorted(says.partition("?")[0] for says in _line({k.replace("_", "-"): v for k, v in facts.items()})[2])

    taxable, cost = "How much of box 1 of this Form 1099-R is taxable", "How much already taxed money had the worker put into this plan when the pension started"
    assert asks() == [cost, taxable]
    assert asks(cost=0) == asks(taxable_amount=24000) == []
    assert asks(cost=31000) == ["How old was the retiree when this pension started", "When did this pension start"]
    early = {"cost": 31000, "starting_age": 65}
    assert asks(**early, start_date="1997-06-01") == ["How much of the already taxed money in this pension had come back tax free before 2025"]
    assert asks(**early, start_date="2015-03-01", recovered_before=0) == [
        "Does this pension keep paying another person for life, such as a spouse, after the retiree dies"]
    assert asks(**early, start_date="2025-04-01", covers_two_lives="no") == ["How many months of 2025 did this pension pay you for"]
    assert asks(**early, start_date="1986-08-01") == []
    assert asks(**early, start_date="1986-07-01") == [taxable]
    assert asks(**PLAN_FACTS, recovered_before=31001) == ["How much of the already taxed money in this pension had come back tax free before 2025"]


PLAN_FACTS = {"cost": 31000, "start_date": "2015-03-01", "starting_age": 65, "covers_two_lives": "no"}


@pytest.mark.parametrize("change", [{"starting-age": 130}, {"start-date": "2026-01-01"}, {"start-date": "1990-01-01", "starting-age": 130}])
def test_facts_that_cannot_be_right_are_asked_for_again(change: dict[str, Any]) -> None:
    assert _line({**PLAN, **change})[1] is None and _line({**PLAN, **change})[2]


def test_all_of_a_pension_with_nothing_already_taxed_is_taxed() -> None:
    assert _line({"cost": 0})[:2] == (None, 24000)


def test_twelve_months_are_assumed_on_record_only_for_a_pension_from_before_2025() -> None:
    assert _line(PLAN)[3] == {"months-paid"}
    assert _line({**PLAN, "months-paid": 12})[3] == _line({"cost": 0})[3] == _line({"taxable-amount": 24000})[3] == set()


def test_money_from_a_plan_that_is_not_a_pension_still_needs_its_taxable_amount() -> None:
    for code in ("1", "G"):
        says = _line({"cost": 5000}, code=code)[2]
        assert len(says) == 1 and says[0].startswith("How much of box 1 of this Form 1099-R is taxable")


def test_what_is_worked_out_can_be_rolled_over() -> None:
    answers = {"ira.withdrawal-not-all-taxed": "yes", "retirement.left-out-for-another-reason": "no"}
    assert _line({**PLAN, "f1099r.rolled-over": 10000}, answers=answers)[:2] == (24000, 12569)
