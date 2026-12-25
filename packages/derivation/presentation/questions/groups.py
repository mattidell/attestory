"""Question groups, statement reasons and the question-reference finish."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any, Callable, Sequence

from packages.derivation.presentation.questions.statement import _StatementQuestions
from packages.derivation.presentation.shared import PresentationModelError, _statement_label
from packages.derivation.presentation.walk import _WalkFrame
from packages.derivation.shapes import is_group_mapping
from packages.kernel.currency import compute_currency
from packages.kernel.facts import fact_id_for, facts_of
from packages.kernel.findings import FindingState


def _selection_reason_order(
    statement_questions: _StatementQuestions | None,
) -> Callable[[tuple[tuple[str, str, str, str], dict[str, Any]]], tuple[Any, ...]]:
    """Label order through v124. From v125, workspace entry order of the statement."""
    if statement_questions is None or not statement_questions.polishes_box7_loss_page():
        return lambda item: (item[1].get("statementLabel", {}).get("statement", ""), item[0][1:], item[0][0])
    entities = statement_questions._state.fact_state.entities
    order = {entity_id: index for index, entity_id in enumerate(entities)}
    missing = len(order)

    def by_entry(item: tuple[tuple[str, str, str, str], dict[str, Any]]) -> tuple[Any, ...]:
        wording, broker, statement, year = item[0]
        return (order.get(statement, missing), statement, broker, year, wording)

    return by_entry


_BOX7_LOSS_QUESTION = "tax.us.2025.f1099b.statement-box7-loss-not-allowed"


def _statement_reasons(
    root: "_WalkFrame",
    paired_rows: Mapping[int, Mapping[str, Any]],
    statement_questions: _StatementQuestions | None,
    input_questions: Mapping[str, str],
    *,
    other_sentences: set[str],
    withholding_reasons_out: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """ADR 0089: one reason per statement for each per-statement question the walk reached.

    A question is labelled only when every blocked row that named it bare
    says which statements it waits on, it was reached no other way, its
    sentence is not also another cause's, and every statement has a current
    recorded label. Identity is the fact id; two statements with one label
    give two reasons. Sorted by label, then fact id.

    From core v125, for the box 7 loss question only, a paired row that
    cannot name statements is skipped when another row of that fact type
    can. If none can, the sentence stays unlabelled.
    """
    out: dict[str, list[dict[str, Any]]] = {}
    if statement_questions is None:
        return out
    rows_by_type: dict[str, list[Mapping[str, Any]]] = {}
    for fact_type, row_id in sorted(root.paired):
        rows_by_type.setdefault(fact_type, []).append(paired_rows[row_id])
    for fact_type, rows in sorted(rows_by_type.items()):
        withholding = statement_questions.is_line25b_withholding(fact_type)
        if withholding and withholding_reasons_out is None:
            continue
        sentence = input_questions.get(fact_type)
        if (sentence is None or fact_type in root.unattributed or fact_type not in root.facts
                or sentence in other_sentences
                or sum(1 for other, text in input_questions.items()
                       if text == sentence and other in root.facts) != 1):
            continue
        targets: dict[str, dict[str, str]] = {}
        origins: dict[str, list[Mapping[str, Any]]] = {}
        skip_unnamed_box7 = (
            fact_type == _BOX7_LOSS_QUESTION and statement_questions.polishes_box7_loss_page()
        )
        for row in rows:
            found = statement_questions.targets(row, fact_type)
            if not found:
                if skip_unnamed_box7:
                    continue
                targets = {}
                break
            targets.update(found)
            for fact_id, _ in found:
                origins.setdefault(fact_id, []).append(row)
        if withholding and len({identity["statement"] for identity in targets.values()}) != len(targets):
            continue
        entries: list[tuple[str, str, dict[str, Any]]] = []
        for fact_id, identity in targets.items():
            statement_label = statement_questions.label(identity)
            if withholding:
                statement_label.pop("lender", None)
            label = statement_label.get("statement")
            if label is None or (withholding and not label.strip()):
                entries = []
                break
            entry: dict[str, Any] = {"sentence": sentence, "statementLabel": statement_label}
            if name := statement_questions.party_label(fact_type, identity, origins[fact_id]):
                entry["statementPayerLabel"] = name
            entries.append((label, fact_id, entry))
        if entries:
            reasons = [entry for _label, _fact_id, entry in sorted(entries, key=lambda item: (item[0], item[1]))]
            if withholding and withholding_reasons_out is not None:
                withholding_reasons_out[sentence] = reasons
            else:
                out[sentence] = reasons
    return out


def _question_group_id(
    fact_type_id: str, fact_type_version: str, keys: Sequence[Mapping[str, str]],
    field_question: str | None = None,
) -> str:
    identity = {
        "factTypeId": fact_type_id,
        "factTypeVersion": fact_type_version,
        "identityKeys": [{"name": item["name"], "value": item["value"]} for item in keys],
    }
    if field_question is not None:
        identity["fieldQuestion"] = field_question
    canonical = json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "question-" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _question_group_catalog(
    resolved_members: Sequence[Mapping[str, Any]],
    state: FindingState,
    *,
    current_finding_ids: frozenset[str] | None,
    authoritative_acts: Sequence[Mapping[str, Any]] | None,
) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    """Build typed question groups from declared producers and current fact identities."""
    fact_map = facts_of(state.fact_state)
    current_ids = current_finding_ids
    if current_ids is None:
        from packages.kernel.currency import compute_currency

        current_ids = compute_currency(state).current_finding_ids
    current_findings: dict[str, list[Mapping[str, Any]]] = {}
    historical_findings: dict[str, list[Mapping[str, Any]]] = {}
    for finding_id, finding in state.findings.items():
        fact_id = finding.get("fact_id")
        if not isinstance(fact_id, str):
            continue
        historical_findings.setdefault(fact_id, []).append(finding)
        if finding_id in current_ids:
            current_findings.setdefault(fact_id, []).append(finding)

    def answer_status(fact_id: str) -> str:
        if current_findings.get(fact_id):
            return "current"
        if historical_findings.get(fact_id):
            return "stale"
        return "unanswered"

    fact_types = state.fact_state.fact_types
    facts_by_type: dict[str, list[Any]] = {}
    for fact in fact_map.values():
        facts_by_type.setdefault(fact.fact_type_id, []).append(fact)

    groups: dict[str, dict[str, Any]] = {}
    by_family: dict[str, list[dict[str, Any]]] = {}
    by_fact_type: dict[str, list[dict[str, Any]]] = {}

    def add_target(
        *,
        fact: Any,
        fact_type_version: str,
        question: str,
        producer: Mapping[str, Any],
        scope: Mapping[str, str],
        family_id: str | None = None,
        fact_type_id: str | None = None,
        field_question: str | None = None,
    ) -> None:
        identity_keys = [{"name": name, "value": value} for name, value in fact.keys]
        expected_fact_id = fact_id_for(fact.fact_type_id, tuple((key["name"], key["value"]) for key in identity_keys))
        if fact.fact_id != expected_fact_id:
            raise PresentationModelError("question target has a noncanonical fact identity")
        group_id = _question_group_id(fact.fact_type_id, fact_type_version, identity_keys, field_question)
        answer_target = {
            "factTypeId": fact.fact_type_id,
            "factTypeVersion": fact_type_version,
            "factId": fact.fact_id,
            "identityKeys": identity_keys,
        }
        statement_label = _statement_label(dict(fact.keys), state)
        if "statement" in statement_label or "lender" in statement_label:
            answer_target["statementLabel"] = statement_label
        group = groups.get(group_id)
        if group is None:
            group = {
                "id": group_id,
                "question": question,
                "answerTarget": answer_target,
                "producers": [],
            }
            groups[group_id] = group
        elif group["question"] != question or group["answerTarget"] != answer_target:
            raise PresentationModelError("question producers disagree for one answer target")
        producer_ref = {
            "schema": str(producer["schema"]),
            "id": str(producer["id"]),
            "version": str(producer["version"]),
        }
        if producer_ref not in group["producers"]:
            group["producers"].append(producer_ref)
            group["producers"].sort(key=lambda item: (item["schema"], item["id"], item["version"]))
        reference = {
            "groupId": group_id,
            "question": question,
            "scope": dict(scope),
            "targetFactId": fact.fact_id,
        }
        if family_id is not None:
            by_family.setdefault(family_id, []).append(reference)
        if fact_type_id is not None:
            by_fact_type.setdefault(fact_type_id, []).append(reference)

    def type_version(fact_type_id: str, pinned_version: Any, *, owner: str) -> str | None:
        fact_type = fact_types.get(fact_type_id)
        if not isinstance(fact_type, Mapping):
            return None
        version = pinned_version if isinstance(pinned_version, str) else fact_type.get("version")
        if not isinstance(version, str) or version != fact_type.get("version"):
            raise PresentationModelError(f"{owner} answer-target version is not current")
        return version

    mappings = [member for member in resolved_members if str(member.get("schema", "")).startswith("source-closure-mapping.")]
    stale_group_families: frozenset[str] = frozenset()
    if authoritative_acts is not None and mappings:
        from packages.derivation.source_authority import stale_group_families as _stale_group_families

        stale_group_families = _stale_group_families(authoritative_acts, mappings)

    for member in resolved_members:
        schema = member.get("schema")
        question = member.get("closure_question") if isinstance(schema, str) and schema.startswith("source-closure-mapping.") else member.get("question")
        if not isinstance(question, str) or not question.strip():
            continue
        producer = {key: member.get(key) for key in ("schema", "id", "version")}
        if not all(isinstance(value, str) and value for value in producer.values()):
            raise PresentationModelError("question producer identity is incomplete")

        if isinstance(schema, str) and schema.startswith("source-closure-mapping."):
            target_ref = member.get("closure_fact_type")
            target_id = target_ref.get("id") if isinstance(target_ref, Mapping) else target_ref
            target_pin_version = target_ref.get("version") if isinstance(target_ref, Mapping) else None
            if not isinstance(target_id, str) or not target_id:
                continue
            version = type_version(target_id, target_pin_version, owner=str(member.get("id")))
            if version is None:
                continue
            candidates = facts_by_type.get(target_id, [])
            if is_group_mapping(member):
                family_rows = member.get("families")
                if not isinstance(family_rows, list):
                    continue
                for fact in candidates:
                    base_status = answer_status(fact.fact_id)
                    for family_row in family_rows:
                        family = family_row.get("family") if isinstance(family_row, Mapping) else None
                        if not isinstance(family, Mapping) or not isinstance(family.get("id"), str):
                            continue
                        family_id = family["id"]
                        scope = {
                            "kind": "family",
                            "id": family_id,
                            "version": str(family.get("version", "")),
                            "status": "stale" if family_id in stale_group_families and base_status == "current" else base_status,
                        }
                        horizon_ids = sorted(
                            horizon_id for chain, horizon_id in state.horizon_state.current_by_chain.items()
                            if chain[0] == family_id and chain[1] == family.get("version")
                        )
                        if len(horizon_ids) == 1:
                            scope["horizonId"] = horizon_ids[0]
                        add_target(
                            fact=fact, fact_type_version=version, question=question,
                            producer=producer, scope=scope, family_id=family_id,
                        )
            else:
                family = member.get("family")
                horizon_key = member.get("closure_horizon_key")
                if not isinstance(family, Mapping) or not isinstance(family.get("id"), str) or not isinstance(family.get("version"), str) or not isinstance(horizon_key, str):
                    continue
                family_id = family["id"]
                for chain, horizon_id in state.horizon_state.current_by_chain.items():
                    if chain[0] != family_id or chain[1] != family["version"]:
                        continue
                    current_fact = next((fact for fact in candidates if dict(fact.keys).get(horizon_key) == horizon_id), None)
                    if current_fact is None:
                        continue
                    status = answer_status(current_fact.fact_id)
                    if status != "current":
                        old_horizons = [
                            old_id for old_id, lifecycle in state.horizon_state.horizons.items()
                            if lifecycle.horizon.get("family") == dict(family)
                            and lifecycle.horizon.get("scope") == dict(chain[2])
                            and lifecycle.status != "current"
                        ]
                        current_keys = dict(current_fact.keys)
                        for old_horizon in old_horizons:
                            old_keys = dict(current_keys)
                            old_keys[horizon_key] = old_horizon
                            old_fact_id = fact_id_for(target_id, tuple((name, old_keys[name]) for name, _ in current_fact.keys))
                            if historical_findings.get(old_fact_id):
                                status = "stale"
                                break
                    scope = {
                        "kind": "family", "id": family_id,
                        "version": family["version"], "horizonId": horizon_id,
                        "status": status,
                    }
                    add_target(
                        fact=current_fact, fact_type_version=version, question=question,
                        producer=producer, scope=scope, family_id=family_id,
                    )
            continue

        fact_type = member.get("fact_type")
        target_id = fact_type.get("id") if isinstance(fact_type, Mapping) else None
        target_pin_version = fact_type.get("version") if isinstance(fact_type, Mapping) else None
        if not isinstance(target_id, str) or not target_id:
            continue
        version = type_version(target_id, target_pin_version, owner=str(member.get("id")))
        if version is None:
            continue
        from packages.tax.sale_recording import is_sale_flag_producer

        field_question = str(producer["id"]) if is_sale_flag_producer(target_id, producer) else None
        for fact in facts_by_type.get(target_id, []):
            scope = {"kind": "fact", "id": fact.fact_id, "status": answer_status(fact.fact_id)}
            add_target(
                fact=fact, fact_type_version=version, question=question,
                producer=producer, scope=scope, fact_type_id=field_question or target_id,
                field_question=field_question,
            )

    for references in (*by_family.values(), *by_fact_type.values()):
        references.sort(key=lambda item: (item["groupId"], json.dumps(item["scope"], sort_keys=True)))
    return groups, by_family, by_fact_type


def _finalize_question_references(
    references: Sequence[Mapping[str, Any]], reasons: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for reference in references:
        group_id = reference.get("groupId")
        question = reference.get("question")
        scope = reference.get("scope")
        if not isinstance(group_id, str) or not isinstance(question, str) or not isinstance(scope, Mapping):
            raise PresentationModelError("invalid question reference from projector")
        target = merged.setdefault(
            group_id,
            {"groupId": group_id, "question": question, "scopes": [], "reasonIndices": set()},
        )
        if target["question"] != question:
            raise PresentationModelError("question reference disagrees with its answer target")
        scope_copy = dict(scope)
        if scope_copy not in target["scopes"]:
            target["scopes"].append(scope_copy)
        indices = reference.get("reasonIndices")
        if isinstance(indices, Sequence) and not isinstance(indices, (str, bytes)):
            for index in indices:
                if (
                    isinstance(index, int)
                    and not isinstance(index, bool)
                    and 0 <= index < len(reasons)
                    and reasons[index].get("sentence") == question
                    # A member's question links no group (ADR 0087), even when
                    # its sentence is the linked question's.
                    and "memberLabel" not in reasons[index]
                ):
                    target["reasonIndices"].add(index)
    result: list[dict[str, Any]] = []
    for group_id, reference in sorted(merged.items()):
        indices = sorted(reference["reasonIndices"])
        if not indices:
            continue
        scopes = sorted(reference["scopes"], key=lambda scope: json.dumps(scope, sort_keys=True))
        result.append({"groupId": group_id, "reasonIndices": indices, "scopes": scopes})
    return result


def _expand_withholding_reasons(
    reasons: Sequence[dict[str, Any]],
    references: Sequence[dict[str, Any]],
    by_sentence: Mapping[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Expand generic reasons after their existing links have been resolved."""
    linked = {index for reference in references for index in reference["reasonIndices"]}
    offsets: dict[int, int] = {}
    expanded: list[dict[str, Any]] = []
    for index, reason in enumerate(reasons):
        offsets[index] = len(expanded)
        additions = by_sentence.get(reason["sentence"]) if set(reason) == {"sentence"} else None
        if not additions or index in linked:
            expanded.append(reason)
        if additions:
            expanded.extend(additions)
    for reference in references:
        reference["reasonIndices"] = [offsets[index] for index in reference["reasonIndices"]]
    return expanded
