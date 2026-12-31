"""Income over the earned income credit limit for every child listed settles it. Synthetic ``demo.*`` returns only."""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_statements_that_matter_live import _line
from tools import reference_outputs as ro
from tools.generate_stage3_scenarios import Return, _wages

pytestmark = pytest.mark.live

CREDIT, LINE_2, LINE_5, LINE_6 = "form1040.line-27a", *(f"form.eic-worksheet-a.line-{line}" for line in (2, 5, 6))
ONLY_FOR_THE_CREDIT = "This child lived with you in the United States for more than half of 2025."


def _model(wages: int, *children: dict[str, str], status: str = "single", asked: bool = False) -> dict[str, Any]:
    """One parent, or two on a joint return, whose only income is wages, with each child's own answers."""
    r = Return()
    _wages(r, wages, 0)
    for index, answers in enumerate(children):
        child = {"child": r.entity(f"child-{index}", "eic-child", f"Demo child {index}")}
        r.member("eic.child-roster", "eic.child.relationship", child, "yes")
        r.answer("birth-date.child", "2015-06-15", child)
        for fact, value in answers.items():
            r.answer(fact, value, child)
    r.answer("rounding.convention", "half_up", prefix="")
    r.answer("filing-status", status)
    r.answer("birth-date.taxpayer", "1985-06-15")
    if status == "married_filing_jointly":
        r.answer("birth-date.spouse", "1985-06-15")
    if asked:
        r.answer("posture.ordinary-defaults", {"default": "off", "overrides": []})
    saved = ro.run_saved(ro.materialize(r.person(), record_settings=False))
    assert saved["outcome"] == "success", saved
    model: dict[str, Any] = saved["model"]
    return model


@pytest.mark.parametrize(("status", "children", "limit"), [
    ("single", 1, 50434), ("single", 2, 57310), ("single", 3, 61555), ("single", 4, 61555),
    ("married_filing_jointly", 1, 57554), ("married_filing_jointly", 2, 64430),
])
def test_at_the_limit_no_answer_about_a_child_is_read(status: str, children: int, limit: int) -> None:
    under, at = (_model(wages, *[{}] * children, status=status) for wages in (limit - 1, limit))
    assert ONLY_FOR_THE_CREDIT in str(under["assumptionTree"]) and ONLY_FOR_THE_CREDIT not in str(at["assumptionTree"])
    assert [_line(at, line)["value"] for line in (CREDIT, LINE_2, LINE_5, LINE_6)] == [0, 0, 0, 0]


def test_a_listed_child_who_may_not_count_is_still_asked_about() -> None:
    """With $52,000, one child who counts is over the limit and two are under it."""
    no_number = {"eic.child.ssn": "no"}
    assert _line(_model(52000, {}, {}), CREDIT)["value"] > 0
    both = _model(52000, {}, no_number)
    assert _line(both, CREDIT)["value"] == 0 and ONLY_FOR_THE_CREDIT in str(both["assumptionTree"])


def test_over_the_limit_nothing_is_asked_for_the_credit() -> None:
    assert _line(_model(20000, {}, asked=True), CREDIT)["disposition"] == "blocked"
    says = str(_model(75000, {}, asked=True)["questionGroups"])
    assert "valid for the earned income credit" not in says and "live with you in the United States" not in says
