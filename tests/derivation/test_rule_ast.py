"""The parsed rule AST holds the precomputed symbol and node sets for rules and attachments."""

from __future__ import annotations

import json
import time
from collections import Counter
from dataclasses import FrozenInstanceError, is_dataclass
from pathlib import Path
from typing import Any

import pytest

from packages.derivation import marshal, package_validation as pv
from packages.derivation.validation import expressions, walkers
from packages.derivation.rule_ast import (
    NODE_TYPES,
    ExactPin,
    LayeredChild,
    ParsedAttachmentRule,
    ParsedRuleArtifact,
    RuleAstError,
    StandingDefault,
    expr_facts,
    layered_symbols,
    parse_attachment,
    parse_citizen,
    parse_expr,
    parse_row_source,
    parse_rule,
    selection_dependency_names,
    walk,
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


# -- expected symbol and node sets -----------------------------------------------


def test_precomputed_rule_sets_match_expected() -> None:
    synthetic_rule: dict[str, Any] = {
        "schema": "rule-artifact.v1",
        "id": "demo.rule.ast-sets",
        "version": "v1",
        "requires": ["demo.req"],
        "when": {
            "op": "all",
            "args": [
                {"op": "require_closed", "source_set": "demo.family.closed"},
                {
                    "op": "conditional_dependency_set",
                    "condition": {"op": "ref", "name": "demo.cond"},
                    "members": [{"op": "ref", "name": "demo.cds-member"}],
                },
                {
                    "op": "require_paired",
                    "key": "statement",
                    "withholding": "demo.ft.wh",
                    "income": ["demo.ft.inc1", "demo.ft.inc2"],
                },
            ],
        },
        "value": {
            "op": "choose",
            "when": {
                "op": "categorical_compare",
                "left": {"op": "ref", "name": "demo.cat", "field": "kind"},
                "right": {
                    "op": "category_literal",
                    "fact_type": {"id": "demo.ft.cat", "version": "v2"},
                    "value": "yes",
                },
                "cmp": "eq",
            },
            "then": {
                "op": "add",
                "args": [
                    {"op": "collect", "name": "demo.col", "source_set": "demo.family.col"},
                    {"op": "count", "name": "demo.cnt", "source_set": "demo.family.cnt"},
                    {"op": "bound_sources", "name": "demo.bound"},
                    {"op": "parameter", "parameter_id": "demo.param.1"},
                    {"op": "range_lookup", "table_id": "demo.table.1", "key": "a", "value": 1},
                    {"op": "bracket_fold", "table_id": "demo.table.2", "key": "b", "value": 2},
                    {
                        "op": "link_coverage",
                        "links": "demo.ft.link",
                        "reductions": "demo.red",
                        "empty": {"parameter": {"id": "demo.param.empty", "version": "v3"}},
                    },
                    {"op": "link_count", "links": "demo.ft.link"},
                    {"op": "shared_key_count", "fact_type": "demo.ft.shared", "key": "k"},
                ],
            },
            "else": "plain-case-supported",
        },
    }
    parsed = parse_rule(synthetic_rule)
    facts = parsed.facts

    assert parsed.requires == ("demo.req",)
    assert parsed.referenced_symbols == {"demo.cond", "demo.cds-member", "demo.cat"}
    assert parsed.source_sets == {"demo.family.closed", "demo.family.col", "demo.family.cnt"}
    assert Counter(parsed.required_symbols) == Counter(
        ["demo.req", "demo.cond", "demo.cds-member", "demo.cat"]
    )
    assert list(parsed.required_symbols) == marshal._rule_required_symbols(synthetic_rule)

    assert facts.collect_source_sets == {"demo.family.col"}
    assert facts.require_closed_source_sets == {"demo.family.closed"}
    assert facts.bound_source_names == {"demo.bound"}
    assert facts.parameter_and_table_ids == {"demo.param.1", "demo.table.1", "demo.table.2"}
    assert facts.cds_member_names == {"demo.cds-member"}
    assert facts.category_literal_fact_types == {"demo.ft.cat"}
    assert facts.category_literal_pins == {("demo.ft.cat", "v2")}
    assert facts.ref_field_bindings == {("demo.cat", "kind")}
    assert {(c.name, c.source_set) for c in facts.collect_exprs} == {("demo.col", "demo.family.col")}
    assert {
        (n.links, n.reductions, n.empty_parameter.id, n.empty_parameter.version)
        for n in facts.link_coverage_nodes
    } == {("demo.ft.link", "demo.red", "demo.param.empty", "v3")}
    assert {n.links for n in facts.link_count_nodes} == {"demo.ft.link"}
    assert {(n.fact_type, n.key) for n in facts.shared_key_count_nodes} == {("demo.ft.shared", "k")}
    assert {(n.key, n.withholding, n.income) for n in facts.require_paired_nodes} == {
        ("statement", "demo.ft.wh", ("demo.ft.inc1", "demo.ft.inc2"))
    }
    assert facts.ops & expressions._BOUNDED_SELECTION_DYNAMIC_OPS == {
        "bound_sources", "bracket_fold", "category_literal", "categorical_compare",
        "collect", "conditional_dependency_set", "count", "parameter", "range_lookup",
        "require_closed",
    }
    assert walkers._PLAIN_CASE_SUPPORTED in parsed.string_literals


def _layered_rule(**changes: Any) -> dict[str, Any]:
    def pin(fact_id: str) -> dict[str, str]:
        return {"id": fact_id, "version": "v1"}

    block: dict[str, Any] = {
        "node": {"fact_type": pin("demo.node"), "qualifies": ["yes"], "fails": ["no"], "description": "Demo node."},
        "children": [
            {"symbol": "demo.proof", "qualifies": [1], "fails": [0], "description": "Demo proof."},
            {"fact_type": pin("demo.child"), "qualifies": ["met"], "fails": ["unmet"], "description": "Demo child."},
        ],
        "combine": "all",
        "standing_default": {"posture": pin("demo.posture"), "scope": "demo-topic", "value": "yes"},
        "left_with_person": ["Demo judgment."],
        **changes,
    }
    return {
        "schema": "rule-artifact.v1", "id": "demo.rule.ast-layered", "version": "v1",
        "requires": ["demo.req"], "when": {"op": "ref", "name": "demo.gate"}, "layered": block,
    }


def test_layered_block_parses_and_joins_the_symbol_sets() -> None:
    raw = _layered_rule()
    parsed = parse_rule(raw)
    layered = parsed.layered
    assert layered is not None and parsed.selection is None
    assert (layered.node, layered.qualifies, layered.fails, layered.description) == (
        ExactPin("demo.node", "v1"), ("yes",), ("no",), "Demo node.")
    assert layered.children == (
        LayeredChild("demo.proof", None, "demo.proof", (1,), (0,), "Demo proof."),
        LayeredChild("demo.child", ExactPin("demo.child", "v1"), None, ("met",), ("unmet",), "Demo child."),
    )
    assert layered.combine == "all" and layered.left_with_person == ("Demo judgment.",)
    assert layered.standing_default == StandingDefault(ExactPin("demo.posture", "v1"), "demo-topic", "yes")

    # The node, then the children as declared, then the posture.
    order = ["demo.node", "demo.proof", "demo.child", "demo.posture"]
    assert list(layered_symbols(layered)) == order
    assert list(parsed.required_symbols) == ["demo.req", "demo.gate", *order]
    assert list(parsed.required_symbols) == marshal._rule_required_symbols(raw)
    assert parsed.referenced_symbols == {"demo.gate", *order}
    assert parsed.facts.ref_names == {"demo.gate"}
    # The node publishes its own values; "all" only tests the children's.
    assert {"yes", "no"} <= parsed.string_literals
    assert not {"met", "unmet"} & parsed.string_literals


def test_only_a_same_child_can_publish_its_values() -> None:
    child = {"symbol": "demo.answer", "qualifies": ["plain-case-supported"], "fails": [], "description": "Demo."}
    for combine, publishes in (("all", False), ("any_proves", False), ("same", True)):
        parsed = parse_rule(_layered_rule(children=[child], combine=combine))
        assert (walkers._PLAIN_CASE_SUPPORTED in parsed.string_literals) is publishes, combine


def test_layered_block_without_children_or_default() -> None:
    raw = _layered_rule(children=[])
    raw["layered"].pop("standing_default")
    parsed = parse_rule(raw)
    assert parsed.layered is not None and parsed.layered.standing_default is None
    assert parsed.required_symbols == ("demo.req", "demo.gate", "demo.node")


def test_layered_integer_values_accept_an_integral_float() -> None:
    child = {"symbol": "demo.proof", "qualifies": [1.0], "fails": [], "description": "Demo proof."}
    parsed = parse_rule(_layered_rule(children=[child]))
    assert parsed.layered is not None
    value = parsed.layered.children[0].qualifies[0]
    assert value == 1 and type(value) is int


def test_layered_boolean_values_are_preserved_distinct_from_ints() -> None:
    node = {**_layered_rule()["layered"]["node"], "qualifies": [True], "fails": [False]}
    child = {"symbol": "demo.proof", "qualifies": [True], "fails": [False], "description": "Demo proof."}
    parsed = parse_rule(_layered_rule(node=node, children=[child]))
    assert parsed.layered is not None
    assert parsed.layered.qualifies == (True,) and type(parsed.layered.qualifies[0]) is bool
    assert parsed.layered.fails == (False,) and type(parsed.layered.fails[0]) is bool
    assert parsed.layered.children[0].qualifies == (True,) and type(parsed.layered.children[0].qualifies[0]) is bool


def test_malformed_layered_blocks_raise() -> None:
    child = {"symbol": "demo.proof", "qualifies": [1], "fails": [0], "description": "Demo proof."}
    pin = {"id": "demo.child", "version": "v1"}
    node = _layered_rule()["layered"]["node"]
    malformed: list[dict[str, Any]] = [
        {"node": None}, {"node": {**node, "fact_type": "demo.node"}}, {"node": {**node, "qualifies": [1]}},
        {"children": None}, {"children": [3]}, {"children": [{**child, "fact_type": pin}]},
        {"children": [{key: value for key, value in child.items() if key != "symbol"}]},
        {"children": [{**child, "qualifies": [None]}]}, {"children": [{**child, "qualifies": [0.5]}]},
        {"children": [{**child, "description": None}]}, {"combine": None}, {"left_with_person": None},
        {"standing_default": "yes"}, {"standing_default": {"posture": pin, "value": "yes"}},
    ]
    for changes in malformed:
        with pytest.raises(RuleAstError, match="layered"):
            parse_rule(_layered_rule(**changes))
    with pytest.raises(RuleAstError, match="layered"):
        parse_rule({**_layered_rule(), "layered": None})


def test_core_rule_invariants() -> None:
    saw_arm = False
    claims = 0
    for raw in RULES:
        parsed = parse_rule(raw)
        label = _label(raw)
        assert parsed.requires == tuple(raw.get("requires", [])), label
        layered = layered_symbols(parsed.layered) if parsed.layered is not None else ()
        assert (parsed.layered is not None) == ("layered" in raw), label
        assert parsed.referenced_symbols == {ref.name for ref in parsed.facts.refs} | set(layered), label
        assert list(parsed.required_symbols) == marshal._rule_required_symbols(raw), label
        assert parsed.when_facts.ref_names | parsed.value_facts.ref_names <= parsed.referenced_symbols, label
        for root, facts in ((raw.get("when"), parsed.when_facts), (raw.get("value"), parsed.value_facts)):
            assert len(facts.link_coverage_nodes) == json.dumps(root).count('"op": "link_coverage"'), label
        selection = parsed.selection
        if selection is None:
            assert not _arm_roots(raw), label
        else:
            arms = [*selection.paths, *([selection.default] if selection.default else [])]
            assert [(a.raw.get("when"), a.raw.get("value")) for a in arms] == _arm_roots(raw), label
            for arm in arms:
                saw_arm = True
                assert arm.requires == tuple(arm.raw.get("requires", [])), label
                assert arm.facts.ref_names == arm.when_facts.ref_names | arm.value_facts.ref_names, label
        claims += walkers._PLAIN_CASE_SUPPORTED in parsed.string_literals
    assert saw_arm
    assert claims, "no core rule publishes plain-case-supported"


def test_selection_dependency_names_rules() -> None:
    expr = parse_expr({
        "op": "all",
        "args": [
            {"op": "ref", "name": "demo.direct"},
            {"op": "count", "name": "demo.member", "source_set": "demo.family"},
            {"op": "collect", "name": "demo.col", "source_set": "demo.family"},
            {
                "op": "conditional_dependency_set",
                "condition": {"op": "ref", "name": "demo.cond"},
                "members": [{"op": "ref", "name": "demo.cds-only"}],
            },
        ],
    })
    assert Counter(selection_dependency_names(expr, {})) == Counter(
        ["demo.direct", "demo.member", "demo.col", "demo.cond"]
    )
    assert Counter(selection_dependency_names(expr, {"demo.family": "demo.member"})) == Counter(
        ["demo.direct", "demo.col", "demo.cond"]
    )
    assert Counter(
        selection_dependency_names(
            expr,
            {"demo.family": "demo.member"},
            frozenset({("demo.col", "demo.family")}),
        )
    ) == Counter(["demo.direct", "demo.cond"])


def test_string_literals_excludes_compared_operands() -> None:
    compared_only = parse_expr({
        "op": "compare",
        "left": {"op": "ref", "name": "demo.x"},
        "right": walkers._PLAIN_CASE_SUPPORTED,
        "cmp": "eq",
    })
    assert walkers._PLAIN_CASE_SUPPORTED not in expr_facts([compared_only]).string_literals
    # A ref that merely names it still trips the guard.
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


def test_field_refs_and_parameter_reads_preserve_order_and_multiplicity() -> None:
    rule: dict[str, Any] = {
        "schema": "rule-artifact.v1",
        "id": "demo.rule.multiplicity",
        "version": "v1",
        "requires": [],
        "when": {
            "op": "all",
            "args": [
                {"op": "ref", "name": "demo.a", "field": "f1"},
                {"op": "ref", "name": "demo.a", "field": "f1"},
            ],
        },
        "value": {
            "op": "add",
            "args": [
                {"op": "parameter", "parameter_id": "demo.p2"},
                {"op": "parameter", "parameter_id": "demo.p1"},
                {"op": "parameter", "parameter_id": "demo.p1"},
                {"op": "ref", "name": "demo.a", "field": "f1"},
            ],
        },
    }
    parsed = parse_rule(rule)
    assert [(r.name, r.field) for r in parsed.when_facts.refs] == [("demo.a", "f1"), ("demo.a", "f1")]
    assert [(r.name, r.field) for r in parsed.value_facts.refs] == [("demo.a", "f1")]
    from packages.derivation.rule_ast.nodes import ParameterExpr

    param_order = [n.parameter_id for n in walk(parsed.value) if isinstance(n, ParameterExpr)]
    assert param_order == ["demo.p2", "demo.p1", "demo.p1"]


def test_marshalled_run_context_cannot_be_forged_via_replace() -> None:
    import copy
    from dataclasses import replace

    minted = marshal.MarshalledRunContext._mint(None)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        marshal.MarshalledRunContext(None, object())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        replace(minted, _context="forged")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        copy.replace(minted, _context="forged")  # type: ignore[attr-defined]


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


def test_attachments_expected_sets() -> None:
    for raw in ATTACHMENTS:
        parsed = parse_attachment(raw)
        label = _label(raw)
        assert isinstance(parsed, ParsedAttachmentRule)
        assert list(parsed.required_symbols) == marshal._rule_required_symbols(raw), label
        assert parsed.referenced_symbols == frozenset(), label
        assert [i.raw for i in parsed.itemizations] == raw["itemizations"], label
        assert parsed.source_sets == frozenset().union(*(i.source_sets for i in parsed.itemizations)), label
        for item in parsed.itemizations:
            raw_ops = Counter(_ops_in(item.raw))
            assert Counter(source.op for source in item.row_sources) == raw_ops, label
            assert all(node.op in EXPECTED_OPS for source in item.row_sources for node in walk(source)), label


def _ops_in(node: Any) -> list[str]:
    if isinstance(node, dict):
        found = [node["op"]] if "op" in node else []
        for child in node.values():
            found += _ops_in(child)
        return found
    if isinstance(node, list):
        return [op for item in node for op in _ops_in(item)]
    return []
