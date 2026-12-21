"""Pairing- and subject-scoped rule evaluation."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from packages.derivation.runner_parts.records import (
    Publication,
)
from packages.derivation.runner_parts.helpers import (
    _LEDGER_EXCLUDED_PIN_ROLES,
    RECORD_CODES,
)

if TYPE_CHECKING:
    from packages.derivation.runner import _Run


def evaluate_pairing_scoped_rule(
    state: _Run,
    *,
    pairing_type: str,
    left_type: str,
    right_type: str,
    rule_id: str,
    rule_version: str,
    symbol_for: Any,
    evaluate_one: Any,
    rule_role: str = "computation",
    extra_pins: list[dict[str, Any]] | None = None,
) -> Any:
    """Apply the ADR-0070/0071 per-pairing dispatch primitive on this run.

    Later production rules (supportability; current-year and basis
    consequences) call this once per rule id. Each call publishes at
    most one finding per pairing; two rules are two independent calls.
    Blocked pairings write the named code onto the schema-validated
    disposition ledger when it is in RECORD_CODES.
    """
    from packages.derivation.pairing_dispatch import (
        evaluate_pairing_scoped_rule as dispatch,
    )

    pins = (
        list(extra_pins)
        if extra_pins is not None
        else [state.ctx.adoption_pin, *state.ctx.governance_pins]
    )
    result = dispatch(
        sources=state.live_sources,
        pairing_type=pairing_type,
        left_type=left_type,
        right_type=right_type,
        rule_id=rule_id,
        rule_version=rule_version,
        rule_role=rule_role,
        symbol_for=symbol_for,
        evaluate_one=evaluate_one,
        extra_pins=pins,
        schemas=state.schemas,
    )
    for finding in result.publications:
        state._record_derived_publication(finding, rule_id=rule_id)
        state._append_live_source_from_finding(finding)
    for row in result.blocked:
        state.blocked.append({
            "artifact_id": rule_id,
            "code": row.code,
            "missing": list(row.missing),
            "pairing_fact_id": row.pairing_fact_id,
        })
        ledger_pins = [
            pin for pin in row.pins
            if pin["role"] not in _LEDGER_EXCLUDED_PIN_ROLES
        ]
        disposition_row = {
            "artifact_id": rule_id,
            "disposition": "blocked",
            "pins": ledger_pins,
        }
        disposition_row["code"] = (
            row.code if row.code in RECORD_CODES else "DEPENDENCY_INVALID"
        )
        disposition_row["missing"] = list(row.missing)
        state.dispositions.append(disposition_row)
    state.resolved.add(rule_id)
    return result


def evaluate_subject_scoped_rule(
    state: _Run,
    *,
    subject_type: str,
    rule: dict[str, Any],
) -> Any:
    """Evaluate one declared rule once per collected subject.

    Calling code invokes this. Nothing in the rule content selects it.
    Each subject records one published finding, one inapplicable row, or
    one blocked row, and one subject's outcome does not bind another
    subject's findings.

    A published finding is also appended as a temporary same-run source
    carrying that subject's structured keys, taken from the subject
    ``SourceFact`` at dispatch time. The finding itself gains no keys.
    """
    from packages.derivation.subject_dispatch import (
        evaluate_subject_scoped_rule as dispatch,
    )

    result = dispatch(
        sources=state.live_sources,
        subject_type=subject_type,
        rule=rule,
        run=state,
    )
    # Init records this finding only when the symbol is unbound. A
    # subject can still pin it. One derived-finding.v2 per content id,
    # validated, and no disposition row — the same shape init uses.
    recorded = {pub.finding.get("id") for pub in state.publications}
    for finding in result.declared_defaults:
        finding_id = finding["id"]
        if finding_id in recorded:
            continue
        state.schemas.validate_declared(finding)
        act = {"run_id": state.ctx.run_id, "finding": finding}
        state.publications.append(Publication(act=act, finding=finding))
        recorded.add(finding_id)
    rule_id = str(rule["id"])
    for finding, subject_keys, result_type in zip(
        result.publications,
        result.publication_subject_keys,
        result.publication_result_fact_types,
        strict=True,
    ):
        state._record_derived_publication(finding, rule_id=rule_id)
        if result_type is not None:
            # Keep the exact keyed symbol's type for ordinary refs to
            # ``publishes|subject_fact_id`` as well as on its SourceFact
            # row for declared-subject joins. Each subject has its own
            # full symbol key, so one result cannot overwrite another.
            state.symbol_result_fact_types[str(finding["symbol"])] = result_type
        state._append_live_source_from_finding(
            finding, keys=subject_keys, result_fact_type=result_type,
        )
    for inapplicable_outcome in result.inapplicable:
        ledger_pins = [
            pin for pin in inapplicable_outcome.pins
            if pin["role"] not in _LEDGER_EXCLUDED_PIN_ROLES
        ]
        inapplicable_row: dict[str, Any] = {
            "artifact_id": rule_id,
            "disposition": "inapplicable",
            "guard_result": False,
            "pins": ledger_pins,
        }
        inapplicable_row["symbol"] = inapplicable_outcome.symbol
        state.dispositions.append(inapplicable_row)
    for blocked_outcome in result.blocked:
        state.blocked.append({
            "artifact_id": rule_id,
            "code": blocked_outcome.code,
            "missing": list(blocked_outcome.missing),
            "subject_fact_id": blocked_outcome.subject_fact_id,
        })
        ledger_pins = [
            pin for pin in blocked_outcome.pins
            if pin["role"] not in _LEDGER_EXCLUDED_PIN_ROLES
        ]
        blocked_row: dict[str, Any] = {
            "artifact_id": rule_id,
            "disposition": "blocked",
            "pins": ledger_pins,
        }
        blocked_row["code"] = (
            blocked_outcome.code if blocked_outcome.code in RECORD_CODES else "DEPENDENCY_INVALID"
        )
        blocked_row["missing"] = list(blocked_outcome.missing)
        blocked_row["symbol"] = blocked_outcome.symbol
        if layer := state.layers.get(rule_id):
            blocked_row["resolution"] = blocked_outcome.resolution or {"node": layer.node.id, "items": []}
        state.dispositions.append(blocked_row)
    state.resolved.add(rule_id)
    return result


def _try_pairing_scoped(state: _Run, rule: dict[str, Any]) -> str | None:
    """Dispatch a pairing-scoped adopted rule, or ``None`` if not one.

    Lazy import keeps the derivation↔tax cycle at call time (the same
    shape as this method's ``pairing_dispatch`` import): tax.supportability
    already imports runner helpers, so a module-level import here would
    fail at load.
    """
    from packages.tax.supportability import try_dispatch

    return try_dispatch(state, rule)


def _evaluate_pairing_scoped_consequence(state: _Run, rule: dict[str, Any]) -> str:
    """ADR-0071: one pairing-scoped consequence rule, via the shared primitive."""
    from packages.tax.pairing_consequences import dispatch_consequence_on_run

    result = dispatch_consequence_on_run(state, rule)
    if result.publications:
        return "published"
    if result.blocked:
        return "blocked"
    return "published"
