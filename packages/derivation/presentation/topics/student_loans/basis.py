"""The rule basis and recorded answers behind a statement's line 21 support."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Sequence

from packages.derivation.presentation.shared import PresentationModelError, _exact_rule_basis
from packages.derivation.presentation.topics.student_loans.constants import (
    _SLI_ANSWER_FACT_TYPES,
    _SLI_BOX1_FACT_TYPE,
    _SLI_COMBINED_RULE_ID,
    _SLI_FILING_STATUS_FACT_TYPE,
    _SLI_FINANCING_FACT_TYPE,
    _SLI_INCLUSION_FACT_TYPE,
    _SLI_OLDER_PROPOSITION,
    _SLI_OLDER_SOURCE,
    _SLI_SUPPORT_BOX_ASSUMPTION,
    _SLI_SUPPORT_RULE_ID,
)
from packages.derivation.presentation.walk import _leaf_pins
from packages.kernel.findings import FindingState


def _sli_filing_status_value(state: FindingState) -> str:
    from packages.kernel.currency import compute_currency
    from packages.kernel.facts import facts_of

    fact_map = facts_of(state.fact_state)
    current = compute_currency(state).current_finding_ids
    candidates = []
    for finding_id in current:
        finding = state.findings.get(finding_id)
        if finding is None:
            continue
        fact = fact_map.get(str(finding.get("fact_id")))
        if fact is not None and fact.fact_type_id == _SLI_FILING_STATUS_FACT_TYPE:
            candidates.append(finding["value"])
    if len(candidates) != 1:
        raise PresentationModelError("line 21 explanation requires exactly one current filing status finding")
    return str(candidates[0])


def _sli_answer_proposition(finding: Mapping[str, Any], fact_type_id: str, state: FindingState) -> str | None:
    for evidence_id in finding.get("evidence_ids") or ():
        lifecycle = state.evidence.get(evidence_id)
        if lifecycle is None:
            continue
        body = lifecycle.evidence if isinstance(lifecycle.evidence, Mapping) else None
        content = body.get("content") if body is not None else None
        context = content.get("recognition_context") if isinstance(content, Mapping) else None
        if not isinstance(context, Mapping):
            continue
        if fact_type_id in (_SLI_FINANCING_FACT_TYPE, _SLI_INCLUSION_FACT_TYPE):
            propositions = context.get("propositions")
            key = "financing" if fact_type_id == _SLI_FINANCING_FACT_TYPE else "statement_inclusion"
            value = propositions.get(key) if isinstance(propositions, Mapping) else None
        else:
            value = context.get("proposition")
        if isinstance(value, str) and value:
            return value
    return None


def _sli_statement_loans(
    identity: tuple[str, str, str], *, state: FindingState, fact_map: Mapping[str, Any], current: frozenset[str],
) -> list[str]:
    lender, statement, tax_year = identity
    labels: set[str] = set()
    for finding_id in current:
        finding = state.findings.get(finding_id)
        if finding is None:
            continue
        fact = fact_map.get(str(finding.get("fact_id")))
        if fact is None or fact.fact_type_id != _SLI_INCLUSION_FACT_TYPE:
            continue
        keys = dict(fact.keys)
        if (keys.get("lender"), keys.get("statement"), keys.get("tax-year")) != (lender, statement, tax_year):
            continue
        borrowing_id = keys.get("borrowing")
        entity = state.fact_state.entities.get(borrowing_id) if isinstance(borrowing_id, str) else None
        if entity is not None and entity.status == "current":
            label = entity.entity.get("label")
            if isinstance(label, str) and label:
                labels.add(label)
    return sorted(labels)


def _sli_line1_amount_for(
    identity: tuple[str, str, str], *, line1_publication: Mapping[str, Any] | None,
    state: FindingState, fact_map: Mapping[str, Any],
) -> Any:
    if line1_publication is None:
        return None
    lender, statement, tax_year = identity
    for pin in line1_publication.get("pins", []) or []:
        if not isinstance(pin, Mapping) or pin.get("role") != "input":
            continue
        finding = state.findings.get(str(pin.get("id")))
        if finding is None:
            continue
        fact = fact_map.get(str(finding.get("fact_id")))
        if fact is None or fact.fact_type_id != _SLI_BOX1_FACT_TYPE:
            continue
        keys = dict(fact.keys)
        if (keys.get("lender"), keys.get("statement"), keys.get("tax-year")) == (lender, statement, tax_year):
            return finding.get("value")
    return None


def _sli_basis_answers(
    conclusion_finding: Mapping[str, Any], *, publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState, fact_map: Mapping[str, Any],
) -> list[dict[str, Any]]:
    leaves = _leaf_pins(
        conclusion_finding["pins"], publications_by_id=publications_by_id,
        seen=frozenset({conclusion_finding["id"]}),
    )
    answers: list[dict[str, Any]] = []
    for finding_id, _version in leaves:
        finding = state.findings.get(finding_id)
        if finding is None:
            raise PresentationModelError(f"basis walk references unrecorded finding {finding_id!r}")
        fact = fact_map.get(str(finding.get("fact_id")))
        if fact is None or fact.fact_type_id not in _SLI_ANSWER_FACT_TYPES:
            continue
        answer = {
            "findingId": finding_id,
            "factType": fact.fact_type_id,
            "response": str(finding.get("value")),
        }
        proposition = _sli_answer_proposition(finding, fact.fact_type_id, state)
        if proposition is not None:
            answer["proposition"] = proposition
        answers.append(answer)
    answers.sort(key=lambda entry: entry["findingId"])
    return answers


def _sli_support_basis(
    support_finding: Mapping[str, Any], *, resolved_members: Sequence[Mapping[str, Any]],
    publications_by_id: Mapping[str, Mapping[str, Any]], state: FindingState, fact_map: Mapping[str, Any],
) -> dict[str, Any]:
    basis, rule_pin = _exact_rule_basis(
        support_finding, resolved_members=resolved_members, expected_rule_id=_SLI_SUPPORT_RULE_ID,
    )
    if basis is None:
        raise PresentationModelError(f"{_SLI_SUPPORT_RULE_ID}@{rule_pin['version']} has no declared basis to show")
    return {
        "ruleId": _SLI_SUPPORT_RULE_ID,
        "ruleVersion": str(rule_pin.get("version")),
        "assumed": list(basis["assumed"]),
        "leftWithPerson": list(basis["left_with_person"]),
        "answers": _sli_basis_answers(
            support_finding, publications_by_id=publications_by_id, state=state, fact_map=fact_map,
        ),
    }


def _sli_cover_basis(
    combined_finding: Mapping[str, Any], *, resolved_members: Sequence[Mapping[str, Any]],
    stands_in_for: list[str], older_source: tuple[str, Mapping[str, Any], Any],
) -> dict[str, Any]:
    basis, rule_pin = _exact_rule_basis(
        combined_finding, resolved_members=resolved_members, expected_rule_id=_SLI_COMBINED_RULE_ID,
    )
    if basis is None:
        raise PresentationModelError(
            f"{_SLI_COMBINED_RULE_ID}@{rule_pin.get('version')} has no declared basis to show",
        )
    if any(_SLI_SUPPORT_BOX_ASSUMPTION in sentence for sentence in basis["assumed"]):
        raise PresentationModelError("cover basis reuses the support rule's box 1 assumption")
    source_id, source_finding, _source_fact = older_source
    if str(source_finding.get("value")) != "yes":
        raise PresentationModelError("a cover credit has no current older yes")
    return {
        "ruleId": _SLI_COMBINED_RULE_ID,
        "ruleVersion": str(rule_pin.get("version")),
        "standsInFor": list(stands_in_for),
        "assumed": list(basis["assumed"]),
        "leftWithPerson": list(basis["left_with_person"]),
        "answers": [{
            "findingId": source_id,
            "factType": _SLI_OLDER_SOURCE,
            "response": "yes",
            "proposition": _SLI_OLDER_PROPOSITION,
        }],
    }
