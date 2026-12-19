"""The parsed rule AST holds what today's dict walkers compute.

6B-1: nothing in ``packages/`` reads ``rule_ast`` yet. Parity here is checked
against the walkers in ``package_validation`` and ``marshal`` on every rule and
attachment citizen in ``packages/content/``.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from dataclasses import FrozenInstanceError, is_dataclass
from pathlib import Path
from typing import Any

import pytest

from packages.derivation import marshal, package_validation as pv
from packages.derivation.validation import expressions, selection as selection_checks, walkers
from packages.derivation.rule_ast import (
    NODE_TYPES,
    ParsedAttachmentRule,
    ParsedRuleArtifact,
    RuleAstError,
    parse_attachment,
    parse_citizen,
    parse_expr,
    parse_row_source,
    expr_facts,
    parse_rule,
    selection_dependency_names,
)
from packages.derivation.rule_ast.nodes import EXPR_NODE_TYPES, ROW_SOURCE_TYPES, RefExpr

CONTENT = Path(__file__).resolve().parents[2] / "packages" / "content"

EXPECTED_OPS = frozenset({
    "add", "all", "any", "block", "bound_sources", "bracket_fold", "categorical_compare",
    "category_literal", "choose", "collect", "collect_categorical_all_equal", "collect_members",
    "collect_subject_results", "compare", "conditional_dependency_set", "count", "date_compare",
    "divide", "enumerate_published", "link_count", "link_coverage", "max", "multiply", "not",
    "parameter", "range_lookup", "ref", "require_closed", "require_paired", "round",
    "shared_key_count", "subtract",
})


def _core_citizens() -> list[dict[str, Any]]:
    citizens = []
    for path in sorted(CONTENT.rglob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(document, dict) and document.get("schema") in (
            "rule-artifact.v1", "attachment-rule.v1",
        ):
            citizens.append(document)
    return citizens


CORE = _core_citizens()
RULES = [c for c in CORE if c["schema"] == "rule-artifact.v1"]
ATTACHMENTS = [c for c in CORE if c["schema"] == "attachment-rule.v1"]


def _label(citizen: dict[str, Any]) -> str:
    return f"{citizen.get('id')}@{citizen.get('version')}"


def _sorted(values: Any) -> list[Any]:
    return sorted(values)


def _arm_roots(raw: dict[str, Any]) -> list[tuple[Any, Any]]:
    """(when, value) raw pairs of each selection path then the default."""
    selection = raw.get("selection")
    if not isinstance(selection, dict):
        return []
    arms = [a for a in selection.get("paths", []) if isinstance(a, dict)]
    default = selection.get("default")
    if isinstance(default, dict):
        arms.append(default)
    return [(arm.get("when"), arm.get("value")) for arm in arms]


# -- the closed union ----------------------------------------------------------


def test_node_union_is_the_32_ops() -> None:
    ops = [node.op for node in NODE_TYPES]
    assert len(ops) == len(set(ops)) == 32
    assert set(ops) == EXPECTED_OPS
    assert len(EXPR_NODE_TYPES) == 29 and len(ROW_SOURCE_TYPES) == 3


def test_every_node_class_is_frozen_and_slotted() -> None:
    for node_type in NODE_TYPES:
        params = node_type.__dataclass_params__  # type: ignore[attr-defined]
        assert is_dataclass(node_type) and params.frozen, node_type
        assert "__dict__" not in dir(node_type), node_type
        assert hasattr(node_type, "__slots__"), node_type


def test_nodes_reject_assignment() -> None:
    node = parse_expr({"op": "ref", "name": "demo.symbol"})
    assert isinstance(node, RefExpr)
    with pytest.raises(FrozenInstanceError):
        node.name = "demo.other"  # type: ignore[misc]


def test_core_uses_every_op_and_parses_whole() -> None:
    assert RULES and ATTACHMENTS
    seen: set[str] = set()
    for citizen in CORE:
        parsed = parse_citizen(citizen)
        if isinstance(parsed, ParsedRuleArtifact):
            seen |= parsed.facts.ops
        else:
            seen |= {source.op for item in parsed.itemizations for source in item.row_sources}
    assert seen == EXPECTED_OPS


def test_parse_keeps_the_raw_citizen() -> None:
    for citizen in CORE:
        parsed = parse_citizen(citizen)
        assert parsed.raw is citizen


def test_unparsed_parse_time_for_the_core(capsys: pytest.CaptureFixture[str]) -> None:
    started = time.perf_counter()
    for citizen in CORE:
        parse_citizen(citizen)
    elapsed = time.perf_counter() - started
    with capsys.disabled():
        print(f"\nrule_ast: parsed {len(CORE)} core citizens in {elapsed * 1000:.0f} ms (unprofiled)")
    assert elapsed < 30


# -- failures --------------------------------------------------------------------


def test_unknown_op_raises() -> None:
    with pytest.raises(RuleAstError, match="bogus"):
        parse_expr({"op": "bogus"})
    with pytest.raises(RuleAstError, match="bogus"):
        parse_expr({"op": "add", "args": [1, {"op": "not", "value": {"op": "bogus"}}]})
    with pytest.raises(RuleAstError, match="bogus"):
        parse_row_source({"op": "bogus"})
    with pytest.raises(RuleAstError):
        parse_row_source({"op": "ref", "name": "demo.symbol"})


def test_unknown_op_in_a_citizen_raises() -> None:
    rule = dict(RULES[0], when={"op": "choose", "when": True, "then": 1, "else": {"op": "bogus"}})
    with pytest.raises(RuleAstError, match="bogus"):
        parse_rule(rule)
    arm_rule = dict(RULES[0], selection={"paths": [{"when": {"op": "bogus"}, "value": 1}]})
    with pytest.raises(RuleAstError, match="bogus"):
        parse_rule(arm_rule)
    attachment = json.loads(json.dumps(ATTACHMENTS[0]))
    attachment["itemizations"][0]["row_sets"][0]["rows"] = {"op": "bogus"}
    with pytest.raises(RuleAstError, match="bogus"):
        parse_attachment(attachment)


def test_malformed_node_raises() -> None:
    for raw in ({"op": "ref"}, {"op": "ref", "name": 3}, {"op": "add", "args": 1},
                {"op": "subtract", "left": 1}, {"op": "divide", "left": 1, "right": 2,
                 "min_decimal_places": "2", "rounding": "down"},
                {"op": "conditional_dependency_set", "condition": True, "members": [1]},
                {"op": "category_literal", "fact_type": "x", "value": "y"}, [1]):
        with pytest.raises(RuleAstError):
            parse_expr(raw)


def test_wrong_schema_raises() -> None:
    with pytest.raises(RuleAstError):
        parse_rule(ATTACHMENTS[0])
    with pytest.raises(RuleAstError):
        parse_attachment(RULES[0])
    with pytest.raises(RuleAstError):
        parse_citizen({"schema": "fact-type.v1"})


# -- parity with the dict walkers ------------------------------------------------


def _walk_union(raw: dict[str, Any], walker: Any) -> list[Any]:
    return [item for expression in expressions._rule_expression_nodes(raw) for item in walker(expression)]


def test_rule_symbol_sets_match_the_walkers() -> None:
    for raw in RULES:
        parsed = parse_rule(raw)
        label = _label(raw)
        facts = parsed.facts

        refs = _walk_union(raw, walkers._iter_ref_names)
        assert parsed.referenced_symbols == set(refs), label
        # The walker revisits a selection arm through the block and again through
        # the arm, so only the sets are comparable here; per-root tests below
        # compare counts.
        assert {ref.name for ref in facts.refs} == set(refs), label
        marshal_refs = {
            name for root in (raw.get("when"), raw.get("value"), *(r for pair in _arm_roots(raw) for r in pair))
            for name in marshal._iter_ref_names(root)
        }
        assert parsed.referenced_symbols == marshal_refs, label

        assert parsed.source_sets == set(_walk_union(raw, walkers._iter_source_sets)), label
        # Sorted: the typed pass visits node fields in declaration order, the
        # walker in JSON key order. Repeats are kept, so lengths and counts match.
        assert _sorted(parsed.required_symbols) == _sorted(marshal._rule_required_symbols(raw)), label
        assert parsed.requires == tuple(raw.get("requires", [])), label

        assert facts.collect_source_sets == set(_walk_union(raw, walkers._iter_collect_source_sets)), label
        assert facts.require_closed_source_sets == set(
            _walk_union(raw, walkers._iter_require_closed_source_sets)), label
        assert facts.bound_source_names == set(_walk_union(raw, walkers._iter_bound_source_names)), label
        assert facts.parameter_and_table_ids == set(
            _walk_union(raw, walkers._iter_parameter_and_table_refs)), label
        assert facts.cds_member_names == set(_walk_union(raw, expressions._iter_cds_member_names)), label
        assert facts.category_literal_fact_types == set(
            _walk_union(raw, expressions._iter_category_literal_fact_types)), label
        assert facts.category_literal_pins == set(
            _walk_union(raw, expressions._iter_category_literal_fact_type_pins)), label
        assert facts.ref_field_bindings == set(_walk_union(raw, expressions._iter_ref_field_bindings)), label
        assert facts.ops & expressions._BOUNDED_SELECTION_DYNAMIC_OPS == set(
            _walk_union(raw, expressions._iter_bounded_selection_dynamic_ops)), label


def test_rule_node_sets_match_the_walkers() -> None:
    for raw in RULES:
        facts = parse_rule(raw).facts
        label = _label(raw)
        assert {(c.name, c.source_set) for c in facts.collect_exprs} == {
            (n["name"], n["source_set"]) for n in _walk_union(raw, walkers._iter_collect_exprs)}, label
        assert {
            (n.links, n.reductions, n.empty_parameter.id, n.empty_parameter.version)
            for n in facts.link_coverage_nodes
        } == {
            (n["links"], n["reductions"], n["empty"]["parameter"]["id"],
             n["empty"]["parameter"]["version"])
            for n in _walk_union(raw, pv._iter_link_coverage_nodes)}, label
        assert {n.links for n in facts.link_count_nodes} == {
            n["links"] for n in _walk_union(raw, walkers._iter_link_count_nodes)}, label
        assert {(n.fact_type, n.key) for n in facts.shared_key_count_nodes} == {
            (n["fact_type"], n["key"]) for n in _walk_union(raw, walkers._iter_shared_key_count_nodes)}, label
        assert {(n.key, n.withholding, n.income) for n in facts.require_paired_nodes} == {
            (n["key"], n["withholding"], tuple(n["income"]))
            for n in _walk_union(raw, walkers._iter_require_paired_nodes)}, label


def test_when_and_value_facts_are_per_root() -> None:
    for raw in RULES:
        parsed = parse_rule(raw)
        label = _label(raw)
        for root, facts in ((raw.get("when"), parsed.when_facts), (raw.get("value"), parsed.value_facts)):
            assert facts.ref_names == set(walkers._iter_ref_names(root)), label
            assert facts.source_sets == set(walkers._iter_source_sets(root)), label
            assert len(facts.link_coverage_nodes) == len(list(pv._iter_link_coverage_nodes(root))), label
            assert len(facts.link_count_nodes) == len(list(walkers._iter_link_count_nodes(root))), label
            assert facts.ops & expressions._BOUNDED_SELECTION_DYNAMIC_OPS == set(
                expressions._iter_bounded_selection_dynamic_ops(root)), label


def test_selection_arms_match_the_walkers() -> None:
    saw_arm = False
    for raw in RULES:
        parsed = parse_rule(raw)
        label = _label(raw)
        selection = parsed.selection
        if selection is None:
            assert not _arm_roots(raw), label
            continue
        arms = [*selection.paths, *([selection.default] if selection.default else [])]
        assert [(a.raw.get("when"), a.raw.get("value")) for a in arms] == _arm_roots(raw), label
        for arm in arms:
            saw_arm = True
            assert arm.requires == tuple(arm.raw.get("requires", [])), label
            assert arm.when_facts.ref_names == set(walkers._iter_ref_names(arm.raw.get("when"))), label
            assert arm.value_facts.ref_names == set(walkers._iter_ref_names(arm.raw.get("value"))), label
            for root, facts in ((arm.raw.get("when"), arm.when_facts), (arm.raw.get("value"), arm.value_facts)):
                assert facts.parameter_and_table_ids == set(walkers._iter_parameter_and_table_refs(root)), label
                assert facts.bound_source_names == set(walkers._iter_bound_source_names(root)), label
                assert facts.collect_source_sets == set(walkers._iter_collect_source_sets(root)), label
                assert facts.require_closed_source_sets == set(
                    walkers._iter_require_closed_source_sets(root)), label
                assert facts.ops & expressions._BOUNDED_SELECTION_DYNAMIC_OPS == set(
                    expressions._iter_bounded_selection_dynamic_ops(root)), label
        assert selection.source_sets == set(walkers._iter_source_sets(selection.raw)), label
    assert saw_arm


def test_selection_dependency_names_match_the_walker() -> None:
    for raw in RULES:
        parsed = parse_rule(raw)
        label = _label(raw)
        roots = [(raw.get("when"), parsed.when), (raw.get("value"), parsed.value)]
        selection = parsed.selection
        if selection is not None:
            for arm in [*selection.paths, *([selection.default] if selection.default else [])]:
                roots += [(arm.raw.get("when"), arm.when), (arm.raw.get("value"), arm.value)]
        for dict_root, node_root in roots:
            counts = {
                n.source_set: n.name for n in parse_expr_nodes(node_root) if n.op == "count"
            }
            collects = frozenset(
                (n.name, n.source_set) for n in parse_expr_nodes(node_root) if n.op == "collect"
            )
            for satisfied in (frozenset(), collects):
                assert Counter(selection_dependency_names(node_root, counts, satisfied)) == Counter(
                    selection_checks._iter_selection_dependency_names(dict_root, counts, satisfied)), label


def parse_expr_nodes(root: Any) -> list[Any]:
    from packages.derivation.rule_ast import walk

    return list(walk(root))


def test_string_literals_match_the_walker() -> None:
    claims = 0
    for raw in RULES:
        parsed = parse_rule(raw)
        walked = set(_walk_union(raw, walkers._iter_string_literals))
        assert parsed.string_literals == walked, _label(raw)
        for root, facts in ((raw.get("when"), parsed.when_facts), (raw.get("value"), parsed.value_facts)):
            assert facts.string_literals == set(walkers._iter_string_literals(root)), _label(raw)
        claims += walkers._PLAIN_CASE_SUPPORTED in parsed.string_literals
    assert claims, "no core rule publishes plain-case-supported"
    # A ref that merely names it still trips the walker's guard, so it trips this.
    assert walkers._PLAIN_CASE_SUPPORTED in expr_facts(
        [parse_expr({"op": "ref", "name": walkers._PLAIN_CASE_SUPPORTED})]).string_literals


def test_selection_declarations_match_the_closure_helpers() -> None:
    reads = 0
    for raw in RULES:
        selection = parse_rule(raw).selection
        if selection is None:
            continue
        arms = [*selection.paths, *([selection.default] if selection.default else [])]
        for arm in arms:
            assert list(arm.subject_result_symbols) == pv.subject_result_read_symbols(arm.raw), _label(raw)
            activity = arm.raw.get("activity")
            assert list(arm.activity_fact_ids) == [
                p["id"] for p in pv.selection_activity_fact_pins(activity) if isinstance(p.get("id"), str)
            ], _label(raw)
            family = activity.get("source_family") if isinstance(activity, dict) else None
            assert arm.activity_source_family_id == (family or {}).get("id"), _label(raw)
            reads += len(arm.subject_result_symbols)
    assert reads


def test_parameter_key_absent_differs_from_null() -> None:
    absent = parse_expr({"op": "parameter", "parameter_id": "demo.p"})
    null = parse_expr({"op": "parameter", "parameter_id": "demo.p", "key": None})
    assert absent != null


def test_schema_valid_integer_float_is_accepted() -> None:
    node = parse_expr({"op": "divide", "left": 1, "right": 2, "min_decimal_places": 2.0, "rounding": "down"})
    assert node.min_decimal_places == 2  # type: ignore[union-attr]


def test_more_malformed_nodes_raise() -> None:
    malformed: list[dict[str, Any]] = [
                {"op": "ref", "name": "demo.s", "field": None}, {"op": "add", "args": []},
                {"op": "collect_subject_results", "source_family": {"id": "a", "version": "v1"},
                 "subject": {"id": "a", "version": "v1"}, "publisher": {"id": "a", "version": "v1"},
                 "symbol": "s", "omit_zero_rows": False}]
    for raw in malformed:
        with pytest.raises(RuleAstError):
            (parse_row_source if raw["op"].startswith("collect_s") else parse_expr)(raw)
    for bad in (dict(RULES[0], requires=[3]), dict(ATTACHMENTS[0], requirement=None)):
        with pytest.raises(RuleAstError):
            parse_citizen(bad)


def test_attachments_match_the_walkers() -> None:
    for raw in ATTACHMENTS:
        parsed = parse_attachment(raw)
        label = _label(raw)
        assert isinstance(parsed, ParsedAttachmentRule)
        assert parsed.source_sets == {
            family for item in raw["itemizations"] for family in walkers._iter_source_sets(item)
        }, label
        assert _sorted(parsed.required_symbols) == _sorted(marshal._rule_required_symbols(raw)), label
        assert parsed.referenced_symbols == set(walkers._iter_ref_names(raw)) == set(), label
        assert [i.raw for i in parsed.itemizations] == raw["itemizations"], label
        for item in parsed.itemizations:
            assert item.source_sets == set(walkers._iter_source_sets(item.raw)), label
            raw_ops = Counter(_ops_in(item.raw))
            assert Counter(source.op for source in item.row_sources) == raw_ops, label


def _ops_in(node: Any) -> list[str]:
    if isinstance(node, dict):
        found = [node["op"]] if "op" in node else []
        for child in node.values():
            found += _ops_in(child)
        return found
    if isinstance(node, list):
        return [op for item in node for op in _ops_in(item)]
    return []
