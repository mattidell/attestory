"""Mortgage interest and mortgage borrowing topics (Form 1098)."""

from __future__ import annotations

from typing import Any

from packages.derivation.presentation.topics.base import BlockTopic, TopicInputs
from packages.derivation.presentation.topics.mortgage.borrowing import (
    _mortgage_borrowing_adopted,
    _mortgage_borrowing_explanation,
)
from packages.derivation.presentation.topics.mortgage.borrowing_validate import (
    _validate_mortgage_borrowing_explanation,
)
from packages.derivation.presentation.topics.mortgage.interest import (
    _mortgage_interest_explanation,
    _validate_mortgage_interest_explanation,
)
from packages.kernel.currency import compute_currency
from packages.kernel.facts import facts_of

# Only current route carriers mean the connected-account path is selected.
# Retained ceiling, shared answer, or other-debt findings are not route
# activity (notably after an explicit account clear).
_MORTGAGE_ROUTE_FACT_TYPES = frozenset({
    "tax.us.2025.mortgage.continuing-borrowing",
    "tax.us.2025.mortgage.continuing-borrowing-denied",
    "tax.us.2025.mortgage.continuing-borrowing-unresolved",
    "tax.us.2025.mortgage.continuing-borrowing-withdrawn",
    "tax.us.2025.f1098.borrowing-inclusion",
    "tax.us.2025.f1098.borrowing-denied",
    "tax.us.2025.f1098.borrowing-unresolved",
    "tax.us.2025.f1098.borrowing-withdrawn",
})


def _build_interest(inputs: TopicInputs) -> dict[str, Any] | None:
    if _mortgage_borrowing_adopted(inputs.resolved_members):
        current_ids = compute_currency(inputs.state).current_finding_ids
        current_facts = facts_of(inputs.state.fact_state)
        if any(
            finding_id in current_ids
            and (fact := current_facts.get(str(finding.get("fact_id")))) is not None
            and fact.fact_type_id in _MORTGAGE_ROUTE_FACT_TYPES
            for finding_id, finding in inputs.state.findings.items()
        ):
            return None
    return _mortgage_interest_explanation(
        resolved_members=inputs.resolved_members, state=inputs.state,
        publications=inputs.publications, publications_by_id=inputs.publications_by_id,
    )


def _build_borrowing(inputs: TopicInputs) -> dict[str, Any] | None:
    if not _mortgage_borrowing_adopted(inputs.resolved_members):
        return None
    return _mortgage_borrowing_explanation(
        run_id=inputs.run_id, workspace_revision=inputs.workspace_revision,
        resolved_members=inputs.resolved_members, state=inputs.state,
        publications=inputs.publications, dispositions=inputs.dispositions,
        currency=compute_currency(inputs.state),
    )


MORTGAGE_INTEREST = BlockTopic(
    "mortgageInterestExplanation", _build_interest, _validate_mortgage_interest_explanation,
)
MORTGAGE_BORROWING = BlockTopic(
    "mortgageBorrowingExplanation", _build_borrowing, _validate_mortgage_borrowing_explanation,
)
