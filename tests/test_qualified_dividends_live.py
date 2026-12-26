"""Qualified dividends and capital gain distributions: the tax comes out with nothing more asked.

Synthetic ``demo.*`` returns only. The expected tax is figured here from the 2025 Tax Table's
$50 rows and the Qualified Dividends and Capital Gain Tax Worksheet, for a single person.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

STANDARD_DEDUCTION = 15750
BRACKETS = ((0, "0.10"), (11925, "0.12"), (48475, "0.22"), (103350, "0.24"), (197300, "0.32"), (250525, "0.35"), (626350, "0.37"))
ZERO_RATE_UP_TO, FIFTEEN_UP_TO = 48350, 533400


def _dollars(amount: Decimal) -> int:
    return int(amount.quantize(Decimal(1), ROUND_HALF_UP))


def _ordinary(income: int) -> Decimal:
    """Tax Table below $100,000 (the middle of the $50 row), the rate schedule above it."""
    base = Decimal(income)
    if 25 <= income < 100000:
        width = 50 if income >= 3000 else 25
        base = Decimal(income // width * width) + Decimal(width) / 2
    tax = Decimal(0)
    for index, (start, rate) in enumerate(BRACKETS):
        end = Decimal(BRACKETS[index + 1][0]) if index + 1 < len(BRACKETS) else base
        tax += max(Decimal(0), min(base, end) - start) * Decimal(rate)
    return tax.quantize(Decimal(1), ROUND_HALF_UP) if income < 100000 else tax


def _tax(taxable: int, preferential: int) -> int:
    preferential = min(preferential, taxable)
    ordinary = taxable - preferential
    zero = max(0, min(taxable, ZERO_RATE_UP_TO) - ordinary)
    fifteen = min(preferential - zero, max(0, min(taxable, FIFTEEN_UP_TO) - (ordinary + zero)))
    twenty = preferential - zero - fifteen
    split = _ordinary(ordinary) + Decimal(fifteen) * Decimal("0.15") + Decimal(twenty) * Decimal("0.20")
    return min(_dollars(split), _dollars(_ordinary(taxable)))


def _model(wages: int, *forms: tuple[int, int | None, int | None], answers: dict[str, str] | None = None) -> dict[str, Any]:
    """``forms``: boxes 1a, 1b and 2a of each Form 1099-DIV. A box of None is not recorded."""
    r = Return()
    job = {"employer": r.entity("employer", "employer", "Demo employer"), "w2-slip": r.entity("w2", "w2-slip", "Demo W-2")}
    r.member("w2", "w2.box1-wages", job, wages)
    r.member("w2-box2", "w2.box2-withholding", job, wages // 5)
    for index, boxes in enumerate(forms):
        keys = {"payer": r.entity(f"fund-{index}", "dividend-payer", f"Demo fund {index}"),
                "statement": r.entity(f"div-{index}", "1099div-statement", f"Demo 1099-DIV {index}")}
        for (family, box), amount in zip((("1a", "box1a-ordinary"), ("1b", "box1b-qualified"),
                                         ("2a", "box2a-capital-gain-distribution")), boxes):
            if amount is not None:
                r.member(f"f1099div.{family}", f"f1099div.{box}", keys, amount)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    for fact, value in (answers or {}).items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: dict[str, Any] = saved["model"]
    return model


def _values(model: dict[str, Any], *lines: str) -> list[Any]:
    found = {s["field"]["id"].removeprefix(P + "form1040.line-"): s["resolved"].get("value") for s in model["sections"]}
    return [found[line] for line in lines]


@pytest.mark.parametrize(("wages", "forms"), [
    (50000, ((1000, 400, None),)),             # qualified dividends alone, at 0%
    (50000, ((1000, 1000, 0),)),
    (90000, ((600, 600, None),)),              # all at 15%
    (90000, ((600, 600, 2000),)),              # with a capital gain distribution
    (90000, ((600, 0, 2000),)),                # a capital gain distribution alone
    (90000, ((600, None, None), (900, 300, 1500))),
    (30000, ((5000, 5000, 3000),)),            # all at 0%
    (560000, ((40000, 40000, 5000),)),         # all at 20%
    (62000, ((3000, 3000, 2000),)),            # across the 0% limit
    (540000, ((10000, 10000, 8000),)),         # across the 15% limit
])
def test_the_tax_is_worked_out(wages: int, forms: tuple[tuple[int, int | None, int | None], ...]) -> None:
    ordinary, qualified, gains = (sum(form[box] or 0 for form in forms) for box in range(3))
    taxable = wages + ordinary + gains - STANDARD_DEDUCTION
    assert _values(_model(wages, *forms), "15", "16") == [taxable, _tax(taxable, qualified + gains)]


def test_the_refund_is_reached_and_nothing_is_asked() -> None:
    model = _model(50000, (1000, 400, None))
    assert _values(model, "34")[0] > 0
    asked = {r["sentence"] for s in model["sections"] if s["field"]["id"] in {P + "form1040.line-16", P + "form1040.line-24"}
             for r in s["resolved"].get("reasons", ())}
    assert asked == set()


@pytest.mark.parametrize("answer", ["no-other-schedule-d-sources", "no-lines-18-19-sources", "no-1099da-or-qof"])
@pytest.mark.parametrize("forms", [(), ((1000, 400, 2000),)])
def test_another_gain_the_person_reported_stops_the_tax_and_says_why(
        answer: str, forms: tuple[tuple[int, int | None, int | None], ...]) -> None:
    model = _model(90000, *forms, answers={"schedule-d-boundary." + answer: "no"})
    assert _values(model, "7a", "16", "34") == [None, None, None]
    for name in ("7a", "16", "34"):
        [line] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == f"{P}form1040.line-{name}"]
        assert any("You said" in reason["sentence"] for reason in line["reasons"]), name
    # Schedule D may be needed, so nothing says it isn't, and nothing assumes box 2a is the only gain.
    assumed = {item["source"].removeprefix(P): item.get("value") for node in model["assumptionTree"]["nodes"].values()
               for item in node["assumed"]}
    assert assumed.get("exception1.only-box2a-capital-gains") != "yes"
    said_both = _model(90000, *forms, answers={"schedule-d-boundary." + answer: "no", "exception1.only-box2a-capital-gains": "yes"})
    for page, checked in ((model, False), (said_both, False), (_model(90000, *forms), True)):
        [line] = [s["resolved"] for s in page["sections"] if s["field"]["id"] == P + "form1040.line-7b"]
        assert (line["disposition"] == "published_categorical") is checked
    assert _values(_model(90000, *forms, answers={"schedule-d-boundary." + answer: "yes"}), "16") != [None]
