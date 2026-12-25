"""Mortgage interest (Form 1098, line 8a) explanation and its validation."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, Sequence

from packages.derivation.presentation.shared import (
    PresentationModelError,
    _DEPENDENCY_ROLES,
    _mortgage_answer_description,
    _exact_producing_rule,
    _require_keys,
    _statement_label,
)
from packages.derivation.presentation.topics.mortgage.constants import (
    MORTGAGE_EXPLANATION_VERSION,
    _MORTGAGE_ANSWER_PREFIX,
    _MORTGAGE_AMOUNT_RULE_ID,
    _MORTGAGE_AMOUNT_SYMBOL,
    _MORTGAGE_BOX1_FACT_TYPE,
    _MORTGAGE_ENTERED_FACT_TYPE,
    _MORTGAGE_COMPLETED_ZERO_REASONS,
    _MORTGAGE_REASON_RULE_ID,
    _MORTGAGE_REASON_SYMBOL,
)
from packages.derivation.presentation.walk import _numeric_value
from packages.kernel.findings import FindingState


def _supporting_answers(
    reason_finding: Mapping[str, Any], *, publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState, fact_map: Mapping[str, Any], current: frozenset[str],
) -> dict[str, list[dict[str, Any]]]:
    """Recorded values the reason rests on. Assumed ones are on the assumption tree."""
    groups: dict[str, dict[tuple[str, str], dict[str, Any]]] = {"sourceDocuments": {}, "personAnswers": {}}
    pending, visited = [str(reason_finding.get("id"))], set[str]()
    while pending:
        finding_id = pending.pop()
        if finding_id in visited:
            continue
        visited.add(finding_id)
        publication = publications_by_id.get(finding_id)
        if publication is not None:
            pending.extend(str(pin["id"]) for pin in publication.get("pins", []) or []
                           if isinstance(pin, Mapping) and pin.get("role") in _DEPENDENCY_ROLES)
            continue
        if finding_id not in current:
            continue
        source = state.findings[finding_id]
        fact = fact_map.get(str(source.get("fact_id")))
        fact_type = fact.fact_type_id if fact is not None else ""
        if not fact_type.startswith(_MORTGAGE_ANSWER_PREFIX) or fact_type == _MORTGAGE_BOX1_FACT_TYPE:
            continue  # box 1 is shown as the statement's reported amount
        value = str(source.get("value"))
        title, label = _mortgage_answer_description(fact_type, value, state)
        item: dict[str, Any] = {"findingId": finding_id, "factType": fact_type, "title": title, "response": value}
        if label:
            item["responseLabel"] = label
        groups["sourceDocuments" if ".box" in fact_type else "personAnswers"][(fact_type, finding_id)] = item
    return {key: [items[item] for item in sorted(items)] for key, items in groups.items()}


def _reason_description(
    reason_rule: Mapping[str, Any], reason: str, *, resolved_members: Sequence[Mapping[str, Any]],
) -> str:
    """The content wording for a reason, from the exact category type its rule publishes."""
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

    output_types = {
        (node["fact_type"].get("id"), node["fact_type"].get("version"))
        for node in mappings(reason_rule.get("value"))
        if node.get("op") == "category_literal" and isinstance(node.get("fact_type"), Mapping)
        and node["fact_type"].get("id") == _MORTGAGE_REASON_SYMBOL
    }
    if len(output_types) != 1:
        raise PresentationModelError("the pinned mortgage reason rule does not establish one exact output category type")
    reason_type_id, reason_type_version = next(iter(output_types))
    exact_reason_type = [
        fact_type for member in resolved_members
        for fact_type in ([member] if str(member.get("schema", "")).startswith("fact-type.") else
                          [item for item in member.get("fact_types", []) if isinstance(item, Mapping)]
                          if str(member.get("schema", "")).startswith("bundle.") else [])
        if fact_type.get("id") == reason_type_id and fact_type.get("version") == reason_type_version
    ]
    if len(exact_reason_type) != 1:
        raise PresentationModelError("the pinned mortgage reason category type is not uniquely resolved")
    value_schema = exact_reason_type[0].get("value_schema")
    entries = value_schema.get("oneOf") if isinstance(value_schema, Mapping) else None
    descriptions = {
        item.get("const"): item.get("description") for item in entries if isinstance(item, Mapping)
        and isinstance(item.get("const"), str) and isinstance(item.get("description"), str)
    } if isinstance(entries, list) else {}
    description = descriptions.get(reason)
    if not isinstance(description, str) or not description:
        raise PresentationModelError(f"the mortgage reason value {reason!r} has no declared description")
    return description


def _mortgage_interest_explanation(
    *, resolved_members: Sequence[Mapping[str, Any]], state: FindingState,
    publications: Sequence[Any], publications_by_id: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any] | None:
    """Project one completed, current mortgage account from the saved run."""
    from packages.kernel.currency import compute_currency
    from packages.kernel.facts import facts_of

    fact_map = facts_of(state.fact_state)
    current = compute_currency(state).current_finding_ids
    reason_publications = [
        pub.finding for pub in publications
        if isinstance(pub.finding, Mapping) and str(pub.finding.get("symbol", "")).startswith(_MORTGAGE_REASON_SYMBOL + "|")
    ]
    amount_publications = [
        pub.finding for pub in publications
        if isinstance(pub.finding, Mapping) and pub.finding.get("symbol") == _MORTGAGE_AMOUNT_SYMBOL
    ]

    def identities_from_pins(finding: Mapping[str, Any]) -> set[tuple[str, str, str]]:
        found: set[tuple[str, str, str]] = set()
        for pin in finding.get("pins", []) or []:
            if not isinstance(pin, Mapping) or pin.get("role") != "input":
                continue
            source = state.findings.get(str(pin.get("id")))
            fact = fact_map.get(str(source.get("fact_id"))) if source is not None else None
            if fact is None or fact.fact_type_id != _MORTGAGE_BOX1_FACT_TYPE:
                continue
            keys = dict(fact.keys)
            values = (keys.get("payer"), keys.get("statement"), keys.get("tax-year"))
            if all(isinstance(value, str) and value for value in values):
                found.add((str(values[0]), str(values[1]), str(values[2])))
        return found

    # No completed pair and multiple statements remain outside this singleton
    # account. Once both completed publications exist, identity must join exactly.
    if len(reason_publications) > 1 or len(amount_publications) > 1:
        return None
    if not reason_publications or not amount_publications:
        return None
    [reason_publication], [amount_publication] = reason_publications, amount_publications
    reason_identities = identities_from_pins(reason_publication)
    amount_identities = identities_from_pins(amount_publication)
    if len(amount_identities) > 1:
        return None
    if len(reason_identities) != 1 or reason_identities != amount_identities:
        raise PresentationModelError("completed mortgage reason and amount do not share one recorded statement identity")
    [ident] = reason_identities
    reason_finding = reason_publication
    amount_finding = amount_publication
    reason = str(reason_finding.get("value"))
    if reason not in {"qualified", *_MORTGAGE_COMPLETED_ZERO_REASONS}:
        return None
    # An amount the person entered is the answer, whatever the reason would have given.
    if any(str(state.findings[finding_id].get("fact_id")).startswith(_MORTGAGE_ENTERED_FACT_TYPE + "|")
           for finding_id in current if finding_id in state.findings):
        return None

    reason_rule, reason_pin = _exact_producing_rule(
        reason_publication, resolved_members=resolved_members, expected_rule_id=_MORTGAGE_REASON_RULE_ID,
    )
    _, amount_pin = _exact_producing_rule(
        amount_publication, resolved_members=resolved_members, expected_rule_id=_MORTGAGE_AMOUNT_RULE_ID,
    )
    description = _reason_description(reason_rule, reason, resolved_members=resolved_members)
    answers = _supporting_answers(
        reason_publication, publications_by_id=publications_by_id, state=state, fact_map=fact_map, current=current,
    )
    box1_pins = [pin for pin in reason_finding.get("pins", []) or []
                 if isinstance(pin, Mapping) and pin.get("role") == "input"
                 and pin.get("id") in state.findings
                 and (fact := fact_map.get(str(state.findings[pin["id"]].get("fact_id")))) is not None
                 and fact.fact_type_id == _MORTGAGE_BOX1_FACT_TYPE]
    if len(box1_pins) != 1:
        raise PresentationModelError("completed mortgage reason must pin exactly one recorded box 1 amount")
    box1_source = state.findings[box1_pins[0]["id"]]
    box1_title = state.fact_state.fact_types[_MORTGAGE_BOX1_FACT_TYPE]["title"]
    account: dict[str, Any] = {
        "statementKeys": {"payer": ident[0], "statement": ident[1], "taxYear": ident[2]},
        "statementLabel": _statement_label({"lender": ident[0], "statement": ident[1], "tax-year": ident[2]}, state),
        "reportedInterest": {
            "value": _numeric_value(box1_source.get("value"), symbol=_MORTGAGE_BOX1_FACT_TYPE),
            "sourceFindingId": box1_pins[0]["id"], "sourceFactType": _MORTGAGE_BOX1_FACT_TYPE,
            "title": box1_title,
        },
        "deductibleAmount": _numeric_value(amount_finding.get("value"), symbol=_MORTGAGE_AMOUNT_SYMBOL),
        "reason": reason,
        "description": description,
        **answers,
        "reasonRule": {"id": reason_pin["id"], "version": reason_pin["version"]},
        "amountRule": {"id": amount_pin["id"], "version": amount_pin["version"]},
    }
    return {"schema": MORTGAGE_EXPLANATION_VERSION, "accounts": [account]}


def _validate_mortgage_interest_explanation(value: Any) -> None:
    path = "$.mortgageInterestExplanation"
    _require_keys(value, frozenset({"schema", "accounts"}), frozenset(), path)
    if value["schema"] != MORTGAGE_EXPLANATION_VERSION:
        raise PresentationModelError(f"{path}.schema: unsupported explanation version")
    accounts = value["accounts"]
    if not isinstance(accounts, list) or len(accounts) != 1:
        raise PresentationModelError(f"{path}.accounts: expected one bounded statement account")
    account = accounts[0]
    _require_keys(account, frozenset({"statementKeys", "statementLabel", "reportedInterest", "deductibleAmount", "reason", "description", "sourceDocuments", "personAnswers", "reasonRule", "amountRule"}), frozenset(), f"{path}.accounts[0]")
    keys = account["statementKeys"]
    _require_keys(keys, frozenset({"payer", "statement", "taxYear"}), frozenset(), f"{path}.accounts[0].statementKeys")
    if not all(isinstance(keys[key], str) and keys[key] for key in keys):
        raise PresentationModelError(f"{path}.accounts[0].statementKeys: expected non-empty strings")
    label = account["statementLabel"]
    if not isinstance(label, dict) or set(label) - {"lender", "statement", "taxYear"} or not all(isinstance(v, str) and v for v in label.values()):
        raise PresentationModelError(f"{path}.accounts[0].statementLabel: malformed label")
    reported = account["reportedInterest"]
    _require_keys(reported, frozenset({"value", "sourceFindingId", "sourceFactType", "title"}), frozenset(), f"{path}.accounts[0].reportedInterest")
    if not isinstance(reported["value"], (int, float)) or isinstance(reported["value"], bool) or not math.isfinite(reported["value"]) or reported["value"] < 0:
        raise PresentationModelError(f"{path}.accounts[0].reportedInterest.value: expected non-negative number")
    if reported["sourceFactType"] != _MORTGAGE_BOX1_FACT_TYPE or not all(
        isinstance(reported[key], str) and reported[key] for key in ("sourceFindingId", "title")
    ):
        raise PresentationModelError(f"{path}.accounts[0].reportedInterest: malformed box 1 source")
    if not isinstance(account["deductibleAmount"], (int, float)) or isinstance(account["deductibleAmount"], bool) or not math.isfinite(account["deductibleAmount"]):
        raise PresentationModelError(f"{path}.accounts[0].deductibleAmount: expected published number")
    reason = account["reason"]
    if reason not in {"qualified", *_MORTGAGE_COMPLETED_ZERO_REASONS}:
        raise PresentationModelError(f"{path}.accounts[0].reason: not a completed conclusion")
    for key in ("description",):
        if not isinstance(account[key], str) or not account[key]:
            raise PresentationModelError(f"{path}.accounts[0].{key}: expected non-empty string")
    for key in ("reasonRule", "amountRule"):
        _require_keys(account[key], frozenset({"id", "version"}), frozenset(), f"{path}.accounts[0].{key}")
        if not all(isinstance(account[key][field], str) and account[key][field] for field in ("id", "version")):
            raise PresentationModelError(f"{path}.accounts[0].{key}: malformed rule pin")
    if account["reasonRule"]["id"] != _MORTGAGE_REASON_RULE_ID or account["amountRule"]["id"] != _MORTGAGE_AMOUNT_RULE_ID:
        raise PresentationModelError(f"{path}.accounts[0]: unexpected producing rule")
    if reason in _MORTGAGE_COMPLETED_ZERO_REASONS and account["deductibleAmount"] != 0:
        raise PresentationModelError(f"{path}.accounts[0]: a justified-zero reason requires the published zero")
    if reason == "qualified" and account["deductibleAmount"] < 0:
        raise PresentationModelError(f"{path}.accounts[0]: a qualified amount cannot be negative")
    for group_name in ("sourceDocuments", "personAnswers"):
        group = account[group_name]
        if not isinstance(group, list):
            raise PresentationModelError(f"{path}.accounts[0].{group_name}: expected list")
        for index, item in enumerate(group):
            ip = f"{path}.accounts[0].{group_name}[{index}]"
            _require_keys(item, frozenset({"findingId", "factType", "title", "response"}), frozenset({"responseLabel"}), ip)
            if not all(isinstance(item[key], str) and item[key] for key in ("findingId", "factType", "title", "response")):
                raise PresentationModelError(f"{ip}: malformed current support value")
            if "responseLabel" in item and (not isinstance(item["responseLabel"], str) or not item["responseLabel"]):
                raise PresentationModelError(f"{ip}.responseLabel: expected a non-empty content description")
            if (group_name == "sourceDocuments") != (".box" in item["factType"]):
                raise PresentationModelError(f"{ip}: source-document/person-answer classification mismatch")
