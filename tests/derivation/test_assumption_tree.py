"""Stage 2B-2d: generic assumption projector view-model and validation tests.

Covers the 2B-2b layered resolution slice, the 2B-2c source-completeness slice,
rule ``basis`` projection, declared-default standing resolution, strict
validation failures, flat-view projection, and topic-isolation guarantees.
"""

from __future__ import annotations

import ast
import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from packages.derivation.presentation.validate import (
    project_presentation_v1,
    validate_presentation_model,
)
from packages.derivation.presentation_projection import (
    PresentationModelError,
    build_presentation_model,
)
from packages.derivation.runner import Publication
from packages.derivation.source_authority import SOURCE_COMPLETENESS_POSTURE
from packages.kernel.facts import fact_id_for
from packages.kernel.findings import FindingState
from tests.derivation import test_layered_contracts as demo
from tests.derivation import test_layered_resolution as layered_slice
from tests.derivation import test_posture_closure as closure_slice
from tests.derivation import test_supersession_preview as supersession_slice
from tests.helpers.rule_slice import RuleSlice, SliceRun, SliceSpec, prepare_slice, run_slice
from tests.helpers.view_model import build_view_model

REPO = Path(__file__).resolve().parents[2]


def _run_layered(layers: RuleSlice, answers: dict[str, Any]) -> SliceRun:
    bundle = next(m for m in layers.members if m["schema"] == "bundle.v1")
    acts = [layered_slice.act(0, "bundle-adoption", {"bundle": bundle})]
    for name, value in answers.items():
        acts.append(layered_slice.act(len(acts), "assertion", layered_slice.answer(name, value)))
    return run_slice(layers, tuple(acts), "demo.run.assumption-tree")


@pytest.fixture(scope="module")
def layers() -> RuleSlice:
    return layered_slice.layer_slice()


def _node_by_symbol(tree: dict[str, Any], symbol: str) -> dict[str, Any]:
    matches = [node for node in tree["nodes"].values() if node["symbol"] == symbol]
    assert len(matches) == 1, f"expected one node for {symbol}, got {len(matches)}"
    node: dict[str, Any] = matches[0]
    return node


def test_assumptions_module_imports_nothing_from_topics() -> None:
    source = (REPO / "packages/derivation/presentation/assumptions.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "presentation.topics" not in alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert "presentation.topics" not in node.module


def test_standing_default_and_partial_zoom_provenance(layers: RuleSlice) -> None:
    model = build_view_model(_run_layered(layers, {
        demo.CHILD_A: "yes",
        demo.POSTURE: layered_slice.ON,
    }))
    validate_presentation_model(model)
    tree = model["assumptionTree"]

    all_node = _node_by_symbol(tree, layered_slice.ALL)
    assert all_node["status"] == "published"
    assert all_node["level"] == "granular"
    assert all_node["node"] == demo.NODE
    assert all_node["value"] == "yes"
    assert all_node["description"] == f"Demo node {demo.NODE}."
    assert all_node["leftWithPerson"] == ["Whether the demo case applies is yours to answer."]
    assert all_node["said"] == [{
        "source": demo.CHILD_A,
        "description": f"Demo child {demo.CHILD_A}.",
        "findingId": f"demo.answer.{demo.CHILD_A}",
        "value": "yes",
    }]
    assert all_node["missing"] == [{
        "source": demo.NODE,
        "description": f"Demo node {demo.NODE}.",
    }]
    assert all_node["assumed"] == [{
        "source": demo.SAME_EFFECTIVE,
        "description": f"Demo child {demo.SAME_EFFECTIVE}.",
        "posture": {
            "posture": demo.POSTURE,
            "scope": "demo-topic",
            "findingId": f"demo.answer.{demo.POSTURE}",
        },
    }]
    # Assumed child holds no value the run did not publish.
    assert "value" not in all_node["assumed"][0]

    bare_node = _node_by_symbol(tree, layered_slice.BARE)
    assert bare_node["status"] == "published"
    assert bare_node["level"] == "standing_default"
    assert bare_node["value"] == "yes"
    assert bare_node["assumed"] == [{
        "source": demo.CHILDLESS,
        "description": f"Demo node {demo.CHILDLESS}.",
        "value": "yes",
        "posture": {
            "posture": demo.POSTURE,
            "scope": "demo-topic",
            "findingId": f"demo.answer.{demo.POSTURE}",
        },
    }]


def test_shortcut_and_derived_children_link_in_tree(layers: RuleSlice) -> None:
    model = build_view_model(_run_layered(layers, {
        demo.CHILD_A: "yes",
        demo.LOCAL: "yes",
    }))
    validate_presentation_model(model)
    tree = model["assumptionTree"]

    all_node = _node_by_symbol(tree, layered_slice.ALL)
    same_node = _node_by_symbol(tree, layered_slice.SAME)
    assert all_node["level"] == "granular"
    assert same_node["nodeId"] in all_node["children"]
    assert all_node["nodeId"] in tree["roots"]
    assert same_node["nodeId"] not in tree["roots"]
    assert all_node["derived"] == [{
        "source": demo.SAME_EFFECTIVE,
        "description": f"Demo child {demo.SAME_EFFECTIVE}.",
        "findingId": same_node["findingId"],
        "value": "yes",
    }]

    shortcut_model = build_view_model(_run_layered(layers, {demo.NODE: "yes"}))
    shortcut_node = _node_by_symbol(shortcut_model["assumptionTree"], layered_slice.ALL)
    assert shortcut_node["status"] == "published"
    assert shortcut_node["level"] == "shortcut"
    assert shortcut_node["said"] == [{
        "source": demo.NODE,
        "description": f"Demo node {demo.NODE}.",
        "findingId": f"demo.answer.{demo.NODE}",
        "value": "yes",
    }]


def test_blocked_conflict_unresolved_and_missing_nodes(layers: RuleSlice) -> None:
    conflict_model = build_view_model(_run_layered(layers, {
        demo.NODE: "yes",
        demo.LOCAL: "no",
        demo.CHILD_A: "yes",
    }))
    validate_presentation_model(conflict_model)
    tree = conflict_model["assumptionTree"]
    all_node = _node_by_symbol(tree, layered_slice.ALL)
    same_node = _node_by_symbol(tree, layered_slice.SAME)

    assert all_node["status"] == "blocked"
    assert all_node["code"] == "LAYER_CONFLICT"
    assert "level" not in all_node
    assert "findingId" not in all_node
    assert "value" not in all_node
    assert {side: all_node["conflict"][side] for side in ("shortcut", "children")} == {
        "shortcut": {
            "source": demo.NODE,
            "description": f"Demo node {demo.NODE}.",
            "findingId": f"demo.answer.{demo.NODE}",
            "value": "yes",
        },
        "children": [{
            "source": demo.SAME_EFFECTIVE,
            "description": f"Demo child {demo.SAME_EFFECTIVE}.",
            "findingId": same_node["findingId"],
            "value": "no",
        }],
    }
    assert same_node["nodeId"] in all_node["children"]

    unresolved_model = build_view_model(_run_layered(layers, {
        demo.CHILD_A: "cannot-tell",
        demo.POSTURE: layered_slice.ON,
    }))
    validate_presentation_model(unresolved_model)
    unresolved_node = _node_by_symbol(unresolved_model["assumptionTree"], layered_slice.ALL)
    assert unresolved_node["status"] == "blocked"
    assert unresolved_node["code"] == "DEPENDENCY_INVALID"
    assert unresolved_node["unresolved"] == [{
        "source": demo.CHILD_A,
        "description": f"Demo child {demo.CHILD_A}.",
        "findingId": f"demo.answer.{demo.CHILD_A}",
        "value": "cannot-tell",
    }]

    missing_model = build_view_model(_run_layered(layers, {}))
    validate_presentation_model(missing_model)
    missing_tree = missing_model["assumptionTree"]
    missing_all = _node_by_symbol(missing_tree, layered_slice.ALL)
    missing_same = _node_by_symbol(missing_tree, layered_slice.SAME)
    assert missing_all["status"] == "blocked"
    assert missing_all["code"] == "DEPENDENCY_ABSENT"
    assert [item["source"] for item in missing_all["missing"]] == [demo.CHILD_A, demo.NODE, demo.SAME_EFFECTIVE]
    assert missing_same["nodeId"] in missing_all["children"]


def test_subject_scoped_layered_nodes_record_subject_keys() -> None:
    subject = "demo.statement"
    facts = demo._fact_types() + [demo._fact_type(subject, demo.ANSWER)]
    for fact in facts:
        if fact["id"] in (subject, demo.NODE, demo.CHILD_A, demo.LOCAL, demo.SAME_NODE):
            fact["identity_keys"] = [
                {"name": "statement", "kind": "entity", "entity_kind": subject}, *demo.YEAR_KEY,
            ]
    bundle: dict[str, Any] = {
        "schema": "bundle.v1", "id": "demo.bundle.scoped", "version": "v1",
        "label": "Demo statement facts", "fact_types": facts,
    }
    rules = [demo._rules()[key] for key in [demo.RULE_ALL, demo.RULE_SAME]]
    for rule in rules:
        rule["subject"] = demo._pin(subject)
    scoped = prepare_slice(SliceSpec(
        package_id="demo.package.statements", scope=demo.SCOPE,
        members=((bundle["id"], "v1", "fact-type-bundle"),
                 *((r["id"], "v1", "computation") for r in rules)),
        roots=tuple((r["id"], "v1") for r in rules),
        input_bindings=tuple({"symbol": alias, "fact_type": demo._pin(name), "mode": "required"}
                             for name, alias in layered_slice.ALIAS.items()),
    ), {(c["id"], "v1"): c for c in [bundle, *rules]})
    acts = [
        layered_slice.act(0, "bundle-adoption", {"bundle": bundle}),
        layered_slice.act(1, "assertion", layered_slice.answer(demo.POSTURE, layered_slice.ON)),
        layered_slice.act(2, "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": "demo.one", "label": "Demo One", "kind": subject,
        }}),
    ]
    for name, value in ((subject, "yes"), (demo.NODE, "yes"), (demo.CHILD_A, "no")):
        payload = layered_slice.answer(name, value)
        payload["finding"].update(
            id=f"demo.one.{name}",
            fact_id=fact_id_for(name, (("statement", "demo.one"), ("tax-year", "2025"))),
        )
        acts.append(layered_slice.act(len(acts), "assertion", payload))
    model = build_view_model(run_slice(scoped, tuple(acts), "demo.run.scoped"))
    validate_presentation_model(model)
    all_nodes = [n for n in model["assumptionTree"]["nodes"].values()
                 if n["rule"]["id"] == demo.RULE_ALL]
    assert len(all_nodes) == 1
    assert all_nodes[0]["status"] == "blocked"
    assert all_nodes[0]["code"] == "LAYER_CONFLICT"
    assert all_nodes[0]["subjectKeys"] == [
        {"name": "statement", "value": "demo.one"},
        {"name": "tax-year", "value": "2025"},
    ]


def test_posture_closed_families_from_source_completeness_slice() -> None:
    empty_model = build_view_model(closure_slice.Workspace().posture("on").run())
    validate_presentation_model(empty_model)
    int_node = _node_by_symbol(empty_model["assumptionTree"], "tax.us.2025.interest.b1-subtotal")
    assert int_node["status"] == "published"
    assert int_node["value"] == "0"
    assert "node" not in int_node
    assert "level" not in int_node
    assert len(int_node["postureClosedFamilies"]) == 1
    row = int_node["postureClosedFamilies"][0]
    assert row["family"] == closure_slice.INT
    assert "horizonId" not in row
    assert row["posture"]["posture"] == SOURCE_COMPLETENESS_POSTURE
    assert row["posture"]["scope"] == closure_slice.INT
    assert row["posture"]["findingId"].startswith("demo.posture.")

    horizon_model = build_view_model(closure_slice.Workspace().genesis(closure_slice.INT).posture("on").run())
    validate_presentation_model(horizon_model)
    h_node = _node_by_symbol(horizon_model["assumptionTree"], "tax.us.2025.interest.b1-subtotal")
    assert h_node["postureClosedFamilies"][0]["horizonId"] == f"demo.pc.{closure_slice.INT}.g0"

    explicit_model = build_view_model(
        closure_slice.Workspace().genesis(closure_slice.INT).answer(closure_slice.INT, True).posture("on").run()
    )
    validate_presentation_model(explicit_model)
    assert all(
        n["symbol"] != "tax.us.2025.interest.b1-subtotal"
        for n in explicit_model.get("assumptionTree", {}).get("nodes", {}).values()
    )


def test_rule_basis_only_and_declared_default_nodes() -> None:
    basis_rule = {
        "schema": "rule-artifact.v1", "id": "demo.rule.basis", "version": "v1",
        "publishes": "demo.basis.value",
        "basis": {
            "said": ["You entered the demo facts."],
            "derived": ["Derived from the demo facts."],
            "assumed": ["Demo assumption."],
            "left_with_person": ["Demo responsibility."],
        },
    }
    posture_finding = {
        "schema": "finding.v1", "id": "demo.posture.1",
        "fact_id": f"{demo.POSTURE}|tax-year=2025",
        "value": layered_slice.ON, "basis": "attested", "evidence_ids": [],
    }
    basis_pub = {
        "schema": "derived-finding.v1", "id": "demo.finding.basis", "version": "v1",
        "symbol": "demo.basis.value", "value": "100",
        "pins": [{"role": "computation", "id": "demo.rule.basis", "version": "v1"}],
    }
    default_pub = {
        "schema": "derived-finding.v1", "id": "demo.finding.default", "version": "v1",
        "symbol": "demo.default.sym", "value": "0",
        "resolved_input": {"fact_id": "demo.default.fact|tax-year=2025", "origin": "declared_default"},
        "pins": [
            {"role": "parameter", "id": "demo.param.zero", "version": "v1"},
            {"role": "input", "id": "demo.posture.1", "version": "v1", "origin": "assertion"},
        ],
        "resolution": {
            "node": "demo.default.fact",
            "level": "standing_default",
            "items": [{"source": "demo.default.fact", "provenance": "assumed"}],
            "posture": {"posture": demo.POSTURE, "scope": "demo-topic", "finding_id": "demo.posture.1"},
        },
    }
    model = build_presentation_model(
        run_id="demo.run.basis-and-default",
        resolved_members=[basis_rule],
        state=FindingState(findings={"demo.posture.1": posture_finding}),
        publications=[Publication(act={}, finding=basis_pub), Publication(act={}, finding=default_pub)],
        dispositions=[
            {"artifact_id": "demo.rule.basis", "symbol": "demo.basis.value",
             "disposition": "published", "finding_id": "demo.finding.basis", "pins": basis_pub["pins"]},
        ],
    )
    validate_presentation_model(model)
    tree = model["assumptionTree"]
    basis_node = tree["nodes"]["demo.finding.basis"]
    assert "node" not in basis_node
    assert "level" not in basis_node
    assert basis_node["basis"] == {
        "said": ["You entered the demo facts."],
        "derived": ["Derived from the demo facts."],
        "assumed": ["Demo assumption."],
        "leftWithPerson": ["Demo responsibility."],
    }

    default_node = tree["nodes"]["demo.finding.default"]
    assert "rule" not in default_node
    assert default_node["defaultParameter"] == {"id": "demo.param.zero", "version": "v1"}
    assert default_node["level"] == "standing_default"
    assert default_node["assumed"][0]["value"] == "0"
    assert default_node["assumed"][0]["posture"] == {
        "posture": demo.POSTURE, "scope": "demo-topic", "findingId": "demo.posture.1",
    }

    flat = project_presentation_v1(model)
    assert "assumptionTree" not in flat


def test_assumption_tree_validation_rejects_broken_graphs(layers: RuleSlice) -> None:
    base = build_view_model(_run_layered(layers, {demo.CHILD_A: "yes", demo.LOCAL: "yes"}))
    all_id = _node_by_symbol(base["assumptionTree"], layered_slice.ALL)["nodeId"]
    same_id = _node_by_symbol(base["assumptionTree"], layered_slice.SAME)["nodeId"]

    cases: list[Callable[[dict[str, Any]], Any]] = [
        lambda m: m["assumptionTree"]["roots"].append("demo.unknown"),
        lambda m: m["assumptionTree"]["nodes"][all_id].update(nodeId="demo.wrong"),
        lambda m: m["assumptionTree"]["nodes"][all_id]["children"].append("demo.missing"),
        lambda m: m["assumptionTree"]["nodes"][same_id]["children"].append(all_id),
        lambda m: m["assumptionTree"]["roots"].clear(),
        lambda m: m["assumptionTree"]["nodes"][all_id].update(description="</script>"),
    ]
    for mutate in cases:
        broken = copy.deepcopy(base)
        mutate(broken)
        with pytest.raises(PresentationModelError):
            validate_presentation_model(broken)


def test_any_proves_standing_default_with_non_proving_child_surfaces_assumption(layers: RuleSlice) -> None:
    model = build_view_model(_run_layered(layers, {
        demo.SOURCE: "no",
        demo.POSTURE: layered_slice.ON,
    }))
    validate_presentation_model(model)
    any_node = _node_by_symbol(model["assumptionTree"], layered_slice.ANY)
    assert any_node["status"] == "published"
    assert any_node["level"] == "granular"
    assert any_node["value"] == "yes"
    assert any_node["assumed"] == [{
        "source": demo.ANY_NODE,
        "description": f"Demo node {demo.ANY_NODE}.",
        "value": "yes",
        "posture": {
            "posture": demo.POSTURE,
            "scope": "demo-topic",
            "findingId": f"demo.answer.{demo.POSTURE}",
        },
    }]


def test_posture_only_assumed_helper_child_is_drillable(layers: RuleSlice) -> None:
    model = build_view_model(_run_layered(layers, {demo.POSTURE: layered_slice.ON}))
    validate_presentation_model(model)
    tree = model["assumptionTree"]
    all_node = _node_by_symbol(tree, layered_slice.ALL)
    same_node = _node_by_symbol(tree, layered_slice.SAME)
    assert all_node["level"] == "standing_default"
    assert same_node["nodeId"] in all_node["children"]
    assert all_node["nodeId"] in tree["roots"]
    assert same_node["nodeId"] not in tree["roots"]


@pytest.mark.parametrize("child_answers,expected_code", [
    ({}, "DEPENDENCY_ABSENT"),
    ({demo.LOCAL: "cannot-tell"}, "DEPENDENCY_INVALID"),
    ({demo.SAME_NODE: "yes", demo.LOCAL: "no"}, "DEPENDENCY_INVALID"),
])
def test_blocked_return_parent_drills_into_per_subject_blocked_child(
    child_answers: dict[str, Any], expected_code: str,
) -> None:
    subject = "demo.statement"
    facts = demo._fact_types() + [demo._fact_type(subject, demo.ANSWER)]
    for fact in facts:
        if fact["id"] in (subject, demo.LOCAL, demo.SAME_NODE):
            fact["identity_keys"] = [
                {"name": "statement", "kind": "entity", "entity_kind": subject}, *demo.YEAR_KEY,
            ]
    bundle: dict[str, Any] = {
        "schema": "bundle.v1", "id": "demo.bundle.mixed-scope", "version": "v1",
        "label": "Demo mixed scope", "fact_types": facts,
    }
    same_rule = demo._rules()[demo.RULE_SAME]
    same_rule["subject"] = demo._pin(subject)
    all_rule = demo._rules()[demo.RULE_ALL]
    rules = [all_rule, same_rule]
    mixed = prepare_slice(SliceSpec(
        package_id="demo.package.mixed-scope", scope=demo.SCOPE,
        members=((bundle["id"], "v1", "fact-type-bundle"),
                 *((r["id"], "v1", "computation") for r in rules)),
        roots=tuple((r["id"], "v1") for r in rules),
        input_bindings=tuple({"symbol": alias, "fact_type": demo._pin(name), "mode": "required"}
                             for name, alias in layered_slice.ALIAS.items()),
    ), {(c["id"], "v1"): c for c in [bundle, *rules]})
    acts: list[dict[str, Any]] = [
        layered_slice.act(0, "bundle-adoption", {"bundle": bundle}),
        layered_slice.act(1, "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": "demo.one", "label": "Demo One", "kind": subject,
        }}),
    ]
    for name, value in ((subject, "yes"), *child_answers.items()):
        payload = layered_slice.answer(name, value)
        payload["finding"].update(
            id=f"demo.one.{name}",
            fact_id=fact_id_for(name, (("statement", "demo.one"), ("tax-year", "2025"))),
        )
        acts.append(layered_slice.act(len(acts), "assertion", payload))
    model = build_view_model(run_slice(mixed, tuple(acts), "demo.run.mixed-scope"))
    validate_presentation_model(model)
    tree = model["assumptionTree"]
    parent = _node_by_symbol(tree, layered_slice.ALL)
    child = next(n for n in tree["nodes"].values() if n["rule"]["id"] == demo.RULE_SAME)
    assert parent["code"] == expected_code
    assert child["nodeId"] in parent["children"]
    assert parent["nodeId"] in tree["roots"]
    assert child["nodeId"] not in tree["roots"]


def test_guarded_non_rounding_field_does_not_inherit_upstream_guard_explain() -> None:
    """Schedule 3 line 8 shape: a field with its own guard must not copy its
    own guard_inapplicable sentence when an upstream dependency is guard-false."""
    upstream_rule = {
        "schema": "rule-artifact.v1", "id": "demo.rule.direct-ftc", "version": "v1",
        "publishes": "demo.schedule3.line1", "when": False, "value": 0,
    }
    line8_rule = {
        "schema": "rule-artifact.v1", "id": "demo.rule.schedule3-line8", "version": "v1",
        "publishes": "demo.schedule3.line8",
        "when": {"op": "ref", "name": "demo.schedule3.no-other-credit"},
        "value": {"op": "ref", "name": "demo.schedule3.line1"},
    }
    field = {
        "schema": "form-field.v1", "id": "demo.field.schedule3-line8", "version": "v1",
        "form": {"authority": "IRS", "form_id": "1040-S3", "tax_year": 2025, "jurisdiction": "US-federal"},
        "line": "8", "label": "Demo Schedule 3 line 8", "description": "Demo total nonrefundable credits.",
        "binds_symbol": "demo.schedule3.line8",
        "citation": {"id": "demo.citation.s3-8", "version": "v1"},
        "dispositions": {
            "published_value": {"render": "{value}", "explain": "Published."},
            "computed_zero": {"render": "0", "explain": "Zero."},
            "closure_backed_zero": {"render": "0", "explain": "Zero."},
            "blocked": {"render": "", "explain": "Blocked on line 1.", "codes": ["DEPENDENCY_ABSENT"]},
            "guard_inapplicable": {"render": "", "explain": "You have not answered lines 2 through 6."},
        },
    }
    model = build_presentation_model(
        run_id="demo.run.s3-line8",
        resolved_members=[upstream_rule, line8_rule, field],
        state=FindingState(findings={}),
        publications=[],
        dispositions=[
            {"artifact_id": "demo.rule.direct-ftc", "symbol": "demo.schedule3.line1",
             "disposition": "inapplicable", "guard_result": False, "pins": []},
            {"artifact_id": "demo.rule.schedule3-line8", "symbol": "demo.schedule3.line8",
             "disposition": "blocked", "code": "DEPENDENCY_ABSENT",
             "missing": ["demo.schedule3.line1"], "pins": []},
        ],
    )
    validate_presentation_model(model)
    resolved = model["sections"][0]["resolved"]
    assert resolved["disposition"] == "blocked"
    assert "reasons" not in resolved


def test_blocked_helper_walk_does_not_cross_link_unrelated_subjects() -> None:
    from packages.derivation.presentation.assumptions import _nearest_blocked_children

    nodes = {
        "blocked:child:demo.child|demo.stmt|statement=demo.B,tax-year=2025": {
            "subjectKeys": [{"name": "statement", "value": "demo.B"}, {"name": "tax-year", "value": "2025"}],
        },
    }
    found = _nearest_blocked_children(
        ["demo.helper"],
        self_id="blocked:parent:demo.parent|demo.stmt|statement=demo.A,tax-year=2025",
        subject_suffix="demo.stmt|statement=demo.A,tax-year=2025",
        parent_keys={"statement": "demo.A", "tax-year": "2025"},
        item_sources=["demo.helper"],
        nodes=nodes,
        blocked_nodes_by_symbol={
            "demo.child|demo.stmt|statement=demo.B,tax-year=2025": [
                "blocked:child:demo.child|demo.stmt|statement=demo.B,tax-year=2025",
            ],
        },
        blocked_rows_by_symbol={
            "demo.helper|demo.stmt|statement=demo.B,tax-year=2025": [
                {"missing": ["demo.child|demo.stmt|statement=demo.B,tax-year=2025"]},
            ],
        },
    )
    assert found == set()


def test_a_conflict_names_the_answers_each_choice_would_supersede(layers: RuleSlice) -> None:
    model = build_view_model(_run_layered(layers, {demo.NODE: "yes", demo.LOCAL: "no", demo.CHILD_A: "yes"}))
    validate_presentation_model(model)
    conflict = _node_by_symbol(model["assumptionTree"], layered_slice.ALL)["conflict"]
    # Keeping the shortcut supersedes the answer behind the deciding helper, not the helper.
    assert {
        choice: [(row["source"], row["findingId"], row["value"]) for row in rows]
        for choice, rows in conflict["supersedes"].items()
    } == {
        "keepingShortcut": [(demo.LOCAL, f"demo.answer.{demo.LOCAL}", "no")],
        "keepingChildren": [(demo.NODE, f"demo.answer.{demo.NODE}", "yes")],
    }


def test_a_side_resting_on_amounts_is_not_offered_for_superseding() -> None:
    model = build_view_model(_run_layered(supersession_slice._custom(), {
        demo.AMOUNT: 1, supersession_slice.AMOUNT_B: 1, supersession_slice.SUM_NODE: "no",
    }))
    validate_presentation_model(model)
    conflict = _node_by_symbol(model["assumptionTree"], f"{supersession_slice.SUM_NODE}-effective")["conflict"]
    assert set(conflict["supersedes"]) == {"keepingChildren"}


def test_a_locked_answer_is_not_offered_for_superseding() -> None:
    model = build_view_model(_run_layered(supersession_slice._custom(), {
        supersession_slice.LOCKED: "yes", supersession_slice.LOCKED_NODE: "no",
    }))
    conflict = _node_by_symbol(model["assumptionTree"], f"{supersession_slice.LOCKED_NODE}-effective")["conflict"]
    assert set(conflict["supersedes"]) == {"keepingChildren"}
