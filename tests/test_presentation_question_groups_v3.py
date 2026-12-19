"""Question grouping on the saved projection and the flat reader."""
from __future__ import annotations

import copy
import json
import tempfile
from pathlib import Path
from typing import Any, cast

import pytest

from packages.derivation.live import live_coordinate_run
from packages.derivation.live_workspace import WorkspaceCapability
from packages.derivation.presentation.walk import _reasons_beside
from packages.derivation.presentation_projection import (
    PresentationModelError,
    build_presentation_model,
    project_presentation_v1,
    validate_presentation_model,
)
from packages.derivation.presentation.questions.groups import (
    _finalize_question_references,
    _question_group_catalog,
)
from packages.kernel.facts import EntityLifecycle, KernelState, fact_id_for
from packages.kernel.findings import FindingState
from packages.kernel.horizons import HORIZON_ENTITY_KIND, HorizonState
from tests import evidence_loader
from tests.test_presentation_l2_integration import FIELD as L2_FIELD

ROOT = Path(__file__).resolve().parents[1]
QUESTION = "Did you sell any securities whose basis was not reported to the IRS?"
LINE9_FIELD = "tax.us.2025.schedule-d.line-9"
LINE9_EXPLANATION = (
    "Schedule D line 9, column (h), has no value yet. It waits for your answers about sales "
    "whose basis was not reported to the IRS, or for a recorded long-term sale of that kind "
    "to pass its checks."
)
AUDIT_HARNESS = ROOT / "docs/phases/engine-breadth/milestones/sale-family-audit-evidence/audit_harness.py"


def _demo_fact_type(fact_type_id: str) -> dict[str, Any]:
    return {
        "schema": "fact-type.v1",
        "id": fact_type_id,
        "version": "v1",
        "nature": "determinable",
        "identity_keys": [{"name": "tax-year", "kind": "literal", "values": ["2025"]}],
    }


def test_same_worded_input_questions_keep_distinct_answer_targets() -> None:
    first_type = "demo.answer-target.first"
    second_type = "demo.answer-target.second"
    state = FindingState(fact_state=KernelState(fact_types={
        first_type: _demo_fact_type(first_type),
        second_type: _demo_fact_type(second_type),
    }))
    producers = [
        {
            "schema": "input-question.v1",
            "id": "demo.input-question.first",
            "version": "v1",
            "fact_type": {"id": first_type, "version": "v1"},
            "question": QUESTION,
        },
        {
            "schema": "input-question.v1",
            "id": "demo.input-question.second",
            "version": "v1",
            "fact_type": {"id": second_type, "version": "v1"},
            "question": QUESTION,
        },
    ]

    groups, _by_family, _by_fact_type = _question_group_catalog(
        producers, state, current_finding_ids=frozenset(), authoritative_acts=(),
    )

    assert len(groups) == 2
    [first, second] = groups.values()
    assert first["question"] == second["question"] == QUESTION
    assert first["id"] != second["id"]
    assert first["answerTarget"]["factId"] != second["answerTarget"]["factId"]


def test_projection_links_only_the_exact_missing_statement_target() -> None:
    fact_type_id = "demo.statement-scoped-question"
    first_statement = "demo.statement.first"
    second_statement = "demo.statement.second"
    statement_kind = "demo.statement"
    fact_type = {
        "schema": "fact-type.v1",
        "id": fact_type_id,
        "version": "v1",
        "nature": "determinable",
        "identity_keys": [
            {"name": "statement", "kind": "entity", "entity_kind": statement_kind},
            {"name": "tax-year", "kind": "literal", "values": ["2025"]},
        ],
        "value_schema": {"type": "string"},
    }
    fact_state = KernelState(
        fact_types={fact_type_id: fact_type},
        entities={
            statement_id: EntityLifecycle(
                entity={
                    "schema": "entity.v1",
                    "id": statement_id,
                    "kind": statement_kind,
                    "label": label,
                },
                status="current",
            )
            for statement_id, label in (
                (first_statement, "Demo statement one"),
                (second_statement, "Demo statement two"),
            )
        },
    )
    first_fact_id = fact_id_for(fact_type_id, (("statement", first_statement), ("tax-year", "2025")))
    second_fact_id = fact_id_for(fact_type_id, (("statement", second_statement), ("tax-year", "2025")))
    current_finding_id = "demo.finding.current-statement-answer"
    state = FindingState(
        fact_state=fact_state,
        findings={current_finding_id: {
            "schema": "finding.v1",
            "id": current_finding_id,
            "fact_id": first_fact_id,
            "value": "yes",
            "basis": "attested",
            "evidence_ids": [],
        }},
    )
    field = copy.deepcopy(L2_FIELD)
    field.update(id="demo.field.statement-question", binds_symbol="demo.symbol.statement-question")
    rule = {
        "schema": "rule-artifact.v1",
        "id": "demo.rule.statement-question",
        "publishes": "demo.symbol.statement-question",
    }
    question = {
        "schema": "input-question.v1",
        "id": "demo.input-question.statement-scoped",
        "version": "v1",
        "fact_type": {"id": fact_type_id, "version": "v1"},
        "question": QUESTION,
    }
    model = build_presentation_model(
        run_id="demo.statement-question-target",
        resolved_members=[field, rule, question],
        state=state,
        publications=[],
        dispositions=[{
            "artifact_id": rule["id"],
            "disposition": "blocked",
            "symbol": rule["publishes"],
            "code": "DEPENDENCY_ABSENT",
            "missing": [second_fact_id],
            "pins": [],
        }],
        current_finding_ids=frozenset({current_finding_id}),
    )

    [group] = model["questionGroups"]
    assert group["answerTarget"]["factId"] == second_fact_id
    assert group["answerTarget"]["statementLabel"] == {
        "statement": "Demo statement two",
        "taxYear": "2025",
    }
    section = model["sections"][0]
    [reference] = section["resolved"]["questionRefs"]
    assert reference["groupId"] == group["id"]
    assert reference["scopes"] == [{"kind": "fact", "id": second_fact_id, "status": "unanswered"}]
    assert first_fact_id not in {candidate["answerTarget"]["factId"] for candidate in model["questionGroups"]}

    type_only_model = build_presentation_model(
        run_id="demo.statement-question-type-only",
        resolved_members=[field, rule, question],
        state=state,
        publications=[],
        dispositions=[{
            "artifact_id": rule["id"],
            "disposition": "blocked",
            "symbol": rule["publishes"],
            "code": "DEPENDENCY_ABSENT",
            "missing": ["demo.binding.unscoped-answer"],
            "pins": [],
        }],
        symbol_fact_types={"demo.binding.unscoped-answer": fact_type_id},
        current_finding_ids=frozenset({current_finding_id}),
    )
    type_only_section = type_only_model["sections"][0]
    assert type_only_section["resolved"]["reasons"] == [{"sentence": QUESTION}]
    assert "questionRefs" not in type_only_section["resolved"]
    assert type_only_model["questionGroups"] == []

    single_target_state = FindingState(fact_state=KernelState(
        fact_types={fact_type_id: fact_type},
        entities={second_statement: fact_state.entities[second_statement]},
    ))
    single_target_model = build_presentation_model(
        run_id="demo.statement-question-single-target",
        resolved_members=[field, rule, question],
        state=single_target_state,
        publications=[],
        dispositions=[{
            "artifact_id": rule["id"],
            "disposition": "blocked",
            "symbol": rule["publishes"],
            "code": "DEPENDENCY_ABSENT",
            "missing": ["demo.binding.unscoped-answer"],
            "pins": [],
        }],
        symbol_fact_types={"demo.binding.unscoped-answer": fact_type_id},
        current_finding_ids=frozenset(),
    )
    [single_target_group] = single_target_model["questionGroups"]
    assert single_target_group["answerTarget"]["factId"] == second_fact_id
    assert single_target_group["answerTarget"]["statementLabel"]["statement"] == "Demo statement two"


def test_projection_suppresses_family_link_when_horizon_target_is_ambiguous() -> None:
    family_id = "demo.family.multi-scope"
    closure_type_id = "demo.family.multi-scope-closure"
    first_horizon = "demo.horizon.primary"
    second_horizon = "demo.horizon.secondary"
    first_scope = (("subject", "demo.primary"), ("tax-year", "2025"))
    second_scope = (("subject", "demo.secondary"), ("tax-year", "2025"))
    fact_type = {
        "schema": "fact-type.v1",
        "id": closure_type_id,
        "version": "v1",
        "nature": "determinable",
        "identity_keys": [
            {"name": "family-horizon", "kind": "entity", "entity_kind": HORIZON_ENTITY_KIND},
            {"name": "tax-year", "kind": "literal", "values": ["2025"]},
        ],
        "value_schema": {"type": "boolean"},
    }
    fact_state = KernelState(
        fact_types={closure_type_id: fact_type},
        entities={
            horizon_id: EntityLifecycle(
                entity={"schema": "entity.v1", "id": horizon_id, "kind": HORIZON_ENTITY_KIND},
                status="current",
            )
            for horizon_id in (first_horizon, second_horizon)
        },
    )
    state = FindingState(
        fact_state=fact_state,
        horizon_state=HorizonState(current_by_chain={
            (family_id, "v1", first_scope): first_horizon,
            (family_id, "v1", second_scope): second_horizon,
        }),
    )
    field = copy.deepcopy(L2_FIELD)
    field.update(id="demo.field.multi-scope-family", binds_symbol="demo.symbol.multi-scope-family")
    rule = {
        "schema": "rule-artifact.v1",
        "id": "demo.rule.multi-scope-family",
        "publishes": "demo.symbol.multi-scope-family",
    }
    mapping = {
        "schema": "source-closure-mapping.v1",
        "id": "demo.closure-mapping.multi-scope-family",
        "version": "v1",
        "closure_fact_type": {"id": closure_type_id, "version": "v1"},
        "closure_question": QUESTION,
        "families": [{"family": {"id": family_id, "version": "v1"}}],
    }
    model = build_presentation_model(
        run_id="demo.family-multiple-scope-targets",
        resolved_members=[field, rule, mapping],
        state=state,
        publications=[],
        dispositions=[{
            "artifact_id": rule["id"],
            "disposition": "blocked",
            "symbol": rule["publishes"],
            "code": "SOURCE_SET_UNCLOSED",
            "missing": [family_id],
            "pins": [],
        }],
        current_finding_ids=frozenset(),
    )

    section = model["sections"][0]
    assert section["resolved"]["reasons"] == [{"sentence": QUESTION}]
    assert "questionRefs" not in section["resolved"]
    assert model["questionGroups"] == []


def test_duplicate_selection_sentences_do_not_receive_closure_group_links() -> None:
    selected_reasons = [
        {"sentence": QUESTION, "factId": "demo.answer.first", "statementLabel": {"statement": "First demo statement"}},
        {"sentence": QUESTION, "factId": "demo.answer.second", "statementLabel": {"statement": "Second demo statement"}},
    ]
    merged, closure_indices = _reasons_beside(selected_reasons, [{"sentence": QUESTION}])
    references = [{
        "groupId": "question-demo",
        "question": QUESTION,
        "reasonIndices": closure_indices[QUESTION],
        "scope": {"kind": "fact", "id": "demo.answer.first", "status": "unanswered"},
    }]

    assert merged == selected_reasons
    assert closure_indices[QUESTION] == []
    assert _finalize_question_references(references, merged) == []


@pytest.fixture(scope="module")
def saved_model() -> dict[str, Any]:
    """Capture a synthetic late-sale return through the current coordinator.

    The filer answered yes to the noncovered-sale question, then recorded a long-term
    noncovered sale, so the answer is stale and asks to be confirmed again. Built with the
    sale audit harness on the current core (v1); the v99 return came from the v79 sale world,
    whose per-amount families core v110 removed.
    """
    h = evidence_loader.load(AUDIT_HARNESS, "qg_v3_audit_harness")
    acts = h.opened()
    acts = h.answer(acts, **h.honest({"noncovered"}, loss=False, new_questions=True))
    acts = h.renumber(h.sale(acts, "noncovered", "lt", proceeds=5000.0, basis=3000.0, tag="late"))
    run_id = "demo.track2.question-groups"
    core = h.CURRENT
    finished = h._handover(
        h._finish(
            copy.deepcopy(acts),
            package_path=core.package_path,
            package_version=core.version,
            release_path=core.release_path,
            release_version=core.release_version,
            note=run_id,
        ),
        surface=core.surface(),
        reconfirm=True,
    )

    with tempfile.TemporaryDirectory(prefix="question-groups-v3-") as tmp:
        capability = WorkspaceCapability(Path(tmp) / "L")
        outcome = live_coordinate_run(
            capability,
            repo_root=ROOT,
            authoritative_acts=finished,
            workspace_revision=len(finished),
            run_scope={"jurisdiction": "us", "year": "2025"},
            scope_user=h.ccr.USER,
            request={"schema": "run-request.v1"},
            run_id=run_id,
            governance_pins=[],
            surface=core.surface(),
            output_name="out.json",
        )
        assert outcome.refusal is None, outcome.refusal
        assert outcome.presentation_path is not None
        assert outcome.output_path is not None
        model = cast(dict[str, Any], json.loads(outcome.presentation_path.read_text("utf-8")))
    validate_presentation_model(model)
    return model


@pytest.mark.live
def test_saved_model_groups_the_shared_answer_and_keeps_the_line_sentence(
    saved_model: dict[str, Any],
) -> None:
    model = saved_model
    assert model["schema"] == "presentation-model.v1"
    groups = model["questionGroups"]
    assert len(groups) == 1
    group = groups[0]
    assert group["question"] == QUESTION
    assert {producer["schema"] for producer in group["producers"]} == {
        "input-question.v1", "source-closure-mapping.v1",
    }
    assert group["answerTarget"]["factId"] == (
        "tax.us.2025.f1099b.noncovered-sold.source-closure|tax-year=2025"
    )

    line9 = next(section for section in model["sections"] if section["field"]["id"] == LINE9_FIELD)
    resolved = line9["resolved"]
    # Line 9's own sentence is its field's blocked text, which the page draws beside the
    # question; the question is the one reason.
    assert resolved["reasons"] == [{"sentence": QUESTION}]
    assert line9["field"]["dispositions"]["blocked"]["explain"] == LINE9_EXPLANATION
    [line9_ref] = resolved["questionRefs"]
    assert line9_ref["groupId"] == group["id"]
    assert line9_ref["reasonIndices"] == [0]
    assert {scope["status"] for scope in line9_ref["scopes"]} == {"stale"}

    projected = project_presentation_v1(model)
    assert projected["schema"] == "presentation-model.flat"
    assert "questionGroups" not in projected
    assert all("questionRefs" not in section["resolved"] for section in projected["sections"])
    projected_line9 = next(section for section in projected["sections"] if section["field"]["id"] == LINE9_FIELD)
    assert projected_line9["resolved"]["reasons"] == resolved["reasons"]
    validate_presentation_model(projected)


@pytest.mark.live
@pytest.mark.parametrize("label", [
    {"memberLabel": "Demo Sam", "memberOrdinal": 2},
    {"statementLabel": {"statement": "Demo statement", "taxYear": "2025"},
     "statementPayerLabel": "Demo Payer"},
])
def test_saved_fact_question_cannot_link_to_equal_text_display_reason(
    saved_model: dict[str, Any], label: dict[str, Any],
) -> None:
    model = copy.deepcopy(saved_model)
    resolved = next(section["resolved"] for section in model["sections"] if section["resolved"].get("questionRefs"))
    reference = resolved["questionRefs"][0]
    original_index = reference["reasonIndices"][0]
    display_index = len(resolved["reasons"])
    resolved["reasons"].append({
        "sentence": resolved["reasons"][original_index]["sentence"],
        **label,
    })
    validate_presentation_model(model)
    reference["reasonIndices"] = [display_index]
    with pytest.raises(PresentationModelError, match="reasonIndices"):
        validate_presentation_model(model)
