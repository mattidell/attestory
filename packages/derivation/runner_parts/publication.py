"""Live sources and derived publication."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any
from packages.derivation.runner_parts.records import (
    SourceFact,
    Publication,
)
from packages.derivation.runner_parts.helpers import (
    _LEDGER_EXCLUDED_PIN_ROLES,
    RECORD_CODES,
    _content_id,
    _value_str,
    derived_finding_id,
    _sorted_pins,
)
from packages.derivation.runner_parts.pins import closure_resolution

if TYPE_CHECKING:
    from packages.derivation.runner import _Run


def make_finding(
    state: _Run, symbol: str, value: Any, pins: list[dict[str, Any]],
    resolution: dict[str, Any] | None,
) -> dict[str, Any]:
    """Publish the same content-addressed body at either subject scope."""
    finding: dict[str, Any] = {
        "schema": "derived-finding.v1", "version": "v1",
        "symbol": symbol, "value": _value_str(value), "pins": pins,
    }
    if (closure := closure_resolution(state, pins)) is not None:
        resolution = {**(resolution or {}), **closure}
    if resolution is not None:
        finding["resolution"] = resolution
    finding["id"] = derived_finding_id(finding)
    state.schemas.validate_declared(finding)
    return finding


def _encode_source_value(state: _Run, value: Any) -> str:
    if isinstance(value, (dict, list, bool)) or value is None:
        return json.dumps(value, sort_keys=True)
    return str(value)


def _append_live_source(
    state: _Run,
    *,
    name: str,
    value: Any,
    finding_id: str,
    fact_id: str | None,
    keys: tuple[tuple[str, str], ...] | None = None,
    result_fact_type: tuple[str, str] | None = None,
    finding_version: str = "v1",
) -> None:
    # Keys are supplied by the caller or omitted. The rendered symbol is
    # not parsed for them. Per-subject dispatch passes the subject
    # SourceFact's structured keys onto this temporary source only.
    # Every other caller leaves them unset, and a consumer that needs
    # identity from an unkeyed source must refuse it rather than parse
    # the suffix (packages/tax/nominee_consequences._validated_keys).
    encoded = state._encode_source_value(value)
    if not isinstance(finding_version, str) or not finding_version:
        raise ValueError("missing source finding version")
    previous = state.source_finding_versions.setdefault(finding_id, finding_version)
    if previous != finding_version:
        raise ValueError("conflicting source finding versions")
    recorded = SourceFact(
        name=name,
        value=encoded,
        finding_id=finding_id,
        fact_id=fact_id,
        keys=keys,
        result_fact_type=result_fact_type or state.symbol_result_fact_types.get(name),
        finding_version=finding_version,
    )
    state.live_sources.append(recorded)
    state.sources.setdefault(name, []).append(encoded)
    state.source_fids.setdefault(name, []).append(finding_id)
    state.source_fact_ids.setdefault(name, []).append(fact_id or finding_id)
    state._record_paired_source(recorded)


def _append_live_source_from_finding(
    state: _Run,
    finding: dict[str, Any],
    *,
    keys: tuple[tuple[str, str], ...] | None = None,
    result_fact_type: tuple[str, str] | None = None,
) -> None:
    symbol = finding["symbol"]
    prefix, separator, suffix = symbol.partition("|")
    source_name = prefix
    source_fact_id = suffix if separator else finding["id"]
    state._append_live_source(
        name=source_name,
        value=finding["value"],
        finding_id=finding["id"],
        fact_id=source_fact_id or finding["id"],
        keys=keys,
        result_fact_type=result_fact_type or state.symbol_result_fact_types.get(symbol),
        finding_version=finding["version"],
    )


def _record_derived_publication(
    state: _Run, finding: dict[str, Any], *, rule_id: str
) -> None:
    act = {"run_id": state.ctx.run_id, "finding": finding}
    state.publications.append(Publication(act=act, finding=finding))
    state.symbols[finding["symbol"]] = finding["value"]
    state.symbol_pin[finding["symbol"]] = (
        finding["id"],
        finding.get("version", "v1"),
        "input",
        "assertion",
    )
    ledger_pins = [
        pin for pin in finding["pins"]
        if pin["role"] not in _LEDGER_EXCLUDED_PIN_ROLES
    ]
    disposition_row = {
        "artifact_id": rule_id,
        "disposition": "published",
        "pins": ledger_pins,
    }
    disposition_row["finding_id"] = finding["id"]
    disposition_row["act_id"] = _content_id("act:publication:", act)
    disposition_row["symbol"] = finding["symbol"]
    state.dispositions.append(disposition_row)


def absorb_association_result(state: _Run, result: Any) -> None:
    """Fold ADR-0068 publications and refusals onto this run's ledger."""
    from packages.tax.identity_association import (
        ASSOCIATION_AMBIGUOUS,
        ASSOCIATION_SYMBOL,
    )

    for finding in result.publications:
        state._record_derived_publication(finding, rule_id=ASSOCIATION_SYMBOL)
        state._append_live_source(
            name=ASSOCIATION_SYMBOL,
            value=finding["value"],
            finding_id=finding["id"],
            fact_id=finding["id"],
            finding_version=finding["version"],
        )
    for refusal in result.refusals:
        state.blocked.append({
            "artifact_id": ASSOCIATION_SYMBOL,
            "code": refusal.code,
            "missing": list(refusal.candidate_right_fact_ids),
            "left_fact_id": refusal.left_fact_id,
        })
        disposition_row = {
            "artifact_id": ASSOCIATION_SYMBOL,
            "disposition": "blocked",
            # ADR-0072 production wiring: identity_association is not a
            # package rule-artifact member (it has no "publishes"), so
            # the presentation projector's ``_dispositions_by_symbol``
            # cannot resolve ``artifact_id`` through ``rules_by_id`` the
            # way it does for ordinary rule blocks. Naming the symbol
            # directly (the same per-acquisition symbol a successful
            # association would have published) closes this gap for
            # every association refusal code, not only the new one.
            "symbol": f"{ASSOCIATION_SYMBOL}|{refusal.left_fact_id}",
            "pins": [state.ctx.adoption_pin, *state.ctx.governance_pins],
        }
        disposition_row["code"] = (
            refusal.code if refusal.code in RECORD_CODES else ASSOCIATION_AMBIGUOUS
        )
        disposition_row["missing"] = list(refusal.candidate_right_fact_ids)
        state.dispositions.append(disposition_row)


def publish_symbol_finding(
    state: _Run,
    *,
    rule_id: str,
    symbol: str,
    value: Any,
    pins: list[dict[str, Any]],
    source_name: str,
    source_fact_id: str,
) -> dict[str, Any]:
    """Publish one derived finding and expose it as a live source."""
    sorted_pins = _sorted_pins(pins)
    body = {"symbol": symbol, "value": value, "pins": sorted_pins}
    finding = {
        "schema": "derived-finding.v1",
        "symbol": symbol,
        "value": value,
        "version": "v1",
        "pins": sorted_pins,
    }
    if (resolution := closure_resolution(state, sorted_pins)) is not None:
        finding["resolution"] = resolution
    finding["id"] = derived_finding_id(finding)
    state.schemas.validate_declared(finding)
    state._record_derived_publication(finding, rule_id=rule_id)
    state._append_live_source(
        name=source_name,
        value=value,
        finding_id=finding["id"],
        fact_id=source_fact_id,
        finding_version=finding["version"],
    )
    state.resolved.add(rule_id)
    return finding
