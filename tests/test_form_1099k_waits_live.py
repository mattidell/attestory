"""A line that waits on a Form 1099-K asks the one question that comes next, on every line it holds.

Synthetic ``demo.*`` returns only.
"""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return

pytestmark = pytest.mark.live

ERROR, REPORTED = "f1099k.error-or-personal-loss-amount", "f1099k.already-reported-amount"
ASK_ERROR, ASK_REPORTED = "included in error, or was for personal items", "is for sales or other income already on this return"
BOX4 = "f1099k.box4-withholding"
LINES = ("schedule1.line-10", "form1040.line-9", "form1040.line-15", "form1040.line-34")
WITHHELD = "form1040.line-25b"


def _lines(assumptions: str, *forms: dict[str, float | None]) -> dict[str, tuple[Any, list[str]]]:
    """Each line's value and what it asks, with one Form 1099-K of $900 for each set of answers.

    Box 4 is $0 unless the answers say otherwise; None leaves it blank.
    """
    r = Return()
    slip = {"employer": r.entity("employer", "employer", "Demo employer"), "w2-slip": r.entity("w2", "w2-slip", "Demo W-2")}
    r.member("w2", "w2.box1-wages", slip, 50000)
    r.member("w2-box2", "w2.box2-withholding", slip, 4000)
    for index, answers in enumerate(forms):
        keys = {"payer": r.entity(f"app-{index}", "1099k-platform", f"Demo app {index}"),
                "statement": r.entity(f"1099k-{index}", "1099k-statement", f"Demo 1099-K {index}")}
        r.member("f1099k", "f1099k.box1a-gross-amount", keys, 900)
        for fact, value in ({BOX4: 0} | answers).items():
            if fact != BOX4:
                r.answer(fact, value, keys)
            elif value is not None:
                r.member("f1099k.b4", BOX4, keys, value)
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    r.answer("posture.ordinary-defaults", {"default": "on", "overrides": [{"scope": "f1099k-statement", "value": assumptions}]})
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    found = {s["field"]["id"].removeprefix(P): s["resolved"] for s in saved["model"]["sections"]}
    return {line: (found[line].get("value"), [reason["sentence"] for reason in found[line].get("reasons", [])])
            for line in (*LINES, WITHHELD)}


@pytest.mark.parametrize("assumptions", ["on", "off"])
@pytest.mark.parametrize(("answers", "asks"), [
    ({}, ASK_ERROR), ({REPORTED: 900}, ASK_ERROR), ({ERROR: 400}, ASK_REPORTED), ({ERROR: 1000}, ASK_ERROR),
])
def test_every_line_asks_the_one_question_that_comes_next(assumptions: str, answers: dict[str, float | None], asks: str) -> None:
    lines = _lines(assumptions, answers)
    assert lines.pop(WITHHELD) == (0, [])
    for line, (value, [sentence]) in lines.items():
        assert value is None, line
        assert asks in sentence, line


@pytest.mark.parametrize("answers", [{ERROR: 900}, {ERROR: 400, REPORTED: 500}, {ERROR: 0, REPORTED: 900}])
def test_amounts_that_add_up_to_box_1a_settle_it(answers: dict[str, float | None]) -> None:
    lines = _lines("off", answers)
    assert lines["form1040.line-9"] == (50000, [])
    assert all(asks == [] for _, asks in lines.values())


def test_each_form_is_asked_about_on_its_own() -> None:
    _, asks = _lines("off", {}, {ERROR: 400}, {ERROR: 900})["form1040.line-9"]
    assert sorted(ASK_ERROR in sentence for sentence in asks) == [False, True]


def test_box_4_left_blank_is_zero_or_asked_for_when_assumptions_are_off() -> None:
    blank: dict[str, float | None] = {ERROR: 900, BOX4: None}
    assert _lines("on", blank)[WITHHELD] == (0, [])
    lines = _lines("off", blank)
    for line in (WITHHELD, "form1040.line-34"):
        value, [sentence] = lines[line]
        assert value is None, line
        assert sentence.startswith("What federal income tax was withheld in box 4 of this Form 1099-K"), line
    assert _lines("on", blank, {ERROR: 900, BOX4: 120})[WITHHELD] == (120, [])


@pytest.mark.parametrize(("assumptions", "asked"), [("on", 1), ("off", 2)])
def test_a_box_4_that_cannot_be_read_does_not_ask_about_another_forms_blank(assumptions: str, asked: int) -> None:
    value, asks = _lines(assumptions, {ERROR: 900, BOX4: None}, {ERROR: 900, BOX4: 1.234})[WITHHELD]
    assert (value, len(asks)) == (None, asked)
