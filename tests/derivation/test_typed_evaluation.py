"""Diagnostics the typed evaluator keeps from the dict evaluator it replaced."""

from __future__ import annotations

import pytest

from packages.derivation.evaluator import (
    BLOCK_CATEGORICAL_DOMAIN_MISMATCH,
    AccessLog,
    Environment,
    EvalBlocked,
    collect_unconditional_causes,
    evaluate,
)


def _env(**overrides: object) -> Environment:
    env = Environment({}, {}, frozenset(), {}, {})
    for name, value in overrides.items():
        object.__setattr__(env, name, value)
    return env


def test_a_categorical_mismatch_names_the_operand_as_its_citizen_dict() -> None:
    projected = {"op": "ref", "name": "demo.obj", "field": "x"}
    expr = {
        "op": "categorical_compare", "cmp": "eq", "left": projected,
        "right": {"op": "category_literal", "fact_type": {"id": "demo.kind", "version": "v1"}, "value": "a"},
    }
    with pytest.raises(EvalBlocked) as blocked:
        evaluate(expr, _env(symbols={"demo.obj": {"x": "a"}}), AccessLog())
    assert blocked.value.category == BLOCK_CATEGORICAL_DOMAIN_MISMATCH
    assert blocked.value.missing == [
        "not a categorical expression: {'field': 'x', 'name': 'demo.obj', 'op': 'ref'}"
    ]


# Content citizens are stored with sorted keys, so the dict walkers this
# replaced named children in sorted order. Typed walks name them in the
# order the evaluator reads them; for every shipped citizen the two agree.
# A hand-written dict in another order is named in evaluation order.
_UNSORTED = {"op": "compare", "cmp": "eq", "right": {"op": "ref", "name": "demo.right"},
             "left": {"op": "ref", "name": "demo.left"}}


def test_collected_causes_follow_evaluation_order() -> None:
    assert collect_unconditional_causes(_UNSORTED, _env()).names == ("demo.left", "demo.right")


def test_later_any_refs_follow_evaluation_order() -> None:
    count = {"op": "compare", "cmp": "gt", "right": 0,
             "left": {"op": "count", "name": "demo.member", "source_set": "demo.family"}}
    env = _env(sources={"demo.member": ["1"]}, record_later_any_refs=True)
    with pytest.raises(EvalBlocked) as blocked:
        evaluate({"op": "any", "args": [count, _UNSORTED]}, env, AccessLog())
    assert blocked.value.later_refs == ["demo.left", "demo.right"]
    assert blocked.value.missing == ["demo.family", "demo.left", "demo.right"]
