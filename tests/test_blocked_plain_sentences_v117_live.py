"""A blocked line with questions shows its v117 sentence and hides the v116 one.

The synthetic base return does not record whether the taxpayer was born before
January 2, 1961. Line 12d's box for that question is blocked, and the block has
a question. Core v116 stores the age-or-blindness sentence, which the page does
not draw. Core v117 stores the filer-voice sentence, which the page draws. The
same assertion against the v116 page fails.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from tests.helpers import current_core_returns as ccr
from tests.test_blocked_text_with_questions_t1 import _line_text, _render_batch, _slice_blocked_line
from tools import recorded_replay as rr

pytestmark = pytest.mark.live

BOX = "tax.us.2025.form1040.line-12d-you-age"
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


def _without_sentence(section: dict[str, Any]) -> dict[str, Any]:
    copy_section = copy.deepcopy(section)
    field = copy_section["field"]
    field.pop("version", None)
    field["dispositions"]["blocked"].pop("explain", None)
    return copy_section


def test_v117_draws_the_age_box_sentence_and_v116_does_not() -> None:
    acts = _acts()
    saved = {
        version: rr.saved_output(version, acts, "demo.bps.t1.age-box")
        for version in ("v116", "v117")
    }
    assert saved["v116"]["outcome"] == "success", saved["v116"]
    assert saved["v117"]["outcome"] == "success", saved["v117"]
    sections = {version: _section(saved[version]["model"]) for version in saved}
    assert sections["v116"]["resolved"]["disposition"] == "blocked"
    assert sections["v117"]["resolved"]["disposition"] == "blocked"
    assert sections["v116"]["resolved"].get("questionRefs")
    assert sections["v117"]["resolved"].get("questionRefs")
    assert sections["v116"]["field"]["dispositions"]["blocked"]["explain"] == OLD
    assert sections["v117"]["field"]["dispositions"]["blocked"]["explain"] == NEW
    assert sections["v116"]["field"]["version"] == "v1"
    assert sections["v117"]["field"]["version"] == "v2"
    assert _without_sentence(sections["v116"]) == _without_sentence(sections["v117"])

    reports = _render_batch([
        ("v116", _slice_blocked_line(saved["v116"]["model"], sections["v116"])),
        ("v117", _slice_blocked_line(saved["v117"]["model"], sections["v117"])),
    ])
    for version in ("v116", "v117"):
        assert reports[version]["section_errors"] == 0, reports[version]
    assert NEW not in _line_text(reports["v116"])
    assert OLD not in _line_text(reports["v116"])
    assert NEW in _line_text(reports["v117"])
    assert OLD not in _line_text(reports["v117"])
