"""One statement that nothing was sold settles every other one about sales. Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_investment_sales_live import GAIN, PRIOR, _run
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

E = "exception1."
SOLD_NOTHING, NO_LOSS, NO_DEFERRAL, NO_SPECIAL = (
    E + "only-box2a-capital-gains", E + "no-capital-losses", E + "no-qof-deferral", E + "no-boxes-2b-2c-2d")
STATEMENT = "You had no capital gains or losses besides what box 2a of your Forms 1099-DIV shows"
ABOUT_SALES = (
    "You have no capital losses.", "You have no sale that goes on Form 8949.", "You sold nothing whose basis wasn't reported",
    "No Form 1099-B shows a wrong basis.", "You sold no stocks or other securities without a Form 1099-B", "None of your gain is from collectibles",
    "You have no other capital gain or loss, such as from a Schedule K-1",
    "Every sale on your Form 8949 is one this return works out", "For every sale whose basis wasn't reported to the IRS",
)
ABOUT_DISTRIBUTIONS = ("You aren't putting off a gain through a qualified opportunity fund.", "No Form 1099-DIV has an amount in box 2b, 2c or 2d.")
LINE_7A, TAX = "form1040.line-7a", "form1040.line-16"


def _model(answers: dict[str, Any] | None = None, distribution: int = 0) -> dict[str, Any]:
    r = Return()
    _wages(r, 60000, 0)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    if distribution:
        fund = {"payer": r.entity("fund", "dividend-payer", "Demo fund"),
                "statement": r.entity("1099div", "1099div-statement", "Demo 1099-DIV")}
        r.member("f1099div.1a", "f1099div.box1a-ordinary", fund, 1000)
        r.member("f1099div.2a", "f1099div.box2a-capital-gain-distribution", fund, distribution)
    for fact, value in (answers or {}).items():
        r.answer(fact, value)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: dict[str, Any] = saved["model"]
    return model


def _line(model: dict[str, Any], line: str) -> dict[str, Any]:
    [found] = [s["resolved"] for s in model["sections"] if s["field"]["id"] == P + line]
    return dict(found)


def _sentences(line: dict[str, Any]) -> list[str]:
    return [row["sentence"] for row in line.get("reasons", [])]


def _listed(model: dict[str, Any], statements: tuple[str, ...]) -> list[str]:
    tree = str(model["assumptionTree"])
    return [one for one in statements if one in tree]


def test_one_statement_covers_everything_about_sales() -> None:
    model = _model()
    assert _line(model, LINE_7A)["value"] == 0 and _line(model, TAX)["value"] == 5075
    assert STATEMENT in str(model["assumptionTree"])
    assert _listed(model, ABOUT_SALES + ABOUT_DISTRIBUTIONS) == []


def test_a_gain_a_fund_paid_brings_only_what_can_change_it() -> None:
    model = _model(distribution=500)
    assert _line(model, LINE_7A)["value"] == 500
    assert _listed(model, ABOUT_SALES) == [] and _listed(model, ABOUT_DISTRIBUTIONS) == list(ABOUT_DISTRIBUTIONS)


@pytest.mark.parametrize("answers", [
    {NO_LOSS: "no"}, {NO_DEFERRAL: "no"}, {NO_SPECIAL: "no"}, {SOLD_NOTHING: "no"},
    {SOLD_NOTHING: "yes", NO_LOSS: "no"}, {SOLD_NOTHING: "yes", NO_DEFERRAL: "no"},
    {"schedule-d-boundary.no-other-schedule-d-sources": "no"}, {"schedule-d-boundary.no-1099da-or-qof": "no"},
    {SOLD_NOTHING: "yes", "schedule-d-boundary.no-other-schedule-d-sources": "no"},
    {SOLD_NOTHING: "yes", "f1099b.code-b-sold.source-closure": "yes"},
    {SOLD_NOTHING: "yes", "f8949.no1099b-sold.source-closure": "yes"},
])
def test_what_the_person_said_is_never_covered_over(answers: dict[str, str]) -> None:
    model = _model(answers, distribution=500)
    for line in (LINE_7A, TAX):
        assert _line(model, line)["disposition"] == "blocked", line


def test_with_nothing_assumed_the_one_question_is_enough() -> None:
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "capital-gains", "value": "off"}]},
           "schedule-d-boundary.no-inbound-capital-loss-carryovers": "yes"}
    [asked] = _line(_model(off), LINE_7A)["reasons"]
    assert "no capital gains or losses in 2025 other than" in asked["sentence"]
    assert _line(_model({**off, SOLD_NOTHING: "yes"}), LINE_7A)["value"] == 0
    # With a gain a fund paid, two more can change it.
    assert len(_line(_model({**off, SOLD_NOTHING: "yes"}, distribution=500), LINE_7A)["reasons"]) == 2


def test_a_recorded_sale_already_means_schedule_d_is_needed() -> None:
    lines = _run({"posture.ordinary-defaults": {"default": "off", "overrides": []}}, ("f1099b.covered-lt", GAIN))
    asked = {sentence for line in lines.values() if isinstance(line, dict) for sentence in _sentences(line)}
    assert asked and not [one for one in asked if any(about in one for about in (
        "no capital gains or losses in 2025 other than", "no capital losses in 2025", "defer any capital gain", "box 2b, 2c or 2d"))]
    assert lines["form1040.line-7b"]["disposition"] == "guard_inapplicable"


@pytest.mark.parametrize("fact,asked", [
    ("schedule-d-boundary.no-form8949-sources", "no transaction or adjustment to report on Form 8949"),
    (NO_LOSS, "no capital losses in 2025"),
])
def test_what_the_person_said_and_has_not_recorded_is_named_and_not_contradicted(fact: str, asked: str) -> None:
    model = _model({fact: "no", **({SOLD_NOTHING: "yes"} if fact != NO_LOSS else {})})
    for line in (LINE_7A, TAX):
        assert _line(model, line)["disposition"] == "blocked"
        assert asked in _sentences(_line(model, line))[0], line
    assert STATEMENT not in str(model["assumptionTree"])


@pytest.mark.parametrize("fact", [NO_DEFERRAL, NO_SPECIAL])
def test_a_sale_does_not_hide_a_gain_put_off_or_a_special_amount(fact: str) -> None:
    lines = _run({fact: "no"}, ("f1099b.covered-lt", GAIN))
    assert lines[LINE_7A]["disposition"] == lines[TAX]["disposition"] == "blocked"


def test_a_loss_carried_over_brings_back_no_question_about_sales() -> None:
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "capital-gains", "value": "off"}]}}
    lines = _run({**PRIOR, **off, SOLD_NOTHING: "yes", "schedule-d-boundary.no-inbound-capital-loss-carryovers": "no"})
    assert not [one for one in _sentences(lines[LINE_7A]) if "Form 8949" in one or "Schedule K-1" in one]


def test_withholding_does_not_wait_for_whether_anything_was_sold() -> None:
    off = {"posture.ordinary-defaults": {"default": "on", "overrides": [{"scope": "capital-gains", "value": "off"}]},
           "f1099b.no-sale-box4-present": "no"}
    model = _model(off)
    assert _line(model, LINE_7A)["disposition"] == "blocked"
    assert _line(model, "form1040.line-25b")["value"] == 0
