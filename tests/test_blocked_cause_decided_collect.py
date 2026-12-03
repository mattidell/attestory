"""Determined blockers collect through the same reads as ordinary evaluation."""

from dataclasses import replace
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from typing import Any

import pytest

from packages.derivation import evaluator as ev
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import package_instance_checksum
from packages.derivation.runner import InputFinding, RunContext, SourceFact, _Run, run
from packages.tax.f1099k_box4 import CORE
from packages.tax.loader import (
    covered_flag_refusal_map,
    domain_package_companion_declarations,
    retired_sale_companions,
    selection_causes_named,
    settles_decided_causes,
)
from tests import evidence_loader
from tools.recorded_replay import resolve_core

P0 = (
    Path(__file__).resolve().parents[1]
    / "docs/phases/engine-breadth/milestones/blocked-cause-decided-evidence/census.py"
)


def test_only_successor_cores_settle_decided_causes() -> None:
    assert not settles_decided_causes(CORE[0], "v120")
    assert settles_decided_causes(CORE[0], "v121")
    assert settles_decided_causes(CORE[0], "v122")
    assert not settles_decided_causes(CORE[0], "latest")
    assert not settles_decided_causes("demo.package.other", "v121")


def test_only_successor_cores_name_selection_causes() -> None:
    assert not selection_causes_named(CORE[0], "v121")
    assert selection_causes_named(CORE[0], "v122")
    assert selection_causes_named(CORE[0], "v123")
    assert not selection_causes_named(CORE[0], "latest")
    assert not selection_causes_named("demo.package.other", "v122")


@pytest.mark.parametrize(("previous", "current", "registry_version"), [
    ("v120", "v121", "v119"),
    ("v121", "v122", "v120"),
])
def test_successor_publication_inherits_admissions(previous: str, current: str, registry_version: str) -> None:
    base, successor = (resolve_core(version) for version in (previous, current))
    assert (successor.registry, successor.release_version) == (registry_version, registry_version)
    old_package, new_package = (json.loads(core.package_path.read_bytes()) for core in (base, successor))
    checksum = package_instance_checksum(new_package)
    assert new_package == {**old_package, "version": current, "package_checksum": checksum}
    old_registry, new_registry = (
        (core.content / f"published-packages.{core.registry}.json").read_bytes()
        for core in (base, successor)
    )
    registry = json.loads(old_registry)
    assert json.loads(new_registry) == {
        **registry,
        "packages": [*registry["packages"], {"id": CORE[0], "version": current, "checksum": checksum}],
    }
    assert json.loads(successor.release_path.read_bytes()) == {
        **json.loads(base.release_path.read_bytes()),
        "version": registry_version,
        "package_registry_sha256": sha256(new_registry).hexdigest(),
    }
    new_pin = (CORE[0], current)
    old_pin = (CORE[0], previous)
    declarations = domain_package_companion_declarations()
    assert declarations[new_pin] == declarations[old_pin]
    assert covered_flag_refusal_map(*new_pin) == covered_flag_refusal_map(*old_pin) is not None
    assert retired_sale_companions(*new_pin) == retired_sale_companions(*old_pin) != frozenset()


def test_p0_controls_match_ordinary_evaluator_on_every_completion(monkeypatch: pytest.MonkeyPatch) -> None:
    p0 = evidence_loader.load(P0, "bcd_expression_controls")

    def collect(expr: Any, env: ev.Environment, out: list[str]) -> None:
        out.extend(ev.collect_decided_causes(expr, env).names)

    monkeypatch.setattr(p0, "shadow", collect)
    assert p0.expression_controls() == {
        "expression_controls": 10,
        "expression_controls_failing_on_base": 6,
        "completed_evaluations": 58,
        "excluded_category_controls": 2,
    }


def _ref(name: str) -> dict[str, str]:
    return {"op": "ref", "name": f"demo.bcd.{name}"}


@pytest.mark.parametrize(("expr", "expected"), [
    ({"op": "round", "mode": _ref("mode"), "value": _ref("amount")}, ("demo.bcd.mode",)),
    ({"op": "round", "mode": "demo.invalid", "value": _ref("amount")}, ()),
    ({"op": "parameter", "parameter_id": "demo.bcd.parameter", "key": _ref("key")}, ("demo.bcd.parameter",)),
    ({"op": "subtract", "left": "demo.invalid", "right": _ref("amount")}, ()),
    ({"op": "subtract", "left": _ref("left"), "right": _ref("right")}, ("demo.bcd.left",)),
])
def test_operand_reads_follow_evaluator_prerequisites(expr: Any, expected: tuple[str, ...]) -> None:
    env = ev.Environment({}, {}, frozenset(), {}, {"round": {"spec": {"modes": ["half_up"], "unit": "1"}}})
    assert ev.collect_decided_causes(expr, env).names == expected


def _choose(then: Any, otherwise: Any) -> dict[str, Any]:
    return {"op": "choose", "when": _ref("switch"), "then": then, "else": otherwise}


def _junction(op: str, *args: Any) -> dict[str, Any]:
    return {"op": op, "args": list(args)}


def _declared_block() -> dict[str, Any]:
    return {"op": "block", "code": ev.BLOCK_ABSENT, "missing": ["demo.bcd.declared"]}


def _lookup_env() -> ev.Environment:
    params: dict[str, dict[str, Any]] = {
        "demo.bcd.first": {"version": "v1", "values": "1.0"},
        "demo.bcd.second": {"version": "v1", "values": "1.00"},
        "demo.bcd.table": {
            "version": "v1",
            "values": {
                "1.0": [{"lower": "0", "upper": None, "value": "1"}],
                "1.00": [{"lower": "0", "upper": None, "value": "0"}],
            },
        },
    }
    return ev.Environment({}, {}, frozenset(), params, {
        "range_lookup": {"spec": {"boundary": "lower_inclusive_upper_exclusive", "on_miss": "block"}},
    })


def _enum_env(*members: Any) -> ev.Environment:
    domain = "demo.bcd.enum"
    typed = ("left", "right", "typed")
    return ev.Environment(
        {}, {}, frozenset(), {}, {},
        symbol_fact_types={_ref(name)["name"]: domain for name in typed},
        symbol_fact_versions={_ref(name)["name"]: "v1" for name in typed},
        categorical_domains={ev.categorical_domain_key(domain, "v1"): list(members or ("yes", "no"))},
        fact_type_versions={domain: frozenset({"v1"})},
    )


_EMPTY = ev.Environment({}, {}, frozenset(), {}, {})
_ENUM_COMPARE = {"op": "categorical_compare", "cmp": "eq", "left": _ref("left"), "right": _ref("right")}
_ENUM_ANSWERS = {"left": ("yes", "no"), "right": ("yes", "no")}


def _completion_reads(expr: Any, env: ev.Environment, *, when: Any = True) -> set[str]:
    access = ev.AccessLog()
    blocked: set[str] = set()
    try:
        if ev.evaluate(when, env, access):
            ev.evaluate(expr, env, access)
    except ev.EvalBlocked as exc:
        if exc.from_declaring_block or exc.category in {ev.BLOCK_ABSENT, ev.BLOCK_CLOSURE}:
            blocked.update(exc.missing)
    except ValueError as exc:
        assert str(exc) == "max() iterable argument is empty"
    return access.refs | access.closure_reads | blocked


@pytest.mark.parametrize(("expr", "env", "answers", "expected"), [
    pytest.param(
        _junction("all", {
            "op": "range_lookup", "table_id": "demo.bcd.table",
            "key": _choose(
                {"op": "parameter", "parameter_id": "demo.bcd.first"},
                {"op": "parameter", "parameter_id": "demo.bcd.second"},
            ),
            "value": 5,
        }, _ref("later")),
        _lookup_env(), {"switch": (False, True), "later": (False, True)},
        ("switch",), id="lookup-keys-preserve-decimal-representation",
    ),
    pytest.param(
        {"op": "subtract", "left": _choose(1, False), "right": _ref("later")},
        _EMPTY, {"switch": (False, True), "later": (0, 1)},
        ("switch",), id="invalid-left-conversion-skips-right",
    ),
    pytest.param(
        _junction("any", _junction("all", _declared_block(), False), _ref("later")),
        _EMPTY, {"later": (False, True)}, ("declared",), id="explicit-block-is-terminal",
    ),
    pytest.param(
        _junction("max", _choose(
            {"op": "collect", "name": "demo.bcd.a", "source_set": "demo.bcd.a"},
            {"op": "collect", "name": "demo.bcd.b", "source_set": "demo.bcd.b"},
        )),
        replace(_EMPTY, closed_sets=frozenset({"demo.bcd.a", "demo.bcd.b"})),
        {"switch": (False, True)}, ("switch",), id="empty-max-is-terminal",
    ),
    pytest.param(
        _ENUM_COMPARE, _enum_env(), _ENUM_ANSWERS,
        ("left", "right"), id="declared-enum-validation-reaches-the-right",
    ),
    pytest.param(
        _junction("all", _ENUM_COMPARE, _ref("later")),
        _enum_env(), {**_ENUM_ANSWERS, "later": (False, True)},
        ("left", "right"), id="enum-validation-does-not-settle-comparison",
    ),
    pytest.param(
        _junction("any", _junction("all", _ENUM_COMPARE, False), _ref("later")),
        _enum_env(), {**_ENUM_ANSWERS, "later": (False, True)},
        ("left", "right", "later"), id="validated-enum-supports-decisive-arm",
    ),
    pytest.param(
        _ENUM_COMPARE, _enum_env("yes", None), {"left": ("yes", None), "right": ("yes", None)},
        ("left",), id="none-member-fails-validation-before-the-right",
    ),
    pytest.param(
        _ENUM_COMPARE, _enum_env("yes", 0), {"left": ("yes", 0), "right": ("yes", 0)},
        ("left",), id="numeric-member-fails-validation-before-the-right",
    ),
    pytest.param(
        _junction("all", {"op": "not", "value": _junction("all", _ref("typed"), False)}, _ref("later")),
        _enum_env("yes", None), {"typed": ("yes", None), "later": (False, True)},
        ("typed",), id="absent-ref-with-non-string-member-does-not-settle",
    ),
    pytest.param(
        _junction("any", _junction("all", _choose(_declared_block(), False), False), _ref("later")),
        _EMPTY, {"switch": (False, True), "later": (False, True)},
        ("switch",), id="conditional-terminal-block-prevents-settling",
    ),
    pytest.param(
        {"op": "subtract", "left": _choose(1, 2), "right": _ref("later")},
        _EMPTY, {"switch": (False, True), "later": (0, 1)},
        ("switch", "later"), id="all-left-choices-convert",
    ),
])
def test_repair_causes_are_reached_in_every_completion(
    expr: dict[str, Any], env: ev.Environment, answers: dict[str, tuple[Any, ...]], expected: tuple[str, ...],
) -> None:
    reached = []
    for values in product(*answers.values()):
        symbols = {**env.symbols, **{_ref(name)["name"]: value for name, value in zip(answers, values)}}
        reached.append(_completion_reads(expr, replace(env, symbols=symbols)))
    always_reached = set.intersection(*reached)
    causes = ev.collect_decided_causes(expr, env).names
    assert set(causes) <= always_reached
    assert causes == tuple(_ref(name)["name"] for name in expected)

    # Older collection can read the subtract right operand speculatively.
    # Preserve the legacy order for the causes actually reached in every completion.
    legacy = ev.collect_unconditional_causes(expr, env).names
    safe_legacy = tuple(name for name in legacy if name in always_reached)
    assert causes[:len(safe_legacy)] == safe_legacy
    if expr["op"] == "categorical_compare":
        # Legacy names the right whatever the enum members; v120 keeps that.
        assert legacy == ("demo.bcd.left", "demo.bcd.right")
        if len(causes) == 2:
            assert causes == legacy


@pytest.mark.parametrize("family_closed", [False, True])
def test_line10_only_names_causes_reached_in_every_absence_completion(family_closed: bool) -> None:
    p0_path = P0.parent.parent / "line10-both-questions-evidence" / "census.py"
    p0 = evidence_loader.load(p0_path, "line10_expression_control")
    rule = p0.line10_rule(resolve_core("v122"))
    statements = rule["selection"]["paths"][0]
    guard = statements["when"]
    enums = {arm["left"]["name"]: arm["right"]["fact_type"]["version"] for arm in guard["args"][2:]}
    unemployment = guard["args"][0]["source_set"]
    closed = {unemployment, p0.FAMILY} if family_closed else {unemployment}
    reason = statements["value"]["when"]["name"]
    env = replace(
        _EMPTY,
        closed_sets=frozenset(closed),
        sources={reason: ["not-supported"]},
        symbol_fact_types={name: name for name in enums},
        symbol_fact_versions=enums,
        categorical_domains={ev.categorical_domain_key(name, version): ["yes", "no"] for name, version in enums.items()},
        fact_type_versions={name: frozenset({version}) for name, version in enums.items()},
    )
    reached = [
        _completion_reads(statements["value"], replace(env, symbols=dict(zip(enums, values))), when=guard)
        for values in product(("yes", "no"), repeat=len(enums))
    ]
    collected = ev.collect_decided_causes(guard, env)
    assert not collected.value
    causes = set(collected.names) - enums.keys()
    assert causes == (set() if family_closed else {p0.FAMILY})
    assert causes <= set.intersection(*reached)
    assert sum(p0.UNRESOLVED in reads for reads in reached) == int(family_closed)


def _sli_context(*rules: dict[str, Any]) -> RunContext:
    content = resolve_core("v122").content
    return RunContext(
        run_id="demo.selection.completions",
        rules=list(rules),
        parameters={},
        canon={},
        inputs=[],
        sources=[],
        adoption_pin={"id": CORE[0], "version": "v122", "role": "adoption"},
        governance_pins=[],
        family_declarations=[json.loads((content / "family.f1098e-1.json").read_bytes())],
        closure_mappings=[json.loads((content / "closure-mapping.f1098e.1.v2.json").read_bytes())],
    )


SLI_FAMILY = "tax.us.2025.f1098e.1"
SLI_GUARD = {"op": "require_closed", "source_set": SLI_FAMILY}


@pytest.mark.parametrize("selector_type", ["derived", "recorded", "input-bound source"])
def test_selection_completion_does_not_offer_an_unreached_closure(selector_type: str) -> None:
    selector = "demo.selection.selector"
    wait = "demo.selection.wait"
    signal = {"id": "demo.selection.signal", "version": "v1"}
    rule = {
        "schema": "rule-artifact.v13",
        "id": "demo.selection.consumer",
        "version": "v1",
        "role": "computation",
        "publishes": "demo.selection.result",
        "when": True,
        "requires": [],
        "pins": [],
        "selection": {
            "paths": [{
                "id": "selected",
                "activity": {
                    "kind": "derived_activity" if selector_type == "derived" else "source_nonempty",
                    "fact_type" if selector_type == "derived" else "member_fact_type": signal,
                },
                "requires": [], "pins": [], "when": True, "value": 1,
            }],
            "default": {
                "id": "default", "when": SLI_GUARD, "value": 0,
                "requires": [wait],
                "pins": [{"id": wait, "version": "v1", "role": "input", "origin": "assertion"}],
            },
        },
    }
    producer = {
        "schema": "rule-artifact.v2",
        "id": "demo.selection.producer",
        "version": "v1",
        "role": "computation",
        "publishes": signal["id"],
        "when": {"op": "compare", "cmp": "eq", "left": {"op": "ref", "name": selector}, "right": 1},
        "requires": [selector],
        "pins": [{"id": selector, "version": "v1", "role": "input", "origin": "assertion"}],
        "value": 1,
    }
    ctx = _sli_context(producer, rule) if selector_type == "derived" else _sli_context(rule)
    if selector_type == "input-bound source":
        ctx = replace(ctx, input_bindings=[{"symbol": selector, "fact_type": signal, "mode": "required"}])
    schemas = DerivationSchemas()

    def row(current: RunContext) -> dict[str, Any]:
        found, = (r for r in run(current, schemas).dispositions if r["artifact_id"] == rule["id"])
        return found

    # An answer can record the path's member source, and derived activity
    # can vary with answers, so the default's closure is not named: the
    # path the answer selects never needs it.
    unanswered = row(ctx)
    assert unanswered["missing"] == [wait]
    for choice in (0, 1):
        inputs = [
            InputFinding(selector, choice, "demo.selector.answer", "input"),
            InputFinding(wait, 0, "demo.wait.answer", "input"),
        ]
        sources = (
            [SourceFact(signal["id"], str(choice), "demo.selector.answer")]
            if selector_type == "input-bound source" else []
        )
        result = row(replace(ctx, inputs=inputs, sources=sources))
        if selector_type == "input-bound source" or (selector_type == "derived" and choice == 1):
            assert result["disposition"] == "published"
        else:
            assert result["code"] == ev.BLOCK_CLOSURE
            assert result["missing"] == [SLI_FAMILY]
    if selector_type == "recorded":
        populated = replace(ctx, sources=[SourceFact(signal["id"], "1", "demo.selector.member")])
        assert row(populated)["disposition"] == "published"


def test_default_names_a_closure_only_when_every_path_reaches_it() -> None:
    """An answer-recorded path member can move the rule off its default.

    The scope answer records ``demo.selection.no-statement`` as a source, so
    the closure the default alone reaches is never appended; one both
    declarations reach is, and so is one beside an inert path.
    """
    wait = "demo.selection.wait"
    member = {"id": "demo.selection.no-statement", "version": "v1"}

    inert = {"op": "block", "code": ev.BLOCK_INVALID}

    def rule(path_when: Any, value: Any = 0) -> dict[str, Any]:
        return {
            "schema": "rule-artifact.v13",
            "id": "demo.selection.consumer",
            "version": "v1",
            "role": "computation",
            "publishes": "demo.selection.result",
            "when": True,
            "requires": [],
            "pins": [],
            "selection": {
                "paths": [{
                    "id": "answered",
                    "activity": {"kind": "source_nonempty", "member_fact_type": member},
                    "requires": [], "pins": [], "when": path_when, "value": value,
                }],
                "default": {
                    "id": "default", "when": SLI_GUARD, "value": 0,
                    "requires": [wait],
                    "pins": [{"id": wait, "version": "v1", "role": "input", "origin": "assertion"}],
                },
            },
        }

    schemas = DerivationSchemas()
    # An inert path only refuses, so it never makes the closure moot.
    for path_when, value, expected in (
        (True, 0, [wait]), (SLI_GUARD, 0, [wait, SLI_FAMILY]), (True, inert, [wait, SLI_FAMILY]),
    ):
        current = rule(path_when, value)
        found, = (
            r for r in run(_sli_context(current), schemas).dispositions
            if r["artifact_id"] == current["id"]
        )
        assert found["code"] == ev.BLOCK_ABSENT
        assert found["missing"] == expected
        answered = replace(
            _sli_context(current), sources=[SourceFact(member["id"], "true", "demo.scope.answer")],
        )
        result, = (
            r for r in run(answered, schemas).dispositions if r["artifact_id"] == current["id"]
        )
        assert result.get("code") != ev.BLOCK_ABSENT


def test_sli_closure_is_reached_with_or_without_a_statement() -> None:
    core = resolve_core("v122")
    sli = json.loads((core.content / "rule.sli-worksheet.v7.json").read_bytes())
    member = "tax.us.2025.f1098e.box1-student-loan-interest"
    ctx = _sli_context(sli)
    schemas = DerivationSchemas()
    for sources, expected in (
        ([], "default"), ([SourceFact(member, "1", "demo.sli.statement")], "path"),
    ):
        state = _Run(replace(ctx, sources=sources), schemas)
        plan, declaration = state._selection_plan(sli)
        assert plan == expected
        assert SLI_FAMILY in _completion_reads(
            declaration["value"], state._selection_env(sli, declaration), when=declaration["when"],
        )
        assert state._selection_closure_causes(sli, declaration) == [SLI_FAMILY]
