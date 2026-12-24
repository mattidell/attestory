"""Family-validation rule evaluation."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any
from packages.derivation.evaluator import (
    BLOCK_CLOSURE,
    AccessLog,
)
from packages.derivation.runner_parts.pins import closure_resolution
from packages.derivation.runner_parts.records import (
    Publication,
)
from packages.derivation.runner_parts.helpers import (
    _content_id,
    _sorted_pins,
    derived_finding_id,
)

if TYPE_CHECKING:
    from packages.derivation.runner import _Run


def _evaluate_family_validation(state: _Run, rule: dict[str, Any], access: AccessLog) -> str:
    rule_id = rule["id"]
    family_id = rule_id[:-len(".member-validation.synthesized")]

    if family_id not in state.admissions:
        # An unadmitted constrained family has not been confirmed. The
        # block is the same one ``require_closed`` records, so the line
        # can name that family's existing closure question.
        state._record_blocked(rule, access, BLOCK_CLOSURE, [family_id])
        return "blocked"

    admission = state.admissions[family_id]
    declaration = next((d for d in state.ctx.family_declarations if d["id"] == family_id), None)
    if declaration is None:
        state._record_blocked(rule, access, "FAMILY_VALIDATION_BLOCKED", ["FAMILY_DECLARATION_ABSENT"])
        return "blocked"

    declaration_pin = {"role": "package", "id": declaration["id"], "version": declaration["version"]}

    member_fact_type_id = declaration["member_predicate"]["fact_type"]
    member_values_raw = state.sources.get(member_fact_type_id, [])
    member_fact_ids = state.source_fact_ids.get(member_fact_type_id, [])
    member_fids = state.source_fids.get(member_fact_type_id, [])

    if not (len(member_values_raw) == len(member_fact_ids) == len(member_fids)):
        state._record_blocked(rule, access, "FAMILY_VALIDATION_BLOCKED", ["MEMBER_SOURCE_INDEX_SKEW"])
        return "blocked"

    from packages.derivation.declarative_validation import (
        Evaluator,
        GrammarError,
        IdentityBindingError,
        MemberConstraintTooDeep,
        identity_tuple,
    )

    evaluator = Evaluator()
    constraints = declaration.get("member_constraints", [])
    exclusivity = declaration.get("identity_exclusivity", [])

    codes: list[str] = []
    member_results: list[dict[str, Any]] = []
    # (fact_id, member_value or None) for every current member, decoded
    # once and reused by both constraint evaluation and cross-family
    # identity comparison below.
    decoded_members: list[tuple[str, dict[str, Any] | None]] = []

    for fact_id, fid, raw in zip(member_fact_ids, member_fids, member_values_raw):
        malformed = False
        member_value: dict[str, Any] | None
        try:
            decoded = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            decoded = None
            malformed = True
        if not malformed and not isinstance(decoded, dict):
            decoded = None
            malformed = True
        member_value = decoded
        decoded_members.append((fact_id, member_value))

        if malformed:
            violations_value: list[dict[str, Any]] = [{
                "constraint_id": "MEMBER_VALUE_MALFORMED",
                "block_code": "MEMBER_VALUE_MALFORMED",
                "meaning": "canonical member JSON did not decode to an object",
            }]
            codes.append("MEMBER_VALUE_MALFORMED")
        else:
            try:
                violations = evaluator.evaluate_member(constraints, member_value) if constraints else []
            except (GrammarError, ArithmeticError, MemberConstraintTooDeep) as exc:
                violations_value = [{
                    "constraint_id": "CONSTRAINT_EVALUATION_FAILED",
                    "block_code": "CONSTRAINT_EVALUATION_FAILED",
                    "meaning": f"member constraint evaluation raised: {exc}",
                }]
                codes.append("CONSTRAINT_EVALUATION_FAILED")
            else:
                violations_value = [
                    {"constraint_id": v.constraint_id, "block_code": v.block_code, "meaning": v.meaning}
                    for v in violations
                ]
                if violations:
                    codes.extend(sorted({v.block_code for v in violations}))

        member_pin = {"role": "input", "id": fid, "version": state.source_finding_version(fid)}
        member_pin["origin"] = "assertion"
        member_pins = _sorted_pins(
            [member_pin, declaration_pin, state.ctx.adoption_pin] + list(state.ctx.governance_pins)
        )
        member_value_out = {"member_fact_id": fact_id, "violations": violations_value}
        member_body = {
            "member_fact_id": fact_id,
            "member_value_pin": {"id": fid, "version": state.source_finding_version(fid)},
            "declaration": {"id": declaration["id"], "version": declaration["version"]},
            "violations": violations_value,
        }
        schema_ver = "v1"
        member_finding = {
            "schema": f"derived-finding.{schema_ver}",
            "id": _content_id(f"derived-finding.{schema_ver}:", member_body),
            "symbol": f"{rule_id}.{fact_id}",
            "value": member_value_out,
            "version": schema_ver,
            "pins": member_pins,
        }
        state.schemas.validate_declared(member_finding)
        act = {"run_id": state.ctx.run_id, "finding": member_finding}
        state.publications.append(Publication(act=act, finding=member_finding))
        member_results.append(member_finding)

    # ADR-0066 cross-family identity exclusivity: an identity collides
    # only when the same declared components resolve to the same value
    # across THIS family's current members and the exact declared
    # `incompatible_family`'s current members - never within one
    # family's own membership, and never through name inference.
    for excl in exclusivity:
        counterpart_id = excl["incompatible_family"]["id"]
        counterpart = next(
            (d for d in state.ctx.family_declarations if d["id"] == counterpart_id), None
        )
        if counterpart is None:
            codes.append("IDENTITY_EXCLUSIVITY_FAMILY_ABSENT")
            codes.append(f"identity_exclusivity:{excl['id']}:{counterpart_id}")
            continue

        counterpart_member_type = counterpart["member_predicate"]["fact_type"]
        counterpart_values_raw = state.sources.get(counterpart_member_type, [])
        counterpart_fact_ids = state.source_fact_ids.get(counterpart_member_type, [])
        if len(counterpart_values_raw) != len(counterpart_fact_ids):
            codes.append("MEMBER_SOURCE_INDEX_SKEW")
            continue

        own_identities: set[tuple[str, ...]] = set()
        missing_component = False
        for fact_id, member_value in decoded_members:
            try:
                own_identities.add(identity_tuple(
                    fact_id=fact_id, member_value=member_value, components=excl["components"]
                ))
            except IdentityBindingError:
                missing_component = True

        collision = False
        for other_fact_id, other_raw in zip(counterpart_fact_ids, counterpart_values_raw):
            try:
                other_decoded = json.loads(other_raw) if isinstance(other_raw, str) else other_raw
            except (TypeError, ValueError):
                other_decoded = None
            other_value = other_decoded if isinstance(other_decoded, dict) else None
            try:
                other_identity = identity_tuple(
                    fact_id=other_fact_id, member_value=other_value, components=excl["components"]
                )
            except IdentityBindingError:
                missing_component = True
                continue
            if other_identity in own_identities:
                collision = True

        if missing_component:
            codes.append("IDENTITY_COMPONENT_MISSING")
            codes.append(f"identity_exclusivity:{excl['id']}")
        if collision:
            codes.append("IDENTITY_EXCLUSIVITY_COLLISION")
            codes.append(f"identity_exclusivity:{excl['id']}")

    if codes:
        state._record_blocked(rule, access, "FAMILY_VALIDATION_BLOCKED", sorted(set(codes)))
        return "blocked"

    pins = []
    pins.append({"role": "package", "id": admission.mapping_id, "version": admission.mapping_version})
    pins.append(declaration_pin)

    cf_pin = {"role": "input", "id": admission.closure_finding_id, "version": "v1"}
    hz_pin: dict[str, Any] = {"role": "input", "id": admission.horizon_id, "version": "v1"}
    cf_pin["origin"] = admission.closure_origin
    hz_pin["origin"] = "assertion"
    pins.append(cf_pin)
    if admission.horizon_id is not None:
        pins.append(hz_pin)

    # Add result pins for each successful member
    for res in member_results:
        pins.append({"role": "composition", "id": str(res["id"]), "version": str(res["version"])})

    pins.append(state.ctx.adoption_pin)
    pins.extend(state.ctx.governance_pins)

    sorted_pins = _sorted_pins(pins)
    symbol = rule["publishes"]

    schema_ver = "v1"
    finding = {
        "schema": f"derived-finding.{schema_ver}",
        "symbol": symbol,
        "value": "true",
        "version": schema_ver,
        "pins": sorted_pins,
    }
    if (resolution := closure_resolution(state, sorted_pins)) is not None:
        finding["resolution"] = resolution
    finding["id"] = derived_finding_id(finding)
    state.schemas.validate_declared(finding)
    act = {"run_id": state.ctx.run_id, "finding": finding}
    state.publications.append(Publication(act=act, finding=finding))
    state.symbol_publisher[symbol] = rule
    # The synthesized prerequisite is only load-bearing for a downstream
    # consumer's eligibility (ordinary `requires` or the attachment
    # `.member-validation` gate) if the published symbol actually enters
    # the run's symbol table - the same publish contract `attempt` uses.
    state.symbols[symbol] = "true"
    state.symbol_pin[symbol] = (finding["id"], schema_ver, "input", "assertion")

    disposition_row = {
        "artifact_id": rule_id,
        "disposition": "published",
        "pins": sorted_pins
    }
    disposition_row["finding_id"] = finding["id"]
    disposition_row["act_id"] = _content_id("act:publication:", act)
    disposition_row["symbol"] = symbol
    state.dispositions.append(disposition_row)
    state.resolved.add(rule_id)

    return "published"
