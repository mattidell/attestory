"""Later-arm refs on a closure question.

The v75-versus-v76 question-round prototype compared two removed cores, and
its round-one checklist named per-field wash-sale questions the current core
replaced with one closure question per family. The probe that drove those
loops still assumes every closure mapping has a single ``family`` object;
three current mappings list ``families``. Those loops are history. What
remains is the in-process rule for when a later ref is recorded.
"""

from __future__ import annotations

from typing import Any

import pytest

from packages.derivation.evaluator import AccessLog, Environment, EvalBlocked, evaluate
from packages.derivation.presentation.questions.closure import _closure_question_reasons

def test_later_ref_is_recorded_only_when_a_compared_set_has_a_member() -> None:
    when = {
        "op": "any",
        "args": [
            {
                "op": "compare",
                "cmp": "eq",
                "left": {
                    "op": "count",
                    "name": "tax.us.2025.w2.box2-withholding",
                    "source_set": "tax.us.2025.w2-box2",
                },
                "right": {
                    "op": "count",
                    "name": "tax.us.2025.w2.box1-wages",
                    "source_set": "tax.us.2025.w2",
                },
            },
            {"op": "ref", "name": "tax.us.2025.w2.box2-withholding"},
        ],
    }

    def run(sources: dict[str, list[str]], flag: bool) -> EvalBlocked:
        environment = Environment(
            symbols={},
            sources=sources,
            closed_sets=frozenset(),
            parameters={},
            canon={},
            record_later_any_refs=flag,
        )
        with pytest.raises(EvalBlocked) as caught:
            evaluate(when, environment, AccessLog())
        return caught.value

    wages = {"tax.us.2025.w2.box1-wages": ["50000"]}
    off = run(wages, False)
    assert off.missing == ["tax.us.2025.w2-box2"]
    assert off.later_refs == []
    on = run(wages, True)
    assert on.missing == ["tax.us.2025.w2-box2", "tax.us.2025.w2.box2-withholding"]
    assert on.later_refs == ["tax.us.2025.w2.box2-withholding"]
    empty = run({}, True)
    assert empty.missing == ["tax.us.2025.w2-box2"]
    assert empty.later_refs == []


def test_mixed_closure_row_names_the_family_and_the_later_ref() -> None:
    family = "tax.us.2025.w2-box4"
    amount = "tax.us.2025.w2.box4-social-security"
    closure = "Have you recorded every Social Security tax withheld amount in box 4 of every Form W-2 you (and your spouse, on a joint return) received for 2025?"
    asked = "Enter the Social Security tax withheld."
    members = [
        {
            "schema": "source-closure-mapping.v1",
            "closure_question": closure,
            "family": {"id": family},
        },
        {
            "schema": "input-question.v1",
            "question": asked,
            "fact_type": {"id": amount},
        },
    ]
    row = {"code": "SOURCE_SET_UNCLOSED", "missing": [family, amount]}
    hidden = _closure_question_reasons(row, resolved_members=members, by_symbol={})
    assert hidden == []
    shown = _closure_question_reasons(
        row, resolved_members=members, by_symbol={}, later_any_arm_refs=True
    )
    assert [item["sentence"] for item in shown] == sorted([closure, asked])
    family_only = [
        member for member in members if str(member.get("schema", "")).startswith("source-closure-mapping.")
    ]
    closure_row = {"code": "SOURCE_SET_UNCLOSED", "missing": [family, amount]}
    named = _closure_question_reasons(
        closure_row, resolved_members=family_only, by_symbol={}, later_any_arm_refs=True
    )
    assert [item["sentence"] for item in named] == [closure]
    absent = {"code": "DEPENDENCY_ABSENT", "missing": [amount]}
    assert _closure_question_reasons(
        absent, resolved_members=family_only, by_symbol={}, later_any_arm_refs=True
    ) == []
