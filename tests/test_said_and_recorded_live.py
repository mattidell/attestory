"""What the person said about sales is judged against the sales on record. Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_investment_sales_live import GAIN, UNCOVERED, _run, _says
from tests.test_nothing_sold_live import ABOUT_DISTRIBUTIONS, NO_DEFERRAL, NO_LOSS, NO_SPECIAL, _line, _listed, _model

pytestmark = pytest.mark.live

NOTHING_ON_8949 = "schedule-d-boundary.no-form8949-sources"
LINES = ("form1040.line-7a", "form1040.line-16")
Sale = tuple[str, dict[str, Any]]


def _covered(proceeds: int, basis: int, wash: int = 0) -> Sale:
    sale = {**GAIN, "proceeds": proceeds, "basis": basis}
    if not wash:
        return "f1099b.covered-lt", sale
    return "f1099b.covered-w-lt", {**sale, "box_1g_wash_sale_adjustment": "yes", "box_1g_wash_sale_disallowed_amount": wash}


GAINED: Sale = ("f1099b.covered-lt", GAIN)


@pytest.mark.parametrize(("fact", "names"), [
    (NO_LOSS, "no capital losses in 2025"),
    (NOTHING_ON_8949, "no transaction or adjustment to report on Form 8949"),
    (NO_DEFERRAL, "did not defer any capital gain"),
    (NO_SPECIAL, "box 2b, 2c or 2d"),
])
def test_one_recorded_gain_does_not_answer_for_something_else(fact: str, names: str) -> None:
    lines = _run({fact: "no"}, GAINED)
    assert {lines[line]["disposition"] for line in LINES} == {"blocked"}
    assert any(names in sentence for _, sentence in _says(lines))
    assert "schedule-d" not in lines["attached"]


@pytest.mark.parametrize(("fact", "sales", "gain"), [
    (NO_LOSS, (_covered(1000, 3000),), -2000),
    (NO_LOSS, (GAINED, _covered(1000, 1500)), 2800),
    (NO_LOSS, (_covered(1000, 3000, wash=2000),), 0),
    (NOTHING_ON_8949, (("f1099b.noncovered-lt", UNCOVERED),), 1800),
], ids=["a-loss", "a-loss-inside-a-gain", "a-loss-all-disallowed", "a-sale-on-form-8949"])
def test_a_recorded_sale_of_that_kind_answers_for_it(fact: str, sales: tuple[Sale, ...], gain: int) -> None:
    lines = _run({fact: "no"}, *sales)
    assert lines["form1040.line-7a"]["value"] == gain
    assert lines["form1040.line-16"]["disposition"] == "published_value"
    assert "schedule-d" in lines["attached"]


def test_no_opportunity_fund_settles_whether_a_gain_was_put_off() -> None:
    model = _model(distribution=500)
    assert _line(model, "form1040.line-7a")["value"] == 500
    assert _listed(model, ABOUT_DISTRIBUTIONS) == [ABOUT_DISTRIBUTIONS[1]]
