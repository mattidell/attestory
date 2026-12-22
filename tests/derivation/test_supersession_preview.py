"""What a staged answer would supersede, on synthetic layered slices (decision 14)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from packages.derivation.answer_trace import trace
from packages.derivation.supersession import AdoptedPackage, preview_supersession
from packages.kernel.facts import fact_id_for
from tests.derivation import test_layered_contracts as demo
from tests.derivation import test_layered_resolution as layered_slice
from tests.helpers.rule_slice import RuleSlice

PROOF_B = "demo.layered.proof-b"
SOURCE_B = "demo.layered.source-b"
SHARED_X = "demo.layered.shared-x"
SHARED_Y = "demo.layered.shared-y"
SUM_NODE = "demo.layered.sum-node"
AMOUNT_B = "demo.layered.amount-b"
LOCKED = "demo.layered.locked-source"
LOCKED_NODE = "demo.layered.locked-node"
YES_NO = {"type": "string", "enum": ["yes", "no"]}


def _proof(rule_id: str, publishes: str, source: str) -> dict[str, Any]:
    yes = {"op": "category_literal", "fact_type": demo._pin(source), "value": "yes"}
    return demo._rule(rule_id, publishes, requires=[source], value={
        "op": "choose",
        "when": {"op": "categorical_compare", "cmp": "eq", "left": {"op": "ref", "name": source}, "right": yes},
        "then": 1,
        "else": 0,
    })


def _any(rule_id: str, node: str, *proofs: str) -> dict[str, Any]:
    return demo._rule(rule_id, f"{node}-effective", layered={
        "node": demo._node(node, ["yes"], ["no"]),
        "children": [demo._child(proof, [1], [], symbol=True) for proof in proofs],
        "combine": "any_proves",
        "standing_default": demo._default(),
        "left_with_person": [],
    })


def _custom() -> RuleSlice:
    """Two proofs on one node, one answer behind two nodes, a summed proof and a locked answer."""
    total = demo._rule("demo.rule.sum-proof", "demo.sum-proof", requires=[demo.AMOUNT, AMOUNT_B], value={
        "op": "add", "args": [{"op": "ref", "name": demo.AMOUNT}, {"op": "ref", "name": AMOUNT_B}],
    })
    rules = [
        _proof("demo.rule.proof-a", demo.PROOF, demo.SOURCE),
        _proof("demo.rule.proof-b", PROOF_B, SOURCE_B),
        _any("demo.rule.any", demo.ANY_NODE, demo.PROOF, PROOF_B),
        _any("demo.rule.shared-x", SHARED_X, demo.PROOF),
        _any("demo.rule.shared-y", SHARED_Y, demo.PROOF),
        total,
        demo._rule("demo.rule.sum-node", f"{SUM_NODE}-effective", layered={
            "node": demo._node(SUM_NODE, ["yes"], ["no"]),
            "children": [demo._child("demo.sum-proof", [2], [], symbol=True)],
            "combine": "any_proves", "standing_default": demo._default(), "left_with_person": [],
        }),
        _proof("demo.rule.locked-proof", "demo.locked-proof", LOCKED),
        _any("demo.rule.locked-node", LOCKED_NODE, "demo.locked-proof"),
    ]
    facts = demo._fact_types() + [
        demo._fact_type(name, dict(YES_NO)) for name in (SOURCE_B, SHARED_X, SHARED_Y, SUM_NODE, LOCKED_NODE)
    ] + [
        demo._fact_type(AMOUNT_B, {"type": "number"}),
        demo._fact_type(LOCKED, dict(YES_NO), supersession={"policy": "locked"}),
    ]
    return layered_slice._prepare(rules, facts)


@pytest.fixture(scope="module")
def layers() -> RuleSlice:
    return layered_slice.layer_slice()


@pytest.fixture(scope="module")
def custom() -> RuleSlice:
    return _custom()


def _acts(slice_: RuleSlice, recorded: dict[str, Any], proposed: dict[str, Any]) -> tuple[Any, Any]:
    bundle = next(m for m in slice_.members if m["schema"] == "bundle.v1")
    record = [layered_slice.act(0, "bundle-adoption", {"bundle": bundle})]
    for name, value in recorded.items():
        record.append(layered_slice.act(len(record), "assertion", layered_slice.answer(name, value)))
    submission: list[dict[str, Any]] = []
    for name, value in proposed.items():
        index = len(record) + len(submission)
        submission.append(layered_slice.act(index, "assertion", layered_slice.answer(name, value)))
    return record, submission


def _preview(slice_: RuleSlice, recorded: dict[str, Any], proposed: dict[str, Any]) -> dict[str, Any]:
    record, submission = _acts(slice_, recorded, proposed)
    adopted = AdoptedPackage(slice_.package, slice_.members, slice_.schemas)
    preview = preview_supersession(record, adopted, submission)
    assert preview["workspace_revision"] == len(record)
    assert [row["fact_id"] for row in preview["proposed"]] == sorted(f"{name}|tax-year=2025" for name in proposed)
    return preview


def _superseded(preview: dict[str, Any]) -> dict[str, set[str]]:
    """Fact type -> the levels it holds in the conflicts that reach it."""
    return {
        row["fact_type"]["id"]: {item["level"] for item in row["involved"]} for row in preview["supersede"]
    }


ON = layered_slice.ON


@pytest.mark.parametrize(("recorded", "proposed", "expected"), [
    pytest.param({demo.NODE: "yes"}, {demo.CHILD_A: "no"}, {demo.NODE: {"shortcut"}}, id="child-vs-shortcut"),
    pytest.param({demo.CHILD_A: "no", demo.LOCAL: "yes"}, {demo.NODE: "yes"}, {demo.CHILD_A: {"granular"}},
                 id="shortcut-vs-deciding-children-only"),
    pytest.param({demo.SOURCE: "yes"}, {demo.ANY_NODE: "no"}, {demo.SOURCE: {"granular"}},
                 id="shortcut-vs-proof-through-helper"),
    pytest.param({demo.ANY_NODE: "no"}, {demo.SOURCE: "yes"}, {demo.ANY_NODE: {"shortcut"}},
                 id="proof-through-helper-vs-shortcut"),
    pytest.param({demo.NODE: "yes"}, {demo.CHILD_A: "yes"}, {}, id="matching-answer"),
    pytest.param({demo.POSTURE: ON}, {demo.CHILD_A: "no"}, {}, id="replaces-only-a-standing-default"),
    pytest.param({demo.NODE: "yes"}, {demo.CHILD_A: "cannot-tell"}, {}, id="unresolved-child"),
    pytest.param({demo.ANY_NODE: "no", demo.SOURCE: "yes"}, {demo.NODE: "yes"}, {}, id="unrelated-conflict"),
])
def test_preview_grid(
    layers: RuleSlice, recorded: dict[str, Any], proposed: dict[str, Any], expected: dict[str, set[str]],
) -> None:
    preview = _preview(layers, recorded, proposed)
    assert _superseded(preview) == expected
    assert preview["not_retractable"] == []


def test_a_superseded_row_names_the_finding_and_its_rule(layers: RuleSlice) -> None:
    [row] = _preview(layers, {demo.NODE: "yes"}, {demo.CHILD_A: "no"})["supersede"]
    assert row == {
        "finding_id": f"demo.answer.{demo.NODE}",
        "fact_type": demo._pin(demo.NODE),
        "subject_keys": [{"name": "tax-year", "value": "2025"}],
        "value": "yes",
        "involved": [{"rule": demo._pin(demo.RULE_ALL), "level": "shortcut"}],
        "question": None,
    }


def test_a_conflict_hidden_behind_another_is_found(layers: RuleSlice) -> None:
    # The inner conflict blocks the helper, so the outer one appears only once the inner is superseded.
    preview = _preview(layers, {demo.NODE: "yes", demo.SAME_NODE: "yes"}, {demo.LOCAL: "no"})
    assert _superseded(preview) == {demo.SAME_NODE: {"shortcut"}, demo.NODE: {"shortcut"}}


def test_several_proofs_supersede_every_answer_behind_them(custom: RuleSlice) -> None:
    preview = _preview(custom, {demo.SOURCE: "yes", SOURCE_B: "yes"}, {demo.ANY_NODE: "no"})
    assert set(_superseded(preview)) == {demo.SOURCE, SOURCE_B}


def test_one_finding_reached_by_two_conflicts_is_listed_once(custom: RuleSlice) -> None:
    preview = _preview(custom, {demo.SOURCE: "yes"}, {SHARED_X: "no", SHARED_Y: "no"})
    [row] = preview["supersede"]
    assert row["fact_type"]["id"] == demo.SOURCE
    assert [item["rule"]["id"] for item in row["involved"]] == ["demo.rule.shared-x", "demo.rule.shared-y"]


def test_aggregate_evidence_is_not_retractable(custom: RuleSlice) -> None:
    preview = _preview(custom, {demo.AMOUNT: 1, AMOUNT_B: 1}, {SUM_NODE: "no"})
    assert preview["supersede"] == []
    [blocked] = preview["not_retractable"]
    assert blocked["node"] == SUM_NODE
    assert [(e["kind"], e["source"]) for e in blocked["evidence"]] == [
        ("aggregate", demo.AMOUNT), ("aggregate", AMOUNT_B),
    ]


def test_a_refused_retraction_is_named(custom: RuleSlice) -> None:
    preview = _preview(custom, {LOCKED: "yes"}, {LOCKED_NODE: "no"})
    assert preview["supersede"] == []
    [blocked] = preview["not_retractable"]
    assert [(e["kind"], e["source"]) for e in blocked["evidence"]] == [("retraction_refused", LOCKED)]


def test_a_submission_that_contradicts_itself_is_not_retractable(layers: RuleSlice) -> None:
    preview = _preview(layers, {}, {demo.NODE: "yes", demo.CHILD_A: "no"})
    assert preview["supersede"] == []
    [blocked] = preview["not_retractable"]
    assert {e["kind"] for e in blocked["evidence"]} == {"submitted_answer"}


def test_a_member_is_evidence_and_the_row_subject_is_not() -> None:
    def finding(fact_id: str, value: Any) -> Any:
        return {"fact_id": fact_id, "value": value}

    state: Any = SimpleNamespace(fact_state=SimpleNamespace(fact_types={}), findings={
        "demo.subject": finding("demo.statement|statement=1", "present"),
        "demo.member": finding("demo.member-fact|statement=1", "present"),
        "demo.said": finding("demo.answer|statement=1", "yes"),
    })
    pins = [{"role": "input", "id": fid} for fid in ("demo.subject", "demo.member", "demo.said")]
    publications = {"demo.helper": {"symbol": "demo.h|demo.statement|statement=1", "pins": pins}}
    found = trace(["demo.helper"], publications=publications, state=state,
                  member_types=frozenset({"demo.member-fact"}), rules={})
    assert found.answers == ("demo.said",)
    assert found.evidence == (("roster_member", "demo.member-fact", "demo.member"),)


def test_an_answer_that_did_not_decide_a_nested_node_is_kept() -> None:
    inner = demo._rule("demo.rule.inner", "demo.inner", layered={
        "node": demo._node(SHARED_X, ["yes"], ["no"]),
        "children": [demo._child(demo.SOURCE, ["yes"], ["no"]), demo._child(SOURCE_B, ["yes"], ["no"])],
        "combine": "all", "left_with_person": [],
    })
    outer = demo._rule("demo.rule.outer", "demo.outer", layered={
        "node": demo._node(SHARED_Y, ["yes"], ["no"]),
        "children": [demo._child("demo.inner", ["yes"], ["no"], symbol=True)],
        "combine": "same", "left_with_person": [],
    })
    facts = demo._fact_types() + [demo._fact_type(n, dict(YES_NO)) for n in (SOURCE_B, SHARED_X, SHARED_Y)]
    nested = layered_slice._prepare([inner, outer], facts)
    preview = _preview(nested, {demo.SOURCE: "yes", SOURCE_B: "no"}, {SHARED_Y: "yes"})
    assert set(_superseded(preview)) == {SOURCE_B}
    assert preview["not_retractable"] == []


@pytest.mark.parametrize("subject_first", [False, True])
def test_a_row_subject_that_is_the_helpers_only_input_is_an_answer(subject_first: bool) -> None:
    stmt, key = "demo.statement", "demo.one"
    keyed = demo._fact_type(stmt, dict(YES_NO))
    keyed["identity_keys"] = [{"name": "statement", "kind": "entity", "entity_kind": stmt}, *demo.YEAR_KEY]
    proof = _proof("demo.rule.stmt-proof", "demo.stmt-proof", stmt)
    proof["subject"] = demo._pin(stmt)
    slice_ = layered_slice._prepare(
        [proof, _any("demo.rule.no-stmts", SHARED_X, "demo.stmt-proof")],
        demo._fact_types() + [keyed, demo._fact_type(SHARED_X, dict(YES_NO))],
    )
    bundle = next(m for m in slice_.members if m["schema"] == "bundle.v1")
    statement = layered_slice.answer(stmt, "yes")
    statement["finding"].update(id=f"{key}.said", fact_id=fact_id_for(stmt, (("statement", key), ("tax-year", "2025"))))
    shortcut = layered_slice.answer(SHARED_X, "no")
    first, second = (statement, shortcut) if subject_first else (shortcut, statement)
    record = [
        layered_slice.act(0, "bundle-adoption", {"bundle": bundle}),
        layered_slice.act(1, "entity-introduced", {"entity": {
            "schema": "entity.v1", "id": key, "label": key, "kind": stmt,
        }}),
        layered_slice.act(2, "assertion", first),
    ]
    adopted = AdoptedPackage(slice_.package, slice_.members, slice_.schemas)
    preview = preview_supersession(record, adopted, [layered_slice.act(3, "assertion", second)])
    assert [row["finding_id"] for row in preview["supersede"]] == [first["finding"]["id"]]
    assert preview["not_retractable"] == []


def test_a_submission_that_asserts_nothing_is_refused(layers: RuleSlice) -> None:
    with pytest.raises(ValueError, match="asserts no answer"):
        _preview(layers, {demo.NODE: "yes"}, {})
