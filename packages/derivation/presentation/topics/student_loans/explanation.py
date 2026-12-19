"""Schedule 1 line 21 (student loan interest) explanation data."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Sequence

from packages.derivation.presentation.shared import PresentationModelError, _sli_statement_identity, _statement_label
from packages.derivation.presentation.topics.student_loans.basis import (
    _sli_filing_status_value,
    _sli_line1_amount_for,
    _sli_statement_loans,
    _sli_support_basis,
)
from packages.derivation.presentation.topics.student_loans.constants import (
    LINE21_EXPLANATION_VERSION,
    _SLI_BOX1_FACT_TYPE,
    _SLI_COMBINED_SYMBOL,
    _SLI_CONCLUSION_SYMBOL,
    _SLI_LINE1_SUBTOTAL_SYMBOL,
    _SLI_LINE21_SYMBOL,
    _SLI_OLDER_SYMBOL,
    _SLI_STANDING_SYMBOL,
    _SLI_SUPPORTED_VALUE,
    _SLI_SUPPORT_RULE_ID,
    _SLI_TOTAL_INCOME_SYMBOL,
)
from packages.derivation.presentation.topics.student_loans.policy import _sli_policy_account
from packages.derivation.presentation.topics.student_loans.said import _sli_combined_adopted
from packages.derivation.presentation.walk import _numeric_value
from packages.kernel.facts import fact_id_for
from packages.kernel.findings import FindingState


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
    combined_adopted = _sli_combined_adopted(resolved_members)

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

    rows: list[dict[str, Any]] = []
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
        support_finding = publications_by_symbol.get(f"{_SLI_CONCLUSION_SYMBOL}|{box1_fact_id}")
        standing_finding = publications_by_symbol.get(f"{_SLI_STANDING_SYMBOL}|{box1_fact_id}")
        support_value = support_finding.get("value") if support_finding is not None else None
        standing_value = standing_finding.get("value") if standing_finding is not None else None
        line1_publication = publications_by_symbol.get(_SLI_LINE1_SUBTOTAL_SYMBOL)
        amount = _sli_line1_amount_for(
            identity, line1_publication=line1_publication, state=state, fact_map=fact_map,
        )
        row: dict[str, Any] = {
            "statementLabel": _statement_label(keys, state),
            "loans": _sli_statement_loans(identity, state=state, fact_map=fact_map, current=current),
            "status": status,
        }
        if amount is not None:
            row["amount"] = _numeric_value(amount, symbol=f"{_SLI_BOX1_FACT_TYPE}|{box1_fact_id}")
        if support_value is not None:
            row["support"] = str(support_value)
        if standing_value is not None:
            row["standing"] = str(standing_value)
        older_finding = publications_by_symbol.get(f"{_SLI_OLDER_SYMBOL}|{box1_fact_id}")
        combined_finding = publications_by_symbol.get(f"{_SLI_COMBINED_SYMBOL}|{box1_fact_id}")
        # A form the combined rule did not publish keeps today's basis. Refusing
        # the presentation there would change a line 21 result that is already settled.
        if combined_adopted and older_finding is not None and combined_finding is not None:
            row["statementKeys"] = {
                "lender": identity[0],
                "statement": identity[1],
                "taxYear": identity[2],
            }
            account, basis = _sli_policy_account(
                identity=identity,
                support_value=support_value,
                standing_value=standing_value,
                support_finding=support_finding,
                status=status,
                state=state,
                current=current,
                displaced=displaced,
                publications_by_id=publications_by_id,
                resolved_members=resolved_members,
                fact_map=fact_map,
                wide_map=wide_map,
                older_finding=older_finding,
                combined_finding=combined_finding,
            )
            row["account"] = account
            if basis is not None:
                row["basis"] = basis
        elif support_value == _SLI_SUPPORTED_VALUE and status["kind"] == "no-reason":
            if support_finding is None:
                raise PresentationModelError("plain-case-supported row has no support publication to walk")
            row["basis"] = _sli_support_basis(
                support_finding, resolved_members=resolved_members,
                publications_by_id=publications_by_id, state=state, fact_map=fact_map,
            )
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
            "lineOneSubtotal": _numeric_value(line1_publication["value"], symbol=_SLI_LINE1_SUBTOTAL_SYMBOL),
            "parameters": parameters,
            "value": resolved["value"],
        }
        if total_income is not None:
            working["totalIncome"] = _numeric_value(total_income, symbol=_SLI_TOTAL_INCOME_SYMBOL)
        block["working"] = working

    return block
