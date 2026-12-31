"""Investment sales: what a person is asked, and why a sale or an answer stops the return.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _covered, _wages

pytestmark = pytest.mark.live

SHORT, LONG = "capital-loss-carryover.short-term-entered", "capital-loss-carryover.long-term-entered"
NO_CARRYOVER = "schedule-d-boundary.no-inbound-capital-loss-carryovers"
ASKS_SHORT = "How much short-term capital loss do you carry over from 2024 to 2025"
ASKS_LONG = "How much long-term capital loss do you carry over from 2024 to 2025"
PRIOR = {"prior-return.form1040.line-15": 40000, "prior-return.schedule-d.line-7": -9000,
         "prior-return.schedule-d.line-15": 0, "prior-return.schedule-d.line-16": -9000,
         "prior-return.schedule-d.line-21": -3000}
GAIN = _covered(9400, 6100, "yes")
UNCOVERED = {"proceeds": 5000, "basis": 3200, "basis_reported_to_irs": "no", "long_term": "yes", "wash_disallowed": 0}


def _run(answers: dict[str, Any], *sales: tuple[str, dict[str, Any]], box4: str | None = None, same: bool = False) -> dict[str, Any]:
    """The saved lines of a single person with $62,000 of wages. ``same`` records one transaction twice."""
    r = Return()
    _wages(r, 62000, 6100)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    if sales:
        statement = r.entity("1099b", "f1099b-statement", "Demo Brokerage 1099-B")
        broker = r.entity("broker", "f1099b-broker", "Demo Brokerage")
        for i, (family, value) in enumerate(sales):
            if family.startswith("f8949"):
                own = {"sale": r.entity("item", "f8949-sale", "Demo guitar")}
            else:
                if i == 0 or not same:
                    transaction = r.entity(f"sale-{i}", "f1099b-transaction", "Demo fund" if i == 0 else "Demo stock")
                own = {"broker": broker, "statement": statement, "transaction": transaction}
            r.member(family, f"{family}-txn", own, value)
        if box4 is not None:
            r.answer("f1099b.statement-box4-withholding-reported", box4, {"statement": statement})
    for fact, value in answers.items():
        r.answer(fact, value, {"source-tax-year": "2024"} if fact.startswith("prior-return") else {})
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    attached = {row["artifact_id"].rpartition(".")[2]: row for row in saved["report"]["dispositions"]
                if ".rule.attachment." in row["artifact_id"]}
    return {**{section["field"]["id"].removeprefix(P): section["resolved"] for section in saved["model"]["sections"]},
            "attached": {name for name, row in attached.items() if row["disposition"] == "published"}}


def _says(lines: dict[str, Any], line: str = "form1040.line-7a") -> list[tuple[str | None, str]]:
    assert "value" not in lines[line], lines[line]
    return [(reason.get("saleLabel"), reason["sentence"]) for reason in lines[line].get("reasons", ())]


@pytest.mark.parametrize(("answers", "line7a", "line16"), [
    ({SHORT: 5000, LONG: 0}, -3000, -5000),
    ({SHORT: 1000, LONG: 1500}, -2500, -2500),
    ({SHORT: 0, LONG: 0}, 0, 0),
    ({NO_CARRYOVER: "no", SHORT: 0, LONG: 0}, 0, 0),
    ({NO_CARRYOVER: "yes", SHORT: 5000, LONG: 0}, -3000, -5000),
    (PRIOR, -3000, -6000),
    ({**PRIOR, SHORT: 5000, LONG: 0}, -3000, -5000),
], ids=["short-term", "both", "zero", "said-so-and-zero", "amount-beats-none", "2024-lines", "amount-beats-2024-lines"])
def test_a_carried_over_loss_settles(answers: dict[str, Any], line7a: int, line16: int) -> None:
    lines = _run(answers)
    assert (lines["form1040.line-7a"].get("value"), lines["schedule-d.line-16"].get("value")) == (line7a, line16)


@pytest.mark.parametrize(("answers", "questions"), [
    ({NO_CARRYOVER: "no"}, {ASKS_SHORT, ASKS_LONG}),
    ({SHORT: 5000}, {ASKS_LONG}),
    ({NO_CARRYOVER: "yes", SHORT: 5000}, {ASKS_LONG}),
    ({fact: value for fact, value in PRIOR.items() if "line-7" not in fact}, {"What does line 7 of your 2024 Schedule D show"}),
], ids=["has-one", "one-of-two", "none-but-one-of-two", "2024-lines-short-of-one"])
def test_a_carried_over_loss_asks_only_for_what_is_missing(answers: dict[str, Any], questions: set[str]) -> None:
    assert {sentence.partition("?")[0] for _, sentence in _says(_run(answers))} == questions


def test_2024_taxable_income_alone_opens_the_carryover() -> None:
    """It is on the return only for the carryover, so the other lines are asked for."""
    asked = {sentence for _, sentence in _says(_run({"prior-return.form1040.line-15": -2000}))}
    assert len(asked) == 4 and all("your 2024 Schedule D show?" in sentence for sentence in asked)


def test_a_carried_over_loss_needs_schedule_d() -> None:
    """The box that says Schedule D isn't needed stays unchecked."""
    assert _run({SHORT: 0, LONG: 0})["form1040.line-7b"]["disposition"].startswith("published")
    assert _run({SHORT: 100, LONG: 0})["form1040.line-7b"]["disposition"] == "guard_inapplicable"


def test_a_blank_box_4_means_nothing_was_withheld() -> None:
    sale = ("f1099b.covered-lt", GAIN)
    assert _run({}, sale)["form1040.line-25b"].get("value") == 0
    assert _run({}, sale, box4="no")["form1040.line-25b"].get("value") == 0
    (_, asked), = _says(_run({}, sale, box4="yes"), "form1040.line-25b")
    assert asked.startswith("Enter the federal income tax withheld in box 4 of each Form 1099-B")


@pytest.mark.parametrize(("sales", "label", "says"), [
    ([("f1099b.covered-lt", {**GAIN, "box_1f_market_discount": "yes"})], "Demo fund", "This sale is marked as ordinary income, market discount"),
    ([("f1099b.covered-lt", {**GAIN, "taxpayer_side_adjustment": "yes"})], "Demo fund", "This sale is marked as needing an adjustment you make yourself."),
    ([("f1099b.covered-lt", {**GAIN, "long_term": "no"})], "Demo fund", "This sale is recorded in the wrong group"),
    ([("f1099b.covered-lt", {**GAIN, "box_1g_wash_sale_adjustment": "yes"})], "Demo fund", "This sale shows a wash-sale loss disallowed in box 1g."),
    ([("f1099b.covered-lt", GAIN), ("f1099b.covered-st", {**GAIN, "long_term": "no"})], "Demo fund", "This sale is recorded twice"),
    ([("f1099b.noncovered-lt", UNCOVERED), ("f1099b.noncovered-st", {**UNCOVERED, "long_term": "no"})], "Demo fund", "This sale is recorded twice"),
], ids=["market-discount", "own-adjustment", "wrong-term", "wash-sale", "twice", "twice-uncovered"])
def test_a_sale_that_stops_the_return_is_named_and_says_why(
    sales: list[tuple[str, dict[str, Any]]], label: str, says: str,
) -> None:
    (named, sentence), = _says(_run({}, *sales, same=True))
    assert named == label and sentence.startswith(says)


@pytest.mark.parametrize("fact", ["no-other-schedule-d-sources", "no-lines-18-19-sources", "no-1099da-or-qof"])
def test_an_answer_that_stops_schedule_d_is_named(fact: str) -> None:
    """The question comes with it, so the answer can be changed, and Schedule D isn't attached short of a source."""
    lines = _run({f"schedule-d-boundary.{fact}": "no"}, ("f1099b.covered-lt", GAIN))
    assert "schedule-d" not in lines["attached"]
    says = _says(lines)
    assert [sentence.startswith("You said") for _, sentence in says] == [False, True]


UNREPORTED = {"proceeds": 700, "basis": 300, "long_term": "yes", "wash_disallowed": 0}
CORRECTED = {"proceeds": 5000, "basis": 3000, "corrected_basis": 3200, "long_term": "yes", "wash_disallowed": 0}


@pytest.mark.parametrize(("sale", "fact", "answer"), [
    (("f1099b.noncovered-lt", UNCOVERED), "sale-needs-other-adjustment", "yes"),
    (("f8949.no1099b-lt", UNREPORTED), "sale-needs-other-adjustment", "yes"),
    (("f1099b.code-b-lt", CORRECTED), "sale-needs-other-adjustment", "yes"),
    (("f1099b.noncovered-lt", UNCOVERED), "no-form8949-sources", "yes"),
], ids=["uncovered", "no-1099-b", "corrected-basis", "nothing-on-8949"])
@pytest.mark.parametrize("beside", [(), (("f1099b.covered-lt", GAIN),), (("f1099b.covered-st", {**GAIN, "long_term": "no"}),)],
                         ids=["alone", "beside-long-term", "beside-short-term"])
def test_an_answer_that_stops_form_8949_is_named(
    sale: tuple[str, dict[str, Any]], fact: str, answer: str, beside: tuple[tuple[str, dict[str, Any]], ...],
) -> None:
    lines = _run({f"schedule-d-boundary.{fact}": answer}, sale, *beside)
    assert not lines["attached"] & {"f8949", "schedule-d"}
    says = _says(lines)
    assert len(says) == 2 and says[1][1].startswith("You said")


def test_a_personal_item_sold_at_a_gain_goes_on_form_8949() -> None:
    lines = _run({}, ("f8949.no1099b-lt", UNREPORTED))
    assert (lines["schedule-d.line-10"].get("value"), lines["form1040.line-7a"].get("value")) == (400, 400)
    assert lines["attached"] >= {"f8949", "schedule-d"}
