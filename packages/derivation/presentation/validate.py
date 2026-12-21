"""Presentation-model structural validation and v1 flat projection."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import InvalidOperation
from typing import Any

from packages.derivation.explanation_graph import validate_graph, validate_output_schema
from packages.derivation.presentation.legacy_validate import _validate_legacy_presentation_model
from packages.derivation.presentation.questions.groups import _question_group_id
from packages.derivation.presentation.shared import (
    LEGACY_PRESENTATION_MODEL_VERSION,
    PRESENTATION_MODEL_VERSION,
    PresentationModelError,
    _CATEGORICAL_DISPOSITIONS,
    _NUMERIC_DISPOSITIONS,
    _require_keys,
)
from packages.derivation.presentation.topics.f1099b import _f8949_pinned_parts
from packages.derivation.presentation.validate_parts import (
    _validate_assumed_closures,
    _validate_assumption_tree,
)
from packages.kernel.facts import fact_id_for


def project_presentation_v1(model: Mapping[str, Any]) -> dict[str, Any]:
    """Return the named historical view without inventing graph data."""
    validate_presentation_model(model)
    result = dict(model)
    if result["schema"] == PRESENTATION_MODEL_VERSION:
        result.pop("explanationGraph")
        result.pop("sectionRoots")
        result.pop("dispositionNodes")
        if result["schema"] == PRESENTATION_MODEL_VERSION:
            result.pop("questionGroups")
            result.pop("assumptionTree", None)
            projected_sections = []
            for section in result["sections"]:
                row = dict(section)
                resolved = dict(row["resolved"])
                resolved.pop("questionRefs", None)
                resolved.pop("assumedClosures", None)
                row["resolved"] = resolved
                projected_sections.append(row)
            result["sections"] = projected_sections
        result["schema"] = LEGACY_PRESENTATION_MODEL_VERSION
    return result


def _validate_question_groups(model: Mapping[str, Any]) -> None:
    from packages.tax.sale_recording import is_sale_flag_producer
    groups = model.get("questionGroups")
    if not isinstance(groups, list):
        raise PresentationModelError("$.questionGroups: expected a list")
    by_id: dict[str, Mapping[str, Any]] = {}
    by_target: set[tuple[str, str, str, str | None]] = set()
    for index, group in enumerate(groups):
        path = f"$.questionGroups[{index}]"
        _require_keys(group, frozenset({"id", "question", "answerTarget", "producers"}), frozenset(), path)
        if not isinstance(group["id"], str) or not group["id"] or group["id"] in by_id:
            raise PresentationModelError(f"{path}.id: expected unique non-empty string")
        if not isinstance(group["question"], str) or not group["question"].strip():
            raise PresentationModelError(f"{path}.question: expected non-empty string")
        target = group["answerTarget"]
        tp = f"{path}.answerTarget"
        _require_keys(
            target,
            frozenset({"factTypeId", "factTypeVersion", "factId", "identityKeys"}),
            frozenset({"statementLabel"}),
            tp,
        )
        for key in ("factTypeId", "factTypeVersion", "factId"):
            if not isinstance(target[key], str) or not target[key]:
                raise PresentationModelError(f"{tp}.{key}: expected non-empty string")
        keys = target["identityKeys"]
        if not isinstance(keys, list) or not keys:
            raise PresentationModelError(f"{tp}.identityKeys: expected a non-empty list")
        key_names: set[str] = set()
        identity: list[tuple[str, str]] = []
        for key_index, key in enumerate(keys):
            kp = f"{tp}.identityKeys[{key_index}]"
            _require_keys(key, frozenset({"name", "value"}), frozenset(), kp)
            name, value = key["name"], key["value"]
            if not isinstance(name, str) or not name or name in key_names:
                raise PresentationModelError(f"{kp}.name: expected a unique non-empty string")
            if not isinstance(value, str) or not value:
                raise PresentationModelError(f"{kp}.value: expected non-empty string")
            key_names.add(name)
            identity.append((name, value))
        statement_label = target.get("statementLabel")
        if statement_label is not None:
            label_path = f"{tp}.statementLabel"
            _require_keys(
                statement_label,
                frozenset(),
                frozenset({"lender", "statement", "taxYear"}),
                label_path,
            )
            if (
                not isinstance(statement_label, Mapping)
                or not (statement_label.get("statement") or statement_label.get("lender"))
                or any(not isinstance(value, str) or not value for value in statement_label.values())
            ):
                raise PresentationModelError(f"{label_path}: expected safe statement labels")
        try:
            canonical_fact_id = fact_id_for(target["factTypeId"], tuple(identity))
        except (TypeError, ValueError) as exc:
            raise PresentationModelError(f"{tp}: malformed identity keys") from exc
        if target["factId"] != canonical_fact_id:
            raise PresentationModelError(f"{tp}.factId: does not match its identity keys")
        producers = group["producers"]
        if not isinstance(producers, list) or not producers:
            raise PresentationModelError(f"{path}.producers: expected a non-empty list")
        seen_producers: set[tuple[str, str, str]] = set()
        for producer_index, producer in enumerate(producers):
            pp = f"{path}.producers[{producer_index}]"
            _require_keys(producer, frozenset({"schema", "id", "version"}), frozenset(), pp)
            if any(not isinstance(producer[key], str) or not producer[key] for key in ("schema", "id", "version")):
                raise PresentationModelError(f"{pp}: expected non-empty producer identity strings")
            producer_key = (producer["schema"], producer["id"], producer["version"])
            if producer_key in seen_producers:
                raise PresentationModelError(f"{pp}: duplicate producer reference")
            seen_producers.add(producer_key)
        flag_producers = [pin for pin in producers if is_sale_flag_producer(target["factTypeId"], pin)]
        if flag_producers and len(producers) != 1:
            raise PresentationModelError(f"{path}.producers: conflicting sale field producers")
        field_question = flag_producers[0]["id"] if flag_producers else None
        expected_id = _question_group_id(target["factTypeId"], target["factTypeVersion"], keys, field_question)
        if group["id"] != expected_id:
            raise PresentationModelError(f"{path}.id: does not match answer target")
        target_key = (target["factTypeId"], target["factTypeVersion"], target["factId"], field_question)
        if target_key in by_target:
            raise PresentationModelError(f"{path}.answerTarget: duplicate group for answer target")
        by_target.add(target_key)
        by_id[group["id"]] = group

    referenced_groups: set[str] = set()
    for section_index, section in enumerate(model.get("sections", [])):
        if not isinstance(section, Mapping) or not isinstance(section.get("resolved"), Mapping):
            continue
        resolved = section["resolved"]
        if "assumedClosures" in resolved:
            if resolved.get("disposition") not in _NUMERIC_DISPOSITIONS | _CATEGORICAL_DISPOSITIONS:
                raise PresentationModelError(
                    f"$.sections[{section_index}].resolved.assumedClosures: only a published line assumes"
                )
            _validate_assumed_closures(resolved, f"$.sections[{section_index}].resolved")
        refs = resolved.get("questionRefs")
        if refs is None:
            continue
        rp = f"$.sections[{section_index}].resolved.questionRefs"
        if resolved.get("disposition") != "blocked" or not isinstance(refs, list) or not refs:
            raise PresentationModelError(f"{rp}: expected non-empty references on a blocked row")
        reasons = resolved.get("reasons")
        if not isinstance(reasons, list) or not reasons:
            raise PresentationModelError(f"{rp}: linked reasons are missing")
        row_group_ids: set[str] = set()
        for reference_index, reference in enumerate(refs):
            p = f"{rp}[{reference_index}]"
            _require_keys(reference, frozenset({"groupId", "reasonIndices", "scopes"}), frozenset(), p)
            group_id = reference["groupId"]
            group = by_id.get(group_id) if isinstance(group_id, str) else None
            if group is None or group_id in row_group_ids:
                raise PresentationModelError(f"{p}.groupId: unknown or duplicate group reference")
            row_group_ids.add(group_id)
            referenced_groups.add(group_id)
            indices = reference["reasonIndices"]
            if not isinstance(indices, list) or not indices:
                raise PresentationModelError(f"{p}.reasonIndices: expected a non-empty list")
            seen_indices: set[int] = set()
            for reason_index in indices:
                if not isinstance(reason_index, int) or isinstance(reason_index, bool) or reason_index < 0 or reason_index >= len(reasons) or reason_index in seen_indices:
                    raise PresentationModelError(f"{p}.reasonIndices: invalid reason index")
                reason = reasons[reason_index]
                if not isinstance(reason, Mapping) or reason.get("sentence") != group["question"]:
                    raise PresentationModelError(f"{p}.reasonIndices: linked reason differs from question")
                if "memberLabel" in reason:
                    raise PresentationModelError(f"{p}.reasonIndices: member reasons cannot link to a question group")
                if "saleLabel" in reason:
                    raise PresentationModelError(f"{p}.reasonIndices: sale names cannot link to a question group")
                if "statementPayerLabel" in reason:
                    raise PresentationModelError(f"{p}.reasonIndices: payer-labelled reasons cannot link to a question group")
                if "box7LossGroup" in reason:
                    raise PresentationModelError(
                        f"{p}.reasonIndices: grouped loss reasons cannot link to a question group"
                    )
                seen_indices.add(reason_index)
            scopes = reference["scopes"]
            if not isinstance(scopes, list) or not scopes:
                raise PresentationModelError(f"{p}.scopes: expected a non-empty list")
            seen_scopes: set[tuple[str, str, str, str]] = set()
            for scope_index, scope in enumerate(scopes):
                sp = f"{p}.scopes[{scope_index}]"
                if not isinstance(scope, Mapping):
                    raise PresentationModelError(f"{sp}: expected an object")
                kind = scope.get("kind")
                expected = {"kind", "id", "status"} if kind == "fact" else {"kind", "id", "version", "status"}
                optional = {"horizonId"} if kind == "family" else set()
                _require_keys(scope, frozenset(expected), frozenset(optional), sp)
                if not isinstance(scope["id"], str) or not scope["id"]:
                    raise PresentationModelError(f"{sp}.id: expected non-empty string")
                if kind == "family" and (not isinstance(scope["version"], str) or not scope["version"]):
                    raise PresentationModelError(f"{sp}.version: expected non-empty string")
                if "horizonId" in scope and (not isinstance(scope["horizonId"], str) or not scope["horizonId"]):
                    raise PresentationModelError(f"{sp}.horizonId: expected non-empty string")
                if kind not in {"family", "fact"} or scope["status"] not in {"current", "stale", "unanswered"}:
                    raise PresentationModelError(f"{sp}: invalid scope kind or status")
                if kind == "fact" and scope["id"] != group["answerTarget"]["factId"]:
                    raise PresentationModelError(f"{sp}.id: fact scope differs from answer target")
                scope_key = (str(kind), str(scope["id"]), str(scope.get("version", "")), str(scope.get("horizonId", "")))
                if scope_key in seen_scopes:
                    raise PresentationModelError(f"{sp}: duplicate scope")
                seen_scopes.add(scope_key)
    if referenced_groups != set(by_id):
        raise PresentationModelError("$.questionGroups: every group must be linked from a row")


def validate_presentation_model(model: Mapping[str, Any]) -> None:
    """Strict structural validation: unknown keys and invalid combinations reject."""
    if model.get("schema") == PRESENTATION_MODEL_VERSION:
        schema_name = str(model["schema"])
        if "explanationGraph" not in model or "sectionRoots" not in model or "dispositionNodes" not in model:
            raise PresentationModelError("missing shared explanation")
        try:
            validate_output_schema(schema_name, model)
            if schema_name == PRESENTATION_MODEL_VERSION:
                _validate_question_groups(model)
                _validate_assumption_tree(model)
            graph = model["explanationGraph"]
            validate_graph(graph)
            pinned_parts = _f8949_pinned_parts(model, graph) if schema_name == PRESENTATION_MODEL_VERSION else None
            if graph["run_id"] != model["runId"]:
                raise ValueError("explanation run mismatch")
            roots = model["sectionRoots"]
            if not isinstance(roots, dict) or set(roots) != {section["id"] for section in model["sections"]}:
                raise ValueError("section roots do not match sections")
            for section in model["sections"]:
                item = roots[section["id"]]
                if section["resolved"]["disposition"] in _NUMERIC_DISPOSITIONS | _CATEGORICAL_DISPOSITIONS:
                    if set(item) != {"kind", "root"} or item["kind"] != "published" or not isinstance(item["root"], int) or isinstance(item["root"], bool) or not 0 <= item["root"] < len(graph["roots"]):
                        raise ValueError("invalid section root")
                    root = graph["roots"][item["root"]]
                    if root.get("authorization") != model.get("authorization"):
                        raise ValueError("section authorization mismatch")
                    target = root["target"]
                    node = graph["nodes"][target]
                    finding = section["resolved"]["act"]["finding"]
                    if section["resolved"]["act"].get("run_id") != model["runId"]:
                        raise ValueError("section run mismatch")
                    if node["kind"] != "derived" or any(node[key] != finding.get(source) for key, source in (("id", "id"), ("version", "version"), ("symbol", "symbol"), ("value", "value"))):
                        raise ValueError("section root finding mismatch")
                    pins = sorted(finding["pins"], key=lambda pin: (pin["role"], pin["id"]))
                    if [edge["pin"] for edge in node["edges"]] != pins:
                        raise ValueError("section root pins mismatch")
                    producers = [pin for pin in finding["pins"] if pin["role"] in {"computation", "applicability", "field-mapping", "cross-form-bridge"}]
                    if node["produced_by"] != (producers[-1] if producers else None):
                        raise ValueError("section producer mismatch")
                elif set(item) != {"kind", "root"} or item["kind"] != "disposition":
                    raise ValueError("invalid disposition root")
                else:
                    entry = model["dispositionNodes"][item["root"]]
                    records = entry["records"]
                    if not isinstance(records, list) or not records or not all(isinstance(row, dict) and row.get("disposition") == ("inapplicable" if section["resolved"]["disposition"] == "guard_inapplicable" else section["resolved"]["disposition"]) for row in records):
                        raise ValueError("section disposition mismatch")
                    if entry["symbol"] != section["field"]["binds_symbol"]:
                        raise ValueError("section disposition symbol mismatch")
            disposition_nodes = model["dispositionNodes"]
            if not isinstance(disposition_nodes, dict):
                raise ValueError("invalid disposition table")
            active: set[str] = set()
            done: set[str] = set()
            def check_disposition(key: str) -> None:
                if key in active:
                    raise ValueError("cyclic disposition explanation")
                if key in done:
                    return
                entry = disposition_nodes[key]
                if not isinstance(entry, dict) or not {"symbol", "records", "children"} <= set(entry) or set(entry) - {"symbol", "records", "children", "findingRoot"} or entry.get("symbol") != key or not isinstance(entry.get("children"), list) or not isinstance(entry["records"], list) or not all(isinstance(row, dict) for row in entry["records"]):
                    raise ValueError("invalid disposition node")
                if "findingRoot" in entry:
                    if entry["findingRoot"] not in graph["nodes"] or graph["nodes"][entry["findingRoot"]]["kind"] != "derived" or len(entry["records"]) != 1 or entry["records"][0].get("disposition") != "published" or entry["records"][0].get("finding_id") != graph["nodes"][entry["findingRoot"]]["id"]:
                        raise ValueError("invalid disposition predecessor")
                elif any(row.get("disposition") == "published" for row in entry["records"]):
                    raise ValueError("missing disposition predecessor")
                active.add(key)
                for child in entry["children"]:
                    check_disposition(child)
                active.remove(key)
                done.add(key)
            for key in disposition_nodes:
                check_disposition(key)
        except (AttributeError, InvalidOperation, KeyError, OSError, OverflowError, TypeError, ValueError) as exc:
            raise PresentationModelError("invalid shared explanation") from exc
        legacy = dict(model)
        legacy.pop("explanationGraph")
        legacy.pop("sectionRoots")
        legacy.pop("dispositionNodes")
        if schema_name == PRESENTATION_MODEL_VERSION:
            legacy.pop("questionGroups")
            legacy.pop("assumptionTree", None)
            legacy_sections = []
            for section in legacy["sections"]:
                row = dict(section)
                resolved = dict(row["resolved"])
                resolved.pop("questionRefs", None)
                resolved.pop("assumedClosures", None)
                row["resolved"] = resolved
                legacy_sections.append(row)
            legacy["sections"] = legacy_sections
        legacy["schema"] = LEGACY_PRESENTATION_MODEL_VERSION
        _validate_legacy_presentation_model(legacy, pinned_parts=pinned_parts)
        return
    _validate_legacy_presentation_model(model)
