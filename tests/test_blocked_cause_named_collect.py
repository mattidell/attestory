"""A requires-blocked row names every cause it could already know (core v118).

The collecting evaluation keeps going past each blocking node and names only
the causes the engine reaches whatever the unanswered inputs are. Core v118
republishes v117's members unchanged; registry v116 and release v116 append
it. The switch is keyed on the adopted core like the v76 later-arm switch.
"""

from __future__ import annotations

from typing import Any

from packages.derivation.evaluator import (
    AccessLog,
    Environment,
    collect_unconditional_causes,
    evaluate,
)


def _env(symbols: dict[str, Any] | None = None, closed: tuple[str, ...] = ()) -> Environment:
    return Environment(
        symbols=dict(symbols or {}),
        sources={},
        closed_sets=frozenset(closed),
        parameters={},
        canon={},
    )


def _ref(name: str) -> dict[str, Any]:
    return {"op": "ref", "name": name}


def _closed(family: str) -> dict[str, Any]:
    return {"op": "require_closed", "source_set": family}


def _gt0(expr: Any) -> dict[str, Any]:
    return {"op": "compare", "cmp": "gt", "left": expr, "right": 0}


# ---------------------------------------------------------------------------
# The collecting evaluation
# ---------------------------------------------------------------------------


def test_a_computed_expression_matches_evaluate_and_names_nothing() -> None:
    env = _env({"demo.a": 3, "demo.b": 4}, closed=("demo.family",))
    expr = {"op": "all", "args": [_closed("demo.family"), _gt0({"op": "add", "args": [_ref("demo.a"), _ref("demo.b")]})]}
    found = collect_unconditional_causes(expr, env)
    assert found.state == "value"
    assert found.value == evaluate(expr, env, AccessLog()) is True
    assert found.names == ()


def test_arguments_are_named_left_to_right_once_each() -> None:
    expr = {"op": "add", "args": [_ref("demo.a"), _ref("demo.b"), _ref("demo.a"), _ref("demo.c")]}
    found = collect_unconditional_causes(expr, _env({"demo.b": 1}))
    assert found.state == "unknown"
    assert found.names == ("demo.a", "demo.c")


def test_a_closure_that_can_only_settle_true_keeps_later_all_arms_reached() -> None:
    # Line 25a's shape: require_closed blocks, but once answered it is true,
    # so the engine reaches the box 2 closure and the amount after it.
    expr = {"op": "all", "args": [_closed("demo.wages"), _closed("demo.box2"), _gt0(_ref("demo.box2-amount"))]}
    found = collect_unconditional_causes(expr, _env())
    assert found.state == "unknown"
    assert found.names == ("demo.wages", "demo.box2", "demo.box2-amount")
    pending = collect_unconditional_causes({"op": "all", "args": [_closed("demo.wages"), _closed("demo.box2")]}, _env())
    assert pending.state == "pending"


def test_arms_after_an_unknown_all_or_any_arm_are_not_named() -> None:
    after_all = {"op": "all", "args": [_gt0(_ref("demo.first")), _ref("demo.later")]}
    found = collect_unconditional_causes(after_all, _env())
    assert (found.state, found.names) == ("unknown", ("demo.first",))
    after_any = {"op": "any", "args": [_gt0(_ref("demo.first")), _ref("demo.later")]}
    found = collect_unconditional_causes(after_any, _env())
    assert (found.state, found.names) == ("unknown", ("demo.first",))


def test_an_any_arm_that_can_only_settle_true_ends_the_any() -> None:
    # Once answered, the closure is true and the engine never reads the later
    # arm: the any can only settle to true, and it does not read demo.later.
    pending_any = {"op": "any", "args": [_closed("demo.family"), _ref("demo.later")]}
    found = collect_unconditional_causes(pending_any, _env())
    assert (found.state, found.names) == ("pending", ("demo.family",))
    # So an enclosing all keeps reading: line 25b's pairing arm shape.
    expr = {"op": "all", "args": [
        {"op": "any", "args": [_closed("demo.x"), _ref("demo.y")]},
        _closed("demo.z"),
    ]}
    found = collect_unconditional_causes(expr, _env())
    assert (found.state, found.names) == ("pending", ("demo.x", "demo.z"))
    # A later arm the any no longer needs is not read, even when absent.
    nested = {"op": "any", "args": [
        {"op": "all", "args": [_closed("demo.x"), _closed("demo.x2")]},
        _gt0(_ref("demo.y")),
    ]}
    found = collect_unconditional_causes(nested, _env())
    assert (found.state, found.names) == ("pending", ("demo.x", "demo.x2"))


def test_choose_branches_wait_for_an_unknown_condition() -> None:
    expr = {"op": "choose", "when": _gt0(_ref("demo.cond")), "then": _ref("demo.then"), "else": _ref("demo.else")}
    assert collect_unconditional_causes(expr, _env()).names == ("demo.cond",)
    known = collect_unconditional_causes(expr, _env({"demo.cond": 0}))
    assert known.names == ("demo.else",)


def test_conditional_dependency_set_members_wait_for_an_unknown_condition() -> None:
    expr = {
        "op": "conditional_dependency_set",
        "condition": _gt0(_ref("demo.cond")),
        "members": [_ref("demo.m1"), _ref("demo.m2")],
    }
    unknown = collect_unconditional_causes(expr, _env())
    assert unknown.names == ("demo.cond",)
    assert unknown.state == "pending"
    true = collect_unconditional_causes(expr, _env({"demo.cond": 5}))
    assert true.names == ("demo.m1", "demo.m2")
    false = collect_unconditional_causes(expr, _env({"demo.cond": 0}))
    assert (false.state, false.value, false.names) == ("value", True, ())


def test_only_absent_inputs_and_unclosed_families_are_named() -> None:
    # A field projection off a non-object value blocks DEPENDENCY_INVALID. It
    # blocks the node, but its name is not a question and is not collected.
    expr = {"op": "add", "args": [{"op": "ref", "name": "demo.x", "field": "f"}, _ref("demo.absent")]}
    found = collect_unconditional_causes(expr, _env({"demo.x": 1}))
    assert found.state == "unknown"
    assert found.names == ("demo.absent",)


def test_collecting_does_not_touch_the_callers_access_log() -> None:
    # The function takes no AccessLog: pins come only from the ordinary path.
    import inspect

    assert list(inspect.signature(collect_unconditional_causes).parameters) == ["expr", "env"]
