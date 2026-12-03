"""Determined blockers collect through the same reads as ordinary evaluation."""

from dataclasses import replace
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from typing import Any

import pytest

from packages.derivation import evaluator as ev
from packages.derivation.package_validation import package_instance_checksum
from packages.tax.f1099k_box4 import CORE
from packages.tax.loader import (
    covered_flag_refusal_map,
    domain_package_companion_declarations,
    retired_sale_companions,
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


def test_successor_publication_inherits_v120() -> None:
    base, successor = (resolve_core(version) for version in ("v120", "v121"))
    assert (successor.registry, successor.release_version) == ("v119", "v119")
    old_package, new_package = (json.loads(core.package_path.read_bytes()) for core in (base, successor))
    checksum = package_instance_checksum(new_package)
    assert new_package == {**old_package, "version": "v121", "package_checksum": checksum}
    old_registry, new_registry = (
        (core.content / f"published-packages.{core.registry}.json").read_bytes()
        for core in (base, successor)
    )
    registry = json.loads(old_registry)
    assert json.loads(new_registry) == {
        **registry,
        "packages": [*registry["packages"], {"id": CORE[0], "version": "v121", "checksum": checksum}],
    }
    assert json.loads(successor.release_path.read_bytes()) == {
        **json.loads(base.release_path.read_bytes()),
        "version": "v119",
        "package_registry_sha256": sha256(new_registry).hexdigest(),
    }
    new_pin = (CORE[0], "v121")
    declarations = domain_package_companion_declarations()
    assert declarations[new_pin] == declarations[CORE]
    assert covered_flag_refusal_map(*new_pin) == covered_flag_refusal_map(*CORE) is not None
    assert retired_sale_companions(*new_pin) == retired_sale_companions(*CORE) != frozenset()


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
        access = ev.AccessLog()
        declared: set[str] = set()
        try:
            ev.evaluate(expr, replace(env, symbols=symbols), access)
        except ev.EvalBlocked as exc:
            if exc.from_declaring_block:
                declared.update(exc.missing)
        except ValueError as exc:
            assert str(exc) == "max() iterable argument is empty"
        reached.append(access.refs | declared)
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
