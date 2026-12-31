"""What the person said about sales is judged against the sales on record. Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_investment_sales_live import GAIN, PRIOR, UNCOVERED, _run, _says
from tests.test_nothing_sold_live import NO_DEFERRAL, NO_LOSS, NO_SPECIAL, SOLD_NOTHING, _line, _model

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
    says = [sentence for _, sentence in _says(lines)]
    assert names in says[0] and says[1].startswith("You ")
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


CARRIED = {"schedule-d-boundary.no-inbound-capital-loss-carryovers": "no", **PRIOR}


@pytest.mark.parametrize("sales", [(), (GAINED,)], ids=["alone", "beside-a-gain"])
def test_a_loss_carried_over_answers_for_a_loss(sales: tuple[Sale, ...]) -> None:
    said, unsaid = (_run({**CARRIED, **extra}, *sales) for extra in ({NO_LOSS: "no"}, {}))
    assert said["form1040.line-7a"]["disposition"] == "published_value"
    assert said["form1040.line-7a"]["value"] == unsaid["form1040.line-7a"]["value"]


@pytest.mark.parametrize("sales", [(), (GAINED,)], ids=["alone", "beside-a-gain"])
def test_every_answer_left_out_is_named_together(sales: tuple[Sale, ...]) -> None:
    lines = _run({NO_LOSS: "no", NOTHING_ON_8949: "no", NO_DEFERRAL: "no", NO_SPECIAL: "no"}, *sales)
    for line in LINES:
        says = " ".join(sentence for _, sentence in _says(lines, line))
        for name in ("no capital losses in 2025", "to report on Form 8949", "did not defer any capital gain", "box 2b, 2c or 2d"):
            assert name in says, (line, name)


@pytest.mark.parametrize("fact", [NOTHING_ON_8949, *(f"schedule-d-boundary.{kind}-in-class" for kind in (
    "noncovered", "form8949", "form8949-code-b"))])
def test_a_loss_carried_over_answers_for_nothing_else(fact: str) -> None:
    lines = _run({**CARRIED, NO_LOSS: "no", fact: "no"})
    for line in LINES:
        assert lines[line]["disposition"] == "blocked"
        says = " ".join(sentence for _, sentence in _says(lines, line))
        assert "Form 8949" in says or "basis was not reported" in says, says
        assert "no capital losses in 2025" not in says


def test_form_8949_is_not_filled_in_over_a_gain_put_off() -> None:
    sale = ("f1099b.noncovered-lt", UNCOVERED)
    assert _run({}, sale)["attached"] >= {"f8949", "schedule-d"}
    assert not _run({NO_DEFERRAL: "no"}, sale)["attached"] & {"f8949", "schedule-d"}


def test_putting_off_a_gain_is_its_own_question() -> None:
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "capital-gains", "value": "off"}]},
           "schedule-d-boundary.no-inbound-capital-loss-carryovers": "yes", SOLD_NOTHING: "yes", NO_SPECIAL: "yes"}
    assert _line(_model({**off, NO_DEFERRAL: "yes"}, distribution=500), LINES[0])["value"] == 500
    fund_only = _line(_model({**off, "schedule-d-boundary.no-1099da-or-qof": "yes"}, distribution=500), LINES[0])
    assert "did not defer any capital gain" in str(fund_only["reasons"])
