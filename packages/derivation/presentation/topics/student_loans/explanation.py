"""Schedule 1 line 21 (student loan interest) explanation data.

The assumption tree carries what was answered, assumed and left open on each
qualification node. This block carries only what the tree lacks: statement and
loan names, box 1 amounts, which route counted a statement, the borrowing
answers a correction can change, and the line's worked figures.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Sequence

from packages.derivation.presentation.shared import (
    PresentationModelError,
    _recorded_entity_label,
    _sli_statement_identity,
    _statement_label,
)
from packages.derivation.presentation.topics.student_loans.constants import (
    LINE21_EXPLANATION_VERSION,
    _SLI_AMOUNT_FACT_TYPE,
    _SLI_BOX1_FACT_TYPE,
    _SLI_DECLARED_PROPOSITION,
    _SLI_FILING_STATUS_FACT_TYPE,
    _SLI_FINANCING_FACT_TYPE,
    _SLI_INCLUSION_FACT_TYPE,
    _SLI_LINE1_SUBTOTAL_SYMBOL,
    _SLI_LINE21_SYMBOL,
    _SLI_OLDER_SYMBOL,
    _SLI_QUALIFICATION_RULE_ID,
    _SLI_QUALIFICATION_SYMBOL,
    _SLI_QUALIFIED_INTEREST_SYMBOL,
    _SLI_CONCLUSION_SYMBOL,
    _SLI_STATEMENT_LINK_TYPES,
    _SLI_BORROWING_ANSWER_TYPES,
    _SLI_SUPPORT_RULE_ID,
    _SLI_TOTAL_INCOME_SYMBOL,
    _SLI_WORKSHEET_STANDING_SYMBOL,
)
from packages.derivation.presentation.walk import _numeric_value
from packages.kernel.facts import fact_id_for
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


def _sli_statement_links(
    identity: tuple[str, str, str], *, state: FindingState, wide_map: Mapping[str, Any],
    current: frozenset[str], displaced: set[str],
) -> dict[str, str]:
    """Each borrowing this form ever named, with what its link says now."""
    links: dict[str, str] = {}
    for finding_id in current | displaced:
        finding = state.findings.get(finding_id)
        fact = wide_map.get(str(finding.get("fact_id"))) if finding is not None else None
        if fact is None or fact.fact_type_id not in _SLI_STATEMENT_LINK_TYPES:
            continue
        keys = dict(fact.keys)
        if (keys.get("lender"), keys.get("statement"), keys.get("tax-year")) != identity:
            continue
        borrowing = keys.get("borrowing")
        if not isinstance(borrowing, str) or not borrowing:
            continue
        if finding_id in current:
            links[borrowing] = _SLI_STATEMENT_LINK_TYPES[fact.fact_type_id]
        else:
            links.setdefault(borrowing, "not-current")
    return links


def _sli_financed(
    borrowing: str, *, state: FindingState, wide_map: Mapping[str, Any], current: frozenset[str],
) -> str:
    """What the current financing links say this borrowing paid for."""
    schooling: set[str] = set()
    for finding_id in current:
        finding = state.findings.get(finding_id)
        fact = wide_map.get(str(finding.get("fact_id"))) if finding is not None else None
        if fact is None or fact.fact_type_id != _SLI_FINANCING_FACT_TYPE:
            continue
        keys = dict(fact.keys)
        if keys.pop("borrowing", None) != borrowing:
            continue
        schooling.add(", ".join(_recorded_entity_label(str(keys[name]), state) for name in sorted(keys)))
    return "; ".join(sorted(schooling))


def _sli_loan_names(
    borrowings: Sequence[str], *, state: FindingState, wide_map: Mapping[str, Any], current: frozenset[str],
) -> dict[str, str]:
    """A name per borrowing on one form. Loans that share a label stay apart."""
    names = {borrowing: _recorded_entity_label(borrowing, state) for borrowing in borrowings}
    shared = {name for name in names.values() if list(names.values()).count(name) > 1}
    for borrowing, name in names.items():
        financed = _sli_financed(borrowing, state=state, wide_map=wide_map, current=current)
        if name in shared and financed:
            names[borrowing] = f"{name} (financed {financed})"
    for name in sorted({name for name in names.values() if list(names.values()).count(name) > 1}):
        number = 0
        for borrowing in sorted(b for b, found in names.items() if found == name):
            number += 1
            while f"{name} ({number})" in names.values():
                number += 1
            names[borrowing] = f"{name} ({number})"
    return names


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


def _sli_answer_proposition(finding: Mapping[str, Any], fact_type_id: str, state: FindingState) -> str:
    """The sentence the person was shown, or the declared one when none was saved."""
    for evidence_id in finding.get("evidence_ids") or ():
        lifecycle = state.evidence.get(evidence_id)
        body = lifecycle.evidence if lifecycle is not None else None
        content = body.get("content") if isinstance(body, Mapping) else None
        context = content.get("recognition_context") if isinstance(content, Mapping) else None
        value = context.get("proposition") if isinstance(context, Mapping) else None
        if isinstance(value, str) and value:
            return value
    return _SLI_DECLARED_PROPOSITION[fact_type_id]


def _sli_borrowing_answers(
    links: Mapping[str, str], names: Mapping[str, str], *, state: FindingState,
    wide_map: Mapping[str, Any], current: frozenset[str],
) -> list[dict[str, str]]:
    """Current loan-cost and enrollment answers on borrowings this form ever named.

    A denied or unresolved link still lists its loan's answers, so they stay
    correctable; ``inclusion`` tells them apart from the statement's own loans.
    """
    answers: list[dict[str, str]] = []
    for finding_id in sorted(current):
        finding = state.findings.get(finding_id)
        fact = wide_map.get(str(finding.get("fact_id"))) if finding is not None else None
        if finding is None or fact is None or fact.fact_type_id not in _SLI_BORROWING_ANSWER_TYPES:
            continue
        borrowing = str(dict(fact.keys).get("borrowing"))
        if borrowing not in links:
            continue
        answers.append({
            "findingId": finding_id,
            "factType": fact.fact_type_id,
            "response": str(finding.get("value")),
            "proposition": _sli_answer_proposition(finding, fact.fact_type_id, state),
            "loan": names[borrowing],
            "inclusion": links[borrowing],
        })
    return answers


def _sli_qualified_by(
    box1_fact_id: str, publications_by_symbol: Mapping[str, Mapping[str, Any]],
) -> str | None:
    """Which route counted this statement, read from what the run published.

    The combined standing can still name a missing loan-cost answer on a
    statement that qualified, so it is not read here.
    """
    def value(symbol: str) -> Any:
        finding = publications_by_symbol.get(f"{symbol}|{box1_fact_id}")
        return finding.get("value") if finding is not None else None

    if value(_SLI_QUALIFICATION_SYMBOL) != "yes" or value(_SLI_WORKSHEET_STANDING_SYMBOL) != "none":
        return None
    support = value(_SLI_CONCLUSION_SYMBOL)
    if support == "qualified-by-answer":
        return "loan-qualification"
    if support == "plain-case-supported":
        return "loan-record"
    return "older-answer" if value(_SLI_OLDER_SYMBOL) == "yes" else "statement-answers"


def _sli_declared_assumptions(resolved_members: Sequence[Mapping[str, Any]]) -> tuple[list[str], list[str]]:
    """What the qualification node's declaration takes as given and leaves to the person."""
    for member in resolved_members:
        if member.get("id") == _SLI_QUALIFICATION_RULE_ID:
            layered = member["layered"]
            return [layered["node"]["description"]], list(layered["left_with_person"])
    raise PresentationModelError(f"{_SLI_QUALIFICATION_RULE_ID} is not in the adopted package")


def _sli_line21_explanation(
    *,
    run_id: str,
    workspace_revision: int | None,
    resolved_members: Sequence[Mapping[str, Any]],
    state: FindingState,
    publications: Sequence[Any],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    sections: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    if workspace_revision is None:
        return None
    if not any(member.get("id") == _SLI_SUPPORT_RULE_ID for member in resolved_members):
        return None

    from packages.kernel.currency import compute_currency
    from packages.kernel.facts import facts_of

    line21_section = next(
        (s for s in sections if s["field"].get("binds_symbol") == _SLI_LINE21_SYMBOL), None,
    )
    if line21_section is None:
        return None
    resolved = line21_section["resolved"]
    reasons = resolved.get("reasons") or []

    fact_map = facts_of(state.fact_state)
    wide_map = facts_of(state.fact_state, include_displaced=True)
    currency = compute_currency(state)
    current = currency.current_finding_ids
    displaced = set(currency.displaced_finding_ids) - set(current)

    publications_by_symbol: dict[str, Mapping[str, Any]] = {}
    for publication in publications:
        finding = publication.finding
        symbol = finding.get("symbol") if isinstance(finding, Mapping) else None
        if isinstance(symbol, str):
            publications_by_symbol[symbol] = finding

    identities: dict[tuple[str, str, str], dict[str, str]] = {}
    for finding_id in current:
        finding = state.findings.get(finding_id)
        if finding is None:
            continue
        fact = fact_map.get(str(finding.get("fact_id")))
        if fact is None or fact.fact_type_id != _SLI_BOX1_FACT_TYPE:
            continue
        identity = _sli_statement_identity(fact.keys)
        if identity is not None:
            identities.setdefault(identity, dict(fact.keys))

    reason_identities: dict[int, tuple[str, str, str] | None] = {}
    for index, reason in enumerate(reasons):
        fact_id = reason.get("factId") if isinstance(reason, Mapping) else None
        identity = None
        if isinstance(fact_id, str):
            fact = fact_map.get(fact_id)
            if fact is not None:
                identity = _sli_statement_identity(fact.keys)
                if identity is not None:
                    identities.setdefault(identity, dict(fact.keys))
        reason_identities[index] = identity

    if not identities:
        return None

    entered = {
        _sli_statement_identity(fact.keys) for finding_id in current
        if (finding := state.findings.get(finding_id)) is not None
        and (fact := fact_map.get(str(finding.get("fact_id")))) is not None
        and fact.fact_type_id == _SLI_AMOUNT_FACT_TYPE
    }
    rows: list[dict[str, Any]] = []
    qualified: list[Any] = []
    for identity in sorted(identities):
        keys = identities[identity]
        matching = sorted(index for index, found in reason_identities.items() if found == identity)
        if not matching and len(identities) == 1:
            matching = sorted(index for index, found in reason_identities.items() if found is None)
        status: dict[str, Any] = (
            {"kind": "named-by-reason", "reasonIndices": matching} if matching else {"kind": "no-reason"}
        )
        box1_fact_id = fact_id_for(_SLI_BOX1_FACT_TYPE, (
            ("lender", identity[0]), ("statement", identity[1]), ("tax-year", identity[2]),
        ))
        line1_publication = publications_by_symbol.get(_SLI_LINE1_SUBTOTAL_SYMBOL)
        amount = _sli_line1_amount_for(
            identity, line1_publication=line1_publication, state=state, fact_map=fact_map,
        )
        links = _sli_statement_links(
            identity, state=state, wide_map=wide_map, current=current, displaced=displaced)
        names = _sli_loan_names(sorted(links), state=state, wide_map=wide_map, current=current)
        row: dict[str, Any] = {
            "statementKeys": {"lender": identity[0], "statement": identity[1], "taxYear": identity[2]},
            "statementLabel": _statement_label(keys, state),
            "loans": sorted(names[borrowing] for borrowing, found in links.items() if found == "included"),
            "status": status,
            "answers": _sli_borrowing_answers(
                links, names, state=state, wide_map=wide_map, current=current),
        }
        if amount is not None:
            row["amount"] = _numeric_value(amount, symbol=f"{_SLI_BOX1_FACT_TYPE}|{box1_fact_id}")
        counted = publications_by_symbol.get(f"{_SLI_QUALIFIED_INTEREST_SYMBOL}|{box1_fact_id}")
        qualified.append(None if counted is None else _numeric_value(
            counted["value"], symbol=f"{_SLI_QUALIFIED_INTEREST_SYMBOL}|{box1_fact_id}"))
        qualified_by = _sli_qualified_by(box1_fact_id, publications_by_symbol)
        if identity in entered:
            qualified_by = "entered-amount" if counted is not None else None
            if counted is not None and status["kind"] == "no-reason":
                row["qualifiedAmount"] = qualified[-1]
        if qualified_by is not None and status["kind"] == "no-reason":
            row["qualifiedBy"] = qualified_by
            if qualified_by == "loan-record":
                row["takenAsGiven"], row["leftWithPerson"] = _sli_declared_assumptions(resolved_members)
        rows.append(row)

    block: dict[str, Any] = {
        "schema": LINE21_EXPLANATION_VERSION,
        "runId": run_id,
        "workspaceRevision": workspace_revision,
        "rows": rows,
    }

    if resolved.get("disposition") in ("published_value", "computed_zero"):
        line1_publication = publications_by_symbol.get(_SLI_LINE1_SUBTOTAL_SYMBOL)
        if line1_publication is None:
            raise PresentationModelError("a published or zero line 21 requires the worksheet line 1 publication")
        line21_finding = (resolved.get("act") or {}).get("finding") or {}
        parameters: list[dict[str, Any]] = []
        total_income: Any = None
        for pin in line21_finding.get("pins", []) or []:
            if not isinstance(pin, Mapping):
                continue
            if pin.get("role") == "parameter":
                parameter = next(
                    (m for m in resolved_members if m.get("schema") == "parameter-declaration.v1"
                     and m.get("id") == pin.get("id") and m.get("version") == pin.get("version")),
                    None,
                )
                if parameter is None:
                    raise PresentationModelError(
                        f"parameter pin {pin.get('id')!r}@{pin.get('version')!r} has no exact resolved declaration",
                    )
                values = parameter.get("values")
                if isinstance(values, Mapping):
                    filing_status = _sli_filing_status_value(state)
                    if filing_status not in values:
                        raise PresentationModelError(
                            f"parameter {pin.get('id')!r} has no entry for filing status {filing_status!r}",
                        )
                    value = values[filing_status]
                else:
                    value = values
                parameter_entry: dict[str, Any] = {"id": pin["id"], "version": pin["version"], "value": value}
                for key in ("label", "title"):
                    if isinstance(parameter.get(key), str) and parameter[key]:
                        parameter_entry[key] = parameter[key]
                        break
                parameters.append(parameter_entry)
            elif isinstance(pin.get("id"), str) and pin["id"].startswith("finding:derived:"):
                publication = publications_by_id.get(pin["id"])
                if publication is not None and publication.get("symbol") == _SLI_TOTAL_INCOME_SYMBOL:
                    total_income = publication.get("value")
        working: dict[str, Any] = {
            # The interest that qualifies. A line that is zero for another reason may leave
            # a statement open, and then shows what the statements report.
            "lineOneSubtotal": (
                _numeric_value(line1_publication["value"], symbol=_SLI_LINE1_SUBTOTAL_SYMBOL)
                if None in qualified else sum(qualified)
            ),
            "parameters": parameters,
            "value": resolved["value"],
        }
        if total_income is not None:
            working["totalIncome"] = _numeric_value(total_income, symbol=_SLI_TOTAL_INCOME_SYMBOL)
        block["working"] = working

    return block
