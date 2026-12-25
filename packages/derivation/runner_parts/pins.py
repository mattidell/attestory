"""Dependency and ledger pins built from what evaluation read."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from packages.derivation.evaluation.environment import parameter_exact
from packages.derivation.evaluator import (
    AccessLog,
    parameter_unversioned,
)
from packages.derivation.source_authority import (
    SourceAuthorityError,
)
from packages.derivation.runner_parts.helpers import (
    _LEDGER_EXCLUDED_PIN_ROLES,
    _content_id,
    _sorted_pins,
    _value_str,
)

if TYPE_CHECKING:
    from packages.derivation.runner import _Run


def dependency_pins_for_access(state: _Run, access: AccessLog) -> list[dict[str, Any]]:
    """Convert one ``AccessLog``'s declared-dependency reads into pins.

    Extracted from ``pins_for`` so a dispatch path that assembles its
    own rule/citation/adoption/governance pins independently — the
    pairing-scoped consequence rules in
    ``packages.tax.pairing_consequences`` — can still convert whatever
    parameters, tables, operations, refs, and closure reads the same
    expression evaluator (``packages.derivation.evaluator.evaluate``)
    recorded into the exact pin classes ordinary rule evaluation uses,
    without duplicating the rule-identity/citation/adoption/governance
    pins that caller already adds itself. Unsorted; callers combine this
    with their own pins and sort once at the end (``_sorted_pins`` is
    idempotent regardless of input order).
    """
    pins: list[dict[str, Any]] = []
    for name in access.refs:
        # A blocked evaluation can have read a declared ref only far
        # enough to establish that no current finding exists.  Absence is
        # recorded in the disposition's missing list; it has no finding
        # identity to pin.  Present refs retain their ordinary pins.
        source = state.symbol_pin.get(name)
        if source is None:
            continue
        fid, ver, role, provenance = source
        pin = {"role": role, "id": fid, "version": ver}
        if role == "input":
            pin["origin"] = provenance if provenance is not None else "assertion"
        pins.append(pin)
    for name in access.collects:
        fids = state.source_fids.get(name, [])
        fact_ids = state.source_fact_ids.get(name, [])
        for index, fid in enumerate(fids):
            pin = {"role": "input", "id": fid, "version": state.source_finding_version(fid)}
            pin["origin"] = "assertion"
            pins.append(pin)
            # Same-statement companion authorities (box-13 / box-9) are
            # not composition inputs but must form ADR-0010 displacement
            # edges when the companion finding is corrected. Fail closed:
            # a declared companion that cannot be matched must stop the
            # run rather than publish an unpinned dependent derivation.
            pairs = getattr(state.ctx, "companion_presence_pairs", None) or {}
            companion_raw = pairs.get(name)
            if not companion_raw:
                continue
            companion_types = (
                [companion_raw]
                if isinstance(companion_raw, str)
                else [c for c in companion_raw if isinstance(c, str) and c]
            )
            collected_fact_id = fact_ids[index] if index < len(fact_ids) else None
            if not isinstance(collected_fact_id, str) or "|" not in collected_fact_id:
                raise SourceAuthorityError(
                    f"companion provenance required for collected {name!r} "
                    f"but fact id is not identity-bearing: {collected_fact_id!r}"
                )
            suffix = collected_fact_id.split("|", 1)[1]
            for companion_type in companion_types:
                companion_fids = state.source_fids.get(companion_type, [])
                companion_fact_ids = state.source_fact_ids.get(companion_type, [])
                matched = False
                for c_index, c_fact_id in enumerate(companion_fact_ids):
                    if not isinstance(c_fact_id, str) or "|" not in c_fact_id:
                        continue
                    if c_fact_id.split("|", 1)[1] != suffix:
                        continue
                    if c_index >= len(companion_fids):
                        continue
                    c_pin = {
                        "role": "input",
                        "id": companion_fids[c_index],
                        "version": state.source_finding_version(companion_fids[c_index]),
                    }
                    c_pin["origin"] = "assertion"
                    pins.append(c_pin)
                    matched = True
                    break
                if not matched:
                    raise SourceAuthorityError(
                        f"companion provenance missing for {collected_fact_id}: "
                        f"no same-statement {companion_type} source to pin "
                        f"(ADR-0010 displacement edge required)"
                    )
    for default in sorted(access.default_pins):
        pins.append(dict(zip(("id", "version", "role", "origin"), default)))
    for finding_id in access.require_paired_findings:
        pin = {
            "role": "input",
            "id": finding_id,
            "version": state.source_finding_version(finding_id),
        }
        pin["origin"] = "assertion"
        pins.append(pin)
    # ADR 0077 Part 3: a per-subject publication read through a declared
    # selection read. It is a derived result, not an asserted input.
    for finding_id, version in sorted(access.subject_result_findings):
        pins.append({"role": "input", "id": finding_id, "version": version, "origin": "derived"})
    recorded = set(access.parameter_versions)
    for pid, version in sorted(recorded):
        pins.append({"role": "parameter", "id": pid, "version": version})
    named = {pid for pid, _version in recorded}
    for pid in (access.parameters | access.tables) - named:
        citizen = parameter_unversioned(state.ctx.parameters, pid, state.ctx.parameter_index)
        if citizen is None or "version" not in citizen:
            continue
        pins.append({"role": "parameter", "id": pid, "version": citizen["version"]})
    # A closure-backed zero pins the exact adopted mapping and
    # declaration versions plus the exact current closure finding it
    # stood on; the horizon identity travels in that finding's fact key
    # (ADR-0014 decision 5). Present-source paths never reach here.
    for family_id in access.closure_reads:
        admission = state.admissions.get(family_id) or state.recorded_column_admissions[family_id]
        pins.append({"role": "package", "id": admission.mapping_id,
                     "version": admission.mapping_version})
        pins.append({"role": "package", "id": admission.declaration_id,
                     "version": admission.declaration_version})
        pin = {"role": "input", "id": admission.closure_finding_id,
               "version": "v1"}
        pin["origin"] = admission.closure_origin
        pins.append(pin)
    for op in access.operations:
        pins.append({"role": "operation-semantics", "id": op, "version": state.ctx.canon[op]["version"]})
    return pins


def closure_resolution(state: _Run, pins: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The posture closures a finding with these pins stood on, if any.

    Adding a member or answering the closure question displaces no pinned
    finding, so currency reads this record instead
    (``projection.compute_derivation_currency``).
    """
    admissions = getattr(state, "posture_admissions", None)
    if not admissions:
        return None
    named = {(pin["role"], pin["id"]) for pin in pins}
    basis: list[dict[str, Any]] = []
    for family_id, admission in sorted(admissions.items()):
        if (("input", admission.closure_finding_id) not in named
                or ("package", admission.declaration_id) not in named):
            continue
        row = {
            "family": family_id,
            "family_version": admission.declaration_version,
            "closure_fact_type": admission.closure_fact_type,
        }
        if admission.horizon_id is not None:
            row["horizon_id"] = admission.horizon_id
        if admission.closure_horizon_key is not None:
            row["closure_horizon_key"] = admission.closure_horizon_key
        basis.append(row)
    return {"closure_basis": basis} if basis else None


def posture_pins(state: _Run, family_id: str) -> list[dict[str, Any]]:
    """Pins for a family only the posture closed, empty for any other."""
    admission = getattr(state, "posture_admissions", {}).get(family_id)
    if admission is None:
        return []
    return [
        {"role": "package", "id": admission.mapping_id, "version": admission.mapping_version},
        {"role": "package", "id": admission.declaration_id, "version": admission.declaration_version},
        {"role": "input", "id": admission.closure_finding_id, "version": "v1", "origin": admission.closure_origin},
    ]


def ordinary_defaults_posture_pin(
    state: _Run, scope: str,
) -> tuple[str, str, str, str] | None:
    """Return ``(posture_id, finding_id, version, origin)`` when ordinary-defaults is on for ``scope``."""
    from packages.derivation.runner_parts.layered import POSTURE_ORIGINS, posture_on
    from packages.derivation.validation.passes_bindings import ORDINARY_DEFAULTS_POSTURE

    for binding in state.ctx.input_bindings:
        if binding["fact_type"]["id"] == ORDINARY_DEFAULTS_POSTURE:
            symbol = binding["symbol"]
            pin = state.symbol_pin.get(symbol)
            if pin is not None and pin[3] in POSTURE_ORIGINS and posture_on(state.symbols.get(symbol), scope):
                return ORDINARY_DEFAULTS_POSTURE, pin[0], pin[1], str(pin[3])
            return None
    pin = state.symbol_pin.get(ORDINARY_DEFAULTS_POSTURE)
    if (
        pin is not None
        and pin[3] in POSTURE_ORIGINS
        and state.symbol_fact_types.get(ORDINARY_DEFAULTS_POSTURE) == ORDINARY_DEFAULTS_POSTURE
        and posture_on(state.symbols.get(ORDINARY_DEFAULTS_POSTURE), scope)
    ):
        return ORDINARY_DEFAULTS_POSTURE, pin[0], pin[1], str(pin[3])
    return None


def _recorded(
    state: _Run, when: Mapping[str, Any], about: Mapping[str, str] | None = None,
) -> list[tuple[str, str]]:
    """Current findings ``when_recorded`` names, as ``(id, version)``.

    ``about`` holds the identity keys of the child or relative the default is
    for; an answer about someone else does not change it."""
    wanted = set(when.get("fact_types", ()))
    answers = {(row["fact_type"], row["value"]) for row in when.get("answers", ())}
    bound = {binding["symbol"]: binding["fact_type"]["id"] for binding in state.ctx.input_bindings}
    # An answer only layered rules read is held apart from the other sources.
    sources = [*state.ctx.sources, *(row for held in state.ctx.layered_sources.values() for row in held)]
    rows = [(source.name, source.value, source.finding_id, str(source.finding_version))
            for source in sources
            if all((about or {}).get(name, value) == value for name, value in source.keys or ())]
    # A bound input is one value for the whole return, so an answer about a
    # person is read only from the rows above, which carry who it is about.
    keyed = {source.name for source in sources} if about else set()
    rows += [(name, answer.value, answer.finding_id, "v1") for answer in state.ctx.inputs
             if (name := bound.get(answer.symbol, answer.symbol)) not in keyed]
    return sorted({
        (finding_id, version) for name, value, finding_id, version in rows
        if name in wanted or (name, str(value)) in answers
    })


def effective_default(param_val: Any, finding: dict[str, Any]) -> Any:
    """The default in its native type, unless a recorded fact swapped in another."""
    return param_val if finding["value"] == _value_str(param_val) else finding["value"]


def build_declared_default_finding(
    state: _Run,
    *,
    symbol: str,
    fact_type_id: str,
    param_id: str,
    param_version: str,
    param_val: Any,
    posture_scope: str | None = None,
    when_recorded: Mapping[str, Any] | None = None,
    fact_id: str | None = None,
    about: Mapping[str, str] | None = None,
) -> dict[str, Any] | None:
    """Build a declared-default finding, gating on ordinary-defaults when ``posture_scope`` is set.

    ``fact_id`` and ``about`` name the exact fact and its identity keys when the
    default is about one child or relative."""
    pins: list[dict[str, Any]] = [
        state.ctx.adoption_pin,
        *state.ctx.governance_pins,
        {"role": "parameter", "id": param_id, "version": param_version},
    ]
    resolution: dict[str, Any] | None = None
    if when_recorded is not None and (recorded := _recorded(state, when_recorded, about)):
        # A recorded fact rules out the usual default: another value takes its place, or none does.
        other = when_recorded.get("parameter") or {}
        param = parameter_exact(
            state.ctx.parameters, str(other.get("id")), str(other.get("version")), state.ctx.parameter_index,
        ) if other else None
        if param is None:
            return None
        param_id, param_version, param_val = other["id"], other["version"], param["values"]
        pins[-1] = {"role": "parameter", "id": param_id, "version": param_version}
        pins.extend(
            {"role": "input", "id": finding_id, "version": version, "origin": "assertion"}
            for finding_id, version in recorded
        )
    if posture_scope is not None:
        posture_hit = ordinary_defaults_posture_pin(state, posture_scope)
        if posture_hit is None:
            return None
        posture_ft_id, posture_fid, posture_ver, posture_origin = posture_hit
        pins.append({
            "role": "input",
            "id": posture_fid,
            "version": posture_ver,
            "origin": posture_origin,
        })
        resolution = {
            "node": fact_type_id,
            "level": "standing_default",
            "items": [{"source": fact_type_id, "provenance": "assumed"}],
            "posture": {
                "posture": posture_ft_id,
                "scope": posture_scope,
                "finding_id": posture_fid,
            },
        }
    pins = _sorted_pins(pins)
    body: dict[str, Any] = {
        "symbol": symbol,
        "value": _value_str(param_val),
        "pins": pins,
        "resolved_input": {
            "fact_id": fact_id or fact_type_id,
            "origin": "declared_default",
        },
    }
    if resolution is not None:
        body["resolution"] = resolution
    finding_id = _content_id("finding:derived:", body)
    finding: dict[str, Any] = {
        "schema": "derived-finding.v1",
        "id": finding_id,
        "symbol": symbol,
        "value": body["value"],
        "version": "v1",
        "pins": pins,
        "resolved_input": body["resolved_input"],
    }
    if resolution is not None:
        finding["resolution"] = resolution
    return finding


def pins_for(state: _Run, rule: dict[str, Any], access: AccessLog) -> list[dict[str, Any]]:
    pins: list[dict[str, Any]] = [
        {"role": rule["role"], "id": rule["id"], "version": rule["version"]}
    ]
    pins.extend(state.dependency_pins_for_access(access))
    # Declared rule citations (ADR-0029 / ADR-0050 line-7b exact citation pin).
    for citation in rule.get("citations", []):
        pins.append({
            "role": "citation",
            "id": citation["id"],
            "version": citation["version"],
        })
    # Adoption and governance identity come from the run context — versioned
    # inputs, never constants invented here (ADR-0007 decision 4).
    pins.append(state.ctx.adoption_pin)
    pins.extend(state.ctx.governance_pins)
    return _sorted_pins(pins)


def ledger_pins_for(state: _Run, rule: dict[str, Any], access: AccessLog) -> list[dict[str, Any]]:
    """Return v2 disposition evidence in the record schema's pin vocabulary."""
    pins = state.pins_for(rule, access)
    return [pin for pin in pins if pin["role"] not in _LEDGER_EXCLUDED_PIN_ROLES]
