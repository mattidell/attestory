"""Attachment rule attempts, cut into named steps."""

from __future__ import annotations

from decimal import (
    Decimal,
)
from typing import TYPE_CHECKING, Any
from packages.derivation.evaluator import (
    BLOCK_ABSENT,
    parameter_exact,
)
from packages.derivation.derived_enumeration import (
    derived_activity_present,
    enumerate_published_findings,
)
from packages.derivation.rule_ast.nodes import (
    CollectMembersExpr,
    CollectSubjectResultsExpr,
    EnumeratePublishedExpr,
)
from packages.derivation.shapes import (
    is_attachment,
)
from packages.derivation.runner_parts.helpers import (
    _value_str,
    ITEMIZATION_TIE_OUT_VIOLATION,
    _sorted_pins,
)

from packages.derivation.runner_parts.attachment_steps import (
    attachment_applicable_parts,
    attachment_completeness,
    attachment_derived_rows,
    attachment_itemization_pins,
    attachment_requirement,
    itemize_parts,
    publish_attachment,
    record_not_required,
)

if TYPE_CHECKING:
    from packages.derivation.runner import _Run


def _symbol_pin_entry(state: _Run, symbol: str) -> dict[str, Any]:
    fid, ver, role, provenance = state.symbol_pin[symbol]
    pin: dict[str, Any] = {"role": role, "id": fid, "version": ver}
    if role == "input":
        pin["origin"] = provenance if provenance is not None else "assertion"
    return pin


def _attachment_block(state: _Run, rule_id: str, code: str, missing: list[str], pins: list[dict[str, Any]]) -> None:
    state.blocked.append({"artifact_id": rule_id, "code": code, "missing": missing})
    state.dispositions.append({
        "artifact_id": rule_id,
        "disposition": "blocked",
        # The durable derivation-record schema has a closed blocked-code
        # vocabulary.  The production Schedule B v11 collision maps its
        # internal exclusive-presence diagnostic to the existing
        # dependency-invalid category before it reaches this helper.  A
        # generic attachment keeps its internal diagnostic here so the
        # runtime contract remains observable to direct consumers.
        "code": code,
        "missing": missing,
        "pins": _sorted_pins(pins),
    })
    state.resolved.add(rule_id)


def _attachment_family_nonempty_trigger(
    state: _Run,
    rule_id: str,
    requirement: dict[str, Any],
    governance_pins: list[dict[str, Any]],
) -> tuple[bool, list[dict[str, Any]], list[dict[str, Any]], str | None]:
    """ADR-0053 Decision 1: categorical `family_nonempty` requirement.

    Required when the pinned source family is current and closed with
    at least one member; not required when current and closed-empty;
    blocked (never a silent default) when unclosed. Reuses the same
    generic closure-admission and collectible-source state `collect`
    and `require_closed` already read - no new evaluator operation or
    generic substrate.

    Returns ``(required, base_pins, triggers, outcome)``. When
    ``outcome`` is not ``None`` the blocked/inapplicable disposition has
    already been recorded and the caller must return that outcome
    immediately.
    """
    family_id = requirement["source_family"]["id"]
    citation = requirement["citation"]

    if family_id not in state.admissions:
        state._attachment_block(rule_id, BLOCK_ABSENT, [family_id], governance_pins)
        return False, [], [], "blocked"

    admission = state.admissions[family_id]
    declaration = next(
        d for d in state.ctx.family_declarations if d["id"] == family_id
    )
    member_fact_type_id = declaration["member_predicate"]["fact_type"]
    member_values = state.sources.get(member_fact_type_id, [])
    required = len(member_values) > 0

    base_pins: list[dict[str, Any]] = [
        {"role": "package", "id": admission.mapping_id, "version": admission.mapping_version},
        {"role": "package", "id": admission.declaration_id, "version": admission.declaration_version},
    ]
    closure_pin = {"role": "input", "id": admission.closure_finding_id, "version": "v1"}
    closure_pin["origin"] = admission.closure_origin
    base_pins.append(closure_pin)
    base_pins.append({"role": "citation", "id": citation["id"], "version": citation["version"]})
    base_pins.append(state.ctx.adoption_pin)
    base_pins.extend(state.ctx.governance_pins)

    triggers = [{
        "source_family": family_id,
        "member_count": len(member_values),
        "over": required,
    }]
    return required, base_pins, triggers, None


def _select_adjustment(
    state: _Run, adjustment: dict[str, Any]
) -> tuple[str, dict[str, Any] | None]:
    """Return (omit|refuse|ok, spec). spec has rows_spec and subtotal_symbol."""
    selection = adjustment.get("selection")
    if not isinstance(selection, dict):
        return "ok", {
            "kind": adjustment["kind"],
            "label": adjustment["label"],
            "sign": adjustment["sign"],
            "rows_spec": adjustment["rows"],
            "subtotal_symbol": adjustment["subtotal_symbol"],
        }
    active: list[dict[str, Any]] = []
    for path in selection.get("paths") or []:
        if state._row_source_present(path["rows"]):
            active.append(path)
    if len(active) > 1:
        return "refuse", None
    if not active:
        return "omit", None
    path = active[0]
    return "ok", {
        "kind": adjustment["kind"],
        "label": adjustment["label"],
        "sign": adjustment["sign"],
        "rows_spec": path["rows"],
        "subtotal_symbol": path["subtotal_symbol"],
        "path_id": path.get("id"),
    }


def _row_source_present(state: _Run, rows_spec: dict[str, Any]) -> bool:
    source = state.parsed.row_source(rows_spec)
    if isinstance(source, CollectMembersExpr):
        return bool(state.sources.get(source.member_fact_type.id, []))
    if isinstance(source, EnumeratePublishedExpr):
        return derived_activity_present(
            publications=state.publications,
            dispositions=state.dispositions,
            fact_type_id=source.fact_type.id,
        )
    raise RuntimeError(f"unsupported attachment row op {source.op!r}")


def _collect_row_source(state: _Run, rows_spec: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (row dicts, input pins) for one collect_members or enumerate_published spec."""
    source = state.parsed.row_source(rows_spec)
    if isinstance(source, CollectMembersExpr):
        fact_name = source.member_fact_type.id
        values = state.sources.get(fact_name, [])
        fids = state.source_fids.get(fact_name, [])
        rows = [{"finding_id": fid, "value": val} for val, fid in zip(values, fids)]
        pins = [
            {"role": "input", "id": fid, "version": state.source_finding_version(fid),
             **{"origin": "assertion"}}
            for fid in fids
        ]
        return rows, pins
    if isinstance(source, EnumeratePublishedExpr):
        findings = enumerate_published_findings(state.publications, source.fact_type.id)
        rows = []
        pins = []
        for finding in findings:
            fid = str(finding["id"])
            rows.append({"finding_id": fid, "value": str(finding.get("value"))})
            pins.append(
                {"role": "input", "id": fid, "version": finding.get("version") or "v1",
                 **{"origin": "assertion"}}
            )
        return rows, pins
    raise RuntimeError(f"unsupported attachment row op {source.op!r}")


def _attachment_threshold_trigger(
    state: _Run,
    requirement: dict[str, Any],
    governance_pins: list[dict[str, Any]],
    rule_id: str,
) -> tuple[bool, list[dict[str, Any]], list[dict[str, Any]], str | None]:
    subtotal_symbols: list[str] = requirement["subtotals"]
    missing_subtotals = [s for s in subtotal_symbols if s not in state.symbols]
    if missing_subtotals:
        state._attachment_block(rule_id, BLOCK_ABSENT, missing_subtotals, governance_pins)
        return False, [], [], "blocked"
    threshold_pin = requirement["threshold_parameter"]
    threshold_param = parameter_exact(
        state.ctx.parameters,
        str(threshold_pin["id"]),
        str(threshold_pin["version"]),
        getattr(state.ctx, "parameter_index", None),
    )
    if threshold_param is None:
        state._attachment_block(rule_id, BLOCK_ABSENT, [threshold_pin["id"]], governance_pins)
        return False, [], [], "blocked"
    threshold = Decimal(str(threshold_param["values"]))
    base_pins = [state._symbol_pin_entry(s) for s in subtotal_symbols]
    base_pins.append({"role": "parameter", "id": threshold_pin["id"], "version": threshold_pin["version"]})
    citation = requirement["citation"]
    base_pins.append({"role": "citation", "id": citation["id"], "version": citation["version"]})
    base_pins.append(state.ctx.adoption_pin)
    base_pins.extend(state.ctx.governance_pins)
    triggers = [
        {"subtotal": s, "value": _value_str(state.symbols[s]),
         "over": Decimal(str(state.symbols[s])) > threshold}
        for s in subtotal_symbols
    ]
    required = any(t["over"] for t in triggers)
    return required, base_pins, triggers, None


def _v12_part_symbols(part: dict[str, Any]) -> list[str]:
    """attachment-rule.v12: every symbol an applying part reads."""
    symbols = [part["tie_out"]["line_symbol"], *(row_set["subtotal_symbol"] for row_set in part["row_sets"])]
    limited_to = part["tie_out"].get("limited_to")
    if isinstance(limited_to, dict):
        symbols.append(limited_to["symbol"])
    return symbols


def _v12_part_status(state: _Run, part: dict[str, Any]) -> tuple[str, str | None]:
    """attachment-rule.v12: ``applies``, ``omitted`` (detail is the reason), or
    ``unreadable`` (detail names what the condition needs; never read as omission)."""
    condition = part.get("applies_when", "always")
    if condition == "line_nonzero":
        line_symbol = part["tie_out"]["line_symbol"]
        if line_symbol not in state.symbols:
            return "unreadable", line_symbol
        return ("applies", None) if Decimal(str(state.symbols[line_symbol])) != 0 else ("omitted", "line_is_zero")
    if condition == "family_nonempty":
        family_id = part["authority"]["source_family"]["id"]
        if family_id not in state.admissions:
            return "unreadable", family_id
        declaration = next(d for d in state.ctx.family_declarations if d["id"] == family_id)
        members = state.sources.get(declaration["member_predicate"]["fact_type"], [])
        return ("applies", None) if len(members) > 0 else ("omitted", "family_empty")
    return "applies", None


def _derived_attachment_rows(state: _Run, rule: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        row_set["rows"]
        for part in rule["itemizations"]
        for row_set in part.get("row_sets", [])
        if isinstance(state.parsed.row_source(row_set["rows"]), CollectSubjectResultsExpr)
    ]


def attempt_attachment(state: _Run, rule: dict[str, Any]) -> str:
    """Interpret one ADR-0036 attachment citizen directly from its
    declarative requirement/itemizations/completeness structure.

    Three atomic outcomes on the ratified triad, never an embedded state
    field: not-required is `inapplicable` (the ordinary guard_inapplicable
    family every other rule already uses when its guard evaluates false);
    required-and-incomplete is `blocked`, naming exactly the missing
    required answers (reusing DEPENDENCY_ABSENT - no new vocabulary);
    required-and-complete is `published`, pinned to every subtotal,
    itemization row, and Part III answer consumed. A tie-out mismatch
    hard-fails the attachment only (ITEMIZATION_TIE_OUT_VIOLATION),
    checked only once completeness already holds.
    """
    rule_id = rule["id"]
    requirement = rule["requirement"]
    governance_pins = [state.ctx.adoption_pin] + list(state.ctx.governance_pins)

    derived_rows, outcome = attachment_derived_rows(state, rule, requirement, governance_pins)
    if outcome is not None:
        return outcome

    required, base_pins, triggers, outcome = attachment_requirement(
        state, rule_id, requirement, governance_pins
    )
    if outcome is not None:
        return outcome
    if not required:
        return record_not_required(state, rule_id, base_pins)

    parts_to_run, omitted_parts, tie_out_violations, outcome = attachment_applicable_parts(
        state, rule, base_pins
    )
    if outcome is not None:
        return outcome

    itemization_pins: list[dict[str, Any]] = []
    if is_attachment(rule):
        itemization_pins, outcome = attachment_itemization_pins(state, rule, parts_to_run, base_pins)
        if outcome is not None:
            return outcome

    answers_value, answer_pins, named_obligations, outcome = attachment_completeness(
        state, rule, base_pins
    )
    if outcome is not None:
        return outcome

    itemizations_value, row_pins, outcome = itemize_parts(
        state, rule, parts_to_run, derived_rows, governance_pins, tie_out_violations
    )
    if outcome is not None:
        return outcome

    if tie_out_violations:
        state._attachment_block(
            rule_id, ITEMIZATION_TIE_OUT_VIOLATION, sorted(set(tie_out_violations)),
            base_pins + itemization_pins + answer_pins + (row_pins if is_attachment(rule) else []),
        )
        return "blocked"

    return publish_attachment(
        state, rule, base_pins, triggers, itemization_pins, answer_pins, row_pins,
        itemizations_value, answers_value, named_obligations, omitted_parts,
    )
