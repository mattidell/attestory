"""Mortgage interest (Form 1098, line 8a) explanation and its validation."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, Sequence

from packages.derivation.presentation.shared import (
    PresentationModelError,
    _exact_rule_basis,
    _require_keys,
    _statement_label,
)
from packages.derivation.presentation.topics.mortgage.basis import _mortgage_basis_answers
from packages.derivation.presentation.topics.mortgage.constants import (
    MORTGAGE_EXPLANATION_VERSION,
    _MORTGAGE_AMOUNT_RULE_ID,
    _MORTGAGE_AMOUNT_SYMBOL,
    _MORTGAGE_BOX1_FACT_TYPE,
    _MORTGAGE_COMPLETED_ZERO_REASONS,
    _MORTGAGE_REASON_RULE_ID,
    _MORTGAGE_REASON_SYMBOL,
)
from packages.derivation.presentation.walk import _numeric_value
from packages.kernel.findings import FindingState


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

    def identity_from_pins(finding: Mapping[str, Any]) -> tuple[str, str, str] | None:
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
        if len(found) > 1:
            raise PresentationModelError("mortgage result pins more than one statement")
        return next(iter(found)) if found else None

    reason_rows = [(finding, identity_from_pins(finding)) for finding in reason_publications]
    amount_rows = [(finding, identity_from_pins(finding)) for finding in amount_publications]

    # No completed pair and multiple statements remain outside this singleton
    # account. Once both completed publications exist, identity must join exactly.
    if len(reason_rows) > 1 or len(amount_rows) > 1:
        return None
    if not reason_rows or not amount_rows:
        return None
    reason_publication, reason_identity = reason_rows[0]
    amount_publication, amount_identity = amount_rows[0]
    if reason_identity is None or reason_identity != amount_identity:
        raise PresentationModelError("completed mortgage reason and amount do not share one recorded statement identity")
    ident = reason_identity
    reason_finding = reason_publication
    amount_finding = amount_publication
    reason = str(reason_finding.get("value"))
    if reason not in {"qualified", *_MORTGAGE_COMPLETED_ZERO_REASONS}:
        return None

    reason_basis, reason_pin = _exact_rule_basis(
        reason_publication, resolved_members=resolved_members, expected_rule_id=_MORTGAGE_REASON_RULE_ID,
    )
    amount_basis, amount_pin = _exact_rule_basis(
        amount_publication, resolved_members=resolved_members, expected_rule_id=_MORTGAGE_AMOUNT_RULE_ID,
    )
    reason_rule = next(member for member in resolved_members
                       if member.get("id") == reason_pin["id"] and member.get("version") == reason_pin["version"])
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
    if not description:
        raise PresentationModelError(f"the mortgage reason value {reason!r} has no declared description")
    answers = _mortgage_basis_answers(
        reason_publication, publications_by_id=publications_by_id, state=state, fact_map=fact_map,
        resolved_members=resolved_members, reason_rule=reason_rule,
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
    if reason == "qualified":
        if amount_basis is None:
            raise PresentationModelError("the pinned mortgage amount rule has no declared basis")
        account["basis"] = {key: list(amount_basis[key]) for key in ("said", "derived", "assumed", "left_with_person")}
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
    _require_keys(account, frozenset({"statementKeys", "statementLabel", "reportedInterest", "deductibleAmount", "reason", "description", "sourceDocuments", "personAnswers", "declaredDefaults", "reasonRule", "amountRule"}), frozenset({"basis"}), f"{path}.accounts[0]")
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
    for group_name in ("sourceDocuments", "personAnswers", "declaredDefaults"):
        group = account[group_name]
        if not isinstance(group, list):
            raise PresentationModelError(f"{path}.accounts[0].{group_name}: expected list")
        for index, item in enumerate(group):
            ip = f"{path}.accounts[0].{group_name}[{index}]"
            _require_keys(item, frozenset({"findingId", "factType", "title", "response", "origin"}), frozenset({"responseLabel"}), ip)
            if not all(isinstance(item[key], str) and item[key] for key in ("findingId", "factType", "title", "response")):
                raise PresentationModelError(f"{ip}: malformed current support value")
            if "responseLabel" in item and (not isinstance(item["responseLabel"], str) or not item["responseLabel"]):
                raise PresentationModelError(f"{ip}.responseLabel: expected a non-empty content description")
            origin = item["origin"]
            if group_name == "declaredDefaults":
                _require_keys(origin, frozenset({"kind", "parameter"}), frozenset(), f"{ip}.origin")
                if origin["kind"] != "declared-default":
                    raise PresentationModelError(f"{ip}.origin: expected declared default")
                _require_keys(origin["parameter"], frozenset({"id", "version"}), frozenset(), f"{ip}.origin.parameter")
                if not all(isinstance(origin["parameter"][key], str) and origin["parameter"][key] for key in ("id", "version")):
                    raise PresentationModelError(f"{ip}.origin.parameter: malformed exact pin")
            else:
                _require_keys(origin, frozenset({"kind", "findingId"}), frozenset(), f"{ip}.origin")
                if origin["kind"] != "recorded" or origin["findingId"] != item["findingId"]:
                    raise PresentationModelError(f"{ip}.origin: malformed recorded source")
                if (group_name == "sourceDocuments") != (".box" in item["factType"]):
                    raise PresentationModelError(f"{ip}: source-document/person-answer classification mismatch")
    if reason == "qualified":
        basis = account.get("basis")
        if not isinstance(basis, dict) or set(basis) != {"said", "derived", "assumed", "left_with_person"}:
            raise PresentationModelError(f"{path}.accounts[0].basis: qualified result requires all four groups")
        if any(not isinstance(basis[key], list) or not all(isinstance(item, str) and item for item in basis[key]) for key in basis):
            raise PresentationModelError(f"{path}.accounts[0].basis: malformed basis group")
    elif "basis" in account:
        raise PresentationModelError(f"{path}.accounts[0]: justified zero cannot reuse qualified basis")
