"""Stage 2B-2a: the contracts for layered rules, resolution, conflicts, the
assumption tree and the supersession preview.

Package validation runs on a synthetic ``demo.*`` package with one layered
rule per combiner, a symbol child, a value left unresolved and a childless
node. Each negative case changes one thing and asserts the one issue code it
should raise. The schema cases validate one instance per new field and reject
one mutation each. No runner reads ``layered`` yet (2B-2b).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Callable

import pytest

from packages.derivation.authorization_closure import build_pinned_dependency_edges
from packages.derivation.loader import DerivationSchemas
from packages.derivation.package_validation import package_instance_checksum, validate_package
from packages.derivation.validation import passes_layered
from packages.kernel.schema_registry import SchemaValidationError

REPO = Path(__file__).resolve().parents[2]
CONTENT = REPO / "packages" / "content" / "tax" / "2025"
SCHEMAS = DerivationSchemas()

SCOPE = {"jurisdiction": "us", "tax_year": 2025, "family": "demo-layered"}
YEAR_KEY = [{"name": "tax-year", "kind": "literal", "values": ["2025"]}]
ANSWER = {"type": "string", "enum": ["yes", "no", "cannot-tell"]}
AMOUNT_OR_NONE = {"oneOf": [{"type": "number"}, {"type": "string", "enum": ["none", "cannot-tell"]}]}

NODE = "demo.layered.node"
CHILD_A = "demo.layered.child-a"
SAME_NODE = "demo.layered.same-node"
LOCAL = "demo.layered.local-answer"
ANY_NODE = "demo.layered.any-node"
CHILDLESS = "demo.layered.childless-node"
SOURCE = "demo.layered.source-answer"
AMOUNT = "demo.layered.amount"
AMOUNT_OR_UNKNOWN = "demo.layered.amount-or-unknown"
ROSTER_ANSWER = "demo.layered.roster-answer"
ELECTION = "demo.layered.election"
POSTURE = "demo.posture.ordinary-defaults"
ROSTER_FAMILY = "demo.family.child-roster"

PROOF = "demo.layered.source-current-yes"
SAME_EFFECTIVE = "demo.layered.same-node-effective"

RULE_ALL = "demo.rule.layered-all"
RULE_ANY = "demo.rule.layered-any"
RULE_SAME = "demo.rule.layered-same"
RULE_CHILDLESS = "demo.rule.layered-childless"
RULE_PROOF = "demo.rule.layered-source-current-yes"


def _pin(fact_id: str, version: str = "v1") -> dict[str, str]:
    return {"id": fact_id, "version": version}


def _fact_type(fact_id: str, value_schema: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {
        "schema": "fact-type.v1", "id": fact_id, "version": "v1", "title": f"Demo {fact_id}",
        "nature": "determinable", "identity_keys": copy.deepcopy(YEAR_KEY),
        "value_schema": value_schema, "supersession": {"policy": "free"}, **extra,
    }


def _posture_schema(scopes: list[str]) -> dict[str, Any]:
    on_off = {"enum": ["on", "off"]}
    return {
        "type": "object",
        "properties": {
            "default": dict(on_off),
            "overrides": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"scope": {"enum": scopes}, "value": dict(on_off)},
                    "required": ["scope", "value"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["default", "overrides"],
        "additionalProperties": False,
    }


def _fact_types() -> list[dict[str, Any]]:
    roster_keys = [{"name": "child", "kind": "entity", "entity_kind": "tax.us.eic-child"}, *YEAR_KEY]
    return [
        _fact_type(NODE, dict(ANSWER)),
        _fact_type(CHILD_A, dict(ANSWER)),
        _fact_type(SAME_NODE, dict(ANSWER)),
        _fact_type(LOCAL, dict(ANSWER)),
        _fact_type(ANY_NODE, {"type": "string", "enum": ["yes", "no"]}),
        _fact_type(CHILDLESS, {"type": "string", "enum": ["yes", "no"]}),
        _fact_type(SOURCE, {"type": "string", "enum": ["yes", "no"]}),
        _fact_type(AMOUNT, {"type": "number"}),
        _fact_type(AMOUNT_OR_UNKNOWN, AMOUNT_OR_NONE),
        {**_fact_type(ROSTER_ANSWER, {"type": "string", "enum": ["yes", "no"]}), "identity_keys": roster_keys},
        _fact_type(ELECTION, {"type": "string", "enum": ["yes", "no"]}, nature="elective"),
        _fact_type(POSTURE, _posture_schema(["demo-topic"])),
    ]


def _rule(rule_id: str, publishes: str, **body: Any) -> dict[str, Any]:
    return {
        "schema": "rule-artifact.v1", "id": rule_id, "version": "v1", "scope": dict(SCOPE),
        "role": "computation", "requires": [], "pins": [], "when": True, "publishes": publishes,
        "blocked": {"code": "DEPENDENCY_ABSENT", "missing": []}, **body,
    }


def _default(value: str = "yes", scope: str = "demo-topic") -> dict[str, Any]:
    return {"posture": _pin(POSTURE), "scope": scope, "value": value}


def _node(fact_id: str, qualifies: list[Any], fails: list[Any]) -> dict[str, Any]:
    return {"fact_type": _pin(fact_id), "qualifies": qualifies, "fails": fails, "description": f"Demo node {fact_id}."}


def _child(source: str, qualifies: list[Any], fails: list[Any], *, symbol: bool = False) -> dict[str, Any]:
    named: dict[str, Any] = {"symbol": source} if symbol else {"fact_type": _pin(source)}
    return {**named, "qualifies": qualifies, "fails": fails, "description": f"Demo child {source}."}


def _rules() -> dict[str, dict[str, Any]]:
    yes_literal = {"op": "category_literal", "fact_type": _pin(SOURCE), "value": "yes"}
    proof = _rule(RULE_PROOF, PROOF, requires=[SOURCE], value={
        "op": "choose",
        "when": {"op": "categorical_compare", "cmp": "eq", "left": {"op": "ref", "name": SOURCE}, "right": yes_literal},
        "then": 1,
        "else": 0,
    })
    same = _rule(RULE_SAME, SAME_EFFECTIVE, layered={
        "node": _node(SAME_NODE, ["yes"], ["no"]),
        "children": [_child(LOCAL, ["yes"], ["no"])],
        "combine": "same",
        "standing_default": _default(),
        "left_with_person": [],
    })
    # CHILD_A's "cannot-tell" is in neither list: an unresolved value.
    every = _rule(RULE_ALL, "demo.layered.node-effective", layered={
        "node": _node(NODE, ["yes"], ["no"]),
        "children": [_child(CHILD_A, ["yes"], ["no"]), _child(SAME_EFFECTIVE, ["yes"], ["no"], symbol=True)],
        "combine": "all",
        "standing_default": _default(),
        "left_with_person": ["Whether the demo case applies is yours to answer."],
    })
    proves = _rule(RULE_ANY, "demo.layered.any-node-effective", layered={
        "node": _node(ANY_NODE, ["yes"], ["no"]),
        "children": [_child(PROOF, [1], [], symbol=True)],
        "combine": "any_proves",
        "standing_default": _default(),
        "left_with_person": [],
    })
    childless = _rule(RULE_CHILDLESS, "demo.layered.childless-node-effective", layered={
        "node": _node(CHILDLESS, ["yes"], ["no"]),
        "children": [],
        "combine": "all",
        "standing_default": _default(),
        "left_with_person": [],
    })
    return {rule["id"]: rule for rule in (proof, same, every, proves, childless)}


def _validate(
    rules: dict[str, dict[str, Any]] | None = None,
    fact_types: list[dict[str, Any]] | None = None,
    extra: tuple[tuple[str, dict[str, Any]], ...] = (),
    unbound: tuple[str, ...] = (),
    bindings: tuple[dict[str, Any], ...] = (),
) -> list[tuple[str, str, str]]:
    """Validate the demo package and return its issues as (member, code, detail)."""
    rules = _rules() if rules is None else rules
    facts = _fact_types() if fact_types is None else fact_types
    bundle: dict[str, Any] = {
        "schema": "bundle.v1", "id": "demo.layered.bundle", "version": "v1", "label": "Demo layered facts",
        "fact_types": facts,
    }
    members = [
        {"role": "fact-type-bundle", "schema": "bundle.v1", "id": bundle["id"], "version": "v1"},
        *({"role": "computation", "schema": "rule-artifact.v1", "id": rule_id, "version": "v1"} for rule_id in rules),
        *({"role": role, "schema": citizen["schema"], "id": citizen["id"], "version": citizen["version"]}
          for role, citizen in extra),
    ]
    bound = [fact["id"] for fact in facts]
    package: dict[str, Any] = {
        "schema": "artifact-package.v1", "id": "demo.package.layered", "version": "v1", "scope": dict(SCOPE),
        "admitted_schemas": ["bundle.v1", "rule-artifact.v1", "source-family.v1"],
        "composition_obligations": [], "conflict_semantics": [],
        "members": members,
        "entrypoints": [_pin(rule_id) for rule_id in rules],
        "input_bindings": [{"symbol": fact_id, "fact_type": _pin(fact_id), "mode": "required"}
                           for fact_id in dict.fromkeys(bound) if fact_id not in unbound] + list(bindings),
    }
    package["package_checksum"] = package_instance_checksum(package)
    corpus = {(c["id"], c["version"]): c for c in (bundle, *rules.values(), *(c for _, c in extra))}
    result = validate_package(package, corpus, SCHEMAS)
    return [(issue.member_id, issue.code, issue.detail) for issue in result.issues]


def _mutated(rule_id: str, change: Callable[[dict[str, Any]], None]) -> list[tuple[str, str, str]]:
    rules = _rules()
    change(rules[rule_id])
    return _validate(rules)


def _codes(issues: list[tuple[str, str, str]]) -> list[tuple[str, str]]:
    return sorted((member, code) for member, code, _detail in issues)


# -- package validation: positives ---------------------------------------------


def test_one_rule_per_combiner_validates() -> None:
    rules = _rules()
    combines = sorted(r["layered"]["combine"] for r in rules.values() if "layered" in r)
    assert combines == ["all", "all", "any_proves", "same"]
    assert _validate(rules) == []


def test_symbol_children_and_an_unresolved_value_validate() -> None:
    rules = _rules()
    every = rules[RULE_ALL]["layered"]
    assert [child.get("symbol") for child in every["children"]] == [None, SAME_EFFECTIVE]
    child_a = every["children"][0]
    assert "cannot-tell" not in child_a["qualifies"] + child_a["fails"]
    assert rules[RULE_ANY]["layered"]["children"][0] == _child(PROOF, [1], [], symbol=True)
    assert rules[RULE_CHILDLESS]["layered"]["children"] == []
    assert _validate(rules) == []


def test_no_standing_default_admits_tier_one_nodes() -> None:
    def drop_default(rule: dict[str, Any]) -> None:
        rule["layered"].pop("standing_default")

    for node in (ROSTER_ANSWER, ELECTION):
        def change(rule: dict[str, Any], node: str = node) -> None:
            drop_default(rule)
            rule["layered"]["node"] = _node(node, ["yes"], ["no"])

        assert _mutated(RULE_CHILDLESS, change) == [], node


def _boolean_scope(qualifies: Any = True, child: Any = False, default: Any = True) -> list[tuple[str, str, str]]:
    """A boolean node whose one child fails it when true, and is assumed false."""
    fact = _fact_type(CHILDLESS, {"type": "boolean"})
    local = _fact_type(SOURCE, {"type": "boolean"})
    rules = _rules()
    rules[RULE_CHILDLESS]["layered"].update(
        node=_node(CHILDLESS, [qualifies], [False]),
        children=[_child(SOURCE, [child], [True])],
        standing_default={**_default(), "value": default},
    )
    rules = {RULE_CHILDLESS: rules[RULE_CHILDLESS]}
    return _validate(rules, [fact if row["id"] == CHILDLESS else local if row["id"] == SOURCE else row
                             for row in _fact_types()])


def test_a_boolean_node_and_child_validate() -> None:
    assert _boolean_scope() == []


def test_a_boolean_is_not_the_integer_it_equals() -> None:
    assert _codes(_boolean_scope(child=0)) == [
        (RULE_CHILDLESS, "LAYERED_STANDING_DEFAULT_REFUSED"), (RULE_CHILDLESS, "LAYERED_VALUE_OUTSIDE_DOMAIN"),
    ]
    assert _codes(_boolean_scope(default=False)) == [(RULE_CHILDLESS, "LAYERED_STANDING_DEFAULT_VALUE")]


# -- package validation: negatives, one code each --------------------------------


def _expect(issues: list[tuple[str, str, str]], member: str, code: str, needle: str) -> None:
    assert _codes(issues) == [(member, code)], issues
    assert needle in issues[0][2], issues


def test_node_fact_type_must_be_admitted() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["node"]["fact_type"]["version"] = "v2"

    _expect(_mutated(RULE_CHILDLESS, change), RULE_CHILDLESS, "LAYERED_FACT_TYPE_NOT_ADMITTED", CHILDLESS)


def test_node_must_be_categorical() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"].pop("standing_default")
        rule["layered"]["node"] = _node(AMOUNT, ["yes"], ["no"])

    _expect(_mutated(RULE_CHILDLESS, change), RULE_CHILDLESS, "LAYERED_NODE_NOT_CATEGORICAL", AMOUNT)


def test_child_value_must_be_in_its_domain() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["children"][0]["qualifies"] = ["maybe"]

    _expect(_mutated(RULE_ALL, change), RULE_ALL, "LAYERED_VALUE_OUTSIDE_DOMAIN", "'maybe'")


def test_symbol_child_of_a_layered_producer_takes_its_domain() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["children"][1]["fails"] = ["maybe"]

    _expect(_mutated(RULE_ALL, change), RULE_ALL, "LAYERED_VALUE_OUTSIDE_DOMAIN", SAME_EFFECTIVE)


def test_a_numeric_child_value_is_checked_against_its_schema() -> None:
    def numeric(qualifies: list[Any]) -> Callable[[dict[str, Any]], None]:
        def change(rule: dict[str, Any]) -> None:
            rule["layered"]["children"].append(_child(AMOUNT, qualifies, []))
        return change

    assert _mutated(RULE_ANY, numeric([0])) == []
    _expect(_mutated(RULE_ANY, numeric(["none"])), RULE_ANY, "LAYERED_VALUE_OUTSIDE_DOMAIN", AMOUNT)

    def number_for_a_category(rule: dict[str, Any]) -> None:
        rule["layered"]["children"][0]["qualifies"] = ["yes", 1]

    _expect(_mutated(RULE_ALL, number_for_a_category), RULE_ALL, "LAYERED_VALUE_OUTSIDE_DOMAIN", "'1'")


@pytest.mark.parametrize(("qualifies", "fits"), [([1], True), ([0], True), ([2], False), (["yes"], False)])
def test_a_helper_publishing_literals_declares_its_child_domain(qualifies: list[Any], fits: bool) -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["children"][0]["qualifies"] = qualifies

    issues = _mutated(RULE_ANY, change)
    if fits:
        assert issues == []
    else:
        _expect(issues, RULE_ANY, "LAYERED_VALUE_OUTSIDE_DOMAIN", PROOF)


def test_a_helper_republishing_a_fact_takes_its_domain() -> None:
    helper = _rule("demo.rule.republish-source", "demo.layered.republished-source", value={"op": "ref", "name": SOURCE})

    def with_child(qualifies: list[Any], value: Any = helper["value"]) -> list[tuple[str, str, str]]:
        rules = _rules()
        rules[helper["id"]] = {**helper, "value": value}
        rules[RULE_ANY]["layered"]["children"].append(_child(helper["publishes"], qualifies, [], symbol=True))
        return _validate(rules)

    assert with_child(["yes"]) == []
    _expect(with_child([1]), RULE_ANY, "LAYERED_VALUE_OUTSIDE_DOMAIN", helper["publishes"])
    # A computed output declares no domain, so nothing can be checked.
    assert with_child([3], {"op": "add", "args": [1, 2]}) == []


def _with_child_schema(schema: dict[str, Any], qualifies: list[Any]) -> list[tuple[str, str, str]]:
    fact_types = [_fact_type(CHILD_A, schema) if fact["id"] == CHILD_A else fact for fact in _fact_types()]
    rules = _rules()
    rules[RULE_ALL]["layered"]["children"][0].update(qualifies=qualifies, fails=[])
    return _validate(rules, fact_types)


def test_a_child_value_must_satisfy_the_whole_schema() -> None:
    narrowed = {"type": "string", "enum": ["yes", "no"], "not": {"const": "yes"}}
    assert _with_child_schema(narrowed, ["no"]) == []
    _expect(_with_child_schema(narrowed, ["yes"]), RULE_ALL, "LAYERED_VALUE_OUTSIDE_DOMAIN", "'yes'")


def test_a_numeric_branch_is_found_under_all_of() -> None:
    mixed = {"allOf": [{"oneOf": [{"type": "number"}, {"enum": ["none"]}]}]}
    _expect(_with_child_schema(mixed, ["none"]), RULE_ALL, "LAYERED_STANDING_DEFAULT_REFUSED", "numeric")


@pytest.mark.parametrize("schema", [
    {"type": "bogus"}, {"enum": None}, {"allOf": None}, {"oneOf": 3}, {"type": {}}, {"properties": []}])
def test_an_invalid_value_schema_is_an_issue_not_a_crash(schema: dict[str, Any]) -> None:
    issues = _with_child_schema(schema, ["yes"])
    assert (RULE_ALL, "LAYERED_VALUE_SCHEMA_INVALID") in _codes(issues), issues
    assert (RULE_ALL, "LAYERED_STANDING_DEFAULT_REFUSED") in _codes(issues), issues


@pytest.mark.parametrize("rule_id", [RULE_ALL, RULE_ANY])
def test_an_invalid_schema_behind_a_helper_is_an_issue_without_a_default(rule_id: str) -> None:
    helper = _rule("demo.rule.republish-source", "demo.layered.republished-source",
                   value={"op": "ref", "name": AMOUNT_OR_UNKNOWN})
    rules = _rules()
    rules[helper["id"]] = helper
    layered = rules[rule_id]["layered"]
    layered.pop("standing_default")
    layered["children"].append(_child(helper["publishes"], ["none"], [], symbol=True))
    assert _validate(rules) == []
    broken = [_fact_type(AMOUNT_OR_UNKNOWN, {"allOf": None}) if fact["id"] == AMOUNT_OR_UNKNOWN else fact
              for fact in _fact_types()]
    _expect(_validate(rules, broken), rule_id, "LAYERED_VALUE_SCHEMA_INVALID", AMOUNT_OR_UNKNOWN)


def test_a_value_cannot_both_qualify_and_fail() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["children"][0]["fails"] = ["no", "yes"]

    _expect(_mutated(RULE_ALL, change), RULE_ALL, "LAYERED_VALUE_BOTH_SIDES", "'yes'")


def test_a_child_cannot_repeat_the_node() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["children"].append(_child(NODE, ["yes"], ["no"]))

    _expect(_mutated(RULE_ALL, change), RULE_ALL, "LAYERED_CHILD_DUPLICATE", NODE)


def test_symbol_child_must_be_published() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["children"][0]["symbol"] = "demo.layered.nobody"

    _expect(_mutated(RULE_ANY, change), RULE_ANY, "LAYERED_CHILD_SYMBOL_UNPRODUCED", "demo.layered.nobody")


@pytest.mark.parametrize("children", [0, 2])
def test_same_has_exactly_one_child(children: int) -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"].pop("standing_default")
        rule["layered"]["children"] = [_child(LOCAL, ["yes"], ["no"]), _child(CHILD_A, ["yes"], ["no"])][:children]

    _expect(_mutated(RULE_SAME, change), RULE_SAME, "LAYERED_SAME_ARITY", f"has {children} children")


def test_same_child_values_keep_the_node_sides() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["children"][0].update(qualifies=["yes", "no"], fails=[])

    _expect(_mutated(RULE_SAME, change), RULE_SAME, "LAYERED_SAME_VALUE_SIDE", LOCAL)


def test_all_needs_one_qualifying_and_one_failing_node_value() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["node"]["fails"] = []

    _expect(_mutated(RULE_ALL, change), RULE_ALL, "LAYERED_NODE_VALUE_ARITY", "one failing value")


def test_any_proves_needs_one_qualifying_node_value() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["node"].update(qualifies=["yes", "no"], fails=[])

    _expect(_mutated(RULE_ANY, change), RULE_ANY, "LAYERED_NODE_VALUE_ARITY", "one qualifying value")


def test_requires_cannot_name_what_the_layered_block_reads() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["requires"] = [CHILD_A]

    _expect(_mutated(RULE_ALL, change), RULE_ALL, "LAYERED_REQUIRES_LAYER", CHILD_A)


def test_posture_must_be_admitted() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["standing_default"]["posture"]["version"] = "v9"

    _expect(_mutated(RULE_CHILDLESS, change), RULE_CHILDLESS, "LAYERED_FACT_TYPE_NOT_ADMITTED", POSTURE)


def test_posture_must_declare_the_posture_shape() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["standing_default"]["posture"] = _pin(SOURCE)

    _expect(_mutated(RULE_CHILDLESS, change), RULE_CHILDLESS, "LAYERED_POSTURE_NOT_POSTURE", SOURCE)


def _overrides(schema: dict[str, Any]) -> dict[str, Any]:
    overrides: dict[str, Any] = schema["properties"]["overrides"]
    return overrides


@pytest.mark.parametrize(("label", "change"), [
    ("overrides that are a string", lambda s: _overrides(s).update(type="string")),
    ("no required keys", lambda s: s.pop("required")),
    ("an open object", lambda s: s.pop("additionalProperties")),
    ("an override without a required value", lambda s: _overrides(s)["items"].update(required=["scope"])),
    ("an open override", lambda s: _overrides(s)["items"].pop("additionalProperties")),
    ("another override value", lambda s: _overrides(s)["items"]["properties"].update(value={"enum": ["on", "maybe"]})),
    ("a third default", lambda s: s["properties"].update(default={"enum": ["on", "off", "maybe"]})),
    ("one override at most", lambda s: _overrides(s).update(maxItems=1)),
    ("a further constraint", lambda s: s.update({"not": {"required": ["default"]}})),
    ("a repeated scope", lambda s: _overrides(s)["items"]["properties"].update(scope={"enum": ["a", "a"]})),
    ("another default", lambda s: s["properties"].update(default={"enum": ["on", "off", "other"]})),
    ("an invalid schema", lambda s: s.update(type="bogus")),
    ("a null uniqueItems", lambda s: _overrides(s).update(uniqueItems=None)),
    ("a null title", lambda s: _overrides(s).update(title=None)),
    ("a null description", lambda s: s.update(description=None)),
])
def test_posture_shape_is_exact(label: str, change: Callable[[dict[str, Any]], None]) -> None:
    schema = _posture_schema(["demo-topic", "demo-other"])
    assert passes_layered.posture_scopes({"value_schema": schema}) == ("demo-topic", "demo-other")
    change(schema)
    assert passes_layered.posture_scopes({"value_schema": schema}) is None


def test_posture_overrides_may_be_declared_unique() -> None:
    schema = _posture_schema(["demo-topic"])
    _overrides(schema)["uniqueItems"] = True
    assert passes_layered.posture_scopes({"value_schema": schema}) == ("demo-topic",)


def test_scope_must_be_in_the_posture_enum() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["standing_default"]["scope"] = "demo-elsewhere"

    _expect(_mutated(RULE_CHILDLESS, change), RULE_CHILDLESS, "LAYERED_POSTURE_SCOPE_UNKNOWN", "demo-elsewhere")


@pytest.mark.parametrize(("rule_id", "value"), [
    (RULE_ALL, "no"), (RULE_ANY, "no"), (RULE_CHILDLESS, "no"), (RULE_SAME, "cannot-tell"),
])
def test_standing_default_value_follows_the_combiner(rule_id: str, value: str) -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["standing_default"]["value"] = value

    _expect(_mutated(rule_id, change), rule_id, "LAYERED_STANDING_DEFAULT_VALUE", repr(value))


def test_same_default_may_take_the_child_failing_value() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["standing_default"]["value"] = "no"

    assert _mutated(RULE_SAME, change) == []


@pytest.mark.parametrize(("node", "reason"), [
    (ROSTER_ANSWER, "roster entity"), (ELECTION, "elective"),
])
def test_tier_guard_refuses_a_default_on_the_node(node: str, reason: str) -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["node"] = _node(node, ["yes"], ["no"])

    _expect(_mutated(RULE_CHILDLESS, change), RULE_CHILDLESS, "LAYERED_STANDING_DEFAULT_REFUSED", reason)


def test_tier_guard_refuses_assuming_a_numeric_child() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["children"].append(_child(AMOUNT_OR_UNKNOWN, ["none"], []))

    _expect(_mutated(RULE_ALL, change), RULE_ALL, "LAYERED_STANDING_DEFAULT_REFUSED", "numeric")


def test_tier_guard_refuses_assuming_a_numeric_symbol_under_all() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["children"].append(_child(PROOF, [1], [0], symbol=True))

    _expect(_mutated(RULE_ALL, change), RULE_ALL, "LAYERED_STANDING_DEFAULT_REFUSED", "the number 1")


def _republishers() -> dict[str, dict[str, Any]]:
    """Helper rules that publish the roster answer unchanged, one per shape."""
    ref = {"op": "ref", "name": ROSTER_ANSWER}
    return {
        "a ref": _rule("demo.rule.republish", "demo.layered.republished", value=ref),
        "a choose branch": _rule("demo.rule.republish", "demo.layered.republished", value={
            "op": "choose", "when": True, "then": ref, "else": "no"}),
        "a layered node": _rule("demo.rule.republish", "demo.layered.republished", layered={
            "node": _node(ROSTER_ANSWER, ["yes"], ["no"]), "children": [], "combine": "all", "left_with_person": []}),
        "a layered child": _rule("demo.rule.republish", "demo.layered.republished", layered={
            "node": _node(CHILDLESS, ["yes"], ["no"]), "children": [_child(ROSTER_ANSWER, ["yes"], ["no"])],
            "combine": "all", "left_with_person": []}),
    }


@pytest.mark.parametrize("shape", sorted(_republishers()))
@pytest.mark.parametrize("parent", [RULE_ALL, RULE_SAME])
def test_tier_guard_follows_a_helper_that_republishes_the_fact(parent: str, shape: str) -> None:
    rules = _rules()
    del rules[RULE_CHILDLESS]
    helper = _republishers()[shape]
    rules[helper["id"]] = helper
    child = _child(helper["publishes"], ["yes"], ["no"], symbol=True)
    children = rules[parent]["layered"]["children"]
    if parent == RULE_SAME:
        children[0] = child
        # RULE_ALL reads RULE_SAME's node, so it would assume the same answer.
        del rules[RULE_ALL]
    else:
        children.append(child)
    _expect(_validate(rules), parent, "LAYERED_STANDING_DEFAULT_REFUSED", ROSTER_ANSWER)

    rules[parent]["layered"].pop("standing_default")
    assert _validate(rules) == []


def test_tier_guard_ignores_a_fact_a_helper_only_tests() -> None:
    rules = _rules()
    helper = _rule("demo.rule.tests-roster", "demo.layered.tests-roster", value={
        "op": "choose",
        "when": {"op": "categorical_compare", "cmp": "eq", "left": {"op": "ref", "name": ROSTER_ANSWER},
                 "right": {"op": "category_literal", "fact_type": _pin(ROSTER_ANSWER), "value": "yes"}},
        "then": "yes", "else": "no"})
    rules[helper["id"]] = helper
    rules[RULE_ALL]["layered"]["children"].append(_child(helper["publishes"], ["yes"], ["no"], symbol=True))
    assert _validate(rules) == []


@pytest.mark.parametrize("elective_first", [True, False])
@pytest.mark.parametrize("pinned", ["v1", "v2"])
def test_tier_guard_reads_the_exact_version_pinned(pinned: str, elective_first: bool) -> None:
    versions = [_fact_type(CHILD_A, dict(ANSWER), nature="elective"),
                {**_fact_type(CHILD_A, dict(ANSWER)), "version": "v2"}]
    others = [fact for fact in _fact_types() if fact["id"] != CHILD_A]
    rules = _rules()
    rules[RULE_ALL]["layered"]["children"][0]["fact_type"]["version"] = pinned
    issues = _validate(
        rules, [*others, *(versions if elective_first else versions[::-1])], unbound=(CHILD_A,),
        bindings=({"symbol": CHILD_A, "fact_type": _pin(CHILD_A, pinned), "mode": "required"},))
    if pinned == "v1":
        _expect(issues, RULE_ALL, "LAYERED_STANDING_DEFAULT_REFUSED", "elective")
    else:
        assert issues == []


def test_tier_guard_resolves_a_binding_alias_for_symbols_only() -> None:
    helper = _rule("demo.rule.republish", "demo.layered.republished", value={"op": "ref", "name": "demo_alias"})
    alias = {"symbol": "demo_alias", "fact_type": _pin(ROSTER_ANSWER), "mode": "required"}
    rules = _rules()
    rules[helper["id"]] = helper
    rules[RULE_ALL]["layered"]["children"].append(_child(helper["publishes"], ["yes"], ["no"], symbol=True))
    _expect(_validate(rules, bindings=(alias,)), RULE_ALL, "LAYERED_STANDING_DEFAULT_REFUSED", ROSTER_ANSWER)

    # A fact-type child is its pin, whatever a binding calls by that name.
    misleading = {"symbol": ELECTION, "fact_type": _pin(SOURCE), "mode": "required"}
    rules = _rules()
    rules[RULE_ALL]["layered"]["children"].append(_child(ELECTION, ["yes"], ["no"]))
    _expect(_validate(rules, unbound=(ELECTION,), bindings=(misleading,)),
            RULE_ALL, "LAYERED_STANDING_DEFAULT_REFUSED", "elective")


def test_layered_fact_pins_are_dependencies_without_a_binding() -> None:
    own_child = _fact_type("demo.layered.own-child", dict(ANSWER))
    own_bundle = {"schema": "bundle.v1", "id": "demo.layered.child-bundle", "version": "v1", "label": "Demo child",
                  "fact_types": [own_child]}
    rules = _rules()
    rules[RULE_ALL]["layered"]["children"].append(_child("demo.layered.own-child", ["yes"], ["no"]))
    assert _validate(rules, extra=(("fact-type-bundle", own_bundle),)) == []

    facts = {"schema": "bundle.v1", "id": "demo.layered.bundle", "version": "v1", "fact_types": _fact_types()}
    stale = {**own_bundle, "id": "demo.layered.stale-bundle",
             "fact_types": [{**own_child, "version": "v2"}]}
    corpus = {(c["id"], c["version"]): c for c in (own_bundle, facts, stale, *rules.values())}
    edges = build_pinned_dependency_edges(corpus)
    assert {(own_bundle["id"], "v1"), (facts["id"], "v1"), (RULE_SAME, "v1")} <= edges[(RULE_ALL, "v1")]
    assert (stale["id"], "v1") not in edges[(RULE_ALL, "v1")]


def test_any_proves_assumes_no_child() -> None:
    def change(rule: dict[str, Any]) -> None:
        rule["layered"]["children"].append(_child(AMOUNT_OR_UNKNOWN, ["none"], []))

    assert _mutated(RULE_ANY, change) == []


def test_one_producer_per_node() -> None:
    rules = _rules()
    twin = copy.deepcopy(rules[RULE_CHILDLESS])
    twin.update(id="demo.rule.layered-childless-twin", publishes="demo.layered.childless-twin")
    rules[twin["id"]] = twin
    _expect(_validate(rules), twin["id"], "LAYERED_NODE_PRODUCER_DUPLICATE", CHILDLESS)


def test_source_completeness_never_scopes_a_roster_family() -> None:
    family = {
        "schema": "source-family.v1", "id": ROSTER_FAMILY, "version": "v1", "scope": dict(SCOPE),
        "title": "Demo child roster", "closure_claim": "Every demo child is recorded.",
        "member_predicate": {"fact_type": ROSTER_ANSWER},
        "authorizes_subtotal": "demo.layered.child-count",
    }
    rules = _rules()
    counted = _rule("demo.rule.layered-child-count", "demo.layered.child-count",
                    value={"op": "collect", "name": ROSTER_ANSWER, "source_set": ROSTER_FAMILY})
    rules[counted["id"]] = counted

    def with_posture(scopes: list[str]) -> list[tuple[str, str, str]]:
        fact_types = _fact_types()
        fact_types.append(_fact_type("demo.posture.source-completeness", _posture_schema(scopes)))
        return _validate(rules, fact_types, extra=(("source-family", family),))

    assert with_posture(["demo.family.statements"]) == []
    _expect(with_posture(["demo.family.statements", ROSTER_FAMILY]), "demo.posture.source-completeness",
            "POSTURE_SCOPE_ROSTER_FAMILY", ROSTER_FAMILY)


# -- the tier guard against the core fact types ----------------------------------


def _core_fact_types() -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for path in sorted(CONTENT.glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(document, dict) and document.get("schema") == "bundle.v1":
            for fact_type in document.get("fact_types", []):
                found[fact_type["id"]] = fact_type
    return found


CORE_FACT_TYPES = _core_fact_types()


@pytest.mark.parametrize(("fact_id", "reason"), [
    ("tax.us.2025.filing-status", "filing status"),
    ("tax.us.2025.taxpayer-over-65", "identity attribute"),
    ("tax.us.2025.spouse-blind", "identity attribute"),
    ("tax.us.2025.eic.taxpayer-valid-ssn", "identity attribute"),
    ("tax.us.2025.ctc.child.lived-with-you", "roster entity"),
    ("tax.us.2025.odc.dependent.relationship", "roster entity"),
    ("tax.us.2025.f1099k.box4-federal-withholding", "numeric"),
    ("tax.us.2025.direct-ftc.election", "elective"),
])
def test_core_tier_one_facts_are_refused(fact_id: str, reason: str) -> None:
    refusal = passes_layered.standing_default_refusal(CORE_FACT_TYPES[fact_id])
    assert refusal is not None and reason in refusal


def test_an_ordinary_scope_answer_is_not_refused() -> None:
    assert passes_layered.standing_default_refusal(CORE_FACT_TYPES["tax.us.2025.sli-scope.no-form-2555"]) is None


def test_guard_ids_name_core_fact_types() -> None:
    named = {passes_layered.FILING_STATUS_FACT_TYPE, *passes_layered.IDENTITY_ATTRIBUTE_FACT_TYPES}
    assert sorted(named - set(CORE_FACT_TYPES)) == []


def test_roster_entity_kinds_are_the_four_roster_families() -> None:
    rosters = {}
    for path in sorted(CONTENT.glob("family.*roster*.json")):
        family = json.loads(path.read_text(encoding="utf-8"))
        member = CORE_FACT_TYPES[family["member_predicate"]["fact_type"]]
        rosters[family["id"]] = {key.get("entity_kind") for key in member["identity_keys"]} - {None}
    assert sorted(rosters) == [
        "tax.us.2025.ctc.child-roster", "tax.us.2025.eic.child-roster",
        "tax.us.2025.odc.child-roster", "tax.us.2025.odc.relative-roster",
    ]
    assert set().union(*rosters.values()) == passes_layered.ROSTER_ENTITY_KINDS


def test_student_loan_pilot_uses_the_declared_combiners() -> None:
    statement = json.loads((CONTENT / "rule.sli-loan-qualifies.json").read_text(encoding="utf-8"))
    assert statement["layered"]["combine"] == "all"
    combiners = {
        path.name.removeprefix("rule.sli-scope.").removesuffix("-effective.v1.json"):
            json.loads(path.read_text(encoding="utf-8"))["layered"]["combine"]
        for path in CONTENT.glob("rule.sli-scope.*-effective.v1.json")
    }
    assert combiners == {
        "legally-obligated-for-interest": "all",
        "no-form-2555": "any_proves", "no-form-4563": "any_proves",
        "no-puerto-rico-or-samoa-income": "any_proves", "not-claimed-as-dependent": "any_proves",
    }


# -- schema instances --------------------------------------------------------------


def _accepts(schema_id: str, instance: dict[str, Any]) -> None:
    SCHEMAS.validate(schema_id, instance)


def _rejects(schema_id: str, instance: dict[str, Any], path: str) -> None:
    """``instance`` fails, and every error is at or under ``path``."""
    with pytest.raises(SchemaValidationError) as caught:
        SCHEMAS.validate(schema_id, instance)
    assert caught.value.errors and all(error.startswith(path) for error in caught.value.errors), caught.value.errors


def _changed(instance: dict[str, Any], change: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    copied = copy.deepcopy(instance)
    change(copied)
    return copied


def test_layered_rules_validate_against_the_rule_schema() -> None:
    for rule in _rules().values():
        _accepts("rule-artifact.v1", rule)


@pytest.mark.parametrize(("label", "change", "path"), [
    ("with a value", lambda r: r.update(value=1), "<root>"),
    ("with an aggregation", lambda r: r.update(aggregation={
        "mode": "sum", "source_fact_type": _pin(AMOUNT), "source_symbol_prefix": "demo.layered.",
        "source_rule": _pin(RULE_PROOF), "absence": "inapplicable", "blocked": "propagate", "pins": []}), "<root>"),
    ("an unknown combiner", lambda r: r["layered"].update(combine="most"), "layered/combine"),
    ("a child naming both", lambda r: r["layered"]["children"][0].update(symbol=SAME_EFFECTIVE), "layered/children/0"),
    ("a child with no qualifying value", lambda r: r["layered"]["children"][0].update(qualifies=[]),
     "layered/children/0"),
    ("a node without a description", lambda r: r["layered"]["node"].pop("description"), "layered/node"),
    ("a blank description", lambda r: r["layered"]["node"].update(description=" "), "layered/node/description"),
    ("a default without a scope", lambda r: r["layered"]["standing_default"].pop("scope"),
     "layered/standing_default"),
    ("a numeric node value", lambda r: r["layered"]["node"].update(qualifies=[1]), "layered/node/qualifies/0"),
    ("no left_with_person", lambda r: r["layered"].pop("left_with_person"), "layered"),
])
def test_rule_schema_rejects(label: str, change: Callable[[dict[str, Any]], None], path: str) -> None:
    _rejects("rule-artifact.v1", _changed(_rules()[RULE_ALL], change), path)


POSTURE_PIN = {"role": "input", "id": "demo-finding-posture", "version": "v1", "origin": "assertion"}


def _finding(resolution: dict[str, Any]) -> dict[str, Any]:
    posture_pins = [POSTURE_PIN] if "posture" in resolution else []
    return {
        "schema": "derived-finding.v1", "id": "demo-finding-node", "symbol": "demo.layered.node-effective",
        "value": "yes", "version": "v1",
        "pins": [{"role": "computation", "id": RULE_ALL, "version": "v1"}, *posture_pins],
        "resolution": resolution,
    }


GRANULAR = {
    "node": NODE,
    "level": "granular",
    "items": [
        {"source": CHILD_A, "provenance": "said", "finding_id": "demo-finding-child-a"},
        {"source": SAME_EFFECTIVE, "provenance": "assumed"},
    ],
    "posture": {"posture": POSTURE, "scope": "demo-topic", "finding_id": "demo-finding-posture"},
}
SHORTCUT = {"node": NODE, "level": "shortcut", "items": [
    {"source": CHILD_A, "provenance": "missing"},
    {"source": NODE, "provenance": "said", "finding_id": "demo-finding-shortcut"},
]}
STANDING = {"node": CHILDLESS, "level": "standing_default", "items": [],
            "posture": {"posture": POSTURE, "scope": "demo-topic", "finding_id": "demo-finding-posture"}}


def test_published_resolutions_validate() -> None:
    for resolution in (GRANULAR, SHORTCUT, STANDING):
        _accepts("derived-finding.v1", _finding(resolution))
    unresolved = {"node": ANY_NODE, "level": "shortcut", "items": [
        {"source": ANY_NODE, "provenance": "said", "finding_id": "demo-finding-any"},
        {"source": PROOF, "provenance": "unresolved", "finding_id": "demo-finding-proof"},
    ]}
    _accepts("derived-finding.v1", _finding(unresolved))


@pytest.mark.parametrize("provenance", ["said", "derived", "unresolved"])
def test_any_proves_records_the_posture_with_no_child_assumed(provenance: str) -> None:
    """Decision 5: an explicit child that proves nothing, even one left
    unresolved, leaves the node on its default at level granular."""
    _accepts("derived-finding.v1", _finding({
        "node": ANY_NODE, "level": "granular", "posture": GRANULAR["posture"],
        "items": [{"source": ANY_NODE, "provenance": "missing"},
                  {"source": PROOF, "provenance": provenance, "finding_id": "demo-finding-proof"}]}))


def test_a_posture_on_a_result_is_pinned() -> None:
    unpinned = _finding(STANDING)
    unpinned["pins"].remove(POSTURE_PIN)
    _rejects("derived-finding.v1", unpinned, "pins")


def test_a_declared_default_resolves_as_a_standing_default() -> None:
    parameter = {"role": "parameter", "id": "demo.parameter.zero", "version": "v1"}
    default = {**_finding(STANDING), "symbol": CHILDLESS, "pins": [parameter, POSTURE_PIN],
               "resolved_input": {"fact_id": CHILDLESS, "origin": "declared_default"}}
    _accepts("derived-finding.v1", default)
    _accepts("derived-finding.v1", {key: value for key, value in default.items() if key != "resolution"})
    _rejects("derived-finding.v1", {**default, "resolution": SHORTCUT}, "resolution")


@pytest.mark.parametrize(("label", "base", "change"), [
    ("no level", SHORTCUT, lambda r: r.pop("level")),
    ("a conflict on a published result", SHORTCUT,
     lambda r: r.update(conflict={"shortcut": {"source": NODE, "finding_id": "demo-f"},
                                  "children": [{"source": CHILD_A, "finding_id": "demo-g"}]})),
    ("an assumption without the posture", GRANULAR, lambda r: r.pop("posture")),
    ("a standing default without the posture", STANDING, lambda r: r.pop("posture")),
    ("a posture beside a shortcut", SHORTCUT,
     lambda r: r.update(posture={"posture": POSTURE, "scope": "demo-topic", "finding_id": "demo-finding-posture"})),
    ("an assumption beside a shortcut", SHORTCUT, lambda r: r["items"][0].update(provenance="assumed")),
    ("a granular result with nothing explicit", GRANULAR, lambda r: r["items"].pop(0)),
    ("a standing default beside an explicit child", STANDING, lambda r: r["items"].append(
        {"source": CHILD_A, "provenance": "said", "finding_id": "demo-f"})),
    ("an unknown level", SHORTCUT, lambda r: r.update(level="guessed")),
    ("a said item without its finding", SHORTCUT, lambda r: r["items"][1].pop("finding_id")),
    ("a missing item with a finding", SHORTCUT, lambda r: r["items"][0].update(finding_id="demo-f")),
    ("an unknown provenance", SHORTCUT, lambda r: r["items"][0].update(provenance="inferred")),
])
def test_published_resolution_rejects(label: str, base: dict[str, Any], change: Callable[[dict[str, Any]], None]) -> None:
    _rejects("derived-finding.v1", _finding(_changed(base, change)), "resolution")


def test_findings_and_dispositions_share_one_resolution_shape() -> None:
    finding, record = (
        {name: body for name, body in json.loads(
            (REPO / "packages" / "schemas" / "derivation" / f"{schema}.schema.json").read_text(encoding="utf-8")
        )["$defs"].items() if name.startswith("resolution")}
        for schema in ("derived-finding.v1", "derivation-record.v1")
    )
    assert sorted(finding) == [
        "resolution", "resolution_conflict", "resolution_item", "resolution_posture", "resolution_side"]
    assert finding == record


CONFLICT = {
    "node": NODE,
    "items": [
        {"source": CHILD_A, "provenance": "said", "finding_id": "demo-finding-child-a"},
        {"source": NODE, "provenance": "said", "finding_id": "demo-finding-shortcut"},
    ],
    "conflict": {
        "shortcut": {"source": NODE, "finding_id": "demo-finding-shortcut"},
        "children": [{"source": CHILD_A, "finding_id": "demo-finding-child-a"}],
    },
}


def _record(disposition: dict[str, Any]) -> dict[str, Any]:
    pin = {"role": "governance", "id": "demo.governance", "version": "v1"}
    return {
        "schema": "derivation-record.v1", "record_id": "demo-record", "run_id": "demo-run",
        "phase": "completed", "workspace_revision": 3, "stop_reason": "saturated",
        "governance_pins": [pin], "adoption_pin": {"role": "adoption", "id": "demo.adoption", "version": "v1"},
        "dispositions": [disposition],
    }


def _blocked(code: str, resolution: dict[str, Any]) -> dict[str, Any]:
    return {"artifact_id": RULE_ALL, "disposition": "blocked", "pins": [], "code": code,
            "missing": [], "symbol": "demo.layered.node-effective", "resolution": resolution}


def test_blocked_resolutions_validate() -> None:
    _accepts("derivation-record.v1", _record(_blocked("LAYER_CONFLICT", CONFLICT)))
    absent = {"node": NODE, "items": [{"source": CHILD_A, "provenance": "missing"},
                                      {"source": NODE, "provenance": "missing"}]}
    _accepts("derivation-record.v1", _record(_blocked("DEPENDENCY_ABSENT", absent)))
    unresolved = {"node": NODE, "items": [
        {"source": CHILD_A, "provenance": "unresolved", "finding_id": "demo-finding-child-a"}]}
    _accepts("derivation-record.v1", _record(_blocked("DEPENDENCY_INVALID", unresolved)))


def _published_with_resolution(record: dict[str, Any]) -> None:
    record["dispositions"][0] = {
        "artifact_id": RULE_ALL, "disposition": "published", "pins": [], "finding_id": "demo-f",
        "act_id": "demo-act", "symbol": "demo.layered.node-effective",
        "resolution": {key: value for key, value in SHORTCUT.items() if key != "level"},
    }


@pytest.mark.parametrize(("label", "change"), [
    ("LAYER_CONFLICT without a resolution", lambda d: d["dispositions"][0].pop("resolution")),
    ("LAYER_CONFLICT without its conflict", lambda d: d["dispositions"][0]["resolution"].pop("conflict")),
    ("a conflict under another code", lambda d: d["dispositions"][0].update(code="DEPENDENCY_INVALID")),
    ("a level on a blocked result", lambda d: d["dispositions"][0]["resolution"].update(level="shortcut")),
    ("an assumption on a blocked result", lambda d: d["dispositions"][0]["resolution"]["items"].insert(
        0, {"source": "demo.assumed", "provenance": "assumed"})),
    ("a posture on a blocked result", lambda d: d["dispositions"][0]["resolution"].update(
        posture=GRANULAR["posture"])),
    ("a conflict naming no child", lambda d: d["dispositions"][0]["resolution"]["conflict"].update(children=[])),
    ("a resolution on a published disposition", _published_with_resolution),
])
def test_blocked_resolution_rejects(label: str, change: Callable[[dict[str, Any]], None]) -> None:
    _rejects("derivation-record.v1", _changed(_record(_blocked("LAYER_CONFLICT", CONFLICT)), change),
             "dispositions/0")


def _walk(code: str) -> dict[str, Any]:
    return {
        "schema": "npe-walk.v1", "id": "demo-walk", "run_id": "demo-run", "workspace_revision": 3,
        "root": "demo-node",
        "nodes": {"demo-node": {"node_id": "demo-node", "node_kind": "blocked", "symbol": "demo.layered.node-effective",
                                "rule_references": [_pin(RULE_ALL)], "code": code, "unmet_references": [NODE]}},
        "explanation_graph": {"schema": "explanation-graph.v1", "run_id": "demo-run", "roots": [], "nodes": {}},
    }


def test_npe_walk_names_a_layer_conflict() -> None:
    _accepts("npe-walk.v1", _walk("LAYER_CONFLICT"))
    _rejects("npe-walk.v1", _walk("LAYER_CONFLICTED"), "nodes/demo-node/code")


def _model(tree: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema": "presentation-model.v1", "runId": "demo-run", "pinLabels": {}, "sections": [],
        "citationGroups": [], "attachments": [], "unsupportedSourceFindings": [],
        "explanationGraph": {"schema": "explanation-graph.v1", "run_id": "demo-run", "roots": [], "nodes": {}},
        "sectionRoots": {}, "dispositionNodes": {}, "questionGroups": [], "assumptionTree": tree,
    }


def _tree_node(**fields: Any) -> dict[str, Any]:
    empty: dict[str, Any] = {"said": [], "derived": [], "assumed": [], "unresolved": [], "missing": [],
                             "leftWithPerson": [], "children": []}
    return {"nodeId": "demo-node", "rule": _pin(RULE_ALL), "symbol": "demo.layered.node-effective",
            "node": NODE, **empty, **fields}


TREE = {
    "roots": ["demo-node", "demo-conflict"],
    "nodes": {
        "demo-node": _tree_node(
            status="published", level="granular", findingId="demo-f", value="yes",
            description="Demo node.",
            said=[{"source": CHILD_A, "findingId": "demo-g", "value": "yes", "description": "Demo child."}],
            assumed=[{"source": SAME_EFFECTIVE, "value": "yes",
                      "posture": {"posture": POSTURE, "scope": "demo-topic", "findingId": "demo-p"}}],
            leftWithPerson=["Whether the demo case applies is yours to answer."],
            postureClosedFamilies=[{"family": "demo.family.statements",
                                    "posture": {"posture": POSTURE, "scope": "demo-topic", "findingId": "demo-p"}}],
            children=["demo-conflict"],
        ),
        "demo-conflict": _tree_node(
            nodeId="demo-conflict", status="blocked", code="LAYER_CONFLICT",
            conflict={"shortcut": {"source": NODE, "findingId": "demo-s"},
                      "children": [{"source": CHILD_A, "findingId": "demo-g"}]},
            basis={"said": ["You said so."], "derived": [], "assumed": [], "leftWithPerson": []},
        ),
    },
}


def test_assumption_tree_validates() -> None:
    _accepts("presentation-model.v1", _model(TREE))


def test_a_rule_with_only_basis_groups_has_a_node_without_a_level() -> None:
    groups = {"said": ["You said so."], "derived": [], "assumed": [], "leftWithPerson": []}
    node = _tree_node(status="published", findingId="demo-f", value="1", basis=groups)
    node.pop("node")
    _accepts("presentation-model.v1", _model({"roots": ["demo-node"], "nodes": {"demo-node": node}}))
    _rejects("presentation-model.v1", _model({"roots": ["demo-node"], "nodes": {
        "demo-node": {**node, "level": "granular"}}}), "assumptionTree/nodes/demo-node")


def test_a_declared_default_node_names_its_parameter() -> None:
    node = _tree_node(status="published", level="standing_default", findingId="demo-f", value="0",
                      defaultParameter=_pin("demo.parameter.zero"),
                      assumed=[{"source": NODE, "value": "0",
                                "posture": {"posture": POSTURE, "scope": "demo-topic", "findingId": "demo-p"}}])
    rule = node.pop("rule")

    def model(**changes: Any) -> dict[str, Any]:
        fields = {key: value for key, value in {**node, **changes}.items() if value is not None}
        return _model({"roots": ["demo-node"], "nodes": {"demo-node": fields}})

    _accepts("presentation-model.v1", model())
    for changes in ({"rule": rule}, {"defaultParameter": None}, {"level": "granular"}):
        _rejects("presentation-model.v1", model(**changes), "assumptionTree/nodes/demo-node")


@pytest.mark.parametrize(("label", "change", "path"), [
    ("a published node without its finding", lambda t: t["nodes"]["demo-node"].pop("findingId"), "nodes/demo-node"),
    ("a blocked node with a level", lambda t: t["nodes"]["demo-conflict"].update(level="shortcut"),
     "nodes/demo-conflict"),
    ("a layered node without its level", lambda t: t["nodes"]["demo-node"].pop("level"), "nodes/demo-node"),
    ("LAYER_CONFLICT without its conflict", lambda t: t["nodes"]["demo-conflict"].pop("conflict"),
     "nodes/demo-conflict"),
    ("a conflict under another code", lambda t: t["nodes"]["demo-conflict"].update(code="DEPENDENCY_ABSENT"),
     "nodes/demo-conflict"),
    ("a blocked node without its code", lambda t: t["nodes"]["demo-conflict"].pop("code"), "nodes/demo-conflict"),
    ("an assumption without its posture", lambda t: t["nodes"]["demo-node"]["assumed"][0].pop("posture"),
     "nodes/demo-node/assumed/0"),
    ("an unknown node field", lambda t: t["nodes"]["demo-node"].update(basisText="x"), "nodes/demo-node"),
    ("no roots", lambda t: t.pop("roots"), "<root>"),
])
def test_assumption_tree_rejects(label: str, change: Callable[[dict[str, Any]], None], path: str) -> None:
    prefix = "assumptionTree" if path == "<root>" else f"assumptionTree/{path}"
    _rejects("presentation-model.v1", _model(_changed(TREE, change)), prefix)


PREVIEW = {
    "schema": "supersession-preview.v1",
    "workspace_revision": 7,
    "proposed": [{"fact_id": f"{CHILD_A}|tax-year=2025", "fact_type": _pin(CHILD_A), "value": "no"}],
    "supersede": [{
        "finding_id": "demo-finding-shortcut",
        "fact_type": _pin(NODE),
        "subject_keys": [{"name": "tax-year", "value": "2025"}],
        "value": "yes",
        "involved": [{"rule": _pin(RULE_ALL), "level": "shortcut"}],
        "question": "Does the demo case apply?",
    }],
    "not_retractable": [{
        "rule": _pin(RULE_ANY), "node": ANY_NODE,
        "evidence": [{"kind": "aggregate", "source": PROOF, "finding_id": "demo-finding-proof"}],
    }],
}


def test_supersession_previews_validate() -> None:
    _accepts("supersession-preview.v1", PREVIEW)
    empty = _changed(PREVIEW, lambda p: p.update(supersede=[], not_retractable=[]))
    _accepts("supersession-preview.v1", empty)
    no_question = _changed(PREVIEW, lambda p: p["supersede"][0].update(question=None))
    _accepts("supersession-preview.v1", no_question)


@pytest.mark.parametrize(("label", "change", "path"), [
    ("no proposed answer", lambda p: p.update(proposed=[]), "proposed"),
    ("a standing default superseded", lambda p: p["supersede"][0]["involved"][0].update(level="standing_default"),
     "supersede/0/involved/0/level"),
    ("a finding silent on its question", lambda p: p["supersede"][0].pop("question"), "supersede/0"),
    ("a finding with no layered rule", lambda p: p["supersede"][0].update(involved=[]), "supersede/0/involved"),
    ("an unknown evidence kind", lambda p: p["not_retractable"][0]["evidence"][0].update(kind="guess"),
     "not_retractable/0/evidence/0/kind"),
    ("no evidence named", lambda p: p["not_retractable"][0].update(evidence=[]), "not_retractable/0/evidence"),
    ("no revision", lambda p: p.pop("workspace_revision"), "<root>"),
    ("a value computed in the preview", lambda p: p.update(line_value="0"), "<root>"),
])
def test_supersession_preview_rejects(label: str, change: Callable[[dict[str, Any]], None], path: str) -> None:
    _rejects("supersession-preview.v1", _changed(PREVIEW, change), path)
