"""Behaviour that used to start at a core version is on for core v1.

Before the Stage 2A squash these were gated on the adopted core's version
number (Box C/F sale question names from core v109; the Schedule D line 9
mixed blocker explanation from v91). The canonical core is v1, so a numeric
gate would switch them off. They key on the core package id only.
"""

from __future__ import annotations

from packages.derivation.presentation.questions.sale import _SaleQuestions
from packages.kernel.findings import FindingState
from packages.tax.core import CORE


def _sale_questions(adopted: tuple[str, str] | None) -> _SaleQuestions:
    return _SaleQuestions(adopted, FindingState(), frozenset(), [], {}, {})


def test_sale_question_names_are_on_for_the_core() -> None:
    assert _sale_questions(CORE).enabled
    assert not _sale_questions(("demo.other.package", "v1")).enabled
    assert not _sale_questions(None).enabled
