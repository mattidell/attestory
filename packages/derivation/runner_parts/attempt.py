"""Attempt one rule: ordinary evaluation, blocking and block recording."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Sequence
from packages.derivation.evaluator import (
    BLOCK_INVALID,
    AccessLog,
    EvalBlocked,
    collect_decided_causes,
    evaluate,
)
from packages.derivation.shapes import (
    has_declared_shape,
)
from packages.derivation.source_authority import (
    covered_flag_block,
)
from packages.derivation.runner_parts.layered import resolve
from packages.derivation.runner_parts.publication import make_finding
from packages.derivation.runner_parts.records import (
    Publication,
)
from packages.derivation.runner_parts.helpers import (
    _LEDGER_EXCLUDED_PIN_ROLES,
    RECORD_CODES,
    SELECTION_TOP_LEVEL_INVALID,
    is_v13_selection_rule,
    _never_ordinary,
    _is_closure_check_witness,
    _box4_closure_causes,
    _later_arm_names,
    _content_id,
    _sorted_pins,
)
from packages.derivation.runner_parts.selection import (
    _attempt_declared_line2b_selection,
    _attempt_v13_selection,
)

if TYPE_CHECKING:
    from packages.derivation.runner import _Run


def attempt(state: _Run, rule: dict[str, Any]) -> str:
    """Fire one eligible rule, recording its outcome. Returns the outcome.

    This is the single per-rule step both schedulers share: eligibility is
    the caller's precondition, everything downstream (guard, value, publish,
    pins, finding assembly) is identical regardless of traversal order — so
    two schedulers reaching a rule with the same state produce byte-identical
    findings.
    """
    rule_id = rule["id"]
    access = AccessLog()

    pairing_outcome = state._try_pairing_scoped(rule)
    if pairing_outcome is not None:
        return pairing_outcome

    if isinstance(rule.get("subject"), dict):
        return state._attempt_subject_scoped(rule)

    if rule_id.endswith(".member-validation.synthesized"):
        return state._evaluate_family_validation(rule, access)

    from packages.tax.pairing_consequences import is_pairing_scoped_consequence_rule

    if is_pairing_scoped_consequence_rule(rule):
        return state._evaluate_pairing_scoped_consequence(rule)

    from packages.tax.nominee_consequences import (
        dispatch_nominee_consequences_on_run,
        dispatch_nominee_aggregate_producer_on_run,
        is_line2b_declared_selection_rule,
        is_nominee_reduction_rule,
        is_nominee_aggregate_rule,
    )

    if is_nominee_aggregate_rule(rule):
        return dispatch_nominee_aggregate_producer_on_run(state, rule)

    if is_nominee_reduction_rule(rule):
        return dispatch_nominee_consequences_on_run(state, rule)

    if has_declared_shape(rule) and (
        "selection" in rule or "aggregation" in rule
    ):
        if is_line2b_declared_selection_rule(rule):
            return _attempt_declared_line2b_selection(state, rule)
        # A copied v9 declarative shape is schema-valid but deliberately
        # has no generic runtime binding path.
        state.record_named_block(
            rule_id=rule["id"],
            code="DEPENDENCY_INVALID",
            missing=["v9-declarative-binding-unauthorized"],
            pins=_sorted_pins([
                {
                    "role": rule.get("role", "computation"),
                    "id": rule["id"],
                    "version": rule["version"],
                },
                state.ctx.adoption_pin,
                *state.ctx.governance_pins,
            ]),
            symbol=rule.get("publishes"),
        )
        state.resolved.add(rule["id"])
        return "blocked"

    if is_v13_selection_rule(rule):
        return _attempt_v13_selection(state, rule)
    if _never_ordinary(rule) and rule_id not in state.layers:
        # Guard: no other shape may reach ``rule["value"]`` below.
        return state._selection_block(rule, code=BLOCK_INVALID, missing=[SELECTION_TOP_LEVEL_INVALID])

    from packages.tax.nominee_consequences import (
        BOTH_PRESENT_MISSING,
        DERIVED_NOMINEE_SYMBOL,
        DEPENDENCY_ABSENT as NOMINEE_DEPENDENCY_ABSENT,
        DEPENDENCY_INVALID as NOMINEE_DEPENDENCY_INVALID,
        is_line2b_nominee_successor,
        prepare_line2b_nominee_successor,
    )

    # v7 is immutable historical compatibility.  The adopted v8 successor
    # is handled by the exact declared-selection branch above, so the
    # deep-copy/delete path below is never the production mechanism for the
    # final package.
    if is_line2b_nominee_successor(rule) and not rule.get("_runtime_nominee_paths"):
        policy, prepared = prepare_line2b_nominee_successor(state, rule)
        policy_pins = [
            {
                "role": rule.get("role", "computation"),
                "id": rule["id"],
                "version": rule["version"],
            },
            state.ctx.adoption_pin,
            *state.ctx.governance_pins,
        ]
        if policy == "refuse":
            state.record_named_block(
                rule_id=rule["id"],
                code=NOMINEE_DEPENDENCY_INVALID,
                missing=[BOTH_PRESENT_MISSING],
                pins=_sorted_pins(policy_pins),
                symbol=rule.get("publishes"),
            )
            state.resolved.add(rule["id"])
            return "blocked"
        if policy == "blocked":
            state.record_named_block(
                rule_id=rule["id"],
                code=NOMINEE_DEPENDENCY_ABSENT,
                missing=[DERIVED_NOMINEE_SYMBOL],
                pins=_sorted_pins(policy_pins),
                symbol=rule.get("publishes"),
            )
            state.resolved.add(rule["id"])
            return "blocked"
        if prepared is not None:
            return state.attempt(prepared)

    from packages.tax.pairing_consequences import is_aggregate_supportability_rule

    if is_aggregate_supportability_rule(rule):
        from packages.tax.pairing_consequences import (
            dispatch_aggregate_supportability_on_run,
        )

        return dispatch_aggregate_supportability_on_run(state, rule)

    from packages.tax.pairing_consequences import is_current_year_subtotal_rule

    if is_current_year_subtotal_rule(rule):
        from packages.tax.pairing_consequences import (
            dispatch_current_year_subtotal_on_run,
        )

        return dispatch_current_year_subtotal_on_run(state, rule)

    # 1. If any declared dependency is absent -> blocked.
    # A closure-check witness names its family before an injected
    # member-validation require, which would otherwise hide that closure.
    # A rule whose guard is any keeps a later arm's ref on this same row
    # when the count blocked and a compared set already has a member.
    missing = [req for req in rule["requires"] if req not in state.symbols]
    if missing:
        when = state.parsed.expr(rule.get("when"))
        if _is_closure_check_witness(rule, when):
            preflight = AccessLog()
            try:
                evaluate(when, state.env(), preflight)
            except EvalBlocked as exc:
                state._record_blocked(rule, preflight, exc.category, list(exc.missing))
                return "blocked"
        elif state.parsed.has_any(rule.get("when")):
            preflight = AccessLog()
            try:
                evaluate(when, state.env(), preflight)
            except EvalBlocked as exc:
                if causes := _box4_closure_causes(
                    rule, when, exc, missing, state.env(),
                ):
                    state._record_blocked(rule, preflight, exc.category, causes)
                    return "blocked"
                for name in _later_arm_names(exc):
                    if name not in missing:
                        missing.append(name)
        state._record_blocked(rule, access, "DEPENDENCY_ABSENT", missing)
        return "blocked"

    # 2. Evaluate guard first when it settles false, matching finalize_unreached:
    # a mutually-exclusive-guard rule whose own guard is false is inapplicable
    # by guard_result regardless of whether a sibling producer already published.
    symbol = rule["publishes"]
    if symbol in state.symbols:
        guard_access = AccessLog()
        try:
            guard = evaluate(state.parsed.expr(rule["when"]), state.env(), guard_access)
        except EvalBlocked:
            guard = True
        if not guard:
            state.dispositions.append({
                "artifact_id": rule_id,
                "disposition": "inapplicable",
                "guard_result": False,
                "pins": state.ledger_pins_for(rule, guard_access),
            })
            state.resolved.add(rule_id)
            return "inapplicable"
        if rule_id in state.layers:
            from packages.derivation.runner_parts.layered import _uses_assumption

            existing_pin = state.symbol_pin.get(symbol)
            if existing_pin is not None and _uses_assumption(state, existing_pin[0]):
                layer_access = AccessLog()
                try:
                    resolve(state, state.layers[rule_id], layer_access)
                except EvalBlocked as exc:
                    state._record_blocked(rule, layer_access, exc.category, exc.missing)
                    return "blocked"
        winner = state.symbol_publisher.get(symbol)
        disposition_row = {
            "artifact_id": rule_id,
            "disposition": "inapplicable",
            "pins": []
        }
        if winner:
            disposition_row["superseded_by"] = {"role": "package", "id": winner["id"], "version": winner["version"]}
        state.dispositions.append(disposition_row)
        state.resolved.add(rule_id)
        return "inapplicable"

    # 3. Evaluate guard
    try:
        guard = evaluate(state.parsed.expr(rule["when"]), state.env(), access)
    except EvalBlocked as exc:
        state._record_blocked(rule, access, exc.category, exc.missing)
        return "blocked"
    if not guard:
        disposition_row = {
            "artifact_id": rule_id,
            "disposition": "inapplicable",
            "guard_result": False,
            "pins": state.ledger_pins_for(rule, access)
        }
        state.dispositions.append(disposition_row)
        state.resolved.add(rule_id)
        return "inapplicable"

    # 4. Evaluate value
    try:
        if rule_id in state.layers:
            value = resolve(state, state.layers[rule_id], access)
        else:
            value = evaluate(state.parsed.expr(rule["value"]), state.env(), access)
    except EvalBlocked as exc:
        state._record_blocked(rule, access, exc.category, exc.missing)
        return "blocked"

    pins = state.pins_for(rule, access)

    provenance = "assertion"
    for pin in pins:
        if pin.get("role") == "input" and pin.get("origin") == "declared_default":
            provenance = "declared_default"
            break

    finding = make_finding(state, symbol, value, pins, access.resolution)
    act = {"run_id": state.ctx.run_id, "finding": finding}
    state.publications.append(Publication(act=act, finding=finding))

    state.symbol_publisher[symbol] = rule

    disposition_row = {
        "artifact_id": rule_id,
        "disposition": "published",
        "pins": state.ledger_pins_for(rule, access)
    }
    disposition_row["finding_id"] = finding["id"]
    disposition_row["act_id"] = _content_id("act:publication:", act)
    disposition_row["symbol"] = symbol
    state.dispositions.append(disposition_row)

    state.symbols[symbol] = value
    if access.result_fact_type is not None:
        state.symbol_result_fact_types[symbol] = access.result_fact_type
    # Downstream refs to this symbol pin THIS derived finding, as an input.
    state.symbol_pin[symbol] = (finding["id"], finding["version"], "input", provenance)
    state.resolved.add(rule_id)
    return "published"


def _attempt_subject_scoped(state: _Run, rule: dict[str, Any]) -> str:
    """ADR 0076 Part 1: dispatch a declared-subject rule once per subject,
    instead of the single run-wide evaluation ordinary rules take.

    ``evaluate_subject_scoped_rule`` (below) does the recording -- one
    published finding, one inapplicable row, or one blocked row per
    subject -- and adds the rule id to ``resolved`` itself. The return
    value here only reports this attempt's outcome to a caller in the
    same shape ordinary ``attempt`` uses.
    """
    subject_type = rule["subject"]["id"]
    result = state.evaluate_subject_scoped_rule(subject_type=subject_type, rule=rule)
    if result.publications:
        return "published"
    if result.blocked:
        return "blocked"
    return "inapplicable"


def _unconditional_causes(state: _Run, rule: dict[str, Any]) -> list[str]:
    """Causes a requires-blocked rule reaches in ``when``, then ``value``.

    ``value`` is reached only when ``when`` is known true or can only
    settle to true. Its own ``AccessLog``: the row's pins do not change.
    """
    env = state.env()
    guard = collect_decided_causes(state.parsed.expr(rule["when"]), env)
    names = list(guard.names)
    if guard.value:
        value = collect_decided_causes(state.parsed.expr(rule["value"]), env)
        for name in value.names:
            if name not in names:
                names.append(name)
    return names


def _record_blocked(state: _Run, rule: dict[str, Any], access: AccessLog, code: str, missing: list[str]) -> None:
    code, missing = state._apply_covered_flag_block(code, missing)
    rule_id = rule["id"]
    state.blocked.append({"artifact_id": rule_id, "code": code, "missing": missing})
    disposition_row = {
        "artifact_id": rule_id,
        "disposition": "blocked",
        "pins": state.ledger_pins_for(rule, access)
    }
    # derivation-record.v8 enumerates a closed blocked-code set.
    # Internal family-validation codes stay on `self.blocked`; the
    # recorded disposition uses the existing invalid-dependency
    # category and carries the named missing codes unchanged.
    disposition_row["code"] = (
        code if code in RECORD_CODES else "DEPENDENCY_INVALID"
    )
    disposition_row["missing"] = missing
    if rule_id in state.layers:
        disposition_row["resolution"] = access.resolution or {"node": state.layers[rule_id].node.id, "items": []}
    state.dispositions.append(disposition_row)
    state.resolved.add(rule_id)


def record_named_block(
    state: _Run,
    *,
    rule_id: str,
    code: str,
    missing: list[str],
    pins: list[dict[str, Any]],
    symbol: str | None = None,
    explanation_causes: Sequence[str] = (),
) -> None:
    """Append one named blocked disposition row without an ``AccessLog``.

    For dispatch shapes that block per group rather than once per rule
    id (ADR successor aggregate-supportability: one row per report
    whose combined current-year claim exceeds it) and so cannot go
    through ``_record_blocked``'s evaluator-access-derived pin
    resolution. Mirrors its v2 disposition shape and the same
    ``RECORD_CODES`` collapse-to-``DEPENDENCY_INVALID`` fallback.
    Does not mark ``rule_id`` resolved — callers append one row per
    group and resolve the rule id once, after every group is checked.
    ``symbol`` is the ADR-0074 group identity on a nominee row; omitted
    for existing aggregate-supportability callers.
    """
    code, missing = state._apply_covered_flag_block(code, missing)
    # Classification uses the ordinary blocker. Additional names only
    # explain the already classified result.
    for name in explanation_causes:
        if name not in missing:
            missing.append(name)
    state.blocked.append({"artifact_id": rule_id, "code": code, "missing": list(missing)})
    ledger_pins = [pin for pin in pins if pin["role"] not in _LEDGER_EXCLUDED_PIN_ROLES]
    disposition_row: dict[str, Any] = {
        "artifact_id": rule_id,
        "disposition": "blocked",
        "pins": _sorted_pins(ledger_pins),
    }
    disposition_row["code"] = code if code in RECORD_CODES else "DEPENDENCY_INVALID"
    disposition_row["missing"] = list(missing)
    if symbol is not None:
        disposition_row["symbol"] = symbol
    state.dispositions.append(disposition_row)


def _apply_covered_flag_block(state: _Run, code: str, missing: list[str]) -> tuple[str, list[str]]:
    """Name the covered-flag refusal when this row's missing family was dropped."""
    from packages.tax.loader import COVERED_FLAG_REFUSAL_CODE

    return covered_flag_block(
        code, missing, state.refused_covered_families, COVERED_FLAG_REFUSAL_CODE,
    )
