"""Mortgage borrowing explanation: current borrowing and report support."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Sequence, cast

from packages.derivation.presentation.shared import (
    PresentationModelError,
    _mortgage_answer_description,
    _recorded_entity_label,
    _statement_label,
)
from packages.derivation.presentation.topics.mortgage.constants import (
    _MORTGAGE_BORROWING_EXPLANATION_VERSION,
    _MORTGAGE_BOX1_FACT_TYPE,
    _MORTGAGE_BOX_FACT_TYPES,
    _MORTGAGE_BOX_NUMBERS,
    _MORTGAGE_LOCAL_FACT_TYPES,
    _MORTGAGE_REPORT_LINK_TYPES,
    _MORTGAGE_SHARED_CONFLICTS,
)
from packages.derivation.presentation.walk import _numeric_value
from packages.kernel.currency import CurrencyView
from packages.kernel.findings import FindingState


def _mortgage_support_slot(fact_type_id: str, keys: Mapping[str, Any]) -> str:
    """Name one recorded-claim slot. Extra identity keys keep sibling facts distinct."""
    extra = [
        (name, keys[name]) for name in sorted(keys)
        if name not in {"borrowing", "tax-year"}
        and isinstance(keys.get(name), str) and keys[name]
    ]
    if not extra:
        return fact_type_id
    packed = ",".join(f"{name}={value}" for name, value in extra)
    return f"{fact_type_id}|{packed}"


def _mortgage_claim_statement_label(keys: Mapping[str, Any], state: FindingState) -> str | None:
    """Card heading for a claim that belongs to one statement, or none.

    The report card joins the recorded statement label, the recorded payer
    label, and the tax year, dropping any part that is blank. A claim with a
    statement identity uses that same heading. A borrowing-wide claim has no
    statement key and stays unlabeled.
    """
    statement = keys.get("statement")
    if not isinstance(statement, str) or not statement:
        return None
    label_keys = {
        name: value for name, value in keys.items()
        if isinstance(name, str) and isinstance(value, str)
    }
    recorded = _statement_label(label_keys, state)
    parts = [recorded.get("statement"), recorded.get("lender"), recorded.get("taxYear")]
    label = ", ".join(part for part in parts if part)
    return label or None


def _mortgage_borrowing_adopted(resolved_members: Sequence[Mapping[str, Any]]) -> bool:
    return any(
        member.get("id") == "tax.us.2025.mortgage-borrowing" and member.get("version") == "v1"
        and member.get("schema") == "bundle.v1" for member in resolved_members
    )




def _collect_report_rows(
    current_findings: Sequence[tuple[str, Mapping[str, Any], Any]], state: FindingState,
) -> tuple[
    dict[tuple[str, str, str], dict[str, Any]],
    dict[tuple[str, str, str, str], dict[str, Any]],
    list[dict[str, Any]],
]:
    """Seed one row per current box 1 report and per current report relationship."""
    source_reports: dict[tuple[str, str, str], dict[str, Any]] = {}
    for source_id, source, source_fact in current_findings:
        if source_fact is None or source_fact.fact_type_id != _MORTGAGE_BOX1_FACT_TYPE:
            continue
        keys = dict(source_fact.keys)
        payer, statement, tax_year = (keys.get(key) for key in ("payer", "statement", "tax-year"))
        if not all(isinstance(item, str) and item for item in (payer, statement, tax_year)):
            raise PresentationModelError("current Form 1098 box 1 source has incomplete identity")
        source_ident = (str(payer), str(statement), str(tax_year))
        if source_ident in source_reports:
            raise PresentationModelError("multiple current Form 1098 box 1 findings share one exact report identity")
        entity_label = _statement_label(keys, state)
        source_reports[source_ident] = {
            "payer": source_ident[0], "statement": source_ident[1], "taxYear": source_ident[2],
            "statementLabel": entity_label,
            "reportedInterest": {"findingId": source_id, "value": source.get("value")},
            "boxObservations": [],
            "reasonChain": None, "localAnswers": [], "relationships": [], "effectiveAnswers": [],
            "paymentComparisons": [],
        }
    reports: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    orphan_relationships: list[dict[str, Any]] = []
    for finding_id, finding, fact in current_findings:
        if fact is not None and fact.fact_type_id in _MORTGAGE_BOX_FACT_TYPES and fact.fact_type_id != _MORTGAGE_BOX1_FACT_TYPE:
            keys = dict(fact.keys)
            report_ident = (keys.get("payer"), keys.get("statement"), keys.get("tax-year"))
            if report_ident in source_reports:
                source_reports[report_ident]["boxObservations"].append({
                    "findingId": finding_id, "factType": fact.fact_type_id,
                    "value": finding.get("value"),
                })
        if fact is None or fact.fact_type_id not in _MORTGAGE_REPORT_LINK_TYPES:
            continue
        keys = dict(fact.keys)
        if not all(isinstance(keys.get(key), str) and keys[key] for key in ("payer", "statement", "tax-year", "borrowing")):
            raise PresentationModelError("current mortgage report relationship has incomplete identity")
        relationship_ident = (keys["borrowing"], keys["payer"], keys["statement"], keys["tax-year"])
        report_ident = (relationship_ident[1], relationship_ident[2], relationship_ident[3])
        relationship = {"borrowing": relationship_ident[0], "findingId": finding_id, "factType": fact.fact_type_id,
                        "response": str(finding.get("value")),
                        "disposition": _MORTGAGE_REPORT_LINK_TYPES[fact.fact_type_id]}
        if report_ident in source_reports:
            source_reports[report_ident]["relationships"].append(relationship)
        else:
            orphan_relationships.append({**relationship, "payer": relationship_ident[1], "statement": relationship_ident[2], "taxYear": relationship_ident[3]})
        row = reports.setdefault(relationship_ident, {"borrowing": relationship_ident[0], "report": {
            "payer": relationship_ident[1], "statement": relationship_ident[2], "taxYear": relationship_ident[3],
            "relationship": relationship,
            "reportedInterest": None, "reasonChain": None, "localAnswers": [], "effectiveAnswers": [],
            "paymentComparisons": [],
        }})
        existing = row["report"]["relationship"]
        if existing["factType"] != fact.fact_type_id:
            raise PresentationModelError("multiple current mortgage relationship outcomes for one report and borrowing")
        box1 = [
            (source_id, source, source_fact) for source_id, source, source_fact in current_findings
            if source_fact is not None and source_fact.fact_type_id == _MORTGAGE_BOX1_FACT_TYPE
            and dict(source_fact.keys) == {"payer": relationship_ident[1], "statement": relationship_ident[2], "tax-year": relationship_ident[3]}
        ]
        if len(box1) > 1:
            raise PresentationModelError("multiple current box 1 sources for one exact report")
        if box1:
            source_id, source, _ = box1[0]
            row["report"]["reportedInterest"] = {"findingId": source_id, "value": source.get("value")}
        local = [
            (source_id, source, source_fact) for source_id, source, source_fact in current_findings
            if source_fact is not None and source_fact.fact_type_id in _MORTGAGE_LOCAL_FACT_TYPES
            and dict(source_fact.keys) == {"payer": relationship_ident[1], "statement": relationship_ident[2], "tax-year": relationship_ident[3]}
        ]
        row["report"]["localAnswers"] = [
            {"findingId": source_id, "factType": source_fact.fact_type_id, "value": source.get("value"),
             "title": _mortgage_answer_description(source_fact.fact_type_id, source.get("value"), state)[0],
             "valueLabel": _mortgage_answer_description(source_fact.fact_type_id, source.get("value"), state)[1]}
            for source_id, source, source_fact in sorted(local, key=lambda item: (item[2].fact_type_id, item[0]))
        ]
        if report_ident in source_reports:
            source_reports[report_ident]["localAnswers"] = list(row["report"]["localAnswers"])

    for report_ident, report in source_reports.items():
        if report["localAnswers"]:
            continue
        exact_keys = {"payer": report_ident[0], "statement": report_ident[1], "tax-year": report_ident[2]}
        report["localAnswers"] = [
            {"findingId": source_id, "factType": source_fact.fact_type_id, "value": source.get("value"),
             "title": _mortgage_answer_description(source_fact.fact_type_id, source.get("value"), state)[0],
             "valueLabel": _mortgage_answer_description(source_fact.fact_type_id, source.get("value"), state)[1]}
            for source_id, source, source_fact in sorted(
                [(source_id, source, source_fact) for source_id, source, source_fact in current_findings
                 if source_fact is not None and source_fact.fact_type_id in _MORTGAGE_LOCAL_FACT_TYPES
                 and dict(source_fact.keys) == exact_keys],
                key=lambda item: (item[2].fact_type_id, item[0]),
            )
        ]
    return source_reports, reports, orphan_relationships


def _attach_derived_answers(
    source_reports: dict[tuple[str, str, str], dict[str, Any]],
    reports: dict[tuple[str, str, str, str], dict[str, Any]],
    *, publications: Sequence[Any], resolved_members: Sequence[Mapping[str, Any]],
    fact_map: Mapping[str, Any], state: FindingState,
) -> None:
    """Attach each report's reason chain and the effective answers it supports."""
    derived: list[Mapping[str, Any]] = []
    reason_findings: list[Mapping[str, Any]] = []
    for publication in publications:
        finding = publication.finding
        if not isinstance(finding, Mapping) or not isinstance(finding.get("symbol"), str):
            continue
        symbol = finding["symbol"]
        if symbol.startswith("tax.us.2025.f1098.effective-"):
            derived.append(finding)
        elif symbol.startswith("tax.us.2025.f1098.residence-interest-reason|"):
            reason_findings.append(finding)
    for report_ident, report in source_reports.items():
        report_source_id = report["reportedInterest"]["findingId"]
        matching_reasons = [
            finding for finding in reason_findings
            if any(isinstance(pin, Mapping) and pin.get("role") == "input" and pin.get("id") == report_source_id
                   for pin in cast(Sequence[Any], finding.get("pins", []) or []))
        ]
        if len(matching_reasons) > 1:
            raise PresentationModelError("multiple current mortgage reason results pin one exact report source")
        if matching_reasons:
            reason = matching_reasons[0]
            report["reasonChain"] = {"findingId": reason.get("id"), "value": reason.get("value"),
                                      "pins": list(reason.get("pins", []))}
    effective_outputs = {
        str(member.get("publishes")): member
        for member in resolved_members
        if isinstance(member.get("publishes"), str)
        and member["publishes"].startswith("tax.us.2025.f1098.effective-")
    }
    for relationship_ident, row in reports.items():
        report_ident = (relationship_ident[1], relationship_ident[2], relationship_ident[3])
        report_keys = {"payer": relationship_ident[1], "statement": relationship_ident[2], "tax-year": relationship_ident[3], "borrowing": relationship_ident[0]}
        for derived_finding in derived:
            output = str(derived_finding["symbol"]).partition("|")[0]
            declaration = effective_outputs.get(output)
            subject = declaration.get("subject") if isinstance(declaration, Mapping) else None
            subject_type = subject.get("id") if isinstance(subject, Mapping) else None
            subject_keys = report_keys if subject_type == "tax.us.2025.f1098.borrowing-inclusion" else {
                key: value for key, value in report_keys.items() if key != "borrowing"
            }
            subject_facts = [fact for fact in fact_map.values()
                             if subject_type is not None and fact.fact_type_id == subject_type
                             and dict(fact.keys) == subject_keys]
            if (len(subject_facts) == 1
                    and derived_finding.get("symbol") == f"{output}|{subject_facts[0].fact_id}"):
                # The complete expected symbol comes from the declaration's
                # output and its exact existing subject fact identity. The
                # selected local branch need not have read/pinned that subject.
                finding_id = cast(str, derived_finding.get("id"))
                row["report"]["effectiveAnswers"].append({
                    "findingId": finding_id, "factType": output,
                    "value": derived_finding.get("value"), "pins": list(derived_finding.get("pins", [])),
                    "title": _mortgage_answer_description(output, derived_finding.get("value"), state)[0],
                    "valueLabel": _mortgage_answer_description(output, derived_finding.get("value"), state)[1],
                })
                if report_ident in source_reports:
                    source_reports[report_ident]["effectiveAnswers"].append({
                        "borrowing": relationship_ident[0], "findingId": finding_id,
                        "factType": output, "value": derived_finding.get("value"),
                        "pins": list(derived_finding.get("pins", [])),
                        "title": _mortgage_answer_description(output, derived_finding.get("value"), state)[0],
                        "valueLabel": _mortgage_answer_description(output, derived_finding.get("value"), state)[1],
                    })
                continue
            # For non-subject-scoped outputs, an actual exact inclusion pin is
            # still required to establish the report/borrowing relationship.
            matching_link = False
            for pin in cast(Sequence[Any], derived_finding.get("pins", []) or []):
                pin_source_id = pin.get("id") if isinstance(pin, Mapping) else None
                pin_source = state.findings.get(pin_source_id) if isinstance(pin_source_id, str) else None
                source_fact = fact_map.get(str(pin_source["fact_id"])) if isinstance(pin_source, Mapping) else None
                if source_fact is not None and source_fact.fact_type_id == "tax.us.2025.f1098.borrowing-inclusion" and dict(source_fact.keys) == report_keys:
                    matching_link = True
                    break
            if not matching_link:
                continue
            finding_id = cast(str, derived_finding.get("id"))
            row["report"]["effectiveAnswers"].append({
                "findingId": finding_id, "factType": str(derived_finding["symbol"]).partition("|")[0],
                "value": derived_finding.get("value"), "pins": list(derived_finding.get("pins", [])),
                "title": _mortgage_answer_description(str(derived_finding["symbol"]).partition("|")[0], derived_finding.get("value"), state)[0],
                "valueLabel": _mortgage_answer_description(str(derived_finding["symbol"]).partition("|")[0], derived_finding.get("value"), state)[1],
            })
            if report_ident in source_reports:
                source_reports[report_ident]["effectiveAnswers"].append({
                    "borrowing": relationship_ident[0], "findingId": finding_id,
                    "factType": str(derived_finding["symbol"]).partition("|")[0],
                    "value": derived_finding.get("value"), "pins": list(derived_finding.get("pins", [])),
                    "title": _mortgage_answer_description(str(derived_finding["symbol"]).partition("|")[0], derived_finding.get("value"), state)[0],
                    "valueLabel": _mortgage_answer_description(str(derived_finding["symbol"]).partition("|")[0], derived_finding.get("value"), state)[1],
                })
        row["report"]["effectiveAnswers"].sort(key=lambda item: item["factType"])


def _attach_payment_comparisons(
    source_reports: dict[tuple[str, str, str], dict[str, Any]],
    reports: dict[tuple[str, str, str, str], dict[str, Any]],
    *, state: FindingState, currency: CurrencyView, fact_map: Mapping[str, Any],
) -> None:
    """Attach the current payment-comparison answers to their reports."""
    from packages.tax.mortgage_borrowing_recording import current_mortgage_payment_comparison_applicability

    comparison_readings = current_mortgage_payment_comparison_applicability(
        (), None, state=state, currency=currency, lattice=fact_map,
    )
    # The applicability reader emits comparisons in finding-id order.
    for reading in comparison_readings:
        statement = reading.get("statement")
        if not isinstance(statement, Mapping):
            continue
        report_key_values = [statement.get(key) for key in ("payer", "statement", "tax-year")]
        if not all(isinstance(item, str) and item for item in report_key_values):
            continue
        report_ident = cast(tuple[str, str, str], tuple(report_key_values))
        reading_finding_id = reading.get("finding_id")
        comparison_finding = state.findings.get(reading_finding_id) if isinstance(reading_finding_id, str) else None
        comparison_evidence_ids = comparison_finding.get("evidence_ids") if comparison_finding is not None else None
        comparison_evidence_id = (comparison_evidence_ids[0] if isinstance(comparison_evidence_ids, list)
                                  and len(comparison_evidence_ids) == 1 else None)
        evidence = state.evidence.get(comparison_evidence_id) if isinstance(comparison_evidence_id, str) else None
        evidence_value = evidence.evidence if evidence is not None else {}
        evidence_content_raw = evidence_value.get("content", {}) if isinstance(evidence_value, Mapping) else {}
        evidence_content = evidence_content_raw if isinstance(evidence_content_raw, Mapping) else {}
        peer = evidence_content.get("peer_statement")
        peer_available = isinstance(peer, Mapping) and all(
            isinstance(peer.get(key), str) and peer.get(key)
            for key in ("payer", "statement", "tax-year")
        )
        if not peer_available:
            peer = None
        fact = fact_map.get(str(reading.get("fact_id")))
        fact_type_id = fact.fact_type_id if fact is not None else ""
        title, value_label = _mortgage_answer_description(fact_type_id, reading.get("value"), state)
        comparison_support = reading.get("comparison_support")
        support_ids: list[str] = []
        if isinstance(comparison_support, Mapping):
            for report_support in comparison_support.get("reports", []):
                if isinstance(report_support, Mapping):
                    for key in ("box1_finding_id", "inclusion_finding_id"):
                        if isinstance(report_support.get(key), str):
                            support_ids.append(report_support[key])
            if isinstance(comparison_support.get("recognition_finding_id"), str):
                support_ids.append(comparison_support["recognition_finding_id"])
        applicability = reading.get("applicability")
        if not peer_available:
            explanation = ("This recorded comparison cannot be used because the peer report identity is unavailable. "
                           "No answer about whether the payments are separate has been inferred.")
        elif applicability != "current":
            explanation = ("This saved answer no longer matches the current report, source, link, or recognition support. "
                           "It is not used; review the current pair and answer again if it still applies.")
        elif reading.get("value") == "different-payments":
            explanation = "This answer affirms that all payments on this report are separate from the named peer report."
        elif reading.get("value") == "copy-or-correction":
            explanation = "This report is a copy or correction; correct the existing report instead of adding its payments again."
        elif reading.get("value") == "cannot-tell":
            explanation = "The payment comparison is uncertain, so the two-report total is withheld."
        else:
            explanation = "This payment-comparison answer was withdrawn and does not support a total."
        entry = {
            "findingId": reading.get("finding_id"), "value": reading.get("value"), "title": title,
            "valueLabel": value_label, "peer": dict(cast(Mapping[str, Any], peer)) if peer_available else None,
            "peerIdentityStatus": "present" if peer_available else "unavailable",
            "applicability": applicability, "supportFindingIds": sorted(set(support_ids)),
            "explanation": explanation,
        }
        if report_ident in source_reports:
            source_reports[report_ident]["paymentComparisons"].append(entry)
        for relationship_ident, report_row in reports.items():
            if relationship_ident[1:] == report_ident and relationship_ident[0] == reading.get("borrowing"):
                report_row["report"]["paymentComparisons"].append(entry)


def _current_support(
    current_findings: Sequence[tuple[str, Mapping[str, Any], Any]], state: FindingState,
) -> dict[str, dict[str, Any]]:
    """Current mortgage claims per borrowing, keyed by explanation slot."""
    support: dict[str, dict[str, Any]] = {}
    for finding_id, finding, fact in current_findings:
        if fact is None:
            continue
        keys = dict(fact.keys)
        borrowing = keys.get("borrowing")
        if not isinstance(borrowing, str):
            continue
        if (fact.fact_type_id.startswith("tax.us.2025.mortgage.")
                or fact.fact_type_id in {
                    "tax.us.2025.f1098.borrowing-year-ceiling",
                    "tax.us.2025.mortgage.continuing-borrowing",
                    "tax.us.2025.mortgage.continuing-borrowing-denied",
                    "tax.us.2025.mortgage.continuing-borrowing-unresolved",
                    "tax.us.2025.mortgage.continuing-borrowing-withdrawn",
                }):
            slot = _mortgage_support_slot(fact.fact_type_id, keys)
            bucket = support.setdefault(borrowing, {})
            if slot in bucket:
                raise PresentationModelError(
                    "multiple current mortgage claims share one explanation slot"
                )
            title, value_label = _mortgage_answer_description(fact.fact_type_id, finding.get("value"), state)
            claim: dict[str, Any] = {
                "findingId": finding_id, "value": finding.get("value"), "keys": keys,
                "title": title, "valueLabel": value_label,
            }
            statement_label = _mortgage_claim_statement_label(keys, state)
            if statement_label is not None:
                claim["statementLabel"] = statement_label
            bucket[slot] = claim
    return support


def _attach_answer_conflicts(
    source_reports: dict[tuple[str, str, str], dict[str, Any]],
    reports: dict[tuple[str, str, str, str], dict[str, Any]],
    support: Mapping[str, Mapping[str, Any]], state: FindingState,
) -> None:
    """Name each place a report's local answer disagrees with the shared answer."""
    conflicts_by_report: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for relationship_ident, row in reports.items():
        borrowing = relationship_ident[0]
        borrowing_label = _recorded_entity_label(borrowing, state)
        borrowing_answers = support.get(borrowing, {})
        conflicts = []
        # Keep conflicts in the same question order as the local answers.
        for local in row["report"]["localAnswers"]:
            shared_type, question, normalization = _MORTGAGE_SHARED_CONFLICTS.get(
                str(local["factType"]), ("", "", None))
            shared = borrowing_answers.get(shared_type)
            if not shared_type or shared is None:
                continue
            local_value = normalization.get(local["value"], local["value"]) if normalization else local["value"]
            if local_value == shared["value"]:
                continue
            conflicts.append({
                "question": question,
                "borrowing": borrowing,
                "borrowingLabel": borrowing_label,
                "local": {"scope": "this exact Form 1098", "findingId": local["findingId"],
                          "factType": local["factType"], "value": local["value"],
                          "valueLabel": local.get("valueLabel")},
                "shared": {
                    "scope": f"this named borrowing ({borrowing_label}) for 2025",
                    "findingId": shared["findingId"],
                    "factType": shared_type, "value": shared["value"],
                    "valueLabel": shared.get("valueLabel"),
                },
                "correctionGuidance": (
                    "Review both answers. Correct the answer at the scope where it is wrong; "
                    "the application does not choose which account is accurate."
                ),
            })
        row["report"]["answerConflicts"] = conflicts
        report_ident = (relationship_ident[1], relationship_ident[2], relationship_ident[3])
        if report_ident in source_reports:
            conflicts_by_report.setdefault(report_ident, []).extend(conflicts)
    for report_ident, merged in conflicts_by_report.items():
        merged.sort(key=lambda item: (
            str(item["local"]["factType"]), item["borrowing"],
            str(item["local"]["findingId"]), str(item["shared"]["findingId"]),
        ))
        source_reports[report_ident]["answerConflicts"] = merged


def _line8a_consumption(
    source_reports: dict[tuple[str, str, str], dict[str, Any]],
    reports: dict[tuple[str, str, str, str], dict[str, Any]],
    orphan_relationships: Sequence[Mapping[str, Any]],
    *, publications: Sequence[Any], dispositions: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], set[str]]:
    """Mark answers the published line 8a consumed; return its rows and consumed ids."""
    # Keep saved pins, findings, dispositions and content in their source
    # sequence (the producing finding, run ledger or resolved package).
    amounts = [dict(row) for row in dispositions if row.get("artifact_id") == "tax.us.2025.rule.f1098-line8a"]
    if (source_reports or orphan_relationships) and len(amounts) != 1:
        raise PresentationModelError(f"mortgage report projection requires one exact line-8a disposition, found {len(amounts)}")
    # Preserve the actual published line-8a finding separately from the run
    # disposition. A disposition says whether the producer ran; it is not the
    # numeric result or its consumed provenance. Inapplicable/blocked results
    # have no publication and are deliberately not filled from a subtotal.
    line8a_findings: list[dict[str, Any]] = []
    for publication in publications:
        finding = publication.finding
        if not isinstance(finding, Mapping) or finding.get("symbol") != "tax.us.2025.schedule-a.line8a":
            continue
        saved_finding = dict(finding)
        saved_finding["value"] = _numeric_value(
            finding.get("value"), symbol="tax.us.2025.schedule-a.line8a"
        )
        line8a_findings.append(saved_finding)
    published_by_id = {
        str(publication.finding["id"]): publication.finding
        for publication in publications
        if isinstance(publication.finding, Mapping) and isinstance(publication.finding.get("id"), str)
    }
    consumed_ids: set[str] = set()
    pending = [str(pin["id"]) for finding in line8a_findings
               for pin in finding.get("pins", []) if isinstance(pin, Mapping) and isinstance(pin.get("id"), str)]
    while pending:
        finding_id = pending.pop()
        if finding_id in consumed_ids:
            continue
        consumed_ids.add(finding_id)
        upstream = published_by_id.get(finding_id)
        if isinstance(upstream, Mapping):
            pending.extend(str(pin["id"]) for pin in upstream.get("pins", [])
                           if isinstance(pin, Mapping) and isinstance(pin.get("id"), str))
    for row in reports.values():
        for answer in row["report"]["effectiveAnswers"]:
            answer["consumption"] = "consumed" if answer["findingId"] in consumed_ids else "available-not-consumed"
    for report in source_reports.values():
        # Order the assembled rows here. The current-finding walk also
        # selects rows, so reordering that walk could change membership.
        report["boxObservations"].sort(
            key=lambda item: (_MORTGAGE_BOX_NUMBERS[item["factType"]], item["findingId"]),
        )
        report["relationships"].sort(
            key=lambda item: (item["borrowing"], item["factType"], item["findingId"]),
        )
        report["effectiveAnswers"].sort(
            key=lambda item: (item["borrowing"], item["factType"], item["findingId"]),
        )
        for answer in report["effectiveAnswers"]:
            answer["consumption"] = "consumed" if answer["findingId"] in consumed_ids else "available-not-consumed"
    return amounts, line8a_findings, consumed_ids


def _calculation_chain(
    publications: Sequence[Any], dispositions: Sequence[Mapping[str, Any]],
    resolved_members: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """The saved publications, dispositions and content behind the line 8a chain."""
    chain_publications = []
    for publication in publications:
        finding = publication.finding
        if not isinstance(finding, Mapping) or not isinstance(finding.get("symbol"), str):
            continue
        symbol = finding["symbol"]
        if (symbol.startswith("tax.us.2025.mortgage.")
                or symbol.startswith("tax.us.2025.f1098.effective-")
                or symbol.startswith("tax.us.2025.f1098.residence-interest-reason|")
                or symbol.startswith("tax.us.2025.f1098.principal-within-ceiling|")
                or symbol == "tax.us.2025.schedule-a.line8a"):
            chain_publications.append(dict(finding))
    chain_output_prefixes = (
        "tax.us.2025.mortgage.", "tax.us.2025.f1098.effective-",
        "tax.us.2025.f1098.residence-interest-reason", "tax.us.2025.f1098.principal-within-ceiling",
    )
    chain_rule_ids = {str(member["id"]) for member in resolved_members
                      if isinstance(member.get("id"), str)
                      and (member.get("publishes") == "tax.us.2025.schedule-a.line8a"
                           or isinstance(member.get("publishes"), str)
                           and member["publishes"].startswith(chain_output_prefixes))}
    chain_dispositions = [dict(row) for row in dispositions if row.get("artifact_id") in chain_rule_ids]
    chain_content = [dict(member) for member in resolved_members
                     if member.get("id") in chain_rule_ids
                     or member.get("id") == "tax.us.2025.f1098.mortgage-interest-limit"]
    return {"publications": chain_publications, "dispositions": chain_dispositions,
            "resolvedContent": chain_content}


def _mortgage_borrowing_explanation(
    *, run_id: str, workspace_revision: int | None, resolved_members: Sequence[Mapping[str, Any]], state: FindingState,
    publications: Sequence[Any], dispositions: Sequence[Mapping[str, Any]], currency: CurrencyView,
) -> dict[str, Any] | None:
    """Project current borrowing/report support from this run's recorded state.

    This block is intentionally a bounded evidence ledger, not an eligibility
    calculation. Every row is keyed from a current recorded fact identity; no
    report identity is parsed from a display suffix and no workspace is read.
    ``currency`` is the run's current/displaced view, computed by the caller
    where the explanation runs.
    """
    from packages.kernel.facts import facts_of

    if not _mortgage_borrowing_adopted(resolved_members):
        return None

    fact_map = facts_of(state.fact_state)
    current = currency.current_finding_ids
    current_findings = [
        (finding_id, state.findings[finding_id], fact_map.get(str(state.findings[finding_id].get("fact_id"))))
        for finding_id in current if finding_id in state.findings
    ]
    source_reports, reports, orphan_relationships = _collect_report_rows(current_findings, state)
    if not reports and not source_reports and not orphan_relationships:
        return None
    _attach_derived_answers(
        source_reports, reports, publications=publications, resolved_members=resolved_members,
        fact_map=fact_map, state=state,
    )
    _attach_payment_comparisons(source_reports, reports, state=state, currency=currency, fact_map=fact_map)
    support = _current_support(current_findings, state)
    _attach_answer_conflicts(source_reports, reports, support, state)
    amounts, line8a_findings, consumed_ids = _line8a_consumption(
        source_reports, reports, orphan_relationships, publications=publications, dispositions=dispositions,
    )
    calculation_chain = _calculation_chain(publications, dispositions, resolved_members)
    consumed_by_borrowing = {
        borrowing: sorted(claim["findingId"] for claim in claims.values()
                          if claim["findingId"] in consumed_ids)
        for borrowing, claims in support.items()
    }
    return {
        "schema": _MORTGAGE_BORROWING_EXPLANATION_VERSION,
        "runId": run_id,
        "workspaceRevision": workspace_revision,
        "reports": [row for _, row in sorted(source_reports.items())],
        "orphanRelationships": sorted(orphan_relationships, key=lambda item: (
            item["payer"], item["statement"], item["taxYear"], item["borrowing"],
            item["factType"], item["findingId"],
        )),
        "line8aDispositions": amounts,
        "line8aFindings": line8a_findings,
        "calculationChain": calculation_chain,
        "groups": [{"borrowing": borrowing,
                    "borrowingLabel": _recorded_entity_label(borrowing, state),
                    "recordedApplicableClaims": dict(sorted(support.get(borrowing, {}).items())),
                    "consumedFindingIds": consumed_by_borrowing.get(borrowing, []),
                    "reportKeys": [{"payer": relationship_ident[1], "statement": relationship_ident[2], "taxYear": relationship_ident[3]}
                                   for relationship_ident in sorted(reports) if relationship_ident[0] == borrowing and (relationship_ident[1], relationship_ident[2], relationship_ident[3]) in source_reports]}
                   for borrowing in sorted({relationship_ident[0] for relationship_ident in reports} | set(support))],
    }
