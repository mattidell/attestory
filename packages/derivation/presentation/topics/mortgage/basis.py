"""The recorded answers behind a Form 1098 line 8a reason."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Sequence

from packages.derivation.presentation.shared import PresentationModelError, _DEPENDENCY_ROLES
from packages.derivation.presentation.topics.mortgage.constants import (
    _MORTGAGE_ANSWER_PREFIX,
    _MORTGAGE_BOX1_FACT_TYPE,
    _MORTGAGE_REASON_SYMBOL,
)
from packages.kernel.findings import FindingState


def _mortgage_basis_answers(
    finding: Mapping[str, Any], *, publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState, fact_map: Mapping[str, Any],
    resolved_members: Sequence[Mapping[str, Any]], reason_rule: Mapping[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    from packages.kernel.currency import compute_currency

    current = compute_currency(state).current_finding_ids
    groups: dict[str, dict[tuple[str, str], dict[str, Any]]] = {
        "sourceDocuments": {}, "personAnswers": {}, "declaredDefaults": {},
    }
    def mappings(value: Any) -> list[Mapping[str, Any]]:
        found: list[Mapping[str, Any]] = []
        if isinstance(value, Mapping):
            found.append(value)
            for nested in value.values():
                found.extend(mappings(nested))
        elif isinstance(value, list):
            for nested in value:
                found.extend(mappings(nested))
        return found

    # A reason rule can contain branches for other mortgage answers that were
    # not selected for this particular finding. Resolve reader labels only
    # for answer types actually present in this finding's saved support chain;
    # otherwise an unrelated dormant branch would make a legacy singleton
    # projection fail despite the published conclusion having no such input.
    reached_answer_types: set[str] = set()
    support_rule_members: dict[tuple[str, str], Mapping[str, Any]] = {}
    pending_support = [str(finding.get("id"))]
    visited_support: set[str] = set()
    while pending_support:
        pub_id = pending_support.pop()
        if pub_id in visited_support:
            continue
        visited_support.add(pub_id)
        publication = publications_by_id.get(pub_id)
        if publication is None:
            continue
        for pin in publication.get("pins", []) or []:
            if not isinstance(pin, Mapping):
                continue
            if pin.get("role") == "computation":
                rule_id, rule_version = pin.get("id"), pin.get("version")
                matches = [member for member in resolved_members
                           if member.get("id") == rule_id and member.get("version") == rule_version
                           and "publishes" in member]
                if (not matches and rule_id == reason_rule.get("id")
                        and rule_version == reason_rule.get("version")):
                    matches = [reason_rule]
                if len(matches) != 1:
                    raise PresentationModelError("mortgage support chain lacks one exact producing rule")
                assert isinstance(rule_id, str) and isinstance(rule_version, str)
                support_rule_members[(rule_id, rule_version)] = matches[0]
                continue
            if pin.get("role") not in _DEPENDENCY_ROLES:
                continue
            child_id = pin.get("id")
            if not isinstance(child_id, str):
                continue
            if child_id in publications_by_id:
                pending_support.append(child_id)
            elif child_id in current:
                source = state.findings.get(child_id)
                fact = fact_map.get(str(source.get("fact_id"))) if source is not None else None
                if fact is not None:
                    reached_answer_types.add(fact.fact_type_id)

    selected_versions: dict[str, str] = {}
    for support_rule in support_rule_members.values():
        refs = [node.get("fact_type") for node in mappings(support_rule.get("value"))
                if node.get("op") == "category_literal"]
        joined = support_rule.get("joined")
        if isinstance(joined, Mapping):
            refs.append(joined)
        for ref in refs:
            if not isinstance(ref, Mapping):
                continue
            fact_type_id, version = ref.get("id"), ref.get("version")
            if (not isinstance(fact_type_id, str) or fact_type_id not in reached_answer_types
                    or not fact_type_id.startswith(_MORTGAGE_ANSWER_PREFIX)
                    or fact_type_id == _MORTGAGE_REASON_SYMBOL):
                continue
            if not isinstance(version, str) or not version:
                raise PresentationModelError(f"mortgage answer type {fact_type_id!r} lacks an exact version")
            prior = selected_versions.get(fact_type_id)
            if prior is not None and prior != version:
                raise PresentationModelError(f"mortgage rule selects conflicting versions of {fact_type_id!r}")
            selected_versions[fact_type_id] = version

    exact_types: dict[str, Mapping[str, Any]] = {}

    def resolved_type_candidates(fact_type_id: str) -> list[Mapping[str, Any]]:
        candidates: list[Mapping[str, Any]] = []
        for member in resolved_members:
            if member.get("id") == fact_type_id and "value_schema" in member:
                candidates.append(member)
            if str(member.get("schema", "")).startswith("bundle."):
                candidates.extend(row for row in member.get("fact_types", [])
                                  if isinstance(row, Mapping) and row.get("id") == fact_type_id)
        # Identical repeated declarations are one exact resolved definition.
        unique: dict[tuple[str, str], Mapping[str, Any]] = {}
        for candidate in candidates:
            version = candidate.get("version")
            if isinstance(version, str):
                key = (fact_type_id, version)
                prior = unique.get(key)
                if prior is not None and prior != candidate:
                    raise PresentationModelError(
                        f"mortgage source type {fact_type_id}@{version} has conflicting resolved definitions"
                    )
                unique[key] = candidate
        return list(unique.values())

    for fact_type_id, version in selected_versions.items():
        candidates = [row for row in resolved_type_candidates(fact_type_id)
                      if row.get("version") == version]
        if len(candidates) != 1:
            raise PresentationModelError(
                f"mortgage answer type {fact_type_id}@{version} is not uniquely resolved from the selected rule"
            )
        exact_types[fact_type_id] = candidates[0]

    def response_label(fact_type_id: str, value: Any) -> str | None:
        declaration = exact_types.get(fact_type_id)
        value_schema = declaration.get("value_schema") if isinstance(declaration, Mapping) else None
        descriptions = value_schema.get("oneOf") if isinstance(value_schema, Mapping) else None
        return next((row.get("description") for row in descriptions or []
                     if isinstance(row, Mapping) and row.get("const") == value
                     and isinstance(row.get("description"), str)), None)
    pending = [str(finding.get("id"))]
    visited: set[str] = set()
    while pending:
        pub_id = pending.pop()
        if pub_id in visited:
            continue
        visited.add(pub_id)
        publication = publications_by_id.get(pub_id)
        if publication is None:
            continue
        pins = publication.get("pins", []) or []
        default_info = publication.get("resolved_input")
        is_default = isinstance(default_info, Mapping) and default_info.get("origin") == "declared_default"
        for pin in pins:
            if isinstance(pin, Mapping) and pin.get("role") in _DEPENDENCY_ROLES:
                child_id = pin.get("id")
                if isinstance(child_id, str) and child_id in publications_by_id:
                    pending.append(child_id)
                elif isinstance(child_id, str) and child_id in current:
                    source = state.findings.get(child_id)
                    fact = fact_map.get(str(source.get("fact_id"))) if source is not None else None
                    fact_type = fact.fact_type_id if fact is not None else ""
                    if not fact_type.startswith(_MORTGAGE_ANSWER_PREFIX) or fact_type == _MORTGAGE_BOX1_FACT_TYPE:
                        continue
                    fact_type_definition = exact_types.get(fact_type)
                    if fact_type_definition is None:
                        if ".box" not in fact_type:
                            raise PresentationModelError(
                                f"mortgage answer type {fact_type!r} is not pinned by a selected producing rule"
                            )
                        # Numeric/date source-field titles retain their
                        # established source-fact title path. Categorical
                        # answer titles and labels require exact adopted refs.
                        fact_type_definition = state.fact_state.fact_types.get(fact_type)
                    title = fact_type_definition.get("title") if isinstance(fact_type_definition, Mapping) else None
                    if not isinstance(title, str) or not title:
                        raise PresentationModelError(f"mortgage support {fact_type!r} has no content title")
                    value = str(source.get("value")) if source is not None else ""
                    group = "sourceDocuments" if ".box" in fact_type else "personAnswers"
                    groups[group][(fact_type, child_id)] = {
                        "findingId": child_id, "factType": fact_type, "title": title,
                        "response": value, "origin": {"kind": "recorded", "findingId": child_id},
                    }
                    label = response_label(fact_type, value) if fact_type in selected_versions else None
                    if label:
                        groups[group][(fact_type, child_id)]["responseLabel"] = label
        fact_type = str(publication.get("symbol", "")).split("|", 1)[0]
        if not fact_type.startswith(_MORTGAGE_ANSWER_PREFIX):
            continue
        if is_default:
            assert isinstance(default_info, Mapping)
            fact_id = default_info.get("fact_id")
            parameter_pins = [
                {"id": pin.get("id"), "version": pin.get("version")}
                for pin in pins if isinstance(pin, Mapping) and pin.get("role") == "parameter"
            ]
            if fact_id != fact_type or len(parameter_pins) != 1 or not all(
                isinstance(value, str) and value for value in parameter_pins[0].values()
            ):
                raise PresentationModelError("declared-default mortgage input lacks exact fact and parameter provenance")
            group = "declaredDefaults"
            finding_id = str(publication.get("id"))
            raw_value = publication.get("value")
            origin: dict[str, Any] = {"kind": "declared-default", "parameter": parameter_pins[0]}
        else:
            finding_id = str(publication.get("id"))
            if finding_id not in current:
                continue
            source = state.findings.get(finding_id)
            fact = fact_map.get(str(source.get("fact_id"))) if source is not None else None
            raw_value = source.get("value") if source is not None else publication.get("value")
            if fact is None:
                continue
            group = "sourceDocuments" if ".box" in fact_type else "personAnswers"
            origin = {"kind": "recorded", "findingId": finding_id}
        if fact_type == _MORTGAGE_BOX1_FACT_TYPE:
            continue  # rendered separately as the statement's reported box 1 amount
        fact_type_definition = exact_types.get(fact_type) or state.fact_state.fact_types.get(fact_type)
        title = fact_type_definition.get("title") if isinstance(fact_type_definition, Mapping) else None
        if not isinstance(title, str) or not title:
            raise PresentationModelError(f"mortgage support {fact_type!r} has no content title")
        value = str(raw_value)
        item: dict[str, Any] = {
            "findingId": finding_id, "factType": fact_type, "title": title,
            "response": value, "origin": origin,
        }
        label = response_label(fact_type, value)
        if label:
            item["responseLabel"] = label
        if group == "sourceDocuments":
            item["response"] = value
        groups[group][(fact_type, finding_id)] = item
    return {key: sorted(items.values(), key=lambda item: (item["factType"], item["findingId"]))
            for key, items in groups.items()}
