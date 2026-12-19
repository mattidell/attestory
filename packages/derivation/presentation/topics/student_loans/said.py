"""What the person recorded about each statement, as plain account lines."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Sequence

from packages.derivation.presentation.shared import PresentationModelError
from packages.derivation.presentation.topics.student_loans.basis import _sli_answer_proposition
from packages.derivation.presentation.topics.student_loans.constants import (
    _SLI_BORROWING_LINK_TYPES,
    _SLI_COMBINED_RULE_ID,
    _SLI_DECLARED_PROPOSITION,
    _SLI_DENIAL_PROPOSITION,
    _SLI_DENIED,
    _SLI_ELIGIBILITY_FACT_TYPES,
    _SLI_NOT_USED,
    _SLI_OLDER_SOURCE,
    _SLI_PLAIN_RESPONSE,
    _SLI_RECORDED_NAME,
    _SLI_SOURCE_CLOSURE,
    _SLI_STATEMENT_LINK_TYPES,
    _SLI_WITNESS_FACT_TYPES,
)
from packages.kernel.findings import FindingState


def _sli_combined_adopted(resolved_members: Sequence[Mapping[str, Any]]) -> bool:
    return any(member.get("id") == _SLI_COMBINED_RULE_ID for member in resolved_members)


def _sli_not_used(finding_id: str, text: str) -> dict[str, str]:
    if not text.startswith(_SLI_NOT_USED) or "replaced" in text or "tax.us." in text:
        raise PresentationModelError("recorded-not-used text must be a plain sentence")
    return {"findingId": finding_id, "text": text}


def _sli_plain_response(response: str) -> str:
    plain = _SLI_PLAIN_RESPONSE.get(response)
    if plain is None:
        raise PresentationModelError(f"recorded answer {response!r} has no plain sentence")
    return plain


def _sli_recorded_line(item: Mapping[str, Any], *, denied: bool) -> dict[str, str]:
    name = _SLI_RECORDED_NAME.get(str(item["factType"]))
    if name is None:
        raise PresentationModelError("recorded answer has no plain name")
    plain = _sli_plain_response(str(item["response"]))
    if denied:
        text = f"{_SLI_NOT_USED} {name} is {plain} on a borrowing this form denied."
    else:
        text = f"{_SLI_NOT_USED} {name} is {plain}."
    return _sli_not_used(str(item["findingId"]), text)


def _sli_on_statement(keys: Mapping[str, str], identity: tuple[str, str, str]) -> bool:
    return (keys.get("lender"), keys.get("statement"), keys.get("tax-year")) == identity


def _sli_said_item(
    finding_id: str, finding: Mapping[str, Any], fact: Any, *, state: FindingState,
) -> dict[str, Any]:
    fact_type = fact.fact_type_id
    if fact_type in _SLI_WITNESS_FACT_TYPES or fact_type == _SLI_SOURCE_CLOSURE:
        raise PresentationModelError("a form witness is not something the person said")
    item: dict[str, Any] = {
        "findingId": finding_id,
        "factType": fact_type,
        "response": str(finding.get("value")),
    }
    if fact_type == _SLI_DENIED:
        item["proposition"] = _SLI_DENIAL_PROPOSITION
    else:
        proposition = _sli_answer_proposition(finding, fact_type, state)
        if proposition is None:
            proposition = _SLI_DECLARED_PROPOSITION.get(fact_type)
        if proposition is not None:
            item["proposition"] = proposition
    return item


def _sli_statement_linked_borrowings(
    identity: tuple[str, str, str], *, state: FindingState, fact_map: Mapping[str, Any],
    finding_ids: frozenset[str] | set[str],
) -> set[str]:
    """Borrowings this form's statement-link facts name, current or historical.

    A borrowing's answers belong in ``said.history`` when its link to this
    form is current or historical -- never only when the *answer itself* is
    in the same currency slice being collected. The caller unions this over
    current and displaced finding ids before filtering either slice.
    """
    borrowings: set[str] = set()
    for finding_id in finding_ids:
        finding = state.findings.get(finding_id)
        if not isinstance(finding, Mapping):
            continue
        fact = fact_map.get(str(finding.get("fact_id")))
        if fact is None or fact.fact_type_id not in _SLI_STATEMENT_LINK_TYPES:
            continue
        keys = {str(name): str(value) for name, value in dict(fact.keys).items()}
        if not _sli_on_statement(keys, identity):
            continue
        borrowing = keys.get("borrowing")
        if isinstance(borrowing, str) and borrowing:
            borrowings.add(borrowing)
    return borrowings


def _sli_collect_said(
    identity: tuple[str, str, str], *, state: FindingState, fact_map: Mapping[str, Any],
    finding_ids: frozenset[str] | set[str], linked_borrowings: frozenset[str] | set[str],
) -> tuple[list[dict[str, Any]], list[tuple[str, Mapping[str, Any], Any]], dict[str, str]]:
    """Person's answers on this form, plus any older-source hits. Box 1 and box 2 stay out.

    ``linked_borrowings`` decides which borrowing-keyed answers belong to this
    form; it is computed by the caller from current *and* historical
    statement-link facts, so a displaced answer on a borrowing whose
    inclusion stays current is not dropped for lack of a historical link row
    of its own. The returned mapping carries each item's own borrowing key
    (from its fact's identity keys, never from a label or sentence), for the
    caller to decide denial-wording association -- it is not part of the
    serialized said item.
    """
    answers: list[dict[str, Any]] = []
    borrowing_by_finding: dict[str, str] = {}
    older_hits: list[tuple[str, Mapping[str, Any], Any]] = []
    statement_rows: list[tuple[str, Mapping[str, Any], Any]] = []
    for finding_id in finding_ids:
        finding = state.findings.get(finding_id)
        if not isinstance(finding, Mapping):
            continue
        fact = fact_map.get(str(finding.get("fact_id")))
        if fact is None:
            continue
        keys = {str(name): str(value) for name, value in dict(fact.keys).items()}
        fact_type = fact.fact_type_id
        on_statement = _sli_on_statement(keys, identity)
        if not on_statement and fact_type not in _SLI_BORROWING_LINK_TYPES:
            continue
        if fact_type == _SLI_OLDER_SOURCE and on_statement:
            older_hits.append((finding_id, finding, fact))
            continue
        if fact_type in _SLI_WITNESS_FACT_TYPES or fact_type == _SLI_SOURCE_CLOSURE:
            continue
        if fact_type.startswith("tax.us.2025.f1098e.") and on_statement:
            if fact_type not in _SLI_ELIGIBILITY_FACT_TYPES:
                raise PresentationModelError(f"unclassified form fact {fact_type} on this statement")
            statement_rows.append((finding_id, finding, fact))
        elif fact_type in _SLI_STATEMENT_LINK_TYPES and on_statement:
            statement_rows.append((finding_id, finding, fact))
            borrowing = keys.get("borrowing")
            if isinstance(borrowing, str) and borrowing:
                borrowing_by_finding[finding_id] = borrowing
    for said_id, said_finding, said_fact in statement_rows:
        answers.append(_sli_said_item(said_id, said_finding, said_fact, state=state))
    for finding_id in finding_ids:
        finding = state.findings.get(finding_id)
        if not isinstance(finding, Mapping):
            continue
        fact = fact_map.get(str(finding.get("fact_id")))
        if fact is None or fact.fact_type_id not in _SLI_BORROWING_LINK_TYPES:
            continue
        borrowing = {str(name): str(value) for name, value in dict(fact.keys).items()}.get("borrowing")
        if borrowing not in linked_borrowings:
            continue
        if isinstance(borrowing, str) and borrowing:
            borrowing_by_finding[finding_id] = borrowing
        answers.append(_sli_said_item(finding_id, finding, fact, state=state))
    answers.sort(key=lambda item: item["findingId"])
    return answers, older_hits, borrowing_by_finding
