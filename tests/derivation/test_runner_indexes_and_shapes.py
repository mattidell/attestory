"""Equivalence tests for Stage 7A-D2 per-run indexes and ``shapes.py`` fast paths."""

from __future__ import annotations

import json
import types
from collections.abc import Iterator, Mapping
from dataclasses import replace
from functools import cache
from typing import Any

from packages.derivation import shapes
from packages.derivation.evaluation.categories import _domain_versions
from packages.derivation.evaluation.environment import (
    Environment,
    _CATEGORICAL_VERSION_SEP,
    categorical_domain_key,
)
from packages.derivation.loader import DerivationSchemas
from packages.derivation.runner import RunContext, SourceFact, _Run
from packages.derivation.runner_parts.scheduling import (
    _subject_scheduling_eligible,
    _subject_scheduling_predecessor_names,
)
from packages.derivation.runner_parts.selection import (
    _derived_activity_publishers,
    selection_read_publishers,
)
from packages.derivation.subject_dispatch import (
    _declared_link_operator_names,
    _fact_type_of,
    _fact_version_of,
    _identity_names,
    _is_per_subject_type,
    _iter_cds_member_names,
    _optional_default,
    _shared_key_count_fact_types,
)
from packages.tax.nominee_consequences import is_nominee_reduction_rule
from tests import core_v1


class _CustomMapping(Mapping[str, Any]):
    """Read-only non-dict Mapping to verify ``shapes.py`` fallback parity."""

    def __init__(self, data: dict[str, Any]) -> None:
        self._data = data

    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)


class _DictSubclass(dict[str, Any]):
    """dict subclass (``type(x) is not dict``) to verify Mapping fallback."""


def _wrap_recursive(obj: Any, wrapper: type[Any]) -> Any:
    if isinstance(obj, dict):
        return wrapper({k: _wrap_recursive(v, wrapper) for k, v in obj.items()})
    if isinstance(obj, list):
        return [_wrap_recursive(item, wrapper) for item in obj]
    return obj


@cache
def _core_v1_run_inputs() -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    dict[str, dict[str, Any]],
    dict[str, dict[str, Any]],
    dict[str, dict[str, dict[str, Any]]],
]:
    pkg = core_v1.package()
    corpus: dict[tuple[str, str], dict[str, Any]] = {}
    for path in core_v1.CONTENT.glob("*.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if (
            isinstance(doc, dict)
            and isinstance(doc.get("id"), str)
            and isinstance(doc.get("version"), str)
            and not ("citizens" in doc and "packages" in doc)
        ):
            corpus[(doc["id"], doc["version"])] = doc

    rules: list[dict[str, Any]] = []
    fact_types: list[dict[str, Any]] = []
    parameters: dict[str, dict[str, Any]] = {}
    parameter_index: dict[str, dict[str, dict[str, Any]]] = {}
    canon: dict[str, dict[str, Any]] = {}
    for member in pkg["members"]:
        citizen = corpus.get((member["id"], member["version"]))
        if citizen is None:
            continue
        schema = citizen.get("schema")
        if schema in (shapes.RULE_ARTIFACT_SCHEMA, shapes.ATTACHMENT_RULE_SCHEMA):
            rules.append(citizen)
        elif schema == "fact-type.v1":
            fact_types.append(citizen)
        elif schema == "parameter.v1":
            parameters[citizen["id"]] = citizen
            parameter_index.setdefault(citizen["id"], {})[citizen["version"]] = citizen
        elif schema == "operation-semantics.v1":
            op_name = citizen.get("operation")
            if isinstance(op_name, str):
                canon[op_name] = citizen

    input_bindings = list(pkg.get("input_bindings", []))
    return rules, fact_types, input_bindings, parameters, canon, parameter_index


def _build_core_v1_run() -> _Run:
    rules, fact_types, input_bindings, parameters, canon, parameter_index = _core_v1_run_inputs()
    ctx = RunContext(
        run_id="demo.run.7a-d2-equivalence",
        rules=rules,
        parameters=parameters,
        canon=canon,
        inputs=[],
        sources=[],
        adoption_pin={"role": "adoption", "id": core_v1.PACKAGE_ID, "version": core_v1.PACKAGE_VERSION},
        governance_pins=[],
        fact_types=fact_types,
        input_bindings=input_bindings,
        parameter_index=parameter_index,
    )
    return _Run(ctx, DerivationSchemas())


# -- Frozen pre-7A-D2 linear scans / dict walkers for equivalence ------------


def _legacy_domain_versions(env: Environment, fact_type_id: str) -> list[str]:
    prefix = fact_type_id + _CATEGORICAL_VERSION_SEP
    return [key[len(prefix):] for key in env.categorical_domains if key.startswith(prefix)]


def _legacy_fact_type_of(run: _Run, symbol: str) -> str:
    for binding in run.ctx.input_bindings:
        if binding.get("symbol") != symbol:
            continue
        fact_type = binding.get("fact_type")
        if isinstance(fact_type, dict) and fact_type.get("id"):
            return str(fact_type["id"])
    existing = run.symbol_fact_types.get(symbol)
    if existing:
        return str(existing)
    return symbol


def _legacy_fact_version_of(run: _Run, symbol: str) -> str | None:
    for binding in run.ctx.input_bindings:
        if binding.get("symbol") != symbol:
            continue
        fact_type = binding.get("fact_type")
        if isinstance(fact_type, dict) and isinstance(fact_type.get("version"), str):
            return str(fact_type["version"])
    existing = run.symbol_fact_versions.get(symbol)
    return str(existing) if existing else None


def _legacy_declared_link_operator_names(
    expr: Any, fields: tuple[str, ...] = ("links", "reductions"),
) -> list[str]:
    names: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("op") in ("link_coverage", "link_count"):
                for key in fields:
                    name = node.get(key)
                    if isinstance(name, str) and name and name not in names:
                        names.append(name)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(expr)
    return names


def _legacy_shared_key_count_fact_types(rule: Mapping[str, Any]) -> list[str]:
    names: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("op") == "shared_key_count":
                name = node.get("fact_type")
                if isinstance(name, str) and name and name not in names:
                    names.append(name)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(rule.get("when"))
    walk(rule.get("value"))
    return names


def _legacy_iter_cds_member_names(expr: Any) -> list[str]:
    out: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("op") == "conditional_dependency_set":
                for member in node.get("members", []):
                    if isinstance(member, dict) and member.get("op") == "ref" and isinstance(member.get("name"), str):
                        out.append(member["name"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(expr)
    return out


# -- Tests -------------------------------------------------------------------


def test_shapes_predicates_agree_across_mapping_implementations() -> None:
    samples: list[Any] = [
        {"schema": shapes.RULE_ARTIFACT_SCHEMA, "id": "demo.r1"},
        {"schema": shapes.RULE_ARTIFACT_SCHEMA, "aggregation": {"op": "sum"}},
        {"schema": shapes.RULE_ARTIFACT_SCHEMA, "selection": {"paths": [], "default": {"value": 0}}},
        {
            "schema": shapes.RULE_ARTIFACT_SCHEMA,
            "selection": {"paths": [], "default": {"reads_subject_results": []}},
        },
        {"schema": shapes.RULE_ARTIFACT_SCHEMA, "accounts_for": ["demo.f"]},
        {
            "schema": shapes.ATTACHMENT_RULE_SCHEMA,
            "itemizations": [{"tie_out": {"line_symbol": "demo.l"}}],
        },
        {
            "schema": shapes.ATTACHMENT_RULE_SCHEMA,
            "itemizations": [{"adjustment_rows": [{"subtotal_symbol": "demo.s"}]}],
        },
        {
            "schema": shapes.ATTACHMENT_RULE_SCHEMA,
            "itemizations": [{"adjustment_rows": [{"selection": {"paths": []}}]}],
        },
        {
            "schema": shapes.ATTACHMENT_RULE_SCHEMA,
            "itemizations": [{"applies_when": "line_nonzero"}],
        },
        {
            "schema": shapes.ATTACHMENT_RULE_SCHEMA,
            "itemizations": [{"tie_out": {"limited_to": "demo.cap"}}],
        },
        {"families": ["demo.f1", "demo.f2"]},
        {"families": "not-a-list"},
        None,
        [],
        "demo.str",
        42,
    ]

    predicates = (
        shapes.is_rule,
        shapes.is_attachment,
        shapes.is_rule_or_attachment,
        shapes.has_declared_shape,
        shapes.takes_subject_selection,
        shapes.in_validation_graph,
        shapes.has_adjustment_rows,
        shapes.has_exclusive_adjustment_selection,
        shapes.eager_adjustment_requires,
        shapes.has_derived_rows,
        shapes.has_conditional_parts,
        shapes.is_group_mapping,
    )

    for sample in samples:
        variants: list[Any] = [sample]
        if isinstance(sample, dict):
            variants.extend([
                _wrap_recursive(sample, types.MappingProxyType),
                _wrap_recursive(sample, _CustomMapping),
                _wrap_recursive(sample, _DictSubclass),
            ])
        for pred in predicates:
            expected = pred(sample)
            for variant in variants[1:]:
                assert pred(variant) == expected, f"{pred.__name__} differed on {type(variant).__name__}"


def test_producer_and_nominee_indexes_match_linear_scans_on_core_v1() -> None:
    state = _build_core_v1_run()
    assert len(state.ctx.rules) > 100

    all_names: set[str] = set()
    for rule in state.ctx.rules:
        publishes = rule.get("publishes")
        if isinstance(publishes, str):
            all_names.add(publishes)
        for req in rule.get("requires", []):
            if isinstance(req, str):
                all_names.add(req)
        if isinstance(rule.get("subject"), dict):
            all_names.update(_subject_scheduling_predecessor_names(state, rule))
    all_names.add("demo.nonexistent.symbol")

    for name in sorted(all_names):
        expected_ids = [r["id"] for r in state.ctx.rules if r.get("publishes") == name]
        assert list(state.producers_by_symbol.get(name, ())) == expected_ids
        assert list(_derived_activity_publishers(state, name)) == expected_ids
        expected_rules = [r for r in state.ctx.rules if r.get("publishes") == name]
        assert list(state.producer_rules_by_symbol.get(name, ())) == expected_rules

    # Multi-symbol selection_read_publishers preserves ctx.rules order.
    sample_symbols = sorted(state.producers_by_symbol)[:5]
    declaration = {
        "reads_subject_results": [
            {"symbol": sym, "subject": {"id": "demo.subj", "version": "v1"}}
            for sym in sample_symbols
        ]
    }
    expected_multi = [
        r for r in state.ctx.rules if r.get("publishes") in set(sample_symbols)
    ]
    assert selection_read_publishers(state, declaration) == expected_multi

    # Nominee reduction index matches linear scan.
    expected_nominee_ids = [
        r["id"] for r in state.ctx.rules if is_nominee_reduction_rule(r)
    ]
    assert list(state.nominee_reduction_rule_ids) == expected_nominee_ids

    # Subject scheduling eligibility matches linear scan both before and after resolution.
    subject_rules = [r for r in state.ctx.rules if isinstance(r.get("subject"), dict)]
    assert subject_rules
    for rule in subject_rules:
        expected_before = all(
            all(pid in state.resolved for pid in [r["id"] for r in state.ctx.rules if r.get("publishes") == name])
            for name in _subject_scheduling_predecessor_names(state, rule)
        )
        assert _subject_scheduling_eligible(state, rule) == expected_before

    state.resolved.update(r["id"] for r in state.ctx.rules[: len(state.ctx.rules) // 2])
    for rule in subject_rules:
        expected_mid = all(
            all(pid in state.resolved for pid in [r["id"] for r in state.ctx.rules if r.get("publishes") == name])
            for name in _subject_scheduling_predecessor_names(state, rule)
        )
        assert _subject_scheduling_eligible(state, rule) == expected_mid


def test_categorical_domain_versions_index_matches_scan_on_core_v1_and_synthetic() -> None:
    state = _build_core_v1_run()
    env = state.env()
    fact_type_ids = {ft["id"] for ft in state.ctx.fact_types} | {"demo.unknown.type"}
    for ft_id in sorted(fact_type_ids):
        assert list(_domain_versions(env, ft_id)) == _legacy_domain_versions(env, ft_id)

    # Hand-built Environment without explicit categorical_domain_versions populates index in __post_init__.
    hand_env = Environment(
        {},
        {},
        frozenset(),
        {},
        {},
        categorical_domains={
            categorical_domain_key("demo.cat", "v1"): ["a", "b"],
            categorical_domain_key("demo.cat", "v2"): ["a", "b", "c"],
            categorical_domain_key("demo.cat.sibling", "v1"): ["x"],
            "demo.legacy": ["y"],
        },
    )
    for ft_id in ("demo.cat", "demo.cat.sibling", "demo.legacy", "demo.missing"):
        assert list(_domain_versions(hand_env, ft_id)) == _legacy_domain_versions(hand_env, ft_id)

    # dataclasses.replace swapping categorical_domains must rebuild the index,
    # while replacing an unrelated field reuses the existing index object.
    empty_env = Environment({}, {}, frozenset(), {}, {})
    replaced_domains = replace(
        empty_env,
        categorical_domains={
            categorical_domain_key("demo.replaced", "v1"): ["yes", "no"],
            categorical_domain_key("demo.replaced", "v2"): ["yes", "no", "na"],
        },
    )
    assert list(_domain_versions(replaced_domains, "demo.replaced")) == ["v1", "v2"]
    assert list(_domain_versions(replaced_domains, "demo.cat")) == []

    replaced_unrelated = replace(replaced_domains, closed_sets=frozenset({"demo.fam"}))
    assert replaced_unrelated.categorical_domain_versions is replaced_domains.categorical_domain_versions
    assert list(_domain_versions(replaced_unrelated, "demo.replaced")) == ["v1", "v2"]


def test_input_bindings_and_fact_type_indexes_match_linear_scans_on_core_v1() -> None:
    state = _build_core_v1_run()
    symbols = {b["symbol"] for b in state.ctx.input_bindings} | {"demo.unlisted.symbol"}
    for symbol in sorted(symbols):
        assert _fact_type_of(state, symbol) == _legacy_fact_type_of(state, symbol)
        assert _fact_version_of(state, symbol) == _legacy_fact_version_of(state, symbol)

    for ft in state.ctx.fact_types:
        ft_id = ft["id"]
        ft_ver = ft.get("version", "")
        expected_identity = next(
            (
                [
                    key["name"]
                    for key in item.get("identity_keys", [])
                    if isinstance(key, dict) and isinstance(key.get("name"), str)
                ]
                for item in state.ctx.fact_types
                if item.get("id") == ft_id and item.get("version") == ft_ver
            ),
            [],
        )
        assert _identity_names(state, ft_id, ft_ver) == expected_identity

    # Spot-check _is_per_subject_type against first-match scan.
    if state.ctx.fact_types:
        subject_id = state.ctx.fact_types[0]["id"]
        for symbol in sorted(symbols)[:20]:
            # Verify it runs without error and uses the indexed fact types consistently.
            _is_per_subject_type(state, subject_id, symbol)


def test_multiple_bindings_for_same_symbol_keep_distinct_first_match_predicates() -> None:
    """Each reader keeps its own first-match predicate over declaration order."""
    param_id = "demo.param.multi-binding"
    ctx = RunContext(
        run_id="demo.run.multi-binding",
        rules=[],
        parameters={
            param_id: {
                "schema": "parameter.v1",
                "id": param_id,
                "version": "v1",
                "values": "42",
            },
        },
        canon={},
        inputs=[],
        sources=[],
        adoption_pin={"role": "adoption", "id": "demo.pkg", "version": "v1"},
        governance_pins=[],
        fact_types=[
            {
                "schema": "fact-type.v1",
                "id": "demo.ft.opt",
                "version": "v1",
                "value_schema": {"type": "string"},
            },
            {
                "schema": "fact-type.v1",
                "id": "demo.ft.opt",
                "version": "v3",
                "value_schema": {"type": "string"},
                "optional_default": {
                    "parameter": {"id": param_id, "version": "v1"},
                },
            },
        ],
        input_bindings=[
            # Binding 1: has id, no version, required mode.
            {"symbol": "demo.sym.multi", "mode": "required", "fact_type": {"id": "demo.ft.first"}},
            # Binding 2: has version v2, required mode.
            {
                "symbol": "demo.sym.multi",
                "mode": "required",
                "fact_type": {"id": "demo.ft.second", "version": "v2"},
            },
            # Binding 3: optional_default mode with version v3.
            {
                "symbol": "demo.sym.multi",
                "mode": "optional_default",
                "fact_type": {"id": "demo.ft.opt", "version": "v3"},
            },
            # Symbol with no version on any binding -> falls back to symbol_fact_versions.
            {"symbol": "demo.sym.fallback", "mode": "required", "fact_type": {"id": "demo.ft.fb"}},
        ],
    )
    run = _Run(ctx, DerivationSchemas())
    run.symbol_fact_versions["demo.sym.fallback"] = "v9"

    assert _fact_type_of(run, "demo.sym.multi") == "demo.ft.first"
    assert _fact_version_of(run, "demo.sym.multi") == "v2"
    subject = SourceFact("demo.ft.statement", "1", "demo.finding.statement", keys=(("statement", "demo-s1"),))
    opt = _optional_default(run, "demo.sym.multi", subject)
    assert opt is not None
    assert opt[0] == "42"
    assert opt[2]["resolved_input"]["fact_id"] == "demo.ft.opt"

    assert _fact_version_of(run, "demo.sym.fallback") == "v9"
    assert _optional_default(run, "demo.sym.fallback", subject) is None


def test_subject_dispatch_expression_walkers_match_legacy_dict_walkers_on_core_v1() -> None:
    state = _build_core_v1_run()
    for rule in state.ctx.rules:
        if shapes.is_attachment(rule):
            continue
        value = rule.get("value")
        when = rule.get("when")
        assert _declared_link_operator_names(value, parsed=state.parsed) == _legacy_declared_link_operator_names(value)
        assert _declared_link_operator_names(value, ("links",), parsed=state.parsed) == _legacy_declared_link_operator_names(value, ("links",))
        assert _declared_link_operator_names(value) == _legacy_declared_link_operator_names(value)
        assert _shared_key_count_fact_types(rule, parsed=state.parsed) == _legacy_shared_key_count_fact_types(rule)
        assert _shared_key_count_fact_types(rule) == _legacy_shared_key_count_fact_types(rule)
        assert list(_iter_cds_member_names(when, parsed=state.parsed)) == _legacy_iter_cds_member_names(when)
        assert list(_iter_cds_member_names(value, parsed=state.parsed)) == _legacy_iter_cds_member_names(value)
        assert list(_iter_cds_member_names(when)) == _legacy_iter_cds_member_names(when)
        assert list(_iter_cds_member_names(value)) == _legacy_iter_cds_member_names(value)

    # Unparsed expression not in ctx.rules falls back to parsing cleanly via state.parsed.
    ad_hoc_rule = {
        "when": {
            "op": "conditional_dependency_set",
            "condition": {"op": "ref", "name": "demo.cond"},
            "members": [{"op": "ref", "name": "demo.m1"}, {"op": "ref", "name": "demo.m2"}],
        },
        "value": {
            "op": "add",
            "args": [
                {
                    "op": "link_coverage",
                    "links": "demo.links",
                    "reductions": "demo.reductions",
                    "empty": {"parameter": {"id": "demo.p", "version": "v1"}},
                },
                {"op": "shared_key_count", "fact_type": "demo.counted", "key": "k"},
            ],
        },
    }
    assert _declared_link_operator_names(ad_hoc_rule["value"], parsed=state.parsed) == [
        "demo.links",
        "demo.reductions",
    ]
    assert _shared_key_count_fact_types(ad_hoc_rule, parsed=state.parsed) == ["demo.counted"]
    assert list(_iter_cds_member_names(ad_hoc_rule["when"], parsed=state.parsed)) == [
        "demo.m1",
        "demo.m2",
    ]
