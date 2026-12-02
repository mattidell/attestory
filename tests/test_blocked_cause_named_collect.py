"""A requires-blocked row names every cause it could already know (core v118).

The collecting evaluation keeps going past each blocking node and names only
the causes the engine reaches whatever the unanswered inputs are. Core v118
republishes v117's members unchanged; registry v116 and release v116 append
it. The switch is keyed on the adopted core like the v76 later-arm switch.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from packages.derivation.evaluator import (
    AccessLog,
    Environment,
    collect_unconditional_causes,
    evaluate,
)
from packages.derivation.package_validation import package_instance_checksum
from packages.tax.loader import (
    covered_flag_refusal_map,
    domain_package_companion_declarations,
    later_any_arm_refs_while_count_blocked,
    retired_sale_companions,
    unconditional_causes_named,
    unconfirmed_family_names_closure_question,
)

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "packages" / "content" / "tax" / "2025"
RELEASES = ROOT / "packages" / "sample_data" / "student_loan_worksheet_integration" / "publication_surface" / "releases"
CORE = "tax.us.2025.package.core-calculations"
STEM = "demo.release.sli-worksheet-integration.2025"


def _read(path: Path) -> dict[str, Any]:
    body: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return body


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
# The switch and the publication
# ---------------------------------------------------------------------------


def test_switch_is_on_from_core_v118_only() -> None:
    assert unconditional_causes_named(CORE, "v118") is True
    assert unconditional_causes_named(CORE, "v119") is True
    assert unconditional_causes_named(CORE, "v117") is False
    assert unconditional_causes_named(CORE, "v76") is False
    assert unconditional_causes_named(CORE, "v1") is False
    assert unconditional_causes_named(CORE, "latest") is False
    assert unconditional_causes_named("tax.us.2025.package.interest-slice", "v118") is False


def test_core_v118_republishes_v117_members_unchanged() -> None:
    v117 = _read(CONTENT / "package.core-calculations.v117.json")
    v118 = _read(CONTENT / "package.core-calculations.v118.json")
    assert (v118["id"], v118["version"], v118["schema"]) == (CORE, "v118", v117["schema"])
    assert v118["package_checksum"] == package_instance_checksum(v118)
    assert list(v118) == list(v117)
    for key in v117:
        if key not in ("version", "package_checksum"):
            assert v118[key] == v117[key], key


def test_registry_v116_is_add_only_and_release_v116_moves_only_the_registry() -> None:
    reg115 = _read(CONTENT / "published-packages.v115.json")
    reg116 = _read(CONTENT / "published-packages.v116.json")
    assert reg116["citizens"] == reg115["citizens"]
    assert reg116["packages"][: len(reg115["packages"])] == reg115["packages"]
    v118 = _read(CONTENT / "package.core-calculations.v118.json")
    assert reg116["packages"][len(reg115["packages"]):] == [
        {"checksum": v118["package_checksum"], "id": CORE, "version": "v118"}
    ]
    rel115 = _read(RELEASES / f"{STEM}.v115.json")
    rel116 = _read(RELEASES / f"{STEM}.v116.json")
    digest = hashlib.sha256((CONTENT / "published-packages.v116.json").read_bytes()).hexdigest()
    assert rel116 == {**rel115, "version": "v116", "package_registry_sha256": digest}


def test_v118_loader_entries_carry_v117() -> None:
    declarations = domain_package_companion_declarations()
    assert declarations[(CORE, "v118")] == declarations[(CORE, "v117")]
    assert covered_flag_refusal_map(CORE, "v118") == covered_flag_refusal_map(CORE, "v117")
    assert retired_sale_companions(CORE, "v118") == retired_sale_companions(CORE, "v117") != frozenset()
    for switch in (later_any_arm_refs_while_count_blocked, unconfirmed_family_names_closure_question):
        assert switch(CORE, "v118") == switch(CORE, "v117") is True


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
