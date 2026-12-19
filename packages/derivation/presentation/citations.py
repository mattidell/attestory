"""Citation chains and serialized adjustment correspondence helpers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Sequence

from packages.derivation.derived_enumeration import (
    derived_activity_present,
    fact_type_matches_symbol,
)
from packages.derivation.presentation.shared import PresentationModelError
from packages.derivation.shapes import has_exclusive_adjustment_selection
from packages.kernel.currency import compute_currency
from packages.kernel.findings import FindingState


def _section_id(field: Mapping[str, Any]) -> str:
    return f"line-{field['line']}"


def _citation_identity(citation: Any, *, owner: str) -> tuple[str, str]:
    """Return one declared citation identity, rejecting malformed references."""
    if not isinstance(citation, Mapping):
        raise PresentationModelError(f"{owner} lacks a well-formed citation")
    citation_id, citation_version = citation.get("id"), citation.get("version")
    if not isinstance(citation_id, str) or not citation_id or not isinstance(citation_version, str) or not citation_version:
        raise PresentationModelError(f"{owner} has an invalid citation")
    return citation_id, citation_version


def _require_declared_field_citation_chain(
    field: Mapping[str, Any], row: Mapping[str, Any], rules_by_id: Mapping[str, Mapping[str, Any]],
    citations: Mapping[tuple[str, str], Mapping[str, Any]],
) -> None:
    """Validate a field → owning-rule → graph citation chain when declared.

    Historical rules with no ``citations`` declaration remain on their
    established presentation path.  Once a rule declares citations, however,
    the chain is exact and fail-closed for every field without tax-specific
    identifiers or branches.
    """
    artifact_id = row.get("artifact_id")
    rule = rules_by_id.get(artifact_id) if isinstance(artifact_id, str) else None
    if rule is None or rule.get("publishes") != field.get("binds_symbol"):
        raise PresentationModelError(f"field {field['id']!r} lacks a joined owning rule")
    rule_citations = rule.get("citations")
    if not rule_citations:
        return
    if not isinstance(rule_citations, list):
        raise PresentationModelError(f"owning rule {rule['id']!r} has invalid citations")
    identity = _citation_identity(field.get("citation"), owner=f"field {field['id']!r}")
    exact = sum(_citation_identity(item, owner=f"owning rule {rule['id']!r}") == identity for item in rule_citations)
    if exact != 1:
        raise PresentationModelError(f"owning rule {rule['id']!r} must declare the field citation exactly once")
    if identity not in citations:
        raise PresentationModelError(f"field {field['id']!r} cites an unresolved field citation")


def _recorded_derived_pin_identities(
    finding_id: str,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    *,
    seen: frozenset[str],
) -> set[tuple[str, str]]:
    finding = publications_by_id.get(finding_id)
    if finding is None:
        return set()
    identities: set[tuple[str, str]] = set()
    next_seen = seen | {finding_id}
    for pin in finding.get("pins") or []:
        if not isinstance(pin, Mapping):
            continue
        pin_id = pin.get("id")
        version = pin.get("version") or "v1"
        role = pin.get("role")
        if not isinstance(pin_id, str) or not pin_id:
            continue
        if pin_id in next_seen:
            continue
        if role in {"citation", "computation"}:
            identities.add((pin_id, str(version)))
        elif role in {"input", "choice"}:
            if pin_id in publications_by_id:
                identities |= _recorded_derived_pin_identities(
                    pin_id, publications_by_id, seen=next_seen
                )
            else:
                identities.add((pin_id, str(version)))
    return identities


def _reader_label_for_finding(finding: Mapping[str, Any], adjustment_label: str) -> str:
    symbol = finding.get("symbol")
    if isinstance(symbol, str):
        tail = symbol.rsplit("|", 1)[-1]
        for piece in tail.split(","):
            piece = piece.strip()
            if piece.startswith("payer="):
                return f"{adjustment_label} — {piece.split('=', 1)[1]}"
    return f"{adjustment_label} report group"


def _pin_identity(value: Any) -> tuple[str, str] | None:
    if not isinstance(value, Mapping):
        return None
    pin_id, version = value.get("id"), value.get("version")
    if not isinstance(pin_id, str) or not pin_id or not isinstance(version, str) or not version:
        return None
    return pin_id, version


def _declared_adjustment_specs(adjustment: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Flatten direct/selected declarations into presentation join specs."""
    common = {
        "kind": adjustment.get("kind"),
        "label": adjustment.get("label"),
        "sign": adjustment.get("sign"),
    }
    selection = adjustment.get("selection")
    if isinstance(selection, Mapping):
        specs: list[dict[str, Any]] = []
        for path in selection.get("paths") or []:
            if not isinstance(path, Mapping):
                continue
            spec = dict(common)
            spec.update({
                "path_id": path.get("id"),
                "rows": path.get("rows"),
                "subtotal_symbol": path.get("subtotal_symbol"),
            })
            specs.append(spec)
        return specs
    spec = dict(common)
    spec.update({
        "rows": adjustment.get("rows"),
        "subtotal_symbol": adjustment.get("subtotal_symbol"),
    })
    return [spec]


def _serialized_row_matches(
    serialized: Mapping[str, Any],
    declared: Mapping[str, Any],
    publications_by_id: Mapping[str, Mapping[str, Any]],
) -> bool:
    """Join one serialized adjustment row to its declared producer shape."""
    for key in ("kind", "label", "sign"):
        if serialized.get(key) != declared.get(key):
            return False
    subtotal = serialized.get("subtotal")
    if not isinstance(subtotal, Mapping) or subtotal.get("symbol") != declared.get("subtotal_symbol"):
        return False
    rows_spec = declared.get("rows")
    if not isinstance(rows_spec, Mapping):
        return False
    operation = rows_spec.get("op")
    if operation == "collect_members":
        return _pin_identity(serialized.get("source_family")) == _pin_identity(rows_spec.get("source_family"))
    if operation != "enumerate_published":
        return False
    fact_type = rows_spec.get("fact_type")
    serialized_fact_type = serialized.get("fact_type")
    if _pin_identity(fact_type) == _pin_identity(serialized_fact_type):
        return True
    prefix = rows_spec.get("symbol_prefix")
    if not isinstance(prefix, str) or not prefix:
        return False
    serialized_rows = serialized.get("rows")
    if not isinstance(serialized_rows, list) or not serialized_rows:
        return False
    for row in serialized_rows:
        if not isinstance(row, Mapping) or not isinstance(row.get("finding_id"), str):
            return False
        finding = publications_by_id.get(row["finding_id"])
        if finding is None or not isinstance(finding.get("symbol"), str) or not finding["symbol"].startswith(prefix):
            return False
    return True


def _declared_adjustment_active(
    declared: Mapping[str, Any],
    *,
    current_finding_ids: frozenset[str],
    state: FindingState,
    publications_by_id: Mapping[str, Mapping[str, Any]],
    dispositions: Sequence[Mapping[str, Any]],
) -> bool:
    rows_spec = declared.get("rows")
    if not isinstance(rows_spec, Mapping):
        return False
    operation = rows_spec.get("op")
    if operation == "collect_members":
        member_pin = _pin_identity(rows_spec.get("member_fact_type"))
        if member_pin is None:
            return False
        fact_type_id, _version = member_pin
        prefix = f"{fact_type_id}|"
        return any(
            finding_id in current_finding_ids
            and (finding := state.findings.get(finding_id)) is not None
            and isinstance(fact_id := finding.get("fact_id"), str)
            and (
                fact_id == fact_type_id or fact_id.startswith(prefix)
            )
            for finding_id in current_finding_ids
        )
    if operation == "enumerate_published":
        fact_pin = _pin_identity(rows_spec.get("fact_type"))
        if fact_pin is not None:
            fact_type_id, _version = fact_pin
            return derived_activity_present(
                publications=list(publications_by_id.values()),
                dispositions=dispositions,
                fact_type_id=fact_type_id,
            )
        symbol_prefix: Any = rows_spec.get("symbol_prefix")
        return isinstance(symbol_prefix, str) and any(
            isinstance(finding.get("symbol"), str) and finding["symbol"].startswith(symbol_prefix)
            for finding in publications_by_id.values()
        )
    return False


def _current_adjustment_contributor_ids(
    declared: Mapping[str, Any],
    *,
    current_finding_ids: frozenset[str],
    state: FindingState,
    publications_by_id: Mapping[str, Mapping[str, Any]],
) -> frozenset[str]:
    rows_spec = declared.get("rows")
    if not isinstance(rows_spec, Mapping):
        return frozenset()
    if rows_spec.get("op") == "collect_members":
        member_pin = _pin_identity(rows_spec.get("member_fact_type"))
        if member_pin is None:
            return frozenset()
        fact_type_id, _version = member_pin
        return frozenset(
            finding_id
            for finding_id in current_finding_ids
            if (finding := state.findings.get(finding_id)) is not None
            and isinstance(fact_id := finding.get("fact_id"), str)
            and (
                fact_id == fact_type_id or fact_id.startswith(f"{fact_type_id}|")
            )
        )
    if rows_spec.get("op") == "enumerate_published":
        fact_pin = _pin_identity(rows_spec.get("fact_type"))
        prefix = fact_pin[0] if fact_pin is not None else rows_spec.get("symbol_prefix")
        if not isinstance(prefix, str):
            return frozenset()
        return frozenset(
            finding_id
            for finding_id, finding in publications_by_id.items()
            if isinstance(finding.get("symbol"), str)
            and (
                fact_type_matches_symbol(finding["symbol"], prefix)
                if fact_pin is not None
                else finding["symbol"].startswith(prefix)
            )
        )
    return frozenset()


def _serialized_adjustment_contributors_match(
    serialized: Mapping[str, Any],
    declared: Mapping[str, Any],
    *,
    current_finding_ids: frozenset[str],
    state: FindingState,
    publications_by_id: Mapping[str, Mapping[str, Any]],
) -> bool:
    rows = serialized.get("rows")
    if not isinstance(rows, list):
        return False
    contributor_ids: list[str] = []
    for row in rows:
        if not isinstance(row, Mapping) or not isinstance(row.get("finding_id"), str):
            return False
        contributor_ids.append(row["finding_id"])
    if len(contributor_ids) != len(set(contributor_ids)):
        return False
    return frozenset(contributor_ids) == _current_adjustment_contributor_ids(
        declared,
        current_finding_ids=current_finding_ids,
        state=state,
        publications_by_id=publications_by_id,
    )


def _validate_serialized_adjustment_correspondence(
    attachment: Mapping[str, Any],
    itemization: Mapping[str, Any],
    value_itemization: Mapping[str, Any],
    publications_by_id: Mapping[str, Mapping[str, Any]],
    state: FindingState,
    dispositions: Sequence[Mapping[str, Any]],
) -> list[Mapping[str, Any]]:
    """Require serialized adjustment rows to be declared and, for v11, selected."""
    declared_adjustments = [
        adjustment for adjustment in itemization.get("adjustment_rows", [])
        if isinstance(adjustment, Mapping)
    ]
    serialized = value_itemization.get("adjustment_rows")
    if not isinstance(serialized, list):
        raise PresentationModelError("attachment finding has malformed adjustment_rows")
    serialized_rows: list[Mapping[str, Any]] = []
    for index, row in enumerate(serialized):
        if not isinstance(row, Mapping):
            raise PresentationModelError(f"serialized adjustment row {index} is not an object")
        serialized_rows.append(row)

    needs_activity = has_exclusive_adjustment_selection(attachment)
    if needs_activity:
        from packages.kernel.currency import compute_currency

        current_finding_ids = compute_currency(state).current_finding_ids
    else:
        current_finding_ids = frozenset()
    used: set[int] = set()
    row_claims: dict[int, int] = {}
    for adjustment in declared_adjustments:
        claim_key = id(adjustment)
        specs = _declared_adjustment_specs(adjustment)
        if not specs:
            raise PresentationModelError("adjustment declaration has no joinable row or selection path")
        is_selection = isinstance(adjustment.get("selection"), Mapping)
        if is_selection:
            active_specs = [
                spec for spec in specs
                if _declared_adjustment_active(
                    spec,
                    current_finding_ids=current_finding_ids,
                    state=state,
                    publications_by_id=publications_by_id,
                    dispositions=dispositions,
                )
            ]
            if len(active_specs) > 1:
                raise PresentationModelError(
                    f"selected adjustment {adjustment.get('label')!r} has multiple active paths"
                )
            matched_rows: list[tuple[int, Any]] = []
            for index, row in enumerate(serialized_rows):
                matching_specs = [
                    spec for spec in specs
                    if _serialized_row_matches(row, spec, publications_by_id)
                ]
                if len(matching_specs) > 1:
                    raise PresentationModelError(
                        f"serialized adjustment row {index} ambiguously matches selected paths"
                    )
                if matching_specs:
                    matched_rows.append((index, matching_specs[0].get("path_id")))
            selected_paths = {path_id for _index, path_id in matched_rows}
            if len(selected_paths) > 1:
                raise PresentationModelError(
                    f"selected adjustment {adjustment.get('label')!r} has multiple serialized paths"
                )
            if len(active_specs) == 1:
                active_path_id: Any = active_specs[0].get("path_id")
                active_spec = active_specs[0]
                active_contributors = _current_adjustment_contributor_ids(
                    active_spec,
                    current_finding_ids=current_finding_ids,
                    state=state,
                    publications_by_id=publications_by_id,
                )
                active_fact_pin = _pin_identity(active_spec.get("rows", {}).get("fact_type"))
                if (
                    active_spec.get("rows", {}).get("op") == "enumerate_published"
                    and not active_contributors
                    and active_fact_pin is not None
                    and any(
                        row.get("disposition") == "blocked"
                        and isinstance(row.get("symbol"), str)
                        and fact_type_matches_symbol(row["symbol"], active_fact_pin[0])
                        for row in dispositions
                    )
                ):
                    raise PresentationModelError(
                        f"active adjustment path {active_path_id!r} is blocked and cannot publish contributors"
                    )
                active_rows = [
                    index for index, path_id in matched_rows if path_id == active_path_id
                ]
                if len(active_rows) != 1:
                    raise PresentationModelError(
                        f"active adjustment path {active_path_id!r} lacks exactly one serialized row"
                    )
                if not _serialized_adjustment_contributors_match(
                    serialized_rows[active_rows[0]],
                    active_spec,
                    current_finding_ids=current_finding_ids,
                    state=state,
                    publications_by_id=publications_by_id,
                ):
                    raise PresentationModelError(
                        f"active adjustment path {active_path_id!r} has incorrect contributors"
                    )
            elif matched_rows:
                raise PresentationModelError(
                    f"serialized adjustment {adjustment.get('label')!r} has no active declared path"
                )
            for index, _path_id in matched_rows:
                prior_claim = row_claims.get(index)
                if prior_claim is not None and prior_claim != claim_key:
                    raise PresentationModelError(
                        f"serialized adjustment row {index} satisfies multiple declarations"
                    )
                row_claims[index] = claim_key
                used.add(index)
            continue
        matches = [
            index for index, row in enumerate(serialized_rows)
            if _serialized_row_matches(row, specs[0], publications_by_id)
        ]
        if len(matches) != 1:
            raise PresentationModelError(
                f"serialized adjustment rows do not correspond exactly to declared {adjustment.get('label')!r}"
            )
        row_index = matches[0]
        if row_index in row_claims:
            raise PresentationModelError(
                f"serialized adjustment row {row_index} satisfies multiple declarations"
            )
        if has_exclusive_adjustment_selection(attachment) and not _serialized_adjustment_contributors_match(
            serialized_rows[row_index],
            specs[0],
            current_finding_ids=current_finding_ids,
            state=state,
            publications_by_id=publications_by_id,
        ):
            raise PresentationModelError(
                f"direct adjustment {adjustment.get('label')!r} has incorrect contributors"
            )
        row_claims[row_index] = claim_key
        used.add(row_index)

    if len(used) != len(serialized_rows):
        raise PresentationModelError("serialized adjustment rows contain an undeclared adjustment")
    return serialized_rows
