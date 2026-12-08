"""A blocked line with questions shows its own plain sentence.

The synthetic base return does not record whether the taxpayer was born before
January 2, 1961. Line 12d's box for that question is blocked, and the block has
a question. Core v117 replaced the stored age-or-blindness sentence, which the
page does not draw, with a filer-voice sentence, which it draws. The run is on
the current core (v1).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.helpers import current_core_returns as ccr
from tests.test_answer_explanations_live import _run
from tests.test_blocked_text_with_questions_t1 import _line_text, _render_batch, _slice_blocked_line

pytestmark = pytest.mark.live

BOX = "tax.us.2025.form1040.line-12d-you-age"
AGE = "tax.us.2025.taxpayer-over-65"
OLD = "line 12d is blocked because an age or blindness answer is missing"
NEW = (
    "The box 'You were born before January 2, 1961' has no value yet. "
    "It is waiting for whether you were born before January 2, 1961."
)


def _acts() -> list[dict[str, Any]]:
    return list(ccr.base_return())


def _section(model: dict[str, Any]) -> dict[str, Any]:
    found: list[dict[str, Any]] = [
        section for section in model.get("sections") or []
        if (section.get("field") or {}).get("id") == BOX
    ]
    assert len(found) == 1
    return found[0]


def test_draws_the_age_box_sentence() -> None:
    # The age answer is withheld, so the finish does not copy it from the base return.
    model = _run("bps.age-box", _acts(), withhold=(AGE,))
    section = _section(model)
    assert section["resolved"]["disposition"] == "blocked"
    assert section["resolved"].get("questionRefs")
    assert section["field"]["dispositions"]["blocked"]["explain"] == NEW

    reports = _render_batch([("v1", _slice_blocked_line(model, section))])
    assert reports["v1"]["section_errors"] == 0, reports["v1"]
    assert NEW in _line_text(reports["v1"])
    assert OLD not in _line_text(reports["v1"])
