"""Boxes 1b and 5 of a Form 1099-DIV are part of box 1a. Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import P, Return, _wages

pytestmark = pytest.mark.live

ASKS_1B, ASKS_5 = "has more in box 1b (qualified dividends) than in box 1a", "Enter the section 199A dividends in box 5"
Form = tuple[int | None, int | None, int | None]


def _run(*forms: Form) -> dict[str, dict[str, Any]]:
    """Each form is boxes 1a, 1b and 5; None is a box that isn't recorded."""
    r = Return()
    _wages(r, 60000, 5000)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", "single")
    r.answer("birth-date.taxpayer", "1985-06-15")
    for index, form in enumerate(forms):
        keys = {"payer": r.entity(f"fund-{index}", "dividend-payer", f"Demo fund {index}"),
                "statement": r.entity(f"1099div-{index}", "1099div-statement", f"Demo 1099-DIV {index}")}
        for family, fact, amount in zip(("1a", "1b", "5"), ("box1a-ordinary", "box1b-qualified", "box5-section-199a-dividends"),
                                        form, strict=True):
            if amount is not None:
                r.member(f"f1099div.{family}", f"f1099div.{fact}", keys, amount)
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    return {s["field"]["id"].removeprefix(P): s["resolved"] for s in saved["model"]["sections"]}


@pytest.mark.parametrize("forms", [
    ((100, 101, None),),
    # Another form with plenty of ordinary dividends doesn't make up for it.
    ((100, 101, None), (5000, 0, None)),
])
def test_more_qualified_than_ordinary_dividends_on_one_form_waits(forms: tuple[Form, ...]) -> None:
    lines = _run(*forms)
    for line in ("form1040.line-3a", "form1040.line-16", "form1040.line-24"):
        assert lines[line]["disposition"] == "blocked" and ASKS_1B in str(lines[line]), line
    assert lines["form1040.line-3b"]["value"] == sum(form[0] or 0 for form in forms)


def test_more_section_199a_than_ordinary_dividends_on_one_form_waits() -> None:
    line = _run((100, 0, 101), (5000, 0, 0))["form1040.line-13a"]
    assert line["disposition"] == "blocked" and ASKS_5 in str(line)


def test_all_of_box_1a_can_be_qualified_or_section_199a() -> None:
    lines = _run((100, 100, None), (300, 0, 300))
    assert (lines["form1040.line-3a"]["value"], lines["form1040.line-3b"]["value"]) == (100, 400)
    assert lines["form1040.line-13a"]["value"] == 60


def test_a_form_with_no_box_1a_is_asked_for_that_box() -> None:
    line = _run((None, 50, None))["form1040.line-3a"]
    assert line["disposition"] == "blocked" and "but not box 1a" in str(line) and ASKS_1B not in str(line)
