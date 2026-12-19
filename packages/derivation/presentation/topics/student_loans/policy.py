"""The policy account: which recorded answers the line 21 result used."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Sequence

from packages.derivation.presentation.shared import PresentationModelError
from packages.derivation.presentation.topics.student_loans.basis import _sli_cover_basis, _sli_support_basis
from packages.derivation.presentation.topics.student_loans.constants import (
    _SLI_DENIAL_STANDS,
    _SLI_DENIED,
    _SLI_ENROLL_FACT_TYPE,
    _SLI_LINK_TYPES,
    _SLI_LOAN_FACT_TYPE,
    _SLI_METHOD_SENTENCE,
    _SLI_NOT_USED,
    _SLI_OLDER_SOURCE,
    _SLI_OLDER_VALUES,
    _SLI_STANDS_IN_FOR,
    _SLI_SUPPORTED_VALUE,
)
from packages.derivation.presentation.topics.student_loans.said import (
    _sli_collect_said,
    _sli_not_used,
    _sli_recorded_line,
    _sli_statement_linked_borrowings,
)
from packages.kernel.findings import FindingState


def _sli_policy_account(
    *,
    identity: tuple[str, str, str],
    support_value: Any,
    standing_value: Any,
    support_finding: Mapping[str, Any] | None,
    status: Mapping[str, Any],
    state: FindingState,
    current: frozenset[str],
    displaced: set[str],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    resolved_members: Sequence[Mapping[str, Any]],
    fact_map: Mapping[str, Any],
    wide_map: Mapping[str, Any],
    older_finding: Mapping[str, Any],
    combined_finding: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    older_value = str(older_finding.get("value"))
    combined_value = str(combined_finding.get("value"))
    if older_value not in _SLI_OLDER_VALUES:
        raise PresentationModelError(f"older-answer publication value {older_value!r} is not a declared value")
    linked_borrowings = (
        _sli_statement_linked_borrowings(identity, state=state, fact_map=wide_map, finding_ids=current)
        | _sli_statement_linked_borrowings(identity, state=state, fact_map=wide_map, finding_ids=displaced)
    )
    current_answers, current_older, current_borrowing_by_finding = _sli_collect_said(
        identity, state=state, fact_map=wide_map, finding_ids=current, linked_borrowings=linked_borrowings,
    )
    history, displaced_older, _history_borrowing_by_finding = _sli_collect_said(
        identity, state=state, fact_map=wide_map, finding_ids=displaced, linked_borrowings=linked_borrowings,
    )
    if len(current_older) > 1:
        raise PresentationModelError("more than one current older answer on this form")
    older_answer: dict[str, Any] = {
        "value": older_value,
        "findingId": str(older_finding.get("id")),
    }
    if current_older:
        source_id, source_finding, _fact = current_older[0]
        if older_value != str(source_finding.get("value")):
            raise PresentationModelError("older-answer publication does not match the current source finding")
        if source_id == older_answer["findingId"]:
            raise PresentationModelError("older-answer publication is not distinct from its source finding")
        older_answer["currency"] = "current"
        older_answer["sourceFactType"] = _SLI_OLDER_SOURCE
        older_answer["sourceFindingId"] = source_id
    elif displaced_older:
        source_id, _source_finding, _fact = displaced_older[0]
        older_answer["currency"] = "history"
        older_answer["sourceFactType"] = _SLI_OLDER_SOURCE
        older_answer["sourceFindingId"] = source_id
    elif older_value == "absent":
        older_answer["currency"] = "absent"
    else:
        raise PresentationModelError("older-answer publication has no source finding")

    denial = any(item["factType"] == _SLI_DENIED for item in current_answers)
    # Which borrowing(s) a current denial names, from the denial fact's own
    # identity keys -- never from this item's label or sentence text. A
    # "recorded, not used" entry is worded as denied only for its own
    # borrowing's answers, so an affirmed borrowing's missing detail is
    # never hidden behind an unrelated borrowing's denial.
    denied_borrowings = {
        current_borrowing_by_finding[item["findingId"]]
        for item in current_answers
        if item["factType"] == _SLI_DENIED and item["findingId"] in current_borrowing_by_finding
    }
    has_other_link = any(
        item["factType"] in _SLI_LINK_TYPES and item["factType"] != _SLI_DENIED for item in current_answers
    )
    if status["kind"] == "named-by-reason" or combined_value != "none":
        kind = "nothing"
    elif support_value == _SLI_SUPPORTED_VALUE:
        kind = "plain-case"
    elif older_value != "yes":
        raise PresentationModelError(
            f"combined none row is not a plain case and the older answer is {older_value!r}",
        )
    elif denial:
        kind = "older-yes-cover"
    elif standing_value == "no-loan-link" and not has_other_link:
        kind = "older-method"
    elif standing_value in _SLI_STANDS_IN_FOR or has_other_link:
        kind = "older-yes-cover"
    else:
        raise PresentationModelError(
            f"combined none row has no cover class for standing {standing_value!r}",
        )

    stands_in_for: list[str] | None = None
    if kind == "older-method":
        stands_in_for = [_SLI_METHOD_SENTENCE]
    elif kind == "older-yes-cover":
        # The cover names the reason this form's own standing leaves open
        # (missing detail, a withdrawal, and so on) whenever the standing
        # itself names one -- a denial elsewhere on the form never displaces
        # that reason (Track 2 repair, defect 1). The denial sentence is
        # used only when the standing itself has nothing else to name
        # (the whole-form "no current affirmed inclusion" case), and only
        # when a denial is in fact what is current.
        sentence = _SLI_STANDS_IN_FOR.get(str(standing_value))
        if sentence is None:
            if not denied_borrowings:
                raise PresentationModelError(
                    f"cover row has no stands-in-for sentence for standing {standing_value!r}",
                )
            sentence = _SLI_DENIAL_STANDS
        stands_in_for = [sentence]

    recorded: list[dict[str, str]] = []
    if kind in ("plain-case", "nothing") and older_value == "yes":
        recorded.append(_sli_not_used(
            str(older_finding.get("id")), f"{_SLI_NOT_USED} Older yes on this form.",
        ))
    if kind == "nothing" and support_value == _SLI_SUPPORTED_VALUE:
        for item in current_answers:
            if item["factType"] not in _SLI_LINK_TYPES:
                continue
            recorded.append(_sli_recorded_line(item, denied=False))
    if kind == "older-yes-cover" and denied_borrowings:
        for item in current_answers:
            if item["factType"] not in (_SLI_LOAN_FACT_TYPE, _SLI_ENROLL_FACT_TYPE):
                continue
            # Scoped to the denied borrowing's own answers (Track 2 repair,
            # defect 1): an affirmed borrowing's answers on the same form
            # never carry another borrowing's denial wording.
            item_borrowing = current_borrowing_by_finding.get(item["findingId"])
            if item_borrowing not in denied_borrowings:
                continue
            recorded.append(_sli_recorded_line(item, denied=True))
    recorded.sort(key=lambda item: item["findingId"])

    basis: dict[str, Any] | None = None
    if kind == "plain-case":
        if support_finding is None:
            raise PresentationModelError("plain-case-supported row has no support publication to walk")
        basis = _sli_support_basis(
            support_finding, resolved_members=resolved_members, publications_by_id=publications_by_id,
            state=state, fact_map=fact_map,
        )
    elif kind in ("older-yes-cover", "older-method"):
        if not current_older or older_value != "yes":
            raise PresentationModelError("a cover credit has no current older yes")
        if stands_in_for is None:
            raise PresentationModelError("a cover credit has nothing it stands in for")
        basis = _sli_cover_basis(
            combined_finding, resolved_members=resolved_members, stands_in_for=stands_in_for,
            older_source=current_older[0],
        )

    account = {
        "said": {"olderAnswer": older_answer, "current": current_answers, "history": history},
        "used": {
            "kind": kind,
            "combined": combined_value,
            "combinedFindingId": str(combined_finding.get("id")),
        },
        "recordedNotUsed": recorded,
    }
    return account, basis
